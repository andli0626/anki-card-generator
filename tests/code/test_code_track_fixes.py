#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码解读轨道（轨道 D）两处已修缺陷的回归测试。

1. `interpret_init.py` 生成的《使用说明》必须自洽：ingest 的 `--out` 落点要和后续 `--chunks` 路径一致
   （`ingest_source.py --out <dir>` 直接写 `<dir>/chunks.json`，不会自动再拼一层 `ingest/`；
   旧写法 `--out "$TOP"` 会让 chunks 落在 `$TOP/chunks.json`，而后面读 `$TOP/ingest/chunks.json`，
   正是 LESSONS.md「ingest_source --out 不会自动补 ingest 子层」那条坑的复刻）。
   同时不得写死本机技能路径。
2. `delivery.py` 缺 `plan/pages.json` 的分支必须认 `--allow-missing-page-shots`
   （LESSONS.md 2026-12-28「prepare 页面门禁与 --cards」的待固化项：此前该豁免只对「清单已存在」分支生效）。

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import os
import re
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import delivery  # noqa: E402
import interpret_init  # noqa: E402


class InterpretInitUsageTests(unittest.TestCase):
    def _usage(self):
        return interpret_init.usage_md("示例专题", "/tmp/proj", "business", {})

    def test_ingest_out_matches_chunks_paths(self):
        text = self._usage()
        m = re.search(r'ingest_source\.py --in "[^"]+" --out "([^"]+)"', text)
        self.assertIsNotNone(m, "使用说明里找不到 ingest_source 的 --out：\n%s" % text[:400])
        expect = m.group(1).rstrip("/") + "/chunks.json"
        refs = re.findall(r'--chunks "([^"]+)"', text)
        self.assertTrue(refs, "使用说明里没有 --chunks 引用，无法核对自洽性")
        for ref in refs:
            self.assertEqual(ref, expect,
                             "ingest 写 %s，但后续命令读 %s：照抄会找不到 chunks.json" % (expect, ref))

    def test_no_hardcoded_skill_path(self):
        text = self._usage()
        self.assertNotIn("~/.agents/skills", text)
        self.assertNotIn("/Users/", text)
        self.assertIn("SK=<技能根>", text)


class DeliveryMissingPagesExemptionTests(unittest.TestCase):
    def _merge(self, allow_missing):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            root, stage = tmp / "root", tmp / "stage"
            (stage / "gen").mkdir(parents=True)
            (root / "plan" / "atoms").mkdir(parents=True)
            old = {"deck": "代码专题", "decks": [], "model": {"id": 1}, "cloze_model": {"id": 2}, "cards": []}
            captured = {}

            def fake_merge(argv):
                delivery.write(stage / "gen/cards.json", dict(old, cards=[{
                    "point_id": "a", "kid": "K-0001", "front": "问？", "back": "<ul><li>答</li></ul>"}]))
                return 0

            def fake_check(argv, media_base=None):
                captured["check_argv"] = list(argv)
                return {"ok": True, "problems": [], "warnings": []}

            args = Namespace(deck="代码专题", atoms=None, subdeck=None, category=None, style=None,
                             deck_id=None, model_id=None, cloze_model_id=None, profile="tech",
                             claims=None, code_root=str(tmp / "proj"), quote_source=None,
                             figure_map=None, code_map=None, web_media_root=None,
                             require_all_images=False, allow_no_topic_image=True,
                             allow_no_self_image=False, allow_missing_page_shots=allow_missing,
                             no_local_ai=False)
            with mock.patch.object(delivery.plan_cards, "main", side_effect=fake_merge), \
                    mock.patch.object(delivery.check_cards, "check", side_effect=fake_check):
                delivery.merge(args, root, stage, old, root / "chunks.json")
            return captured["check_argv"]

    def test_missing_pages_plan_raises_without_flag(self):
        with self.assertRaises(ValueError) as cm:
            self._merge(False)
        self.assertIn("plan/pages.json", str(cm.exception))

    def test_missing_pages_plan_allowed_with_flag(self):
        argv = self._merge(True)
        self.assertIn("--allow-missing-page-shots", argv)


if __name__ == "__main__":
    unittest.main()
