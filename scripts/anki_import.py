#!/usr/bin/env python3
"""把 .apkg 直接导入本机 Anki（AnkiConnect，127.0.0.1:8765）。

用法：
  python3 anki_import.py --ping                          # 检查 Anki 是否在跑、插件是否就绪
  python3 anki_import.py --install-addon [--launch]      # 安装 AnkiConnect（需用户同意后再跑）
  python3 anki_import.py --import deck.apkg --deck "主题::子牌组" --expect 10
  python3 anki_import.py --import deck.apkg --deck "主题::子牌组" --sync-styling
  python3 anki_import.py --import deck.apkg --deck "主题::子牌组" --no-sync   # 只导入不同步
  python3 anki_import.py --sync-only --deck "主题::子牌组"                    # 只同步已导入笔记
  python3 anki_import.py --sync-only --dry-run                               # 只看未同步笔记数
  python3 anki_import.py --apkg deck.apkg --check-only --deck "主题::子牌组" --expect 10

导入默认做「内容级校验」（--no-content-check 可关）：张数对 ≠ 内容对，
必须逐条比对笔记字段、模型 CSS、配图媒体，防止「导入成功但界面还是旧样式」。
校验全部通过后默认触发 AnkiWeb/同步服务同步（含媒体），并用本地只读状态确认
笔记的 usn 已归零（--no-sync 关闭）。

退出码：0 成功 / 2 连接不上 / 3 导入失败 / 4 张数或层级校验不符 / 5 内容级校验不符
       / 6 同步失败。
"""

import argparse
from collections import Counter
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import verify_apkg

# 默认 8765；本机 AnkiConnect 若改过端口，可用 ANKICONNECT_URL 或 ANKICONNECT_PORT 覆盖
URL = os.environ.get("ANKICONNECT_URL") or (
    "http://127.0.0.1:%s" % os.environ.get("ANKICONNECT_PORT", "8765"))
ADDON_ID = "2055492159"
ADDON_SRC = "https://codeload.github.com/FooSoft/AnkiConnect/zip/refs/heads/master"
# styles/_align.css 的头部标记；模型 CSS 里没有它就说明左对齐/编号逐行没生效
CSS_MARKER = "全局共享排版规范"
# 共享规范段的第一行（整段追加在 CSS 末尾，可据此整段替换成新版）
CSS_BANNER = "/* 全局共享排版规范"
# 自包含样式（paper-sheet）的首行标记：自带排版与手机端规则，不需要 _align.css
SELF_CONTAINED_MARKER = "/* paper-sheet"
ALIGN_CSS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "styles", "_align.css")
SYNC_TIMEOUT = 600


def addon_dir():
    return os.path.expanduser("~/Library/Application Support/Anki2/addons21/%s" % ADDON_ID)


def addon_installed():
    return os.path.isfile(os.path.join(addon_dir(), "__init__.py"))


def call(action, timeout=30, **params):
    body = json.dumps({"action": action, "version": 6, "params": params}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    if data.get("error"):
        raise RuntimeError("%s: %s" % (action, data["error"]))
    return data.get("result")


def ping():
    try:
        ver = call("version", timeout=3)
        return {"ok": True, "api_version": ver, "addon_installed": addon_installed(),
                "addon_dir": addon_dir()}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e), "addon_installed": addon_installed(),
                "addon_dir": addon_dir(),
                "hint": ("Anki 没开：先 open -a Anki 再重试" if addon_installed()
                         else "插件未装：征得用户同意后跑 --install-addon")}


def install_addon():
    work = tempfile.mkdtemp(prefix="ankiconnect-")
    zpath = os.path.join(work, "ac.zip")
    urllib.request.urlretrieve(ADDON_SRC, zpath)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(work)
    src = os.path.join(work, "anki-connect-master", "plugin")
    if not os.path.isdir(src):
        raise SystemExit("下载包里没有 plugin/ 目录，检查上游结构")
    dst = addon_dir()
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    shutil.rmtree(work, ignore_errors=True)
    return {"installed": True, "dir": dst, "next": "重启 Anki（可加 --launch 自动重启）"}


def quit_anki():
    """优雅退出 Anki。osascript 常被自动化权限拦截（-10004），
    改用 SIGTERM 让 Qt 应用自行保存退出。"""
    import signal
    out = subprocess.run(["pgrep", "-f", "aqt.run()"], capture_output=True, text=True)
    pids = [int(p) for p in out.stdout.split() if p.strip().isdigit()]
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.time() + 20
    while time.time() < deadline:
        still = subprocess.run(["pgrep", "-f", "aqt.run()"], capture_output=True, text=True)
        if not still.stdout.strip():
            return True
        time.sleep(1)
    return False


def launch_and_wait(timeout=60):
    quit_anki()
    time.sleep(1)
    subprocess.run(["open", "-a", "Anki"], check=False)
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(2)
        try:
            if call("version", timeout=2) >= 6:
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def deck_stats(deck):
    stats = call("getDeckStats", decks=[deck]) or {}
    for v in stats.values():
        return v
    return {}


def verify(deck, expect=None, repair=True):
    out = {"deck": deck}
    if not deck:
        out["decks_total"] = len(call("deckNames") or [])
        return out
    st = deck_stats(deck)
    out["direct_total"] = st.get("total_in_deck")
    out["new"] = st.get("new_count")
    out["name"] = st.get("name")
    # deck:"父牌组" 在 Anki 查询里包含其全部 :: 子牌组；
    # 多子牌组包传父名时，这才是期望总数。getDeckStats 只统计该 deck 自身。
    safe_deck = deck.replace('"', '\\"')
    cards = call("findCards", query='deck:"%s"' % safe_deck) or []
    out["deck_total"] = len(cards)

    # 层级可见性：genanki 只写完整名，父牌组条目缺失会导致主界面整支不显示，
    # 而卡片数与 AnkiConnect 查询都正常——必须在导入后单独校验。
    names = set(call("deckNames") or [])
    parts = deck.split("::")
    needed = ["::".join(parts[:i]) for i in range(1, len(parts))]
    missing = [p for p in needed if p not in names]
    out["parent_decks_needed"] = needed
    out["parent_decks_missing"] = missing
    if missing:
        if repair:
            for parent in missing:
                call("createDeck", deck=parent)
            out["parent_decks_repaired"] = missing
            out["parent_decks_missing"] = []
        else:
            out["mismatch"] = "父牌组缺失，主界面看不到：%s" % ", ".join(missing)

    if expect is not None and out.get("deck_total") != expect:
        out["mismatch"] = "期望 %s 张，实际 %s 张" % (expect, out.get("deck_total"))
    return out


def read_apkg(apkg):
    """解包 apkg，抽出内容级校验的基准：笔记字段、模型 CSS、媒体引用。"""
    tmp = tempfile.mkdtemp(prefix="apkg-inspect-")
    try:
        with zipfile.ZipFile(apkg) as z:
            names = z.namelist()
            z.extractall(tmp)
        con = sqlite3.connect(os.path.join(tmp, "collection.anki2"))
        cur = con.cursor()
        models = json.loads(cur.execute("select models from col").fetchone()[0])
        css_by_name = {m["name"]: m.get("css", "") for m in models.values()}
        rows = cur.execute("select flds,mid from notes").fetchall()
        flds = [r[0] for r in rows]
        used_models = sorted({models[str(r[1])]["name"] for r in rows
                              if str(r[1]) in models})
        n_cards = cur.execute("select count(*) from cards").fetchone()[0]
        con.close()
        media_json = {}
        if "media" in names:
            try:
                media_json = json.loads(
                    open(os.path.join(tmp, "media"), encoding="utf-8").read() or "{}")
            except (ValueError, OSError):
                pass
        all_fields = "\n".join(flds)
        return {
            "notes": len(flds), "cards": n_cards,
            "flds": flds, "flds_set": set(flds),
            "css_by_name": css_by_name, "model_names": used_models,
            "media_files": sorted(str(v) for v in media_json.values()),
            "img_refs": sorted(set(re.findall(r'<img[^>]+src="([^"]+)"', all_fields))),
            "abs_paths": re.findall(r"(?:/Users/|file:///|[A-Za-z]:\\)", all_fields),
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def content_check(apkg, deck, expect=None, sample=6):
    """导入后的内容级硬闸门：字段、CSS、渲染、媒体、绝对路径逐项比对。

    只靠 getDeckStats/findCards 会漏掉最隐蔽的故障：包导进去了，
    但本机模型还是旧 CSS（居中）、字段没更新、图片悬空。
    """
    pkg = read_apkg(apkg)
    out = {"apkg": os.path.basename(apkg), "deck": deck,
           "pkg_notes": pkg["notes"], "pkg_cards": pkg["cards"]}
    problems = []

    nids = call("findNotes", query='deck:"%s"' % deck) or []
    infos = call("notesInfo", notes=nids) if nids else []
    ank_flds = []
    for n in infos:
        items = sorted(n["fields"].items(), key=lambda kv: kv[1]["order"])
        ank_flds.append("\x1f".join(v["value"] for _, v in items))
    cards = call("findCards", query='deck:"%s"' % deck) or []
    out["anki_notes"] = len(ank_flds)
    out["anki_cards"] = len(cards)

    expected, actual = Counter(pkg["flds"]), Counter(ank_flds)
    missing = sum((expected - actual).values())
    extra = sum((actual - expected).values())
    out["fields_missing_in_anki"] = missing
    out["fields_unexpected_in_anki"] = extra
    if missing or extra:
        problems.append("字段不一致：缺少 %d 条，多出 %d 条（含重复笔记）" % (missing, extra))
    if expect is None:
        expect = pkg["cards"]
    if out["anki_cards"] != expect:
        problems.append("卡片数期望 %d，实际 %d" % (expect, out["anki_cards"]))

    # 模型 CSS：本机同 id/同名的旧模型不会被 apkg 自动覆盖，必须单独确认
    css_report = {}
    for name in pkg["model_names"]:
        try:
            st = call("modelStyling", modelName=name)["css"]
            _base, block = split_align(st)
            self_contained = SELF_CONTAINED_MARKER in _base
            state = "self-contained" if self_contained else align_state(block)
            expected_base = split_align(pkg["css_by_name"][name])[0]
            if norm_css(_base) != norm_css(expected_base):
                problems.append("模型「%s」主题与包内不一致，请核对本地自定义样式" % name)
            css_report[name] = {"len": len(st), "shared": (CSS_MARKER in st) or self_contained,
                                "shared_version": state,
                                "left_rules": st.count("text-align: left !important")}
            if state == "missing":
                problems.append("模型「%s」CSS 缺共享排版规范（仍会居中/编号不逐行），用 --sync-styling 修复" % name)
            elif state == "stale":
                problems.append("模型「%s」的共享排版规范是旧版本（缺断词/代码块折行等新规则），"
                                "用 --sync-styling 更新" % name)
        except Exception as e:  # noqa: BLE001
            css_report[name] = {"error": str(e)}
            # 常见根因：包内 model.id 与本机某套模型撞车，Anki 复用了旧模型名，
            # 于是「新名字」查不到。这里顺手把本牌组实际用的模型名报出来。
            actual = []
            try:
                cids = call("findCards", query="deck:%s" % deck)[:5]
                if cids:
                    actual = sorted({c.get("modelName") for c in (call("cardsInfo", cards=cids) or [])
                                     if c.get("modelName")})
            except Exception:  # noqa: BLE001
                actual = []
            hint = ""
            if actual:
                hint = ("；本牌组实际用的是「%s」——多半是包内 model.id 与本机同 id 模型撞车，"
                        "给本专题换一个独立 model.id 后重出包" % " / ".join(actual))
            problems.append("读不到模型「%s」的 CSS：%s%s" % (name, e, hint))
    out["css"] = css_report

    # 字段里的渲染标记 + 实际卡片渲染出的 CSS
    all_flds = "\n".join(ank_flds)
    out["render"] = {"figure": all_flds.count('class="figure"'),
                     "enum_item": all_flds.count("enum-item"),
                     "typetag": all_flds.count("typetag")}
    if pkg["img_refs"] and not out["render"]["figure"]:
        problems.append("包里有配图，但本机笔记字段里没有 .figure（配图没生效）")
    rendered = []
    for cid in cards[:sample]:
        try:
            ci = (call("cardsInfo", cards=[cid]) or [{}])[0]
            rendered.append({
                "card": cid,
                "css_shared": (CSS_MARKER in (ci.get("css") or ""))
                              or (SELF_CONTAINED_MARKER in (ci.get("css") or "")),
                "question_has_figure": 'class="figure"' in (ci.get("question") or ""),
            })
        except Exception as e:  # noqa: BLE001
            rendered.append({"card": cid, "error": str(e)})
    out["rendered_sample"] = rendered
    if rendered and not all(x.get("css_shared") for x in rendered):
        problems.append("实际渲染的卡片 CSS 不含共享排版规范（左对齐不会生效）")

    # 媒体落地：字段引用了图，但 collection.media 里没有 = 破图
    media_dir = call("getMediaDirPath") or ""
    miss_media = [x for x in pkg["img_refs"]
                  if media_dir and not os.path.isfile(os.path.join(media_dir, x))]
    out["media"] = {"referenced": len(pkg["img_refs"]), "missing": miss_media}
    if miss_media:
        problems.append("图片引用了但 collection.media 里没有：%s" % ", ".join(miss_media[:5]))
    out["abs_paths"] = len(pkg["abs_paths"])
    if pkg["abs_paths"]:
        problems.append("字段里残留绝对路径 %d 处（换机即破图）" % len(pkg["abs_paths"]))

    out["problems"] = problems
    out["ok"] = not problems
    return out


def split_align(css):
    """拆成 (样式自身部分, 共享规范段)；共享规范永远追加在末尾。"""
    css = css or ""
    i = css.find(CSS_BANNER)
    if i < 0:
        return css, ""
    return css[:i], css[i:]


def norm_css(text):
    """比对用的归一化：去行尾空白、空行折叠、首尾去空白。"""
    lines = [ln.rstrip() for ln in (text or "").replace("\r\n", "\n").split("\n")]
    return "\n".join([ln for ln in lines if ln.strip()]).strip()


def align_state(block):
    """共享规范段的版本状态：missing / stale / current。"""
    if not os.path.isfile(ALIGN_CSS):
        return "unknown"
    if not (block or "").strip():
        return "missing"
    with open(ALIGN_CSS, encoding="utf-8") as f:
        want = norm_css(f.read())
    return "current" if norm_css(block) == want else "stale"


def sync_styling(apkg, dry_run=False):
    """把当前 _align.css 推到本机同名模型。

    规范段按整段替换（不是「有就跳过」）：`_align.css` 升级后，
    已经拼过旧规范的模型也能拿到新规则（断词、代码块折行、安全区等）。
    样式自身部分（用户自定义 CSS）保持不动。
    """
    if not os.path.isfile(ALIGN_CSS):
        return {"error": "找不到 %s" % ALIGN_CSS}
    with open(ALIGN_CSS, encoding="utf-8") as f:
        align = f.read()
    pkg = read_apkg(apkg)
    added, updated, skipped = [], [], []
    for name in pkg["model_names"]:
        try:
            cur = call("modelStyling", modelName=name)["css"]
        except Exception as e:  # noqa: BLE001
            skipped.append({"name": name, "reason": "模型不存在或读不到：%s" % e})
            continue
        base, block = split_align(cur)
        if SELF_CONTAINED_MARKER in base:
            skipped.append({"name": name, "reason": "自包含样式（paper-sheet），无需追加共享规范"})
            continue
        state = align_state(block)
        if state == "current":
            skipped.append({"name": name, "reason": "已是当前版本"})
            continue
        if "var(--page)" in align and "--page:" not in base:
            skipped.append({"name": name, "reason": "旧主题缺少配色变量，须人工核对完整 CSS 与模板"})
            continue
        new_css = base.rstrip() + "\n\n" + align
        if not dry_run:
            call("updateModelStyling", model={"name": name, "css": new_css})
        (added if state == "missing" else updated).append(name)
    return {"fixed": added + updated, "added": added, "updated": updated,
            "skipped": skipped, "dry_run": dry_run}


def _unicase(a, b):
    a, b = a.casefold(), b.casefold()
    return (a > b) - (a < b)


def profile_db_path():
    """当前 profile 的 collection.anki2（只读核对同步状态用）。"""
    try:
        media_dir = call("getMediaDirPath", timeout=5) or ""
    except Exception:  # noqa: BLE001
        media_dir = ""
    if media_dir:
        candidate = os.path.join(os.path.dirname(media_dir), "collection.anki2")
        if os.path.isfile(candidate):
            return candidate
    try:
        import anki_profile
        profiles = anki_profile.find_profiles()
        try:
            active = call("getActiveProfile", timeout=5)
        except Exception:  # noqa: BLE001
            active = None
        for name, db in profiles:
            if active and name == active:
                return db
        if profiles:
            return profiles[0][1]
    except Exception:  # noqa: BLE001
        pass
    return None


def deck_ids_for(deck):
    """牌组名 → id 列表；父牌组包含全部 :: 子牌组。"""
    mapping = call("deckNamesAndIds") or {}
    prefix = deck + "::"
    return [int(v) for k, v in mapping.items() if k == deck or k.startswith(prefix)]


def read_sync_state(deck=None, db_path=None):
    """只读查询上次同步时间与未同步笔记数（usn = -1）。

    用 URI mode=ro 打开，Anki 正在运行时也能读到 WAL 最新状态且不会改库。
    """
    path = db_path or profile_db_path()
    state = {"db": path, "deck": deck}
    if not path or not os.path.isfile(path):
        state["error"] = "找不到 collection.anki2，无法核对同步状态"
        return state
    try:
        ids = deck_ids_for(deck) if deck else None
        if deck and not ids:
            state["error"] = "找不到牌组：%s" % deck
            return state
        uri = "file:%s?mode=ro" % urllib.parse.quote(os.path.abspath(path))
        con = sqlite3.connect(uri, uri=True, timeout=5)
        try:
            con.create_collation("unicase", _unicase)
            ls = con.execute("select ls from col").fetchone()[0]
            if deck:
                marks = ",".join("?" * len(ids))
                pending = con.execute(
                    "select count(distinct n.id) from notes n join cards c on c.nid = n.id "
                    "where n.usn = -1 and c.did in (%s)" % marks, ids).fetchone()[0]
            else:
                pending = con.execute("select count(*) from notes where usn = -1").fetchone()[0]
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        state["error"] = "读取同步状态失败：%s" % e
        return state
    state["pending_notes"] = pending
    state["last_sync_ms"] = ls
    state["last_sync"] = (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ls / 1000.0))
                          if ls else None)
    return state


def sync_error_hint(message):
    msg = message or ""
    low = msg.lower()
    if "authenticationrequired" in low or "auth not configured" in low or "authentication" in low:
        return "Anki 还没登录同步账号：先在 Anki 里登录 AnkiWeb（或自建同步服务）并手动同步一次"
    if "too large" in low or "过大" in msg or "314572800" in msg:
        return ("集合超过 AnkiWeb 300MB 上限：先跑 scripts/anki_optimize.py --check，"
                "必要时 --compress --merge-models --yes，再重试 --sync-only")
    if "检查数据库" in msg or "check database" in low or "integrity" in low:
        return "库需要检查：在 Anki 里点「工具 → 检查数据库」后再重试 --sync-only"
    if ("full sync" in low or "全量同步" in msg or "out of sync" in low
            or "clock" in low):
        return "需要全量同步：在 Anki 窗口按提示选择「上传到 AnkiWeb」，完成后再重试 --sync-only"
    if "timeout" in low or "timed out" in low:
        return ("等待同步超时：检查网络；若 Anki 弹出全量同步选择框，"
                "请在 Anki 窗口选择「上传到 AnkiWeb」或取消")
    return "检查网络和 Anki 同步账号；也可在 Anki 手动点同步查看完整报错"


def sync_server(deck=None, dry_run=False, timeout=SYNC_TIMEOUT, db_path=None):
    """触发 AnkiWeb/同步服务同步，并核对未同步笔记是否归零。"""
    before = read_sync_state(deck, db_path)
    out = {"deck": deck, "dry_run": bool(dry_run), "before": before}
    if dry_run:
        out.update({"ok": not before.get("error"), "synced": False, "would_sync": True})
        if before.get("error"):
            out["error"] = before["error"]
        return out
    started = time.time()
    try:
        call("sync", timeout=timeout)
    except Exception as e:  # noqa: BLE001
        msg = str(e) or e.__class__.__name__
        out.update({"ok": False, "synced": False, "error": msg,
                    "hint": sync_error_hint(msg)})
        return out
    after = read_sync_state(deck, db_path)
    problems = []
    verified = None
    if after.get("error"):
        out["verify_warning"] = after["error"]
    else:
        verified = after.get("pending_notes") == 0
        if not verified:
            scope = ("牌组「%s」" % deck) if deck else "本地库"
            problems.append("同步调用返回成功，但%s仍有 %d 条笔记未同步（usn=-1）"
                            % (scope, after.get("pending_notes")))
    out.update({"ok": not problems, "synced": True,
                "duration_s": round(time.time() - started, 1),
                "after": after, "verified": verified, "problems": problems})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ping", action="store_true")
    ap.add_argument("--install-addon", action="store_true")
    ap.add_argument("--launch", action="store_true", help="安装后自动重启 Anki 并等端口")
    ap.add_argument("--import", "--apkg", dest="apkg")
    ap.add_argument("--deck", default=None)
    ap.add_argument("--expect", type=int, default=None)
    ap.add_argument("--check-only", action="store_true",
                    help="不导入，只跑导入后内容级校验（复核已导入的牌组）")
    ap.add_argument("--no-content-check", action="store_true",
                    help="跳过内容级校验（只查张数与牌组层级）")
    ap.add_argument("--sync-styling", action="store_true",
                    help="把当前 _align.css 整段推到本机同名模型（旧版本会被替换，修复旧 CSS 残留）")
    ap.add_argument("--no-sync", action="store_true",
                    help="导入校验通过后不自动同步到 AnkiWeb/同步服务")
    ap.add_argument("--sync-only", action="store_true",
                    help="不导入不校验，只触发同步并核对未同步笔记归零（可配合 --deck 限定范围）")
    ap.add_argument("--dry-run", action="store_true",
                    help="只读预演，不导入、不安装，配合 --sync-styling 可查看待更新模型")
    args = ap.parse_args()

    if args.sync_only and (args.apkg or args.check_only):
        ap.error("--sync-only 不能与 --import/--apkg/--check-only 同用")

    if args.ping:
        r = ping()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(0 if r["ok"] else 2)

    if args.install_addon and (args.check_only or args.dry_run):
        ap.error("只读模式不能安装插件或重启 Anki")
    if args.install_addon:
        r = install_addon()
        if args.launch:
            r["ready"] = launch_and_wait()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(0 if (not args.launch or r.get("ready")) else 2)

    if args.sync_only:
        p = ping()
        if not p["ok"]:
            print(json.dumps(p, ensure_ascii=False, indent=2))
            sys.exit(2)
        r = sync_server(deck=args.deck, dry_run=args.dry_run)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(0 if r.get("ok") else 6)

    if args.apkg:
        apkg = os.path.abspath(os.path.expanduser(args.apkg))
        if not os.path.isfile(apkg):
            raise SystemExit("apkg 不存在：%s" % apkg)
        if args.dry_run and not args.check_only:
            result = {"dry_run": True, "apkg": apkg, "imported": False,
                      "would_sync": not args.no_sync}
            if args.sync_styling:
                result["styling_sync"] = sync_styling(apkg, dry_run=True)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        if not args.check_only:
            checked = verify_apkg.verify(apkg, args.expect, args.deck)
            if not checked["ok"]:
                raise SystemExit("导入前验包失败：" + "；".join(checked["problems"]))
        p = ping()
        if not p["ok"]:
            print(json.dumps(p, ensure_ascii=False, indent=2))
            sys.exit(2)

        if args.check_only:
            if not args.deck:
                raise SystemExit("--check-only 需要 --deck 指定牌组")
            r = content_check(apkg, args.deck, args.expect)
            print(json.dumps({"ok": r["ok"], "content_check": r},
                             ensure_ascii=False, indent=2))
            sys.exit(0 if r["ok"] else 5)

        try:
            ok = call("importPackage", timeout=120, path=apkg)
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2))
            sys.exit(3)
        out = {"ok": bool(ok), "apkg": apkg}
        if ok and args.sync_styling:
            out["styling_sync"] = sync_styling(apkg, dry_run=args.dry_run)
        if ok and args.deck:
            out["verify"] = verify(args.deck, args.expect)
            if out["verify"].get("mismatch"):
                print(json.dumps(out, ensure_ascii=False, indent=2))
                sys.exit(4)
            if not args.no_content_check:
                out["content_check"] = content_check(apkg, args.deck, args.expect)
                if not out["content_check"]["ok"]:
                    print(json.dumps(out, ensure_ascii=False, indent=2))
                    sys.exit(5)
        if ok and not args.no_sync:
            out["sync"] = sync_server(deck=args.deck)
            if not out["sync"]["ok"]:
                print(json.dumps(out, ensure_ascii=False, indent=2))
                sys.exit(6)
        elif ok:
            out["sync"] = {"skipped": True, "reason": "--no-sync"}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        sys.exit(0 if out["ok"] else 3)

    ap.print_help()


if __name__ == "__main__":
    main()
