#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C0.C 封面截图入口的回归：只测认书逻辑，不碰 OCR / GUI。

页面版式会变，所以这里用「假 OCR 结果」锁住三条最容易退化的规则：
  1. 封面上的超大字（SDD / 实战）不能压过详情页的完整书名行；
  2. 详情页「•作者」锚点能把书名和作者认对；
  3. 字数只从「9.6万字」这类形态取，别把「1348人」「8 字」凑成字数。

用法：
  cd skills/anki-card-generator && python3 tests/weread/test_cover.py -v
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import weread_cover  # noqa: E402


def box(text, y, h=0.018, x=0.10, w=0.4):
    return {"text": text, "x": x, "y": y, "w": w, "h": h}


# 一张真实详情页截图的 OCR 结果（已压缩成关键行）
DETAIL_PAGE = [
    box("微信读书", 0.976, 0.018),
    box("本书系统阐述了AI时代的规范驱动开发方法论。", 0.899, 0.017),
    box("黄佳著", 0.744, 0.017),
    box("SDD", 0.741, 0.135, 0.13, 0.25),
    box("实战", 0.655, 0.080, 0.13, 0.20),
    box("规范驱动", 0.58, 0.040, 0.13, 0.22),
    box("开发之道", 0.538, 0.040, 0.13, 0.22),
    box("SDD实战：规范驱动开发之道", 0.298, 0.019, 0.13, 0.30),
    box("•黄佳", 0.275, 0.015, 0.13, 0.08),
    box("微信读书推荐值", 0.222, 0.015),
    box("80.4%", 0.189, 0.021),
    box("42人点评", 0.176, 0.013),
    box("9.6万", 0.078, 0.019, 0.34, 0.06),
    box("1348人", 0.078, 0.019, 0.13, 0.07),
    box("字数", 0.101, 0.013, 0.35, 0.05),
]


class CoverParseTest(unittest.TestCase):
    def test_detail_page_title_beats_cover_big_text(self):
        got = weread_cover.parse_cover(DETAIL_PAGE)
        self.assertEqual(got["title"], "SDD实战：规范驱动开发之道")
        self.assertEqual(got["kind"], "detail")

    def test_author_from_anchor_or_zhe(self):
        got = weread_cover.parse_cover(DETAIL_PAGE)
        self.assertEqual(got["author"], "黄佳")

    def test_words_and_rating(self):
        got = weread_cover.parse_cover(DETAIL_PAGE)
        self.assertEqual(got["words"], "9.6万字")
        self.assertEqual(got["rating"], "80.4%")
        # 「1348人」不能被当成字数
        self.assertNotIn("1348", got["words"])

    def test_author_from_bullet_when_no_zhe(self):
        boxes = [b for b in DETAIL_PAGE if b["text"] != "黄佳著"]
        got = weread_cover.parse_cover(boxes)
        self.assertEqual(got["author"], "黄佳")

    def test_pure_cover_merges_big_lines(self):
        # 只有封面大标题、没有详情页文字：靠字号 + 收尾词兜底
        boxes = [
            box("SDD", 0.74, 0.13, 0.13, 0.25),
            box("实战", 0.65, 0.08, 0.13, 0.20),
            box("规范驱动", 0.58, 0.04, 0.13, 0.22),
            box("开发之道", 0.54, 0.04, 0.13, 0.22),
        ]
        got = weread_cover.parse_cover(boxes)
        self.assertEqual(got["kind"], "cover")
        self.assertTrue(got["title"], "纯封面也要能给出非空书名")

    def test_unreadable_returns_empty_title(self):
        got = weread_cover.parse_cover([box("微信读书", 0.97), box("80.4%", 0.19)])
        self.assertEqual(got["title"], "")
        self.assertEqual(got["author"], "")


class PlanTest(unittest.TestCase):
    def test_usable_client_prefers_gui(self):
        plan = weread_cover.build_plan({"title": "x"}, {"usable": True})
        self.assertEqual(plan["recommended"], "D-gui-capture")

    def test_unusable_client_falls_back(self):
        plan = weread_cover.build_plan({"title": "x"},
                                       {"usable": False, "blockers": ["没给屏幕录制"]})
        self.assertEqual(plan["recommended"], "A-notes-export")
        self.assertEqual(plan["why"], ["没给屏幕录制"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
