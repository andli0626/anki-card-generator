#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本机离线绘图后端（local_image_backend.py）单元测试。

覆盖：
  - snap_size 对齐 16 倍数并限制 512–1536
  - build_workflow 节点齐全（模型/CLIP/VAE/采样器 6 步 cfg 1.0/宽高/seed）
  - probe：目录缺失 / 模型缺失 / 被 ANKI_LOCAL_IMAGE_DISABLE 禁用 / 模型齐 + 可拉起 → available
  - generate：成功取图写盘、超时中断跳过（skipped_timeout）、server 启动失败 → error

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import local_image_backend as lib  # noqa: E402


def _make_fake_comfy(tmp):
    """在 tmp 下造一套假的 ComfyUI 目录（只放空文件，不启动任何进程）。"""
    root = tmp / "ComfyUI"
    comfy = root / "ComfyUI"
    (comfy / "models" / "diffusion_models").mkdir(parents=True)
    (comfy / "models" / "text_encoders").mkdir(parents=True)
    (comfy / "models" / "vae").mkdir(parents=True)
    (comfy / "main.py").write_text("# fake", encoding="utf-8")
    venv_bin = comfy / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "python").write_text("#!/bin/sh\n", encoding="utf-8")
    for _, p in lib.model_files({
        "model": "turbo_int8",
        "comfy_dir": str(comfy),
    }):
        Path(p).write_bytes(b"stub")
    (comfy / "output" / "anki_local").mkdir(parents=True)
    return root, comfy


class LocalBackendProbeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root, self.comfy = _make_fake_comfy(self.tmp)
        self.env = {
            "ANKI_LOCAL_IMAGE_ROOT": str(self.root),
            "ANKI_LOCAL_IMAGE_URL": "http://127.0.0.1:9",
            "ANKI_LOCAL_IMAGE_MODEL": "turbo_int8",
            "ANKI_LOCAL_IMAGE_DISABLE": "",
        }
        self.env_patch = mock.patch.dict(os.environ, self.env, clear=False)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def test_snap_size(self):
        self.assertEqual(lib.snap_size(1200, 900), (1200, 896))
        self.assertEqual(lib.snap_size(100, 100), (512, 512))
        self.assertEqual(lib.snap_size(2000, 1000), (1536, 992))
        for w, h in (lib.snap_size(1216, 688), lib.snap_size(999, 777)):
            self.assertEqual(w % 16, 0)
            self.assertEqual(h % 16, 0)
            self.assertTrue(512 <= w <= 1536 and 512 <= h <= 1536)

    def test_build_workflow(self):
        task = {"positive": "一只熊猫", "negative": "", "width": 1200, "height": 896,
                "seed": 42, "steps": 6, "cfg": 1.0, "model": "turbo_int8"}
        wf = lib.build_workflow(task, "anki_local/t_1")
        classes = {n["class_type"] for n in wf.values()}
        self.assertTrue({"UNETLoader", "CLIPLoader", "VAELoader", "CLIPTextEncode",
                         "EmptySD3LatentImage", "KSampler", "VAEDecode", "SaveImage"} <= classes)
        ks = [n for n in wf.values() if n["class_type"] == "KSampler"][0]["inputs"]
        self.assertEqual((ks["steps"], ks["cfg"], ks["seed"], ks["sampler_name"]), (6, 1.0, 42, "euler"))
        pos = [n for n in wf.values() if n["class_type"] == "CLIPTextEncode"][0]["inputs"]["text"]
        self.assertEqual(pos, "一只熊猫")
        lat = [n for n in wf.values() if n["class_type"] == "EmptySD3LatentImage"][0]["inputs"]
        self.assertEqual((lat["width"], lat["height"]), (1200, 896))
        unet = [n for n in wf.values() if n["class_type"] == "UNETLoader"][0]["inputs"]
        self.assertEqual(unet["unet_name"], lib.MODELS["turbo_int8"]["file"])

    def test_probe_available_can_start(self):
        with mock.patch.object(lib, "is_up", return_value=False), \
                mock.patch.object(lib, "_port_open", return_value=False):
            info = lib.probe()
        self.assertTrue(info["available"], info)
        self.assertTrue(info["model_ready"])
        self.assertTrue(info["can_start"])
        self.assertEqual(info["reasons"], [])
        self.assertEqual(info["generator"], lib.GENERATOR)

    def test_probe_server_up_without_venv_still_available(self):
        (self.comfy / ".venv" / "bin" / "python").unlink()
        with mock.patch.object(lib, "is_up", return_value=True):
            info = lib.probe()
        self.assertTrue(info["available"], info)
        self.assertTrue(info["server_up"])

    def test_probe_missing_model_unavailable(self):
        Path(lib.model_files()[0][1]).unlink()
        with mock.patch.object(lib, "is_up", return_value=False), \
                mock.patch.object(lib, "_port_open", return_value=False):
            info = lib.probe()
        self.assertFalse(info["available"])
        self.assertFalse(info["model_ready"])
        self.assertTrue(any("model_missing" in r for r in info["reasons"]), info["reasons"])

    def test_probe_missing_root_unavailable(self):
        os.environ["ANKI_LOCAL_IMAGE_ROOT"] = str(self.tmp / "nope")
        with mock.patch.object(lib, "is_up", return_value=False), \
                mock.patch.object(lib, "_port_open", return_value=False):
            info = lib.probe()
        self.assertFalse(info["available"])
        self.assertTrue(any("mount_missing" in r for r in info["reasons"]))

    def test_probe_disabled_by_env(self):
        os.environ["ANKI_LOCAL_IMAGE_DISABLE"] = "1"
        try:
            info = lib.probe()
        finally:
            os.environ["ANKI_LOCAL_IMAGE_DISABLE"] = ""
        self.assertFalse(info["available"])
        self.assertTrue(info["disabled"])
        self.assertTrue(any("disabled" in r for r in info["reasons"]))


class LocalBackendGenerateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root, self.comfy = _make_fake_comfy(self.tmp)
        self.env_patch = mock.patch.dict(os.environ, {
            "ANKI_LOCAL_IMAGE_ROOT": str(self.root),
            "ANKI_LOCAL_IMAGE_URL": "http://127.0.0.1:9",
            "ANKI_LOCAL_IMAGE_MODEL": "turbo_int8",
            "ANKI_LOCAL_IMAGE_POLL": "0.05",
            "ANKI_LOCAL_IMAGE_DISABLE": "",
        }, clear=False)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.avail = {"available": True, "reasons": [], "generator": lib.GENERATOR}

    def test_generate_success_copies_output(self):
        src = self.comfy / "output" / "anki_local" / "t_1_00001_.png"
        src.write_bytes(b"\x89PNG\r\n\x1a\n-fake")
        out = self.tmp / "out" / "a.png"
        calls = []

        def fake_http(method, path, payload=None, timeout=15, base=None):
            calls.append((method, path))
            if method == "POST" and path == "/prompt":
                return {"prompt_id": "pid-1"}
            if method == "GET" and path == "/history/pid-1":
                return {"pid-1": {"status": {"completed": True},
                                  "outputs": {"9": {"images": [{"filename": src.name,
                                                                 "subfolder": "anki_local"}]}}}}
            return {}

        with mock.patch.object(lib, "probe", return_value=self.avail), \
                mock.patch.object(lib, "ensure_server", return_value={"started": False, "reused": True}), \
                mock.patch.object(lib, "http", side_effect=fake_http):
            res = lib.generate("测试 prompt", str(out), width=1200, height=900, seed=7, timeout=30)
        self.assertEqual(res["status"], "success", res)
        self.assertEqual(res["seed"], 7)
        self.assertEqual((res["width"], res["height"]), (1200, 896))
        self.assertEqual(res["generator"], lib.GENERATOR)
        self.assertEqual(out.read_bytes(), b"\x89PNG\r\n\x1a\n-fake")
        task = [p for m, p in calls if m == "POST"][0]
        self.assertEqual(task, "/prompt")

    def test_generate_timeout_interrupts_and_skips(self):
        out = self.tmp / "out" / "b.png"
        calls = []

        def fake_http(method, path, payload=None, timeout=15, base=None):
            calls.append((method, path))
            if method == "POST" and path == "/prompt":
                return {"prompt_id": "pid-2"}
            if method == "GET" and path == "/history/pid-2":
                return {}
            return {}

        with mock.patch.object(lib, "probe", return_value=self.avail), \
                mock.patch.object(lib, "ensure_server", return_value={"started": False, "reused": True}), \
                mock.patch.object(lib, "http", side_effect=fake_http):
            res = lib.generate("测试 prompt", str(out), timeout=0.3, log=lambda *a: None)
        self.assertEqual(res["status"], "skipped_timeout", res)
        self.assertFalse(out.exists())
        posted = {p for m, p in calls if m == "POST"}
        self.assertIn("/interrupt", posted)
        self.assertIn("/queue", posted)

    def test_generate_error_when_server_start_fails(self):
        with mock.patch.object(lib, "probe", return_value=self.avail), \
                mock.patch.object(lib, "ensure_server", side_effect=RuntimeError("boom")):
            res = lib.generate("x", str(self.tmp / "c.png"), timeout=5)
        self.assertEqual(res["status"], "error")
        self.assertIn("server_start_failed", res["error"])

    def test_generate_unavailable_returns_error(self):
        with mock.patch.object(lib, "probe", return_value={"available": False, "reasons": ["disabled"]}):
            res = lib.generate("x", str(self.tmp / "d.png"))
        self.assertEqual(res["status"], "error")
        self.assertIn("local_ai_unavailable", res["error"])

    def test_generate_empty_prompt_returns_error(self):
        with mock.patch.object(lib, "probe", return_value=self.avail):
            res = lib.generate("   ", str(self.tmp / "e.png"))
        self.assertEqual(res["status"], "error")
        self.assertEqual(res["error"], "empty_prompt")

    def test_generate_prompt_lost_retries_once(self):
        """并行会话重启服务/清空队列导致 prompt 静默丢失：检测到后重提一次并成功。"""
        src = self.comfy / "output" / "anki_local" / "t_2_00001_.png"
        src.write_bytes(b"\x89PNG\r\n\x1a\n-fake")
        out = self.tmp / "out" / "lost.png"
        calls = []
        pids = []

        def fake_http(method, path, payload=None, timeout=15, base=None):
            calls.append((method, path))
            if method == "POST" and path == "/prompt":
                pid = "pid-%d" % (len(pids) + 1)
                pids.append(pid)
                return {"prompt_id": pid}
            if method == "GET" and path.startswith("/queue"):
                running = [[0, pids[-1]]] if pids and pids[-1] == "pid-1" else []
                return {"queue_running": [], "queue_pending": []}
            if method == "GET" and path == "/history/pid-1":
                return {}
            if method == "GET" and path == "/history/pid-2":
                return {"pid-2": {"status": {"completed": True},
                                  "outputs": {"9": {"images": [{"filename": src.name,
                                                                 "subfolder": "anki_local"}]}}}}
            return {}

        with mock.patch.object(lib, "probe", return_value=self.avail), \
                mock.patch.object(lib, "ensure_server", return_value={"started": False, "reused": True}), \
                mock.patch.object(lib, "http", side_effect=fake_http):
            res = lib.generate("测试 prompt", str(out), timeout=10, seed=9, log=lambda *a: None)
        self.assertEqual(res["status"], "success", res)
        self.assertEqual(pids, ["pid-1", "pid-2"])
        self.assertEqual(res["seed"], 9)
        self.assertEqual(out.read_bytes(), b"\x89PNG\r\n\x1a\n-fake")
        self.assertEqual(len([1 for m, p in calls if m == "POST" and p == "/prompt"]), 2)

    def test_generate_prompt_lost_without_retry_errors_fast(self):
        """retries=0 时连续两次查不到队列就判 prompt_lost，不必空等到超时。"""
        out = self.tmp / "out" / "lost2.png"

        def fake_http(method, path, payload=None, timeout=15, base=None):
            if method == "POST" and path == "/prompt":
                return {"prompt_id": "pid-1"}
            if method == "GET" and path == "/history/pid-1":
                return {}
            if method == "GET" and path == "/queue":
                return {"queue_running": [], "queue_pending": []}
            return {}

        with mock.patch.object(lib, "probe", return_value=self.avail), \
                mock.patch.object(lib, "ensure_server", return_value={"started": False, "reused": True}), \
                mock.patch.object(lib, "http", side_effect=fake_http):
            res = lib.generate("测试 prompt", str(out), timeout=60, retries=0, log=lambda *a: None)
        self.assertEqual(res["status"], "error")
        self.assertTrue(res["error"].startswith("prompt_lost"), res)
        self.assertLess(res["elapsed_s"], 5)
        self.assertFalse(out.exists())


class LocalBackendStopGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root, self.comfy = _make_fake_comfy(self.tmp)
        self.env_patch = mock.patch.dict(os.environ, {
            "ANKI_LOCAL_IMAGE_ROOT": str(self.root),
            "ANKI_LOCAL_IMAGE_URL": "http://127.0.0.1:9",
        }, clear=False)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.state_dir = self.tmp / "state"
        self.state_dir.mkdir()

    def _write_state(self, pid=4242):
        state = {"state_file": str(self.state_dir / "server.json")}
        Path(state["state_file"]).write_text(
            '{"pid": %d, "log": "x", "cmd": ["python", "main.py"]}' % pid, encoding="utf-8")
        return state

    def test_stop_server_skips_when_queue_busy(self):
        """并行会话还在排队/跑任务时，先完成的会话不得把服务停掉。"""
        self._write_state()
        c = lib.cfg()
        c["state_file"] = str(self.state_dir / "server.json")
        c["state_dir"] = str(self.state_dir)
        with mock.patch.object(lib, "cfg", return_value=c), \
                mock.patch.object(lib, "_pid_cmdline", return_value="python main.py --lowvram"), \
                mock.patch.object(lib, "queue_has_work", return_value=True), \
                mock.patch.object(lib.os, "kill") as kill:
            res = lib.stop_server(log=lambda *a: None)
        self.assertEqual(res, {"stopped": False, "reason": "busy", "pid": 4242})
        kill.assert_not_called()
        self.assertTrue(os.path.exists(c["state_file"]))

    def test_stop_server_stops_when_queue_idle(self):
        self._write_state()
        c = lib.cfg()
        c["state_file"] = str(self.state_dir / "server.json")
        c["state_dir"] = str(self.state_dir)
        cmdlines = iter(["python main.py --lowvram", ""] + [""] * 10)
        with mock.patch.object(lib, "cfg", return_value=c), \
                mock.patch.object(lib, "_pid_cmdline", side_effect=lambda pid: next(cmdlines, "")), \
                mock.patch.object(lib, "queue_has_work", return_value=False), \
                mock.patch.object(lib, "is_up", return_value=False), \
                mock.patch.object(lib.os, "kill") as kill:
            res = lib.stop_server(log=lambda *a: None)
        self.assertEqual(res, {"stopped": True, "pid": 4242})
        kill.assert_called_once()
        self.assertFalse(os.path.exists(c["state_file"]))

    def test_queue_has_work_true_when_queue_unreachable(self):
        with mock.patch.object(lib, "http", side_effect=RuntimeError("down")):
            self.assertTrue(lib.queue_has_work())


if __name__ == "__main__":
    unittest.main()