#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 专题总结图 + 按需主题配图（card_illustration.py）与卡检口径的回归测试。

覆盖：
  - 专题总结图 prompt 汇总全专题（专题名/板块/概念/标题短句），绝不引用 back/extra/答案
  - topic 命令：默认选第一条无配图的载体卡、--point-id 指定、已有专题图保留 --force 重生成
  - topic-spec → 文生图 → attach 写回 image_scope=topic、image_origin=ai、图注「专题图：」
  - spec/prompt 只用主题信息，qa 配图不引用 back 答案（不剧透）
  - 离线 render 写回 image/image_caption/image_origin、备份、PNG 可读（单卡按需兜底）
  - 按 point_id 只给选中的卡配图（不强迫每张卡都有图）
  - spec → 文生图 → attach：缺失 --require-all 退出 1、坏图拒绝、超宽缩放
  - 已有配图默认保留，--force 才重生成任务
  - atoms 标准布局的图片相对路径
  - check_cards 默认要求至少一条 AI 专题总结图（image_origin=ai + image_scope=topic）；
    --allow-no-topic-image 兼容旧专题，--allow-no-self-image 为同义别名
  - --require-all-images 显式逐卡必配；image_scope / 图注前缀的告警

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import base64
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)

import card_illustration as ci  # noqa: E402
import check_cards  # noqa: E402

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


def make_card(**overrides):
    card = {
        "kid": "K-0001",
        "point_id": "recall",
        "type": "qa",
        "category": "学习方法",
        "source": "a.md §1",
        "front": "检索练习的步骤是什么？",
        "back": "<ul><li>先尝试回忆</li><li>再核对原文</li></ul>",
    }
    card.update(overrides)
    return card


def make_cloze(**overrides):
    card = {
        "kid": "K-0002",
        "point_id": "timeout",
        "type": "cloze",
        "category": "缓存",
        "source": "a.md §1",
        "text": "缓存周期是{{c1::30秒}}。",
        "extra": "按原文设置。",
    }
    card.update(overrides)
    return card


class IllustrationPromptTests(unittest.TestCase):
    def test_qa_prompt_uses_topic_only_and_never_leaks_back(self):
        card = make_card()
        view = ci.card_view(card)
        branches = ci.branch_items(card, view)
        prompt = ci.build_prompt(view, branches, 1200, 900)
        self.assertIn("检索练习", view["title"])
        self.assertIn("检索练习", prompt)
        self.assertIn("显示在正面", prompt)
        # 背面的答案要点绝不能出现在 prompt 或分支标签里
        joined = prompt + "\n" + "\n".join(b["value"] for b in branches)
        self.assertNotIn("先尝试回忆", joined)
        self.assertNotIn("核对原文", joined)

    def test_cloze_prompt_knows_answer_side(self):
        card = make_cloze()
        view = ci.card_view(card)
        branches = ci.branch_items(card, view)
        prompt = ci.build_prompt(view, branches, 1200, 900)
        self.assertEqual(view["answer"], "30秒")
        self.assertEqual(view["title"], "缓存周期是30秒")
        self.assertIn("答案面", prompt)
        self.assertIn("30秒", prompt)

    def test_caption_prefix_by_origin(self):
        self.assertTrue(ci.build_caption("检索练习", "ai").startswith("主题图："))
        self.assertTrue(ci.build_caption("检索练习", "self").startswith("自绘："))
        self.assertTrue(ci.build_topic_caption("高效学习专题").startswith("专题图："))

    def test_topic_prompt_summarizes_whole_topic_without_answers(self):
        cards = [
            make_card(concept="检索练习", category="学习方法",
                      back="<ul><li>SECRET_ALPHA 先尝试回忆</li><li>SECRET_BETA 再核对原文</li></ul>"),
            make_cloze(text="缓存周期是{{c1::30秒}}。", extra="SECRET_EXTRA 按原文设置。",
                       category="缓存"),
            make_card(kid="K-0003", point_id="judge-1", type="judge", category="独立判断",
                      front="复述等于抄写。", back="答案：错误<br>SECRET_REASON 复述不等于理解"),
        ]
        profile = ci.topic_profile("高效学习专题", [{"record": c} for c in cards])
        self.assertEqual(profile["total"], 3)
        prompt = ci.build_topic_prompt(profile, 1200, 900, style="paper")
        self.assertIn("专题总结图", prompt)
        self.assertIn("高效学习专题", prompt)
        for word in ("学习方法", "缓存", "独立判断", "检索练习"):
            self.assertIn(word, prompt)
        # 背面/额外答案、填空答案、判据都不能进 prompt
        for secret in ("SECRET", "30秒", "先尝试回忆", "核对原文", "复述不等于理解"):
            self.assertNotIn(secret, prompt)
        self.assertIn("【…】", prompt)


class IllustrationCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.gen = self.tmp / "gen"
        self.gen.mkdir(parents=True)
        self.cards_path = self.gen / "cards.json"
        self.out_dir = self.tmp / "figs" / "illustrations"

    def write_cards(self, cards):
        self.cards_path.write_text(
            json.dumps({"deck": "测试", "cards": cards}, ensure_ascii=False, indent=2),
            encoding="utf-8")

    def read_cards(self):
        return json.loads(self.cards_path.read_text(encoding="utf-8"))["cards"]

    def run_ci(self, argv, expect_exit=None):
        buf = io.StringIO()
        with redirect_stdout(buf):
            if expect_exit is None:
                ci.main(argv)
            else:
                with self.assertRaises(SystemExit) as ctx:
                    ci.main(argv)
                self.assertEqual(ctx.exception.code, expect_exit)
        return json.loads(buf.getvalue())

    def run_check(self, *extra):
        return check_cards.check(["--cards", str(self.cards_path), *extra])

    @unittest.skipUnless(ci._pil(), "需要 Pillow 才能离线渲染主题图")
    def test_render_writes_png_fields_backup_and_passes_check(self):
        self.write_cards([make_card(), make_cloze()])
        result = self.run_ci(["render", "--cards", str(self.cards_path),
                              "--out-dir", str(self.out_dir)])
        self.assertEqual((result["generated"], result["kept"]), (2, 0))
        self.assertEqual(result["image_ratio"], 1.0)
        cards = self.read_cards()
        for card in cards:
            self.assertTrue(card["image"].startswith("figs/illustrations/"), card["image"])
            path = self.tmp / card["image"]
            self.assertTrue(path.is_file(), path)
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")
            self.assertEqual(card["image_origin"], "self")
            self.assertTrue(card["image_caption"].startswith("自绘："))
            from PIL import Image
            with Image.open(path) as im:
                self.assertEqual(im.size, (1200, 900))
        backup = Path(str(self.cards_path) + ".before-illustration.json")
        self.assertTrue(backup.is_file())

        checked = self.run_check()
        self.assertFalse(checked["ok"])
        self.assertIn("topic_illustration_required", {p["code"] for p in checked["problems"]})
        self.assertFalse(checked["image"]["required"])
        self.assertEqual(checked["image"]["self"], 2)
        self.assertEqual(checked["image"]["topic"], 0)
        self.assertTrue(checked["image"]["topic_required"])
        self.assertEqual(checked["image"]["ratio"], 1.0)
        self.assertIn("image_too_many", {w["code"] for w in checked["warnings"]})
        legacy = self.run_check("--allow-no-topic-image")
        self.assertTrue(legacy["ok"], legacy["problems"])
        self.assertFalse(legacy["image"]["topic_required"])

        again = self.run_ci(["render", "--cards", str(self.cards_path),
                             "--out-dir", str(self.out_dir)])
        self.assertEqual((again["generated"], again["kept"]), (0, 2))

    @unittest.skipUnless(ci._pil(), "需要 Pillow 才能离线渲染主题图")
    def test_render_can_select_single_card_for_self_image(self):
        self.write_cards([make_card(), make_cloze()])
        result = self.run_ci(["render", "--cards", str(self.cards_path),
                              "--out-dir", str(self.out_dir),
                              "--point-id", "recall"])
        self.assertEqual((result["total"], result["generated"], result["kept"]), (1, 1, 0))
        cards = self.read_cards()
        self.assertEqual(cards[0]["image_origin"], "self")
        self.assertTrue(cards[0]["image_caption"].startswith("自绘："))
        self.assertFalse(cards[1].get("image"))
        checked = self.run_check()
        self.assertFalse(checked["ok"])
        self.assertIn("topic_illustration_required", {p["code"] for p in checked["problems"]})
        self.assertEqual(checked["image"]["self"], 1)
        self.assertEqual(checked["image"]["topic"], 0)
        self.assertEqual(checked["image"]["ratio"], 0.5)
        self.assertTrue(self.run_check("--allow-no-topic-image")["ok"])

    @unittest.skipUnless(ci._pil(), "需要 Pillow 才能生成测试图片并验证缩放")
    def test_attach_require_all_invalid_and_shrink(self):
        self.write_cards([make_card(), make_cloze()])
        # 单卡 AI 清单已停用；verify spec 子命令退出并给出替代方案
        with self.assertRaises(SystemExit) as ctx_spec:
            ci.main(["spec", "--cards", str(self.cards_path), "--out-dir", str(self.out_dir)])
        self.assertIn("单卡 AI 文生图已停用", str(ctx_spec.exception))

        # 单卡本地图走 attach（scope=card、origin=self）：验证 --require-all/坏图/缩放仍正常
        self.out_dir.mkdir(parents=True, exist_ok=True)
        items = []
        for i, (kid, pid) in enumerate([("K-0001", "recall"), ("K-0002", "timeout")], 1):
            items.append({
                "id": kid, "kid": kid, "point_id": pid, "scope": "card", "origin": "self",
                "title": "测试卡%d" % i, "caption": "自绘：测试卡%d" % i,
                "out": str((self.out_dir / ("card-%d.png" % i)).resolve()),
                "fingerprint": "fp%d" % i,
            })
        spec_path = self.out_dir / "manual-spec.json"
        spec_path.write_text(json.dumps({
            "version": 1,
            "target": {"kind": "cards", "files": [str(self.cards_path)], "root": str(self.tmp)},
            "out_dir": str(self.out_dir), "items": items,
        }, ensure_ascii=False), encoding="utf-8")
        spec_data = {"items": items}

        # 还没生成图片：--require-all 必须退出码 1，且不改写 cards.json
        before = self.cards_path.read_text(encoding="utf-8")
        missing = self.run_ci(["attach", "--cards", str(self.cards_path),
                               "--spec", str(spec_path), "--require-all"], expect_exit=1)
        self.assertEqual(missing["attached"], 0)
        self.assertEqual(len(missing["missing"]), 2)
        self.assertEqual(self.cards_path.read_text(encoding="utf-8"), before)

        # 先塞一张坏图：attach 要拒绝，不能写回
        first_out = Path(spec_data["items"][0]["out"])
        first_out.write_text("not an image", encoding="utf-8")
        bad = self.run_ci(["attach", "--cards", str(self.cards_path),
                           "--spec", str(spec_path)], expect_exit=None)
        self.assertEqual(len(bad["invalid"]), 1)
        self.assertEqual(bad["attached"], 0)
        self.assertTrue(all(not c.get("image") for c in self.read_cards()))

        # 换成一张 1600×1200 的真图：超宽自动缩到 1440
        from PIL import Image
        Image.new("RGB", (1600, 1200), (250, 248, 241)).save(first_out, "PNG")
        second_out = Path(spec_data["items"][1]["out"])
        Image.new("RGB", (800, 600), (250, 248, 241)).save(second_out, "PNG")

        attached = self.run_ci(["attach", "--cards", str(self.cards_path),
                                "--spec", str(spec_path), "--require-all"])
        self.assertEqual((attached["attached"], len(attached["missing"])), (2, 0))
        self.assertEqual(attached["image_ratio"], 1.0)
        self.assertTrue(attached["resized"])
        with Image.open(first_out) as shrunk:
            self.assertEqual(shrunk.size[0], 1440)
        cards = self.read_cards()
        for card in cards:
            self.assertTrue(card["image"].startswith("figs/illustrations/"), card["image"])
            self.assertTrue((self.tmp / card["image"]).is_file())
            self.assertEqual(card["image_origin"], "self")
            self.assertEqual(card["image_scope"], "card")
            self.assertTrue(card["image_caption"].startswith("自绘："))
        manifest = json.loads(Path(attached["manifest"]).read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["images"]), 2)
        backup = Path(str(self.cards_path) + ".before-illustration.json")
        self.assertTrue(backup.is_file())
        # 单卡自绘图不能代替专题总结图
        checked = self.run_check()
        self.assertFalse(checked["ok"])
        self.assertIn("topic_illustration_required", {p["code"] for p in checked["problems"]})
        self.assertEqual(checked["image"]["topic"], 0)
        self.assertTrue(self.run_check("--allow-no-topic-image")["ok"])
        self.assertTrue(self.run_check("--allow-no-self-image")["ok"])

    def test_topic_command_anchor_attach_and_check(self):
        (self.tmp / "figs" / "illustrations").mkdir(parents=True, exist_ok=True)
        (self.tmp / "figs" / "illustrations" / "web.png").write_bytes(PNG_1X1)
        self.write_cards([
            make_card(image="figs/illustrations/web.png", image_caption="原文图",
                      image_origin="web"),
            make_cloze(concept="缓存周期"),
        ])
        res = self.run_ci(["topic", "--cards", str(self.cards_path), "--topic", "高效学习专题", "--provider", "ai", "--ai-backend", "online"])
        self.assertEqual(res["topic"], "高效学习专题")
        self.assertEqual(res["anchor"]["kid"], "K-0002")  # 默认选第一条尚无配图的笔记
        self.assertEqual(res["status"], "need")
        spec_path = Path(res["spec"])
        self.assertTrue(spec_path.is_file())
        self.assertTrue(Path(res["prompt_md"]).is_file())
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["scope"], "topic")
        item = spec["items"][0]
        self.assertEqual(item["scope"], "topic")
        self.assertEqual(item["origin"], "ai")
        self.assertEqual(item["kid"], "K-0002")
        self.assertTrue(item["caption"].startswith("专题图："))
        self.assertTrue(item["out"].endswith(".png"))
        prompt_md = Path(res["prompt_md"]).read_text(encoding="utf-8")
        self.assertIn("高效学习专题", prompt_md)
        self.assertNotIn("按原文设置", prompt_md)  # 不剧透 extra 答案

        # --point-id 可指定载体卡（即使该卡已有配图，会提示替换）
        picked = self.run_ci(["topic", "--cards", str(self.cards_path),
                              "--topic", "高效学习专题", "--point-id", "recall", "--provider", "ai", "--ai-backend", "online",
                              "--out-dir", str(self.tmp / "picked-illu")])
        self.assertEqual(picked["anchor"]["kid"], "K-0001")
        self.assertEqual(picked["anchor"]["selection"], "specified")
        self.assertEqual(picked["anchor"]["replaces_image"], "figs/illustrations/web.png")

        # 还没生成图片：默认卡检报 topic_illustration_required
        before = self.run_check()
        self.assertFalse(before["ok"])
        self.assertIn("topic_illustration_required", {p["code"] for p in before["problems"]})

        # 模拟 AI 绘图产物保存到 out，再 attach 写回 4 个字段
        Path(item["out"]).write_bytes(PNG_1X1)
        attached = self.run_ci(["attach", "--cards", str(self.cards_path),
                                "--spec", res["spec"]])
        self.assertEqual(attached["attached"], 1)
        cards = self.read_cards()
        topic_card = cards[1]
        self.assertEqual(topic_card["image_origin"], "ai")
        self.assertEqual(topic_card["image_scope"], "topic")
        self.assertTrue(topic_card["image_caption"].startswith("专题图："))
        self.assertTrue(topic_card["image"].startswith("figs/illustrations/topic-"))
        self.assertTrue((self.tmp / topic_card["image"]).is_file())
        manifest = json.loads(Path(attached["manifest"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["images"][-1]["scope"], "topic")

        checked = self.run_check("--allow-local-ai-fallback")
        self.assertTrue(checked["ok"], checked["problems"])
        self.assertEqual(checked["image"]["topic"], 1)
        self.assertTrue(checked["image"]["topic_required"])

        # 已有专题图时：默认沿用原载体卡并 keep（不另挑第一张替换其它配图）；--force 才重画回原位
        all_have = self.run_ci(["topic", "--cards", str(self.cards_path), "--topic", "高效学习专题", "--provider", "ai", "--ai-backend", "online"])
        self.assertEqual(all_have["status"], "keep")
        self.assertEqual(all_have["anchor"]["selection"], "existing_topic")
        self.assertEqual(all_have["anchor"]["kid"], "K-0002")
        self.assertEqual(all_have["anchor"]["replaces_image"], "")
        again = self.run_ci(["topic", "--cards", str(self.cards_path), "--topic", "高效学习专题",
                             "--point-id", "timeout", "--provider", "ai", "--ai-backend", "online"])
        self.assertEqual(again["status"], "keep")
        forced = self.run_ci(["topic", "--cards", str(self.cards_path), "--topic", "高效学习专题",
                              "--point-id", "timeout", "--force", "--provider", "ai", "--ai-backend", "online"])
        self.assertEqual(forced["status"], "need")

    def test_topic_atoms_standard_layout_and_attach(self):
        atoms_dir = self.tmp / "out" / "plan" / "atoms"
        atoms_dir.mkdir(parents=True)
        (self.tmp / "out" / "plan" / "part-01.json").write_text(
            json.dumps({"part": "01", "topic": "缓存与学习"}, ensure_ascii=False), encoding="utf-8")
        atoms_path = atoms_dir / "part-01.json"
        atoms_path.write_text(json.dumps({"atoms": [
            make_card(category="学习方法"), make_cloze(category="缓存")]},
            ensure_ascii=False, indent=2), encoding="utf-8")
        res = self.run_ci(["topic", "--atoms", str(atoms_path), "--provider", "ai", "--ai-backend", "online"])
        self.assertEqual(res["topic"], "缓存与学习")
        self.assertEqual(res["image_ref"], "figs/illustrations/" + Path(res["image_ref"]).name)
        self.assertEqual(res["anchor"]["kid"], "K-0001")
        Path(res["out"]).write_bytes(PNG_1X1)
        attached = self.run_ci(["attach", "--atoms", str(atoms_path), "--spec", res["spec"]])
        self.assertEqual(attached["attached"], 1)
        rows = json.loads(atoms_path.read_text(encoding="utf-8"))["atoms"]
        self.assertEqual(rows[0]["image_origin"], "ai")
        self.assertEqual(rows[0]["image_scope"], "topic")
        self.assertTrue(rows[0]["image_caption"].startswith("专题图："))
        self.assertTrue((self.tmp / "out" / rows[0]["image"]).is_file())
        self.assertFalse(rows[1].get("image"))

    @unittest.skipUnless(ci._pil(), "atoms 离线渲染需要 Pillow")
    def test_render_atoms_standard_layout_writes_relative_ref(self):
        atoms_dir = self.tmp / "out" / "plan" / "atoms"
        atoms_dir.mkdir(parents=True)
        atoms_path = atoms_dir / "part-01.json"
        atoms = {"atoms": [make_card(), make_cloze()]}
        atoms_path.write_text(json.dumps(atoms, ensure_ascii=False, indent=2), encoding="utf-8")
        result = self.run_ci(["render", "--atoms", str(atoms_path)])
        self.assertEqual(result["generated"], 2)
        rows = json.loads(atoms_path.read_text(encoding="utf-8"))["atoms"]
        for atom in rows:
            self.assertTrue(atom["image"].startswith("figs/illustrations/"), atom["image"])
            self.assertTrue((self.tmp / "out" / atom["image"]).is_file())
            self.assertEqual(atom["image_origin"], "self")


class IllustrationCheckGateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.cards_path = self.tmp / "cards.json"

    def write_cards(self, cards):
        self.cards_path.write_text(
            json.dumps({"deck": "测试", "cards": cards}, ensure_ascii=False, indent=2),
            encoding="utf-8")

    def test_check_on_demand_but_requires_ai_topic_image(self):
        self.write_cards([make_card(), make_cloze()])
        default = check_cards.check(["--cards", str(self.cards_path)])
        self.assertFalse(default["ok"])
        codes = {p["code"] for p in default["problems"]}
        self.assertIn("topic_illustration_required", codes)
        self.assertNotIn("image_required", codes)
        self.assertFalse(default["image"]["required"])
        self.assertEqual(default["image"]["self"], 0)
        self.assertEqual(default["image"]["topic"], 0)
        self.assertEqual(default["image"]["ratio"], 0.0)
        self.assertTrue(default["image"]["topic_required"])

        legacy = check_cards.check(["--cards", str(self.cards_path), "--allow-no-topic-image"])
        self.assertTrue(legacy["ok"], legacy["problems"])
        self.assertFalse(legacy["image"]["required"])
        self.assertFalse(legacy["image"]["topic_required"])
        alias = check_cards.check(["--cards", str(self.cards_path), "--allow-no-self-image"])
        self.assertTrue(alias["ok"], alias["problems"])
        self.assertFalse(alias["image"]["topic_required"])

    @unittest.skipUnless(ci._pil(), "需要 Pillow 才能离线渲染主题图")
    def test_on_demand_allows_other_cards_without_image_but_requires_topic(self):
        self.write_cards([make_card(), make_cloze()])
        ci.main(["render", "--cards", str(self.cards_path),
                 "--out-dir", str(self.tmp / "figs" / "illustrations"),
                 "--point-id", "recall"])
        # 自绘图只是普通按需配图，不能顶替 AI 专题总结图
        default = check_cards.check(["--cards", str(self.cards_path)])
        self.assertFalse(default["ok"])
        self.assertIn("topic_illustration_required", {p["code"] for p in default["problems"]})
        self.assertEqual(default["image"]["self"], 1)
        self.assertEqual(default["image"]["topic"], 0)
        self.assertEqual(default["image"]["ratio"], 0.5)
        allowed = check_cards.check(["--cards", str(self.cards_path), "--allow-no-topic-image"])
        self.assertTrue(allowed["ok"], allowed["problems"])

        strict = check_cards.check(["--cards", str(self.cards_path),
                                    "--allow-no-topic-image", "--require-all-images"])
        self.assertFalse(strict["ok"])
        self.assertIn("image_required", {p["code"] for p in strict["problems"]})
        self.assertTrue(strict["image"]["required"])
        self.assertEqual(strict["image"]["missing"], ["K-0002"])

        compat = check_cards.check(["--cards", str(self.cards_path),
                                    "--allow-no-topic-image", "--allow-missing-image"])
        self.assertTrue(compat["ok"], compat["problems"])
        self.assertFalse(compat["image"]["required"])

    def test_image_field_or_inline_img_counts_as_illustrated(self):
        (self.tmp / "pic.png").write_bytes(PNG_1X1)
        self.write_cards([
            make_card(kid="K-0001", point_id="a", image="pic.png",
                      image_caption="自绘：检索练习", image_origin="self"),
            make_card(kid="K-0002", point_id="b", front="内嵌图片时这是什么？",
                      back='<ul><li>要点一</li><li>要点二</li></ul><img src="pic.png">',
                      image_caption="专题图：内嵌图", image_origin="ai", image_scope="topic"),
        ])
        result = check_cards.check(["--cards", str(self.cards_path), "--allow-local-ai-fallback"])
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["image"]["cards"], 2)
        self.assertEqual(result["image"]["self"], 1)
        self.assertEqual(result["image"]["topic"], 1)
        self.assertEqual(result["image"]["ratio"], 1.0)

    def test_topic_scope_requires_ai_or_self_origin_and_self_caption_marker(self):
        (self.tmp / "pic.png").write_bytes(PNG_1X1)
        # 本地自绘必须标「自绘」；只写「自绘：」不算专题总览图（图注要以「专题图：」开头）
        self.write_cards([
            make_card(kid="K-0001", point_id="a", image="pic.png",
                      image_caption="自绘：检索练习", image_origin="self", image_scope="topic"),
            make_cloze(kid="K-0002", point_id="b", image="pic.png",
                       image_caption="主题图：缓存", image_origin="ai", image_scope="weird"),
        ])
        result = check_cards.check(["--cards", str(self.cards_path)])
        warns = {w["code"] for w in result["warnings"]}
        self.assertIn("topic_image_caption_mismatch", warns)
        self.assertNotIn("image_origin_mismatch", warns)  # self+topic 不再要求「自绘：」开头
        self.assertIn("image_scope_invalid", warns)
        # 图注不以「专题图：」开头：不算数，默认仍然报缺专题图
        self.assertFalse(result["ok"])
        self.assertIn("topic_illustration_required", {p["code"] for p in result["problems"]})
        self.assertEqual(result["image"]["topic"], 0)

        # 自绘专题图：image_origin=self + image_scope=topic + 图注「专题图：…（自绘）…」即算数；
        # 单卡 AI 图需旧专题兼容开关，且图注仍按主题图规则告警
        self.write_cards([
            make_card(kid="K-0001", point_id="a", image="pic.png",
                      image_caption="专题图：检索练习（自绘）——一图看懂本专题", image_origin="self",
                      image_scope="topic"),
            make_cloze(kid="K-0002", point_id="b", image="pic.png",
                       image_caption="随手写的图注", image_origin="ai"),
        ])
        result = check_cards.check(["--cards", str(self.cards_path), "--allow-legacy-ai", "--allow-local-ai-fallback"])
        warns = {w["code"] for w in result["warnings"]}
        self.assertNotIn("topic_image_caption_mismatch", warns)
        self.assertNotIn("topic_image_origin_mismatch", warns)
        self.assertIn("ai_image_non_topic", warns)  # 单卡 AI 图（旧专题兼容下降为告警）
        self.assertIn("image_origin_mismatch", warns)  # 旧单卡 AI 图注要以「主题图：」开头
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["image"]["topic"], 1)
        self.assertEqual(result["ai_images"]["card"], 1)

        # self+topic 但图注漏了「自绘」→ 告警且不算数；非法 origin 仍告警
        self.write_cards([
            make_card(kid="K-0001", point_id="a", image="pic.png",
                      image_caption="专题图：检索练习", image_origin="self", image_scope="topic"),
            make_cloze(kid="K-0002", point_id="b", image="pic.png",
                       image_caption="专题图：缓存", image_origin="web", image_scope="topic"),
        ])
        result = check_cards.check(["--cards", str(self.cards_path)])
        warns = {w["code"] for w in result["warnings"]}
        self.assertIn("topic_image_caption_mismatch", warns)
        self.assertIn("topic_image_origin_mismatch", warns)
        self.assertEqual(result["image"]["topic"], 1)

        self.write_cards([
            make_card(kid="K-0001", point_id="a", image="pic.png",
                      image_caption="专题图：检索练习", image_origin="ai", image_scope="topic"),
        ])
        result = check_cards.check(["--cards", str(self.cards_path), "--allow-local-ai-fallback"])
        warns = {w["code"] for w in result["warnings"]}
        self.assertNotIn("topic_image_origin_mismatch", warns)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["image"]["topic"], 1)


if __name__ == "__main__":
    unittest.main()