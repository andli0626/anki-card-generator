#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""信息条「来源」渲染回归：不再输出空的 <details> 折叠块。

背景：2026-12-25 截图反馈卡背出现一行空的 ▶ 与空白虚线块。根因是 meta_html 把
来源包进 `<details class="source"><summary>…</summary></details>`（里面没有可展开
内容），旧版 paper CSS 又把 .src 的 span 设为 block 并套了页脚虚线样式，导致
「空箭头 + 两条虚线」。修复：来源直接输出 <span class="src">，CSS 保留旧包兼容
并隐藏空 details 的折叠箭头。

运行：
  python3 -m unittest discover -s tests/cards -p "test_*.py"
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import card_render  # noqa: E402


class TestMetaSource(unittest.TestCase):
    def test_source_is_plain_span_not_empty_details(self):
        html = card_render.meta_html(
            {"category": "设计器国际化", "source": "wiki/a.md §场景说明"}, "2026-12-25 17:38")
        self.assertNotIn("<details", html)
        self.assertNotIn("<summary", html)
        self.assertIn('<span class="src">来源：wiki/a.md §场景说明</span>', html)
        self.assertIn("分类：设计器国际化", html)
        self.assertIn("生成：2026-12-25 17:38", html)

    def test_empty_source_emits_no_source_line(self):
        for card in ({"source": ""}, {"source": "   "}, {}):
            html = card_render.meta_html(card, "2026-12-25 17:38")
            self.assertNotIn("来源：", html)
            self.assertNotIn('class="src"', html)

    def test_with_source_false_hides_source(self):
        html = card_render.meta_html({"source": "wiki/a.md"}, "2026-12-25 17:38", with_source=False)
        self.assertNotIn("来源：", html)
        self.assertNotIn("<details", html)

    def test_source_is_html_escaped(self):
        html = card_render.meta_html({"source": "a<b>.md & §x"}, "")
        self.assertIn("来源：a&lt;b&gt;.md &amp; §x", html)
        self.assertNotIn("<details", html)

    def test_prepared_back_has_no_details(self):
        cfg = {"generated_at": "2026-12-25 17:38", "cards": [{
            "type": "qa", "category": "登录设计器", "source": "wiki/a.md §场景说明",
            "front": "登录设计器支持哪些登录方式？",
            "back": "<ul><li>账号密码</li><li>短信验证码</li></ul>",
        }]}
        prepared, _sources, _missing, _at = card_render.prepare(
            cfg, os.path.dirname(os.path.abspath(__file__)), with_media=False)
        back = prepared[0]["back"]
        self.assertNotIn("<details", back)
        self.assertIn('<span class="src">来源：wiki/a.md §场景说明</span>', back)


class TestPaperCssCompat(unittest.TestCase):
    def test_old_details_no_box_and_no_arrow(self):
        css = card_render.load_style("paper")[0]
        self.assertIn(".meta details.source { margin: 0; padding: 0; border: 0; }", css)
        self.assertIn(".meta details.source > summary { list-style: none; cursor: default; }", css)
        self.assertIn(".meta details.source > summary::-webkit-details-marker { display: none; }", css)
        self.assertIn(".meta details.source > summary .src { display: inline; }", css)

    def test_restyle_paper_sha_matches_source_css(self):
        import hashlib
        import anki_restyle
        css = card_render.load_style("paper")[0]
        self.assertEqual(anki_restyle.PAPER_SHA, hashlib.sha1(css.encode("utf-8")).hexdigest()[:8])


if __name__ == "__main__":
    unittest.main()