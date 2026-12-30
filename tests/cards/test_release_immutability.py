# -*- coding: utf-8 -*-
"""不可变发版、白名单打包、样式矩阵解释器探测与 CI 工作流门禁回归。"""
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import package_release as P  # noqa: E402
import sync_from_ankihub as S  # noqa: E402

try:
    import yaml
except ImportError:
    yaml = None


class PackageReleaseTests(unittest.TestCase):
    def test_whitelist_and_deterministic_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            for rel in [
                "SKILL.md", "VERSION", "config.json", "styles/paper/style.css",
                "scripts/a.py", "references/x.md", "docs/README.md", "tests/code/test_a.py",
            ]:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("content:" + rel, encoding="utf-8")
            # 这些本地/敏感/非白名单文件绝不能进包
            for bad in [
                "scripts/__pycache__/a.pyc", "notes.miora", "test.apkg",
                ".workbuddy-ai/memory/log.md", ".github/workflows/ci.yml",
                "tests/code_diagram/review/figs/01.png", "index.html", "scripts/tmp.zip",
            ]:
                p = root / bad
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"junk")

            out1 = Path(tmp) / "out1.zip"
            out2 = Path(tmp) / "out2.zip"
            r1 = P.build_zip(root, out1)
            r2 = P.build_zip(root, out2)
            self.assertEqual(r1["sha256"], r2["sha256"], "相同输入必须产出字节级一致 zip")
            self.assertEqual(Path(r1["sha256_file"]).read_text().split()[0], r1["sha256"])

            with zipfile.ZipFile(str(out1)) as z:
                names = z.namelist()
            self.assertIn("SKILL.md", names)
            self.assertIn("scripts/a.py", names)
            self.assertIn("tests/code/test_a.py", names)
            for bad in ("notes.miora", "index.html", ".github/workflows/ci.yml"):
                self.assertNotIn(bad, names)
            self.assertFalse(any("__pycache__" in n or ".workbuddy" in n or "code_diagram/review" in n for n in names))
            # 根级布局，无顶层包裹目录
            self.assertFalse(any(n.startswith("repo/") for n in names))

    def test_git_mode_only_packs_tracked_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in ("SKILL.md", "VERSION", "config.json", "styles/paper/style.css", "scripts/untracked.py"):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x", encoding="utf-8")
            (root / ".git").mkdir()
            tracked = "SKILL.md\0VERSION\0config.json\0styles/paper/style.css\0"
            fake = subprocess.CompletedProcess(args=[], returncode=0, stdout=tracked, stderr="")
            with mock.patch.object(P.subprocess, "run", return_value=fake):
                files = P.collect_release_files(root)
            self.assertEqual(files, ["SKILL.md", "VERSION", "config.json", "styles/paper/style.css"])


class PlaywrightDetectionTests(unittest.TestCase):
    def test_prefers_working_gate_python_over_tmp_venv(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_py = str(Path(tmp) / "python")
            Path(fake_py).write_text("#!/bin/sh\n", encoding="utf-8")

            def fake_run(cmd, **kw):
                interp = cmd[0]
                return subprocess.CompletedProcess(cmd, returncode=(0 if interp == fake_py else 1),
                                                    stdout="", stderr="")
            with mock.patch.object(S, "run_cmd", side_effect=fake_run):
                got = S.find_playwright_python(fake_py)
        self.assertEqual(got, fake_py)

    def test_run_gates_records_actual_matrix_interpreter(self):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(list(cmd))
            if "-c" in cmd and cmd[cmd.index("-c") + 1] == "import playwright.sync_api":
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[-1].endswith("style_matrix.py") or "style_matrix.py" in " ".join(cmd):
                return subprocess.CompletedProcess(cmd, 0, '{"combinations": 2, "failed_groups": 0}', "")
            if "run_smoke.py" in " ".join(cmd):
                return subprocess.CompletedProcess(cmd, 0, "SMOKE OK", "")
            if "unittest" in cmd:
                return subprocess.CompletedProcess(cmd, 0, "Ran 10 tests\nOK", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with mock.patch.object(S, "run_cmd", side_effect=fake_run), \
                mock.patch.object(S, "find_playwright_python", return_value="/opt/pw/bin/python3"):
            results, ok = S.run_gates(ROOT, python="/opt/pw/bin/python3")
        self.assertTrue(ok)
        matrix_rows = [r for r in results if r[0].startswith("样式矩阵")]
        self.assertEqual(len(matrix_rows), 1)
        self.assertEqual(matrix_rows[0][1], "/opt/pw/bin/python3 scripts/style_matrix.py --themes paper")
        self.assertIn("/opt/pw/bin/python3", [c[0] for c in calls if "style_matrix.py" in " ".join(c)][0])


class ReleaseImmutableTests(unittest.TestCase):
    def test_release_refuses_existing_tag_with_new_changes_no_amend_no_force(self):
        bundle = {"assetId": "a", "asset": {"version": "1"}, "effective": {}}
        sync_ret = {"changed": False, "wrote": [], "new_version": "1.21.0", "doc_rel": None}
        git_calls = []

        def fake_run_cmd(cmd, **kw):
            git_calls.append(list(cmd))
            if cmd[:2] == ["git", "rev-parse"] and cmd[2] == "HEAD":
                return subprocess.CompletedProcess(cmd, 0, "abc12345\n", "")
            if "--verify" in cmd:
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[:2] == ["git", "rev-parse"]:
                return subprocess.CompletedProcess(cmd, 0, "abc12345\n", "")
            raise AssertionError("must not reach git mutation command: %r" % cmd)

        args = SimpleNamespace(bump="auto", dry_run=False, python="/usr/bin/python3", runtime_dir=None)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "VERSION").write_text("1.21.0\n", encoding="utf-8")
            with mock.patch.object(S, "apply_sync", return_value=sync_ret), \
                    mock.patch.object(S, "run_gates", return_value=([("g", "c", "通过")], True)), \
                    mock.patch.object(S, "git_status_entries", return_value=["VERSION"]), \
                    mock.patch.object(S, "sync_runtime", return_value=[]) as sr, \
                    mock.patch.object(S, "run_cmd", side_effect=fake_run_cmd):
                with self.assertRaises(S.SyncError) as ctx:
                    S.release(bundle, root, args)
        self.assertIn("不可", str(ctx.exception))
        self.assertTrue(all("--amend" not in c and "-f" not in c for c in git_calls))
        sr.assert_not_called()

    def test_release_source_and_workflows_enforce_immutability(self):
        src = (ROOT / "scripts/sync_from_ankihub.py").read_text(encoding="utf-8")
        self.assertNotIn('["git", "commit", "--amend"', src)
        self.assertNotIn('["git", "tag", "-f"', src)

        rel_yml = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertNotIn("--clobber", rel_yml)
        self.assertIn("package_release.py", rel_yml)
        self.assertIn("unittest discover -s tests", rel_yml)
        self.assertIn("run_smoke.py", rel_yml)

        ci_path = ROOT / ".github/workflows/ci.yml"
        self.assertTrue(ci_path.is_file())
        ci_yml = ci_path.read_text(encoding="utf-8")
        self.assertIn("unittest discover -s tests", ci_yml)
        self.assertIn("run_smoke.py", ci_yml)

        if yaml is not None:
            rel_data = yaml.safe_load(rel_yml)
            self.assertIn("on", rel_data, "YAML on 键不应被解析成布尔 True")
            self.assertEqual(rel_data["on"]["push"]["tags"], ["v*"])
            ci_data = yaml.safe_load(ci_yml)
            self.assertIn("on", ci_data)
            self.assertIn("main", ci_data["on"]["push"]["branches"])


if __name__ == "__main__":
    unittest.main()
