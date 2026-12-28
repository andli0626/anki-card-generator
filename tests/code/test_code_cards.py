#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码示例卡与单文件应用扫描的回归测试。

运行：
  python3 -m unittest discover -s tests/code -p "test_*.py"
  # 或从技能根跑全量
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import card_format          # noqa: E402
import check_cards          # noqa: E402
import code_scan            # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "app.html")


def fixture_text():
    with open(FIXTURE, encoding="utf-8") as f:
        return f.read()


class TestSingleFileScan(unittest.TestCase):
    def setUp(self):
        self.text = fixture_text()
        self.map = code_scan.scan_single_html(self.text, "app.html")

    def test_vendored_block_detected_and_skipped(self):
        kinds = [s["kind"] for s in self.map["sections"]]
        self.assertIn("vendored", kinds)
        vend = self.map["vendored"]
        self.assertEqual(len(vend), 1)
        self.assertIn("Three.js", vend[0]["reason"])
        # 应用脚本行数里不能含 3D 库那一段
        self.assertLess(self.map["app_loc"], self.map["total_lines"])

    def test_routes_two_syntaxes(self):
        keys = [r["key"] for r in self.map["routes"]]
        self.assertIn("dashboard", keys)
        self.assertIn("device-list", keys)
        self.assertEqual(self.map["counts"]["routes"], 2)

    def test_state_objects_and_keys(self):
        names = {o["name"]: o for o in self.map["state_objects"]}
        self.assertIn("S", names)
        self.assertIn("role", names["S"]["keys"])
        self.assertIn("CONF", names)
        self.assertIn("title", names["CONF"]["keys"])
        self.assertGreaterEqual(names["CONF"]["end_line"], names["CONF"]["line"] + 3)

    def test_functions_and_ui_helpers(self):
        funcs = {f["name"] for f in self.map["functions"]}
        self.assertIn("render", funcs)
        self.assertIn("renderShell", funcs)
        ui = {f["name"] for f in self.map["ui_helpers"]}
        self.assertIn("chip", ui)
        self.assertIn("can", ui)

    def test_boot_hooks(self):
        events = {h["event"] for h in self.map["boot_hooks"]}
        self.assertIn("DOMContentLoaded", events)
        self.assertIn("hashchange", events)

    def test_long_single_line_in_app_is_not_vendor(self):
        """业务代码里偶发超长 base64/内联 SVG，不应整块当压缩库跳过。"""
        body = self.text.replace(
            'const IMG = "data:image/png;base64,AAAA__LONG_LINE_PLACEHOLDER__";',
            'const IMG = "data:image/png;base64,' + ("A" * 8000) + '";')
        m = code_scan.scan_single_html(body, "app.html")
        self.assertEqual(len(m["vendored"]), 1)   # 只有 Three.js 那段
        self.assertIn("render", {f["name"] for f in m["functions"]})


class TestCodeBlockRender(unittest.TestCase):
    CARD = {
        "type": "code",
        "front": "页面怎么渲染？",
        "code": "function render() {\n  if (!S.logged) return;\n  ⋮\n  $('#app').innerHTML = r.render();\n}",
        "code_lang": "javascript",
        "code_ref": "app.html:20-24",
        "code_notes": [{"line": 21, "text": "未登录直接短路"}],
        "back": "<ol><li>整页重绘</li><li>再同步外壳</li></ol>",
    }

    def test_line_numbers_and_skip(self):
        html = card_format.render_code_block(self.CARD)
        self.assertIn('<span class="ln">20</span>', html)
        # 重点行带 data-n（CSS 用它显示序号圆标），行号文本保持不变
        self.assertIn('<span class="ln" data-n="1">21</span>', html)
        self.assertIn("省略 1 行", html)
        # 省略 1 行后顺延到 23
        self.assertIn('<span class="ln">23</span>', html)
        self.assertIn("app.html:20-24", html)

    def test_escaping(self):
        card = dict(self.CARD, code="const t = `<b>${x}</b>`;", code_ref="a.js:1")
        html = card_format.render_code_block(card)
        self.assertIn("&lt;b&gt;", html)
        self.assertNotIn("<b>${x}</b>", html)

    def test_notes_anchor(self):
        html = card_format.render_code_notes(self.CARD)
        self.assertIn('codenote-ln">L21<', html)
        self.assertIn("未登录直接短路", html)

    def test_with_code_block_only_for_code_type(self):
        front, back = card_format.with_code_block(self.CARD, "Q", "A")
        self.assertIn("codeblock", front)
        self.assertTrue(back.startswith('<div class="codenotes">'))
        qa = dict(self.CARD, type="qa")
        front2, back2 = card_format.with_code_block(qa, "Q", "A")
        self.assertEqual((front2, back2), ("Q", "A"))

    def test_skip_count_syntax(self):
        card = dict(self.CARD, code="a();\n⋮3\nb();", code_ref="x.js:10")
        html = card_format.render_code_block(card)
        self.assertIn("省略 3 行", html)
        self.assertIn('<span class="ln">10</span>', html)
        self.assertIn('<span class="ln">14</span>', html)


class TestSnippetVerify(unittest.TestCase):
    SRC = [
        "function render() {",
        "  LungReader.unmount();",
        "  if (!S.logged) return;",
        "  $('#view').innerHTML = r.render();",
        "}",
    ]

    def test_lines_strip_skip_and_blank(self):
        got = check_cards.snippet_lines("a\n\n⋮\nb\n")
        self.assertEqual(got, ["a", "b"])

    def test_match_ok(self):
        ok, detail = check_cards.verify_snippet(
            "function render() {\n  ⋮\n  $('#view').innerHTML = r.render();\n}",
            self.SRC, 1, 5)
        self.assertTrue(ok, detail)

    def test_mismatch_reports_nearest(self):
        ok, detail = check_cards.verify_snippet("function renderMe() {", self.SRC, 1, 5)
        self.assertFalse(ok)
        self.assertIn("找不到", detail)
        self.assertIn("function render()", detail)

    def test_out_of_order_fails(self):
        ok, _ = check_cards.verify_snippet("} \nfunction render() {", self.SRC, 1, 5)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
