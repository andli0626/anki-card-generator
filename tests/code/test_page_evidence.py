#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码解读场景的「页面实证 + 增量追加」回归测试。

覆盖本轮三个新脚本的非交互部分（不启动浏览器、不连 AnkiConnect）：
  - page_shots：spec 校验、压缩落盘、报告条目结构
  - append_chapter：默认号推导、重复正面拦截、kid 续号、备份、dry-run 不改文件
  - deck_align：HTML 去标签归一化（判断重复用的键）

运行：
  python3 -m unittest discover -s tests/code -p "test_*.py"
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)

import deck_align    # noqa: E402
import page_shots    # noqa: E402


def write(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def base_cards():
    return {
        "title": "测试 · 卡片总表",
        "deck": "测试牌组",
        "deck_id": 1800000000100,
        "style": "paper",
        "category": "测试",
        "decks": [{"id": 1800000000201, "name": "测试牌组::01 基础"}],
        "cards": [
            {"type": "qa", "front": "第一张卡问什么？", "back": "<ul><li>答</li></ul>",
             "deck": "测试牌组::01 基础", "category": "测试", "kid": "K-0001"},
            {"type": "qa", "front": "第二张卡问什么？", "back": "<ul><li>答</li></ul>",
             "deck": "测试牌组::01 基础", "category": "测试", "kid": "K-0002"},
        ],
    }


class TestPageShots(unittest.TestCase):
    def test_spec_rejects_duplicate_names(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "spec.json")
        write(p, {"shots": [{"name": "a", "route": "x"}, {"name": "a", "route": "y"}]})
        with self.assertRaises(SystemExit):
            page_shots.load_spec(p)

    def test_spec_accepts_plain_list(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "spec.json")
        write(p, [{"name": "a", "route": "dashboard"}, {"name": "b", "phase": "boot"}])
        spec = page_shots.load_spec(p)
        self.assertEqual([s["name"] for s in spec["shots"]], ["a", "b"])

    def test_compress_limits_width(self):
        try:
            from PIL import Image
        except Exception:
            self.skipTest("无 Pillow")
        tmp = tempfile.mkdtemp()
        src = os.path.join(tmp, "big.png")
        Image.new("RGB", (1600, 900), (20, 30, 40)).save(src)
        size, kb = page_shots.compress(src, os.path.join(tmp, "out.jpg"), "jpeg", 80, 1400)
        self.assertEqual(size[0], 1400)
        self.assertGreater(kb, 0)


class TestAppendChapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cards = os.path.join(self.tmp, "cards.json")
        write(self.cards, base_cards())
        self.chunks = os.path.join(self.tmp, "chunks.json")
        write(self.chunks, {"version": 1, "generated_at": "2026-12-14 00:00",
                            "files": [{"rel": "01.md", "status": "ok", "meta": {}}],
                            "chunks": [{"id": "c-1", "rel": "01.md", "heading": ["01 章", "小节"],
                                        "chars": 100, "line_start": 3, "line_end": 6,
                                        "text": "这是用来测试第二层小节的原文，包含一个数字 5。"}]})
        self.atoms = os.path.join(self.tmp, "atoms.json")
        write(self.atoms, {"atoms": [{"type": "qa", "chunk_id": "c-1",
                                      "front": "新章里的卡问什么？",
                                      "back": "<ul><li>答</li></ul>",
                                      "source": "01.md:5", "tags": ["测试"]}]})

    def call(self, *extra, atoms=None, cards=None):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "append_chapter.py"),
                               "--cards", cards or self.cards, "--chunks", self.chunks,
                               "--atoms", atoms or self.atoms,
                               "--subdeck-name", "测试牌组::02 新章", *extra],
                              capture_output=True, text=True)

    def test_dry_run_does_not_touch_cards(self):
        before = open(self.cards, encoding="utf-8").read()
        r = self.call("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["cards_after"], 3)
        self.assertEqual(open(self.cards, encoding="utf-8").read(), before)

    def test_append_keeps_old_cards_and_continue_kid(self):
        r = self.call()
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.load(open(self.cards, encoding="utf-8"))
        self.assertEqual(len(d["cards"]), 3)
        self.assertEqual(d["cards"][0]["front"], "第一张卡问什么？")
        self.assertEqual(d["cards"][-1]["kid"], "K-0003")
        self.assertEqual(d["cards"][-1]["deck"], "测试牌组::02 新章")
        decks = [x["name"] for x in d["decks"]]
        self.assertIn("测试牌组::02 新章", decks)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "cards.before-append-02.json")))

    def test_duplicate_front_blocks(self):
        dup = os.path.join(self.tmp, "atoms-dup.json")
        write(dup, {"atoms": [{"type": "qa", "chunk_id": "c-1",
                              "front": "第一张卡问什么？", "back": "<ul><li>答</li></ul>"}]})
        r = self.call(atoms=dup)
        self.assertEqual(r.returncode, 1)
        self.assertIn("重复", r.stderr)
        self.assertEqual(len(json.load(open(self.cards, encoding="utf-8"))["cards"]), 2)

    def test_existing_subdeck_reuses_id(self):
        d = base_cards()
        d["decks"].append({"id": 1800000000301, "name": "测试牌组::02 新章"})
        target = os.path.join(self.tmp, "cards2.json")
        write(target, d)
        r = self.call(cards=target)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.load(open(target, encoding="utf-8"))
        names = [x["name"] for x in out["decks"]]
        self.assertEqual(names.count("测试牌组::02 新章"), 1)
        self.assertEqual([x["id"] for x in out["decks"] if x["name"] == "测试牌组::02 新章"],
                         [1800000000301])


class TestDeckAlign(unittest.TestCase):
    def test_plain_strips_typetag_and_punctuation(self):
        a = deck_align.plain('<div class="typetag">问答题</div><div>25 个路由分几类？</div>')
        b = deck_align.plain("25个路由分几类")
        self.assertIn("25个路由分几类", a)
        self.assertEqual(a, b)

    def test_plain_keeps_ascii_terms(self):
        self.assertIn("render", deck_align.plain("<code>render()</code> 做了什么"))


if __name__ == "__main__":
    unittest.main()
