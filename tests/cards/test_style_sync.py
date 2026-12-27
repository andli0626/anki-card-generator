#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""样式同步脚本（scripts/sync_from_ankihub.py）回归测试。

全部用 fixture bundle + 临时技能目录，不依赖 AnkiHub 仓库、cargo、网络或 git 远端。
运行：python -m unittest discover -s tests -p 'test_*.py'
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = Path(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, str(SKILL / "scripts"))

import sync_from_ankihub as S  # noqa: E402


def _digest(css):
    return {
        "md5": hashlib.md5(css.encode("utf-8")).hexdigest(),
        "sha1_8": hashlib.sha1(css.encode("utf-8")).hexdigest()[:8],
        "chars": len(css),
        "bytes": len(css.encode("utf-8")),
        "lines": len(css.splitlines()),
    }


def make_bundle(line_height=1.64, asset_id="paper-sheet-v2", updated_at="2026-12-27 19:30:50"):
    base = "/* paper-sheet base */\n.card { color: #111; }\n"
    params = {"aLineHeight": line_height, "metaFontPx": 10, "qLineHeight": 1.25}
    canonical = json.dumps(params, sort_keys=True, separators=(",", ":"))
    override = ("/* ===== AnkiHub 样式微调层（自动生成，请勿手改） · asset: %s ===== */\n"
                "/* params: %s */\n.a { line-height: %s; }\n" % (asset_id, canonical, line_height))
    css = base.rstrip() + "\n\n" + override + "\n"
    d = _digest(css)
    return {
        "schema": 1,
        "assetId": asset_id,
        "asset": {
            "id": asset_id, "name": "paper-sheet · 全端阅读优化 v2", "shortName": "紧凑 v2",
            "version": "2.1.0", "updatedAt": "2026-12-27", "file": "paper_sheet_v2.css",
            "marker": "/* paper-sheet", "requiresTemplate": 'class="sheet"',
            "source": "anki-card-generator", "summary": "", "tweakable": True,
            "manifestMd5": "97b49db59f0397d35c883970326af74e", "manifest_sha1_8": "e01da978",
            "manifestChars": 19787, "manifestBytes": 20785,
        },
        "assetSource": "settings",
        "settingsPath": "/tmp/settings.json",
        "settingsLoaded": True,
        "tweakUpdatedAt": updated_at,
        "tweakCustomized": True,
        "tweakParams": params,
        "base": {"md5": "base", "sha1_8": "base", "chars": len(base), "bytes": len(base.encode())},
        "effective": {
            "css": css, "md5": d["md5"], "sha1_8": d["sha1_8"], "chars": d["chars"],
            "bytes": d["bytes"], "lines": d["lines"], "overridden": True,
            "overrideChars": len(override),
        },
    }


def make_tree(tmp, old_css=None):
    root = Path(tmp)
    old = make_bundle(line_height=1.54)
    css = old["effective"]["css"] if old_css is None else old_css
    files = {
        "VERSION": "1.20.0\n",
        "styles/paper/style.css": css,
        "styles/paper/qfmt.html": '<div class="sheet">__Q__</div>\n',
        "styles/paper/afmt.html": '{{FrontSide}}\n<div class="sheet"><div class="divider"><span>答案</span></div>__A__</div>\n',
        "scripts/anki_restyle.py": 'PAPER_SHA = "%s"  # paper-sheet 旧说明\n' % _digest(css)["sha1_8"],
        "scripts/style_matrix.py": (
            "DIAG = r\"\"\"\n"
            "// v1.20.0 起辅助信息 10px\n"
            "if(el.matches('.src,.date,.hint,.typetag')&&parseFloat(getComputedStyle(el).fontSize)<12)errors.push('小字 '+el.className);\n"
            "\"\"\"\n"
        ),
        "docs/README.md": "# 文档索引\n\n- [旧说明](old.md)：旧\n",
        "styles/README.md": "# 内置显示样式（5 套）\n\n样式只改「看起来怎样」。\n",
        "SKILL.md": "---\nname: anki-card-generator\n---\n\n# 技能\n\n默认样式 paper。\n",
        "references/delivery.md": "# 审核、累计交付和五主题验收\n\n正文。\n",
        "README.md": "# anki-card-generator\n\n正文。\n",
    }
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


class TestHelpers(unittest.TestCase):
    def test_bump_version(self):
        self.assertEqual(S.bump_version("1.20.0", "minor"), "1.21.0")
        self.assertEqual(S.bump_version("1.20.3", "patch"), "1.20.4")
        self.assertEqual(S.bump_version("1.20.0", "major"), "2.0.0")
        self.assertEqual(S.bump_version("1.9", "minor"), "1.10.0")

    def test_parse_params_and_diff(self):
        b = make_bundle()
        params, had = S.parse_override_params(b["effective"]["css"])
        self.assertTrue(had)
        self.assertEqual(params["aLineHeight"], 1.64)
        old = {"aLineHeight": 1.54, "metaFontPx": 10, "qLineHeight": 1.25}
        diff = S.diff_params(old, b["tweakParams"])
        self.assertEqual(diff, [("aLineHeight", 1.54, 1.64)])
        self.assertIn("aLineHeight=1.64", S.summarize_params(b["tweakParams"], changed_keys=["aLineHeight"]))
        self.assertEqual(S.parse_override_params("/* paper-sheet base */\n.card{}")[0], {})

    def test_marker_insert_keeps_frontmatter_and_is_idempotent(self):
        text = "---\nname: x\n---\n\n# 标题\n\n正文\n"
        out = S.upsert_marker(text, "> 状态")
        self.assertTrue(out.startswith("---\nname: x\n---\n\n<!-- STYLE-SYNC:START -->"))
        self.assertIn("> 状态", out)
        out2 = S.upsert_marker(out, "> 状态2")
        self.assertEqual(out2.count(S.MARK_START), 1)
        self.assertIn("> 状态2", out2)
        self.assertIn("# 标题", out2)

    def test_whitelist(self):
        self.assertEqual(S.unexpected_changes(["styles/paper/style.css", "VERSION",
                                               "docs/技能升级说明-2026-12-27-v1.21.0-同步AnkiHub默认样式.md"]), [])
        self.assertEqual(S.unexpected_changes(["src/App.vue"]), ["src/App.vue"])

    def test_matrix_threshold_only_lowers(self):
        text = ("if(el.matches('.src,.date,.hint,.typetag')&&parseFloat(getComputedStyle(el).fontSize)"
                "<12)errors.push('小字 '+el.className);")
        t2, old, new = S.update_matrix_threshold(text, {"metaFontPx": 10})
        self.assertEqual((old, new), ("12", "10"))
        self.assertIn("<10)", t2)
        t3, o3, n3 = S.update_matrix_threshold(t2, {"metaFontPx": 14})
        self.assertEqual(t3, t2)
        self.assertEqual(o3, n3)


class TestCheckAndSync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="style-sync-test-")
        self.root = make_tree(self.tmp.name)
        self.bundle = make_bundle()

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_detects_drift(self):
        rep = S.check_report(self.bundle, self.root, explicit_asset=True)
        self.assertTrue(rep["changed"])
        self.assertFalse(rep["same_css"])
        self.assertEqual(rep["param_diff"], [("aLineHeight", 1.54, 1.64)])
        self.assertEqual(rep["template_issues"], [])
        self.assertEqual(rep["errors"], [])

    def test_dry_run_writes_nothing(self):
        before = (self.root / "styles/paper/style.css").read_text()
        res = S.apply_sync(self.bundle, self.root, dry_run=True)
        self.assertTrue(res["changed"])
        self.assertIn("styles/paper/style.css", res["wrote"])
        self.assertEqual((self.root / "styles/paper/style.css").read_text(), before)
        self.assertFalse((self.root / "scripts/style_sync_state.json").exists())
        self.assertFalse((self.root / ".sync-backup").exists())

    def test_sync_writes_and_is_idempotent(self):
        res = S.apply_sync(self.bundle, self.root)
        self.assertTrue(res["changed"])
        self.assertEqual((res["old_version"], res["new_version"]), ("1.20.0", "1.21.0"))
        css = (self.root / "styles/paper/style.css").read_text()
        self.assertEqual(S.md5_hex(css), self.bundle["effective"]["md5"])
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.21.0")
        restyle = (self.root / "scripts/anki_restyle.py").read_text()
        self.assertEqual(S.get_paper_sha(restyle), self.bundle["effective"]["sha1_8"])
        self.assertIn("v1.21.0", restyle)
        self.assertIn("aLineHeight=1.64", restyle)
        matrix = (self.root / "scripts/style_matrix.py").read_text()
        self.assertIn("fontSize)<10)", matrix)
        state = json.loads((self.root / "scripts/style_sync_state.json").read_text())
        self.assertEqual(state["effectiveMd5"], self.bundle["effective"]["md5"])
        self.assertEqual(state["skillVersion"], "1.21.0")
        self.assertEqual(state["tweakParamCount"], 3)
        self.assertEqual(state["tweakParamsSha1"], S.tweak_params_sha1(self.bundle["tweakParams"]))
        doc_name = "技能升级说明-%s-v1.21.0-同步AnkiHub默认样式.md" % S.today_str()
        doc = (self.root / "docs" / doc_name).read_text()
        self.assertIn(self.bundle["effective"]["md5"], doc)
        self.assertIn("aLineHeight", doc)
        self.assertIn("1.54", doc)
        self.assertIn("1.64", doc)
        idx = (self.root / "docs/README.md").read_text()
        self.assertEqual(idx.count(doc_name), 1)
        for rel in S.MARKED_DOCS:
            t = (self.root / rel).read_text()
            self.assertIn(S.MARK_START, t, rel)
            self.assertEqual(t.count(S.MARK_START), 1, rel)
            self.assertIn("v1.21.0", t, rel)
        self.assertTrue((self.root / "SKILL.md").read_text().startswith("---\nname: anki-card-generator\n---"))
        self.assertTrue(list((self.root / ".sync-backup").glob("*/style.css")))

        # 幂等：再同步一次不写、不涨版本
        res2 = S.apply_sync(self.bundle, self.root)
        self.assertFalse(res2["changed"])
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.21.0")
        self.assertEqual((self.root / "scripts/style_sync_state.json").read_text(),
                         json.dumps(state, ensure_ascii=False, indent=2) + "\n")

    def test_sync_rejects_template_mismatch(self):
        (self.root / "styles/paper/qfmt.html").write_text("<div>{{Front}}</div>\n", encoding="utf-8")
        rep = S.check_report(self.bundle, self.root, explicit_asset=True)
        self.assertTrue(rep["template_issues"])
        with self.assertRaises(S.SyncError):
            S.apply_sync(self.bundle, self.root)

    def test_asset_switch_needs_explicit_asset(self):
        other = make_bundle(asset_id="paper-sheet-compact-v1")
        rep = S.check_report(other, self.root, explicit_asset=False)
        self.assertIsNotNone(rep["asset_warning"])
        rep2 = S.check_report(other, self.root, explicit_asset=True)
        self.assertIsNone(rep2["asset_warning"])

    def test_no_tweak_bundle(self):
        b = make_bundle()
        b["tweakParams"] = {}
        b["tweakCustomized"] = False
        b["tweakUpdatedAt"] = None
        base = "/* paper-sheet base */\n.card { color: #111; }\n"
        d = _digest(base)
        b["effective"].update({"css": base, "md5": d["md5"], "sha1_8": d["sha1_8"],
                               "chars": d["chars"], "bytes": d["bytes"], "lines": d["lines"],
                               "overridden": False, "overrideChars": 0})
        res = S.apply_sync(b, self.root)
        self.assertTrue(res["changed"])
        self.assertEqual((self.root / "styles/paper/style.css").read_text(), base)
        doc = (self.root / res["doc_rel"]).read_text()
        self.assertIn("∅（移除）", doc)
        self.assertIn("无（基础 CSS 原样使用）", doc)
        self.assertIn("无微调，纯基础 CSS", doc)


class TestRealRepoInvariants(unittest.TestCase):
    """真实仓库里已有同步状态时的不变量（首次同步前自动跳过）。"""

    def setUp(self):
        self.state_path = SKILL / S.STATE
        if not self.state_path.exists():
            self.skipTest("尚未建立 style_sync_state.json（首次同步后生效）")
        self.state = json.loads(self.state_path.read_text(encoding="utf-8"))

    def test_style_matches_state(self):
        css = (SKILL / S.STYLE_CSS).read_text(encoding="utf-8")
        self.assertTrue(css.startswith("/* paper-sheet"), "首行必须保留 paper-sheet 自包含标记")
        self.assertEqual(S.md5_hex(css), self.state["effectiveMd5"])
        self.assertEqual(S.sha1_8(css), self.state["effectiveSha1_8"])
        self.assertEqual(S.get_paper_sha((SKILL / S.RESTYLE).read_text(encoding="utf-8")),
                         self.state["effectiveSha1_8"])
        # state.skillVersion 是最近一次样式同步时的版本；同步后单独发功能版本（如 v1.22.0 样式总览）
        # 允许 VERSION 更高，但不允许低于同步记录或跨大版本回退。
        cur_ver = (SKILL / S.VERSION).read_text(encoding="utf-8").strip()
        cur_t = tuple(int(x) for x in cur_ver.split("."))
        st_t = tuple(int(x) for x in str(self.state["skillVersion"]).split("."))
        self.assertGreaterEqual(cur_t, st_t, f"VERSION {cur_ver} 低于同步记录 {self.state['skillVersion']}")
        self.assertEqual(cur_t[0], st_t[0])
        params, had_override = S.parse_override_params(css)
        self.assertEqual(bool(params), bool(self.state["tweakParamCount"]))
        self.assertEqual(S.tweak_params_sha1(params), self.state["tweakParamsSha1"])
        if had_override:
            self.assertIn("AnkiHub 样式微调层", css)
        for rel in S.MARKED_DOCS:
            self.assertIn(S.MARK_START, (SKILL / rel).read_text(encoding="utf-8"), rel)


if __name__ == "__main__":
    unittest.main()