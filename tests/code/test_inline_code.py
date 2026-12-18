#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识卡内嵌示例代码 + 共享 CSS 版本化的回归测试。

运行：
  python3 -m unittest discover -s tests/code -p "test_*.py"
"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import anki_import      # noqa: E402
import card_format      # noqa: E402
import check_cards      # noqa: E402
import inline_code      # noqa: E402


class TestAlignVersioning(unittest.TestCase):
    """共享排版规范升级后，旧样式要能被整段替换（旧的实现是「有标记就跳过」）。"""

    def test_rebase_replaces_old_block(self):
        old = "body{}.card{}" + "\n\n" + card_format.ALIGN_BANNER + " 旧版 */\n.x{color:red}"
        new = card_format.rebase_align(old)
        self.assertTrue(new.startswith("body{}.card{}"))
        self.assertNotIn(".x{color:red}", new)          # 旧规范段被丢弃
        self.assertEqual(card_format.split_align(new)[1], card_format.align_css())
        self.assertIn("white-space: pre !important", new)  # 单行代码，避免误匹配旧注释
        self.assertEqual(new.count(card_format.ALIGN_BANNER), 1)

    def test_rebase_is_idempotent(self):
        once = card_format.with_align_css("body{}")
        twice = card_format.with_align_css(once)
        self.assertEqual(once, twice)

    def test_align_state(self):
        align = card_format.align_css()
        self.assertEqual(anki_import.align_state(align), "current")
        self.assertEqual(anki_import.align_state(align + "\n/* 手工追加 */"), "stale")
        self.assertEqual(anki_import.align_state(""), "missing")


class TestInlineCodeChecks(unittest.TestCase):
    def run_checks(self, card):
        warnings, stats = [], {"cards": 0, "with_annotation": 0, "with_output": 0,
                               "avg_lines": 0, "_lines": 0, "max_line": 0}
        check_cards.inline_code_checks(card, "K-1", lambda c, k, m: warnings.append(c), stats)
        return warnings, stats

    def test_clean_card_has_no_warning(self):
        card = {"type": "qa", "front": "int 几位？",
                "back": '<ul><li>32 位</li><li>-2^31 ~ 2^31-1</li></ul>'
                        '<pre class="code">int i = 3;   // 32 位整数\n// 输出：3</pre>'}
        w, st = self.run_checks(card)
        self.assertEqual(w, [])
        self.assertEqual(st["cards"], 1)
        self.assertEqual(st["with_annotation"], 1)
        self.assertEqual(st["with_output"], 1)

    def test_flags_wide_line_and_missing_annotation(self):
        card = {"type": "qa", "front": "演示？",
                "back": "<ul><li>a</li><li>b</li></ul>"
                        '<pre class="code">System.out.println("' + "x" * 60 + '");</pre>'}
        w, _ = self.run_checks(card)
        self.assertIn("code_inline_wide", w)
        self.assertIn("code_no_annotation", w)
        self.assertIn("code_no_output", w)

    def test_flags_legacy_out_block_and_unbalanced_brace(self):
        card = {"type": "qa", "front": "演示？",
                "back": "<ul><li>a</li><li>b</li></ul>"
                        '<pre class="code">void f() {</pre><pre class="out">ok</pre>'}
        w, _ = self.run_checks(card)
        self.assertIn("code_out_legacy", w)
        self.assertIn("code_brace_unbalanced", w)

    def test_type_code_is_skipped(self):
        card = {"type": "code", "front": "这段？", "code": "const a = 1",
                "back": "<ul><li>a</li><li>b</li></ul>"}
        w, st = self.run_checks(card)
        self.assertEqual(w, [])
        self.assertEqual(st["cards"], 0)


class TestInlineCodeTool(unittest.TestCase):
    def test_merge_out_blocks_into_comment(self):
        text = ('<ul><li>x</li></ul><pre class="code">int a = 1 / 0;</pre>'
                '<pre class="out">Exception in thread "main"\n/ by zero</pre>')
        new, n = inline_code.merge_out_blocks(text)
        self.assertEqual(n, 1)
        self.assertNotIn('<pre class="out"', new)
        self.assertIn("// 输出：Exception in thread", new)
        self.assertIn("//      / by zero", new)

    def test_inject_is_idempotent_and_matches_front(self):
        cards = [{"type": "qa", "front": "变量为什么要声明类型？",
                  "back": "<ul><li>a</li><li>b</li></ul>"},
                 {"type": "cloze", "text": "{{c1::byte}} 是 8 位", "extra": "判据"}]
        bank = {"变量为什么要声明类型？": {"code": "int n = 10;  // 声明"},
                "{{c1::byte}} 是 8 位": {"code": "byte b = 1;  // 8 位"}}
        r1 = inline_code.inject(cards, bank)
        self.assertEqual(r1["injected"], 2)
        self.assertIn('<pre class="code">int n = 10;', cards[0]["back"])
        self.assertIn('<pre class="code">byte b = 1;', cards[1]["extra"])
        r2 = inline_code.inject(cards, bank)
        self.assertEqual(r2["injected"], 0)
        self.assertEqual(r2["skipped"], 2)

    def test_load_bank_nested_py(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "b.py")
            with open(p, "w", encoding="utf-8") as f:
                f.write('BANK = {"01": {"Q1?": {"code": "int a = 1;"}, '
                        '"Q2?": {"code": "int b = 2;", "replace": True}}}\n')
            flat, files, dup = inline_code.load_bank(d)
        self.assertEqual(len(flat), 2)
        self.assertTrue(flat["Q2?"]["replace"])
        self.assertEqual(dup, [])

    def test_stats_counts_no_code_cards(self):
        cards = [{"type": "qa", "front": "Q1?", "back": "<ul><li>a</li><li>b</li></ul>"},
                 {"type": "qa", "front": "Q2?",
                  "back": '<ul><li>a</li><li>b</li></ul><pre class="code">int a = 1;  // x\n// 输出：1</pre>'}]
        s = inline_code.stats(cards)
        self.assertEqual(s["cards"], 2)
        self.assertEqual(s["with_code"], 1)
        self.assertEqual(s["coverage"], 50.0)
        self.assertEqual(s["annotation_rate"], 100.0)


if __name__ == "__main__":
    unittest.main()
