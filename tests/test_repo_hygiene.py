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


if __name__ == "__main__":
    unittest.main()
