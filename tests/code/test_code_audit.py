#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""code_audit 回归：七维覆盖、证据抽样、反幻觉脱敏、分类型硬项、计划卡字段透传。"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import code_audit  # noqa: E402
import plan_cards  # noqa: E402


def write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


class AuditFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="audit_test_")
        self.repo = os.path.join(self.tmp, "repo")
        self.theme = os.path.join(self.tmp, "theme")
        write(os.path.join(self.repo, "app.json"), json.dumps({
            "pages": ["pages/index/index", "pages/detail/detail"],
            "subPackages": [{"root": "sub", "pages": ["pkg/a"]}],
            "tabBar": {"list": [{"text": "首页"}]},
        }, ensure_ascii=False))
        write(os.path.join(self.repo, "pages/index/index.js"),
              "const request = require('../request/index.js');\n"
              "function login() {\n"
              "  return request({url: '/api/login', method: 'POST'});\n"
              "}\n"
              "function check(phone) { return /^1\\d{10}$/.test(phone); }\n"
              "module.exports = {login, check};\n")
        write(os.path.join(self.repo, "request/index.js"),
              "function request(opt) { return new Promise((resolve, reject) => {\n"
              "  wx.request(Object.assign({}, opt, {success: r => r.statusCode === 200 ? resolve(r.data) : reject(r)}));\n"
              "});}\nmodule.exports = request;\n")
        write(os.path.join(self.repo, "utils/config.js"),
              "export const isAutoProxy = true;\n"
              "export const isDebugPanel = 1;\n")
        self.make_theme()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_theme(self):
        cards = []

        def add(front, back="", **kw):
            c = {"type": "qa", "front": front, "back": back,
                 "point_id": "p%d" % len(cards)}
            c.update(kw)
            cards.append(c)

        ref = "pages/index/index.js:2"
        for i in range(8):
            add("代码卡%d" % i, "<ul><li>pages/index/index.js:2-4</li></ul>",
                type="code", code_ref="pages/index/index.js:2-4",
                code="return request({url: '/api/login'});", dim="code")
        for i in range(6):
            cat = ["language", "framework", "build"][i % 3]
            add("语法卡%d" % i, "<ul><li>pages/index/index.js:2</li></ul>",
                dim="syntax", lang="JavaScript", syntax_concept="概念%d" % i,
                syntax_category=cat)
        add("页面首页", "<ul><li>pages/index/index.js:1</li></ul>",
            image="a.png", image_origin="page_live", image_caption="页面实拍：首页",
            dim="function")
        add("架构分层", "<ul><li>pages/index/index.js:1</li></ul>", dim="architecture")
        add("本地存储", "wx.setStorageSync 存 token（仅位置）；pages/index/index.js:1", dim="data")
        add("请求接口", "POST /api/login；pages/index/index.js:3", dim="api")
        add("登录校验", "手机号正则校验；pages/index/index.js:5", dim="logic")
        for i in range(31):
            add("知识点%d" % i, "<ul><li>pages/index/index.js:2</li></ul>")
        self.assertEqual(len(cards), 50)
        write(os.path.join(self.theme, "gen", "cards.json"),
              json.dumps({"cards": cards}, ensure_ascii=False, indent=2))
        write(os.path.join(self.theme, "plan", "pages.json"), json.dumps({
            "pages": [
                {"name": "首页", "selected": True, "capture_kind": "page_live",
                 "sources": [{"file": "pages/index/index.js", "lines": "1-4"}]},
                {"name": "详情页", "selected": True, "capture_kind": "page_mock",
                 "sources": [{"file": "pages/index/index.js", "lines": "2-4"}]},
                {"name": "分包页", "selected": True, "capture_kind": "page_mock",
                 "sources": [{"file": "request/index.js", "lines": "1-2"}]},
            ]
        }, ensure_ascii=False, indent=2))
        write(os.path.join(self.theme, "解读笔记", "00-scope.md"),
              "# 范围与边界\n单工程：repo 小程序\n")
        write(os.path.join(self.theme, "解读笔记", "01-功能.md"),
              "# 功能与接口\n- 请求封装：request/index.js\n"
              "- 环境开关：isAutoProxy、isDebugPanel\n"
              "- 分包与 TabBar 页面入口见 app.json\n"
              "- 接口：POST /api/login，L1 正则校验 / L2 接口收敛\n")


class GoodDeckTests(AuditFixture):
    def test_seven_dims_evidence_and_scores(self):
        rep = code_audit.audit(self.theme, self.repo, strict=True)
        self.assertEqual(rep["project_type"], "mini_program")
        self.assertEqual(rep["cards_total"], 50)
        self.assertGreaterEqual(rep["evidence"]["coverage"], 0.90)
        self.assertGreaterEqual(rep["evidence"]["accuracy"], 0.90)
        self.assertEqual(rep["type_checks"]["status"], "pass")
        for dim in code_audit.DIMS:
            self.assertIn(rep["dimensions"][dim]["status"], ("pass", "warn", "not_applicable"), dim)
        self.assertEqual(rep["dimensions"]["function"]["status"], "pass")
        self.assertEqual(rep["dimensions"]["architecture"]["status"], "pass")
        self.assertEqual(rep["dimensions"]["code"]["status"], "pass")
        self.assertEqual(rep["dimensions"]["syntax"]["status"], "pass")
        self.assertEqual(rep["dimensions"]["data"]["status"], "pass")
        self.assertEqual(rep["dimensions"]["api"]["status"], "pass")
        self.assertEqual(rep["dimensions"]["logic"]["status"], "pass")
        self.assertTrue(rep["boundary"]["ok"])
        self.assertEqual(len(rep["scores"]), 6)
        self.assertGreaterEqual(rep["scores_summary"]["overall"], 85)
        self.assertFalse(rep["overall"]["strict_would_fail"], rep["overall"]["all_issues"])
        self.assertEqual(rep["overall"]["status"], "pass")
        # JSON/MD 报告已写出
        self.assertTrue(os.path.isfile(os.path.join(self.theme, "review", "code-audit.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.theme, "review", "code-audit.md")))

    def test_plan_cards_passthrough_optional_fields(self):
        chunk = {"rel": "a.md", "heading": ["标题"], "text": "原文"}
        base = plan_cards.build_card({"front": "Q", "back": "A"}, chunk, "2026-12-28 10:00", "分类")
        for k in ("dim", "lang", "syntax_concept", "syntax_category", "evidence_tag",
                  "confidence", "figure_type"):
            self.assertNotIn(k, base)
        a = {"front": "Q", "back": "A", "dim": "syntax", "lang": "JavaScript",
             "syntax_concept": "闭包", "syntax_category": "language",
             "evidence_tag": "代码事实", "confidence": 0.9, "figure_type": "architecture"}
        card = plan_cards.build_card(a, chunk, "2026-12-28 10:00", "分类")
        self.assertEqual(card["dim"], "syntax")
        self.assertEqual(card["syntax_concept"], "闭包")
        self.assertEqual(card["syntax_category"], "language")
        self.assertEqual(card["evidence_tag"], "代码事实")
        self.assertEqual(card["confidence"], 0.9)
        self.assertEqual(card["figure_type"], "architecture")


class FailureDetectionTests(AuditFixture):
    def test_leak_missing_scope_and_strict_exit(self):
        p = os.path.join(self.theme, "gen", "cards.json")
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        d["cards"].append({"type": "qa", "front": "配置泄露",
                           "back": "const token = 'LEAK_TOKEN_987654';",
                           "point_id": "leak1"})
        Path(p).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.remove(os.path.join(self.theme, "解读笔记", "00-scope.md"))
        rep = code_audit.audit(self.theme, self.repo, strict=True)
        self.assertTrue(rep["anti_hallucination"]["sensitive_leaks"])
        self.assertFalse(rep["boundary"]["ok"])
        self.assertTrue(rep["overall"]["strict_would_fail"])
        issues = " ".join(rep["overall"]["blockers"])
        self.assertIn("敏感值泄露", issues)
        self.assertIn("缺边界", issues)
        raw = json.dumps(rep, ensure_ascii=False)
        self.assertNotIn("LEAK_TOKEN_987654", raw)  # 报告只记位置，不记原值
        rc = code_audit.main(["--out", self.theme, "--code-root", self.repo, "--strict"])
        self.assertEqual(rc, 2)

    def test_bad_line_ref_lowers_accuracy(self):
        p = os.path.join(self.theme, "gen", "cards.json")
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        d["cards"][0]["code_ref"] = "pages/index/index.js:999-1000"
        d["cards"][0]["back"] = "pages/index/index.js:999-1000"
        Path(p).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        rep = code_audit.audit(self.theme, self.repo, sample_size=50)
        ev = rep["evidence"]
        self.assertLess(ev["accuracy"], 1.0)
        self.assertTrue(any((not s["ok"]) and "行号越界" in s["reason"] for s in ev["sample"]))

    def test_static_replica_poses_as_live_and_ai_suggestion(self):
        p = os.path.join(self.theme, "gen", "cards.json")
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        d["cards"].append({"type": "qa", "front": "页面截图", "back": "页面实拍：真机运行截图",
                           "image": "b.png", "image_origin": "page_mock",
                           "image_caption": "页面实拍：详情页", "point_id": "mock1"})
        d["cards"].append({"type": "qa", "front": "优化", "back": "建议改为统一封装请求",
                           "point_id": "sugg1", "source": "pages/index/index.js:2"})
        Path(p).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        rep = code_audit.audit(self.theme, self.repo)
        self.assertTrue(rep["anti_hallucination"]["static_as_live"])
        self.assertTrue(rep["anti_hallucination"]["unmarked_ai_suggestions"])
        self.assertTrue(rep["overall"]["strict_would_fail"])

    def test_type_hard_item_android_commented_modules(self):
        profile = {
            "project_type": "android_gradle",
            "gradle": {"included": ["syzlworkarea", "trtc"],
                       "commented": [{"module": "updateplugin"}, {"module": "msc"}],
                       "dirs_not_included": ["updateplugin", "msc", "idcardcamera"]},
            "build_matrix": [{"kind": "summary",
                              "manifest_application": [{"name": "com.x.SyzlWorkAreaApplication"}],
                              "manifest_launchers": [{"name": "com.x.InitActivity"}]}],
            "api_inventory": {}, "routes": {}, "risk_flags": [],
        }
        pageinfo = {"checks": [], "by_origin": {"page_live": 0, "page_mock": 0}, "page_cards": 0}
        tc = code_audit.type_checks(profile, [], self.theme, self.repo, {}, [],
                                    pageinfo, "只写了 syzlworkarea 入口")
        ids = {c["id"]: c["status"] for c in tc["checks"]}
        self.assertEqual(ids.get("android_gradle_modules"), "fail")
        self.assertEqual(tc["status"], "fail")

    def test_delivery_review_brief_contains_code_audit_summary(self):
        import argparse
        import delivery
        rep = code_audit.audit(self.theme, self.repo)
        text = delivery.review_brief_md({"problems": [], "warnings": []}, [], [],
                                        {"added": [], "updated": [], "retained": []},
                                        {"covered": 1, "total": 1, "rate": 100}, code_audit=rep)
        self.assertIn("代码解读审计", text)
        self.assertIn("七维覆盖", text)
        self.assertIn("总分", text)
        # delivery._run_code_audit：传 code-root 写 stage/review；--no-code-audit 关闭
        stage = Path(self.theme) / "stage"
        (stage / "review").mkdir(parents=True, exist_ok=True)
        cards = json.loads((Path(self.theme) / "gen" / "cards.json").read_text(encoding="utf-8"))["cards"]
        args = argparse.Namespace(code_root=self.repo, code_map=None, no_code_audit=False)
        out = delivery._run_code_audit(args, Path(self.theme), stage, cards)
        self.assertNotIn("error", out)
        self.assertTrue((stage / "review" / "code-audit.json").is_file())
        self.assertTrue((stage / "review" / "code-audit.md").is_file())
        off = argparse.Namespace(code_root=self.repo, code_map=None, no_code_audit=True)
        self.assertIsNone(delivery._run_code_audit(off, Path(self.theme), stage, cards))


if __name__ == "__main__":
    unittest.main()