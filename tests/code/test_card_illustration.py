#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按需主题配图（card_illustration.py）与卡检口径的回归测试。

覆盖：
  - spec/prompt 只用主题信息，qa 配图不引用 back 答案（不剧透）
  - 离线 render 写回 image/image_caption/image_origin、备份、PNG 可读
  - 按 point_id 只给选中的卡配图（不强迫每张卡都有图）
  - spec → 文生图 → attach：缺失 --require-all 退出 1、坏图拒绝、超宽缩放
  - 已有配图默认保留，--force 才重生成任务
  - atoms 标准布局的图片相对路径
  - check_cards 默认按需配图 + 每个专题至少一条自绘配图（image_origin=self）
  - --require-all-images 显式逐卡必配；--allow-no-self-image 兼容旧专题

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
        self.assertTrue(checked["ok"], checked["problems"])
        self.assertFalse(checked["image"]["required"])
        self.assertEqual(checked["image"]["self"], 2)
        self.assertTrue(checked["image"]["self_required"])
        self.assertEqual(checked["image"]["ratio"], 1.0)
        self.assertIn("image_too_many", {w["code"] for w in checked["warnings"]})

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
        self.assertTrue(checked["ok"], checked["problems"])
        self.assertFalse(checked["image"]["required"])
        self.assertEqual(checked["image"]["self"], 1)
        self.assertEqual(checked["image"]["ratio"], 0.5)

    @unittest.skipUnless(ci._pil(), "需要 Pillow 才能生成测试图片并验证缩放")
    def test_spec_attach_require_all_invalid_and_shrink(self):
        self.write_cards([make_card(), make_cloze()])
        spec = self.run_ci(["spec", "--cards", str(self.cards_path),
                            "--out-dir", str(self.out_dir)])
        self.assertEqual((spec["total"], spec["need"], spec["keep"]), (2, 2, 0))
        spec_data = json.loads(Path(spec["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(len(spec_data["items"]), 2)
        for item in spec_data["items"]:
            self.assertTrue(item["prompt"])
            self.assertTrue(item["out"].endswith(".png"))
        prompts_md = Path(spec["prompts"]).read_text(encoding="utf-8")
        self.assertNotIn("先尝试回忆", prompts_md)

        # 还没生成图片：--require-all 必须退出码 1，且不改写 cards.json
        before = self.cards_path.read_text(encoding="utf-8")
        missing = self.run_ci(["attach", "--cards", str(self.cards_path),
                               "--spec", spec["spec"], "--require-all"], expect_exit=1)
        self.assertEqual(missing["attached"], 0)
        self.assertEqual(len(missing["missing"]), 2)
        self.assertEqual(self.cards_path.read_text(encoding="utf-8"), before)

        # 先塞一张坏图：attach 要拒绝，不能写回
        first_out = Path(spec_data["items"][0]["out"])
        first_out.write_text("not an image", encoding="utf-8")
        bad = self.run_ci(["attach", "--cards", str(self.cards_path),
                           "--spec", spec["spec"]], expect_exit=None)
        self.assertEqual(len(bad["invalid"]), 1)
        self.assertEqual(bad["attached"], 0)
        self.assertTrue(all(not c.get("image") for c in self.read_cards()))

        # 换成一张 1600×1200 的真图：超宽自动缩到 1440
        from PIL import Image
        Image.new("RGB", (1600, 1200), (250, 248, 241)).save(first_out, "PNG")
        second_out = Path(spec_data["items"][1]["out"])
        Image.new("RGB", (800, 600), (250, 248, 241)).save(second_out, "PNG")

        attached = self.run_ci(["attach", "--cards", str(self.cards_path),
                                "--spec", spec["spec"], "--require-all"])
        self.assertEqual((attached["attached"], len(attached["missing"])), (2, 0))
        self.assertEqual(attached["image_ratio"], 1.0)
        self.assertTrue(attached["resized"])
        with Image.open(first_out) as shrunk:
            self.assertEqual(shrunk.size[0], 1440)
        cards = self.read_cards()
        for card in cards:
            self.assertTrue(card["image"].startswith("figs/illustrations/"))
            self.assertTrue((self.tmp / card["image"]).is_file())
            self.assertEqual(card["image_origin"], "ai")
            self.assertTrue(card["image_caption"].startswith("主题图："))
        manifest = json.loads(Path(attached["manifest"]).read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["images"]), 2)
        backup = Path(str(self.cards_path) + ".before-illustration.json")
        self.assertTrue(backup.is_file())
        # 全是 AI 图时，默认卡检要求至少有一条自绘配图
        checked = self.run_check()
        self.assertFalse(checked["ok"])
        self.assertIn("self_illustration_required", {p["code"] for p in checked["problems"]})
        self.assertTrue(self.run_check("--allow-no-self-image")["ok"])

        # 已有配图且文件存在：spec 默认保留，--force 才重生成
        kept = self.run_ci(["spec", "--cards", str(self.cards_path),
                            "--out-dir", str(self.out_dir)])
        self.assertEqual((kept["need"], kept["keep"]), (0, 2))
        forced = self.run_ci(["spec", "--cards", str(self.cards_path),
                              "--out-dir", str(self.out_dir), "--force"])
        self.assertEqual((forced["need"], forced["keep"]), (2, 0))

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

    def test_check_on_demand_but_requires_one_self_image(self):
        self.write_cards([make_card(), make_cloze()])
        default = check_cards.check(["--cards", str(self.cards_path)])
        self.assertFalse(default["ok"])
        codes = {p["code"] for p in default["problems"]}
        self.assertIn("self_illustration_required", codes)
        self.assertNotIn("image_required", codes)
        self.assertFalse(default["image"]["required"])
        self.assertEqual(default["image"]["self"], 0)
        self.assertEqual(default["image"]["ratio"], 0.0)

        legacy = check_cards.check(["--cards", str(self.cards_path), "--allow-no-self-image"])
        self.assertTrue(legacy["ok"], legacy["problems"])
        self.assertFalse(legacy["image"]["required"])
        self.assertFalse(legacy["image"]["self_required"])

    @unittest.skipUnless(ci._pil(), "需要 Pillow 才能离线渲染主题图")
    def test_on_demand_allows_other_cards_without_image_but_requires_self(self):
        self.write_cards([make_card(), make_cloze()])
        ci.main(["render", "--cards", str(self.cards_path),
                 "--out-dir", str(self.tmp / "figs" / "illustrations"),
                 "--point-id", "recall"])
        default = check_cards.check(["--cards", str(self.cards_path)])
        self.assertTrue(default["ok"], default["problems"])
        self.assertFalse(default["image"]["required"])
        self.assertEqual(default["image"]["self"], 1)
        self.assertEqual(default["image"]["ratio"], 0.5)

        strict = check_cards.check(["--cards", str(self.cards_path), "--require-all-images"])
        self.assertFalse(strict["ok"])
        self.assertIn("image_required", {p["code"] for p in strict["problems"]})
        self.assertTrue(strict["image"]["required"])
        self.assertEqual(strict["image"]["missing"], ["K-0002"])

        compat = check_cards.check(["--cards", str(self.cards_path), "--allow-missing-image"])
        self.assertTrue(compat["ok"], compat["problems"])
        self.assertFalse(compat["image"]["required"])

    def test_image_field_or_inline_img_counts_as_illustrated(self):
        (self.tmp / "pic.png").write_bytes(PNG_1X1)
        self.write_cards([
            make_card(kid="K-0001", point_id="a", image="pic.png",
                      image_caption="自绘：检索练习", image_origin="self"),
            make_card(kid="K-0002", point_id="b", front="内嵌图片时这是什么？",
                      back='<ul><li>要点一</li><li>要点二</li></ul><img src="pic.png">',
                      image_caption="主题图：内嵌图", image_origin="ai"),
        ])
        result = check_cards.check(["--cards", str(self.cards_path)])
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["image"]["cards"], 2)
        self.assertEqual(result["image"]["self"], 1)
        self.assertEqual(result["image"]["ratio"], 1.0)


if __name__ == "__main__":
    unittest.main()