#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 配图风格动态匹配 / 无匹配自动设计 回归测试。

覆盖：
  - 默认风格为 auto（不再固定 cankao）
  - 步骤 / 避坑 / 架构 / 规范清单 / 数据关系等内容分别命中对应版式
  - 内置风格都不匹配的虚构主题 → 自动设计专属风格，落 style_custom.json，提示词不含固定 cankao 装饰
  - 显式 --style / --style-file 锁定风格，不参与动态匹配
  - topic 公网三步 spec 写入 style_selection / style_variant / style_source / style_reason
  - render --provider ai-local 按单卡内容动态解析风格并记录到 manifest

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
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import card_illustration as ci  # noqa: E402


PROFILES = {
    "steps": {
        "topic": "新人搭建本地环境六步教程", "type_mix": "问答 6",
        "categories": ["步骤"], "concepts": ["安装流程"],
        "sections": ["准备", "安装", "启动", "验证"],
        "branches": ["步骤", "教程", "安装", "启动"], "card_labels": ["第一步准备", "第二步安装"],
    },
    "pitfalls": {
        "topic": "六个踩坑与排障案例", "type_mix": "问答 6",
        "categories": ["常见坑", "风险"], "concepts": ["排障方法"],
        "sections": ["坑一", "坑二", "坑三"],
        "branches": ["踩坑", "风险", "故障", "避坑"], "card_labels": ["常见错误一", "避坑建议"],
    },
    "layers": {
        "topic": "系统分层架构与调用链剖析", "type_mix": "问答 6",
        "categories": ["架构", "源码"], "concepts": ["分层架构"],
        "sections": ["接入层", "服务层", "数据层"],
        "branches": ["架构", "接口", "模块", "调用链"], "card_labels": ["系统架构", "服务模块"],
    },
    "checklist": {
        "topic": "项目经理规范·需求阶段精读", "type_mix": "问答 6",
        "categories": ["需求调研规范", "评审指南", "交互设计项目管理规范"],
        "concepts": ["需求评审", "调研流程"],
        "sections": ["需求调研规范", "评审指南", "交互设计项目管理规范"],
        "branches": ["规范", "评审", "需求"], "card_labels": ["需求评审的要点", "调研规范要求"],
    },
    "relations": {
        "topic": "核心数据模型与实体关系", "type_mix": "问答 6",
        "categories": ["数据模型", "主键外键"], "concepts": ["实体关系"],
        "sections": ["用户表", "订单表", "商品表"],
        "branches": ["实体", "字段", "主键", "关系"], "card_labels": ["用户实体", "订单关系"],
    },
    "ocean": {
        "topic": "海底火山生态观察日记", "type_mix": "问答 6",
        "categories": ["深海生物", "热液喷口"], "concepts": ["化能合成"],
        "sections": ["管虫", "盲虾", "端足类"],
        "branches": ["管虫", "盲虾", "端足类"], "card_labels": ["管虫的生存方式", "盲虾的分布"],
    },
}


class StyleResolveTests(unittest.TestCase):
    def test_default_style_is_auto(self):
        self.assertEqual(ci.DEFAULT_STYLE, "auto")

    def test_content_profiles_match_expected_variants(self):
        expected = {
            "steps": "cankao:steps", "pitfalls": "cankao:pitfalls",
            "layers": "cankao:layers", "checklist": "cankao:checklist",
            "relations": "cankao:relations",
        }
        for name, want in expected.items():
            st, sel = ci.resolve_style("auto", PROFILES[name])
            self.assertEqual(sel["style"], want, msg="%s -> %s" % (name, sel))
            self.assertEqual(sel["source"], "variant")
            self.assertTrue(sel["reference_examples"], msg=name)
            self.assertTrue(st.get("topic_template"))

    def test_unmatched_topic_designs_custom_style(self):
        with tempfile.TemporaryDirectory() as td:
            st, sel = ci.resolve_style("auto", PROFILES["ocean"], out_dir=td)
            self.assertEqual(sel["source"], "designed")
            self.assertTrue(sel["style"].startswith("custom-"))
            self.assertEqual(st.get("design_basis", {}).get("domain"), "general")
            self.assertEqual(st.get("design_basis", {}).get("layout"), "核心概念图")
            p = Path(td) / "style_custom.json"
            self.assertTrue(p.is_file())
            saved = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(saved["id"], sel["style"])
            self.assertEqual(saved["design_basis"]["domain"], "general")
            prompt = ci.build_topic_prompt(PROFILES["ocean"], 1200, 896, style=st)
            self.assertIn("海底火山生态观察日记", prompt)
            for fixed in ("水彩绿叶", "飞鸟", "城市天际线"):
                self.assertNotIn(fixed, prompt)
            # 不同专题重新设计，不串用上一套自定义风格
            st2, sel2 = ci.resolve_style("auto", {
                "topic": "中世纪手抄本颜料考", "concepts": ["青金石", "朱砂"],
                "sections": ["蓝", "红", "金"], "branches": ["颜料", "手抄本"],
                "card_labels": ["青金石来源", "朱砂调配"],
            }, out_dir=td)
            self.assertEqual(sel2["source"], "designed")
            self.assertNotEqual(sel2["style"], sel["style"])

    def test_theme_packs_cover_gov_tech_humanities_safety_minimal(self):
        cases = {
            "gov": {"topic": "政务服务大厅帮办代办全流程", "categories": ["取号受理", "帮办代办", "审批流转"],
                    "concepts": ["一窗受理", "并联审批", "容缺受理"], "sections": ["取号", "受理", "审批"]},
            "tech": {"topic": "Spring Boot 服务调用链剖析", "categories": ["Controller", "Service", "网关"],
                     "concepts": ["接口", "分层", "调用链", "依赖注入"], "sections": ["接入层", "服务层"]},
            "humanities": {"topic": "唐代科举制度与进士科", "categories": ["历史背景", "考试流程"],
                           "concepts": ["进士科", "明经科", "乡贡"], "sections": ["沿革", "流程", "影响"]},
            "safety": {"topic": "权限越权与注入漏洞攻防", "categories": ["越权", "注入", "防护"],
                       "concepts": ["CSRF", "XSS", "国密SM2"], "sections": ["漏洞", "防护", "审计"]},
            "minimal": {"topic": "主动回忆与间隔复习方法论", "categories": ["原理", "方法"],
                        "concepts": ["元认知", "刻意练习"], "sections": ["原理", "方法", "实践"]},
        }
        for want, prof in cases.items():
            st, sel = ci.resolve_style("auto", prof)
            self.assertEqual(sel["style"], want, msg="%s -> %s" % (want, sel))
            self.assertEqual(sel["source"], "builtin")
            poster = st.get("poster")
            self.assertIsInstance(poster, dict, msg=want)
            self.assertEqual(poster["template"], {
                "gov": "gov-paper", "tech": "tech-grid", "humanities": "humanities-ink",
                "safety": "safety-hex", "minimal": "minimal-mono"}[want])
        # 唐代科举不再被通用词「制度」误判成政务/机构类
        st_t, sel_t = ci.resolve_style("auto", cases["humanities"])
        self.assertEqual(sel_t.get("domain"), "humanities")
        # 安全类默认深色警示皮肤
        _, sel_s = ci.resolve_style("auto", cases["safety"])
        self.assertEqual(ci.choose_poster_layout(ci.load_style(sel_s["style"]), cases["safety"]), "alert")
        # 结构信号驱动版式：调用链 → 分层；踩坑 → 警示；外键关系 → 中心辐射
        self.assertEqual(ci.choose_poster_layout(ci.load_style("tech"), cases["tech"]), "layers")
        st_p, sel_p = ci.resolve_style("auto", PROFILES["pitfalls"])
        self.assertEqual(sel_p["style"], "cankao:pitfalls")
        self.assertEqual(ci.choose_poster_layout(st_p, PROFILES["pitfalls"]), "alert")
        st_r, sel_r = ci.resolve_style("auto", PROFILES["relations"])
        self.assertEqual(sel_r["style"], "cankao:relations")
        self.assertEqual(ci.choose_poster_layout(st_r, PROFILES["relations"]), "hub")

    def test_explicit_style_is_locked(self):
        st, sel = ci.resolve_style("cankao:pitfalls", PROFILES["ocean"])
        self.assertEqual(sel["mode"], "explicit")
        self.assertEqual(sel["style"], "cankao:pitfalls")
        self.assertEqual(sel["variant"], "pitfalls")
        self.assertIn("显式指定", sel["reason"])
        self.assertIn("踩坑", st.get("_variant", {}).get("keywords", []))
        self.assertEqual(st.get("_style_key"), "cankao:pitfalls")

        st2, sel2 = ci.resolve_style("paper", PROFILES["ocean"])
        self.assertEqual(sel2["source"], "explicit")
        self.assertEqual(sel2["style"], "paper")

    def test_style_file_is_locked_and_used(self):
        with tempfile.TemporaryDirectory() as td:
            sf = Path(td) / "my_style.json"
            sf.write_text(json.dumps({
                "id": "ocean-lab", "name": "海洋实验室",
                "topic_template": "实验手账信息图，标题「{topic}」，板块{labels}，{constraints}",
                "card_template": "单卡实验手账，标题「{title}」，{labels}，{constraints}",
                "constraints": ["只写短词"],
            }, ensure_ascii=False), encoding="utf-8")
            st, sel = ci.resolve_style("auto", PROFILES["ocean"], style_file=str(sf))
            self.assertEqual(sel["source"], "style_file")
            self.assertEqual(sel["style"], "ocean-lab")
            prompt = ci.build_topic_prompt(PROFILES["ocean"], 1200, 896, style=st)
            self.assertIn("实验手账信息图", prompt)
            self.assertNotIn("cankao", sel["reason"])


class StyleCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "out"
        (self.root / "plan" / "atoms").mkdir(parents=True)
        self.atoms = self.root / "plan" / "atoms" / "part-01.json"
        self.atoms.write_text(json.dumps({"atoms": [
            {"point_id": "p1", "chunk_id": "DOC-0001", "type": "qa", "category": "深海生物",
             "concept": "管虫", "front": "管虫的生存方式是什么？", "back": "化能合成"},
            {"point_id": "p2", "chunk_id": "DOC-0002", "type": "qa", "category": "热液喷口",
             "concept": "盲虾", "front": "盲虾分布在哪些区域？", "back": "热液喷口附近"},
        ]}, ensure_ascii=False), encoding="utf-8")

    def _run(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            ci.main(list(argv))
        return out.getvalue()

    def test_topic_spec_records_style_selection_for_designed_style(self):
        res = json.loads(self._run(
            "topic", "--atoms", str(self.atoms), "--topic", "海底火山生态观察日记",
            "--provider", "ai", "--ai-backend", "online"))
        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        sel = spec["style_selection"]
        self.assertEqual(sel["source"], "designed")
        self.assertTrue(spec["style"].startswith("custom-"))
        self.assertEqual(spec["style_source"], "designed")
        self.assertIn("低于阈值", spec["style_reason"])
        self.assertTrue((Path(spec["out_dir"]) / "style_custom.json").is_file())
        self.assertEqual(spec["items"][0]["style_selection"]["style"], spec["style"])
        prompt = spec["items"][0]["prompt"]
        for fixed in ("水彩绿叶", "飞鸟", "城市天际线"):
            self.assertNotIn(fixed, prompt)
        md = (Path(spec["out_dir"]) / "topic-prompt.md").read_text(encoding="utf-8")
        self.assertIn("来源 designed", md)
        self.assertIn(sel["style"], md)

    def test_topic_spec_records_matched_variant(self):
        p = self.root / "plan" / "atoms" / "part-01.json"
        p.write_text(json.dumps({"atoms": [
            {"point_id": "p1", "chunk_id": "DOC-0001", "type": "qa", "category": "踩坑",
             "front": "常见踩坑有哪些？", "back": "错误一"},
            {"point_id": "p2", "chunk_id": "DOC-0002", "type": "qa", "category": "风险",
             "front": "排障与避坑怎么做？", "back": "避开陷阱"},
        ]}, ensure_ascii=False), encoding="utf-8")
        res = json.loads(self._run(
            "topic", "--atoms", str(p), "--topic", "六个踩坑与排障案例",
            "--provider", "ai", "--ai-backend", "online"))
        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec["style"], "cankao:pitfalls")
        self.assertEqual(spec["style_variant"], "pitfalls")
        self.assertEqual(spec["style_source"], "variant")
        self.assertIn("命中内置版式", spec["style_reason"])
        self.assertIn("踩坑", spec["items"][0]["prompt"])
        self.assertIn("示例5", " ".join(spec.get("style_examples") or []))

    def test_render_ai_local_resolves_style_per_card(self):
        from PIL import Image

        def fake_probe():
            return {"available": True, "reasons": []}

        def fake_generate(prompt, out_path, w, h, **kw):
            Image.new("RGB", (60, 60), (240, 235, 220)).save(out_path, "PNG")
            return {"status": "success", "generator": "fake-local", "seed": 1,
                    "elapsed_s": 0.1, "model": "fake-model"}

        with mock.patch.object(ci.local_ai, "probe", side_effect=fake_probe), \
                mock.patch.object(ci.local_ai, "generate", side_effect=fake_generate):
            res = json.loads(self._run(
                "render", "--atoms", str(self.atoms), "--provider", "ai-local"))
        self.assertEqual(res["generated"], 2)
        manifest = json.loads(Path(res["manifest"]).read_text(encoding="utf-8"))
        rows = manifest["images"]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertTrue(row["style_selection"])
            self.assertIn(row["style_source"], ("variant", "builtin", "designed"))
            self.assertTrue(row["style_reason"])
        self.assertTrue(any((self.root / "figs" / "illustrations").glob("style_custom-*.json")) or
                        all(r["style_source"] != "designed" for r in rows))


class ContentDrivenFormatTests(unittest.TestCase):
    """AI 出图不固定图片形式/模板：默认由 AI 按内容判断，显式锁定与 --format-brief/--aspect 可控。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "out"
        (self.root / "plan" / "atoms").mkdir(parents=True)
        self.atoms = self.root / "plan" / "atoms" / "part-01.json"
        self.atoms.write_text(json.dumps({"atoms": [
            {"point_id": "p1", "chunk_id": "DOC-0001", "type": "qa", "category": "热液喷口",
             "concept": "管虫共生", "front": "管虫如何获得能量？", "back": "SECRET_化能合成细菌"},
            {"point_id": "p2", "chunk_id": "DOC-0002", "type": "qa", "category": "生态系统",
             "concept": "盲虾分布", "front": "盲虾分布在哪里？", "back": "SECRET_热液喷口旁"},
        ]}, ensure_ascii=False), encoding="utf-8")

    def _run(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            ci.main(list(argv))
        return out.getvalue()

    def test_default_auto_prompt_is_open_form_and_spoiler_free(self):
        prompt = ci.build_topic_prompt(PROFILES["steps"], 1200, 900, style=None)
        self.assertIn("【图片形式由你判断】", prompt)
        self.assertIn("【构图与风格由你判断】", prompt)
        self.assertIn("由你根据所选图片形式", prompt)
        for fixed in ("顶部居中是大号", "底部居中并排", "扁平化商务信息图海报，横版"):
            self.assertNotIn(fixed, prompt)
        # 单卡默认自由形式且不剧透
        card = {"type": "qa", "category": "热液喷口", "concept": "管虫共生",
                "front": "管虫如何获得能量？", "back": "SECRET_化能合成细菌"}
        view = ci.card_view(card)
        cp = ci.build_card_prompt(view, [{"value": "共生", "tag": ""}], 1200, 900, style="auto")
        self.assertIn("【图片形式由你判断】", cp)
        self.assertIn("显示在正面", cp)
        self.assertNotIn("SECRET_化能合成细菌", cp)

    def test_explicit_style_locks_template_and_format_policy_ai_overrides(self):
        st_explicit, _ = ci.resolve_style("cankao:steps", PROFILES["steps"])
        p_tpl = ci.build_topic_prompt(PROFILES["steps"], 1200, 900, style=st_explicit)
        self.assertIn("顶部居中是大号", p_tpl)
        # 显式风格包但加 format_policy=ai：风格只作软参考，版式交给 AI
        p_ai = ci.build_topic_prompt(PROFILES["steps"], 1200, 900, style=st_explicit, format_policy="ai")
        self.assertIn("【图片形式由你判断】", p_ai)
        self.assertNotIn("顶部居中是大号", p_ai)

    def test_online_spec_defaults_to_ai_format_policy(self):
        res = json.loads(self._run(
            "topic", "--atoms", str(self.atoms), "--provider", "ai", "--ai-backend", "online"))
        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec["format_policy"], "ai")
        self.assertIn("【图片形式由你判断】", spec["items"][0]["prompt"])
        for secret in ("SECRET_", "化能合成细菌", "热液喷口旁"):
            self.assertNotIn(secret, spec["items"][0]["prompt"])

    def test_format_brief_drives_direction_and_aspect_size(self):
        captured = {}

        def fake_generate(prompt, out_path, w, h, **kw):
            from PIL import Image
            Image.new("RGB", (w, h), (240, 235, 220)).save(out_path, "PNG")
            captured["w"], captured["h"], captured["prompt"] = w, h, prompt
            return {"status": "success", "generator": "fake-local", "seed": 1,
                    "elapsed_s": 0.1, "model": "fake-model"}

        brief = {"form": "纵剖面场景示意图", "composition": "自下而上分层展示海水到地壳热液通道",
                 "palette": "深海蓝与岩浆橙对比", "aspect": "3:4", "extra": "不出现人物"}
        bf_path = self.tmp / "brief.json"
        bf_path.write_text(json.dumps(brief, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(ci.local_ai, "probe", return_value={"available": True, "reasons": []}), \
                mock.patch.object(ci.local_ai, "generate", side_effect=fake_generate):
            res = json.loads(self._run(
                "topic", "--atoms", str(self.atoms), "--provider", "ai", "--ai-backend", "local",
                "--format-brief", str(bf_path), "--force"))
        self.assertEqual((captured["w"], captured["h"]), (960, 1280))
        prompt = captured["prompt"]
        self.assertIn("纵剖面场景示意图", prompt)
        self.assertIn("自下而上分层展示海水到地壳热液通道", prompt)
        self.assertIn("深海蓝与岩浆橙对比", prompt)
        self.assertIn("3:4", prompt)
        self.assertNotIn("【图片形式由你判断】", prompt)
        self.assertEqual(res["width"], 960)
        self.assertEqual(res["height"], 1280)
        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec["size"], {"width": 960, "height": 1280})
        self.assertEqual(spec["format_brief"]["aspect"], "3:4")

    def test_aspect_option_sets_card_render_size_and_square_ratio(self):
        captured = []

        def fake_generate(prompt, out_path, w, h, **kw):
            from PIL import Image
            Image.new("RGB", (40, 40), (240, 235, 220)).save(out_path, "PNG")
            captured.append((w, h, prompt))
            return {"status": "success", "generator": "fake-local", "seed": 2,
                    "elapsed_s": 0.1, "model": "fake-model"}

        with mock.patch.object(ci.local_ai, "probe", return_value={"available": True, "reasons": []}), \
                mock.patch.object(ci.local_ai, "generate", side_effect=fake_generate):
            self._run("render", "--atoms", str(self.atoms), "--provider", "ai-local", "--aspect", "1:1")
        self.assertEqual(len(captured), 2)
        for w, h, prompt in captured:
            self.assertEqual((w, h), (1024, 1024))
            self.assertIn("1:1", prompt)
            self.assertIn("【图片形式由你判断】", prompt)

    def test_invalid_aspect_and_brief_rejected(self):
        with self.assertRaises(SystemExit):
            ci.load_format_brief("{not-json")
        with self.assertRaises(SystemExit):
            ci.normalize_aspect("wide")


if __name__ == "__main__":
    unittest.main()