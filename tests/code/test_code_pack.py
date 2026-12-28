#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""code_pack 回归：目录/七维输入齐全、源码切片保留行号、凭据脱敏不泄原值、--only 与 --max-lines 生效。"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import code_pack  # noqa: E402
import code_profile as cp  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class CodePackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pack_test_")
        self.repo = os.path.join(self.tmp, "repo")
        write(os.path.join(self.repo, "app.json"), json.dumps({
            "pages": ["pages/index/index"], "tabBar": {"list": [{"text": "首页"}]}}))
        write(os.path.join(self.repo, "pages/index/index.js"),
              "const request = require('../../utils/config.js');\n"
              "function login() {\n"
              "  wx.request({url: '/api/login'});\n"
              "}\n")
        write(os.path.join(self.repo, "utils/config.js"),
              "const token = 'PACK_SECRET_123456';\n"
              "const host = 'http://192.168.1.50:8080/api';\n"
              "const isAutoProxy = true;\n"
              "const isDebugPanel = 1;\n")
        self.out = os.path.join(self.tmp, "theme", "plan", "context-pack")
        self.profile = cp.scan_profile(self.repo)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_pack_files_and_seven_dims(self):
        rep = code_pack.generate_pack(self.repo, self.out, theme="测试专题", profile=self.profile,
                                      max_files=3, max_lines=20)
        files = sorted(os.listdir(self.out))
        for name in ("00-scope.md", "01-tree.txt", "02-code-map.json", "03-excerpts",
                     "04-runtime", "05-constraints.md", "06-design-inputs.md", "redaction-report.json"):
            self.assertIn(name, files)
        scope = open(os.path.join(self.out, "00-scope.md"), encoding="utf-8").read()
        self.assertIn("测试专题", scope)
        self.assertIn("脱敏声明", scope)
        self.assertIn("app.json", open(os.path.join(self.out, "01-tree.txt"), encoding="utf-8").read())
        runtime = open(os.path.join(self.out, "04-runtime", "README.md"), encoding="utf-8").read()
        self.assertIn("page_live", runtime)
        self.assertIn("page_mock", runtime)
        constraints = open(os.path.join(self.out, "05-constraints.md"), encoding="utf-8").read()
        for word in ("功能：", "架构：", "代码：", "语法：", "库表：", "接口：", "逻辑：", "syntax_concept"):
            self.assertIn(word, constraints)
        design = open(os.path.join(self.out, "06-design-inputs.md"), encoding="utf-8").read()
        for word in ("① 功能", "② 架构", "③ 代码精讲", "④ 语法基础", "⑤ 库表", "⑥ 接口", "⑦ 逻辑"):
            self.assertIn(word, design)
        self.assertGreaterEqual(rep["redaction_count"], 2)
        self.assertGreaterEqual(len(rep["excerpts"]), 1)
        # 全目录不允许出现凭据/内网 IP 原值，报告也不含原值
        for dirpath, _, filenames in os.walk(self.out):
            for fn in filenames:
                text = open(os.path.join(dirpath, fn), encoding="utf-8", errors="ignore").read()
                self.assertNotIn("PACK_SECRET_123456", text, fn)
                self.assertNotIn("192.168.1.50", text, fn)
        report = json.load(open(os.path.join(self.out, "redaction-report.json"), encoding="utf-8"))
        self.assertTrue(report["redactions"])
        self.assertTrue(all("kind" in r and "file" in r for r in report["redactions"]))
        self.assertNotIn("PACK_SECRET_123456", json.dumps(report, ensure_ascii=False))

    def test_only_filter_and_line_number_truncation(self):
        rep = code_pack.generate_pack(self.repo, self.out, theme="裁剪", profile=self.profile,
                                      only=["utils"], max_files=1, max_lines=2)
        self.assertEqual(len(rep["excerpts"]), 1)
        ex = rep["excerpts"][0]
        self.assertEqual(ex["source_file"], "utils/config.js")
        self.assertTrue(ex["truncated"])
        self.assertEqual(ex["lines"], 2)
        text = open(os.path.join(self.out, "03-excerpts", ex["file"]), encoding="utf-8").read()
        self.assertIn("<redacted>", text)
        self.assertIn("<redacted-ip>", text)
        self.assertIn("    1  ", text)
        self.assertIn("    2  ", text)
        self.assertNotIn("isAutoProxy", text)  # 第 3 行被 max_lines 截掉
        tree = open(os.path.join(self.out, "01-tree.txt"), encoding="utf-8").read()
        self.assertIn("config.js", tree)
        self.assertNotIn("pages/", tree)


if __name__ == "__main__":
    unittest.main()