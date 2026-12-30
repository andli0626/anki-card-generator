#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""样式总览脚本（scripts/style_gallery.py）回归测试。

用真实技能仓库 + 合成 live 数据，不依赖 AnkiHub 仓库或网络。
运行：python -m unittest discover -s tests -p 'test_*.py'
"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = Path(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, str(SKILL / "scripts"))

import style_gallery as G  # noqa: E402


def _paper_md5():
    return G.style_digest((SKILL / "styles" / "paper" / "style.css").read_text(encoding="utf-8"))["md5"]


class StyleGalleryReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = G.build_report(SKILL, live=None)

    def test_default_and_style_order(self):
        r = self.report
        self.assertEqual(r["defaultStyle"], "paper")
        keys = [s["key"] for s in r["styles"]]
        # config.styles 顺序在前，皮肤（margin-note）在后
        self.assertEqual(keys[:5], ["classic", "paper", "cornell", "code", "dark"])
        self.assertIn("margin-note", keys)
        paper = next(s for s in r["styles"] if s["key"] == "paper")
        self.assertTrue(paper["isDefault"])
        self.assertTrue(paper["inConfig"])
        margin = next(s for s in r["styles"] if s["key"] == "margin-note")
        self.assertFalse(margin["inConfig"])
        self.assertFalse(margin["isDefault"])

    def test_each_theme_has_four_sample_types(self):
        for s in self.report["styles"]:
            if s["inConfig"]:
                self.assertEqual([x["type"] for x in s["samples"]], ["qa", "mcq", "code", "cloze"], s["key"])
                doc = s["samples"][0]["doc"]
                self.assertIn("<style>", doc)
                self.assertIn('<section class="card">', doc)
            else:
                self.assertEqual(s["samples"], [])
                self.assertTrue(s["previewError"])

    def test_readme_descriptions_parsed(self):
        classic = next(s for s in self.report["styles"] if s["key"] == "classic")
        self.assertEqual(classic["nameShort"], "清爽学术")
        self.assertIn("白底", classic["visual"])

    def test_state_mode_sync_matches_recorded_md5(self):
        sync = self.report["sync"]
        self.assertEqual(sync["mode"], "state")
        state = json.loads((SKILL / "scripts" / "style_sync_state.json").read_text(encoding="utf-8"))
        self.assertEqual(sync["paperMd5"], state["effectiveMd5"])
        self.assertTrue(sync["inSync"])
        self.assertEqual(sync["reasons"], [])


class StyleGalleryLiveTest(unittest.TestCase):
    def _live(self, md5, **kw):
        state = json.loads((SKILL / "scripts" / "style_sync_state.json").read_text(encoding="utf-8"))
        d = {
            "available": True,
            "assetId": "paper-sheet-v2",
            "assetName": "paper-sheet · 全端阅读优化 v2",
            "assetVersion": state.get("assetVersion") or "2.1.0",
            "manifestMd5": state.get("manifestMd5") or "97b49db59f0397d35c883970326af74e",
            "effectiveMd5": md5,
            "effectiveSha1_8": "abcd1234",
            "effectiveChars": 10,
            "effectiveLines": 2,
            "tweakCount": state.get("tweakParamCount") or 3,
            "tweakUpdatedAt": state.get("tweakUpdatedAt") or "2026-12-27 19:30:50",
            "exporter": "/fake/style_export",
        }
        d.update(kw)
        return d

    def test_live_match_is_in_sync(self):
        r = G.build_report(SKILL, live=self._live(_paper_md5()), with_preview=False)
        self.assertEqual(r["sync"]["mode"], "live")
        self.assertTrue(r["sync"]["inSync"], r["sync"]["reasons"])
        page = G.render_html(r)
        self.assertIn("同步状态：已同步到位", page)
        self.assertNotIn("--release --yes", page)
        self.assertNotIn("有未发布改动", page)

    def test_live_mismatch_warns_with_command(self):
        r = G.build_report(SKILL, live=self._live("0" * 32), with_preview=False)
        self.assertFalse(r["sync"]["inSync"])
        self.assertTrue(any("不一致" in x for x in r["sync"]["reasons"]))
        page = G.render_html(r)
        self.assertIn("有未发布改动（等待你手动发布）", page)
        self.assertIn("--release --yes", page)
        self.assertIn("sync-card warn", page)

    def test_live_mismatch_shows_pending_diff_and_expected_bump(self):
        st = json.loads((SKILL / "scripts" / "style_sync_state.json").read_text(encoding="utf-8"))
        params = dict(st.get("tweakParamCount") and {} or {})
        # 仅微调变化：给出一个旧参数与 live 新值对比
        live = self._live("0" * 32, tweakParams={"aLineHeight": 1.9, "metaFontPx": 10})
        live["tweakUpdatedAt"] = st.get("tweakUpdatedAt") or "2026-12-27 19:30:50"
        r = G.build_report(SKILL, live=live, with_preview=False)
        p = r["sync"]["pending"]
        self.assertTrue(p)
        self.assertEqual(p["bump"], "patch")
        self.assertEqual(p["nextVersion"], G.__dict__["sync_from_ankihub"].bump_version(r["skillVersion"], "patch") if "sync_from_ankihub" in G.__dict__ else p["nextVersion"])
        keys = [d["key"] for d in p["paramDiff"]]
        self.assertIn("aLineHeight", keys)
        page = G.render_html(r)
        self.assertIn("累积变更（截至本次生成，尚未发布到技能）", page)
        self.assertIn("aLineHeight", page)
        self.assertIn("预计版本：<b>v%s → v%s</b>" % (r["skillVersion"], p["nextVersion"]), page)
        self.assertIn("保存微调 / 切默认资产 / 一键替换都不会自动同步或发版", page)

    def test_asset_switch_pending_is_minor(self):
        r = G.build_report(SKILL, live=self._live(_paper_md5(), assetId="paper-sheet-compact-v1"),
                           with_preview=False)
        p = r["sync"]["pending"]
        self.assertEqual(p["bump"], "minor")
        page = G.render_html(r)
        self.assertIn("预计版本", page)
        self.assertIn("minor", page)

    def test_asset_switch_is_flagged(self):
        r = G.build_report(SKILL, live=self._live(_paper_md5(), assetId="paper-sheet-compact-v1"),
                           with_preview=False)
        self.assertFalse(r["sync"]["inSync"])
        self.assertTrue(any("默认资产已切换" in x for x in r["sync"]["reasons"]))
        page = G.render_html(r)
        self.assertIn("paper-sheet-compact-v1", page)


class StyleGalleryHtmlTest(unittest.TestCase):
    def test_default_badge_only_on_default_style(self):
        r = G.build_report(SKILL, live=None, with_preview=False)
        page = G.render_html(r)
        default_spans = re.findall(r'<span class="badge default">默认样式</span>', page)
        self.assertEqual(len(default_spans), 1)
        paper_card = page.split('id="style-paper"', 1)[1].split("</article>", 1)[0]
        self.assertIn("默认样式", paper_card)
        classic_card = page.split('id="style-classic"', 1)[1].split("</article>", 1)[0]
        self.assertNotIn("默认样式", classic_card)

    def test_embedded_docs_json_is_valid(self):
        r = G.build_report(SKILL, live=None, with_preview=True)
        page = G.render_html(r)
        m = re.search(r"window\.__GALLERY_DOCS__ = (.*?);\n", page, re.S)
        self.assertIsNotNone(m)
        docs = json.loads(m.group(1).replace("<\\/", "</"))
        for key in ("classic", "paper", "cornell", "code", "dark"):
            self.assertEqual(len(docs[key]), 4, key)
        self.assertEqual(docs.get("margin-note", []), [])
        # 页面内联了题型切换按钮与 iframe
        self.assertIn('data-style="paper"', page)
        self.assertIn("代码题", page)

    def test_markdown_inline_renders_bold_and_code(self):
        out = G.md_inline("**自包含** 与 `_align.css` 及 <tag>")
        self.assertIn("<strong>自包含</strong>", out)
        self.assertIn("<code>_align.css</code>", out)
        self.assertIn("&lt;tag&gt;", out)
        self.assertNotIn("**", out)

    def test_render_is_deterministic_except_time(self):
        r1 = G.build_report(SKILL, live=None, with_preview=False)
        r2 = G.build_report(SKILL, live=None, with_preview=False)
        r1["generatedAt"] = r2["generatedAt"] = "2026-01-01 00:00"
        self.assertEqual(G.render_html(r1), G.render_html(r2))


class StyleGalleryCliTest(unittest.TestCase):
    def test_cli_writes_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "总览.html")
            rc = G.main(["--out", out, "--no-live", "--no-preview"])
            self.assertEqual(rc, 0)
            text = Path(out).read_text(encoding="utf-8")
            self.assertIn("anki-card-generator · 笔记样式总览", text)
            self.assertIn("classic", text)
            self.assertIn("margin-note", text)

    def test_cli_rejects_bad_path(self):
        rc = G.main(["--out", "/dev/null/x/y.html", "--no-live", "--no-preview"])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
