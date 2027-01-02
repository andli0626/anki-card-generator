#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki-card-generator 本机离线模型 AI 绘图（image_origin=ai_local）回归测试。

覆盖：
  - topic --provider ai 默认 --ai-backend auto：本机可用 → 直出 ai_local（0 公网积分、默认参考风格（cankao）、
    manifest 记录 provider/generator/style/seed）、check_cards 通过
  - topic auto + 本机不可用 → 退回旧三步（fallback=local_unavailable、ai_backend=online_pending）
  - topic --ai-backend local 不可用 → 退出码 1；超时 → 退出码 2 且卡片不变
  - topic --style paper 与默认 cankao 的 prompt 不同；--seed 透传
  - render --provider ai-local → 单卡 ai_local（图注「AI图：」开头）；不可用退出 1；超时退出 2
  - attach --origin ai_local 允许写回单卡并补「AI图：」前缀
  - check_cards：topic ai_local 计入专题图；单卡 ai_local 允许；ai_policy=off 同时禁 ai_local
  - delivery：review_brief_md 含 ai_local 行；历史账本 ai_local 专题图可继承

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
UNAVAIL = {"available": False, "reasons": ["disabled: ANKI_LOCAL_IMAGE_DISABLE=1"],
           "generator": "qwen-image-2.1-turbo"}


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
         "source": "a.md §1", "generated_at": "2026-12-28 10:00",
         "front": "问题%s？" % kid, "back": "<ul><li>一</li><li>二</li></ul>"}
    c.update(kw)
    return c


def _fake_generate(prompt, out_path, width=1200, height=900, seed=None, timeout=None, log=None):
    _write_png(out_path)
    return {"status": "success", "elapsed_s": 12.3, "seed": seed if seed is not None else 123456,
            "width": 1200, "height": 896, "model": "turbo_int8",
            "generator": "qwen-image-2.1-turbo", "out_path": str(out_path)}


class LocalAiCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "out"
        (self.root / "plan" / "atoms").mkdir(parents=True)
        self.atoms = self.root / "plan" / "atoms" / "part-01.json"
        self.atoms.write_text(json.dumps({"atoms": [_atom()]}, ensure_ascii=False), encoding="utf-8")

    def _poster_off(self):
        """模拟本机无 Chrome/排字合成不可用（默认 auto 才会落到纯模型 / draw.io 旧路线）。"""
        return mock.patch.object(ci.tp, "chrome_available", return_value=False)

    def _run(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            ci.main(list(argv))
        return out.getvalue(), err.getvalue()

    def test_topic_auto_local_available_renders_ai_local(self):
        captured = {}

        def fake_gen(prompt, out_path, width=1200, height=900, seed=None, timeout=None, log=None):
            captured.update(prompt=prompt, width=width, height=900 if height == 900 else height,
                            seed=seed, timeout=timeout)
            return _fake_generate(prompt, out_path, seed=seed)

        with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", side_effect=fake_gen):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--provider", "ai", "--seed", "77",
                               "--timeout", "600")
        res = json.loads(out)
        self.assertEqual(res["status"], "rendered")
        self.assertEqual(res["provider"], "local-ai")
        self.assertEqual(res["origin"], "ai_local")
        self.assertEqual(res["scope"], "topic")
        self.assertTrue(res["style"].startswith("custom-") or ":" in res["style"])
        self.assertIn(res["style_selection"]["source"], ("designed", "variant", "builtin"))
        self.assertTrue(res["style_selection"]["reason"])
        self.assertEqual(res["seed"], 77)
        self.assertEqual(res["ai_backend"], "local")
        self.assertTrue(res["ai_used"])
        self.assertFalse(res["ai_credit_used"])
        self.assertEqual(res["ai_quota"], "0/1")
        self.assertIsNone(res["fallback"])
        self.assertTrue(res["caption"].startswith("专题图："))
        self.assertNotIn("自绘", res["caption"])
        self.assertEqual(captured["seed"], 77)
        self.assertEqual(captured["timeout"], 600)
        self.assertIn("【图片形式由你判断】", captured["prompt"])
        self.assertNotIn("扁平化知识信息图海报，横版", captured["prompt"])
        self.assertIn("分类", captured["prompt"])

        row = json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"][0]
        self.assertEqual(row["image_origin"], "ai_local")
        self.assertEqual(row["image_scope"], "topic")
        self.assertTrue(row["image_caption"].startswith("专题图："))

        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec["ai_backend"], "local")
        self.assertEqual(spec["style"], res["style"])
        self.assertEqual(spec["style_selection"]["source"], res["style_selection"]["source"])
        self.assertEqual(spec["items"][0]["status"], "rendered")

        manifest = json.loads(Path(res["manifest"]).read_text(encoding="utf-8"))
        m = manifest["images"][-1]
        self.assertEqual(m["provider"], "local-ai")
        self.assertEqual(m["origin"], "ai_local")
        self.assertEqual(m["generator"], "qwen-image-2.1-turbo")
        self.assertEqual(m["style"], res["style"])
        self.assertEqual(m["style_selection"]["source"], res["style_selection"]["source"])
        self.assertEqual(m["seed"], 77)

        # 卡检：ai_local 专题图算专题总结图、不占公网 AI 配额
        cfile = self.root / "gen" / "cards.json"
        cfile.parent.mkdir(parents=True, exist_ok=True)
        cfile.write_text(json.dumps({
            "deck": "测试专题", "generated_at": "2026-12-28 10:00",
            "model": {"fields": ["正面", "背面"]}, "cloze_model": {"fields": ["Text", "Extra"]},
            "cards": [_card("K-0001", point_id=row["point_id"], image=row["image"],
                            image_caption=row["image_caption"], image_origin=row["image_origin"],
                            image_scope=row["image_scope"])],
        }, ensure_ascii=False), encoding="utf-8")
        checked = check_cards.check(["--cards", str(cfile), "--allow-local-ai-fallback"])
        self.assertTrue(checked["ok"], checked["problems"])
        self.assertEqual(checked["local_ai_images"], {"total": 1, "topic": 1, "card": 0})
        self.assertEqual(checked["ai_images"]["total"], 0)

    def test_topic_ai_honors_outline_and_keeps_english_labels(self):
        """回归：--outline 必须作用于本机 AI 专题图提示词/标题/图注，英文术语不能被截成半截。"""
        outline = self.root / "outline.json"
        outline.write_text(json.dumps({
            "title": "学习方法",
            "sections": [
                {"label": "业务语义", "items": ["Ontology", "对象关系"]},
                {"label": "知识工程", "items": ["LLM Wiki", "RAG 互补"]},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        captured = {}

        def fake_gen(prompt, out_path, width=1200, height=900, seed=None, timeout=None, log=None):
            captured["prompt"] = prompt
            return _fake_generate(prompt, out_path, seed=seed)

        with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", side_effect=fake_gen):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--provider", "ai",
                               "--outline", str(outline))
        res = json.loads(out)
        self.assertEqual(res["status"], "rendered")
        self.assertEqual(res["topic"], "学习方法")
        self.assertTrue(res["caption"].startswith("专题图：学习方法"))
        prompt = captured["prompt"]
        for s in ("「学习方法」", "「业务语义」", "「知识工程」", "「Ontology」", "「LLM Wiki」"):
            self.assertIn(s, prompt)
        self.assertNotIn("Ontolo」", prompt)
        self.assertNotIn("LLMWik", prompt)
        self.assertEqual(ci._clip_label("Ontology", 6), "Ontology")
        self.assertEqual(ci._clip_label("LLM Wiki", 6), "LLM Wiki")
        self.assertEqual(ci._clip_label("Agent Harness", 6), "Agent Harness")

    def test_topic_ai_reuses_existing_topic_anchor(self):
        """回归：已有专题图时 keep / --force 都沿用原载体卡，不能另挑一张卡挂出第二张专题图。"""
        rows = [_atom(point_id="p1", front="题一？", back="答案一"),
                _atom(point_id="p2", front="题二？", back="答案二")]
        rows[0].update({"image": "figs/illustrations/topic-old.png",
                        "image_caption": "专题图：旧图", "image_origin": "ai_local",
                        "image_scope": "topic"})
        _write_png(self.root / "figs/illustrations/topic-old.png")
        self.atoms.write_text(json.dumps({"atoms": rows}, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--provider", "ai")
        keep = json.loads(out)
        self.assertEqual(keep["status"], "keep")
        self.assertEqual(keep["anchor"]["point_id"], "p1")

        with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", side_effect=_fake_generate):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--provider", "ai", "--force")
        forced = json.loads(out)
        self.assertEqual(forced["status"], "rendered")
        self.assertEqual(forced["anchor"]["point_id"], "p1")
        after = {a["point_id"]: a for a in json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"]}
        self.assertEqual(after["p1"]["image"], forced["image_ref"])
        self.assertFalse(after["p2"].get("image"))
        self.assertEqual(ci.pick_topic_anchor([
            {"point_id": "p2", "kid": "K-0002", "record": {"image": ""}},
            {"point_id": "p1", "kid": "K-0001",
             "record": {"image": "x.png", "image_scope": "topic", "image_origin": "ai_local"}},
        ], Namespace(point_ids=None, kids=None))[1], "existing_topic")

    def test_topic_default_auto_upgrades_legacy_self_topic_to_local_ai(self):
        """旧专题只有自绘专题图（image_origin=self）时，本机可用默认应升级为 ai_local，而非 keep。"""
        rows = [_atom(point_id="p1", front="题一？", back="答案一"),
                _atom(point_id="p2", front="题二？", back="答案二")]
        rows[0].update({"image": "figs/illustrations/topic-legacy-self.png",
                        "image_caption": "专题图：旧自绘图（自绘）", "image_origin": "self",
                        "image_scope": "topic"})
        _write_png(self.root / "figs/illustrations/topic-legacy-self.png")
        self.atoms.write_text(json.dumps({"atoms": rows}, ensure_ascii=False), encoding="utf-8")

        with self._poster_off(), \
                mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", side_effect=_fake_generate):
            out, _ = self._run("topic", "--atoms", str(self.atoms))
        res = json.loads(out)
        self.assertEqual(res["status"], "rendered")
        self.assertEqual(res["provider"], "local-ai")
        self.assertEqual(res["origin"], "ai_local")
        self.assertEqual(res["upgrade_from"], "self")
        self.assertEqual(res["anchor"]["point_id"], "p1")
        self.assertEqual(res["existing_image"], "figs/illustrations/topic-legacy-self.png")
        self.assertEqual(res["anchor"]["replaces_image"], "figs/illustrations/topic-legacy-self.png")
        after = {a["point_id"]: a for a in json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"]}
        self.assertEqual(after["p1"]["image_origin"], "ai_local")
        self.assertEqual(after["p1"]["image"], res["image_ref"])
        self.assertTrue(after["p1"]["image_caption"].startswith("专题图："))
        self.assertNotIn("自绘", after["p1"]["image_caption"])
        self.assertFalse(after["p2"].get("image"))

    def test_topic_default_auto_keeps_legacy_self_when_local_unavailable(self):
        """本机不可用时，旧自绘专题图继续保留（status=keep），不能因升级逻辑误报缺图。"""
        rows = [_atom(point_id="p1")]
        rows[0].update({"image": "figs/illustrations/topic-legacy-self.png",
                        "image_caption": "专题图：旧自绘图（自绘）", "image_origin": "self",
                        "image_scope": "topic"})
        _write_png(self.root / "figs/illustrations/topic-legacy-self.png")
        self.atoms.write_text(json.dumps({"atoms": rows}, ensure_ascii=False), encoding="utf-8")
        with self._poster_off(), mock.patch.object(ci.local_ai, "probe", return_value=UNAVAIL):
            out, _ = self._run("topic", "--atoms", str(self.atoms))
        keep = json.loads(out)
        self.assertEqual(keep["status"], "keep")
        self.assertEqual(keep["origin"], "self")
        self.assertEqual(keep["anchor"]["point_id"], "p1")
        self.assertNotIn("upgrade_from", keep)

    def test_topic_default_auto_local_available_renders_ai_local(self):
        """默认命令（不传 --provider）在本机可用时也必须走本机模型，而不是 draw.io。"""
        captured = {}

        def fake_gen(prompt, out_path, width=1200, height=900, seed=None, timeout=None, log=None):
            captured["prompt"] = prompt
            return _fake_generate(prompt, out_path, seed=seed)

        with self._poster_off(), \
                mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", side_effect=fake_gen):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--seed", "88")
        res = json.loads(out)
        self.assertEqual(res["status"], "rendered")
        self.assertEqual(res["provider"], "local-ai")
        self.assertEqual(res["origin"], "ai_local")
        self.assertEqual(res["scope"], "topic")
        self.assertTrue(res["style"].startswith("custom-") or ":" in res["style"])
        self.assertIn(res["style_selection"]["source"], ("designed", "variant", "builtin"))
        self.assertIn("【图片形式由你判断】", captured["prompt"])
        self.assertNotIn("扁平化知识信息图海报，横版", captured["prompt"])
        self.assertTrue(res["ai_used"])
        self.assertFalse(res["ai_credit_used"])
        row = json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"][0]
        self.assertEqual(row["image_origin"], "ai_local")
        self.assertEqual(row["image_scope"], "topic")
        self.assertTrue(row["image_caption"].startswith("专题图："))

    def test_topic_default_auto_local_unavailable_falls_back_non_ai(self):
        with self._poster_off(), \
                mock.patch.object(ci.local_ai, "probe", return_value=UNAVAIL), \
                mock.patch.object(ci.local_ai, "generate") as gen:
            out, _ = self._run("topic", "--atoms", str(self.atoms))
        gen.assert_not_called()
        res = json.loads(out)
        self.assertEqual(res["status"], "rendered")
        self.assertIn(res["provider"], ("drawio", "pillow"))
        self.assertEqual(res["origin"], "self")
        self.assertEqual(res["scope"], "topic")
        self.assertIn("自绘", res["caption"])
        self.assertFalse(res["ai_used"])

    def test_topic_explicit_non_ai_and_online_skip_local_ai(self):
        # 显式 --provider pillow 强制非 AI：不探测本机、不调用生成
        with mock.patch.object(ci.local_ai, "probe") as probe, \
                mock.patch.object(ci.local_ai, "generate") as gen:
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--provider", "pillow")
        probe.assert_not_called()
        gen.assert_not_called()
        res = json.loads(out)
        self.assertEqual(res["provider"], "pillow")
        self.assertEqual(res["origin"], "self")

        # 显式 --ai-backend online 走公网三步：不探测本机，也不调用本机生成
        root2 = self.tmp / "out-online"
        (root2 / "plan" / "atoms").mkdir(parents=True)
        atoms2 = root2 / "plan" / "atoms" / "part-01.json"
        atoms2.write_text(json.dumps({"atoms": [_atom(point_id="p2", front="题二？", back="答案二")]},
                                     ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(ci.local_ai, "probe") as probe, \
                mock.patch.object(ci.local_ai, "generate") as gen:
            out2, _ = self._run("topic", "--atoms", str(atoms2), "--ai-backend", "online")
        probe.assert_not_called()
        gen.assert_not_called()
        res2 = json.loads(out2)
        self.assertEqual(res2["status"], "need")
        self.assertEqual(res2["ai_backend"], "online")
        self.assertIsNone(res2["fallback"])
        self.assertTrue(Path(res2["prompt_md"]).is_file())

    def test_topic_auto_unavailable_falls_back_to_legacy_three_step(self):
        with mock.patch.object(ci.local_ai, "probe", return_value=UNAVAIL), \
                mock.patch.object(ci.local_ai, "generate") as gen:
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--provider", "ai")
        gen.assert_not_called()
        res = json.loads(out)
        self.assertEqual(res["status"], "need")
        self.assertEqual(res["fallback"], "local_unavailable")
        self.assertEqual(res["ai_backend"], "online_pending")
        self.assertTrue(res["ai_used"])
        self.assertEqual(res["ai_quota"], "1/1")
        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec["items"][0]["origin"], "ai")
        self.assertTrue(Path(res["prompt_md"]).is_file())

    def test_topic_local_unavailable_exits_1_with_json(self):
        with mock.patch.object(ci.local_ai, "probe", return_value=UNAVAIL):
            err = io.StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                ci.main(["topic", "--atoms", str(self.atoms), "--provider", "ai", "--ai-backend", "local"])
        self.assertEqual(cm.exception.code, 1)
        data = json.loads(err.getvalue())
        self.assertEqual(data["error"], "local_ai_unavailable")

    def test_topic_local_timeout_exits_2_and_leaves_card_unchanged(self):
        before = self.atoms.read_text(encoding="utf-8")
        timeout_res = {"status": "skipped_timeout", "error": "timeout_900s", "elapsed_s": 900.2,
                       "seed": 5, "width": 1200, "height": 896, "model": "turbo_int8",
                       "generator": "qwen-image-2.1-turbo"}
        with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", return_value=timeout_res):
            err = io.StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                ci.main(["topic", "--atoms", str(self.atoms), "--provider", "ai", "--ai-backend", "local"])
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(json.loads(err.getvalue())["error"], "local_ai_timeout")
        self.assertEqual(self.atoms.read_text(encoding="utf-8"), before)

    def test_topic_style_option_changes_prompt(self):
        prompts = []
        for style in (None, "paper"):
            captured = {}

            def fake_gen(prompt, out_path, width=1200, height=900, seed=None, timeout=None, log=None):
                captured["prompt"] = prompt
                return _fake_generate(prompt, out_path, seed=seed)

            argv = ["topic", "--atoms", str(self.atoms), "--provider", "ai", "--ai-backend", "local", "--force"]
            if style:
                argv += ["--style", style]
            with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                    mock.patch.object(ci.local_ai, "generate", side_effect=fake_gen):
                self._run(*argv)
            prompts.append(captured["prompt"])
        self.assertNotEqual(prompts[0], prompts[1])
        # 默认 auto 交给 AI 按内容自主决定图片形式与构图，不再硬套固定海报骨架
        self.assertIn("【图片形式由你判断】", prompts[0])
        self.assertNotIn("扁平化知识信息图海报", prompts[0])
        # 旧纸张风 prompt 走旧文案（build_topic_prompt 的非模板分支），不再带 参考风格模板
        self.assertIn("【专题名（主标题）】", prompts[1])
        self.assertNotIn("扁平化知识信息图海报", prompts[1])

    def test_topic_format_policy_template_keeps_fixed_skeleton(self):
        captured = {}

        def fake_gen(prompt, out_path, width=1200, height=900, seed=None, timeout=None, log=None):
            captured["prompt"] = prompt
            return _fake_generate(prompt, out_path, seed=seed)

        argv = ["topic", "--atoms", str(self.atoms), "--provider", "ai", "--ai-backend", "local",
                "--format-policy", "template", "--force"]
        with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", side_effect=fake_gen):
            self._run(*argv)
        self.assertIn("扁平化知识信息图海报", captured["prompt"])

    def test_render_ai_local_writes_single_card_ai_local(self):
        cards_dir = self.tmp / "cards_case"
        cfile = cards_dir / "gen" / "cards.json"
        cfile.parent.mkdir(parents=True)
        delivery.write(cfile, {"deck": "测试专题", "cards": [
            _card("K-0001", image="figs/illustrations/topic.png",
                  image_caption="专题图：测试专题（自绘）——总览", image_origin="self", image_scope="topic"),
            _card("K-0002"),
        ]})
        _write_png(cards_dir / "figs/illustrations/topic.png", (600, 450))
        with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", side_effect=_fake_generate):
            out, _ = self._run("render", "--cards", str(cfile), "--provider", "ai-local", "--seed", "3")
        res = json.loads(out)
        self.assertEqual(res["generated"], 1)
        self.assertEqual(res["provider"], "local-ai")
        self.assertEqual(res["origin"], "ai_local")
        cards = delivery.read(cfile)["cards"]
        card = [c for c in cards if c.get("kid") == "K-0002"][0]
        self.assertEqual(card["image_origin"], "ai_local")
        self.assertTrue(card["image_caption"].startswith("AI图："))
        manifest = json.loads(Path(res["manifest"]).read_text(encoding="utf-8"))
        m = manifest["images"][-1]
        self.assertEqual((m["provider"], m["origin"], m["seed"]),
                         ("local-ai", "ai_local", 3))
        self.assertTrue(m["style"].startswith("custom-") or ":" in m["style"])
        self.assertIn(m["style_selection"]["source"], ("designed", "variant", "builtin"))

        checked = check_cards.check(["--cards", str(cfile), "--allow-local-ai-fallback"])
        self.assertTrue(checked["ok"], checked["problems"])
        self.assertEqual(checked["local_ai_images"], {"total": 1, "topic": 0, "card": 1})

    def test_render_ai_local_unavailable_and_timeout(self):
        cfile = self.tmp / "cards_case2" / "gen" / "cards.json"
        cfile.parent.mkdir(parents=True)
        delivery.write(cfile, {"deck": "测试专题", "cards": [_card("K-0001")]})
        before = cfile.read_text(encoding="utf-8")
        with mock.patch.object(ci.local_ai, "probe", return_value=UNAVAIL), \
                mock.patch.object(ci.local_ai, "generate") as gen:
            err = io.StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                ci.main(["render", "--cards", str(cfile), "--provider", "ai-local"])
        gen.assert_not_called()
        self.assertEqual(cm.exception.code, 1)
        self.assertEqual(json.loads(err.getvalue())["error"], "local_ai_unavailable")
        self.assertEqual(cfile.read_text(encoding="utf-8"), before)

        timeout_res = {"status": "skipped_timeout", "error": "timeout_900s", "elapsed_s": 900.0,
                       "seed": 1, "width": 1200, "height": 896, "model": "turbo_int8"}
        with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", return_value=timeout_res):
            err = io.StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit) as cm2:
                ci.main(["render", "--cards", str(cfile), "--provider", "ai-local"])
        self.assertEqual(cm2.exception.code, 2)
        self.assertEqual(json.loads(err.getvalue())["error"], "local_ai_timeout")
        self.assertEqual(cfile.read_text(encoding="utf-8"), before)

    def test_attach_accepts_ai_local_single_card_and_prefixes_caption(self):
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
        with redirect_stdout(io.StringIO()):
            ci.main(["attach", "--cards", str(cfile), "--spec", str(sp)])
        card = delivery.read(cfile)["cards"][0]
        self.assertEqual(card["image_origin"], "ai_local")
        self.assertEqual(card["image_caption"], "AI图：本机模型单卡图")


class LocalAiCheckAndDeliveryTests(unittest.TestCase):
    def _run_cards(self, cards, extra=()):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            for c in cards:
                img = c.get("image")
                if img and not os.path.isabs(img):
                    p = base / img
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"\x89PNG\r\n\x1a\n")
            cfg = {"deck": "测试::本机AI", "generated_at": "2026-12-28 10:00",
                   "model": {"fields": ["正面", "背面"]},
                   "cloze_model": {"fields": ["Text", "Extra"]}, "cards": cards}
            path = base / "cards.json"
            path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            return check_cards.check(["--cards", str(path), *extra])

    def test_topic_and_single_ai_local_pass(self):
        r = self._run_cards([
            _card("K-0001", image="figs/t.png", image_caption="专题图：本机AI总览——一图看懂",
                  image_origin="ai_local", image_scope="topic"),
            _card("K-0002", image="figs/c.png", image_caption="AI图：本机模型单卡图——先看主线",
                  image_origin="ai_local", image_scope="card"),
        ])
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(r["local_ai_images"], {"total": 2, "topic": 1, "card": 1})
        self.assertEqual(r["ai_images"]["total"], 0)

    def test_single_ai_local_bad_caption_warns(self):
        r = self._run_cards([
            _card("K-0001", image="figs/t.png", image_caption="专题图：本机AI总览——一图看懂",
                  image_origin="ai_local", image_scope="topic"),
            _card("K-0002", image="figs/c.png", image_caption="主题图：没标AI图前缀",
                  image_origin="ai_local", image_scope="card"),
        ])
        self.assertIn("image_origin_mismatch", [w["code"] for w in r["warnings"]])

    def test_ai_policy_off_blocks_ai_local(self):
        r = self._run_cards([
            _card("K-0001", image="figs/t.png", image_caption="专题图：本机AI总览——一图看懂",
                  image_origin="ai_local", image_scope="topic"),
        ], extra=("--ai-policy", "off"))
        self.assertFalse(r["ok"])
        self.assertIn("ai_image_disabled", [p["code"] for p in r["problems"]])

    def test_review_brief_contains_ai_local_line(self):
        report = {
            "problems": [], "warnings": [], "empty_fields": {},
            "image_origins": {"ai": 1, "self": 2, "book": 3, "code": 4, "web": 5, "ai_local": 2},
            "ai_images": {"total": 1, "topic": 1, "card": 0, "policy": "topic-only",
                          "max_per_topic": 1, "exceeded": False},
            "local_ai_images": {"total": 2, "topic": 1, "card": 1},
        }
        changes = {"added": [], "updated": [], "retained": []}
        kp = {"covered": 0, "total": 0, "rate": 0, "uncovered_chunks": []}
        md = delivery.review_brief_md(report, [], [], changes, kp)
        self.assertIn("ai_local 2（专题 1 / 普通卡 1，本机离线模型，0 公网积分）", md)

    def test_merge_inherits_ai_local_topic_image(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            root, stage = tmp / "root", tmp / "stage"
            (stage / "gen").mkdir(parents=True)
            (root / "plan").mkdir(parents=True)
            old = {"deck": "本机AI", "decks": [], "model": {"id": 1}, "cloze_model": {"id": 2}, "cards": [{
                "point_id": "a", "kid": "K-0001", "image": "figs/x.png",
                "image_origin": "ai_local", "image_scope": "topic",
                "image_caption": "专题图：本机AI总览——一图看懂"}]}
            captured = {}

            def fake_merge(argv):
                captured["merge_argv"] = list(argv)
                delivery.write(stage / "gen/cards.json", dict(old, cards=[{
                    "point_id": "a", "kid": "K-0001", "front": "问？", "back": "<ul><li>答</li></ul>",
                    "image": "figs/x.png", "image_origin": "ai_local", "image_scope": "topic"}]))
                return 0

            def fake_check(argv, media_base=None):
                captured["check_argv"] = list(argv)
                return {"ok": True, "problems": [], "warnings": []}

            args = Namespace(atoms=None, subdeck=None, category=None, style=None, deck_id=None,
                             model_id=None, cloze_model_id=None, profile="tech",
                             claims=None, code_root=None, quote_source=None, figure_map=None,
                             code_map=None, web_media_root=None, require_all_images=False,
                             allow_no_topic_image=False, allow_no_self_image=False)
            with mock.patch.object(delivery.plan_cards, "main", side_effect=fake_merge), \
                    mock.patch.object(delivery.check_cards, "check", side_effect=fake_check):
                cfg, report = delivery.merge(args, root, stage, old, root / "chunks.json")
            self.assertIn("--allow-no-topic-image", captured["check_argv"])
            self.assertTrue(report["ok"])
            self.assertEqual([c["point_id"] for c in cfg["cards"]], ["a"])


if __name__ == "__main__":
    unittest.main()