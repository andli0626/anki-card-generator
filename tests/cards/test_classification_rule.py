#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分类规则回归：用户未说明分类时必须自定并告知或询问用户，不得留空/写「未分类」。

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import check_cards  # noqa: E402
import plan_cards   # noqa: E402

CHUNK = {"rel": "wiki/a.md", "heading": ["场景说明"], "text": "原文内容"}


class TestClassificationRuleDocs(unittest.TestCase):
    def test_skill_md_has_classification_rule(self):
        with open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("## 0. 先定笔记分类", text)
        self.assertIn("用户未说明分类", text)
        self.assertIn("自己定", text)
        self.assertIn("让用户定", text)
        self.assertIn("未分类", text)

    def test_repo_mode_mentions_classification_rule(self):
        with open(os.path.join(SKILL, "references", "repo-mode.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("先定笔记分类", text)
        self.assertIn("未说明时", text)


class TestClassificationRuleOutputs(unittest.TestCase):
    def test_writing_rules_contains_classification_rule(self):
        args = types.SimpleNamespace(type_mix="qa:65,cloze:25,judge:5,mcq:5",
                                     per_1k="3-6", profile="tech")
        rules = plan_cards.render_writing_rules(args)
        self.assertIn("每条 atom 的 `category` 必填", rules)
        self.assertIn("不得留空", rules)
        self.assertIn("未分类", rules)
        self.assertIn("先定笔记分类", rules)

    def test_brief_contains_classification_reminder(self):
        with tempfile.TemporaryDirectory() as td:
            args = types.SimpleNamespace(chunks=os.path.join(td, "chunks.json"))
            md = plan_cards.build_brief_md([], {}, args, 0, 0, [], 0)
        self.assertIn("## 分类规则", md)
        self.assertIn("先定笔记分类", md)
        self.assertIn("未分类", md)


class TestUncategorizedBlocking(unittest.TestCase):
    def test_build_card_no_silent_uncategorized_fallback(self):
        atom = {"point_id": "p1", "chunk_id": "DOC-0001", "type": "qa",
                "front": "问一？", "back": "<ul><li>一</li><li>二</li></ul>"}
        c = plan_cards.build_card(atom, CHUNK, "2026-12-25 18:00", "")
        self.assertEqual(c["category"], "")

    def test_build_card_uses_deck_default_category(self):
        atom = {"point_id": "p1", "chunk_id": "DOC-0001", "type": "qa",
                "front": "问一？", "back": "<ul><li>一</li><li>二</li></ul>"}
        c = plan_cards.build_card(atom, CHUNK, "2026-12-25 18:00", "后端")
        self.assertEqual(c["category"], "后端")

    def _check(self, cards):
        cfg = {"deck": "测试::分类", "generated_at": "2026-12-25 18:00",
               "model": {"fields": ["正面", "背面"]},
               "cloze_model": {"fields": ["Text", "Extra"]}, "cards": cards}
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "cards.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False)
            return check_cards.check(["--cards", path, "--allow-no-topic-image"])

    def test_check_cards_rejects_empty_category(self):
        r = self._check([{"kid": "K-0001", "point_id": "p1", "type": "qa", "category": "",
                          "source": "a.md §x", "generated_at": "2026-12-25 18:00",
                          "front": "问一？", "back": "<ul><li>一</li><li>二</li></ul>"}])
        codes = [p["code"] for p in r["problems"]]
        self.assertIn("no_category", codes)

    def test_check_cards_rejects_uncategorized_placeholder(self):
        r = self._check([{"kid": "K-0001", "point_id": "p1", "type": "qa", "category": "未分类",
                          "source": "a.md §x", "generated_at": "2026-12-25 18:00",
                          "front": "问一？", "back": "<ul><li>一</li><li>二</li></ul>"}])
        codes = [p["code"] for p in r["problems"]]
        self.assertIn("uncategorized_category", codes)

    def test_check_cards_accepts_real_category(self):
        r = self._check([{"kid": "K-0001", "point_id": "p1", "type": "qa", "category": "后端",
                          "source": "a.md §x", "generated_at": "2026-12-25 18:00",
                          "front": "问一？", "back": "<ul><li>一</li><li>二</li></ul>"}])
        codes = [p["code"] for p in r["problems"]]
        self.assertNotIn("no_category", codes)
        self.assertNotIn("uncategorized_category", codes)


if __name__ == "__main__":
    unittest.main()