#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LESSONS.md 现行规则与已废止归档分离的回归测试。"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ARCHIVED_TITLES = [
    "2026-12-20 · 逐卡主题配图：正面不剧透，离线要有兜底",
    "2026-12-20 · 专题必做图只认 AI 绘制的专题总结图",
    "2026-12-25 · 配图从「AI 文生图必做」切到「本地非 AI 默认」",
    "2026-12-28 · 专题总结图默认命令绕过本机 AI 路由（只认显式 --provider ai）",
]


class LessonsPolicySeparationTest(unittest.TestCase):
    def test_current_lessons_free_of_superseded_rules(self):
        text = (ROOT / "LESSONS.md").read_text(encoding="utf-8")
        current_body = text.split("## 现行有效条目（正文）", 1)[1]
        for title in ARCHIVED_TITLES:
            self.assertNotIn(title, current_body, "已废止条目仍留在现行正文: %s" % title)
        for banned in (
            "默认每卡至少一张主题图",
            "attach --require-all",
            "image_required`；非填空卡",
            "离线自绘降为单卡按需兜底",
            "可用→`provider=ai` + `ai_backend=local` 直出 `ai_local`",
        ):
            self.assertNotIn(banned, text, "废止规则短语仍出现在 LESSONS.md: %s" % banned)
        self.assertIn("test_token_budget.py", text)
        self.assertIn("references/lessons-archive.md", text)

    def test_archive_contains_moved_entries_with_disclaimer_and_replacement(self):
        arch_path = ROOT / "references/lessons-archive.md"
        self.assertTrue(arch_path.is_file())
        arch = arch_path.read_text(encoding="utf-8")
        self.assertIn("仅供追溯，禁止直接照此执行", arch)
        for title in ARCHIVED_TITLES:
            self.assertIn("## " + title, arch, "归档文件缺少条目: %s" % title)
        # 每条归档都标明废止部分与现行替代
        self.assertGreaterEqual(arch.count("废止部分："), len(ARCHIVED_TITLES))
        self.assertGreaterEqual(arch.count("现行替代："), len(ARCHIVED_TITLES))

    def test_lessons_entry_headings_format_and_unique(self):
        text = (ROOT / "LESSONS.md").read_text(encoding="utf-8")
        body = text.split("## 现行有效条目（正文）", 1)[1]
        heads = [l for l in body.splitlines() if l.startswith("## ")]
        for h in heads:
            self.assertRegex(h, r"^## \d{4}-\d{2}-\d{2} · .+$")
        self.assertEqual(len(heads), len(set(heads)), "现行条目存在重复标题")
        # 确保正文条目数没有因为拆分意外清空
        self.assertGreater(len(heads), 40)


if __name__ == "__main__":
    unittest.main()
