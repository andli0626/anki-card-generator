# -*- coding: utf-8 -*-
"""check_cards 多文件 source 行号校验回归：不同文件各自匹配自己的 file:line，不串用首个引用。"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import check_cards  # noqa: E402


class TestCheckSourceLines(unittest.TestCase):
    def _run(self, source, refs, files):
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "repo")
            os.makedirs(os.path.join(root, "src"), exist_ok=True)
            for rel, n in files.items():
                with open(os.path.join(root, rel), "w", encoding="utf-8") as f:
                    f.write("\n".join("line %d" % i for i in range(1, n + 1)) + "\n")
            cards = {"deck": "测试::行号", "generated_at": "2026-12-28 18:00",
                     "model": {"fields": ["正面", "背面"]},
                     "cloze_model": {"fields": ["Text", "Extra"]},
                     "cards": [{"kid": "K-0001", "point_id": "p1", "type": "qa",
                                "category": "分类", "source": source, "refs": refs,
                                "generated_at": "2026-12-28 18:00",
                                "front": "这段逻辑做什么？",
                                "back": "<ol><li>要点一</li><li>要点二</li></ol>"}]}
            path = os.path.join(td, "cards.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cards, f, ensure_ascii=False)
            return check_cards.check(["--cards", path, "--allow-no-topic-image",
                                      "--code-root", root])

    def test_multi_file_source_uses_each_files_own_range(self):
        r = self._run(
            "src/a.js:50；src/b.js:2",
            [{"path": "src/a.js", "line_start": 45, "line_end": 55},
             {"path": "src/b.js", "line_start": 1, "line_end": 3}],
            {"src/a.js": 100, "src/b.js": 5})
        codes = [w["code"] for w in r["warnings"]]
        self.assertNotIn("code_line_out_of_range", codes)

    def test_true_out_of_range_still_warns(self):
        r = self._run(
            "src/a.js:50；src/b.js:20",
            [{"path": "src/a.js", "line_start": 45, "line_end": 55},
             {"path": "src/b.js", "line_start": 1, "line_end": 3}],
            {"src/a.js": 100, "src/b.js": 5})
        warns = [w for w in r["warnings"] if w["code"] == "code_line_out_of_range"]
        self.assertEqual(len(warns), 1)
        self.assertIn("src/b.js", warns[0]["msg"])


class TestStagedCodeShotReport(unittest.TestCase):
    def test_media_base_finds_report_when_cards_are_staged(self):
        import argparse
        with tempfile.TemporaryDirectory() as td:
            media = os.path.join(td, "gen")
            os.makedirs(os.path.join(media, "figs", "code"), exist_ok=True)
            rp = os.path.join(media, "figs", "code", "_report.json")
            with open(rp, "w", encoding="utf-8") as f:
                f.write("{}")
            cards_dir = os.path.join(td, "stage", "gen")
            os.makedirs(cards_dir, exist_ok=True)
            args = argparse.Namespace(code_shots_report=None)
            cards = [{"image_origin": "code_shot", "image": "figs/code/a.png"}]
            self.assertEqual(
                check_cards._find_code_shot_report(cards, cards_dir, args, media_base=media), rp)


if __name__ == "__main__":
    unittest.main()
