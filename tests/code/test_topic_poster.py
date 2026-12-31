#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki-card-generator 专题总结图「排字合成」（image_origin=poster）回归测试。

覆盖：
  - topic_poster.overview_to_spec：板块→卡片（板块名 + 关键词）、图标不重复、单板块兜底、>7 板块截断、深色主题
  - topic_poster.build_html：标题/板块/关键词/胶囊原样出现在 HTML，带溢出检测脚本
  - topic 默认 auto：本机 Chrome 可用 → 排字合成 poster（0 积分、不探测/不调用本机模型，即使本机模型可用）；
    写回 atoms（image_origin=poster / image_scope=topic / 图注「专题图：」不带自绘）、spec.json、manifest；
    check_cards 通过且 typeset_images=1；二次运行 keep；旧 self 专题图自动升级；--theme dark 生效
  - --provider poster 无 Chrome → 退出 1（poster_unavailable）；spoiler 文案撞答案被拒；ai_policy=off 时 --bg ai 回退 css
  - 单卡 render --provider ai-local 提示词限字（≤3 个 ≤4 字短词 + 本机模型文字限制）
  - check_cards：poster 单卡告警、poster 图注标「自绘」告警
  - Chrome 可用时真渲染一张（CI 无 Chrome 自动跳过）

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import card_illustration as ci  # noqa: E402
import check_cards  # noqa: E402
import topic_poster as tp  # noqa: E402

AVAIL = {"available": True, "reasons": [], "generator": "qwen-image-2.1-turbo", "model": "turbo_int8"}


def _write_png(path, size=(1200, 900)):
    from PIL import Image
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (232, 238, 244)).save(str(path), "PNG")


def _atom(**over):
    a = {"point_id": "p1", "chunk_id": "DOC-0001", "type": "qa", "category": "业务语义",
         "concept": "Ontology", "front": "什么是业务语义？", "back": "<ul><li>对象与关系</li></ul>"}
    a.update(over)
    return a


def _card(kid, **kw):
    c = {"kid": kid, "point_id": "p" + kid[-1], "type": "qa", "category": "分类",
         "source": "a.md §1", "generated_at": "2026-12-28 10:00",
         "front": "问题%s？" % kid, "back": "<ul><li>一</li><li>二</li></ul>"}
    c.update(kw)
    return c


def _pack_poster(name):
    p = Path(SKILL) / "references" / "illustration-styles" / name / "style.json"
    return json.loads(p.read_text(encoding="utf-8")).get("poster")


def _overview():
    return {"title": "企业级 AI Agent 四块协同架构", "subtitle": "共 4 张 · 问答 3、填空 1",
            "sections": [{"label": "业务语义", "items": ["Ontology", "对象与关系"]},
                         {"label": "知识工程", "items": ["LLM Wiki", "RAG 互补"]},
                         {"label": "可靠执行", "items": ["Agent Harness", "长任务机制"]},
                         {"label": "现场交付", "items": ["FDE", "经验回流"]}]}


class PosterSpecTests(unittest.TestCase):
    def test_overview_to_spec_maps_sections_to_cards_and_distinct_icons(self):
        spec = tp.overview_to_spec(_overview(), 1200, 900)
        self.assertEqual(spec["template"], "ga-chengdu")
        self.assertEqual(spec["size"], [1200, 900])
        self.assertEqual(spec["theme"], "light")
        self.assertEqual(spec["title"], "企业级 AI Agent 四块协同架构")
        self.assertEqual(spec["subtitle"], tp.ANKI_SUBTITLE)
        self.assertEqual(spec["pills"], tp.ANKI_PILLS)
        cards = spec["cards"]
        self.assertEqual([c["title"] for c in cards], ["业务语义", "知识工程", "可靠执行", "现场交付"])
        self.assertEqual(cards[0]["desc"], "Ontology · 对象与关系")
        self.assertEqual(cards[1]["desc"], "LLM Wiki · RAG 互补")
        icons = [c["icon"] for c in cards]
        self.assertEqual(len(set(icons)), len(icons), icons)
        for ic in icons:
            self.assertIn(ic, tp.ICONS)

    def test_single_section_expands_items_and_dark_theme(self):
        ov = {"title": "单一板块兜底", "sections": [{"label": "核心", "items": ["要点一", "要点二", "要点三"]}]}
        spec = tp.overview_to_spec(ov, 1200, 900, theme="dark")
        self.assertEqual(spec["theme"], "dark")
        self.assertEqual([c["title"] for c in spec["cards"]], ["要点一", "要点二", "要点三"])
        self.assertEqual(spec["cards"][0]["desc"], "核心")
        self.assertEqual(spec["subtitle"], tp.ANKI_SUBTITLE)

    def test_no_sections_falls_back_to_title_only(self):
        spec = tp.overview_to_spec({"title": "空大纲专题", "sections": []}, 1200, 900)
        self.assertEqual(len(spec["cards"]), 1)
        self.assertEqual(spec["cards"][0]["title"], "空大纲专题")
        self.assertEqual(spec["subtitle"], "")
        self.assertEqual(spec["pills"], [])

    def test_caps_at_seven_cards(self):
        ov = {"title": "很多板块", "sections": [{"label": "板块%d" % i, "items": ["词%d" % i]} for i in range(9)]}
        spec = tp.overview_to_spec(ov, 1200, 900)
        self.assertEqual(len(spec["cards"]), 7)

    def test_build_html_renders_exact_text_and_fit_script(self):
        spec = tp.overview_to_spec(_overview(), 1200, 900)
        doc = tp.build_html(spec, {"kind": "css"})
        self.assertIn("企业级 AI Agent 四块协同架构", doc)
        self.assertIn("业务语义", doc)
        self.assertIn("Ontology · 对象与关系", doc)
        self.assertIn("一图看懂", doc)
        self.assertIn("data-overflow", doc)
        self.assertIn("data-fit-done", doc)
        self.assertNotIn("@@", doc.replace("var LINKS", ""))

    def test_icon_hints_pick_semantic_icons(self):
        cards = [{"title": "安全防护", "desc": "权限隔离 · 加密存储"},
                 {"title": "数据模型", "desc": "实体 · 字段"},
                 {"title": "部署上线", "desc": "发布 · 版本"}]
        icons = tp.guess_icons(cards)
        self.assertEqual(icons[0], "shield")
        self.assertEqual(icons[1], "db")
        self.assertEqual(icons[2], "rocket")


class ThemePackSkinTests(unittest.TestCase):
    def test_theme_packs_have_distinct_poster_contracts(self):
        packs = ["gov", "tech", "humanities", "safety", "minimal", "cankao", "paper"]
        contracts = {}
        for name in packs:
            p = _pack_poster(name)
            self.assertIsInstance(p, dict, msg=name)
            for key in ("template", "theme", "layout", "bg", "ink", "palette", "decor", "card", "badge", "pill"):
                self.assertIn(key, p, msg="%s 缺 poster.%s" % (name, key))
            contracts[name] = p
        templates = {contracts[n]["template"] for n in ("gov", "tech", "humanities", "safety", "minimal", "cankao", "paper")}
        self.assertEqual(len(templates), len(packs), templates)
        palettes = [tuple(contracts[n]["palette"] or []) for n in ("gov", "tech", "humanities", "safety", "minimal")]
        self.assertEqual(len(set(palettes)), len(palettes))
        decor_sets = [tuple(contracts[n]["decor"] or []) for n in ("gov", "tech", "humanities", "safety", "minimal")]
        self.assertEqual(len(set(decor_sets)), len(decor_sets))
        self.assertEqual(contracts["safety"]["theme"], "dark")
        self.assertEqual(contracts["safety"]["layout"], "alert")

    def test_overview_to_spec_with_pack_poster_uses_skin_and_layout(self):
        poster = _pack_poster("gov")
        spec = tp.overview_to_spec(_overview(), 1200, 900, poster=poster)
        self.assertEqual(spec["template"], "gov-paper")
        self.assertEqual(spec["theme"], "light")
        self.assertEqual(spec["title_font"], "serif")
        self.assertEqual(spec["layout"], "row")
        self.assertFalse(spec["skin"]["builtin"])
        self.assertEqual(spec["skin"]["accent"], "#B3261E")
        doc = tp.build_html(spec, {"kind": "css"})
        self.assertIn('class="poster skin ttl-serif"', doc)
        self.assertIn("--sk-ink:#4A1C17", doc)
        self.assertIn(".poster.skin{background:linear-gradient(180deg,#FFFDF8", doc)
        self.assertNotIn("@@", doc.replace("var LINKS", ""))
        # 深色安全包：默认 dark + alert 版式
        saf = tp.overview_to_spec(_overview(), 1200, 900, poster=_pack_poster("safety"))
        self.assertEqual(saf["theme"], "dark")
        self.assertEqual(saf["layout"], "alert")
        html_saf = tp.build_html(saf, {"kind": "css"})
        self.assertIn('class="poster dark skin ttl-sans"', html_saf)
        self.assertIn('class="alerts"', html_saf)

    def test_new_layouts_render_their_structures(self):
        poster = _pack_poster("tech")
        expect = {
            "steps": 'class="row steps"', "layers": 'class="layers"', "columns": 'class="cols"',
            "checklist": 'class="checks"', "alert": 'class="alerts"', "hub": 'class="hub"',
            "grid": 'class="grid"', "row": 'class="row"',
        }
        for layout, marker in expect.items():
            spec = tp.overview_to_spec(_overview(), 1200, 900, poster=poster, layout=layout)
            self.assertEqual(spec["layout"], layout, msg=layout)
            doc = tp.build_html(spec, {"kind": "css"})
            self.assertIn(marker, doc, msg=layout)
            self.assertNotIn("@@", doc.replace("var LINKS", ""), msg=layout)
        # 卡片数不够的版式自动兜底
        self.assertEqual(tp.fit_layout("hub", 2), "row")
        self.assertEqual(tp.fit_layout("steps", 7), "row")
        self.assertEqual(tp.fit_layout("steps", 9), "grid")
        self.assertEqual(tp.fit_layout("layers", 1), "row")

    def test_layout_signal_driven_by_style(self):
        prof = {"topic": "六个踩坑与排障案例", "categories": ["踩坑", "避坑"], "concepts": ["排障"]}
        self.assertEqual(tp.fit_layout("alert", 5), "alert")
        self.assertEqual(ci.choose_poster_layout(ci.load_style("tech"), prof), "alert")
        layer_prof = {"topic": "系统分层架构与调用链", "categories": ["架构"], "concepts": ["分层", "调用链"]}
        self.assertEqual(ci.choose_poster_layout(ci.load_style("tech"), layer_prof), "layers")
        plain = {"topic": "随堂小记", "categories": ["其他"], "concepts": ["备注"]}
        self.assertEqual(ci.choose_poster_layout(ci.load_style("gov"), plain), "row")
        self.assertEqual(ci.choose_poster_layout(ci.load_style("safety"), plain), "alert")

    def test_theme_override_and_custom_designed_poster_contract(self):
        gov = _pack_poster("gov")
        spec = tp.overview_to_spec(_overview(), 1200, 900, theme="dark", poster=gov)
        self.assertEqual(spec["theme"], "dark")
        self.assertEqual(spec["template"], "gov-paper")
        self.assertIn("#F4F8FF", spec["skin"]["ink"])
        cankao = _pack_poster("cankao")
        spec2 = tp.overview_to_spec(_overview(), 1200, 900, theme="dark", poster=cankao)
        self.assertEqual(spec2["theme"], "dark")
        self.assertEqual(spec2["skin"]["palette"][0], "#5FC8FF")
        # 无匹配主题 → 自动设计风格，poster 契约随领域/版式生成（不再是 GA成都固定皮肤）
        with tempfile.TemporaryDirectory() as td:
            st, sel = ci.resolve_style("auto", {
                "topic": "海底火山生态观察日记", "categories": ["深海生物", "热液喷口"],
                "concepts": ["化能合成"], "branches": ["管虫", "盲虾"], "card_labels": ["管虫"]}, out_dir=td)
            self.assertEqual(sel["source"], "designed")
            poster = st.get("poster")
            self.assertIsInstance(poster, dict)
            self.assertEqual(poster["template"], "custom")
            self.assertNotEqual(poster["decor"], ["skyline"])
            self.assertTrue(poster.get("bg_prompt"))
            spec3 = tp.overview_to_spec(_overview(), 1200, 900, poster=poster, layout="hub")
            self.assertEqual(spec3["template"], "custom")
            self.assertEqual(spec3["layout"], "hub")
            doc = tp.build_html(spec3, {"kind": "css"})
            ttl = "ttl-%s" % ("sans" if str(poster.get("title_font") or "sans") == "sans" else "serif")
            self.assertIn('class="poster skin %s"' % ttl, doc)
            self.assertIn('class="hub"', doc)
            self.assertNotIn("skyline", doc)
            self.assertNotIn("@@", doc.replace("var LINKS", ""))

    def test_ai_bg_prompt_follows_skin(self):
        gov = _pack_poster("gov")
        spec = tp.overview_to_spec(_overview(), 1200, 900, poster=gov)
        seen = {}

        def fake_gen(prompt, out_path, width=1200, height=900, seed=None, timeout=None,
                     model=None, keep_server=False, log=None, retries=1):
            seen["prompt"] = prompt
            _write_png(out_path, (1200, 900))
            return {"status": "success", "seed": 7}

        import local_image_backend as local_ai
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(local_ai, "generate", side_effect=fake_gen):
            r = tp.ensure_ai_bg(spec, td, lambda *a: None)
        self.assertIsNotNone(r)
        self.assertIn("政务", seen["prompt"])
        self.assertIn("回纹", seen["prompt"])
        self.assertIn("不要出现任何文字", seen["prompt"])

    def test_cankao_contract_rotates_skin_family_by_content(self):
        """cankao 系通用命中：皮肤随内容指纹轮换视觉家族；版式策略保留；命名风格包不受影响。"""
        cankao = _pack_poster("cankao")
        p1 = {"topic": "每周复盘笔记方法", "categories": ["方法"], "concepts": ["模板"],
              "sections": ["记录", "整理", "归档", "回顾"]}
        p2 = {"topic": "城市通勤路线规划", "categories": ["生活"], "concepts": ["换乘"],
              "sections": ["地铁", "公交", "骑行"]}
        out1 = ci.adapt_poster_contract({"style": "cankao:relations", "source": "variant"}, p1, cankao)
        out2 = ci.adapt_poster_contract({"style": "cankao:relations", "source": "variant"}, p2, cankao)
        out1b = ci.adapt_poster_contract({"style": "cankao:relations", "source": "variant"}, p1, cankao)
        for out in (out1, out2, out1b):
            self.assertTrue(out["template"].startswith("skin-"), out["template"])
            self.assertNotEqual(out["accent"], "#FF6A1F")
            self.assertNotEqual(out["decor"], ["skyline"])
            self.assertTrue(out.get("bg_prompt"))
            self.assertTrue(out.get("palette"))
        self.assertEqual(out1, out1b)  # 同一内容 → 同一皮肤（确定性，keep 语义不被破坏）
        for k in ("layout", "layout_policy"):
            self.assertEqual(out1[k], cankao[k])
        # 命名风格包与显式来源保持原样（identity 语义）
        tech = _pack_poster("tech")
        self.assertIs(ci.adapt_poster_contract({"style": "tech", "source": "builtin"}, p1, tech), tech)
        gov = _pack_poster("gov")
        self.assertIs(ci.adapt_poster_contract({"style": "gov", "source": "explicit"}, p1, gov), gov)
        # 家族选族对领域有亲和：institution 领域候选只含带 institution 的家族
        fid, fam = ci.pick_skin_family({"topic": "公文写作与归档制度", "categories": ["制度"],
                                        "concepts": ["归档"], "sections": ["拟稿", "审核", "用印"]})
        self.assertIn(fam["theme"], ("light", "dark"))
        self.assertTrue(fid)


class TopicPosterCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "out"
        (self.root / "plan" / "atoms").mkdir(parents=True)
        (self.root / "plan" / "part-01.json").write_text(
            json.dumps({"part": "01", "topic": "企业级 AI Agent 四块协同架构"}, ensure_ascii=False),
            encoding="utf-8")
        self.atoms = self.root / "plan" / "atoms" / "part-01.json"
        self.atoms.write_text(json.dumps({"atoms": [
            _atom(point_id="p1", front="题一？", back="答案一"),
            _atom(point_id="p2", category="知识工程", concept="LLM Wiki", front="题二？", back="答案二"),
            _atom(point_id="p3", category="可靠执行", concept="Harness", front="题三？", back="答案三"),
            _atom(point_id="p4", category="现场交付", concept="FDE", front="题四？", back="答案四"),
        ]}, ensure_ascii=False), encoding="utf-8")
        self.outline = self.root / "plan" / "topic-outline.json"
        self.outline.write_text(json.dumps({
            "title": "企业级 AI Agent 四块协同架构",
            "sections": [{"label": "业务语义", "items": ["Ontology", "对象与关系"]},
                         {"label": "知识工程", "items": ["LLM Wiki", "RAG 互补"]},
                         {"label": "可靠执行", "items": ["Agent Harness", "长任务机制"]},
                         {"label": "现场交付", "items": ["FDE", "经验回流"]}],
        }, ensure_ascii=False), encoding="utf-8")

    def _run(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            ci.main(list(argv))
        return out.getvalue(), err.getvalue()

    def _fake_poster(self, captured=None):
        def _render(overview, out_png, width=1200, height=900, theme=None, bg="css",
                    bg_seed=None, bg_timeout=None, log_fn=None, pills=None,
                    poster=None, layout=None, **kw):
            fallback_theme = (poster or {}).get("theme") or "light"
            eff_theme = theme or fallback_theme
            if captured is not None:
                captured.update(overview=overview, width=width, height=height, theme=eff_theme, bg=bg,
                                poster=poster, layout=layout)
            _write_png(out_png, (width, height))
            html_path = os.path.splitext(out_png)[0] + ".html"
            Path(html_path).write_text("<html>poster</html>", encoding="utf-8")
            return {"ok": True, "provider": "topic-poster",
                    "template": (poster or {}).get("template") or "ga-chengdu",
                    "theme": eff_theme, "layout": layout or "row",
                    "png": out_png, "html": html_path, "png_px": [width * 2, height * 2], "render_s": 0.8,
                    "background": "css-vector", "overflow": [], "warnings": []}
        return _render

    def test_topic_default_auto_prefers_poster_even_when_local_ai_available(self):
        captured = {}
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster(captured)), \
                mock.patch.object(ci.local_ai, "probe") as probe, \
                mock.patch.object(ci.local_ai, "generate") as gen:
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--outline", str(self.outline))
        probe.assert_not_called()
        gen.assert_not_called()
        res = json.loads(out)
        self.assertEqual(res["status"], "rendered")
        self.assertEqual(res["provider"], "topic-poster")
        self.assertEqual(res["origin"], "poster")
        self.assertEqual(res["scope"], "topic")
        # 默认 auto：poster 与 AI 同一套动态风格 → 本专题（AI Agent 架构）命中 tech 风格包（不再固定 GA成都）
        self.assertEqual(res["style"], "tech")
        self.assertEqual(res["style_source"], "builtin")
        self.assertEqual(res["template"], "tech-grid")
        self.assertEqual(res["theme"], "light")
        self.assertEqual(res["layout"], "row")
        self.assertEqual(res["background"], "css-vector")
        self.assertEqual(res["ai_backend"], "none")
        self.assertFalse(res["ai_used"])
        self.assertEqual(res["ai_quota"], "0/1")
        self.assertTrue(res["caption"].startswith("专题图："))
        self.assertNotIn("自绘", res["caption"])
        self.assertEqual(res["topic"], "企业级 AI Agent 四块协同架构")
        self.assertEqual(captured["bg"], "css")
        self.assertEqual(captured["theme"], "light")
        self.assertEqual(captured["poster"]["template"], "tech-grid")
        self.assertEqual(captured["layout"], "row")
        self.assertEqual([s["label"] for s in captured["overview"]["sections"]],
                         ["业务语义", "知识工程", "可靠执行", "现场交付"])
        self.assertIn("poster-preview", res["provider"].replace("-", "-") + "-preview")

        row = json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"][0]
        self.assertEqual(row["image_origin"], "poster")
        self.assertEqual(row["image_scope"], "topic")
        self.assertTrue(row["image_caption"].startswith("专题图："))
        self.assertNotIn("自绘", row["image_caption"])
        self.assertEqual(row["image"], res["image_ref"])

        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec["style"], "tech")
        self.assertEqual(spec["style_source"], "builtin")
        self.assertEqual(spec["poster"]["template"], "tech-grid")
        self.assertEqual(spec["poster"]["theme"], "light")
        self.assertEqual(spec["poster"]["layout"], "row")
        self.assertEqual(spec["items"][0]["origin"], "poster")
        self.assertEqual(spec["overview"]["sections"][0]["label"], "业务语义")
        manifest = json.loads(Path(res["manifest"]).read_text(encoding="utf-8"))
        m = manifest["images"][-1]
        self.assertEqual(m["provider"], "topic-poster")
        self.assertEqual(m["origin"], "poster")
        self.assertEqual(m["template"], "tech-grid")
        self.assertEqual(m["style"], "tech")
        self.assertEqual(m["layout"], "row")
        self.assertEqual(m["theme"], "light")

        # 卡检：poster 专题图合格，且即使本机模型可用也不要求 ai_local
        cfile = self.root / "gen" / "cards.json"
        cfile.parent.mkdir(parents=True, exist_ok=True)
        cfile.write_text(json.dumps({
            "deck": "企业级 AI Agent 四块协同架构", "generated_at": "2026-12-28 10:00",
            "model": {"fields": ["正面", "背面"]}, "cloze_model": {"fields": ["Text", "Extra"]},
            "cards": [_card("K-0001", point_id=row["point_id"], image=row["image"],
                            image_caption=row["image_caption"], image_origin=row["image_origin"],
                            image_scope=row["image_scope"])],
        }, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(ci.local_ai, "probe", return_value=AVAIL):
            checked = check_cards.check(["--cards", str(cfile)])
        self.assertTrue(checked["ok"], checked["problems"])
        self.assertEqual(checked["typeset_images"], {"total": 1, "topic": 1})
        self.assertEqual(checked["image"]["topic"], 1)
        self.assertEqual(checked["ai_images"]["total"], 0)

        # 二次运行默认保留（keep），不重画
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster") as render2:
            out2, _ = self._run("topic", "--atoms", str(self.atoms), "--outline", str(self.outline))
        render2.assert_not_called()
        keep = json.loads(out2)
        self.assertEqual(keep["status"], "keep")
        self.assertEqual(keep["origin"], "poster")
        self.assertEqual(keep["provider"], "poster")

    def test_topic_poster_upgrades_legacy_self_and_honors_dark_theme(self):
        rows = [_atom(point_id="p1", front="题一？", back="答案一"),
                _atom(point_id="p2", front="题二？", back="答案二")]
        rows[0].update({"image": "figs/illustrations/topic-legacy-self.png",
                        "image_caption": "专题图：旧自绘图（自绘）", "image_origin": "self",
                        "image_scope": "topic"})
        _write_png(self.root / "figs/illustrations/topic-legacy-self.png")
        self.atoms.write_text(json.dumps({"atoms": rows}, ensure_ascii=False), encoding="utf-8")
        captured = {}
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster(captured)), \
                mock.patch.object(ci.local_ai, "probe", return_value=AVAIL):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--theme", "dark",
                               "--outline", str(self.outline))
        res = json.loads(out)
        self.assertEqual(res["provider"], "topic-poster")
        self.assertEqual(res["origin"], "poster")
        self.assertEqual(res["theme"], "dark")
        self.assertEqual(res["style"], "tech")
        self.assertEqual(res["template"], "tech-grid")
        self.assertEqual(res["upgrade_from"], "self")
        self.assertEqual(res["anchor"]["point_id"], "p1")
        self.assertEqual(res["existing_image"], "figs/illustrations/topic-legacy-self.png")
        self.assertEqual(captured["theme"], "dark")
        after = {a["point_id"]: a for a in json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"]}
        self.assertEqual(after["p1"]["image_origin"], "poster")
        self.assertNotIn("自绘", after["p1"]["image_caption"])
        self.assertFalse(after["p2"].get("image"))

    def test_explicit_style_gov_uses_gov_paper_skin(self):
        captured = {}
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster(captured)):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--outline", str(self.outline),
                               "--style", "gov", "--provider", "poster", "--force")
        res = json.loads(out)
        self.assertEqual(res["style"], "gov")
        self.assertEqual(res["style_source"], "explicit")
        self.assertEqual(res["template"], "gov-paper")
        self.assertEqual(res["theme"], "light")
        self.assertEqual(res["layout"], "row")
        self.assertEqual(captured["poster"]["template"], "gov-paper")
        self.assertEqual(captured["poster"]["accent"], "#B3261E")
        spec = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec["poster"]["template"], "gov-paper")
        self.assertEqual(spec["style"], "gov")

    def test_explicit_style_safety_defaults_dark_alert_and_theme_override(self):
        captured = {}
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster(captured)):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--outline", str(self.outline),
                               "--style", "safety", "--provider", "poster", "--force")
        res = json.loads(out)
        self.assertEqual(res["style"], "safety")
        self.assertEqual(res["template"], "safety-hex")
        self.assertEqual(res["theme"], "dark")
        self.assertEqual(res["layout"], "alert")
        self.assertEqual(captured["poster"]["theme"], "dark")

        captured2 = {}
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster(captured2)):
            out2, _ = self._run("topic", "--atoms", str(self.atoms), "--outline", str(self.outline),
                                "--style", "gov", "--theme", "dark", "--provider", "poster", "--force")
        res2 = json.loads(out2)
        self.assertEqual(res2["style"], "gov")
        self.assertEqual(res2["template"], "gov-paper")
        self.assertEqual(res2["theme"], "dark")

    def test_unmatched_topic_designs_custom_poster_skin(self):
        captured = {}
        ocean = self.root / "plan" / "atoms" / "ocean.json"
        ocean.write_text(json.dumps({"atoms": [
            _atom(point_id="p1", category="深海生物", concept="管虫", front="管虫怎么活？", back="化能合成"),
            _atom(point_id="p2", category="热液喷口", concept="盲虾", front="盲虾在哪？", back="喷口附近"),
        ]}, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster(captured)):
            out, _ = self._run("topic", "--atoms", str(ocean), "--topic", "海底火山生态观察日记",
                               "--provider", "poster", "--force")
        res = json.loads(out)
        self.assertTrue(res["style"].startswith("custom-"), res["style"])
        self.assertEqual(res["style_source"], "designed")
        self.assertEqual(res["template"], "custom")
        self.assertEqual(captured["poster"]["template"], "custom")
        self.assertNotEqual(captured["poster"]["decor"], ["skyline"])
        self.assertTrue((Path(res["spec"]).parent / "style_custom.json").is_file())

    def test_provider_poster_without_chrome_exits_1(self):
        with mock.patch.object(ci.tp, "chrome_available", return_value=False):
            with self.assertRaises(SystemExit) as cm:
                self._run("topic", "--atoms", str(self.atoms), "--provider", "poster")
        self.assertEqual(cm.exception.code, 1)

    def _spoiler_atoms(self):
        path = self.root / "plan" / "atoms" / "spoiler.json"
        path.write_text(json.dumps({"atoms": [_atom(
            point_id="p1", front="题一？", back="<ul><li>对象关系图谱</li></ul>")]},
            ensure_ascii=False), encoding="utf-8")
        return path

    def test_poster_spoiler_guard_filters_answer_fragment_from_outline(self):
        # 大纲关键词撞上背面答案（≥4 字片段）→ 自动过滤，不出现在排字文本里
        atoms = self._spoiler_atoms()
        outline2 = self.root / "bad-outline.json"
        outline2.write_text(json.dumps({
            "title": "撞答案专题",
            "sections": [{"label": "板块甲", "items": ["对象关系图谱"]}, {"label": "板块乙", "items": ["其他"]}],
        }, ensure_ascii=False), encoding="utf-8")
        captured = {}
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster(captured)):
            out, _ = self._run("topic", "--atoms", str(atoms), "--outline", str(outline2))
        res = json.loads(out)
        self.assertEqual(res["origin"], "poster")
        sec = {x["label"]: x["items"] for x in captured["overview"]["sections"]}
        self.assertEqual(sec.get("板块甲"), [])
        self.assertEqual(sec.get("板块乙"), ["其他"])
        self.assertNotIn("对象关系图谱", json.dumps(captured["overview"], ensure_ascii=False))
        self.assertNotIn("对象关系图谱", json.dumps(res, ensure_ascii=False))

    def test_poster_spoiler_guard_rejects_when_overview_still_contains_answer(self):
        # 兜底：若总览文字仍含答案片段（过滤失效/标题撞答案），直接拒绝并退出 1，不渲染
        atoms = self._spoiler_atoms()
        outline2 = self.root / "bad-outline.json"
        outline2.write_text(json.dumps({"title": "撞答案专题", "sections": [
            {"label": "板块甲", "items": ["对象关系图谱"]}, {"label": "板块乙", "items": ["其他"]}]},
            ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci, "build_topic_overview", return_value={
                    "title": "撞答案专题", "subtitle": "",
                    "sections": [{"label": "板块甲", "items": ["对象关系图谱"]}]}), \
                mock.patch.object(ci.tp, "render_topic_poster") as render:
            err = io.StringIO()
            with self.assertRaises(SystemExit) as cm, redirect_stderr(err):
                ci.main(["topic", "--atoms", str(atoms), "--outline", str(outline2)])
        render.assert_not_called()
        self.assertEqual(cm.exception.code, 1)
        self.assertIn("illustration_spoiler_risk", err.getvalue())

    def test_poster_bg_ai_falls_back_to_css_when_ai_policy_off(self):
        captured = {}
        policy = {"ai_policy": "off", "ai_max_per_topic": 1, "topic_provider": "auto", "card_provider": "local"}
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster(captured)), \
                mock.patch.object(ci.cf, "illustration_policy", return_value=policy):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--provider", "poster", "--bg", "ai")
        res = json.loads(out)
        self.assertEqual(res["origin"], "poster")
        self.assertEqual(captured["bg"], "css")
        self.assertTrue(any("ai_policy=off" in w for w in res["warnings"]))

    def test_poster_bg_ai_passes_ai_mode_when_allowed(self):
        captured = {}
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster(captured)), \
                mock.patch.object(ci.cf, "illustration_policy", return_value={
                    "ai_policy": "topic-only", "ai_max_per_topic": 1,
                    "topic_provider": "auto", "card_provider": "local"}):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--bg", "ai")
        res = json.loads(out)
        self.assertEqual(res["provider"], "topic-poster")
        self.assertEqual(captured["bg"], "ai")

    def test_attach_accepts_poster_topic_spec(self):
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster", side_effect=self._fake_poster()):
            out, _ = self._run("topic", "--atoms", str(self.atoms), "--outline", str(self.outline))
        res = json.loads(out)
        # 清掉写回的字段，再用 attach --spec 按 spec 写回 poster 专题图
        data = json.loads(self.atoms.read_text(encoding="utf-8"))
        for k in ("image", "image_caption", "image_origin", "image_scope"):
            data["atoms"][0].pop(k, None)
        self.atoms.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        out2, _ = self._run("attach", "--atoms", str(self.atoms), "--spec", res["spec"])
        att = json.loads(out2)
        self.assertEqual(att["attached"], 1)
        row = json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"][0]
        self.assertEqual(row["image_origin"], "poster")
        self.assertEqual(row["image_scope"], "topic")
        self.assertTrue(row["image_caption"].startswith("专题图："))
        self.assertNotIn("自绘", row["image_caption"])


class PosterRuntimeFallbackTests(unittest.TestCase):
    """poster 运行期失败：auto 路由按链降级，显式 poster 与剧透错误不降级。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "out"
        (self.root / "plan" / "atoms").mkdir(parents=True)
        self.atoms = self.root / "plan" / "atoms" / "part-01.json"
        self.atoms.write_text(json.dumps({"atoms": [
            _atom(point_id="p1", front="题一？", back="答案一"),
            _atom(point_id="p2", category="架构", concept="分层", front="题二？", back="答案二"),
        ]}, ensure_ascii=False), encoding="utf-8")

    def _run(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            ci.main(list(argv))
        return out.getvalue(), err.getvalue()

    def test_single_browser_call_supplies_dom_and_png(self):
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(tp.bs, "capture_html") as cap:
            def fake_cap(hp, pp, W, H, **kw):
                _write_png(pp, (W * 2, H * 2))
                return {"driver": "playwright", "dom": '<html data-fit-done="1" data-overflow="">'}
            cap.side_effect = fake_cap
            res = tp.render_topic_poster(_overview(), str(Path(td) / "t.png"))
        self.assertEqual(cap.call_count, 1)
        self.assertTrue(cap.call_args.kwargs.get("with_dom"))
        self.assertTrue(cap.call_args.kwargs.get("allow_cli_fallback"))
        self.assertTrue(res["ok"])
        self.assertEqual(res["driver"], "playwright")
        self.assertEqual(res["png_px"], [2400, 1800])

    def test_auto_poster_failure_falls_back_to_drawio_then_pillow(self):
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster",
                                  side_effect=RuntimeError("Chrome GPU sandbox failed")) as rp, \
                mock.patch.object(ci.local_ai, "probe", return_value={"available": False}), \
                mock.patch.object(ci.dr, "render_topic_drawio",
                                  side_effect=RuntimeError("drawio not installed")):
            out, _ = self._run("topic", "--atoms", str(self.atoms))
        self.assertEqual(rp.call_count, 1, "poster 失败后不得死循环重试")
        res = json.loads(out)
        self.assertEqual(res["status"], "rendered")
        self.assertEqual(res["origin"], "self")
        self.assertEqual(res["provider"], "pillow")
        self.assertIn("drawio", res["fallback"])
        self.assertTrue(Path(res["out"]).is_file())

    def test_auto_poster_failure_uses_available_local_ai_before_non_ai(self):
        def fake_gen(prompt, out_png, width, height, **kw):
            _write_png(out_png, (width, height))
            return {"status": "success", "seed": 3}

        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster",
                                  side_effect=RuntimeError("chrome cli crash")), \
                mock.patch.object(ci.local_ai, "probe", return_value=AVAIL), \
                mock.patch.object(ci.local_ai, "generate", side_effect=fake_gen):
            out, _ = self._run("topic", "--atoms", str(self.atoms))
        res = json.loads(out)
        self.assertEqual(res["origin"], "ai_local")
        self.assertEqual(res["ai_backend"], "local")

    def test_explicit_poster_failure_does_not_silently_fallback(self):
        err = io.StringIO()
        with mock.patch.object(ci.tp, "chrome_available", return_value=True), \
                mock.patch.object(ci.tp, "render_topic_poster",
                                  side_effect=RuntimeError("poster render broken")), \
                mock.patch.object(ci.local_ai, "probe") as probe, \
                self.assertRaises(SystemExit) as cm, redirect_stderr(err):
            ci.main(["topic", "--atoms", str(self.atoms), "--provider", "poster"])
        self.assertEqual(cm.exception.code, 1)
        self.assertIn("poster render broken", err.getvalue())
        probe.assert_not_called()

    def test_probe_render_reports_real_failure(self):
        with mock.patch.object(tp, "find_chrome", return_value="/fake/chrome"), \
                mock.patch.object(tp, "capture_poster_html",
                                  side_effect=RuntimeError("gpu process unusable")):
            r = tp.probe_render()
        self.assertFalse(r["available"])
        self.assertIn("gpu process unusable", r["error"])


class SingleCardLocalAiTextLimitTests(unittest.TestCase):
    def test_build_styled_card_prompt_clamps_text_for_local_model(self):
        view = {"title": "Agent Harness 的可靠执行机制", "type": "qa", "category": "可靠执行",
                "type_label": "问答", "question": "为什么需要 Harness？"}
        branches = [{"tag": "板块1", "value": "任务编排与状态持久化"}, {"tag": "板块2", "value": "失败恢复与重试"},
                    {"tag": "板块3", "value": "长任务监控"}, {"tag": "板块4", "value": "审计追踪"},
                    {"tag": "板块5", "value": "权限隔离"}]
        st = ci.load_style("cankao")
        prompt = ci.build_styled_card_prompt(view, branches, 1200, 900, st)
        self.assertIn("【本机模型文字限制】", prompt)
        self.assertIn("「任务编排」", prompt)
        self.assertNotIn("「权限隔离」", prompt)
        self.assertLessEqual(prompt.count("」「"), 2)  # 最多 3 个短词
        self.assertIn("不要额外的灰色小字说明", prompt)


class PosterCheckCardsTests(unittest.TestCase):
    def _check(self, card):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        _write_png(root / "figs" / "illustrations" / "t.png")
        c = _card("K-0001", image="figs/illustrations/t.png", **card)
        cfile = root / "cards.json"
        cfile.write_text(json.dumps({"deck": "测试", "cards": [c]}, ensure_ascii=False), encoding="utf-8")
        return check_cards.check(["--cards", str(cfile)])

    def test_poster_topic_passes(self):
        res = self._check({"image_caption": "专题图：测试——一图看懂本专题的板块与核心概念",
                           "image_origin": "poster", "image_scope": "topic"})
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["typeset_images"], {"total": 1, "topic": 1})
        self.assertEqual([w["code"] for w in res["warnings"] if w["code"].startswith(("topic_", "image_origin"))], [])

    def test_poster_topic_with_selfdrawn_caption_warns(self):
        res = self._check({"image_caption": "专题图：测试（自绘）——一图看懂本专题的板块与核心概念",
                           "image_origin": "poster", "image_scope": "topic"})
        codes = [w["code"] for w in res["warnings"]]
        self.assertIn("topic_image_origin_mismatch", codes)

    def test_poster_single_card_warns(self):
        res = self._check({"image_caption": "自绘：主题图「测试」", "image_origin": "poster",
                           "image_scope": "card"})
        codes = [w["code"] for w in res["warnings"]]
        self.assertIn("image_origin_mismatch", codes)


@unittest.skipUnless(tp.chrome_available(), "本机无 Chrome/Chromium，跳过真实排字渲染")
class RealChromeRenderTests(unittest.TestCase):
    def test_real_render_produces_png_with_expected_text(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name) / "topic.png"
        res = tp.render_topic_poster(_overview(), str(out), width=1200, height=900)
        self.assertTrue(res["ok"], res["warnings"])
        self.assertEqual(res["overflow"], [])
        self.assertEqual(res["png_px"], [2400, 1800])
        self.assertTrue(out.is_file() and out.stat().st_size > 20000)
        html_text = Path(res["html"]).read_text(encoding="utf-8")
        self.assertIn("企业级 AI Agent 四块协同架构", html_text)
        self.assertIn("业务语义", html_text)
        self.assertIn("Ontology · 对象与关系", html_text)
        self.assertLess(res["render_s"], 60)

    def test_real_render_with_ai_bg_calls_local_backend_only_for_background(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name) / "topic_ai.png"

        def fake_gen(prompt, out_path, width=1216, height=688, seed=None, timeout=None,
                     model=None, keep_server=False, log=None, retries=1):
            self.assertIn("不要出现任何文字", prompt)
            _write_png(out_path, (1200, 900))
            return {"status": "success", "seed": seed if seed is not None else 7,
                    "elapsed_s": 1.0, "width": 1200, "height": 900}

        import local_image_backend as local_ai
        with mock.patch.object(local_ai, "generate", side_effect=fake_gen):
            res = tp.render_topic_poster(_overview(), str(out), width=1200, height=900, bg="ai")
        self.assertTrue(res["ok"], res["warnings"])
        self.assertTrue(res["background"].startswith("_bg/bg_"))
        self.assertIn("class=\"bgimg\"", Path(res["html"]).read_text(encoding="utf-8"))

    def test_real_render_theme_packs_and_layouts_without_overflow(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cases = [("gov", None), ("gov", "steps"), ("tech", None), ("tech", "layers"),
                 ("tech", "hub"), ("safety", None), ("humanities", None), ("minimal", "checklist"),
                 ("cankao", None), ("paper", None)]
        seen_templates = set()
        for pack, layout in cases:
            out = Path(tmp.name) / ("%s_%s.png" % (pack, layout or "def"))
            res = tp.render_topic_poster(_overview(), str(out), width=1200, height=900,
                                         poster=_pack_poster(pack), layout=layout)
            self.assertTrue(res["ok"], msg="%s/%s: %s" % (pack, layout, res["warnings"]))
            self.assertEqual(res["overflow"], [], msg="%s/%s" % (pack, layout))
            self.assertEqual(res["template"], _pack_poster(pack)["template"])
            self.assertTrue(out.is_file() and out.stat().st_size > 20000)
            seen_templates.add(res["template"])
            doc = Path(res["html"]).read_text(encoding="utf-8")
            self.assertIn("企业级 AI Agent 四块协同架构", doc)
            if pack != "cankao":
                self.assertIn("poster", doc.split('<div class="', 1)[1].split('"', 1)[0])
        self.assertGreaterEqual(len(seen_templates), 6, seen_templates)

    def test_real_render_ai_bg_uses_pack_bg_prompt(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name) / "gov_ai.png"
        seen = {}

        def fake_gen(prompt, out_path, width=1200, height=900, seed=None, timeout=None,
                     model=None, keep_server=False, log=None, retries=1):
            seen["prompt"] = prompt
            _write_png(out_path, (1200, 900))
            return {"status": "success", "seed": 7}

        import local_image_backend as local_ai
        with mock.patch.object(local_ai, "generate", side_effect=fake_gen):
            res = tp.render_topic_poster(_overview(), str(out), width=1200, height=900,
                                         poster=_pack_poster("gov"), bg="ai")
        self.assertTrue(res["ok"], res["warnings"])
        self.assertIn("政务", seen["prompt"])
        self.assertIn("不要出现任何文字", seen["prompt"])
        self.assertTrue(res["background"].startswith("_bg/bg_"))


if __name__ == "__main__":
    unittest.main()