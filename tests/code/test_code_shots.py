#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码截图（code_shots.py）与 check_cards code_shot 校验的回归测试。

不依赖真实浏览器：渲染链路用 monkeypatch 替换 capture_html/is_blank_image，
只验证清单解析、行区间、折行、HTML 自包含、报告/哈希、挂卡备份与校验码。

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)

import browser_shot     # noqa: E402
import card_format      # noqa: E402
import check_cards      # noqa: E402
import code_shots       # noqa: E402

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None


def fake_capture(html_path, out_png, width, height, scale=1.0, **kwargs):
    im = Image.new("RGB", (max(2, int(width * scale)), max(2, int(height * scale))), (252, 250, 243))
    # 画几条深色横线，避免被空白检测判空
    for y in range(8, im.size[1], 24):
        for x in range(20, min(im.size[0], 300)):
            im.putpixel((x, y), (40, 30, 20))
    im.save(out_png)
    return {"png": out_png, "driver": "fake", "blocked_requests": 0, "network_blocked": True, "browser": "fake"}


class RenderHtmlTest(unittest.TestCase):
    def test_wrap_line_respects_display_width(self):
        line = "x = " + "a" * 120
        segs = code_shots.wrap_line(line, max_cols=40)
        self.assertGreater(len(segs), 1)
        for seg in segs:
            self.assertLessEqual(code_shots.code_highlight.display_width(seg), 40)
        cjk = "变量 = " + "中" * 30
        for seg in code_shots.wrap_line(cjk, max_cols=20):
            self.assertLessEqual(code_shots.code_highlight.display_width(seg), 20)

    def test_rows_keep_line_numbers_and_focus_labels(self):
        src = ["def f():", "    return 'a' * 80", "    pass"]
        rows, wrapped = code_shots.build_rows(src, 10, {10: None, 11: 1, 12: 2}, max_cols=18)
        self.assertIn(11, wrapped)
        self.assertEqual(rows[0]["line"], 10)
        # 第 11 行续行：cont=True、不重复显示行号/编号
        cont = [r for r in rows if r["line"] == 11 and r["cont"]]
        self.assertTrue(cont)
        self.assertIsNone(cont[0]["label"])
        first = [r for r in rows if r["line"] == 11 and not r["cont"]][0]
        self.assertEqual(first["label"], 1)

    def test_html_self_contained_and_highlighted(self):
        shot = {"name": "s", "file": "demo.py", "start": 1, "end": 3,
                "lang": "python", "title": "示例"}
        doc, w, h, wrapped, rows = code_shots.render_html(
            shot, ["def demo():", "    return 1", "demo()"], {1: 1, 3: 2}, 52, "paper")
        self.assertEqual(browser_shot.audit_offline_html(doc), [])
        self.assertIn('class="cl focus"', doc)
        self.assertIn('data-n="1"', doc)
        self.assertIn("tok-kw", doc)
        self.assertIn("L1–3", doc)
        self.assertGreater(w, 300)
        self.assertEqual(h, code_shots.HEAD_HEIGHT + code_shots.PAD_Y * 2 + 3 * code_shots.LINE_HEIGHT)
        self.assertNotIn("<script", doc)

    def test_dark_theme_palette(self):
        shot = {"name": "s", "file": "a.js", "start": 1, "end": 1, "lang": "javascript"}
        doc, *_ = code_shots.render_html(shot, ["const a = 1;"], {}, 52, "dark")
        self.assertIn("#1c2127", doc)
        self.assertIn(code_shots.PALETTE["dark"]["kw"], doc)


class ManifestAndPlanTest(unittest.TestCase):
    def _write(self, folder, rel, text):
        p = os.path.join(folder, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def test_plan_creates_unselected_candidates(self):
        with tempfile.TemporaryDirectory() as d:
            cards = {"deck": "x", "cards": [
                {"type": "code", "front": "问", "code": "a()\nb()", "code_ref": "src/a.py:3-4",
                 "code_lang": "python", "code_notes": [{"line": 3, "text": "x"}]},
                {"type": "qa", "front": "无代码", "back": "b"}]}
            cp = self._write(d, "gen/cards.json", json.dumps(cards, ensure_ascii=False))
            out = os.path.join(d, "plan", "code-shots.json")
            rc = code_shots.main(["plan", "--cards", cp, "--out", out])
            self.assertEqual(rc, 0)
            m = json.load(open(out, encoding="utf-8"))
            self.assertEqual(len(m["shots"]), 1)
            s = m["shots"][0]
            self.assertIs(s["selected"], False)
            self.assertEqual(s["card"], 1)
            self.assertEqual(s["start"], 3)
            self.assertTrue(s["caption"].startswith("代码截图："))
            # 全部 selected=false 时 render 必须报错跳过（不产生半成品）
            with self.assertRaises(SystemExit):
                code_shots.main(["render", "--manifest", out, "--code-root", d, "--out", os.path.join(d, "figs/code")])

    def test_resolve_shot_errors(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "a.py", "line1\nline2\n")
            cards = [{"type": "code", "front": "问", "code_ref": "a.py:1-2", "code_notes": []}]
            base = {"name": "s", "selected": True}
            # 行越界
            with self.assertRaises(SystemExit):
                code_shots.resolve_shot(dict(base, file="a.py", start=1, end=9), cards, d)
            # 路径越出 code_root
            with self.assertRaises(SystemExit):
                code_shots.resolve_shot(dict(base, file="../x.py", start=1, end=1), cards, d)
            # 卡号越界
            with self.assertRaises(SystemExit):
                code_shots.resolve_shot(dict(base, card=5), cards, d)
            # 没有 code_ref
            with self.assertRaises(SystemExit):
                code_shots.resolve_shot(dict(base, card=1), [{"type": "qa", "front": "x"}], d)

    def test_focus_outside_range_rejected(self):
        with self.assertRaises(SystemExit):
            code_shots.parse_focus({"name": "s", "focus": [99]}, 1, 10)
        focus, entries = code_shots.parse_focus({"name": "s", "focus": [2, {"line": 4, "label": "A"}]}, 1, 10)
        self.assertEqual(focus, {2: 1, 4: "A"})
        self.assertEqual(entries, [{"line": 2, "label": 1}, {"line": 4, "label": "A"}])


class RenderAttachAndCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="code_shots_test_")
        self.root = os.path.join(self.tmp, "repo")
        os.makedirs(self.root)
        src = "\n".join("line_%02d = %d" % (i, i) for i in range(1, 21)) + "\n"
        # 第 5 行故意超长，触发折行
        src = src.replace("line_05 = 5", "line_05 = '" + "x" * 120 + "'")
        with open(os.path.join(self.root, "demo.py"), "w", encoding="utf-8") as f:
            f.write(src)
        self.gen = os.path.join(self.tmp, "gen")
        os.makedirs(self.gen)
        self.cards_path = os.path.join(self.gen, "cards.json")
        self.cards = {"deck": "测试", "cards": [{
            "type": "code", "front": "demo 做了什么？", "back": "返回 1",
            "code_ref": "demo.py:4-8", "code_lang": "python",
            "code_notes": [{"line": 5, "text": "第 5 行"}, {"line": 7, "text": "第 7 行"}],
        }]}
        with open(self.cards_path, "w", encoding="utf-8") as f:
            json.dump(self.cards, f, ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _manifest(self):
        p = os.path.join(self.tmp, "plan", "code-shots.json")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        data = {"theme": "paper", "shots": [{
            "name": "01-demo", "card": 1, "pad_before": 2, "pad_after": 2,
            "selected": True, "title": "demo 片段",
        }]}
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return p

    @unittest.skipUnless(Image is not None, "需要 Pillow")
    def test_render_attach_report_and_checks(self):
        manifest = self._manifest()
        out = os.path.join(self.gen, "figs", "code")
        with patch.object(code_shots.browser_shot, "capture_html", side_effect=fake_capture), \
                patch.object(code_shots.browser_shot, "is_blank_image", return_value=(False, {})):
            rc = code_shots.main(["render", "--manifest", manifest, "--code-root", self.root,
                                  "--out", out, "--cards", self.cards_path,
                                  "--attach", self.cards_path, "--sheet-cols", "1"])
        self.assertEqual(rc, 0)
        cards = json.load(open(self.cards_path, encoding="utf-8"))["cards"]
        c = cards[0]
        self.assertEqual(c["image"], "figs/code/01-demo.png")
        self.assertTrue(c["image_caption"].startswith("代码截图："))
        self.assertEqual(c["image_origin"], "code_shot")
        self.assertEqual(c["image_scope"], "card")
        self.assertEqual(c["image_fit"], "contain")
        self.assertTrue(os.path.isfile(self.cards_path + ".before-code-shots.bak"))

        rep = json.load(open(os.path.join(out, "_report.json"), encoding="utf-8"))
        self.assertEqual(rep["schema"], "code_shots/v1")
        shot = rep["shots"][0]
        # card 简写：code_ref 4-8 × pad 2 → 2-10
        self.assertEqual((shot["file"], shot["start"], shot["end"]), ("demo.py", 2, 10))
        self.assertEqual([f["line"] for f in shot["focus"]], [5, 7])
        self.assertEqual(shot["cards"], [1])
        self.assertIn(5, shot["wrapped_lines"])
        self.assertEqual(len(shot["line_hashes"]), 9)
        self.assertTrue(shot["image_sha256"])
        self.assertTrue(os.path.isfile(os.path.join(out, "_report.md")))
        self.assertTrue(os.path.isfile(os.path.join(out, "_contact-sheet.jpg")))
        html = open(os.path.join(out, "01-demo.html"), encoding="utf-8").read()
        self.assertEqual(browser_shot.audit_offline_html(html), [])
        self.assertIn('data-n="1"', html)
        self.assertIn('data-n="2"', html)
        self.assertIn("↪", html)

        # check_cards：正常通过
        bad, warn = [], []
        args = types.SimpleNamespace(code_shots_report=None)
        st = check_cards.check_code_shots(cards, self.gen, args,
                                          lambda c_, k, m: bad.append(c_),
                                          lambda c_, k, m: warn.append(c_), code_root=self.root)
        self.assertEqual(bad, [])
        self.assertEqual(st["total"], 1)
        self.assertEqual(st["stale"], 0)

        # 图注不合规 → code_shot_caption_mismatch
        bad = []
        c2 = dict(c, image_caption="示意图")
        check_cards.check_code_shots([c2], self.gen, args,
                                     lambda c_, k, m: bad.append(c_), lambda c_, k, m: None, code_root=self.root)
        self.assertIn("code_shot_caption_mismatch", bad)

        # 源码改一行 → code_shot_stale
        with open(os.path.join(self.root, "demo.py"), "a", encoding="utf-8") as f:
            f.write("\n# changed\n")
        with open(os.path.join(self.root, "demo.py"), encoding="utf-8") as f:
            txt = f.read()
        txt = txt.replace("line_03 = 3", "line_03 = 333")
        with open(os.path.join(self.root, "demo.py"), "w", encoding="utf-8") as f:
            f.write(txt)
        bad = []
        st = check_cards.check_code_shots([c], self.gen, args,
                                          lambda c_, k, m: bad.append(c_), lambda c_, k, m: None, code_root=self.root)
        self.assertIn("code_shot_stale", bad)
        self.assertEqual(st["stale"], 1)

        # 图片被删/篡改 → code_shot_missing
        bad = []
        png_path = os.path.join(out, "01-demo.png")
        with open(png_path, "rb") as f:
            orig_png = f.read()
        with open(png_path, "ab") as f:
            f.write(b"x")
        check_cards.check_code_shots([c], self.gen, args,
                                     lambda c_, k, m: bad.append(c_), lambda c_, k, m: None, code_root=self.root)
        self.assertIn("code_shot_missing", bad)
        with open(png_path, "wb") as f:
            f.write(orig_png)

        # 图不在报告 → code_shot_report_missing
        c3 = dict(c, image="figs/code/other.png")
        with open(png_path, "rb") as f:
            orig_png = f.read()
        with open(os.path.join(out, "other.png"), "wb") as f:
            f.write(orig_png)
        bad = []
        check_cards.check_code_shots([c3], self.gen, args,
                                     lambda c_, k, m: bad.append(c_), lambda c_, k, m: None, code_root=self.root)
        self.assertIn("code_shot_report_missing", bad)

        # code_ref 不在截图范围 → code_shot_out_of_range
        bad = []
        c4 = dict(c, code_ref="demo.py:30-32")
        check_cards.check_code_shots([c4], self.gen, args,
                                     lambda c_, k, m: bad.append(c_), lambda c_, k, m: None, code_root=self.root)
        self.assertIn("code_shot_out_of_range", bad)

    @unittest.skipUnless(Image is not None, "需要 Pillow")
    def test_duplicate_and_overuse_warn(self):
        manifest = self._manifest()
        out = os.path.join(self.gen, "figs", "code")
        with patch.object(code_shots.browser_shot, "capture_html", side_effect=fake_capture), \
                patch.object(code_shots.browser_shot, "is_blank_image", return_value=(False, {})):
            code_shots.main(["render", "--manifest", manifest, "--code-root", self.root,
                             "--out", out, "--cards", self.cards_path,
                             "--attach", self.cards_path, "--no-contact-sheet"])
        cards = json.load(open(self.cards_path, encoding="utf-8"))["cards"]
        cards[0]["code"] = "x = 1"
        bad, warn = [], []
        args = types.SimpleNamespace(code_shots_report=None)
        check_cards.check_code_shots(cards, self.gen, args,
                                     lambda c_, k, m: bad.append(c_), lambda c_, k, m: warn.append(c_),
                                     code_root=self.root)
        self.assertEqual(bad, [])
        self.assertIn("code_shot_duplicate_code", warn)

    def test_manifest_without_code_shot_cards_reports_missing(self):
        self._manifest()
        bad = []
        check_cards.check_code_shots([{"type": "qa", "front": "q", "back": "a"}], self.gen,
                                     types.SimpleNamespace(code_shots_report=None),
                                     lambda c_, k, m: bad.append(c_), lambda c_, k, m: None)
        self.assertIn("code_shot_report_missing", bad)


if __name__ == "__main__":
    unittest.main()