#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SKILL.md 体积上限（≤10KB）与按需 reference 链接有效性回归测试。"""

import re
import unittest
import urllib.parse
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

    def test_every_reference_is_linked_somewhere(self):
        # 路由完整性：每份 references/*.md 至少被 SKILL.md 或某份 references/*.md 显式提及
        # （markdown 链接或反引号路径均算），避免"最大参考无人知晓"的可发现性缺口（P1-1）。
        docs = {"SKILL.md": (ROOT / "SKILL.md").read_text(encoding="utf-8"),
                "LESSONS.md": (ROOT / "LESSONS.md").read_text(encoding="utf-8")}
        for p in (ROOT / "references").glob("*.md"):
            docs["references/" + p.name] = p.read_text(encoding="utf-8")
        orphans = []
        for p in sorted((ROOT / "references").glob("*.md")):
            mentioned = any(
                p.name in text for name, text in docs.items()
                if name != "references/" + p.name)
            if not mentioned:
                orphans.append(p.name)
        self.assertEqual(
            orphans, [],
            "这些 references/*.md 未被 SKILL.md 或任何 references/*.md 显式提及: %s" % orphans)


if __name__ == "__main__":
    unittest.main()
