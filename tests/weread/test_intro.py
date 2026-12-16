#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""weread_intro.py / 元信息解析的回归：不碰 OCR / GUI。

锁住这几条最容易退化的口径：
  1. 元信息优先级 CLI > 详情页 OCR > 笔记导出 meta，缺字段一律「未获取」不补造；
  2. 评分只写微信读书推荐值原值（带点评人数），不换算 10 分制；
  3. 章节与重点章候选按 book-map 来，没有就留空并告警；
  4. pages 第一屏裁封面：挑有墨迹的一半并裁掉空白边；
  5. --check：占位符没填 / 阅读建议没落到章号 / 评分写成 10 分制 / 封面文件不存在 → 拦住；
     填好的完整页 → 通过。

用法：
  cd skills/anki-card-generator && python3 tests/weread/test_intro.py -v
"""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import weread_cover  # noqa: E402
import weread_intro  # noqa: E402
import weread_notes  # noqa: E402


def _box(text, y=0.5, h=0.018, x=0.10, w=0.4):
    return {"text": text, "x": x, "y": y, "w": w, "h": h}


class MetaParseTest(unittest.TestCase):
    def test_cover_parse_adds_rating_count_translator_publisher(self):
        boxes = [
            _box("《某书》"), _box("张三 著"), _box("李四 译"),
            _box("微信读书推荐值", 0.5), _box("88.5%", 0.45), _box("42人点评", 0.4),
            _box("出版社：测试出版社"), _box("12.5万字", 0.2), _box("1348人", 0.19),
        ]
        got = weread_cover.parse_cover(boxes)
        self.assertEqual(got["rating"], "88.5%")
        self.assertEqual(got["rating_count"], "42 人")
        self.assertEqual(got["translator"], "李四")
        self.assertEqual(got["publisher"], "测试出版社")
        self.assertEqual(got["words"], "12.5万字")

    def test_notes_meta_structured(self):
        meta = weread_notes.parse_meta([
            "《深度工作》", "作者：卡尔·纽波特", "译 者：宋伟", "出版社：江西人民出版社",
            "字数：15.3万字", "推荐值：91.2%", "ISBN：9787210093279",
        ])
        self.assertEqual(meta["title"], "深度工作")
        self.assertEqual(meta["author"], "卡尔·纽波特")
        self.assertEqual(meta["translator"], "宋伟")
        self.assertEqual(meta["publisher"], "江西人民出版社")
        self.assertEqual(meta["words"], "15.3万字")
        self.assertEqual(meta["rating"], "91.2%")
        self.assertEqual(meta["isbn"], "9787210093279")


class FieldResolveTest(unittest.TestCase):
    def test_priority_and_missing(self):
        f = weread_intro.normalize_fields(
            cli={"author": "手填作者"},
            detail={"author": "OCR作者", "words": "9.6万字", "rating": "80.4%",
                    "rating_count": "42 人"},
            notes_meta={"author": "导出作者", "publisher": "导出出版社", "rating": "70%"})
        self.assertEqual(f["author"]["value"], "手填作者")
        self.assertEqual(f["author"]["source"], "手动指定")
        self.assertEqual(f["words"]["value"], "9.6万字")
        self.assertEqual(f["words"]["source"], "封面/详情页截图 OCR")
        self.assertEqual(f["publisher"]["value"], "导出出版社")
        self.assertEqual(f["translator"]["value"], "未获取")
        self.assertEqual(f["isbn"]["value"], "未获取")

    def test_rating_text_keeps_weread_original(self):
        f = weread_intro.normalize_fields(detail={"rating": "80.4%", "rating_count": "42 人"})
        self.assertEqual(weread_intro.rating_text(f), "微信读书推荐值 80.4%（42 人点评）")
        empty = weread_intro.normalize_fields()
        self.assertEqual(weread_intro.rating_text(empty), "未获取")


class ChapterTest(unittest.TestCase):
    def test_collect_and_key_candidates(self):
        bm = {"chapters": [
            {"idx": 2, "title": "第2章 方法", "pages": [20, 60], "est_cards": 12, "chars": 9000},
            {"idx": 1, "title": "第1章 问题", "pages": [1, 19], "est_cards": 4, "chars": 4000},
            {"idx": 3, "title": "第3章 案例", "pages": [], "est_cards": 9, "chars": 7000},
        ]}
        chs = weread_intro.collect_chapters(bm)
        self.assertEqual([c["idx"] for c in chs], [1, 2, 3])
        cands = weread_intro.key_candidates(chs)
        self.assertEqual([c["idx"] for c in cands], [2, 3, 1])
        table = weread_intro.chapter_table(chs)
        self.assertIn("| 02 | 第2章 方法 | 20–60 | 12 |", table)
        self.assertIn("未获取", weread_intro.chapter_table([]))


class CoverTest(unittest.TestCase):
    def test_cover_from_first_page_picks_inked_half(self):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("Pillow 未安装")
        with tempfile.TemporaryDirectory() as td:
            pages = os.path.join(td, "pages")
            os.makedirs(pages)
            im = Image.new("RGB", (800, 1000), "white")
            d = ImageDraw.Draw(im)
            # 右半页中央画一块「封面」，左半页留白
            d.rectangle([500, 200, 720, 800], fill=(30, 80, 160))
            im.save(os.path.join(pages, "page_001-002.png"))

            cover = weread_intro.cover_from_first_page(pages)
            self.assertIsNotNone(cover)
            # 裁掉空白边后应接近色块尺寸，而不是整半页
            self.assertLess(cover.size[0], 400)
            self.assertLess(cover.size[1], 900)
            rgb = cover.convert("RGB").getpixel((cover.size[0] // 2, cover.size[1] // 2))
            self.assertGreater(rgb[2], rgb[0])  # 蓝色块

            dst = os.path.join(td, "figs", "书籍封面.png")
            weread_intro.save_cover(cover, dst, max_w=300)
            out = Image.open(dst)
            self.assertLessEqual(out.size[0], 300)


class CheckTest(unittest.TestCase):
    def _write(self, td, text, cover=True):
        notes = os.path.join(td, "notes")
        figs = os.path.join(td, "figs")
        os.makedirs(notes, exist_ok=True)
        os.makedirs(figs, exist_ok=True)
        if cover:
            open(os.path.join(figs, "书籍封面.png"), "wb").write(b"png")
        p = os.path.join(notes, "书籍介绍.md")
        open(p, "w", encoding="utf-8").write(text)
        return p

    GOOD = """# 《测试书》· 书籍介绍

![《测试书》封面](../figs/书籍封面.png)

## 基本信息

| 项 | 内容 |
|---|---|
| 书名 | 测试书 |
| 评分 | 微信读书推荐值 80.4%（42 人点评） |

## 这本书讲什么

- **一句话定位**：讲清楚如何把复杂问题拆成可验证的小步骤。
- **它回答的问题**：为什么大目标总落空？怎么拆才对？
- **适合谁读**：需要长期推进复杂项目的读者，无前置要求。
- **不建议谁读**：只想找速成模板的人。
- **前置知识**：无。

## 主要章节

| # | 章节 | 页码 | 预估卡 |
|---|---|---|---|
| 01 | 第1章 问题 | 1–20 | 6 |
| 02 | 第2章 方法 | 21–70 | 14 |

## 阅读建议

- **先读**：先读第1章建立问题框架，再直接跳到第2章的方法主干。
- **精读**：第2章是全书论证核心，预估 14 张卡，逐节精读并配自绘图。
- **可略读**：第3章案例与主线重复，扫一眼结论即可跳过。
- **配速**：共 3 章，每天 1 章，约 3 天读完。
- **怎么配合卡片复习**：按章子牌组顺序复习，每天新卡 20 张、复习优先。
- **读前先问**：我当前最大的目标为什么拆不动？我是不是在逃避验证？

## 数据来源

- 作者：封面/详情页截图 OCR（张三）
"""

    def test_good_page_passes(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, self.GOOD)
            res = weread_intro.check_intro(p)
            self.assertTrue(res["ok"], res["problems"])

    def test_skeleton_has_placeholders(self):
        with tempfile.TemporaryDirectory() as td:
            tpl = weread_intro.load_template()
            txt = weread_intro.fill(tpl, {
                "书名": "测试书", "封面": "![x](../figs/书籍封面.png)",
                "生成时间": "2026-12-16 10:00", "素材入口": "微信读书笔记导出",
                "作者": "张三", "译者": "未获取", "出版社": "未获取", "字数": "未获取",
                "评分": "未获取", "阅读进度": "未获取", "出版时间": "未获取", "ISBN": "未获取",
                "章节表": "| # | 章节 | 页码 | 预估卡 |\n|---|---|---|---|\n| 01 | 第1章 | 1–20 | 6 |",
                "章节统计": "共 1 章", "重点章候选": "—", "字段来源表": "- 作者：张三",
            })
            p = self._write(td, txt)
            res = weread_intro.check_intro(p)
            self.assertFalse(res["ok"])
            self.assertTrue(any(x.startswith("placeholder_left") for x in res["problems"]))
            self.assertGreaterEqual(
                sum(1 for x in res["problems"] if x.startswith("placeholder_left")), 10)

    def test_rejects_ten_point_rating_and_missing_cover_file(self):
        with tempfile.TemporaryDirectory() as td:
            bad = self.GOOD.replace("微信读书推荐值 80.4%（42 人点评）", "9.2/10")
            p = self._write(td, bad, cover=False)
            res = weread_intro.check_intro(p)
            self.assertFalse(res["ok"])
            self.assertTrue(any(x.startswith("rating_scale_invalid") for x in res["problems"]))
            self.assertTrue(any(x.startswith("cover_missing_file") for x in res["problems"]))

    def test_advice_needs_chapter_refs(self):
        with tempfile.TemporaryDirectory() as td:
            bad = (self.GOOD
                   .replace("先读第1章建立问题框架，再直接跳到第2章的方法主干", "先通读一遍全书，抓住整体感觉")
                   .replace("第2章是全书论证核心，预估 14 张卡，逐节精读并配自绘图", "把重点内容仔细看一遍，认真做点批注")
                   .replace("第3章案例与主线重复，扫一眼结论即可跳过", "案例部分扫一眼知道就行"))
            p = self._write(td, bad)
            res = weread_intro.check_intro(p)
            self.assertFalse(res["ok"])
            self.assertTrue(any(x.startswith("advice_no_chapter_ref") for x in res["problems"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)