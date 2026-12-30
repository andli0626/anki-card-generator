#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""local_image_backend.py —— anki-card-generator 的本机离线绘图后端（ComfyUI · Qwen-Image-2.1 Turbo）。

只用 Python 标准库，**自包含、独立维护**（随 anki-card-generator 独立分发，不依赖也不 import 任何外部技能目录）：
  probe()    探测本机是否可用（模型文件在盘 + 服务在线或可拉起），返回 {available, reasons, ...}
  generate() 提交工作流 → 看门狗轮询 /history → 超时 /interrupt 跳过 → 取图写到指定路径；
             收尾时仅当 /queue 已空才停服务（并行会话排队时保留服务，不打断别人；prompt 被重启/清空时自动重提一次）

外部技能或脚本如需复用本后端，请通过下面的子进程 CLI 契约调用（不要复制本文件去双写）：
- `doctor`：stdout JSON（含 `available: bool`、`reasons: list`、`timeout_s: int`），退出码恒 0（只读探测，不启动服务）。
- `status`：stdout JSON `{url, server_up}`，退出码恒 0。
- `stop`：stdout JSON（`stop_server` 结果；队列忙时跳过停止），退出码恒 0。
- `run --prompt P --out PNG [--size WxH] [--seed N] [--timeout S] [--keep-server]`：
  stdout 最后一行 JSON 结果（含 `status: "success"|"skipped_timeout"|"error"` 与 `out_path`/`error` 等）；
  退出码 0=success，2=skipped_timeout，1=生成失败或参数错误。

环境变量覆盖（默认值适配本机）：
  ANKI_LOCAL_IMAGE_ROOT / COMFY_ROOT      默认 /Volumes/SanDis1TB/MLX/ComfyUI
  ANKI_LOCAL_IMAGE_URL  / COMFY_HOST      默认 http://127.0.0.1:8188
  ANKI_LOCAL_IMAGE_PYTHON / COMFY_PYTHON  默认 <ROOT>/ComfyUI/.venv/bin/python
  ANKI_LOCAL_IMAGE_MODEL                  默认 turbo_int8（省内存；turbo=bf16）
  ANKI_LOCAL_IMAGE_TIMEOUT                默认 900 秒/张
  ANKI_LOCAL_IMAGE_DISABLE=1              强制视为不可用（测试 / 临时关闭）
  ANKI_LOCAL_IMAGE_POLL                   轮询间隔秒（默认 3；测试可调小）

CLI：
  python3 scripts/local_image_backend.py doctor
  python3 scripts/local_image_backend.py run --prompt "…" --out x.png [--size 1216x688] [--seed N]
退出码：0 成功 / 2 超时跳过或生成失败 / 1 致命错误（不可用、参数错）。
"""
import argparse
import json
import os
import random
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_ROOT = "/Volumes/SanDis1TB/MLX/ComfyUI"
DEFAULT_URL = "http://127.0.0.1:8188"
CLIP_FILE = "qwen3vl_8b_int8_convrot.safetensors"
VAE_FILE = "qwen_image_2.1_vae_bf16.safetensors"
SUBFOLDER = "anki_local"
GENERATOR = "qwen-image-2.1-turbo"

MODELS = {
    "turbo_int8": {
        "file": "Qwen-Image-2.1-viggle-turbo-v0.3-6step-int8_convrot.safetensors",
        "loader": "UNETLoader", "steps": 6, "cfg": 1.0,
        "note": "默认：6 步 int8，省内存（1216x688 约 200 秒）",
    },
    "turbo": {
        "file": "Qwen-Image-2.1-viggle-turbo-v0.3-6step-bf16.safetensors",
        "loader": "UNETLoader", "steps": 6, "cfg": 1.0,
        "note": "bf16 高精度，更吃内存",
    },
}


# ---------------------------------------------------------------- 配置（调用时读取，便于测试改环境变量）

def _env(*names, default=""):
    for n in names:
        v = os.environ.get(n)
        if v:
            return v
    return default


def cfg():
    root = _env("ANKI_LOCAL_IMAGE_ROOT", "COMFY_ROOT", default=DEFAULT_ROOT)
    comfy_dir = os.path.join(root, "ComfyUI") if not os.path.isfile(os.path.join(root, "main.py")) else root
    state_dir = _env("ANKI_LOCAL_IMAGE_STATE_DIR", "COMFY_STATE_DIR",
                     default=os.path.join(root, "logs", "imagegen"))
    model = _env("ANKI_LOCAL_IMAGE_MODEL", default="turbo_int8")
    try:
        timeout = int(_env("ANKI_LOCAL_IMAGE_TIMEOUT", default="900"))
    except ValueError:
        timeout = 900
    try:
        poll = float(os.environ.get("ANKI_LOCAL_IMAGE_POLL") or "3")
    except ValueError:
        poll = 3.0
    return {
        "root": root,
        "comfy_dir": comfy_dir,
        "python": _env("ANKI_LOCAL_IMAGE_PYTHON", "COMFY_PYTHON",
                       default=os.path.join(comfy_dir, ".venv", "bin", "python")),
        "url": _env("ANKI_LOCAL_IMAGE_URL", "COMFY_HOST", default=DEFAULT_URL).rstrip("/"),
        "state_dir": state_dir,
        "state_file": os.path.join(state_dir, "server.json"),
        "output_dir": os.path.join(comfy_dir, "output"),
        "model": model if model in MODELS else "turbo_int8",
        "timeout": timeout,
        "poll": max(0.05, poll),
        "disabled": os.environ.get("ANKI_LOCAL_IMAGE_DISABLE") == "1",
    }


# ---------------------------------------------------------------- HTTP / 服务

def http(method, path, payload=None, timeout=15, base=None):
    url = (base or cfg()["url"]) + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:600]
        except Exception:
            pass
        raise RuntimeError("HTTP %s %s %s: %s" % (e.code, method, path, detail))
    return json.loads(body) if body else {}


def is_up(timeout=2):
    try:
        http("GET", "/system_stats", timeout=timeout)
        return True
    except Exception:
        return False


def _queue_ids(timeout=10):
    """ComfyUI /queue 里正在跑 + 排队中的 prompt_id 集合；响应结构不对时抛异常。"""
    q = http("GET", "/queue", timeout=timeout)
    if not isinstance(q, dict) or ("queue_running" not in q and "queue_pending" not in q):
        raise ValueError("bad_queue_response")
    ids = set()
    for key in ("queue_running", "queue_pending"):
        for item in (q.get(key) or []):
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                ids.add(str(item[1]))
    return ids


def queue_has_work(timeout=10):
    """队列是否还有任务（查不到时按「忙」处理，宁可不杀也不打断并行任务）。"""
    try:
        return bool(_queue_ids(timeout=timeout))
    except Exception:
        return True


def download_view(filename, subfolder, base=None, timeout=60):
    q = urllib.parse.urlencode({"filename": filename, "subfolder": subfolder or "", "type": "output"})
    with urllib.request.urlopen("%s/view?%s" % ((base or cfg()["url"]), q), timeout=timeout) as r:
        return r.read()


def _port_of(url):
    u = urllib.parse.urlparse(url)
    return u.hostname or "127.0.0.1", u.port or 8188


def _port_open(host, port, timeout=1.0):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _pid_cmdline(pid):
    try:
        return subprocess.run(["ps", "-p", str(pid), "-o", "command="],
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ""


def _tail(path, n=12):
    try:
        with open(path, "rb") as f:
            return "\n".join(f.read().decode("utf-8", "replace").splitlines()[-n:])
    except Exception:
        return ""


def model_files(c=None):
    c = c or cfg()
    m = MODELS[c["model"]]
    return [
        ("unet", os.path.join(c["comfy_dir"], "models", "diffusion_models", m["file"])),
        ("clip", os.path.join(c["comfy_dir"], "models", "text_encoders", CLIP_FILE)),
        ("vae", os.path.join(c["comfy_dir"], "models", "vae", VAE_FILE)),
    ]


def probe():
    """探测本机离线模型是否可用。只读、不启动服务。返回 available 与原因列表。"""
    c = cfg()
    reasons = []
    info = {
        "available": False, "reasons": reasons, "disabled": c["disabled"],
        "root": c["root"], "url": c["url"], "model": c["model"],
        "model_file": MODELS[c["model"]]["file"], "generator": GENERATOR,
        "server_up": False, "model_ready": False, "can_start": False,
    }
    if c["disabled"]:
        reasons.append("disabled: ANKI_LOCAL_IMAGE_DISABLE=1")
        return info
    main_py = os.path.join(c["comfy_dir"], "main.py")
    if not os.path.isdir(c["comfy_dir"]) or not os.path.isfile(main_py):
        reasons.append("mount_missing: 找不到 ComfyUI 目录或 main.py（%s）" % c["comfy_dir"])
    missing = [os.path.basename(p) for _, p in model_files(c) if not os.path.isfile(p)]
    info["model_ready"] = not missing
    if missing:
        reasons.append("model_missing: 缺少模型文件 %s" % "、".join(missing))
    info["server_up"] = is_up()
    info["can_start"] = bool(not reasons and os.path.isfile(c["python"]))
    if not info["server_up"]:
        if not os.path.isfile(c["python"]):
            reasons.append("python_missing: 找不到 ComfyUI venv python（%s）" % c["python"])
        else:
            host, port = _port_of(c["url"])
            if _port_open(host, port):
                reasons.append("port_busy: %s:%s 被其他程序占用，且不是可用的 ComfyUI" % (host, port))
    info["available"] = not reasons and (info["server_up"] or info["can_start"])
    return info


def read_state(c=None):
    c = c or cfg()
    try:
        with open(c["state_file"], encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def ensure_server(wait=180, log=None):
    """确保 ComfyUI 在线。返回 {"started": bool, "pid": int|None, "log": str|None, "reused": bool}。"""
    say = log or (lambda *a: None)
    c = cfg()
    if is_up():
        st = read_state(c) or {}
        say("ComfyUI 已在线：%s（不是本次启动）" % c["url"])
        return {"started": False, "reused": True, "pid": st.get("pid"), "log": st.get("log")}
    host, port = _port_of(c["url"])
    if _port_open(host, port):
        raise RuntimeError("port_busy: %s:%s 已被其他程序占用，但不是可用的 ComfyUI 服务" % (host, port))
    os.makedirs(c["state_dir"], exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    logpath = os.path.join(c["state_dir"], "server_%s.log" % ts)
    cmd = [c["python"], "main.py", "--lowvram", "--listen", host, "--port", str(port)]
    say("启动 ComfyUI：" + " ".join(cmd))
    with open(logpath, "wb") as lf:
        proc = subprocess.Popen(cmd, cwd=c["comfy_dir"], stdin=subprocess.DEVNULL,
                                stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    with open(c["state_file"], "w", encoding="utf-8") as f:
        json.dump({"pid": proc.pid, "started_at": ts, "log": logpath, "cmd": cmd, "host": c["url"]},
                  f, ensure_ascii=False, indent=1)
    t0 = time.time()
    while time.time() - t0 < wait:
        if proc.poll() is not None:
            raise RuntimeError("ComfyUI 进程提前退出（code=%s），日志 %s\n%s" % (
                proc.returncode, logpath, _tail(logpath)))
        if is_up(timeout=2):
            say("ComfyUI 就绪，用时 %.1fs，pid=%s" % (time.time() - t0, proc.pid))
            return {"started": True, "reused": False, "pid": proc.pid, "log": logpath}
        time.sleep(2)
    raise RuntimeError("ComfyUI 在 %ss 内未就绪，日志 %s\n%s" % (wait, logpath, _tail(logpath)))


def stop_server(log=None, only_if_idle=True):
    """只停止本技能 state 文件里记录、且确实是 ComfyUI main.py 的进程。

    only_if_idle=True 时若 /queue 仍有任务在跑或排队，不停止（保留服务与 state），
    避免多个并行会话共用同一 ComfyUI 时，先完成的那个把别人排队中的任务连带杀掉。
    """
    say = log or (lambda *a: None)
    c = cfg()
    st = read_state(c)
    if not st or not st.get("pid"):
        return {"stopped": False, "reason": "no_state"}
    pid = int(st["pid"])
    cmd = _pid_cmdline(pid)
    if not cmd or "main.py" not in cmd:
        try:
            os.remove(c["state_file"])
        except OSError:
            pass
        return {"stopped": False, "reason": "pid_gone"}
    if only_if_idle and queue_has_work():
        say("ComfyUI 队列仍有任务在跑/排队，暂不停止 pid=%s" % pid)
        return {"stopped": False, "reason": "busy", "pid": pid}
    say("停止 ComfyUI pid=%s" % pid)
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    for _ in range(20):
        time.sleep(0.5)
        if not _pid_cmdline(pid):
            break
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    for _ in range(10):
        if not is_up(timeout=1):
            break
        time.sleep(0.5)
    try:
        os.remove(c["state_file"])
    except OSError:
        pass
    return {"stopped": True, "pid": pid}


# ---------------------------------------------------------------- 工作流与生成

def snap_size(width, height):
    """对齐到 16 的倍数并限制在 512–1536（ComfyUI 潜在空间要求）。"""
    def one(v):
        v = int(round(float(v) / 16.0)) * 16
        return max(512, min(1536, v))
    return one(width), one(height)


def build_workflow(task, filename_prefix):
    """按任务 dict 构造 ComfyUI 工作流（Qwen-Image-2.1 6 步 euler/simple）。"""
    m = MODELS[task["model"]]
    return {
        "1": {"class_type": m["loader"], "inputs": {"unet_name": m["file"], "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": CLIP_FILE, "type": "qwen_image", "device": "cpu"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE_FILE}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": task["positive"]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": task.get("negative", "")}},
        "6": {"class_type": "EmptySD3LatentImage",
              "inputs": {"width": int(task["width"]), "height": int(task["height"]), "batch_size": 1}},
        "7": {"class_type": "KSampler",
              "inputs": {"model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0],
                         "seed": int(task["seed"]), "steps": int(task["steps"]), "cfg": float(task["cfg"]),
                         "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": filename_prefix}},
    }


def _save_output(hist, out_path, c):
    outputs = hist.get("outputs") or {}
    imgs = [(o, im) for o in outputs.values() for im in (o.get("images") or [])]
    if not imgs:
        raise RuntimeError("工作流完成但没有图片输出")
    _, im = imgs[0]
    sub = im.get("subfolder") or ""
    src = os.path.join(c["output_dir"], sub, im["filename"])
    if os.path.isfile(src):
        with open(src, "rb") as fi, open(out_path, "wb") as fo:
            fo.write(fi.read())
    else:
        with open(out_path, "wb") as fo:
            fo.write(download_view(im["filename"], sub, base=c["url"]))
    return src or im["filename"]


_TRANSIENT_ERRORS = ("prompt_lost", "submit_failed", "server_lost")
SERVER_LOST_GRACE = 30.0


def _generate_once(prompt, out_path, w, h, seed, model, prefix, c,
                   budget, timeout, keep_server, say):
    """单次提交 + 轮询；budget 为本次等待预算（秒），timeout 仅用于超时文案。"""
    m = MODELS[model]
    t0 = time.time()
    srv = {"started": False}
    try:
        srv = ensure_server(log=say)
    except Exception as e:
        return {"status": "error", "error": "server_start_failed: %s" % str(e)[:500],
                "elapsed_s": round(time.time() - t0, 1)}
    task = {"positive": prompt, "negative": "", "width": w, "height": h, "seed": seed,
            "steps": m["steps"], "cfg": m["cfg"], "model": model}
    wf = build_workflow(task, prefix)
    try:
        try:
            r = http("POST", "/prompt", {"prompt": wf, "client_id": "anki-card-generator"}, timeout=30)
        except Exception as e:
            return {"status": "error", "error": "submit_failed: %s" % str(e)[:400],
                    "elapsed_s": round(time.time() - t0, 1), "server_started": srv.get("started", False)}
        pid = r.get("prompt_id")
        if not pid:
            return {"status": "error", "error": "submit_failed: " + json.dumps(r, ensure_ascii=False)[:400],
                    "elapsed_s": round(time.time() - t0, 1), "server_started": srv.get("started", False)}
        say("已提交 prompt_id=%s %dx%d seed=%s model=%s" % (pid, w, h, seed, model))
        net_down_since = None
        lost_streak = 0
        base_info = {"width": w, "height": h, "seed": seed, "model": model, "prompt_id": pid,
                     "generator": GENERATOR, "server_started": srv.get("started", False)}
        while True:
            time.sleep(c["poll"])
            el = time.time() - t0
            if el > budget:
                say("超时 %.0fs > %ss，中断并跳过" % (el, timeout))
                for path, payload in (("/interrupt", {"prompt_id": pid}), ("/queue", {"delete": [pid]})):
                    try:
                        http("POST", path, payload, timeout=10)
                    except Exception:
                        pass
                try:
                    hh = http("GET", "/history/%s" % pid, timeout=10)
                    if pid in hh and (hh[pid].get("status") or {}).get("completed"):
                        _save_output(hh[pid], out_path, c)
                        base_info.update({"status": "success", "elapsed_s": round(time.time() - t0, 1),
                                          "out_path": out_path})
                        return base_info
                except Exception:
                    pass
                base_info.update({"status": "skipped_timeout", "elapsed_s": round(el, 1),
                                  "error": "timeout_%ss" % timeout})
                return base_info
            try:
                hist = http("GET", "/history/%s" % pid, timeout=10)
                net_down_since = None
            except Exception as e:
                if net_down_since is None:
                    net_down_since = time.time()
                elif time.time() - net_down_since > SERVER_LOST_GRACE:
                    base_info.update({"status": "error", "elapsed_s": round(el, 1),
                                      "error": "server_lost: %s" % str(e)[:300]})
                    return base_info
                continue
            if pid in hist:
                st = hist[pid].get("status") or {}
                if st.get("completed"):
                    _save_output(hist[pid], out_path, c)
                    base_info.update({"status": "success", "elapsed_s": round(time.time() - t0, 1),
                                      "out_path": out_path})
                    say("完成 %.1fs → %s" % (base_info["elapsed_s"], out_path))
                    return base_info
                if st.get("status_str") == "error":
                    detail = json.dumps([m for m in (st.get("messages") or [])
                                         if m and m[0] == "execution_error"] or st, ensure_ascii=False)[:600]
                    base_info.update({"status": "error", "elapsed_s": round(el, 1), "error": detail})
                    return base_info
            else:
                # 不在历史里：确认还在不在队列。服务被重启/队列被清空时 prompt 会静默消失，
                # 连续两次都查不到就判丢失，避免空等到超时（调用方会自动重提一次）。
                try:
                    in_queue = pid in _queue_ids(timeout=10)
                except Exception:
                    in_queue = True
                lost_streak = 0 if in_queue else lost_streak + 1
                if lost_streak >= 2:
                    say("prompt 丢失（不在 ComfyUI 队列与历史中，服务可能被重启或队列被清空）")
                    base_info.update({"status": "error", "elapsed_s": round(el, 1),
                                      "error": "prompt_lost: 任务已不在 ComfyUI 队列与历史中（服务被重启或队列被清空）"})
                    return base_info
    finally:
        if not keep_server:
            try:
                stop_server(log=say)  # 队列仍有任务在跑/排队时 stop_server 会自动跳过
            except Exception as e:
                say("停止服务失败（可手动 local_image_backend.py stop）：%s" % e)


def generate(prompt, out_path, width=1216, height=688, seed=None, timeout=None,
             model=None, keep_server=False, log=None, retries=1):
    """本机生成一张图并保存到 out_path。

    返回 {"status": "success"|"skipped_timeout"|"error", "elapsed_s", "seed", "width", "height",
          "model", "out_path", "error"?, "server_started"?}；不抛异常（除参数错由调用方校验）。
    服务被并行会话重启/队列被清空导致 prompt 丢失时，自动重提一次（retries=1）。
    """
    say = log or (lambda *a: None)
    c = cfg()
    p = probe()
    if not p["available"]:
        return {"status": "error", "error": "local_ai_unavailable: " + "；".join(p["reasons"]),
                "reasons": p["reasons"], "elapsed_s": 0.0}
    prompt = (prompt or "").strip()
    if not prompt:
        return {"status": "error", "error": "empty_prompt", "elapsed_s": 0.0}
    w, h = snap_size(width, height)
    model = model if model in MODELS else c["model"]
    seed = int(seed) if seed is not None else random.randrange(0, 2 ** 32 - 1)
    timeout = int(timeout if timeout is not None else c["timeout"])
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    base = re.sub(r"[^\w\-]+", "_", os.path.splitext(os.path.basename(out_path))[0])[:48] or "img"
    t_all = time.time()
    res = {}
    attempts = max(0, int(retries)) + 1
    for i in range(attempts):
        prefix = "%s/%s_%d" % (SUBFOLDER, base, int(time.time()))
        remaining = timeout if i == 0 else max(1.0, timeout - (time.time() - t_all))
        res = _generate_once(prompt, out_path, w, h, seed, model, prefix, c,
                             remaining, timeout, keep_server, say)
        err = str(res.get("error") or "")
        transient = res.get("status") == "error" and err.startswith(_TRANSIENT_ERRORS)
        if not transient or i >= attempts - 1 or (time.time() - t_all) >= timeout:
            break
        say("生成中断（%s），重新提交一次" % err.split(":", 1)[0].split(" ")[0])
        time.sleep(min(2.0, max(0.05, c["poll"])))
    res["elapsed_s"] = round(time.time() - t_all, 1)
    return res

def _log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), file=sys.stderr, flush=True)


def _cli(argv=None):
    ap = argparse.ArgumentParser(description="anki-card-generator 本机离线绘图后端（ComfyUI · Qwen-Image-2.1 Turbo）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="只读探测本机模型是否可用（不启动服务）")
    sub.add_parser("status", help="只看服务是否在线")
    sub.add_parser("stop", help="停止本脚本拉起并记录的服务")
    rp = sub.add_parser("run", help="单独生成一张图（排查 / 人工出图）")
    rp.add_argument("--prompt", required=True)
    rp.add_argument("--out", required=True, help="输出 PNG 路径")
    rp.add_argument("--size", default="1216x688")
    rp.add_argument("--seed", type=int, default=None)
    rp.add_argument("--timeout", type=int, default=None)
    rp.add_argument("--keep-server", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "doctor":
        info = probe()
        info["timeout_s"] = cfg()["timeout"]
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "status":
        print(json.dumps({"url": cfg()["url"], "server_up": is_up()}, ensure_ascii=False))
        return 0
    if args.cmd == "stop":
        print(json.dumps(stop_server(log=_log), ensure_ascii=False))
        return 0
    m = re.fullmatch(r"(\d{3,4})[x×](\d{3,4})", args.size.strip().lower())
    if not m:
        print(json.dumps({"ok": False, "error": "size 需为 WxH，如 1216x688"}, ensure_ascii=False), file=sys.stderr)
        return 1
    res = generate(args.prompt, args.out, int(m.group(1)), int(m.group(2)),
                   seed=args.seed, timeout=args.timeout, keep_server=args.keep_server, log=_log)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("status") == "success" else (2 if res.get("status") == "skipped_timeout" else 1)


if __name__ == "__main__":
    sys.exit(_cli())