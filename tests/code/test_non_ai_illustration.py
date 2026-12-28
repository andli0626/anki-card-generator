#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""非 AI 本地绘图替代 AI 配图（v1.16.0）的回归测试。

覆盖：
  - topic 默认非 AI 直出：一条命令出 PNG（draw.io 优先 / Pillow 兜底）、写回 origin=self + scope=topic、
    图注「专题图：…（自绘）…」、生成 .drawio 源文件、check_cards 直接通过（不需要 --allow-no-topic-image）
  - 已有自绘专题图再次运行：status=keep 不重画
  - 降级：draw.io 抛错时 auto 落 Pillow；显式 --provider drawio 抛错则 stderr JSON + exit 1
  - 防剧透：板块/关键词命中 back 答案片段 → illustration_spoiler_risk 拒绝；--outline 可手工指定
  - 历史继承：历史账本里已有 self+topic 专题图 → prepare 合并自动带 --allow-no-topic-image
  - AI 回归：--provider ai 保持旧三步（prompt_md → 文生图 → attach），origin=ai，图注不带「自绘」
  - render --provider drawio/auto 产纸感主题图；diagram（archify）按紧凑 spec 出图并写回（无环境则 skip）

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
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)

import card_illustration as ci  # noqa: E402
import check_cards  # noqa: E402
import delivery  # noqa: E402
import diagram_render as dr  # noqa: E402


def make_atom(**overrides):
    atom = {
        "point_id": "recall",
        "chunk_id": "DOC-0001",
        "type": "qa",
        "category": "学习方法",
        "concept": "检索练习",
        "front": "检索练习的步骤是什么？",
        "back": "<ul><li>先尝试回忆</li><li>再核对原文</li></ul>",
    }
    atom.update(overrides)
    return atom


def make_cloze(**overrides):
    atom = {
        "point_id": "timeout",
        "chunk_id": "DOC-0002",
        "type": "cloze",
        "category": "缓存",
        "concept": "缓存周期",
        "text": "缓存周期是{{c1::30秒}}。",
        "extra": "按原文设置。",
    }
    atom.update(overrides)
    return atom


def _pil_png(path, size=(60, 60)):
    from PIL import Image
    Image.new("RGB", size, (240, 235, 220)).save(path, "PNG")


class NonAiTopicCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "out"
        (self.root / "plan" / "atoms").mkdir(parents=True)
        (self.root / "plan" / "part-01.json").write_text(
            json.dumps({"part": "01", "topic": "缓存与检索"}, ensure_ascii=False), encoding="utf-8")
        self.atoms_path = self.root / "plan" / "atoms" / "part-01.json"
        self.atoms_path.write_text(json.dumps(
            {"atoms": [make_atom(), make_cloze()]}, ensure_ascii=False, indent=2), encoding="utf-8")
        # 本文件专门验证「本机模型不可用时的非 AI 降级路径」：默认/auto 必须先探测到本机不可用。
        self._local_off = mock.patch.object(
            ci.local_ai, "probe", return_value={"available": False, "reasons": ["test-disabled"]})
        self._local_off.start()
        self.addCleanup(self._local_off.stop)
        # 模拟本机无 Chrome：排字合成也不可用，专门验证「排字/本机模型都不可用」时的非 AI 降级路径。
        self._poster_off = mock.patch.object(ci.tp, "chrome_available", return_value=False)
        self._poster_off.start()
        self.addCleanup(self._poster_off.stop)

    def _run(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            ci.main(list(argv))
        return out.getvalue(), err.getvalue()

    def _cards_from_atoms(self):
        rows = json.loads(self.atoms_path.read_text(encoding="utf-8"))["atoms"]
        cards = []
        for i, row in enumerate(rows, 1):
            row = dict(row, kid="K-%04d" % i, source="a.md")
            cards.append(row)
        cpath = self.root / "gen" / "cards.json"
        cpath.parent.mkdir(parents=True, exist_ok=True)
        delivery.write(cpath, {"deck": "缓存与检索", "cards": cards})
        return cpath

    def test_topic_default_non_ai_renders_writes_back_and_passes_check(self):
        stdout, _ = self._run("topic", "--atoms", str(self.atoms_path))
        res = json.loads(stdout)
        self.assertEqual(res["status"], "rendered")
        self.assertEqual(res["origin"], "self")
        self.assertEqual(res["scope"], "topic")
        self.assertIn(res["provider"], ("drawio", "pillow"))
        self.assertEqual(res["topic"], "缓存与检索")
        self.assertTrue(res["caption"].startswith("专题图："))
        self.assertIn("自绘", res["caption"])
        out_png = Path(res["out"])
        self.assertTrue(out_png.is_file() and out_png.stat().st_size > 1000)
        from PIL import Image
        with Image.open(out_png) as im:
            self.assertLessEqual(im.width, 1440)
            self.assertGreaterEqual(im.height, 100)
        self.assertEqual(res["image_ref"], "figs/illustrations/" + out_png.name)
        # 纸感专题总览图默认走 draw.io 并留下可编辑的 .drawio 源文件（本机没装 drawio 时退 Pillow 不强求）
        if res["provider"] == "drawio":
            src = Path(res["source"])
            self.assertTrue(src.is_file() and src.suffix == ".drawio")
            errors = dr.validate_drawio_xml(src.read_text(encoding="utf-8"))
            self.assertEqual(errors, [])
        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec["scope"], "topic")
        self.assertEqual(spec["items"][0]["origin"], "self")
        self.assertNotIn("prompt", spec["items"][0])  # 非 AI 不出文生图 prompt
        self.assertTrue(spec["overview"]["sections"])
        self.assertEqual(spec["profile"]["topic"], "缓存与检索")

        # 写回的 atoms 字段
        rows = json.loads(self.atoms_path.read_text(encoding="utf-8"))["atoms"]
        self.assertEqual(rows[0]["image_origin"], "self")
        self.assertEqual(rows[0]["image_scope"], "topic")
        self.assertEqual(rows[0]["image"], res["image_ref"])
        self.assertTrue((self.root / rows[0]["image"]).is_file())
        self.assertFalse(rows[1].get("image"))

        # 一次命令后 check_cards 直接通过（无需 --allow-no-topic-image）
        result = check_cards.check(["--cards", str(self._cards_from_atoms())])
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["image"]["topic"], 1)

        # 同一载体卡已有自绘专题图：再运行（指定该卡）keep，不重画
        stdout2, _ = self._run("topic", "--atoms", str(self.atoms_path), "--point-id", "recall")
        res2 = json.loads(stdout2)
        self.assertEqual(res2["status"], "keep")
        self.assertEqual(res2["image_ref"], res["image_ref"])

    def test_auto_falls_back_to_pillow_and_drawio_provider_fails_loud(self):
        with mock.patch.object(dr, "render_topic_drawio", side_effect=RuntimeError("drawio_missing: mock")):
            stdout, _ = self._run("topic", "--atoms", str(self.atoms_path), "--provider", "auto")
            res = json.loads(stdout)
            self.assertEqual(res["provider"], "pillow")
            self.assertIn("drawio_missing", res["fallback"])
            self.assertTrue(Path(res["out"]).is_file())

        other = self.root / "p2"
        other.mkdir()
        (other / "plan" / "atoms").mkdir(parents=True)
        (other / "plan" / "part-01.json").write_text(
            json.dumps({"part": "01", "topic": "降级测试"}, ensure_ascii=False), encoding="utf-8")
        atoms2 = other / "plan" / "atoms" / "part-01.json"
        atoms2.write_text(json.dumps({"atoms": [make_atom()]}, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(dr, "render_topic_drawio", side_effect=RuntimeError("drawio_boom")):
            with self.assertRaises(SystemExit) as cm:
                self._run("topic", "--atoms", str(atoms2), "--provider", "drawio")
        self.assertEqual(cm.exception.code, 1)

    def test_spoiler_guard_filters_and_rejects_answer_fragments(self):
        # ① 分类/概念与背面答案短语撞车：自动过滤掉，总览图文字不出现答案片段
        atoms_path = self.root / "plan" / "atoms" / "spoiler.json"
        atoms_path.write_text(json.dumps({"atoms": [
            make_atom(category="先尝试回忆", concept="先尝试回忆")]}, ensure_ascii=False), encoding="utf-8")
        stdout, _ = self._run("topic", "--atoms", str(atoms_path),
                              "--out-dir", str(self.root / "figs-filtered"))
        res = json.loads(stdout)
        self.assertEqual(res["status"], "rendered")
        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        blob = json.dumps(spec["overview"], ensure_ascii=False)
        self.assertNotIn("先尝试回忆", blob)
        self.assertNotIn("再核对原文", blob)
        self.assertEqual(dr.find_spoiler_hits(
            ci.overview_texts(spec["overview"]), {"先尝试回忆", "再核对原文"}), [])

        # ② 专题名本身就撞答案：兜底防线拒绝出图，且不写回半成品
        bad_root = self.root / "bad"
        (bad_root / "plan" / "atoms").mkdir(parents=True)
        (bad_root / "plan" / "part-01.json").write_text(
            json.dumps({"part": "01", "topic": "先尝试回忆"}, ensure_ascii=False), encoding="utf-8")
        bad_atoms = bad_root / "plan" / "atoms" / "part-01.json"
        bad_atoms.write_text(json.dumps({"atoms": [make_atom()]}, ensure_ascii=False), encoding="utf-8")
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, redirect_stderr(err), redirect_stdout(io.StringIO()):
            ci.main(["topic", "--atoms", str(bad_atoms)])
        self.assertEqual(cm.exception.code, 1)
        payload = json.loads(err.getvalue().strip())
        self.assertFalse(payload["ok"])
        self.assertIn("illustration_spoiler_risk", payload["error"])
        rows = json.loads(bad_atoms.read_text(encoding="utf-8"))["atoms"]
        self.assertFalse(rows[0].get("image"))

        # ③ --outline 手工给定安全标题+板块 → 可以正常出图
        outline = self.root / "outline.json"
        outline.write_text(json.dumps({"title": "学习方法", "sections": [
            {"label": "学习方法", "items": ["检索", "间隔"]},
            {"label": "缓存", "items": ["周期"]}]}, ensure_ascii=False), encoding="utf-8")
        stdout, _ = self._run("topic", "--atoms", str(bad_atoms), "--outline", str(outline),
                              "--out-dir", str(bad_root / "figs"))
        out = json.loads(stdout)
        self.assertEqual(out["status"], "rendered")
        spec2 = json.loads(Path(out["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec2["overview"]["title"], "学习方法")
        self.assertEqual([s["label"] for s in spec2["overview"]["sections"]], ["学习方法", "缓存"])

    def test_provider_ai_keeps_legacy_three_step_flow(self):
        stdout, _ = self._run("topic", "--atoms", str(self.atoms_path), "--provider", "ai", "--ai-backend", "online")
        res = json.loads(stdout)
        self.assertEqual(res["status"], "need")
        self.assertTrue(Path(res["prompt_md"]).is_file())
        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        item = spec["items"][0]
        self.assertEqual(item["origin"], "ai")
        self.assertTrue(item["caption"].startswith("专题图："))
        self.assertNotIn("自绘", item["caption"])
        self.assertTrue(item.get("prompt"))
        _pil_png(item["out"])
        attached, _ = self._run("attach", "--atoms", str(self.atoms_path), "--spec", res["spec"])
        self.assertEqual(json.loads(attached)["attached"], 1)
        rows = json.loads(self.atoms_path.read_text(encoding="utf-8"))["atoms"]
        self.assertEqual(rows[0]["image_origin"], "ai")
        self.assertEqual(rows[0]["image_scope"], "topic")
        self.assertNotIn("自绘", rows[0]["image_caption"])


class InheritedTopicAndAttachTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_merge_inherits_self_topic_image_from_history(self):
        root = self.tmp / "proj"
        stage = self.tmp / "stage"
        (stage / "gen").mkdir(parents=True)
        (root / "plan").mkdir(parents=True)
        old = {"deck": "缓存与检索", "decks": [], "model": {"id": 1}, "cloze_model": {"id": 2}, "cards": [{
            "point_id": "a", "kid": "K-0001", "image": "figs/x.png",
            "image_origin": "self", "image_scope": "topic",
            "image_caption": "专题图：缓存与检索（自绘）——一图看懂",
        }]}
        captured = {}

        def fake_merge(argv):
            captured["merge_argv"] = list(argv)
            stage_gen = stage / "gen"
            stage_gen.mkdir(parents=True, exist_ok=True)
            delivery.write(stage_gen / "cards.json", dict(old, cards=[{
                "point_id": "a", "kid": "K-0001", "front": "问？", "back": "<ul><li>答</li></ul>",
                "image": "figs/x.png", "image_origin": "self", "image_scope": "topic"}]))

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

    def test_attach_topic_respects_self_origin_and_caption(self):
        root = self.tmp / "proj2"
        (root / "figs").mkdir(parents=True)
        png = root / "figs" / "t.png"
        _pil_png(png)
        cards_path = root / "gen" / "cards.json"
        cards_path.parent.mkdir(parents=True)
        delivery.write(cards_path, {"deck": "专题", "cards": [{
            "kid": "K-0001", "point_id": "a", "type": "qa", "front": "问？",
            "back": "<ul><li>答</li></ul>"}]})
        spec = {"target": {"kind": "cards", "files": [str(cards_path)],
                           "root": str(root), "standard": False},
                "items": [{"kid": "K-0001", "index": 0, "scope": "topic", "origin": "self",
                           "out": str(png), "caption": "专题图：专题（自绘）——一图看懂"}]}
        spec_path = root / "spec.json"
        delivery.write(spec_path, spec)
        out = io.StringIO()
        with redirect_stdout(out):
            ci.main(["attach", "--spec", str(spec_path)])
        row = delivery.read(cards_path)["cards"][0]
        self.assertEqual(row["image_origin"], "self")
        self.assertEqual(row["image_scope"], "topic")
        self.assertTrue(row["image_caption"].startswith("专题图："))
        self.assertIn("自绘", row["image_caption"])

    def test_render_provider_drawio_matches_provider_contract(self):
        if not (ci._pil() or dr.which_drawio()):
            self.skipTest("缺少 Pillow/drawio")
        root = self.tmp / "proj3"
        atoms_path = root / "plan" / "atoms" / "part-01.json"
        atoms_path.parent.mkdir(parents=True)
        atoms_path.write_text(json.dumps({"atoms": [make_atom()]}, ensure_ascii=False), encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            ci.main(["render", "--atoms", str(atoms_path), "--provider", "auto"])
        res = json.loads(out.getvalue())
        self.assertEqual(res["generated"], 1)
        self.assertIn(res["provider"], ("drawio", "pillow"))
        row = json.loads(atoms_path.read_text(encoding="utf-8"))["atoms"][0]
        self.assertEqual(row["image_origin"], "self")
        self.assertTrue(row["image_caption"].startswith("自绘："))
        self.assertTrue((root / row["image"]).is_file())


class ArchifyDiagramTests(unittest.TestCase):
    def setUp(self):
        backends = dr.detect_backends()
        if not (backends.get("archify") and backends.get("node") and backends.get("chrome")):
            self.skipTest("本机缺 archify/node/Chrome 之一：%s" % {k: bool(v) for k, v in backends.items()})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_diagram_archify_workflow_writes_back_to_single_card(self):
        root = self.tmp / "proj"
        cards_path = root / "gen" / "cards.json"
        cards_path.parent.mkdir(parents=True)
        delivery.write(cards_path, {"deck": "缓存", "cards": [
            {"kid": "K-0001", "point_id": "a", "type": "qa", "category": "缓存",
             "front": "缓存写入流程是什么？", "back": "<ul><li>查表</li><li>回填</li></ul>"},
            {"kid": "K-0002", "point_id": "b", "type": "qa", "front": "别的卡？", "back": "<ul><li>x</li></ul>"},
        ]})
        spec = {"title": "缓存写入流程",
                "lanes": [{"id": "l1", "label": "写入"}],
                "nodes": [{"id": "n1", "lane": "l1", "col": 1, "type": "start", "label": "请求"},
                          {"id": "n2", "lane": "l1", "col": 2, "type": "process", "label": "查表"},
                          {"id": "n3", "lane": "l1", "col": 3, "type": "end", "label": "回填"}],
                "edges": [{"from": "n1", "to": "n2", "label": "进入"},
                          {"from": "n2", "to": "n3", "label": "未命中"}]}
        spec_path = root / "wf.json"
        delivery.write(spec_path, spec)
        out = io.StringIO()
        with redirect_stdout(out):
            ci.main(["diagram", "--cards", str(cards_path), "--point-id", "a",
                     "--type", "workflow", "--spec", str(spec_path)])
        res = json.loads(out.getvalue())
        self.assertEqual(res["status"], "rendered")
        self.assertEqual(res["provider"], "archify")
        self.assertEqual(res["origin"], "self")
        png = Path(res["out"])
        self.assertTrue(png.is_file() and png.stat().st_size > 1000)
        from PIL import Image
        with Image.open(png) as im:
            self.assertLessEqual(im.width, 1440)
        row = delivery.read(cards_path)["cards"][0]
        self.assertEqual(row["image_origin"], "self")
        self.assertTrue(row["image_caption"].startswith("自绘："))
        self.assertNotIn("image_scope", row)  # 单卡按需图，不是专题总览图
        self.assertFalse(delivery.read(cards_path)["cards"][1].get("image"))
        # 再次运行不带 --force：keep
        out2 = io.StringIO()
        with redirect_stdout(out2):
            ci.main(["diagram", "--cards", str(cards_path), "--point-id", "a",
                     "--type", "workflow", "--spec", str(spec_path)])
        self.assertEqual(json.loads(out2.getvalue())["status"], "keep")

    def test_diagram_requires_exactly_one_card(self):
        root = self.tmp / "proj4"
        cards_path = root / "gen" / "cards.json"
        cards_path.parent.mkdir(parents=True)
        delivery.write(cards_path, {"deck": "缓存", "cards": [
            {"kid": "K-0001", "point_id": "a", "type": "qa", "front": "问？", "back": "x"},
            {"kid": "K-0002", "point_id": "b", "type": "qa", "front": "再问？", "back": "y"}]})
        spec_path = root / "t.json"
        delivery.write(spec_path, {"title": "t", "nodes": [{"id": "r", "label": "根"}]})
        with self.assertRaises(SystemExit) as cm:
            ci.main(["diagram", "--cards", str(cards_path), "--type", "tree", "--spec", str(spec_path)])
        self.assertIn("恰好一张卡", str(cm.exception))


class OfflineScreenshotTests(unittest.TestCase):
    def test_playwright_uses_local_browser_and_blocks_network(self):
        from types import SimpleNamespace
        manager = mock.MagicMock()
        pw = manager.__enter__.return_value
        browser = pw.chromium.launch.return_value
        page = browser.new_page.return_value
        page.locator.return_value.screenshot.side_effect = (
            lambda path, **kw: Path(path).write_bytes(b"png" * 40))
        fake = SimpleNamespace(sync_playwright=lambda: manager, Error=RuntimeError)
        with mock.patch.dict(sys.modules, {"playwright.sync_api": fake}):
            dr._screenshot_local_html("/local/chrome", "/tmp/diagram.html", "/tmp/out.png", 800, 320, 1.5)
        pw.chromium.launch.assert_called_once_with(
            executable_path="/local/chrome", headless=True, timeout=dr.CHROME_TIMEOUT * 1000)
        browser.new_page.assert_called_once_with(
            viewport={"width": 800, "height": 320}, device_scale_factor=1.5)
        self.assertEqual([call.args[0] for call in page.route.call_args_list],
                         ["http://**/*", "https://**/*"])
        route = mock.Mock()
        page.route.call_args_list[0].args[1](route)
        route.abort.assert_called_once_with()
        page.goto.assert_called_once_with(Path("/tmp/diagram.html").resolve().as_uri(), wait_until="load")
        page.locator.assert_called_once_with(".wrap")
        page.locator.return_value.screenshot.assert_called_once_with(path="/tmp/out.png", animations="disabled")
        browser.close.assert_called_once_with()

    def test_playwright_failure_closes_browser_and_stays_an_error(self):
        from types import SimpleNamespace
        manager = mock.MagicMock()
        browser = manager.__enter__.return_value.chromium.launch.return_value
        browser.new_page.return_value.goto.side_effect = RuntimeError("mock screenshot failure")
        fake = SimpleNamespace(sync_playwright=lambda: manager, Error=RuntimeError)
        with mock.patch.dict(sys.modules, {"playwright.sync_api": fake}):
            with self.assertRaisesRegex(RuntimeError, "chrome_screenshot_failed"):
                dr._screenshot_local_html("/local/chrome", "/tmp/diagram.html", "/tmp/out.png", 800, 320, 1)
        browser.close.assert_called_once_with()

    def test_missing_playwright_preserves_cli_with_temporary_profile(self):
        import browser_shot
        profiles = []
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.png"

            def screenshot(command, **kwargs):
                profiles.append(Path(next(arg.split("=", 1)[1] for arg in command
                                          if arg.startswith("--user-data-dir="))))
                self.assertTrue(profiles[0].is_dir())
                self.assertNotIn("--no-sandbox", command)
                self.assertIn("--disable-background-networking", command)
                output.write_bytes(b"png" * 100)
                return mock.Mock(returncode=0, stderr="", stdout="")

            with mock.patch.dict(sys.modules, {"playwright.sync_api": None}), \
                    mock.patch.object(browser_shot.subprocess, "run", side_effect=screenshot) as run:
                dr._screenshot_local_html("/local/chrome", "/tmp/diagram.html", output, 800, 320, 1)
            self.assertTrue(output.is_file())
            run.assert_called_once()
            self.assertFalse(profiles[0].exists())


if __name__ == "__main__":
    unittest.main()