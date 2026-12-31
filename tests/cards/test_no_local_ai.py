#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用户明确「不用本地 AI 生成图片」（`--no-local-ai`）回归测试。

覆盖：
  - topic 默认 auto + 本机可用 + `--no-local-ai`：不探测本机、不出 ai_local，落到 draw.io/Pillow 自绘
  - topic `--provider ai --ai-backend local|auto` + `--no-local-ai`：硬报错 local_ai_forbidden（退出 1，不静默改走公网）
  - topic `--ai-backend online` + `--no-local-ai`：不受影响（公网三步）
  - topic `--bg ai` + `--no-local-ai`：回退纯 CSS 背景，不调本机模型
  - render `--provider ai-local` + `--no-local-ai`：硬报错
  - attach `--origin ai_local` / spec item origin=ai_local + `--no-local-ai`：硬报错
  - check_cards `--no-local-ai`：任何 ai_local 卡都是硬问题 local_ai_image_forbidden（`--allow-legacy-ai` 也不降级）
  - check_cards 不带该参数：行为不变（回归护栏）
  - delivery：`--no-local-ai` 透传给 check_cards

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import io
import json
import os
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import card_illustration as ci  # noqa: E402
import check_cards  # noqa: E402
import delivery  # noqa: E402

AVAIL = {"available": True, "reasons": [], "generator": "qwen-image-2.1-turbo", "model": "turbo_int8"}


def _write_png(path, size=(1200, 896)):
    from PIL import Image
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (232, 238, 244)).save(str(path), "PNG")


def _atom(**over):
    a = {"point_id": "p1", "chunk_id": "DOC-0001", "type": "qa", "category": "分类",
         "front": "这个功能怎么用？", "back": "<ul><li>第一步</li><li>第二步</li></ul>"}
    a.update(over)
    return a


def _card(kid, **kw):
    c = {"kid": kid, "point_id": "p" + kid[-1], "type": "qa", "category": "分类",
         "source": "a.md §1", "generated_at": "2026-12-31 10:00",
         "front": "问题%s？" % kid, "back": "<ul><li>一</li><li>二</li></ul>"}
    c.update(kw)
    return c


class NoLocalAiCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "out"
        (self.root / "plan" / "atoms").mkdir(parents=True)
        self.atoms = self.root / "plan" / "atoms" / "part-01.json"
        self.atoms.write_text(json.dumps({"atoms": [_atom()]}, ensure_ascii=False), encoding="utf-8")

    def _poster_off(self):
        """模拟本机无 Chrome/排字合成不可用（默认 auto 才会落到本机模型 / draw.io 旧路线）。"""
        return mock.patch.object(ci.tp, "chrome_available", return_value=False)

    def _run(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            ci.main(list(argv))
        return out.getvalue(), err.getvalue()

    def _expect_forbidden(self, *argv):
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, redirect_stdout(io.StringIO()), redirect_stderr(err):
            ci.main(list(argv))
        self.assertEqual(cm.exception.code, 1)
        payload = json.loads(err.getvalue())
        self.assertEqual(payload["error"], "local_ai_forbidden")
        self.assertIn("--no-local-ai", payload["message"])
        return payload

    def test_topic_auto_skips_local_ai_even_when_available(self):
        """默认 auto + 本机可用 + --no-local-ai：一次都不探测/调用本机模型，直接落非 AI 自绘。"""
        with self._poster_off(), \
                mock.patch.object(ci.local_ai, "probe", return_value=AVAIL) as probe, \
                mock.patch.object(ci.local_ai, "generate") as gen:
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--no-local-ai")
        probe.assert_not_called()
        gen.assert_not_called()
        res = json.loads(out)
        self.assertEqual(res["status"], "rendered")
        self.assertIn(res["provider"], ("drawio", "pillow"))
        self.assertEqual(res["origin"], "self")
        self.assertEqual(res["scope"], "topic")
        self.assertFalse(res["ai_used"])
        self.assertIn("自绘", res["caption"])
        row = json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"][0]
        self.assertEqual(row["image_origin"], "self")
        self.assertEqual(row["image_scope"], "topic")

    def test_topic_explicit_ai_conflicts_with_no_local_ai(self):
        """显式 --provider ai 且后端是 local/auto：硬报错，不静默改走公网。"""
        for backend in ("local", "auto"):
            with self.subTest(backend=backend):
                self._expect_forbidden("topic", "--atoms", str(self.atoms),
                                       "--provider", "ai", "--ai-backend", backend, "--no-local-ai")

    def test_topic_online_backend_still_allowed(self):
        """--ai-backend online 是公网路径，不受 --no-local-ai 影响（仍需用户明确同意）。"""
        with mock.patch.object(ci.local_ai, "probe") as probe, \
                mock.patch.object(ci.local_ai, "generate") as gen:
            out, err = self._run("topic", "--atoms", str(self.atoms),
                                 "--ai-backend", "online", "--no-local-ai")
        probe.assert_not_called()
        gen.assert_not_called()
        self.assertNotIn("local_ai_forbidden", err)
        res = json.loads(out)
        self.assertEqual(res["status"], "need")
        self.assertEqual(res["ai_backend"], "online")

    def test_topic_bg_ai_falls_back_to_css(self):
        """排字合成的 --bg ai（本机模型画无文字底图）在 --no-local-ai 下回退纯 CSS。"""
        captured = {}

        def fake_poster(overview, out_png, **kw):
            captured["bg"] = kw.get("bg")
            _write_png(out_png)
            return {"warnings": [], "template": "ga-chengdu", "layout": "row",
                    "background": "css-vector", "html": "<html></html>", "render_s": 0.1}

        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=fake_poster), \
                mock.patch.object(ci.local_ai, "probe") as probe, \
                mock.patch.object(ci.local_ai, "generate") as gen:
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--bg", "ai", "--no-local-ai")
        probe.assert_not_called()
        gen.assert_not_called()
        self.assertEqual(captured["bg"], "css")
        res = json.loads(out)
        self.assertEqual(res["origin"], "poster")
        self.assertTrue(any("--no-local-ai" in w for w in res.get("warnings") or []), res.get("warnings"))

    def test_render_ai_local_forbidden(self):
        cfile = self.tmp / "render" / "gen" / "cards.json"
        cfile.parent.mkdir(parents=True)
        delivery.write(cfile, {"deck": "测试专题", "cards": [_card("K-0001")]})
        with mock.patch.object(ci.local_ai, "probe") as probe, \
                mock.patch.object(ci.local_ai, "generate") as gen:
            self._expect_forbidden("render", "--cards", str(cfile), "--provider", "ai-local", "--no-local-ai")
        probe.assert_not_called()
        gen.assert_not_called()

    def test_attach_ai_local_forbidden(self):
        cfile = self.tmp / "attach" / "gen" / "cards.json"
        cfile.parent.mkdir(parents=True)
        delivery.write(cfile, {"deck": "测试专题", "cards": [_card("K-0001")]})
        png = self.tmp / "attach" / "img.png"
        _write_png(png, (300, 200))
        spec = {"items": [{"scope": "card", "kid": "K-0001", "point_id": "p1",
                           "origin": "ai_local", "out": str(png),
                           "caption": "本机模型单卡图", "title": "测试"}]}
        sp = self.tmp / "attach" / "spec.json"
        sp.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

        # 显式 --origin ai_local
        self._expect_forbidden("attach", "--cards", str(cfile), "--spec", str(sp),
                               "--origin", "ai_local", "--no-local-ai")
        # spec item 自带 origin=ai_local（命令行仍是默认 self）
        self._expect_forbidden("attach", "--cards", str(cfile), "--spec", str(sp), "--no-local-ai")
        # 卡片未被改写
        self.assertNotIn("image", delivery.read(cfile)["cards"][0])


class NoLocalAiCheckTests(unittest.TestCase):
    def _run_cards(self, cards, extra=()):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            for c in cards:
                img = c.get("image")
                if img and not os.path.isabs(img):
                    p = base / img
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"\x89PNG\r\n\x1a\n")
            cfg = {"deck": "测试::禁本地AI", "generated_at": "2026-12-31 10:00",
                   "model": {"fields": ["正面", "背面"]},
                   "cloze_model": {"fields": ["Text", "Extra"]}, "cards": cards}
            path = base / "cards.json"
            path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            return check_cards.check(["--cards", str(path), *extra])

    def _ai_local_cards(self):
        return [
            _card("K-0001", image="figs/t.png", image_caption="专题图：本机AI总览——一图看懂",
                  image_origin="ai_local", image_scope="topic"),
            _card("K-0002", image="figs/c.png", image_caption="AI图：本机模型单卡图——先看主线",
                  image_origin="ai_local", image_scope="card"),
        ]

    def test_no_local_ai_flags_every_ai_local_card(self):
        r = self._run_cards(self._ai_local_cards(), ["--no-local-ai"])
        codes = [p["code"] for p in r["problems"]]
        self.assertIn("local_ai_image_forbidden", codes)
        self.assertFalse(r["ok"])
        self.assertEqual(r["local_ai_images"], {"total": 2, "topic": 1, "card": 1})

    def test_allow_legacy_ai_does_not_downgrade(self):
        """用户明确要求是硬约束：--allow-legacy-ai 不得把它降成告警。"""
        r = self._run_cards(self._ai_local_cards(), ["--no-local-ai", "--allow-legacy-ai"])
        self.assertIn("local_ai_image_forbidden", [p["code"] for p in r["problems"]])
        self.assertNotIn("local_ai_image_forbidden", [w["code"] for w in r["warnings"]])
        self.assertFalse(r["ok"])

    def test_without_flag_behavior_unchanged(self):
        """回归护栏：不带 --no-local-ai 时 ai_local 仍然合法。"""
        r = self._run_cards(self._ai_local_cards())
        self.assertNotIn("local_ai_image_forbidden", [p["code"] for p in r["problems"]])
        self.assertTrue(r["ok"], r["problems"])

    def test_no_local_ai_does_not_relax_topic_evidence_gate(self):
        """--no-local-ai 只加严不放宽：来历不明的 self 专题图仍报 topic_illustration_local_required。"""
        r = self._run_cards([
            _card("K-0001", image="figs/s.png", image_caption="专题图：自绘总览（自绘）",
                  image_origin="self", image_scope="topic"),
        ], ["--no-local-ai"])
        self.assertIn("topic_illustration_local_required", [p["code"] for p in r["problems"]])


class NoLocalAiDeliveryTests(unittest.TestCase):
    def _merge(self, no_local_ai):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            root, stage = tmp / "root", tmp / "stage"
            (stage / "gen").mkdir(parents=True)
            (root / "plan").mkdir(parents=True)
            old = {"deck": "禁本地AI", "decks": [], "model": {"id": 1}, "cloze_model": {"id": 2}, "cards": []}
            captured = {}

            def fake_merge(argv):
                delivery.write(stage / "gen/cards.json", dict(old, cards=[{
                    "point_id": "a", "kid": "K-0001", "front": "问？", "back": "<ul><li>答</li></ul>"}]))
                return 0

            def fake_check(argv, media_base=None):
                captured["check_argv"] = list(argv)
                return {"ok": True, "problems": [], "warnings": []}

            args = Namespace(atoms=None, subdeck=None, category=None, style=None, deck_id=None,
                             model_id=None, cloze_model_id=None, profile="tech",
                             claims=None, code_root=None, quote_source=None, figure_map=None,
                             code_map=None, web_media_root=None, require_all_images=False,
                             allow_no_topic_image=True, allow_no_self_image=False,
                             no_local_ai=no_local_ai)
            with mock.patch.object(delivery.plan_cards, "main", side_effect=fake_merge), \
                    mock.patch.object(delivery.check_cards, "check", side_effect=fake_check):
                delivery.merge(args, root, stage, old, root / "chunks.json")
            return captured["check_argv"]

    def test_delivery_passes_no_local_ai_to_check_cards(self):
        self.assertIn("--no-local-ai", self._merge(True))

    def test_delivery_without_flag_does_not_pass_it(self):
        self.assertNotIn("--no-local-ai", self._merge(False))


if __name__ == "__main__":
    unittest.main()
