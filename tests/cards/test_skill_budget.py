#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SKILL.md 体积上限（≤10KB）与按需 reference 链接有效性回归测试。"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class SkillBudgetAndLinksTest(unittest.TestCase):
    def test_skill_md_under_10kb(self):
        size = len((ROOT / "SKILL.md").read_bytes())
        self.assertLessEqual(size, 10240, "SKILL.md 体积 %d 字节超过 10KB，细节请下沉 references/" % size)

    def test_style_sync_marker_and_relative_links_valid(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("<!-- STYLE-SYNC:START -->", text)
        self.assertIn("<!-- STYLE-SYNC:END -->", text)
        for rel in re.findall(r"\]\((references/[^)#]+)(?:#[^)]*)?\)", text):
            self.assertTrue((ROOT / rel).is_file(), "SKILL.md 引用了不存在的文件: %s" % rel)


if __name__ == "__main__":
    unittest.main()
