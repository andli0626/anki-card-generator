#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""local_image_backend 对外 CLI 契约与「禁止跨技能源码双写」边界测试。"""
import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import local_image_backend as lib  # noqa: E402


class ImageBackendCliContractTest(unittest.TestCase):
    def _call(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = lib._cli(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_doctor_status_stop_json_and_exit_codes(self):
        with mock.patch.object(lib, "probe", return_value={"available": False, "reasons": ["disabled"]}):
            rc, out, _ = self._call(["doctor"])
        self.assertEqual(rc, 0)
        data = json.loads(out)
        self.assertIs(data["available"], False)
        self.assertEqual(data["reasons"], ["disabled"])
        self.assertIn("timeout_s", data)

        with mock.patch.object(lib, "is_up", return_value=True):
            rc, out, _ = self._call(["status"])
        self.assertEqual(rc, 0)
        st = json.loads(out)
        self.assertIs(st["server_up"], True)
        self.assertIn("url", st)

        with mock.patch.object(lib, "stop_server", return_value={"stopped": False, "reason": "queue_busy"}):
            rc, out, _ = self._call(["stop"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["reason"], "queue_busy")

    def test_run_exit_codes_and_stdout_json_contract(self):
        cases = [
            ({"status": "success", "out_path": "/tmp/x.png", "elapsed_s": 1.2}, 0),
            ({"status": "skipped_timeout", "error": "timeout", "elapsed_s": 900.0}, 2),
            ({"status": "error", "error": "local_ai_unavailable: x", "elapsed_s": 0.0}, 1),
        ]
        for payload, want_rc in cases:
            with mock.patch.object(lib, "generate", return_value=payload) as gen:
                rc, out, _ = self._call(["run", "--prompt", "一只猫", "--out", "/tmp/x.png", "--size", "1216x688", "--seed", "7"])
            self.assertEqual(rc, want_rc)
            last = out.strip().splitlines()[-1]
            got = json.loads(last)
            self.assertEqual(got["status"], payload["status"])
            # generate 入参位置：prompt, out, width, height
            self.assertEqual(gen.call_args.args[:4], ("一只猫", "/tmp/x.png", 1216, 688))

    def test_bad_size_rejected_before_generate(self):
        with mock.patch.object(lib, "generate") as gen:
            rc, _out, err = self._call(["run", "--prompt", "x", "--out", "o.png", "--size", "16:9"])
        self.assertEqual(rc, 1)
        gen.assert_not_called()
        self.assertFalse(json.loads(err)["ok"])

    def test_subprocess_cli_help_lists_stable_subcommands(self):
        env = dict(os.environ, ANKI_LOCAL_IMAGE_DISABLE="1", PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([sys.executable, str(ROOT / "scripts/local_image_backend.py"), "--help"],
                           capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        for sub in ("doctor", "status", "stop", "run"):
            self.assertIn(sub, r.stdout)

    def test_no_cross_skill_manual_dual_write_mandate_or_path_coupling(self):
        doc = (lib.__doc__ or "")
        self.assertNotIn("改一处要同步另一处", doc)
        ref_text = (ROOT / "references/topic-illustrations.md").read_text(encoding="utf-8")
        self.assertNotIn("与 `local-image-gen` 技能同源", ref_text)
        # scripts/ 下任何代码都不得硬编码外部 local-image-gen 目录路径
        for py in (ROOT / "scripts").glob("*.py"):
            text = py.read_text(encoding="utf-8")
            self.assertNotIn("local-image-gen/scripts", text, py.name)
            self.assertNotIn(".user_skills/local-image-gen", text, py.name)


if __name__ == "__main__":
    unittest.main()
