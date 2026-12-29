# -*- coding: utf-8 -*-
"""v1.30.1 回归补丁测试：真实工程回归暴露的门禁/审计问题修复。

覆盖：
1. `check_cards` 页面解剖硬问题回报真实卡号 kid；`delivery.review()` 支持 kid / 1 基整数下标 / 页面名
   三种 problem 键映射，无法关联时 fail-closed 抛错（不再静默放行带病出包）。
2. `code_audit.extract_refs` 兼容 `{"path":..., "line_start":..., "line_end":...}` 引用形状。
3. `code_audit.dims_audit` code 维张数上限随总量缩放（大牌组不再与 12% 占比数学互斥）。
4. `check_cards.source_paths` 不再把 `app.json` 截断成 `app.js` 误报缺文件。
5. `check_cards` 新增 `html_unescaped_lt` 告警：卡面裸 `<变量` 会被 Anki 当标签吞字。
"""
import argparse
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import check_cards  # noqa: E402
import code_audit  # noqa: E402
import delivery  # noqa: E402


def _write(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        Path(path).write_text(data, encoding="utf-8")
    else:
        Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class ReviewProblemMappingTests(unittest.TestCase):
    def _card(self, kid, pid, **kw):
        c = {"kid": kid, "point_id": pid, "type": "qa", "deck": "测试牌组",
             "front": "问一？", "back": "<ol><li>要点一</li><li>要点二</li></ol>"}
        c.update(kw)
        return c

    def _run(self, tmp, cards, problems):
        root = Path(tmp) / "out"
        stage = root / "stage"
        _write(stage / "review" / "merge.json", {"pending": []})
        cfg = {"cards": cards, "deck": "测试牌组", "deck_id": 1,
               "model": {"id": 2, "fields": ["正面", "背面"]},
               "cloze_model": {"id": 3, "fields": ["Text", "Extra"]}}
        args = argparse.Namespace(decisions=str(root / "review" / "decisions.json"), profile=None)
        return delivery.review(args, root, stage, {"cards": []}, {}, cfg,
                               {"problems": problems, "warnings": []}, {})

    def test_int_index_kid_and_page_problems_map_to_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            cards = [self._card("K-0001", "p1"),
                     self._card("K-0002", "p2", page="home"),
                     self._card("K-0003", "p3")]
            problems = [
                {"code": "page_aspect_invalid", "card": 1, "msg": "page_aspect 非法"},
                {"code": "page_analysis_uncovered", "card": "home", "msg": "缺 interaction"},
                {"code": "judge_no_answer", "card": "K-0003", "msg": "缺答案"},
            ]
            approved, _rev, tasks, pending, _changes = self._run(tmp, cards, problems)
            self.assertEqual(approved, {})
            self.assertEqual(tasks, [])
            by_pid = {p["point_id"]: p["reason"] for p in pending}
            self.assertEqual(set(by_pid), {"p1", "p2", "p3"})
            self.assertIn("page_aspect 非法", by_pid["p1"])
            self.assertIn("缺 interaction", by_pid["p2"])
            self.assertIn("缺答案", by_pid["p3"])

    def test_unmapped_problem_is_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            cards = [self._card("K-0001", "p1")]
            problems = [{"code": "page_analysis_uncovered", "card": "ghost-page", "msg": "无卡覆盖"}]
            with self.assertRaises(ValueError) as ctx:
                self._run(tmp, cards, problems)
            self.assertIn("ghost-page", str(ctx.exception))
            self.assertIn("page_analysis_uncovered", str(ctx.exception))


class PageCheckKidTests(unittest.TestCase):
    def test_page_aspect_problem_reports_real_kid(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "plan" / "pages.json"
            _write(plan, {"pages": [{"name": "a", "selected": True, "analysis_depth": "overview"}]})
            args = SimpleNamespace(pages_plan=str(plan), page_analysis=None,
                                   require_page_analysis=True, allow_missing_page_analysis=False)
            problems = []

            def bad(code, loc, msg):
                problems.append((code, loc, msg))

            check_cards.check_page_analysis(
                [{"kid": "K-0007", "type": "qa", "page": "a", "page_aspect": "bogus"}],
                str(Path(tmp) / "gen"), args, bad, lambda *a: None)
            hits = [(code, loc) for code, loc, _m in problems if code == "page_aspect_invalid"]
            self.assertIn(("page_aspect_invalid", "K-0007"), hits)


class ExtractRefsShapeTests(unittest.TestCase):
    def test_path_with_line_start_and_line_end(self):
        refs = code_audit.extract_refs(
            {"refs": [{"path": "pages/a/index.js", "line_start": 3, "line_end": 5}]})
        self.assertIn(("pages/a/index.js", 3, 5), refs)

    def test_file_with_start_and_end_still_works(self):
        refs = code_audit.extract_refs(
            {"refs": [{"file": "pages/a/index.js", "start": 7, "end": 9}]})
        self.assertIn(("pages/a/index.js", 7, 9), refs)


class CodeDimThresholdTests(unittest.TestCase):
    def _dims(self, total, code_n):
        cards = [{"type": "code", "dim": "code", "front": "x", "back": "y"} for _ in range(code_n)]
        cards += [{"type": "qa", "front": "x", "back": "y"} for _ in range(total - code_n)]
        with tempfile.TemporaryDirectory() as tmp:
            dims, q = code_audit.dims_audit(
                cards,
                {"data_model": {"storage_kind": "local", "storage_keys": ["k"]}, "api_inventory": {}},
                tmp, [], {},
                {"checks": [], "by_origin": {"page_live": 0, "page_mock": 0},
                 "page_cards": 0, "frontend_candidates": 0}, [])
        return dims["code"], q

    def test_large_deck_allows_scaled_code_count(self):
        # 110 张牌组：14 张代码卡（12.7%）可达标，不再被 12 张硬上限卡死
        dim, q = self._dims(110, 14)
        self.assertEqual(dim["status"], "pass", dim["reason"])
        self.assertEqual(q["code_cards"], 14)
        # 10 张（9.1%）仍低于 12% 占比目标 → warn
        dim2, _q = self._dims(110, 10)
        self.assertEqual(dim2["status"], "warn")

    def test_small_deck_keeps_original_8_to_12_window(self):
        dim, _q = self._dims(50, 8)
        self.assertEqual(dim["status"], "pass", dim["reason"])
        dim_hi, _q = self._dims(50, 13)
        self.assertEqual(dim_hi["status"], "warn")


class SourcePathJsonTests(unittest.TestCase):
    def test_json_files_not_truncated_to_js(self):
        paths = check_cards.source_paths("app.json:630-640；package.json；pages/a/index.js:12")
        self.assertIn("app.json", paths)
        self.assertIn("package.json", paths)
        self.assertNotIn("app.js", paths)
        self.assertNotIn("package.js", paths)
        self.assertIn("pages/a/index.js", paths)


class HtmlUnescapedLtWarningTests(unittest.TestCase):
    def _run(self, back):
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "repo")
            os.makedirs(os.path.join(root, "src"), exist_ok=True)
            with open(os.path.join(root, "src", "a.js"), "w", encoding="utf-8") as f:
                f.write("\n".join("line %d" % i for i in range(1, 21)) + "\n")
            cards = {"deck": "测试::告警", "generated_at": "2026-12-29 09:00",
                     "model": {"fields": ["正面", "背面"]},
                     "cloze_model": {"fields": ["Text", "Extra"]},
                     "cards": [{"kid": "K-0001", "point_id": "p1", "type": "qa",
                                "category": "分类", "source": "src/a.js:1", "refs": [],
                                "generated_at": "2026-12-29 09:00",
                                "front": "这段渲染条件是什么？", "back": back}]}
            path = os.path.join(td, "cards.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cards, f, ensure_ascii=False)
            return check_cards.check(["--cards", path, "--allow-no-topic-image"])
    def test_raw_lt_in_back_is_warned(self):
        r = self._run('<ol><li>仅当 wx:if="{{index<listsData.length-1}}" 时渲染</li><li>要点二</li></ol>')
        self.assertIn("html_unescaped_lt", [w["code"] for w in r["warnings"]])

    def test_normal_html_tags_do_not_warn(self):
        r = self._run('<ol><li>条件 <code>index &lt; n</code> 时渲染</li><li>要点二</li></ol>')
        self.assertNotIn("html_unescaped_lt", [w["code"] for w in r["warnings"]])


if __name__ == "__main__":
    unittest.main()