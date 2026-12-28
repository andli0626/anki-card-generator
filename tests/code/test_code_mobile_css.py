#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码块手机可读性的回归测试（不启动浏览器）。

守住 2026-12-14 修掉的线上 bug：共享规范末尾一度写成
`white-space: pre-wrap !important` + `overflow-x: hidden !important`，
而逐行 span 又是 `white-space: pre`，结果长行既不折行也不能横滑，直接被裁在右边界。
现在口径是「单行 + 块内横滑 + 行号 sticky 贴左」，本测试防止再被折行规则覆盖回去。

覆盖：
  - 所有样式（style.css + _align.css 拼接后）的 `pre.code` 不含 hidden / pre-wrap
  - 至少存在 `overflow-x: auto`，逐行 `.cl/.lc` 为 `white-space: pre`
  - card_format.render_code_block 产出 pre.code，且不带内联 white-space
  - mobile_check.card_html 会把 type=code 的代码字段一起渲染（否则代码卡等于没验收）

运行：
  python3 -m unittest discover -s tests/code -p "test_*.py"
"""

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)

import card_format   # noqa: E402
import mobile_check  # noqa: E402

STYLE_DIRS = ("classic", "paper", "cornell", "code", "dark")
PRE_BLOCK = re.compile(r"pre\.code\s*\{[^}]*\}", re.S)


def combined_css(style):
    path = os.path.join(SKILL, "styles", style, "style.css")
    with open(path, encoding="utf-8") as f:
        css = card_format.with_align_css(f.read())
        return card_format.with_code_css(css)


class CodeBlockCssTest(unittest.TestCase):
    def test_no_clipping_rules_in_any_style(self):
        for style in STYLE_DIRS:
            css = combined_css(style)
            blocks = PRE_BLOCK.findall(css)
            self.assertTrue(blocks, "样式 %s 没有 pre.code 规则" % style)
            for block in blocks:
                self.assertNotIn("overflow-x: hidden", block,
                                 "%s 的 pre.code 又把横滑裁掉了：%s" % (style, block[:80]))
                self.assertNotIn("white-space: pre-wrap", block,
                                 "%s 的 pre.code 又改回折行：%s" % (style, block[:80]))
            self.assertIn("overflow-x: auto", css,
                          "%s 缺少块内横滑（overflow-x: auto）" % style)

    def test_line_spans_do_not_wrap(self):
        css = combined_css("paper")
        for sel in ("pre.code .cl", "pre.code .lc"):
            m = re.search(re.escape(sel) + r"\s*\{[^}]*\}", css)
            self.assertIsNotNone(m, "缺少 %s 规则" % sel)
            self.assertIn("white-space: pre", m.group(0))

    def test_generic_pre_keeps_single_line(self):
        # 没有 class=code 的 pre（旧卡/手写 <pre>）也可能带长行；
        # Anki 自带 CSS 是 pre-wrap，必须显式压回单行，否则永远滑不动。
        css = combined_css("paper")
        # 选择器组可能扩展更多同类目标（如 .q pre、裸 pre），按单个选择器解析而非整条字符串精确匹配
        blocks = []
        for m in re.finditer(r"([^{}]+)\{([^}]*)\}", css):
            sels = {s.strip() for s in m.group(1).split(",")}
            if {".card pre", ".a pre", ".back pre"}.issubset(sels):
                blocks.append(m.group(2))
        self.assertTrue(blocks, "缺少同时覆盖 .card pre / .a pre / .back pre 的通用 pre 规则")
        for block in blocks:
            self.assertIn("white-space: pre", block)
            self.assertIn("overflow-x: auto", block)

    def test_line_block_gets_intrinsic_width(self):
        # block 默认占满容器宽，长行只是溢出可见，scrollWidth 不增长 → 滑不动。
        # 逐行块必须撑到内容宽度，min-width:100% 保证短行仍铺满。
        css = combined_css("paper")
        m = re.search(r"pre\.code \.cl\s*\{[^}]*\}", css)
        self.assertIsNotNone(m, "缺少 pre.code .cl 规则")
        self.assertIn("width: max-content", m.group(0))
        self.assertIn("min-width: 100%", m.group(0))

    def test_line_number_is_sticky(self):
        css = combined_css("paper")
        m = re.search(r"pre\.code \.ln\s*\{[^}]*\}", css)
        self.assertIsNotNone(m, "缺少行号槽规则")
        self.assertIn("position: sticky", m.group(0))
        self.assertIn("left: 0", m.group(0))


class MobileCheckHarnessTest(unittest.TestCase):
    def test_parse_diag_tolerates_style_attr(self):
        dom = '<div id="diag" style="display: none;">{"vp":390,"overflow":[]}</div>'
        self.assertEqual(mobile_check.parse_diag(dom)["vp"], 390)

    def test_shot_args_carry_page_url(self):
        args = mobile_check.shot_args("/tmp/a.png", 390, 600, "/tmp/cards.html")
        self.assertIn("file:///tmp/cards.html", args)
        self.assertIn("--screenshot=/tmp/a.png", args)


class RenderTest(unittest.TestCase):
    CARD = {
        "type": "code",
        "front": "PriorityQueue 怎么分别做出最小堆和最大堆？",
        "back": "<ul><li>默认是最小堆</li></ul>",
        "code": "Queue<Integer> min = new PriorityQueue<>();\nSystem.out.println(min.poll());",
        "code_lang": "java",
        "code_ref": "code/HeapDemo.java:5-6",
        "code_notes": [{"ln": 5, "note": "默认按自然顺序排，poll 出最小值"}],
    }

    def test_render_code_block_has_no_inline_white_space(self):
        html = card_format.render_code_block(self.CARD)
        self.assertIn('class="code' + 'block"', html)
        self.assertIn('<pre class="code">', html)
        self.assertNotIn("white-space", html)

    def test_mobile_check_renders_code_field(self):
        html = mobile_check.card_html(self.CARD)
        self.assertIn('<pre class="code">', html)
        self.assertIn("PriorityQueue", html)
        # 高亮会把函数名包成 token span，比对纯文本时去掉标签
        self.assertIn("System.out.println", re.sub(r"<[^>]+>", "", html))

    def test_mobile_check_skips_code_for_qa(self):
        qa = {"type": "qa", "front": "问题", "back": "答案",
              "code": "int a = 1;", "code_ref": "Demo.java:1"}
        self.assertNotIn('<pre class="code">', mobile_check.card_html(qa))


if __name__ == "__main__":
    unittest.main()
