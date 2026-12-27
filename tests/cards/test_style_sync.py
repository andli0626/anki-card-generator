#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""样式同步脚本（scripts/sync_from_ankihub.py）回归测试。

全部用 fixture bundle + 临时技能目录，不依赖 AnkiHub 仓库、cargo、网络或 git 远端。
运行：python -m unittest discover -s tests -p 'test_*.py'
"""
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


class TestManualPublishGuard(unittest.TestCase):
    """手动触发规则：确认闸门 / 自动版本 / 无改动 no-op / 推送前置 / --json。"""

    def test_auto_bump(self):
        b = make_bundle()
        self.assertEqual(S.auto_bump({}, b)[0], "minor")
        state = {"effectiveMd5": "x", "assetId": "paper-sheet-v2",
                 "manifestMd5": "97b49db59f0397d35c883970326af74e", "assetVersion": "2.1.0"}
        kind, reason = S.auto_bump(state, b)
        self.assertEqual(kind, "patch")
        self.assertIn("仅微调", reason)
        self.assertEqual(S.auto_bump(dict(state, assetId="paper-sheet-compact-v1"), b)[0], "minor")
        self.assertEqual(S.auto_bump(dict(state, manifestMd5="other"), b)[0], "minor")
        self.assertEqual(S.auto_bump(dict(state, assetVersion="2.0.0"), b)[0], "minor")

    def test_confirm_write_gate(self):
        out = io.StringIO()
        self.assertTrue(S.confirm_write("x", "summary", yes=True, stdin=io.StringIO(""), stdout=out))
        out = io.StringIO()
        self.assertFalse(S.confirm_write("x", "summary", yes=False, stdin=io.StringIO("y\n"), stdout=out))
        self.assertIn("--yes", out.getvalue())

        class TTY(io.StringIO):
            def isatty(self):
                return True

        out = io.StringIO()
        self.assertFalse(S.confirm_write("x", "s", yes=False, stdin=TTY("\n"), stdout=out))
        out = io.StringIO()
        self.assertTrue(S.confirm_write("x", "s", yes=False, stdin=TTY("y\n"), stdout=out))
        out = io.StringIO()
        self.assertFalse(S.confirm_write("x", "s", yes=False, stdin=TTY("yes please\n"), stdout=out))
        out = io.StringIO()
        self.assertTrue(S.confirm_write("x", "s", yes=False, stdin=TTY("YES\n"), stdout=out))

    def test_is_noop_release(self):
        self.assertTrue(S.is_noop_release({"changed": False}, [], True))
        self.assertFalse(S.is_noop_release({"changed": True}, [], True))
        self.assertFalse(S.is_noop_release({"changed": False}, [" M VERSION"], True))
        self.assertFalse(S.is_noop_release({"changed": False}, [], False))

    def _git(self, root, *args):
        return subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True)

    def test_push_precheck_requires_local_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp)
            self._git(root, "init", "-q")
            self._git(root, "config", "user.name", "t")
            self._git(root, "config", "user.email", "t@example.com")
            self._git(root, "add", "-A")
            self._git(root, "commit", "-q", "-m", "init")
            pre = S.push_precheck(root)
            self.assertFalse(pre["ok"])
            self.assertIn("尚未发布", pre["error"])
            self._git(root, "tag", "v1.20.0")
            self.assertTrue(S.push_precheck(root)["ok"])
            (root / "README.md").write_text("changed\n", encoding="utf-8")
            self.assertIn("未提交", S.push_precheck(root)["error"])

    def test_cli_gate_and_auto_bump_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp)
            bf = Path(tmp) / "bundle.json"
            bf.write_text(json.dumps(make_bundle(line_height=1.64)), encoding="utf-8")
            env = {"SYNC_SKILL_ROOT": str(root)}
            old_css = (root / S.STYLE_CSS).read_text(encoding="utf-8")

            # 1) 非交互且未带 --yes：拒绝、零写入、退出码 2
            buf = io.StringIO()
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    contextlib.redirect_stdout(buf):
                code = S.main(["--bundle-file", str(bf), "--sync"])
            self.assertEqual(code, 2)
            self.assertEqual((root / S.VERSION).read_text(encoding="utf-8").strip(), "1.20.0")
            self.assertEqual((root / S.STYLE_CSS).read_text(encoding="utf-8"), old_css)
            self.assertFalse((root / S.STATE).exists())

            # 2) --check --json 只读：有差异 exit 10，字段齐全
            out = io.StringIO()
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    contextlib.redirect_stdout(out):
                code = S.main(["--bundle-file", str(bf), "--check", "--json"])
            self.assertEqual(code, 10)
            st = json.loads(out.getvalue())
            self.assertFalse(st["inSync"])
            self.assertTrue(st["manualOnly"])
            self.assertEqual(st["skillVersion"], "1.20.0")
            self.assertEqual(st["autoBump"], "minor")
            self.assertEqual(st["nextVersion"], "1.21.0")
            self.assertIn("aLineHeight", [d["key"] for d in st["paramDiff"]])

            # 3) --release --dry-run 不需要确认也不写
            buf = io.StringIO()
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    contextlib.redirect_stdout(buf):
                code = S.main(["--bundle-file", str(bf), "--release", "--dry-run"])
            self.assertEqual(code, 0)
            self.assertEqual((root / S.VERSION).read_text(encoding="utf-8").strip(), "1.20.0")

            # 4) --sync --yes：首次同步走 minor
            buf = io.StringIO()
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    contextlib.redirect_stdout(buf):
                code = S.main(["--bundle-file", str(bf), "--sync", "--yes"])
            self.assertEqual(code, 0)
            self.assertEqual((root / S.VERSION).read_text(encoding="utf-8").strip(), "1.21.0")

            # 5) 再改一次微调：--check --json 建议 patch；--sync --yes 按 patch 涨版本并写判定依据
            bf2 = Path(tmp) / "bundle2.json"
            bf2.write_text(json.dumps(make_bundle(line_height=1.70)), encoding="utf-8")
            out = io.StringIO()
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    contextlib.redirect_stdout(out):
                code = S.main(["--bundle-file", str(bf2), "--check", "--json"])
            self.assertEqual(code, 10)
            st = json.loads(out.getvalue())
            self.assertEqual(st["autoBump"], "patch")
            self.assertEqual(st["nextVersion"], "1.21.1")
            buf = io.StringIO()
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    contextlib.redirect_stdout(buf):
                code = S.main(["--bundle-file", str(bf2), "--sync", "--yes"])
            self.assertEqual(code, 0)
            self.assertEqual((root / S.VERSION).read_text(encoding="utf-8").strip(), "1.21.1")
            docs = list((root / "docs").glob("技能升级说明-*-v1.21.1-*.md"))
            self.assertEqual(len(docs), 1)
            self.assertIn("`--bump auto → patch`", docs[0].read_text(encoding="utf-8"))
            self.assertIn("仅微调参数变化", docs[0].read_text(encoding="utf-8"))

            # 6) 已一致：--check --json exit 0 / inSync true
            #    （样式已一致但 state skilVersion 与 VERSION 同；工作树非 git）
            out = io.StringIO()
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    contextlib.redirect_stdout(out):
                code = S.main(["--bundle-file", str(bf2), "--check", "--json"])
            self.assertEqual(code, 0)
            self.assertTrue(json.loads(out.getvalue())["inSync"])

    def test_release_noop_and_refuse_leave_repo_untouched(self):
        """已一致且 tag 指向 HEAD、工作树干净：--release --yes 真 no-op，不跑门禁不改文件。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp)
            old_b = make_bundle(line_height=1.54)
            state = {"schema": 1, "assetId": "paper-sheet-v2", "assetVersion": "2.1.0",
                     "manifestMd5": "97b49db59f0397d35c883970326af74e",
                     "effectiveMd5": old_b["effective"]["md5"],
                     "tweakParamsSha1": S.tweak_params_sha1(old_b["tweakParams"]),
                     "tweakParamCount": 3}
            (root / S.STATE).write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            bf = Path(tmp) / "bundle.json"
            bf.write_text(json.dumps(old_b), encoding="utf-8")
            self._git(root, "init", "-q")
            self._git(root, "config", "user.name", "t")
            self._git(root, "config", "user.email", "t@example.com")
            self._git(root, "add", "-A")
            self._git(root, "commit", "-q", "-m", "init")
            self._git(root, "tag", "v1.20.0")
            env = {"SYNC_SKILL_ROOT": str(root)}
            calls = []
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    mock.patch.object(S, "run_gates", side_effect=lambda *a, **k: calls.append(1)), \
                    contextlib.redirect_stdout(io.StringIO()):
                code = S.main(["--bundle-file", str(bf), "--release", "--yes"])
            self.assertEqual(code, 0)
            self.assertEqual(calls, [])
            self.assertEqual(self._git(root, "rev-list", "--count", "HEAD").stdout.strip(), "1")

            # 无 --yes 且有差异：非交互拒绝
            bf2 = Path(tmp) / "bundle2.json"
            bf2.write_text(json.dumps(make_bundle(line_height=1.64)), encoding="utf-8")
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    contextlib.redirect_stdout(io.StringIO()):
                code = S.main(["--bundle-file", str(bf2), "--release"])
            self.assertEqual(code, 2)
            self.assertEqual((root / S.VERSION).read_text(encoding="utf-8").strip(), "1.20.0")

    def test_release_json_combines_push(self):
        """--release --yes --json --push --yes：单次确认完成本地发布，再推远端并输出结果 JSON。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp)
            bf = Path(tmp) / "bundle.json"
            bf.write_text(json.dumps(make_bundle(line_height=1.64)), encoding="utf-8")
            self._git(root, "init", "-q")
            self._git(root, "config", "user.name", "t")
            self._git(root, "config", "user.email", "t@example.com")
            self._git(root, "add", "-A")
            self._git(root, "commit", "-q", "-m", "init")
            env = {"SYNC_SKILL_ROOT": str(root)}
            pushed = {}

            def fake_push(r, ver, remotes):
                pushed["ver"] = ver
                pushed["remotes"] = remotes
                return [{"remote": x, "branch": True, "tag": True} for x in remotes]

            def fake_gates(r, python=None):
                return [("假门禁", "fake", "通过")], True

            out = io.StringIO()
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdin", io.StringIO("")), \
                    mock.patch.object(S, "run_gates", side_effect=fake_gates), \
                    mock.patch.object(S, "sync_runtime", return_value=[]), \
                    mock.patch.object(S, "push_remotes", side_effect=fake_push), \
                    mock.patch.object(S, "wait_github_release", return_value={"ok": True}), \
                    contextlib.redirect_stdout(out):
                code = S.main(["--bundle-file", str(bf), "--release", "--yes", "--json",
                               "--push", "--yes", "--remotes", "github,origin"])
            self.assertEqual(code, 0)
            res = json.loads(out.getvalue())
            self.assertTrue(res["ok"])
            self.assertEqual(res["version"], "1.21.0")
            self.assertEqual(res["bump"], "minor")
            self.assertTrue(res["pushed"])
            self.assertTrue(res["push"]["ok"])
            self.assertEqual(pushed["ver"], "1.21.0")
            self.assertEqual(pushed["remotes"], ["github", "origin"])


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