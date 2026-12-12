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

import pathlib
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


class TestPrintPageFormat(unittest.TestCase):
    """真实书籍（本机实测《驾驭 Gemini 3 与 Nano Banana》）页脚是「N / 总页数」。"""

    def test_number_over_total_is_not_a_pair(self):
        nums, pairs, totals = weread_pipeline.parse_page_text("3/228")
        self.assertEqual(pairs, [], "3/228 不是相邻页对")
        self.assertIn(3, nums)
        self.assertIn(228, totals)

    def test_slash_swallowed_by_ocr(self):
        nums, pairs, totals = weread_pipeline.parse_page_text("71228", total=228, expected=7)
        self.assertIn(7, nums, "「7 / 228」被读成 71228 时应恢复 7")

    def test_ambiguous_prefix_dropped(self):
        nums, pairs, totals = weread_pipeline.parse_page_text("121228", total=228, expected=12)
        self.assertIn(12, nums)
        self.assertNotIn(121228, nums)

    def test_normal_pair_still_works(self):
        nums, pairs, totals = weread_pipeline.parse_page_text("54/55")
        self.assertIn((54, 55), pairs)


class TestPageAlign(unittest.TestCase):
    """客户端翻页把插图页也算一页，文件名页码 ≠ 书上印的页码。"""

    def _run(self, entries):
        import subprocess, shutil
        tmp = tempfile.mkdtemp(prefix="align_test_")
        os.makedirs(os.path.join(tmp, "pages"))
        json.dump({"entries": entries}, open(os.path.join(tmp, "page-map.json"), "w"))
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "weread_pipeline.py"), "align",
                            "--workdir", tmp], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.load(open(os.path.join(tmp, "page-align.json")))
        shutil.rmtree(tmp)
        return out

    def test_offset_applied_and_duplicate_flagged(self):
        entries = [
            {"file": "page_021-022.png", "expected": [21, 22],
             "detected_left": [21], "detected_right": [22]},
            {"file": "page_023-024.png", "expected": [23, 24],
             "detected_left": [21], "detected_right": [22]},   # 批间重叠
            {"file": "page_025-026.png", "expected": [25, 26],
             "detected_left": [23], "detected_right": [24]},
        ]
        out = self._run(entries)
        rows = {r["file"]: r for r in out["rows"]}
        self.assertEqual(rows["page_025-026.png"]["printed"], [23, 24])
        self.assertIn("page_023-024.png", out["duplicates"])

    def test_absurd_detection_ignored(self):
        entries = [
            {"file": "page_001-002.png", "expected": [1, 2],
             "detected_left": [1], "detected_right": [2]},
            {"file": "page_003-004.png", "expected": [3, 4],
             "detected_left": [1572], "detected_right": [4]},  # OCR 读花
        ]
        out = self._run(entries)
        rows = {r["file"]: r for r in out["rows"]}
        self.assertEqual(rows["page_003-004.png"]["printed"], [3, 4])


class TestIngestOutPath(unittest.TestCase):
    """--out 传目录时不该再套一层 ingest/，传 .json 时不该当目录。"""

    def test_out_dir_writes_flat(self):
        tmp = tempfile.mkdtemp(prefix="ingest_out_")
        md = os.path.join(tmp, "a.md")
        open(md, "w", encoding="utf-8").write("# 标题\n\n正文若干。\n")
        out = os.path.join(tmp, "ingest")
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "ingest_source.py"),
                            "--in", md, "--out", out],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(out, "chunks.json")))
        self.assertFalse(os.path.isdir(os.path.join(out, "ingest")))


class TestMediaPathResolution(unittest.TestCase):
    """cards.json 在 gen/ 里，但配图写成相对任务根的 figs/xxx.png —— 两处都要能找到。"""

    def test_media_relative_to_parent(self):
        import media_util
        tmp = tempfile.mkdtemp(prefix="media_test_")
        os.makedirs(os.path.join(tmp, "figs"))
        os.makedirs(os.path.join(tmp, "gen"))
        img = os.path.join(tmp, "figs", "a.png")
        open(img, "wb").close()
        mapping, sources, missing = media_util.build_media_map(
            ["figs/a.png"], os.path.join(tmp, "gen"))
        self.assertEqual(missing, [])
        self.assertIn("figs/a.png", mapping)

    def test_verify_missing_file_has_ok_key(self):
        import verify_apkg
        r = verify_apkg.verify("/nonexistent/x.apkg")
        self.assertIn("ok", r)
        self.assertFalse(r["ok"])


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


class TestDiagramWrap(unittest.TestCase):
    """回归：折行后的 <br/> 不能被转义成 &lt;br/&gt; 画进图里（字面出现“<br/>”）。"""

    def test_wrap_esc_keeps_real_break(self):
        import concept_diagram as cd
        out = cd.wrap_esc("材料放同一目录再分三类", 6)
        self.assertIn("<br/>", out)
        self.assertNotIn("&lt;br", out)

    def test_wrap_esc_escapes_user_text(self):
        import concept_diagram as cd
        out = cd.wrap_esc("a<b>c", 20)
        self.assertNotIn("<b>", out)
        self.assertIn("&lt;b&gt;", out)

    def test_dot_label_has_no_escaped_break(self):
        spec = {
            "title": "折行回归", "type": "flow", "theme": "paper",
            "nodes": [
                {"id": "a", "label": "第一步", "note": "这条说明足够长需要折成两行显示"},
                {"id": "b", "label": "第二步", "note": "短说明"},
            ],
            "edges": [{"from": "a", "to": "b"}],
        }
        tmp = tempfile.mkdtemp(prefix="cd_test_")
        sp = os.path.join(tmp, "s.json")
        with open(sp, "w", encoding="utf-8") as fh:
            json.dump(spec, fh, ensure_ascii=False)
        out = os.path.join(tmp, "s.png")
        rc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "concept_diagram.py"),
                             "--spec", sp, "--out", out], capture_output=True, text=True)
        self.assertEqual(rc.returncode, 0, rc.stderr)
        dot = out + ".dot"
        if os.path.exists(dot):
            text = open(dot, encoding="utf-8").read()
            self.assertNotIn("&lt;br/&gt;", text, "折行被转义，图上会出现字面 <br/>")
            self.assertIn("<br/>", text)


class TestDiagramFlowEdges(unittest.TestCase):
    """回归：flow 单列/两列蛇形两条分支的边属性拼接（曾把 esc(lab) 多传一个参数，
    %d 拿到字符串，任何带边标签的流程图都直接 TypeError 退出）。"""

    def _render(self, spec):
        tmp = tempfile.mkdtemp(prefix="cd_flow_")
        sp = os.path.join(tmp, "s.json")
        with open(sp, "w", encoding="utf-8") as fh:
            json.dump(spec, fh, ensure_ascii=False)
        out = os.path.join(tmp, "s.png")
        rc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "concept_diagram.py"),
                             "--spec", sp, "--out", out], capture_output=True, text=True)
        return rc, out

    def _spec(self, cols=None):
        spec = {
            "title": "五要素", "type": "flow", "theme": "paper",
            "nodes": [{"id": str(i), "label": "第%d步" % i, "note": "说明"} for i in range(1, 6)],
            "edges": [{"from": str(i), "to": str(i + 1), "label": "第%d转" % i}
                      for i in range(1, 5)],
        }
        if cols:
            spec["cols"] = cols
        return spec

    def test_flow_with_edge_labels_single_column(self):
        rc, out = self._render(self._spec(cols=1))
        self.assertEqual(rc.returncode, 0, rc.stderr)
        self.assertIn('label="第1转"', open(out + ".dot", encoding="utf-8").read())

    def test_flow_with_edge_labels_snake_columns(self):
        rc, out = self._render(self._spec(cols=2))
        self.assertEqual(rc.returncode, 0, rc.stderr)
        dot = open(out + ".dot", encoding="utf-8").read()
        self.assertIn('label="第1转"', dot)
        self.assertIn("rank=same", dot, "两列蛇形应生成同 rank 行")

    def test_flow_long_chain_defaults_to_columns(self):
        """5 节点带标签的竖链默认折两列，避免单列拉到 2000px+ 手机看不全。"""
        rc, out = self._render(self._spec())
        self.assertEqual(rc.returncode, 0, rc.stderr)
        self.assertIn("rank=same", open(out + ".dot", encoding="utf-8").read())


class TestMediaResolveFromCardsDir(unittest.TestCase):
    """回归：相对图片引用必须按 cards.json 目录解析，不能依赖进程 cwd。
    曾把 r=='' 分支写成直接用 p，从仓库根出包时 figs/*.png 全被判缺图。"""

    def test_relative_ref_resolves_against_cards_dir(self):
        import media_util
        tmp = tempfile.mkdtemp(prefix="media_test_")
        cards_dir = os.path.join(tmp, "gen")
        os.makedirs(os.path.join(cards_dir, "figs"))
        img = os.path.join(cards_dir, "figs", "a.png")
        with open(img, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n")
        old = os.getcwd()
        os.chdir(tempfile.gettempdir())   # 模拟「从别的目录调用脚本」
        try:
            mapping, sources, missing = media_util.build_media_map(["figs/a.png"], cards_dir, [])
        finally:
            os.chdir(old)
        self.assertEqual(missing, [], "相对引用被当成缺图")
        self.assertIn("figs/a.png", mapping)
        self.assertTrue(os.path.isabs(list(sources.values())[0]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
