#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""页面静态解剖（page_analysis.py）与解剖卡门禁回归测试。

覆盖：
  - WXML+JS 扫描：组件结构/自定义组件/数据绑定/事件→handler→效果链/生命周期/路由/接口/证据哈希；
  - Vue 扫描：@click、v-model、data、mounted、axios 接口；
  - report 输出包含关键章节；
  - check_analysis 发现缺失与源码过期；
  - check_cards.check_page_analysis：缺分析/过期/未覆盖/字段非法/覆盖通过，以及严格与兼容开关。

不联网、不执行 JS。
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(SKILL, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import check_cards  # noqa: E402
import page_analysis as pa  # noqa: E402

WXML = """<view class="page">
  <view class="card" wx:for="{{list}}" wx:key="id">
    <text class="title">{{item.name}}</text>
    <button class="btn" bindtap="onSubmit" data-id="{{item.id}}">提交</button>
  </view>
  <my-dialog title="{{title}}" bind:confirm="onConfirm"></my-dialog>
  <view class="empty" wx:if="{{showEmpty}}">暂无数据</view>
</view>
"""

JS = """Page({
  data: {
    list: [],
    title: '办理',
    showEmpty: false,
    token: ''
  },
  onLoad(options) {
    this.loadList();
  },
  onShow() {
    console.log('show');
  },
  loadList() {
    wx.request({
      url: '/api/list',
      method: 'GET'
    });
  },
  onSubmit(e) {
    if (!this.data.token) {
      wx.showToast({ title: '请先登录' });
      return;
    }
    this.setData({ showEmpty: true });
    this.saveIt(e.currentTarget.dataset.id);
  },
  saveIt(id) {
    wx.navigateTo({ url: '/pages/detail/index?id=' + id });
  },
  onConfirm() {
    this.setData({ title: '已确认' });
  }
})
"""

JSON_CFG = json.dumps({"navigationBarTitleText": "测试页", "usingComponents": {"my-dialog": "/comp/dialog"}})


def write(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, (dict, list)):
        content = json.dumps(content, ensure_ascii=False, indent=2)
    path.write_text(content, encoding="utf-8")


class TestScanWxml(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "app"
        write(self.root / "pages" / "form" / "index.wxml", WXML)
        write(self.root / "pages" / "form" / "index.js", JS)
        write(self.root / "pages" / "form" / "index.json", JSON_CFG)
        self.page = {"name": "form", "title": "表单页", "platform": "miniprogram", "selected": True,
                     "analysis_depth": "deep",
                     "sources": [{"file": "pages/form/index.wxml", "lines": "1-9", "role": "page"}]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_wxml_scan_extracts_structure_and_chain(self):
        rec = pa.analyze_page(self.page, self.root)
        self.assertEqual(rec["schema"] if "schema" in rec else pa.SCHEMA, pa.SCHEMA)
        self.assertEqual(rec["style"], "wxml")
        self.assertEqual(rec["analysis_depth"], "deep")
        tags = [(c["tag"], c["class"]) for c in rec["components"]]
        self.assertIn(("view", "card"), tags)
        self.assertIn(("button", "btn"), tags)
        self.assertEqual([c["name"] for c in rec["custom_components"]], ["my-dialog"])
        # 数据字段与模板绑定
        data = {f["name"]: f for f in rec["data_fields"]}
        self.assertEqual(set(data), {"list", "title", "showEmpty", "token"})
        self.assertIn("wx:for", data["list"]["bindings"])
        self.assertIn("title", data["title"]["bindings"])
        self.assertIn("wx:if", data["showEmpty"]["bindings"])
        self.assertIn("script", data["token"]["bindings"])
        # 事件→handler→效果链
        ev = {e["handler"]: e for e in rec["events"]}
        self.assertIn("onSubmit", ev)
        sub = ev["onSubmit"]
        self.assertTrue(sub["must_cover"])
        self.assertEqual(sub["handler_lines"], "20-27")
        self.assertEqual(sub["effects"]["set_data"], ["showEmpty"])
        self.assertIn("showToast", "".join(sub["effects"]["feedback"]))
        self.assertIn("saveIt", sub["effects"]["calls"])
        # 调用链解析到 navigateTo
        chain = sub["effects"]["call_chain"]
        self.assertEqual(chain[0]["name"], "saveIt")
        self.assertEqual(chain[0]["navigate"][0]["target"], "/pages/detail/index?id=")
        self.assertEqual(ev["onConfirm"]["effects"]["set_data"], ["title"])
        # 生命周期 / 接口 / 路由
        self.assertEqual([h["hook"] for h in rec["lifecycle"]], ["onLoad", "onShow"])
        self.assertIn("loadList", rec["lifecycle"][0]["calls"])
        self.assertEqual(rec["api_calls"][0]["url"], "/api/list")
        self.assertEqual(rec["routes"][0]["api"], "navigateTo")
        # 配置与证据
        self.assertEqual(rec["page_config"]["navigationBarTitleText"], "测试页")
        ev_files = {e["file"]: e for e in rec["evidence"]}
        self.assertIn("pages/form/index.wxml", ev_files)
        self.assertIn("pages/form/index.js", ev_files)  # 脚本自动补进证据
        self.assertEqual(len(ev_files["pages/form/index.wxml"]["sha256"]), 64)
        self.assertEqual(rec["unresolved"], [])

    def test_report_contains_sections(self):
        rec = pa.analyze_page(self.page, self.root)
        analysis = {"schema": pa.SCHEMA, "counts": {"pages": 1, "deep": 1, "events": 3, "unresolved_pages": 0},
                    "generated_at": "2026-12-28 10:00", "pages": [rec]}
        md = pa.render_report(analysis)
        for key in ("## form · 表单页", "### 组件结构", "### 数据字段", "### 交互事件",
                    "### 生命周期", "### 路由跳转", "### 接口调用", "调用链", "onSubmit"):
            self.assertIn(key, md)

    def test_unresolved_handler_reported_not_guessed(self):
        write(self.root / "pages" / "form" / "index.js", JS.replace("  onConfirm() {", "  other() {"))
        rec = pa.analyze_page(self.page, self.root)
        self.assertTrue(any("onConfirm" in u for u in rec["unresolved"]))

    def test_check_analysis_missing_and_stale(self):
        pages = [self.page]
        pdata = {"root": str(self.root), "pages": pages}
        bad, warn, stats = pa.check_analysis(pdata, pages, {"schema": pa.SCHEMA, "pages": []}, self.root)
        self.assertEqual([c for c, _n, _m in bad], ["page_analysis_missing_page"])
        # 生成分析后通过
        out = Path(self.tmp.name) / "plan" / "page-analysis.json"
        write(Path(self.tmp.name) / "plan" / "pages.json", pdata)
        rc = pa.main(["scan", "--root", str(self.root), "--pages", str(Path(self.tmp.name) / "plan/pages.json"),
                      "--out", str(out)])
        self.assertEqual(rc, 0)
        analysis = json.loads(out.read_text(encoding="utf-8"))
        bad, warn, stats = pa.check_analysis(pdata, pages, analysis, self.root)
        self.assertEqual((bad, warn), ([], []))
        self.assertEqual(stats["covered"], 1)
        # 改源码 → stale
        write(self.root / "pages" / "form" / "index.wxml", WXML + "\n<!-- changed -->\n")
        bad, warn, stats = pa.check_analysis(pdata, pages, analysis, self.root)
        self.assertIn("page_analysis_stale", [c for c, _n, _m in warn])


class TestScanVue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "web"
        self.vue = """<template>
  <div class="wrap">
    <input class="kw" v-model="keyword" @input="onInput" />
    <button class="go" @click="search">查询</button>
    <result-list :items="items" />
  </div>
</template>
<script>
import ResultList from './ResultList.vue'
export default {
  components: { ResultList },
  data() {
    return {
      keyword: '',
      items: []
    }
  },
  mounted() {
    this.search()
  },
  methods: {
    onInput(e) {
      this.keyword = e.target.value
    },
    search() {
      this.setData({ items: [] })
      axios.get('/api/search?q=' + this.keyword)
    }
  }
}
</script>
"""
        write(self.root / "src" / "views" / "search.vue", self.vue)
        self.page = {"name": "search", "title": "检索页", "platform": "web", "selected": True,
                     "sources": [{"file": "src/views/search.vue", "lines": "1-38", "role": "page"}],
                     "analysis_depth": "overview", "analysis_required_aspects": []}

    def tearDown(self):
        self.tmp.cleanup()

    def test_vue_scan(self):
        rec = pa.analyze_page(self.page, self.root)
        self.assertEqual(rec["style"], "vue")
        data = {f["name"]: f for f in rec["data_fields"]}
        self.assertEqual(set(data), {"keyword", "items"})
        self.assertIn("model", data["keyword"]["bindings"])
        ev = {e["event"]: e for e in rec["events"]}
        self.assertIn("click", ev)
        self.assertEqual(ev["click"]["handler"], "search")
        self.assertEqual(ev["click"]["effects"]["set_data"], ["items"])
        self.assertTrue(any(a["url"] == "/api/search?q=" for a in ev["click"]["effects"]["api"]))
        self.assertIn("model", ev)
        self.assertEqual([h["hook"] for h in rec["lifecycle"]], ["mounted"])
        self.assertEqual(rec["custom_components"][0]["name"], "ResultList")


class TestPageAnalysisGate(unittest.TestCase):
    def _run(self, cards, tmp, page_extra=None, strict=False, allow=False, analysis=None):
        root = Path(tmp) / "app"
        write(root / "pages" / "a" / "index.wxml", WXML)
        page = {"name": "a", "title": "A", "selected": True, "analysis_depth": "deep",
                "analysis_required_aspects": ["component", "interaction"],
                "sources": [{"file": "pages/a/index.wxml", "lines": "1-9", "role": "page"}]}
        if page_extra:
            page.update(page_extra)
        plan = Path(tmp) / "plan" / "pages.json"
        write(plan, {"root": str(root), "pages": [page]})
        if analysis is not None:
            write(Path(tmp) / "plan" / "page-analysis.json", analysis)
        args = SimpleNamespace(pages_plan=str(plan), page_analysis=None,
                               require_page_analysis=strict, allow_missing_page_analysis=allow)
        problems, warnings = [], []

        def bad(code, loc, msg):
            problems.append((code, loc, msg))

        def warn(code, loc, msg):
            warnings.append((code, loc, msg))

        stats = check_cards.check_page_analysis(cards, str(Path(tmp) / "gen"), args, bad, warn)
        return problems, warnings, stats

    def _card(self, **kw):
        c = {"front": "Q", "back": "A", "type": "qa"}
        c.update(kw)
        return c

    def test_missing_analysis_is_warning_by_default_and_error_in_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            cards = [self._card(page="a", page_aspect="component")]
            problems, warnings, stats = self._run(cards, tmp)
            self.assertEqual(problems, [])
            self.assertIn("page_analysis_missing", [c for c, _l, _m in warnings])
            self.assertEqual(stats["missing"], ["a"])
            problems, warnings, stats = self._run(cards, tmp, strict=True)
            self.assertIn("page_analysis_missing", [c for c, _l, _m in problems])
            problems, warnings, stats = self._run(cards, tmp, strict=True, allow=True)
            self.assertEqual(problems, [])
            self.assertIn("page_analysis_missing", [c for c, _l, _m in warnings])

    def test_stale_analysis_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = {"schema": pa.SCHEMA, "pages": [{
                "name": "a", "analysis_depth": "deep", "components": [{}], "events": [{}],
                "evidence": [{"file": "pages/a/index.wxml", "lines": "1-9", "sha256": "0" * 64}]}]}
            cards = [self._card(page="a", page_aspect="component"), self._card(page="a", page_aspect="interaction")]
            problems, warnings, stats = self._run(cards, tmp, analysis=rec)
            self.assertIn("page_analysis_stale", [c for c, _l, _m in warnings])
            self.assertEqual(stats["stale"], ["a"])

    def test_uncovered_and_invalid_aspect(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 先真实 scan 生成分析
            root = Path(tmp) / "app"
            write(root / "pages" / "a" / "index.wxml", WXML)
            write(root / "pages" / "a" / "index.js", JS)
            plan = Path(tmp) / "plan" / "pages.json"
            write(plan, {"root": str(root), "pages": [{
                "name": "a", "selected": True, "analysis_depth": "deep",
                "analysis_required_aspects": ["component", "interaction"],
                "sources": [{"file": "pages/a/index.wxml", "lines": "1-9", "role": "page"}]}]})
            out = Path(tmp) / "plan" / "page-analysis.json"
            self.assertEqual(pa.main(["scan", "--root", str(root), "--pages", str(plan), "--out", str(out)]), 0)
            analysis = json.loads(out.read_text(encoding="utf-8"))
            # 只有 appearance → 缺 component/interaction
            cards = [self._card(page="a", page_aspect="appearance"),
                     self._card(page="a", page_aspect="bogus"),
                     self._card(page="b", page_aspect="data"),
                     self._card(page="a", page_aspect="data", page_analysis_ref="wrong-page")]
            problems, warnings, stats = self._run(cards, tmp, analysis=analysis, strict=True)
            codes_p = [c for c, _l, _m in problems]
            self.assertIn("page_analysis_uncovered", codes_p)
            self.assertIn("page_aspect_invalid", codes_p)
            self.assertEqual(stats["uncovered"], ["a"])
            # 覆盖 component + interaction → 通过
            ok = [self._card(page="a", page_aspect="component", page_analysis_ref="page-analysis.json#a"),
                  self._card(page="a", page_aspect="interaction", page_analysis_ref="a")]
            problems, warnings, stats = self._run(ok, tmp, analysis=analysis, strict=True)
            self.assertEqual(problems, [])
            self.assertEqual(stats["aspects"], {"a": ["component", "interaction"]})

    def test_overview_needs_at_least_one_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = {"schema": pa.SCHEMA, "pages": [{
                "name": "a", "components": [], "events": [], "evidence": []}]}
            problems, warnings, stats = self._run([], tmp, page_extra={"analysis_depth": "overview"},
                                                  analysis=rec, strict=True)
            self.assertIn("page_analysis_uncovered", [c for c, _l, _m in problems])
            problems, warnings, stats = self._run([self._card(page="a", page_aspect="appearance")], tmp,
                                                  page_extra={"analysis_depth": "overview"}, analysis=rec, strict=True)
            self.assertEqual(problems, [])


class TestPlanCardsPassthrough(unittest.TestCase):
    def test_build_card_keeps_page_fields_only_when_present(self):
        import plan_cards
        chunk = {"rel": "pages/a.wxml", "heading": [], "meta": {}}
        a = {"type": "qa", "category": "页面", "front": "Q", "back": "A", "source": "pages/a.wxml:1-5",
             "page": "a", "page_aspect": "interaction", "page_analysis_ref": "page-analysis.json#a"}
        card = plan_cards.build_card(a, chunk, "2026-12-28 10:00", "未分类")
        self.assertEqual(card["page"], "a")
        self.assertEqual(card["page_aspect"], "interaction")
        self.assertEqual(card["page_analysis_ref"], "page-analysis.json#a")
        a2 = {"type": "qa", "category": "页面", "front": "Q", "back": "A", "source": "x:1-2"}
        card2 = plan_cards.build_card(a2, chunk, "2026-12-28 10:00", "未分类")
        for k in ("page", "page_aspect", "page_analysis_ref"):
            self.assertNotIn(k, card2)


if __name__ == "__main__":
    unittest.main()