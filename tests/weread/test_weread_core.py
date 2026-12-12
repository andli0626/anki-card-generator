#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""轨道 C（微信读书）核心回归：不碰 GUI、不依赖真实书籍与 Anki。

覆盖点（都是历史上出过错的地方）：
  1. gutter_x 找中缝，而不是硬切 1/2；
  2. judge_page 页码判定：左右分条、成对 N/N+1、错页、扉页缺页；
  3. detect_regions 用文本框掩膜挖掉文字后仍能找到插图；
  4. crop_region 的 LR 跨中缝拼接宽度 > 半页；
  5. concept_diagram 自绘图渲出手机可用宽度（800–1100px）。

用法：
  cd skills/anki-card-generator && python3 tests/weread/test_weread_core.py -v
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, HERE)

import make_fixture  # noqa: E402
import weread_figures  # noqa: E402
import weread_pipeline  # noqa: E402


class FixtureCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="wr_test_")
        cls.page = make_fixture.build(cls.tmp)
        cls.workdir = cls.tmp
        with open(os.path.join(cls.tmp, "text_boxes.json"), encoding="utf-8") as fh:
            cls.text_boxes = json.load(fh)


class TestSplit(FixtureCase):
    def test_gutter_detects_seam(self):
        from PIL import Image
        im = Image.open(self.page)
        cut = weread_pipeline.gutter_x(im)
        self.assertLess(abs(cut - make_fixture.GUTTER_X), 40,
                        "中缝应在 x=800 附近，实际 %s" % cut)

    def test_split_outputs_two_sides(self):
        wd = os.path.join(self.tmp, "split")
        os.makedirs(os.path.join(wd, "pages"), exist_ok=True)
        target = os.path.join(wd, "pages", os.path.basename(self.page))
        if not os.path.exists(target):
            import shutil
            shutil.copy(self.page, target)
        rc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "weread_pipeline.py"),
                             "split", "--workdir", wd],
                            capture_output=True, text=True)
        self.assertEqual(rc.returncode, 0, rc.stderr)
        text_dir = os.path.join(wd, "text")
        self.assertTrue(os.path.exists(os.path.join(text_dir, "page_054-055_L.png")))
        self.assertTrue(os.path.exists(os.path.join(text_dir, "page_054-055_R.png")))
        from PIL import Image
        with Image.open(os.path.join(text_dir, "page_054-055_L.png")) as li:
            lw = li.width
        with Image.open(os.path.join(text_dir, "page_054-055_R.png")) as ri:
            rw = ri.width
        self.assertLess(abs(lw - rw), 40, "左右页宽度应接近：%s vs %s" % (lw, rw))


class TestJudgePage(unittest.TestCase):
    def test_normal_pair(self):
        v = weread_pipeline.judge_page(54, 55, {"L": {54}, "R": {55}}, [])
        self.assertTrue(v["ok"])
        self.assertEqual(v["confidence"], "high")

    def test_slash_pair(self):
        v = weread_pipeline.judge_page(54, 55, {"L": set(), "R": set()}, [(54, 55)])
        self.assertTrue(v["ok"])

    def test_wrong_page_rejected(self):
        # 文件名 054-055，但页面实际印着 92/93 —— 旧版会假通过
        v = weread_pipeline.judge_page(54, 55, {"L": {92}, "R": {93}}, [(92, 93)])
        self.assertFalse(v["ok"])
        self.assertEqual(v["confidence"], "low")
        self.assertIn("92/93", v["mismatch_pairs"])

    def test_year_number_does_not_pass(self):
        # 页脚出现 2024，不等于左页码命中
        v = weread_pipeline.judge_page(54, 55, {"L": {2024}, "R": {55}}, [])
        self.assertFalse(v["ok"])

    def test_chapter_title_page(self):
        v = weread_pipeline.judge_page(54, 55, {"L": {54}, "R": set()}, [], "Chapter 3")
        self.assertTrue(v["ok"])
        self.assertTrue(v["right_absent_chapter_title"])
        self.assertEqual(v["confidence"], "medium")

    def test_single_page_mode(self):
        v = weread_pipeline.judge_page(54, None, {"L": {54}, "R": set()}, [])
        self.assertTrue(v["ok"])


class TestFigureDetect(FixtureCase):
    def test_blue_block_found_after_masking_text(self):
        regions = weread_figures.detect_regions(self.page, self.text_boxes)
        self.assertTrue(regions, "应至少检出一个候选图区")
        best = max(regions, key=lambda r: r["area"])
        x0, y0, x1, y1 = best["box"]
        # 蓝块在整屏 x 0.59–0.91、y 0.48–0.69
        self.assertLess(abs(x0 - 0.59), 0.08)
        self.assertLess(abs(x1 - 0.91), 0.08)
        self.assertEqual(weread_figures.classify_half(best["box"]), "R")

    def test_crop_lr_wider_than_half(self):
        im, low = weread_figures.crop_region(self.page, "LR", [0.05, 0.45, 0.95, 0.72],
                                             scale=1, gutter=0.012)
        from PIL import Image
        with Image.open(self.page) as src:
            half = src.width / 2
        self.assertGreater(im.width, half * 1.5, "LR 拼接宽度应明显大于半页")
        self.assertGreaterEqual(im.width, weread_figures.MIN_WIDTH)
        self.assertFalse(low)

    def test_crop_box_is_right_region(self):
        box = weread_figures.to_half_box([0.59, 0.48, 0.91, 0.69], "R")
        im, _ = weread_figures.crop_region(self.page, "R", box, scale=1)
        # 原图蓝块 500×500，裁出来应接近正方形
        self.assertLess(abs(im.width - im.height), max(im.width, im.height) * 0.15)


class TestConceptDiagram(unittest.TestCase):
    def test_flow_phone_width(self):
        tmp = tempfile.mkdtemp(prefix="cd_test_")
        spec = os.path.join(tmp, "flow.json")
        out = os.path.join(tmp, "flow.png")
        with open(spec, "w", encoding="utf-8") as fh:
            json.dump({"type": "flow", "title": "RAG 四段",
                       "nodes": [{"id": "a", "label": "问题改写"},
                                 {"id": "b", "label": "向量召回"},
                                 {"id": "c", "label": "重排"},
                                 {"id": "d", "label": "生成并引用"}],
                       "edges": [["a", "b"], ["b", "c"], ["c", "d"]]}, fh, ensure_ascii=False)
        rc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "concept_diagram.py"),
                             "--spec", spec, "--out", out],
                            capture_output=True, text=True)
        self.assertEqual(rc.returncode, 0, rc.stderr)
        from PIL import Image
        with Image.open(out) as im:
            w, h = im.size
        self.assertGreaterEqual(w, 800, "手机端可读下限 800px")
        self.assertLessEqual(w, 1100, "超过 1080 应告警/拆图，实际 %s" % w)
        self.assertGreater(h, w * 0.4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
