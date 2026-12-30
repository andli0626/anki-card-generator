#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配图 AI 配额收敛（每专题最多 1 张专题总结图，单卡禁 AI）回归测试。

覆盖：
  - 非专题 AI 图 → ai_image_non_topic 且 ok=false
  - 2 张专题 AI 图 → ai_image_over_budget
  - 1 张专题 AI + self/book/web/code 本地/原文图 → 通过
  - ai_policy=off 下任何 AI 图 → ai_image_disabled
  - --allow-legacy-ai 把 AI 规则降为 warning
  - attach 拒绝写回单卡 AI 图 / 允许写回专题 AI 图
  - spec 子命令（单卡 AI 清单）已停用
  - review_brief_md 含 AI 配图来源统计行
  - delivery.merge 透传 --ai-policy 与 --allow-legacy-ai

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
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import card_illustration as ci  # noqa: E402
import check_cards  # noqa: E402
import delivery  # noqa: E402


def card(kid, **kw):
    c = {
        "kid": kid, "point_id": "p" + kid[-1], "type": "qa", "category": "分类",
        "source": "a.md §1", "generated_at": "2026-12-25 18:00",
        "front": "问题%s？" % kid, "back": "<ul><li>一</li><li>二</li></ul>",
    }
    c.update(kw)
    return c


class AiPolicyCheckTests(unittest.TestCase):
    def _run(self, cards, extra=()):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "figs").mkdir()
            for c in cards:
                img = c.get("image")
                if img and not os.path.isabs(img):
                    p = base / img
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"\x89PNG\r\n\x1a\n")
            cfg = {"deck": "测试::AI配额", "generated_at": "2026-12-25 18:00",
                   "model": {"fields": ["正面", "背面"]},
                   "cloze_model": {"fields": ["Text", "Extra"]}, "cards": cards}
            path = base / "cards.json"
            path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            return check_cards.check(["--cards", str(path), *extra])

    def test_non_topic_ai_is_bad(self):
        r = self._run([card("K-0001", image="figs/card.png", image_caption="主题图：单卡",
                            image_origin="ai")], extra=("--allow-no-topic-image",))
        codes = [p["code"] for p in r["problems"]]
        self.assertIn("ai_image_non_topic", codes)
        self.assertFalse(r["ok"])
        self.assertEqual(r["ai_images"]["card"], 1)

    def test_two_topic_ai_exceed_budget(self):
        r = self._run([
            card("K-0001", image="figs/t1.png", image_caption="专题图：专题一——总览",
                 image_origin="ai", image_scope="topic"),
            card("K-0002", image="figs/t2.png", image_caption="专题图：专题二——总览",
                 image_origin="ai", image_scope="topic"),
        ])
        codes = [p["code"] for p in r["problems"]]
        self.assertIn("ai_image_over_budget", codes)
        self.assertFalse(r["ok"])
        self.assertEqual(r["ai_images"]["topic"], 2)
        self.assertTrue(r["ai_images"]["exceeded"])

    def test_one_topic_ai_plus_local_and_source_images_passes(self):
        r = self._run([
            card("K-0001", image="figs/topic.png", image_caption="专题图：测试总览——一图看懂",
                 image_origin="ai", image_scope="topic"),
            card("K-0002", image="figs/self.png", image_caption="自绘：主题图「结构」——先看主线",
                 image_origin="self"),
            card("K-0003", image="figs/book.png", image_caption="原书图：分层结构", image_origin="book"),
            card("K-0004", image="figs/code.png", image_caption="代码结构图：调用链", image_origin="code"),
            card("K-0005", image="figs/web.png", image_caption="原文图：流程图", image_origin="web"),
        ])
        r = self._run([
            card("K-0001", image="figs/topic.png", image_caption="专题图：测试总览——一图看懂",
                 image_origin="ai", image_scope="topic"),
            card("K-0002", image="figs/self.png", image_caption="自绘：主题图「结构」——先看主线",
                 image_origin="self"),
            card("K-0003", image="figs/book.png", image_caption="原书图：分层结构", image_origin="book"),
            card("K-0004", image="figs/code.png", image_caption="代码结构图：调用链", image_origin="code"),
            card("K-0005", image="figs/web.png", image_caption="原文图：流程图", image_origin="web"),
        ], extra=("--allow-local-ai-fallback",))
        self.assertEqual(r["problems"], [])
        self.assertTrue(r["ok"])
        ai = r["ai_images"]
        self.assertEqual((ai["total"], ai["topic"], ai["card"], ai["policy"],
                          ai["max_per_topic"], ai["exceeded"]), (1, 1, 0, "topic-only", 1, False))

    def test_local_ai_available_blocks_non_local_topic_image(self):
        """无 manifest 证据的自手绘 self 专题图被 topic_illustration_local_required 阻断，且卡检不实时 probe。"""
        with mock.patch("local_image_backend.probe", side_effect=AssertionError("卡检不得调用实时 probe")), \
                mock.patch("topic_poster.chrome_available", side_effect=AssertionError("卡检不得探测 Chrome")):
            r = self._run([card("K-0001", image="figs/topic.png", image_caption="专题图：测试总览（自绘）",
                                image_origin="self", image_scope="topic")])
            self.assertIn("topic_illustration_local_required", [p["code"] for p in r["problems"]])
            self.assertFalse(r["ok"])
            allowed = self._run([card("K-0001", image="figs/topic.png", image_caption="专题图：测试总览（自绘）",
                                      image_origin="self", image_scope="topic")],
                                extra=("--allow-local-ai-fallback",))
            self.assertTrue(allowed["ok"], allowed["problems"])

    def test_local_ai_available_accepts_ai_local_topic(self):
        avail = {"available": True, "model": "turbo_int8"}
        with mock.patch("local_image_backend.probe", return_value=avail):
            r = self._run([card("K-0001", image="figs/topic.png", image_caption="专题图：测试总览——一图看懂",
                                image_origin="ai_local", image_scope="topic")])
            self.assertTrue(r["ok"], r["problems"])
            self.assertEqual(r["local_ai_images"]["topic"], 1)

    def test_standard_manifest_fallback_allowed_without_any_probe(self):
        """标准命令落盘的 drawio/pillow 降级 manifest 证据放行，即使实时 probe 一碰就炸。"""
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "figs" / "illustrations").mkdir(parents=True)
            png = base / "figs/illustrations/topic-self.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\n")
            (base / "figs/illustrations/manifest.json").write_text(json.dumps({
                "version": 1, "images": [{
                    "id": "t1", "image": str(png.resolve()), "image_ref": "figs/illustrations/topic-self.png",
                    "origin": "self", "scope": "topic", "provider": "drawio",
                }]
            }), encoding="utf-8")
            cfg = {"deck": "测试::AI配额", "generated_at": "2026-12-25 18:00",
                   "model": {"fields": ["正面", "背面"]},
                   "cloze_model": {"fields": ["Text", "Extra"]},
                   "cards": [card("K-0001", image="figs/illustrations/topic-self.png",
                                 image_caption="专题图：测试总览（自绘）", image_origin="self", image_scope="topic")]}
            cpath = base / "cards.json"
            cpath.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            with mock.patch("local_image_backend.probe", side_effect=AssertionError("禁止 probe")), \
                    mock.patch("topic_poster.chrome_available", side_effect=AssertionError("禁止 chrome probe")):
                r = check_cards.check(["--cards", str(cpath)])
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(r["topic_illustration_policy"]["mode"], "manifest")

    def test_explicit_topic_provider_drawio_policy_allows_without_manifest(self):
        pol = {"ai_policy": "topic-only", "ai_max_per_topic": 1,
               "topic_provider": "drawio", "card_provider": "local"}
        with mock.patch.object(check_cards.cf, "illustration_policy", return_value=pol), \
                mock.patch("local_image_backend.probe", side_effect=AssertionError("禁止 probe")):
            r = self._run([card("K-0001", image="figs/topic.png", image_caption="专题图：测试总览（自绘）",
                                image_origin="self", image_scope="topic")])
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(r["topic_illustration_policy"]["mode"], "explicit-config")

    def test_ai_policy_off_blocks_any_ai(self):
        r = self._run([
            card("K-0001", image="figs/topic.png", image_caption="专题图：测试总览——一图看懂",
                 image_origin="ai", image_scope="topic"),
        ], extra=("--ai-policy", "off"))
        codes = [p["code"] for p in r["problems"]]
        self.assertIn("ai_image_disabled", codes)
        self.assertFalse(r["ok"])

    def test_allow_legacy_ai_downgrades_to_warning(self):
        r = self._run([card("K-0001", image="figs/card.png", image_caption="主题图：单卡",
                            image_origin="ai")],
                      extra=("--allow-no-topic-image", "--allow-legacy-ai", "--allow-local-ai-fallback"))
        self.assertEqual(r["problems"], [])
        self.assertTrue(r["ok"])
        wcodes = [w["code"] for w in r["warnings"]]
        self.assertIn("ai_image_non_topic", wcodes)

        r2 = self._run([
            card("K-0001", image="figs/t1.png", image_caption="专题图：专题一——总览",
                 image_origin="ai", image_scope="topic"),
            card("K-0002", image="figs/t2.png", image_caption="专题图：专题二——总览",
                 image_origin="ai", image_scope="topic"),
        ], extra=("--allow-legacy-ai", "--allow-local-ai-fallback"))
        self.assertEqual(r2["problems"], [])
        self.assertIn("ai_image_over_budget", [w["code"] for w in r2["warnings"]])


class AiIllustrationCommandsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "out"
        (self.root / "plan" / "atoms").mkdir(parents=True)
        self.atoms = self.root / "plan" / "atoms" / "part-01.json"
        self.atom = {
            "point_id": "p1", "chunk_id": "DOC-0001", "type": "qa", "category": "分类",
            "front": "这个功能怎么用？", "back": "<ul><li>第一步</li><li>第二步</li></ul>",
        }
        self.atoms.write_text(json.dumps({"atoms": [self.atom]}, ensure_ascii=False), encoding="utf-8")

    def _run(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            ci.main(list(argv))
        return out.getvalue()

    def _make_png(self, path):
        from PIL import Image
        Image.new("RGB", (60, 60), (240, 235, 220)).save(path, "PNG")

    def test_spec_subcommand_is_disabled(self):
        with self.assertRaises(SystemExit) as cm:
            self._run("spec", "--atoms", str(self.atoms))
        self.assertIn("单卡 AI 文生图已停用", str(cm.exception))

    def test_attach_rejects_single_card_ai_image(self):
        cards_dir = self.tmp / "cards_case"
        cfile = cards_dir / "gen" / "cards.json"
        cfile.parent.mkdir(parents=True)
        delivery.write(cfile, {"deck": "测试专题", "cards": [
            dict(self.atom, kid="K-0001", source="a.md")]})
        out_png = self.tmp / "card-ai.png"
        self._make_png(out_png)
        spec = {
            "version": 1,
            "target": {"kind": "cards", "files": [str(cfile)], "root": str(cards_dir)},
            "out_dir": str(self.tmp),
            "items": [{"id": "K-0001", "kid": "K-0001", "point_id": "p1",
                       "scope": "card", "origin": "ai", "out": str(out_png),
                       "caption": "主题图：单卡 AI", "title": "单卡 AI"}],
        }
        spec_path = self.tmp / "card-spec.json"
        spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(SystemExit) as cm:
            self._run("attach", "--cards", str(cfile), "--spec", str(spec_path))
        self.assertIn("拒绝写回单卡 AI 图", str(cm.exception))
        self.assertNotIn("image", delivery.read(cfile)["cards"][0])

        # 旧 spec 里 item.origin=ai，即使命令行不传 --origin 也必须拒绝
        with self.assertRaises(SystemExit) as cm2:
            self._run("attach", "--cards", str(cfile), "--spec", str(spec_path), "--origin", "self")
        self.assertIn("拒绝写回单卡 AI 图", str(cm2.exception))

    def test_topic_ai_allowed_and_attach_writes_topic_scope(self):
        res = json.loads(self._run("topic", "--atoms", str(self.atoms), "--provider", "ai", "--ai-backend", "online"))
        self.assertTrue(res["ai_used"])
        self.assertEqual(res["ai_quota"], "1/1")
        spec_path = Path(res["spec"])
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["items"][0]["scope"], "topic")
        self.assertEqual(spec["items"][0]["origin"], "ai")
        Path(spec["items"][0]["out"]).parent.mkdir(parents=True, exist_ok=True)
        self._make_png(spec["items"][0]["out"])
        self._run("attach", "--spec", str(spec_path))
        row = json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"][0]
        self.assertEqual(row["image_scope"], "topic")
        self.assertEqual(row["image_origin"], "ai")
        self.assertTrue(row["image_caption"].startswith("专题图："))


class AiReportAndDeliveryTests(unittest.TestCase):
    def test_review_brief_contains_ai_image_line(self):
        report = {
            "problems": [], "warnings": [],
            "empty_fields": {},
            "image_origins": {"ai": 1, "self": 2, "book": 3, "code": 4, "web": 5},
            "ai_images": {"total": 1, "topic": 1, "card": 0, "policy": "topic-only",
                          "max_per_topic": 1, "exceeded": False},
        }
        changes = {"added": [], "updated": [], "retained": []}
        kp = {"covered": 0, "total": 0, "rate": 0, "uncovered_chunks": []}
        md = delivery.review_brief_md(report, [], [], changes, kp)
        self.assertIn("配图来源：ai 1（专题 1 / 普通卡 0，配额 1/专题），self 2，book 3，code 4，web 5", md)

    def test_delivery_merge_passes_ai_policy_flags(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            root = tmp / "root"
            stage = tmp / "stage"
            (stage / "gen").mkdir(parents=True)
            root.mkdir()

            def fake_plan(argv):
                delivery.write(stage / "gen/cards.json", {"deck": "D", "cards": []})

            captured = {}

            def fake_check(argv, media_base=None):
                captured["argv"] = argv
                return {}, {"problems": [], "warnings": [], "ok": False}

            args = Namespace(
                deck="D", subdeck="none", category=None, style=None, deck_id=None,
                model_id=None, cloze_model_id=None, profile="tech",
                atoms=[str(root / "plan/atoms/part-01.json")],
                claims=None, code_root=None, quote_source=None, figure_map=None,
                code_map=None, web_media_root=None,
                ai_policy="off", allow_legacy_ai=True, require_all_images=False,
            )
            with mock.patch.object(delivery.plan_cards, "main", side_effect=fake_plan), \
                    mock.patch.object(delivery.check_cards, "check", side_effect=fake_check):
                delivery.merge(args, root, stage, {}, root / "ingest/chunks.json")
            argv = captured["argv"]
            self.assertIn("--ai-policy", argv)
            self.assertEqual(argv[argv.index("--ai-policy") + 1], "off")
            self.assertIn("--allow-legacy-ai", argv)


if __name__ == "__main__":
    unittest.main()