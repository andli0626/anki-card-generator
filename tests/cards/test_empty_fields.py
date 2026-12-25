#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""空字段治理回归：可选空值不落盘 + 填空 Extra 为空拦截 + 空字段分布统计。

运行：
  python3 -m unittest discover -s tests/cards -p "test_*.py"
"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import check_cards  # noqa: E402
import plan_cards   # noqa: E402

CHUNK = {"rel": "wiki/a.md", "heading": ["场景说明"], "text": "原文内容"}


def atom(**kw):
    base = {"point_id": "p1", "chunk_id": "DOC-0001", "type": "qa",
            "category": "分类", "front": "这个功能怎么用？",
            "back": "<ul><li>第一步</li><li>第二步</li></ul>"}
    base.update(kw)
    return base


class TestBuildCardOmitsEmpty(unittest.TestCase):
    def test_optional_empty_fields_not_written(self):
        c = plan_cards.build_card(atom(), CHUNK, "2026-12-25 18:00", "分类")
        for key in ("summary", "concept", "links", "tags", "image", "image_caption"):
            self.assertNotIn(key, c)
        # 必填字段仍然齐全
        for key in ("type", "category", "source", "generated_at", "front", "back"):
            self.assertTrue(c.get(key), key)

    def test_optional_values_are_kept(self):
        c = plan_cards.build_card(atom(
            summary="一句结论", concept="概念A", links=["概念B"], tags=["国际化"],
            image="figs/a.png", image_caption="图注"), CHUNK, "2026-12-25 18:00", "分类")
        self.assertEqual(c["summary"], "一句结论")
        self.assertEqual(c["concept"], "概念A")
        self.assertEqual(c["links"], ["概念B"])
        self.assertEqual(c["tags"], ["国际化"])
        self.assertEqual(c["image"], "figs/a.png")
        self.assertEqual(c["image_caption"], "图注")

    def test_blank_strings_and_caption_without_image_are_omitted(self):
        c = plan_cards.build_card(atom(summary="  ", concept="", image="", image_caption=" 图注 "),
                                  CHUNK, "2026-12-25 18:00", "分类")
        for key in ("summary", "concept", "image", "image_caption"):
            self.assertNotIn(key, c)

    def test_cloze_image_is_kept(self):
        c = plan_cards.build_card(atom(type="cloze", text="A 是 {{c1::B}}。", extra="<ul><li>依据</li></ul>",
                                       image="figs/a.png", image_caption="图注"),
                                  CHUNK, "2026-12-25 18:00", "分类")
        self.assertEqual(c["image"], "figs/a.png")
        self.assertEqual(c["image_caption"], "图注")


class TestEmptyFieldChecks(unittest.TestCase):
    def _run(self, cards):
        cfg = {"deck": "测试::空字段", "generated_at": "2026-12-25 18:00",
               "model": {"fields": ["正面", "背面"]},
               "cloze_model": {"fields": ["Text", "Extra"]}, "cards": cards}
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "cards.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False)
            return check_cards.check(["--cards", path, "--allow-no-topic-image"])

    def test_cloze_empty_extra_is_bad(self):
        r = self._run([{"kid": "K-0001", "point_id": "p1", "type": "cloze", "category": "分类",
                        "source": "a.md §x", "generated_at": "2026-12-25 18:00",
                        "text": "A 是 {{c1::B}}。", "extra": ""}])
        codes = [p["code"] for p in r["problems"]]
        self.assertIn("empty_extra", codes)

    def test_empty_fields_distribution_is_reported(self):
        r = self._run([
            {"kid": "K-0001", "point_id": "p1", "type": "qa", "category": "分类",
             "source": "a.md §x", "generated_at": "2026-12-25 18:00",
             "front": "问一？", "back": "<ul><li>一</li><li>二</li></ul>"},
            {"kid": "K-0002", "point_id": "p2", "type": "qa", "category": "分类",
             "source": "a.md §x", "generated_at": "2026-12-25 18:00",
             "front": "问二？", "back": "<ul><li>一</li><li>二</li></ul>",
             "summary": "结论", "image": "figs/a.png", "image_caption": "图注"},
        ])
        ef = r["empty_fields"]
        self.assertEqual(ef["summary"], {"empty": 1, "total": 2})
        self.assertEqual(ef["image"], {"empty": 1, "total": 2})
        self.assertEqual(ef["image_caption"], {"empty": 1, "total": 2})


if __name__ == "__main__":
    unittest.main()