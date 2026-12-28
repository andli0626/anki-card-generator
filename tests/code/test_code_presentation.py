#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码呈现层回归：语法高亮、重点行/逐行注释/运行结果、样式叠加与代码截图挂载位。

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)

import card_format      # noqa: E402
import card_quality     # noqa: E402
import card_render      # noqa: E402
import code_highlight   # noqa: E402

STYLE_DIRS = ("classic", "paper", "cornell", "code", "dark")


class HighlightTest(unittest.TestCase):
    def test_escaping_and_plain(self):
        out = code_highlight.highlight_lines(["const t = `<b>${x}</b>`;"], "plain")[0]
        self.assertIn("&lt;b&gt;", out)
        self.assertNotIn("<b>", out)
        self.assertNotIn("tok-", out)

    def test_unknown_lang_generic_tokens(self):
        js = "\n".join(code_highlight.highlight_lines(
            ["// 注释", 'const s = "hi"; // tail', "let n = 42;"], ""))
        self.assertIn("tok-com", js)
        self.assertIn("tok-str", js)
        self.assertIn("tok-num", js)
        self.assertIn('"hi"', js)
        py = "\n".join(code_highlight.highlight_lines(["# c", "def f(x: int):", '    return "a" + 1'], "python"))
        self.assertIn("tok-kw", py)
        self.assertIn("tok-fn", py)
        self.assertIn("tok-str", py)

    def test_multiline_block_comment_state(self):
        lines = ["/* start", "still comment", "*/ const a = 1;"]
        out = code_highlight.highlight_lines(lines, "javascript")
        self.assertIn("tok-com", out[0])
        self.assertIn("tok-com", out[1])
        self.assertIn("tok-kw", out[2])

    def test_norm_lang_aliases(self):
        self.assertEqual(code_highlight.norm_lang("Rust"), "rust")
        self.assertEqual(code_highlight.norm_lang("ts"), "js")
        self.assertEqual(code_highlight.norm_lang("vue"), "vue")
        self.assertEqual(code_highlight.norm_lang("plaintext"), "plain")

    def test_highlight_pre_blocks_idempotent(self):
        doc = '<p>x</p><pre class="code">const a = "<b>";</pre><pre class="out">ok</pre>'
        out, n = card_format.highlight_pre_blocks(doc, "javascript")
        self.assertEqual(n, 1)
        self.assertIn("tok-kw", out)
        self.assertIn("&lt;b&gt;", out)
        self.assertIn('<pre class="out">ok</pre>', out)
        out2, n2 = card_format.highlight_pre_blocks(out, "javascript")
        self.assertEqual(n2, 0)
        self.assertEqual(out2, out)


class CodeBlockPresentationTest(unittest.TestCase):
    CARD = {
        "type": "code",
        "front": "页面怎么渲染？",
        "code": "function render() {\n  if (!S.logged) return;\n  ⋮\n  $('#app').innerHTML = r.render();\n}",
        "code_lang": "javascript",
        "code_ref": "src/app.html:20-24",
        "code_notes": [{"line": 21, "text": "未登录直接短路"}],
        "code_result": "未登录：直接返回，不重绘",
        "back": "<ol><li>整页重绘</li></ol>",
    }

    def test_codebar_and_focus_line(self):
        html = card_format.render_code_block(self.CARD)
        self.assertIn('class="codebar"', html)
        self.assertIn('class="cb-lang">javascript<', html)
        self.assertIn('class="cb-file">app.html<', html)
        self.assertIn('class="cb-range">L20–24<', html)
        self.assertIn('class="cl has-note" data-n="1"', html)
        self.assertIn('class="ln" data-n="1">21<', html)
        self.assertIn("tok-kw", html)
        self.assertIn("tok-fn", html)
        self.assertNotIn("white-space", html)

    def test_wide_line_hint_only_when_needed(self):
        narrow = card_format.render_code_block(self.CARD)
        self.assertNotIn("cb-hint", narrow)
        wide = card_format.render_code_block(dict(
            self.CARD, code="const url = '" + "a" * 60 + "';", code_notes=[]))
        self.assertIn("cb-hint", wide)

    def test_notes_numbered_and_result_block(self):
        notes = card_format.render_code_notes(self.CARD)
        self.assertIn('codenotes-h', notes)
        self.assertIn('<span class="codenote-no">1</span>', notes)
        self.assertIn('codenote-ln">L21<', notes)
        self.assertIn("未登录直接短路", notes)
        res = card_format.render_code_result("未登录：直接返回")
        self.assertIn('class="coderesult"', res)
        self.assertIn("运行结果", res)
        self.assertIn('<pre class="out">未登录：直接返回</pre>', res)
        self.assertIn("&lt;b&gt;", card_format.render_code_result("<b>"))

    def test_note_items_variants(self):
        items = card_format._code_note_items({"code_notes": [
            {"line": 3, "text": "a"}, {"ln": "4", "note": "b"}, "plain", {"line": "x", "text": "c"}]})
        self.assertEqual(items, [(3, "a"), (4, "b"), (None, "plain"), (None, "c")])

    def test_skip_line_marked(self):
        html = card_format.render_code_block(self.CARD)
        self.assertIn('class="cl code-skip"', html)
        self.assertIn("省略 1 行", html)


class CssOverlayTest(unittest.TestCase):
    def test_code_css_loaded_once_for_all_styles(self):
        for style in STYLE_DIRS:
            css = card_render.load_style(style)[0]
            self.assertEqual(css.count(card_format.CODE_CSS_BANNER), 1, style)
            self.assertEqual(css, card_format.with_code_css(css), style)

    def test_with_code_css_idempotent(self):
        base = "body{}"
        once = card_format.with_code_css(base)
        twice = card_format.with_code_css(once)
        self.assertEqual(once, twice)
        self.assertIn("pre.code", once)
        self.assertTrue(once.startswith(base))

    def test_dark_theme_tokens_injected_without_touching_style_css(self):
        code_css = card_render.load_style("code")[0]
        dark_css = card_render.load_style("dark")[0]
        paper_css = card_render.load_style("paper")[0]
        self.assertIn("--code-kw: #ff7b72", code_css)
        self.assertIn("--code-kw: #ff9d7a", dark_css)
        self.assertNotIn("@theme:", code_css)
        self.assertNotIn("--code-kw: #ff7b72", paper_css)

    def test_paper_css_untouched(self):
        with open(os.path.join(SKILL, "styles", "paper", "style.css"), encoding="utf-8") as f:
            raw = f.read()
        self.assertTrue(raw.startswith("/* paper-sheet"))
        self.assertNotIn("代码呈现层", raw)

    def test_code_css_red_lines(self):
        css = card_format.code_css()
        self.assertIn("pre.code", css)
        self.assertIn("overflow-x: auto", css.replace("overflow: auto", "overflow-x: auto"))
        self.assertIn("position: sticky", css)
        self.assertIn("left: 0", css)
        self.assertIn("width: max-content", css)
        self.assertIn("min-width: 100%", css)
        self.assertIn("pre.code .cl.has-note", css)
        self.assertIn("content: attr(data-n)", css)
        self.assertIn(".figure.code-shot", css)
        for tok in ("tok-kw", "tok-str", "tok-com", "tok-num", "tok-fn", "tok-type"):
            self.assertIn("." + tok, css)

    def test_code_css_no_clipping(self):
        css = card_format.code_css()
        for m in re.finditer(r"pre\.code\s*\{([^}]*)\}", css):
            self.assertNotIn("overflow-x: hidden", m.group(1))
            self.assertNotIn("white-space: pre-wrap", m.group(1))


class ImageSlotAndRenderTest(unittest.TestCase):
    def _write_png(self, folder):
        from PIL import Image
        p = os.path.join(folder, "shot.png")
        Image.new("RGB", (40, 30), (250, 248, 240)).save(p)
        return p

    def _cfg(self, **card_kw):
        card = {"type": "qa", "front": "问", "back": "答", "image": "shot.png",
                "image_origin": "code_shot", "image_caption": "代码截图：示例",
                "image_scope": "card"}
        card.update(card_kw)
        return {"deck": "测试", "generated_at": "2026-12-28 10:00",
                "model": {"fields": ["正面", "背面"]}, "cards": [card]}

    def test_default_image_on_front_and_back_slot(self):
        with tempfile.TemporaryDirectory() as d:
            self._write_png(d)
            cfg = self._cfg()
            prepared, _, missing, _ = card_render.prepare(cfg, d)
            self.assertFalse(missing)
            self.assertIn("figure code-shot", prepared[0]["front"])
            self.assertNotIn("figure code-shot", prepared[0]["back"])

            cfg2 = self._cfg(image_slot="back")
            prepared2, _, _, _ = card_render.prepare(cfg2, d)
            self.assertIn("figure code-shot", prepared2[0]["back"])
            self.assertNotIn("figure code-shot", prepared2[0]["front"])

            cfg3 = self._cfg(image_fit="scroll")
            prepared3, _, _, _ = card_render.prepare(cfg3, d)
            self.assertIn("code-shot wide", prepared3[0]["front"])

    def test_invalid_slot_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            self._write_png(d)
            cfg = self._cfg(image_slot="middle")
            with self.assertRaises(ValueError):
                card_render.prepare(cfg, d)
            self.assertIsNotNone(card_quality.shape(cfg["cards"][0]))

    def test_code_result_rendered_in_back(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = {"deck": "测试", "generated_at": "2026-12-28 10:00",
                   "model": {"fields": ["正面", "背面"]},
                   "cards": [{"type": "code", "front": "怎么重试？", "back": "最多 2 次",
                              "code": "for i in range(2):\n    pass", "code_lang": "python",
                              "code_ref": "a.py:1-2", "code_result": "i=0 成功"}]}
            prepared, _, _, _ = card_render.prepare(cfg, d, with_media=False)
            self.assertIn("coderesult", prepared[0]["back"])
            self.assertIn("i=0 成功", prepared[0]["back"])
            self.assertIn("codebar", prepared[0]["front"])

    def test_pre_block_highlighted_in_qa(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = {"deck": "测试", "generated_at": "2026-12-28 10:00",
                   "model": {"fields": ["正面", "背面"]},
                   "cards": [{"type": "qa", "front": "读代码",
                              "back": '<pre class="code" data-lang="python">def f():\n    return 1</pre>'}]}
            prepared, _, _, _ = card_render.prepare(cfg, d, with_media=False)
            self.assertIn("tok-kw", prepared[0]["back"])


if __name__ == "__main__":
    unittest.main()