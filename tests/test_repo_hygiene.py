# -*- coding: utf-8 -*-
"""仓库卫生回归：防止本机全局 gitignore 让新增测试文件漏提交。"""
import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class GitignoreTests(unittest.TestCase):
    def test_new_tests_under_code_dir_are_not_ignored(self):
        if not os.path.isdir(os.path.join(ROOT, ".git")):
            self.skipTest("not a git checkout")
        probes = [
            "tests/code/test_newly_added_case.py",
            "tests/test_newly_added_top_case.py",
            "docs/upgrade-new-version.md",
            ".github/workflows/ci.yml",
        ]
        for rel in probes:
            proc = subprocess.run(
                ["git", "check-ignore", "--quiet", rel],
                cwd=ROOT,
            )
            self.assertNotEqual(proc.returncode, 0, "%s should not be gitignored" % rel)


    def test_personal_files_are_not_tracked(self):
        if not os.path.isdir(os.path.join(ROOT, ".git")):
            self.skipTest("not a git checkout")
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=false", "ls-files"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )
        tracked = proc.stdout.splitlines()
        bad = [p for p in tracked if p.endswith(".miora") or p.startswith(".workbuddy-ai/")]
        self.assertEqual(bad, [], "personal local files must not be tracked in git: %s" % bad)


if __name__ == "__main__":
    unittest.main()
