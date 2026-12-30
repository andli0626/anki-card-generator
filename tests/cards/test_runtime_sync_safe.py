# -*- coding: utf-8 -*-
"""运行副本同步安全回归：受控清单同步，绝不误删 .task / 用户文件 / config.json。"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import sync_from_ankihub as S  # noqa: E402

CSS_TEXT = "/* paper test */\n.sheet { color: #222; }\n"


def _mk_source(root):
    root = Path(root)
    (root / "styles/paper").mkdir(parents=True, exist_ok=True)
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    (root / "VERSION").write_text("9.9.9\n", encoding="utf-8")
    (root / "SKILL.md").write_text("# skill v9.9.9\n", encoding="utf-8")
    (root / "styles/paper/style.css").write_text(CSS_TEXT, encoding="utf-8")
    (root / "scripts/anki_restyle.py").write_text('PAPER_SHA = "abcd1234"\n', encoding="utf-8")
    (root / "config.json").write_text('{"repo_default": true}\n', encoding="utf-8")
    bundle = {"effective": {"md5": S.md5_hex(CSS_TEXT), "sha1_8": "abcd1234"}}
    return bundle


class SyncRuntimeSafeTests(unittest.TestCase):
    def test_preserves_task_user_files_config_and_only_removes_old_manifest_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src, rt = tmp / "src", tmp / "rt"
            bundle = _mk_source(src)
            (rt / ".task/twitter").mkdir(parents=True)
            (rt / ".task/twitter/产物.md").write_text("用户真实专题产物", encoding="utf-8")
            (rt / ".code-review-graph").mkdir()
            (rt / ".code-review-graph/graph.db").write_bytes(b"graph")
            (rt / ".git").mkdir()
            (rt / ".git/HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
            (rt / "scripts").mkdir()
            (rt / "scripts/user_helper.py").write_text("# 用户自己加的脚本\n", encoding="utf-8")
            (rt / "scripts/old_removed.py").write_text("# 旧包遗留脚本\n", encoding="utf-8")
            (rt / "scripts/anki_restyle.py").write_text('PAPER_SHA = "00000000"\n', encoding="utf-8")
            (rt / "config.json").write_text('{"custom_user_config": 42}\n', encoding="utf-8")
            # 旧受控清单：记录旧脚本 + config.json（即使清单里有 config.json 也绝不能删）
            (rt / S.MANIFEST_NAME).write_text(json.dumps({
                "version": "9.9.8",
                "files": ["VERSION", "scripts/old_removed.py", "scripts/anki_restyle.py", "config.json"],
            }), encoding="utf-8")

            out = S.sync_runtime(src, bundle, "9.9.9", runtime_dir=[str(rt)], backup_root=str(tmp / "no-backup-root"))
            self.assertEqual(len(out), 1)
            self.assertTrue(out[0]["ok"], out)
            self.assertTrue(out[0]["config_preserved"])
            self.assertEqual(out[0]["removed_files"], ["scripts/old_removed.py"])

            # 非受控路径 100% 原样保留
            self.assertEqual((rt / ".task/twitter/产物.md").read_text(encoding="utf-8"), "用户真实专题产物")
            self.assertEqual((rt / ".code-review-graph/graph.db").read_bytes(), b"graph")
            self.assertEqual((rt / "scripts/user_helper.py").read_text(encoding="utf-8"), "# 用户自己加的脚本\n")
            self.assertEqual((rt / ".git/HEAD").read_text(encoding="utf-8"), "ref: refs/heads/main\n")
            self.assertEqual(json.loads((rt / "config.json").read_text(encoding="utf-8")),
                             {"custom_user_config": 42})
            # 受控旧文件按清单清除，新文件落地，清单刷新
            self.assertFalse((rt / "scripts/old_removed.py").exists())
            self.assertIn("abcd1234", (rt / "scripts/anki_restyle.py").read_text(encoding="utf-8"))
            manifest = json.loads((rt / S.MANIFEST_NAME).read_text(encoding="utf-8"))
            self.assertIn("scripts/anki_restyle.py", manifest["files"])
            self.assertNotIn("config.json", manifest["files"])
            self.assertNotIn("scripts/old_removed.py", manifest["files"])

    def test_first_sync_without_manifest_deletes_nothing(self):
        """真实全局副本首次升级：没有旧清单时只覆盖/新增包文件，绝不清理已有 180+ 额外文件。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src, rt = tmp / "src", tmp / "rt"
            bundle = _mk_source(src)
            (rt / ".task/demo").mkdir(parents=True)
            (rt / ".task/demo/a.png").write_bytes(b"pngdata")
            (rt / "scripts").mkdir()
            (rt / "scripts/unknown_legacy.py").write_text("# 来源不明的历史文件\n", encoding="utf-8")
            out = S.sync_runtime(src, bundle, "9.9.9", runtime_dir=[str(rt)], backup_root=str(tmp / "nobak"))
            self.assertTrue(out[0]["ok"])
            self.assertEqual(out[0]["removed"], 0)
            self.assertTrue((rt / "scripts/unknown_legacy.py").is_file())
            self.assertTrue((rt / ".task/demo/a.png").is_file())
            # 第二次同步：上次未认领的 unknown_legacy.py 仍然不属于清单，不会被删
            out2 = S.sync_runtime(src, bundle, "9.9.9", runtime_dir=[str(rt)], backup_root=str(tmp / "nobak"))
            self.assertEqual(out2[0]["removed"], 0)
            self.assertTrue((rt / "scripts/unknown_legacy.py").is_file())

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src, rt = tmp / "src", tmp / "rt"
            bundle = _mk_source(src)
            rt.mkdir()
            (rt / "VERSION").write_text("9.0.0\n", encoding="utf-8")
            out = S.sync_runtime(src, bundle, "9.9.9", runtime_dir=[str(rt)], dry_run=True)
            self.assertEqual(out[0]["action"], "would-sync-managed")
            self.assertGreater(out[0]["updated"] + out[0]["added"], 0)
            self.assertEqual((rt / "VERSION").read_text(encoding="utf-8"), "9.0.0\n")
            self.assertFalse((rt / S.MANIFEST_NAME).exists())
            self.assertFalse((rt / "SKILL.md").exists())

    def test_backup_contains_only_changed_files_and_blocks_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src, rt, broot = tmp / "src", tmp / "rt", tmp / "backups"
            bundle = _mk_source(src)
            (rt / ".task").mkdir(parents=True)
            (rt / ".task/big.bin").write_bytes(b"x" * 1024)
            (rt / "styles/paper").mkdir(parents=True)
            (rt / "styles/paper/style.css").write_text("old css", encoding="utf-8")
            (rt / "outside_escape_sentinel.txt").write_text("keep me", encoding="utf-8")
            # 构造含越界路径与 .task 路径的恶意/损坏旧清单：必须被忽略
            escape_rel = "../outside_escape_sentinel.txt"
            (rt / S.MANIFEST_NAME).write_text(json.dumps({
                "files": [escape_rel, ".task/big.bin", "styles/paper/style.css"],
            }), encoding="utf-8")
            broot.mkdir()
            out = S.sync_runtime(src, bundle, "9.9.9", runtime_dir=[str(rt)], backup_root=str(broot))
            self.assertTrue(out[0]["ok"])
            self.assertTrue((rt.parent / "outside_escape_sentinel.txt").is_file() or (rt / "outside_escape_sentinel.txt").is_file())
            self.assertTrue((rt / ".task/big.bin").is_file())
            bak = Path(out[0]["backup"])
            self.assertTrue(bak.is_dir())
            self.assertFalse((bak / ".task").exists())
            backed_files = sorted(str(p.relative_to(bak)) for p in bak.rglob("*") if p.is_file())
            self.assertIn("styles/paper/style.css", backed_files)
            self.assertIn("_backup-meta.json", backed_files)
            # 备份里保存的是覆盖前旧 css，可直接还原
            self.assertEqual((bak / "styles/paper/style.css").read_text(encoding="utf-8"), "old css")

    def test_runtime_package_files_filters_untracked_and_git_tracked(self):
        from unittest import mock
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            _mk_source(src)
            (src / ".workbuddy-ai/memory").mkdir(parents=True)
            (src / ".workbuddy-ai/memory/log.md").write_text("log", encoding="utf-8")
            (src / "notes.miora").write_text("personal", encoding="utf-8")
            # 无 .git：排除本地产物目录与 .miora、config.json
            files = S.runtime_package_files(src)
            self.assertIn("styles/paper/style.css", files)
            self.assertNotIn("config.json", files)
            self.assertFalse(any(".workbuddy-ai" in f or f.endswith(".miora") for f in files))
            # 有 .git 且 git ls-files 成功：只采用 git 追踪清单（再过滤保护项）
            (src / ".git").mkdir()
            fake = subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout="VERSION\0styles/paper/style.css\0config.json\0.task/x\0\0", stderr="")
            with mock.patch.object(S.shutil, "which", return_value="/usr/bin/git"), \
                    mock.patch.object(S, "run_cmd", return_value=fake):
                gfiles = S.runtime_package_files(src)
            self.assertEqual(gfiles, ["VERSION", "styles/paper/style.css"])


if __name__ == "__main__":
    unittest.main()
