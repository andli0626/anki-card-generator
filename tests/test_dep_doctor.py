#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dep_doctor.py CLI 契约测试：--help 可用、JSON 结构完整、缺项探测正确。"""

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "dep_doctor.py"


class DepDoctorContractTest(unittest.TestCase):
    def test_help_exits_zero(self):
        p = subprocess.run([sys.executable, str(SCRIPT), "--help"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, "dep_doctor.py --help 应退出 0")
        self.assertIn("--json", p.stdout)

    def test_json_output_structure(self):
        p = subprocess.run([sys.executable, str(SCRIPT), "--json"],
                           capture_output=True, text=True, timeout=120)
        data = json.loads(p.stdout)
        for key in ("python_packages", "optional_python_packages", "binaries",
                    "missing_required", "hints", "requirements_file"):
            self.assertIn(key, data)
        self.assertEqual(data["requirements_file"], "requirements.txt")
        # 与 requirements.txt 对齐：六个必选 Python 包必须全部被探测
        for pkg in ("genanki", "pillow", "pypdf", "pyyaml", "numpy", "playwright"):
            self.assertIn(pkg, data["python_packages"], "dep_doctor 未探测必选包 " + pkg)

    def test_exit_code_reflects_missing_required(self):
        p = subprocess.run([sys.executable, str(SCRIPT), "--json"],
                           capture_output=True, text=True, timeout=120)
        data = json.loads(p.stdout)
        if data["missing_required"]:
            self.assertEqual(p.returncode, 1, "有必选缺项时应退出 1")
            self.assertTrue(data["hints"], "缺项时必须给出安装建议")
        else:
            self.assertEqual(p.returncode, 0)

    def test_probe_python_reports_missing_module(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import dep_doctor
        found, missing = dep_doctor.probe_python({"__no_such_module_xyz__": "no-such-pkg"})
        self.assertFalse(found["no-such-pkg"])
        self.assertEqual(missing, ["no-such-pkg"])


if __name__ == "__main__":
    unittest.main()
