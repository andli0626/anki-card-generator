#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""code_scan 大仓/多工程边界回归：嵌套 Maven 子工程识别、--max-files 截断标记、--only 漏扫目录。

背景（宁企通多端工作区实测）：
  - 顶层 web/ 下是 9 个各自带 pom.xml 的 Maven 工程，原来整包成 1 个逻辑模块；
  - 17 万文件的大仓默认 --max-files 20000 截断后静默缺失 APP / web-emp / web-sfbsso 模块，
    JSON/MD 都没有截断提示。

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import code_scan  # noqa: E402


def write(path, text="package a;\npublic class A {}\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class NestedMavenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cs_nested_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_top_level_maven_and_nested_maven_dirs(self):
        write(os.path.join(self.tmp, "web-emp", "pom.xml"),
              "<project><parent><artifactId>x</artifactId></parent><artifactId>emp-open</artifactId></project>")
        for svc in ("svc-a", "svc-b"):
            write(os.path.join(self.tmp, "web", svc, "pom.xml"),
                  "<project><artifactId>%s</artifactId></project>" % svc)
        write(os.path.join(self.tmp, "web", "svc-a", "src", "A.java"))
        write(os.path.join(self.tmp, "web", "svc-b", "src", "B.java"))
        mods = code_scan.detect_modules(self.tmp, "demo")
        names = {n for _, n in mods}
        paths = {code_scan.rel(d, self.tmp) for d, _ in mods}
        self.assertIn("emp-open", names)       # 顶层 pom 仍按 artifactId
        self.assertIn("svc-a", names)          # 一级子目录的 pom 拆成独立模块
        self.assertIn("svc-b", names)
        self.assertIn("web/svc-a", paths)
        self.assertNotIn("web", names)         # 已被拆成子工程的父目录不再整包成一个模块

    def test_parent_with_pom_stays_single_module(self):
        write(os.path.join(self.tmp, "single", "pom.xml"), "<project><artifactId>single</artifactId></project>")
        write(os.path.join(self.tmp, "single", "child", "pom.xml"), "<project><artifactId>child</artifactId></project>")
        mods = code_scan.detect_modules(self.tmp, "demo")
        names = {n for _, n in mods}
        self.assertIn("single", names)
        self.assertNotIn("child", names)


class TruncationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cs_trunc_")
        for i in range(5):
            write(os.path.join(self.tmp, "app", "src", "M%d.java" % i),
                  "package a;\npublic class M%d {}\n" % i)
        self.out = os.path.join(self.tmp, "gen")
        self.exclude = [self.out, os.path.join(self.tmp, "anki")]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _scan(self, max_files, only=None):
        return code_scan.scan(self.tmp, "t", max_files, 512, 1800000000201, exclude_abs=self.exclude, only=only)

    def test_truncated_flag_and_md_warning(self):
        data = self._scan(2)
        self.assertTrue(data["truncated"])
        self.assertEqual(data["scanned_files"], 2)
        self.assertEqual(data["max_files"], 2)
        md = code_scan.md_report(data)
        self.assertIn("扫描已达 `--max-files` 上限", md)
        data2 = self._scan(50)
        self.assertFalse(data2["truncated"])
        self.assertEqual(data2["scanned_files"], 5)
        self.assertNotIn("扫描已达", code_scan.md_report(data2))

    def test_only_missing_reported(self):
        data = self._scan(100, only=["app", "not_here"])
        self.assertEqual(data["only_missing"], ["not_here"])
        self.assertIn("`not_here`", code_scan.md_report(data))
        self.assertEqual(self._scan(100, only=["app"])["only_missing"], [])

    def test_only_subpath_scopes_files(self):
        """--only 支持子路径：多端 war 工程只扫 src/main/java 时，不把 webapp 静态资源算进来。"""
        tmp = tempfile.mkdtemp(prefix="cs_subonly_")
        try:
            write(os.path.join(tmp, "web", "svc-a", "pom.xml"), "<project><artifactId>svc-a</artifactId></project>")
            write(os.path.join(tmp, "web", "svc-a", "src", "main", "java", "A.java"))
            write(os.path.join(tmp, "web", "svc-a", "src", "main", "webapp", "vendor.js"), "var a=1;\n" * 5)
            write(os.path.join(tmp, "web", "svc-a", "src", "main", "webapp", "page.js"), "var b=2;\n" * 5)
            out = os.path.join(tmp, "gen")
            data = code_scan.scan(tmp, "t", 100, 512, 1800000000201,
                                  exclude_abs=[out, os.path.join(tmp, "anki")],
                                  only=["web/svc-a/src/main/java"])
            self.assertFalse(data["truncated"])
            self.assertEqual(data["only_missing"], [])
            self.assertNotIn(".js", data["languages"])  # webapp 静态资源被裁掉
            mod = next(m for m in data["modules"] if m["name"] == "svc-a")
            self.assertEqual(mod["files"], 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)



class ProfileIntegrationTests(unittest.TestCase):
    """code_scan 默认集成 project_profile；--no-profile 保持旧行为（兼容开关）。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cs_profile_")
        write(os.path.join(self.tmp, "app.json"),
              json.dumps({"pages": ["pages/index/index"], "tabBar": {"list": [{"text": "首页"}]}}))
        write(os.path.join(self.tmp, "pages", "index", "index.js"),
              "const request = require('../../request/index.js');\n"
              "request({url: '/api/login'});\n")
        write(os.path.join(self.tmp, "request", "index.js"),
              "function request(opt) { return wx.request(opt); }\nmodule.exports = request;\n")
        write(os.path.join(self.tmp, "utils", "config.js"),
              "export const isAutoProxy = true;\nexport const token = 'SECRET_SCAN_123456';\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, out, *extra):
        buf, err = io.StringIO(), io.StringIO()
        argv = ["code_scan.py", "--root", self.tmp, "--out", out, "--theme", "测试"] + list(extra)
        with mock.patch.object(sys, "argv", argv), redirect_stdout(buf), redirect_stderr(err):
            code_scan.main()
        return buf.getvalue(), err.getvalue()

    def test_default_profile_embedded_and_written(self):
        out = os.path.join(self.tmp, "gen")
        buf, _ = self._run(out)
        d = json.loads(Path(os.path.join(out, "code-map.json")).read_text(encoding="utf-8"))
        prof = d["project_profile"]
        self.assertEqual(prof["project_type"], "mini_program")
        self.assertTrue(os.path.isfile(os.path.join(out, "project_profile.json")))
        self.assertTrue(os.path.isfile(os.path.join(out, "project_profile.md")))
        md = Path(os.path.join(out, "code-map.md")).read_text(encoding="utf-8")
        self.assertIn("工程类型与边界（project_profile）", md)
        self.assertIn("风险开关", md)
        self.assertIn("凭据/内网地址位置", md)
        summary = json.loads(buf) if buf.strip() else {}
        self.assertEqual(summary.get("project_type"), "mini_program")
        self.assertIn("project_profile_json", summary)
        raw = Path(os.path.join(out, "code-map.json")).read_text(encoding="utf-8")
        self.assertNotIn("SECRET_SCAN_123456", raw)

    def test_no_profile_compat(self):
        out = os.path.join(self.tmp, "gen2")
        self._run(out, "--no-profile")
        d = json.loads(Path(os.path.join(out, "code-map.json")).read_text(encoding="utf-8"))
        self.assertNotIn("project_profile", d)
        self.assertFalse(os.path.exists(os.path.join(out, "project_profile.json")))
        self.assertNotIn("project_profile", Path(os.path.join(out, "code-map.md")).read_text(encoding="utf-8"))

if __name__ == "__main__":
    unittest.main()