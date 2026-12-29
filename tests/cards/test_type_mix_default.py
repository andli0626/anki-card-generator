#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""默认题型配比回归：问答 80%，其余题型合计 20%（填空 12 / 判断 4 / 选择 4）。

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import plan_cards  # noqa: E402

EXPECTED = "qa:80,cloze:12,judge:4,mcq:4"
EXPECTED_MIX = {"qa": 80.0, "cloze": 12.0, "judge": 4.0, "mcq": 4.0}


class TestTypeMixDefault(unittest.TestCase):
    def test_constant_value(self):
        self.assertEqual(plan_cards.DEFAULT_TYPE_MIX, EXPECTED)

    def test_parse_mix_fallback_uses_default(self):
        self.assertEqual(plan_cards.parse_mix(None), EXPECTED_MIX)
        self.assertEqual(plan_cards.parse_mix(""), EXPECTED_MIX)
        # 显式传入仍然优先
        self.assertEqual(plan_cards.parse_mix("qa:70,cloze:30"),
                         {"qa": 70.0, "cloze": 30.0})

    def test_split_cli_default_mix(self):
        chunk = {"id": "DOC-0001", "rel": "a.md", "heading": ["第1章 概述"],
                 "text": "本系统采用分层架构，分为接入层、服务层与存储层。服务层负责业务编排，存储层负责持久化。" * 5,
                 "chars": 500, "kind": "text", "images": []}
        with tempfile.TemporaryDirectory() as td:
            chunks_path = os.path.join(td, "chunks.json")
            with open(chunks_path, "w", encoding="utf-8") as f:
                json.dump({"chunks": [chunk], "files": []}, f, ensure_ascii=False)
            out = os.path.join(td, "plan")
            with redirect_stdout(io.StringIO()):
                plan_cards.main(["split", "--chunks", chunks_path, "--out", out,
                                 "--topic", "默认配比测试"])
            with open(os.path.join(out, "part-01.json"), encoding="utf-8") as f:
                tmpl = json.load(f)
            self.assertEqual(tmpl.get("type_mix"), EXPECTED)
            with open(os.path.join(out, "part-01.md"), encoding="utf-8") as f:
                md = f.read()
            self.assertIn(EXPECTED, md)

    def test_merge_cli_default_mix(self):
        captured = {}

        def fake_merge(args):
            captured["type_mix"] = args.type_mix

        with mock.patch.object(plan_cards, "cmd_merge", fake_merge):
            plan_cards.main(["merge", "--chunks", "c.json", "--atoms", "a.json",
                             "--out", "o", "--deck", "d"])
        self.assertEqual(captured.get("type_mix"), EXPECTED)


if __name__ == "__main__":
    unittest.main()