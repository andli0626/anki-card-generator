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
        # PAPER_SHA 只针对 AnkiHub 同步的 styles/paper/style.css 本体；
        # load_style 额外追加了 _align.css 与 _code.css 叠加层，不能直接拿拼接结果算哈希。
        raw = Path(card_render.__file__).resolve().parent.parent / "styles" / "paper" / "style.css"
        css = raw.read_text(encoding="utf-8")
        self.assertEqual(anki_restyle.PAPER_SHA, hashlib.sha1(css.encode("utf-8")).hexdigest()[:8])
        loaded = card_render.load_style("paper")[0]
        self.assertIn(card_format.CODE_CSS_BANNER, loaded)


# 当前 paper 样式直接验收（不拿 2026-12-25 历史 patch 往现代样式上打，也不调用外部 patch 命令）。
import hashlib
from pathlib import Path
import re
import tempfile
from unittest.mock import patch

import card_format
import style_matrix

ROOT = Path(__file__).resolve().parents[2]
PATCH = ROOT / "references/paper-reading-c.patch"


def _last_rule_declarations(css, selector, prop):
    """取去除注释后、指定选择器规则块里最后一次出现的某属性值（不含 @media 内块也不漏掉）。"""
    clean = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    pattern = re.compile(re.escape(selector) + r"\s*\{([^}]*)\}")
    values = []
    for m in pattern.finditer(clean):
        for decl in m.group(1).split(";"):
            if ":" not in decl:
                continue
            k, v = decl.split(":", 1)
            if k.strip() == prop:
                values.append(v.strip())
    return values


class PaperReadingStyleTest(unittest.TestCase):
    """验收当前 styles/paper/style.css 的真实叠加结果，而非历史补丁切片。"""

    @classmethod
    def setUpClass(cls):
        cls.css = (ROOT / "styles/paper/style.css").read_text(encoding="utf-8")

    def test_current_paper_css_self_contained_and_fingerprint(self):
        self.assertTrue(card_format.is_self_contained(self.css))
        self.assertEqual(card_format.with_align_css(self.css), self.css)
        import anki_restyle
        self.assertEqual(hashlib.sha1(self.css.encode("utf-8")).hexdigest()[:8],
                         anki_restyle.PAPER_SHA)

    def test_final_serif_questions_and_readable_answer_size(self):
        # 最终层（AnkiHub 微调层）覆盖掉中间 v2 的无衬线/19px：断言最后一条 font-family 生效值
        q_fonts = _last_rule_declarations(self.css, ".q, .front, .question, .stem", "font-family")
        self.assertTrue(q_fonts, "缺题干字体规则")
        self.assertIn("Songti SC", q_fonts[-1])
        a_sizes = _last_rule_declarations(self.css, ".a, .back, .answer", "font-size")
        self.assertTrue(a_sizes, "缺答案字号规则")
        px = float(a_sizes[-1].replace("px", "").strip())
        self.assertGreaterEqual(px, 16.0, "最终答案字号不应被压到 16px 以下")

    def test_external_font_imports_absent(self):
        self.assertNotIn("@import", self.css)
        self.assertNotIn("@font-face", self.css)

    def test_code_geometry_sources_and_night_mode_are_preserved(self):
        self.assertIn("display: block; width: max-content; min-width: 100%", self.css)
        self.assertIn("font-size: inherit; line-height: inherit", self.css)
        self.assertIn("white-space: pre !important", self.css)
        self.assertIn("position: sticky", self.css)
        self.assertIn(".nightMode pre.code .ln", self.css)
        self.assertIn(".nightMode .enum-mark, .nightMode .enum-lead", self.css)
        self.assertIn(".meta .cat, .meta .date", self.css)
        self.assertIn("word-break: normal; overflow-wrap: anywhere", self.css)
        self.assertNotIn("line-clamp", self.css)

    def test_historical_patch_kept_only_for_legacy_baseline(self):
        patch_text = PATCH.read_text(encoding="utf-8")
        self.assertIn("paper-reading-c:", patch_text)
        self.assertIn("styles/paper/style.css", patch_text)
        self.assertTrue(patch_text.startswith("--- ") or "\n--- " in patch_text[:400],
                       "历史补丁应为标准 unified diff 文本，仅供旧基线人工追溯")


class MatrixPatchArgumentsTest(unittest.TestCase):
    def test_custom_patch_and_theme_are_forwarded(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "preview"
            argv = ["style_matrix.py", "--patch-file", str(PATCH), "--themes", "paper", "--out", str(out)]
            with patch.object(sys, "argv", argv), patch.object(style_matrix, "run_patch", return_value=0) as run:
                self.assertEqual(style_matrix.main(), 0)
            run.assert_called_once_with(PATCH.resolve(), out.resolve(), "chrome", ["paper"])

    def test_unpatched_matrix_remains_supported(self):
        with patch.object(sys, "argv", ["style_matrix.py", "--themes", "paper"]), \
             patch.object(style_matrix, "run", return_value=0) as run:
            self.assertEqual(style_matrix.main(), 0)
        run.assert_called_once_with(None, "chrome", ["paper"])

    def test_legacy_patch_flag_remains_supported(self):
        with patch.object(sys, "argv", ["style_matrix.py", "--patch"]), \
             patch.object(style_matrix, "run_patch", return_value=0) as run:
            self.assertEqual(style_matrix.main(), 0)
        self.assertEqual(run.call_args.args[0], (ROOT / "references/anki-themes.patch").resolve())

    def test_source_validation_accepts_plain_source_spans(self):
        self.assertIn("root.querySelectorAll('.meta .src')", style_matrix.DIAG)
        self.assertNotIn("querySelectorAll('details.source').length!==6", style_matrix.DIAG)
        self.assertIn("card.classList.toggle('nightMode',night)", style_matrix.DIAG)


if __name__ == "__main__":
    unittest.main()