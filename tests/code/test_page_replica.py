#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""页面静态复刻（page_mock）与页面图来源校验回归测试。

覆盖：
  - 五端（web/h5/miniprogram/android/ios）渲染：非空白、尺寸=视口+标识条、HTML 无脚本/外链、报告哈希一致；
  - 浏览器层阻断网络：本地计数 HTTP 服务收到 0 个请求；
  - 来源证据：文案不在源码必须失败；sample_texts 可通过且进报告；截图失败不写回卡片、不留半成品；
  - 来源防混：page_mock 写成实拍必失败；缺图 / 改哈希 / 清单与报告不一致 / 图不属于选中页必失败；旧专题豁免可用；
  - 页面扫描：Vue / WXML / Android layout+Activity / iOS XIB+VC / SwiftUI，排除第三方与组件目录；
  - delivery：代码解读交付缺 plan/pages.json 被拒；审核简报有页面图计数。

不联网、不装依赖、不启动后端；本机没有可用 Chrome 时渲染类用例自动跳过。
"""

import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(SKILL, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import browser_shot  # noqa: E402
import check_cards  # noqa: E402
import code_scan  # noqa: E402
import delivery  # noqa: E402
import page_replica  # noqa: E402
import page_shots  # noqa: E402
import page_source_html  # noqa: E402

HAS_CHROME = browser_shot.which_chrome() is not None
BASE = "src/page.vue"
CAP_MOCK = "页面复刻（静态）：示例页"


def write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(obj, (bytes, bytearray)):
        path.write_bytes(obj)
    elif isinstance(obj, str):
        path.write_text(obj, encoding="utf-8")
    else:
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def run_main(argv):
    """跑 page_replica.main，收集 stdout/stderr 与返回码。"""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = page_replica.main(argv)
    return rc, out.getvalue(), err.getvalue()


def run_check(cards_path, *extra):
    return check_cards.check(["--cards", str(cards_path), "--allow-no-topic-image",
                              "--profile", "tech", *extra])


def codes(report):
    return [p.get("code") for p in report.get("problems", [])]


def base_card(**kw):
    card = {"type": "qa", "front": "登录页里手机号输入框下面是什么？",
            "back": "<ul><li>密码输入框</li><li>忘记密码入口</li></ul>",
            "category": "页面", "source": "src/page.vue:1-6（2026-12-26 18:00）"}
    card.update(kw)
    return card


# --------------------------------------------------------------------------- 夹具
VUE_SRC = """<template>
  <view class="page">
    <view class="title">企业服务</view>
    <view class="tab">政策推荐</view><view class="tab">政策匹配</view>
    <view class="search">搜索政策</view>
    <view class="empty">暂无申报记录</view>
    <view class="btn">立即申报</view>
  </view>
</template>
"""

SAMPLE_PLAN_PAGE = {
    "name": "h5-demo", "platform": "h5", "title": "企业服务页", "state": "empty",
    "capture_kind": "page_mock", "selected": True, "viewport": [390, 844],
    "caption": CAP_MOCK,
    "sources": [{"file": BASE, "lines": "1-9"}],
    "sample_texts": [],
    "blocks": [
        {"type": "navbar", "title": "企业服务", "back": True},
        {"type": "tabs", "items": ["政策推荐", "政策匹配"], "active": 0},
        {"type": "empty", "title": "暂无申报记录", "desc": "企业服务"},
        {"type": "buttons", "items": [{"label": "立即申报", "kind": "primary"}]},
    ],
}


def make_single_page_topic(tmp):
    """最小专题：源码 + plan + cards + gen/figs/pages，已完成一次静态复刻挂卡。"""
    root = Path(tmp)
    write(root / "src/page.vue", VUE_SRC)
    page = dict(SAMPLE_PLAN_PAGE, cards=[1])
    write(root / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [page]})
    write(root / "gen/cards.json", {"title": "页面回归", "deck": "页面回归", "deck_id": 1800000000100,
                                    "cards": [base_card()]})
    out = root / "gen/figs/pages"
    rc, so, se = run_main(["render", "--plan", str(root / "plan/pages.json"), "--out", str(out),
                           "--attach", str(root / "gen/cards.json"), "--image-prefix", "figs/pages/",
                           "--no-contact-sheet"])
    assert rc == 0, se
    return root, out


# --------------------------------------------------------------------------- 五端渲染
def five_platform_project(root):
    code = Path(root) / "code"
    write(code / "web/src/views/layout/Layout.vue",
          """<template><div class="layout"><div class="logo">宁企通</div>
          <div class="menu">首页 政策 服务</div><div class="user">登录</div></div></template>""")
    write(code / "web/src/views/welcome/welcome.vue",
          """<template><div><h1>导航助手</h1><p>您好，我是宁企通智能助手</p>
          <div class="hot">热门事项</div><div class="more">查看更多</div>
          <li>高新技术企业认定</li><li>惠企政策查询</li></div></template>""")
    write(code / "h5/src/pages/policy/policy_index.vue",
          """<template><div><div class="tab">政策推荐</div><div class="tab">政策匹配</div>
          <input placeholder="搜索政策" /><div class="chip">综合</div><div class="chip">国家</div>
          <div class="card">苏州市专精特新企业奖励政策</div>
          <div class="card">江苏省高新技术企业培育资金</div>
          <div class="empty">暂无政策数据</div><div class="empty">换个关键词试试</div></div></template>""")
    write(code / "mp/app.json", '{"pages": ["pages/index/index", "pages/mine/index"]}')
    write(code / "mp/pages/index/index.wxml",
          """<view class="index"><text>宁企通</text><input placeholder="搜索服务" />
          <view class="grid"><text>企业开办</text><text>惠企政策</text><text>人才服务</text></view>
          <view class="tabbar"><text>首页</text><text>办事</text><text>消息</text><text>我的</text></view></view>""")
    write(code / "mp/pages/index/index.js", "Page({ data: {} })")
    write(code / "and/res/layout/citypass_activity_login.xml",
          """<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android">
          <TextView android:text="@string/login_title" /><TextView android:text="@string/cst_login_account" />
          <EditText android:hint="@string/open_phone_hint" />
          <Button android:text="@string/cst_login_register" /></LinearLayout>""")
    write(code / "and/res/values/strings.xml",
          """<resources><string name="login_title">登录</string><string name="open_phone_hint">请输入手机号</string>
          <string name="cst_login_register">立即注册</string>
          <string name="cst_login_account">账号</string></resources>""")
    write(code / "and/java/com/demo/LoginActivity.java",
          "public class LoginActivity extends Activity { void onCreate(){ setContentView(R.layout.citypass_activity_login); } }")
    write(code / "ios/NQTPersonalCenterViewController.xib",
          """<document><scenes><scene><objects><label text="个人中心"/><button title="我的申报"/>
          <label text="企业信息"/><cell text="消息通知"/></objects></scene></scenes></document>""")
    write(code / "ios/NQTPersonalCenterViewController.swift",
          "class NQTPersonalCenterViewController: UIViewController {}")
    write(code / "ios/HomeView.swift",
          'import SwiftUI\nstruct HomeView: View { var body: some View { Text("首页") } }\n')
    # 第三方/示例/组件目录：不应进候选
    write(code / "node_modules/pkg/views/third/index.vue", "<template><div>第三方</div></template>")
    write(code / "examples/demo/views/demo/index.vue", "<template><div>示例</div></template>")
    write(code / "web/src/components/Widget.vue", "<template><div>组件</div></template>")
    write(code / "mp/pages/components/tips/index.wxml", "<view>组件</view>")
    return code


def five_pages_plan(code):
    def lc(rel):
        text = (Path(code) / rel).read_text(encoding="utf-8")
        return "1-%d" % len(text.split("\n"))

    return {
        "schema": page_replica.SCHEMA, "root": str(code), "pages": [
            {"name": "web-welcome", "platform": "web", "title": "导航助手欢迎页", "selected": True,
             "capture_kind": "page_mock", "viewport": [1440, 900], "caption": "页面复刻（静态）：导航助手欢迎页",
             "sources": [{"file": "web/src/views/welcome/welcome.vue", "lines": lc("web/src/views/welcome/welcome.vue"), "role": "page"},
                         {"file": "web/src/views/layout/Layout.vue", "lines": lc("web/src/views/layout/Layout.vue"), "role": "shell"}],
             "sample_texts": [],
             "blocks": [
                 {"type": "sidebar", "title": "宁企通", "items": ["首页", "政策", "服务"]},
                 {"type": "navbar", "title": "导航助手", "items": ["首页", "政策", "服务"], "right": "登录"},
                 {"type": "banner", "title": "您好，我是宁企通智能助手", "subtitle": "热门事项"},
                 {"type": "section", "title": "热门事项", "more": "查看更多"},
                 {"type": "cards", "items": [{"title": "高新技术企业认定"}, {"title": "惠企政策查询"}]},
             ]},
            {"name": "h5-policy-full", "platform": "h5", "title": "政策超市（有数据）", "state": "data", "selected": True,
             "capture_kind": "page_mock", "viewport": [390, 844], "caption": "页面复刻（静态）：政策超市有数据",
             "sources": [{"file": "h5/src/pages/policy/policy_index.vue", "lines": lc("h5/src/pages/policy/policy_index.vue")}],
             "sample_texts": [],
             "blocks": [
                 {"type": "tabs", "items": ["政策推荐", "政策匹配"], "active": 0},
                 {"type": "search", "placeholder": "搜索政策"},
                 {"type": "filters", "items": ["综合", "国家"]},
                 {"type": "cards", "items": [{"title": "苏州市专精特新企业奖励政策"}, {"title": "江苏省高新技术企业培育资金"}]},
             ]},
            {"name": "h5-policy-empty", "platform": "h5", "title": "政策超市（空态）", "state": "empty", "selected": True,
             "capture_kind": "page_mock", "viewport": [390, 844], "caption": "页面复刻（静态）：政策超市空态",
             "sources": [{"file": "h5/src/pages/policy/policy_index.vue", "lines": lc("h5/src/pages/policy/policy_index.vue")}],
             "sample_texts": [], "blocks": [{"type": "empty", "title": "暂无政策数据", "desc": "换个关键词试试"}]},
            {"name": "mp-index", "platform": "miniprogram", "title": "小程序首页", "selected": True,
             "capture_kind": "page_mock", "viewport": [375, 812], "caption": "页面复刻（静态）：小程序首页",
             "sources": [{"file": "mp/pages/index/index.wxml", "lines": lc("mp/pages/index/index.wxml")}],
             "sample_texts": [],
             "blocks": [
                 {"type": "navbar", "title": "宁企通"},
                 {"type": "search", "placeholder": "搜索服务"},
                 {"type": "grid", "cols": 3, "items": [{"label": "企业开办"}, {"label": "惠企政策"}, {"label": "人才服务"}]},
                 {"type": "tabbar", "items": ["首页", "办事", "消息", "我的"], "active": 0},
             ]},
            {"name": "android-login", "platform": "android", "title": "登录页", "selected": True,
             "capture_kind": "page_mock", "viewport": [360, 800], "caption": "页面复刻（静态）：Android 登录页",
             "sources": [{"file": "and/res/layout/citypass_activity_login.xml", "lines": lc("and/res/layout/citypass_activity_login.xml")},
                         {"file": "and/res/values/strings.xml", "lines": lc("and/res/values/strings.xml"), "role": "strings"}],
             "sample_texts": [],
             "blocks": [
                 {"type": "navbar", "title": "登录", "back": True},
                 {"type": "form", "fields": [{"label": "账号", "placeholder": "请输入手机号"}]},
                 {"type": "buttons", "items": [{"label": "立即注册", "kind": "primary"}]},
             ]},
            {"name": "ios-mine", "platform": "ios", "title": "个人中心", "selected": True,
             "capture_kind": "page_mock", "viewport": [375, 812], "caption": "页面复刻（静态）：iOS 个人中心",
             "sources": [{"file": "ios/NQTPersonalCenterViewController.xib", "lines": lc("ios/NQTPersonalCenterViewController.xib")}],
             "sample_texts": [],
             "blocks": [
                 {"type": "navbar", "title": "个人中心"},
                 {"type": "list", "items": [{"label": "我的申报", "arrow": True}, {"label": "企业信息", "arrow": True},
                                            {"label": "消息通知", "arrow": True}]},
             ]},
        ]}


@unittest.skipUnless(HAS_CHROME, "本机没有可用 Chrome/Chromium/Edge")
class TestFivePlatformsRender(unittest.TestCase):
    def test_five_platforms_render_offline_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = five_platform_project(tmp)
            plan = five_pages_plan(code)
            plan_path = Path(tmp) / "plan/pages.json"
            write(plan_path, plan)
            out = Path(tmp) / "out"
            rc, so, se = run_main(["render", "--plan", str(plan_path), "--out", str(out)])
            self.assertEqual(rc, 0, se)
            rep = json.loads((out / "_report.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["capture_kind"], "page_mock")
            self.assertEqual(rep["label_bar"], page_replica.LABEL_TEXT)
            self.assertEqual(rep["schema"], page_replica.REPORT_SCHEMA)
            self.assertEqual(len(rep["shots"]), 6)
            by = {s["name"]: s for s in rep["shots"]}
            for s in rep["shots"]:
                name = s["name"]
                html = (out / (name + ".html")).read_text(encoding="utf-8")
                png = out / (name + ".png")
                self.assertTrue(png.is_file() and png.stat().st_size > 1000, name)
                # HTML 无脚本 / 外链
                self.assertNotIn("<script", html.lower(), name)
                self.assertNotIn("http://", html, name)
                self.assertNotIn("https://", html, name)
                self.assertNotIn("@import", html, name)
                self.assertIn(page_replica.LABEL_TEXT, html, name)
                # 报告字段与哈希一致
                self.assertEqual(s["status"], "ok")
                self.assertEqual(s["capture_kind"], "page_mock")
                self.assertEqual(s["png_sha256"], browser_shot.file_sha256(str(png)), name)
                self.assertEqual(s["html_sha256"], browser_shot.file_sha256(str(out / (name + ".html"))), name)
                self.assertTrue(s["caption"].startswith(page_replica.CAPTION_MOCK_PREFIX), name)
                self.assertTrue(s["sources"], name)
                # 尺寸 = 视口 + 顶部标识条
                self.assertEqual(s["size"][0], s["viewport"][0], name)
                self.assertEqual(s["size"][1], s["viewport"][1] + page_replica.LABEL_BAR_H, name)
                # 非空白
                blank, _detail = browser_shot.is_blank_image(str(png))
                self.assertFalse(blank, name)
                self.assertTrue(s.get("network_blocked"), name)
                # 来源行号可读、哈希真实
                for src in s["sources"]:
                    fp = code / src["file"]
                    self.assertTrue(fp.is_file(), src)
                    self.assertEqual(src["sha256"], browser_shot.file_sha256(str(fp)))
            self.assertEqual(by["h5-policy-full"]["state"], "data")
            self.assertEqual(by["h5-policy-empty"]["state"], "empty")
            self.assertTrue((out / "_report.md").is_file())
            self.assertTrue((out / "_contact-sheet.jpg").is_file())
            md = (out / "_report.md").read_text(encoding="utf-8")
            self.assertIn("page_mock 静态复刻", md)
            self.assertIn("示例文案", md)

    def test_network_requests_are_blocked_at_browser_level(self):
        class Counter(BaseHTTPRequestHandler):
            hits = 0

            def do_GET(self):  # noqa: N802
                Counter.hits += 1
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.end_headers()
                self.wfile.write(b"x")

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), Counter)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                html = Path(tmp) / "ext.html"
                html.write_text(
                    "<!DOCTYPE html><html><body><h1>外链测试</h1>"
                    "<img src='http://127.0.0.1:%d/pixel.png'>"
                    "<link rel='stylesheet' href='http://127.0.0.1:%d/a.css'></body></html>" % (port, port),
                    encoding="utf-8")
                out = Path(tmp) / "shot.png"
                info = browser_shot.capture_html(html, out, 400, 300)
                self.assertTrue(out.is_file() and out.stat().st_size > 100)
                self.assertTrue(info.get("network_blocked"))
                self.assertEqual(Counter.hits, 0, "浏览器层没有阻断 HTTP 请求")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_audit_offline_html_rejects_unsafe_markup(self):
        self.assertEqual(browser_shot.audit_offline_html("<div class='a'>纯文本</div>"), [])
        for bad in ("<script>alert(1)</script>", '<img src="https://cdn.x/y.png">',
                    '<link rel="stylesheet" href="https://x/a.css">', '<div style="background:url(http://a/b)"></div>',
                    '<style>@import "a.css";</style>', '<div onclick="x()">a</div>', '<iframe src="a.html"></iframe>'):
            self.assertTrue(browser_shot.audit_offline_html(bad), bad)


# --------------------------------------------------------------------------- 来源证据
class TestSourceEvidence(unittest.TestCase):
    def _topic(self, tmp, page_overrides=None):
        root = Path(tmp)
        write(root / "src/page.vue", VUE_SRC)
        page = dict(SAMPLE_PLAN_PAGE)
        page.update(page_overrides or {})
        write(root / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [page]})
        return root, root / "plan/pages.json"

    def test_text_not_in_source_fails_without_side_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, plan = self._topic(tmp, {"blocks": [{"type": "text", "text": "自编的业务结论"}]})
            write(root / "gen/cards.json", {"cards": [base_card()]})
            before = (root / "gen/cards.json").read_text(encoding="utf-8")
            out = root / "gen/figs/pages"
            rc, so, se = run_main(["render", "--plan", str(plan), "--out", str(out),
                                   "--attach", str(root / "gen/cards.json")])
            self.assertEqual(rc, 1)
            self.assertIn("自编的业务结论", se)
            self.assertEqual((root / "gen/cards.json").read_text(encoding="utf-8"), before)
            self.assertFalse(out.exists() and any(out.glob("*.png")))

    def test_sample_texts_pass_and_are_reported(self):
        if not HAS_CHROME:
            self.skipTest("无 Chrome")
        with tempfile.TemporaryDirectory() as tmp:
            page = dict(SAMPLE_PLAN_PAGE, sample_texts=["苏州市示例科技有限公司"],
                        blocks=[{"type": "navbar", "title": "企业服务"},
                                {"type": "cards", "items": [{"title": "苏州市示例科技有限公司"}]},
                                {"type": "text", "text": "暂无申报记录"}])
            root, plan = self._topic(tmp, page)
            out = root / "figs/pages"
            rc, so, se = run_main(["render", "--plan", str(plan), "--out", str(out), "--no-contact-sheet"])
            self.assertEqual(rc, 0, se)
            rep = json.loads((out / "_report.json").read_text(encoding="utf-8"))
            shot = rep["shots"][0]
            self.assertEqual(shot["sample_texts"], ["苏州市示例科技有限公司"])
            self.assertEqual(shot["sample_texts_used"], ["苏州市示例科技有限公司"])
            self.assertIn("苏州市示例科技有限公司", (out / "h5-demo.html").read_text(encoding="utf-8"))

    def test_composite_template_text_with_sample_value_passes(self):
        """源码模板 + 示例值拼出的文案（如「发布部门：{{ dept }}」）：模板段在源码、数据段在 sample_texts 即可通过。"""
        if not HAS_CHROME:
            self.skipTest("无 Chrome")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "src/list.vue",
                  "<template><div><b>企业服务</b><span>发布部门：{{ dept }}</span></div></template>")
            page = dict(SAMPLE_PLAN_PAGE, name="h5-composite", caption="页面复刻（静态）：企业服务",
                        sources=[{"file": "src/list.vue", "lines": "1"}],
                        sample_texts=["示例科技"],
                        blocks=[{"type": "cards", "items": [{"title": "企业服务", "subtitle": "发布部门：示例科技"}]}])
            write(root / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [page]})
            out = root / "figs/pages"
            rc, so, se = run_main(["render", "--plan", str(root / "plan/pages.json"), "--out", str(out), "--no-contact-sheet"])
            self.assertEqual(rc, 0, se)
            rep = json.loads((out / "_report.json").read_text(encoding="utf-8"))
            shot = rep["shots"][0]
            self.assertEqual(shot["sources"][0]["lines"], "1-1")  # 单行在报告里规整成 a-b
            self.assertEqual(shot["sample_texts_used"], ["示例科技"])

    def test_single_line_spec_normalized_for_source_compare(self):
        self.assertEqual(check_cards._norm_line_spec("94"), "94-94")
        self.assertEqual(check_cards._norm_line_spec(" 94 - 94 "), "94-94")
        self.assertEqual(check_cards._norm_line_spec("31-175"), "31-175")
        self.assertEqual(check_cards._norm_line_spec(""), "")

    def test_html_block_with_script_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, plan = self._topic(tmp, {"blocks": [
                {"type": "html", "html": "<div>企业服务</div><script>bad()</script>", "texts": ["企业服务"]}]})
            rc, so, se = run_main(["render", "--plan", str(plan), "--out", str(root / "out")])
            self.assertEqual(rc, 1)
            self.assertIn("离线", se)

    def test_missing_source_file_or_bad_lines_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, plan = self._topic(tmp, {"sources": [{"file": "src/nope.vue", "lines": "1-3"}]})
            rc, so, se = run_main(["render", "--plan", str(plan), "--out", str(root / "out")])
            self.assertEqual(rc, 1)
            self.assertIn("源码文件不存在", se)
            root2 = Path(tmp) / "b"
            write(root2 / "src/page.vue", VUE_SRC)
            write(root2 / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [
                dict(SAMPLE_PLAN_PAGE, sources=[{"file": BASE, "lines": "1-999"}])]})
            rc, so, se = run_main(["render", "--plan", str(root2 / "plan/pages.json"), "--out", str(root2 / "out")])
            self.assertEqual(rc, 1)
            self.assertIn("越界", se)

    def test_caption_must_not_claim_live(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, plan = self._topic(tmp, {"caption": "页面复刻（静态）：企业服务（实拍）"})
            rc, so, se = run_main(["render", "--plan", str(plan), "--out", str(root / "out")])
            self.assertEqual(rc, 1)
            self.assertIn("实拍", se)
        with tempfile.TemporaryDirectory() as tmp:
            root, plan = self._topic(tmp, {"caption": "企业服务页"})
            rc, so, se = run_main(["render", "--plan", str(plan), "--out", str(root / "out")])
            self.assertEqual(rc, 1)
            self.assertIn(page_replica.CAPTION_MOCK_PREFIX, se)

    def test_screenshot_failure_does_not_write_cards_or_partial_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, plan = self._topic(tmp, {"cards": [1]})
            write(root / "gen/cards.json", {"cards": [base_card()]})
            before = (root / "gen/cards.json").read_text(encoding="utf-8")
            out = root / "gen/figs/pages"
            with mock.patch.object(browser_shot, "capture_html", side_effect=RuntimeError("chrome_screenshot_failed: boom")):
                rc, so, se = run_main(["render", "--plan", str(plan), "--out", str(out),
                                       "--attach", str(root / "gen/cards.json")])
            self.assertEqual(rc, 1)
            self.assertIn("截图失败", se)
            self.assertEqual((root / "gen/cards.json").read_text(encoding="utf-8"), before)
            self.assertFalse(list(out.glob("*.png")) if out.exists() else [])
            self.assertFalse(list(out.glob(".staging-*")) if out.exists() else [])

    def test_blank_page_is_rejected(self):
        if not HAS_CHROME:
            self.skipTest("无 Chrome")
        with tempfile.TemporaryDirectory() as tmp:
            root, plan = self._topic(tmp)
            with mock.patch.object(browser_shot, "is_blank_image", return_value=(True, {"content_ratio": 0.0})):
                rc, so, se = run_main(["render", "--plan", str(plan), "--out", str(root / "out")])
            self.assertEqual(rc, 1)
            self.assertIn("空白图", se)
            self.assertFalse((root / "out/h5-demo.png").exists())


# --------------------------------------------------------------------------- 来源防混与卡检
@unittest.skipUnless(HAS_CHROME, "本机没有可用 Chrome/Chromium/Edge")
class TestOriginGuard(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root, self.pages_dir = make_single_page_topic(self._tmp.name)
        self.cards = self.root / "gen/cards.json"
        self.report = self.pages_dir / "_report.json"

    def _edit_cards(self, fn):
        data = json.loads(self.cards.read_text(encoding="utf-8"))
        fn(data)
        write(self.cards, data)

    def test_happy_path_passes(self):
        rep = run_check(self.cards)
        self.assertTrue(rep["ok"], codes(rep))
        self.assertEqual(rep["image_origins"].get("page_mock"), 1)
        ps = rep["page_shots"]
        self.assertEqual((ps["selected"], ps["ok"], ps["referenced"]), (1, 1, 1))
        self.assertEqual(ps["by_origin"], {"page_live": 0, "page_mock": 1})
        card = json.loads(self.cards.read_text(encoding="utf-8"))["cards"][0]
        self.assertEqual(card["image_origin"], "page_mock")
        self.assertEqual(card["image"], "figs/pages/h5-demo.png")
        self.assertTrue(card["image_caption"].startswith(page_replica.CAPTION_MOCK_PREFIX))

    def test_mock_marked_as_live_is_rejected(self):
        def flip(d):
            d["cards"][0]["image_origin"] = "page_live"
            d["cards"][0]["image_caption"] = "页面实拍：企业服务页"
        self._edit_cards(flip)
        rep = run_check(self.cards)
        self.assertFalse(rep["ok"])
        self.assertIn("page_origin_conflict", codes(rep))
        self.assertTrue(all(p["code"] == "page_origin_conflict" for p in rep["problems"]))

    def test_mock_caption_claiming_live_is_rejected(self):
        self._edit_cards(lambda d: d["cards"][0].__setitem__("image_caption", "页面复刻（静态）：企业服务（真机截图）"))
        rep = run_check(self.cards)
        self.assertFalse(rep["ok"])
        self.assertIn("page_caption_mismatch", codes(rep))

    def test_missing_image_is_rejected(self):
        os.remove(self.pages_dir / "h5-demo.png")
        rep = run_check(self.cards)
        self.assertFalse(rep["ok"])
        self.assertIn("page_shot_file_missing", codes(rep))

    def test_tampered_hash_is_rejected(self):
        data = json.loads(self.report.read_text(encoding="utf-8"))
        data["shots"][0]["png_sha256"] = "0" * 64
        write(self.report, data)
        rep = run_check(self.cards)
        self.assertFalse(rep["ok"])
        self.assertIn("page_hash_mismatch", codes(rep))

    def test_plan_report_source_mismatch_is_rejected(self):
        plan_path = self.root / "plan/pages.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["pages"][0]["sources"][0]["lines"] = "1-4"
        write(plan_path, plan)
        rep = run_check(self.cards)
        self.assertFalse(rep["ok"])
        self.assertIn("page_source_mismatch", codes(rep))

    def test_source_file_missing_is_rejected(self):
        os.remove(self.root / "src/page.vue")
        rep = run_check(self.cards)
        self.assertFalse(rep["ok"])
        self.assertIn("page_source_missing", codes(rep))

    def test_card_image_not_belonging_to_selected_page_is_rejected(self):
        def swap(d):
            d["cards"][0]["image_caption"] = "页面复刻（静态）：另一页（看起来像）"
            d["cards"][0]["image"] = "figs/pages/other-page.png"
        self._edit_cards(swap)
        write(self.pages_dir / "other-page.png", b"\x89PNG\r\n\x1a\n" + b"0" * 200)
        rep = run_check(self.cards)
        self.assertFalse(rep["ok"])
        self.assertIn("page_image_not_in_plan", codes(rep))

    def test_unreferenced_selected_page_is_rejected(self):
        self._edit_cards(lambda d: d["cards"].append(dict(base_card(), front="第二张：页面不再配图？")))
        # 让两张卡都不引用页面图
        def clear(d):
            for c in d["cards"]:
                c.pop("image", None)
                c.pop("image_caption", None)
                c.pop("image_origin", None)
                c.pop("image_scope", None)
        self._edit_cards(clear)
        rep = run_check(self.cards)
        self.assertFalse(rep["ok"])
        self.assertIn("page_shot_unreferenced", codes(rep))

    def test_empty_plan_requires_reason(self):
        plan_path = self.root / "plan/pages.json"
        write(plan_path, {"schema": page_replica.SCHEMA, "root": "..", "pages": []})
        rep = run_check(self.cards)
        self.assertFalse(rep["ok"])
        self.assertIn("page_plan_empty_no_reason", codes(rep))
        write(plan_path, {"schema": page_replica.SCHEMA, "root": "..", "pages": [],
                          "reason": "纯后端工程，无前端页面"})
        rep = run_check(self.cards)
        self.assertTrue(rep["ok"], codes(rep))


class TestOriginGuardNoChrome(unittest.TestCase):
    def test_legacy_topic_exemption(self):
        """旧专题：plan 存在但还没有任何页面图/报告 → 默认拦，--allow-missing-page-shots 放行。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "src/page.vue", VUE_SRC)
            write(root / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [SAMPLE_PLAN_PAGE]})
            write(root / "gen/cards.json", {"title": "旧专题", "deck": "旧专题", "cards": [base_card()]})
            rep = run_check(root / "gen/cards.json")
            self.assertFalse(rep["ok"])
            self.assertIn("page_report_missing", codes(rep))
            rep2 = run_check(root / "gen/cards.json", "--allow-missing-page-shots")
            self.assertTrue(rep2["ok"], codes(rep2))
            self.assertIn("page_report_missing", [w["code"] for w in rep2["warnings"]])
            self.assertTrue(rep2["page_shots"]["relaxed"])

    def test_legacy_exemption_still_blocks_origin_conflict(self):
        """放宽只降级缺失类；把静态复刻标成实拍仍要拦。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "src/page.vue", VUE_SRC)
            write(root / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [SAMPLE_PLAN_PAGE]})
            write(root / "gen/figs/pages/h5-demo.png", b"\x89PNG\r\n\x1a\n" + b"0" * 100)
            write(root / "gen/figs/pages/_report.json", {"capture_kind": "page_mock", "shots": [{
                "name": "h5-demo", "file": "h5-demo.png", "capture_kind": "page_mock", "status": "ok",
                "png_sha256": browser_shot.file_sha256(str(root / "gen/figs/pages/h5-demo.png")),
                "sources": [{"file": BASE, "lines": "1-9"}]}]})
            write(root / "gen/cards.json", {"title": "旧专题", "deck": "旧专题", "cards": [base_card(
                image="figs/pages/h5-demo.png", image_caption="页面实拍：企业服务页",
                image_origin="page_live", image_scope="card")]})
            rep = run_check(root / "gen/cards.json", "--allow-missing-page-shots")
            self.assertFalse(rep["ok"])
            self.assertIn("page_origin_conflict", codes(rep))

    def _write_code_map(self, root, candidates=None):
        write(root / "gen/code-map.json", {
            "page_candidates": (candidates if candidates is not None
                                else [{"platform": "web", "page_file": "web/src/views/order/index.vue", "score": 30}]),
            "page_candidate_counts": {"web": 1} if candidates is None else {},
            "frontend_pages": {"has_pages": bool(candidates is None), "candidate_count": 1 if candidates is None else 0},
        })

    def test_code_map_frontend_candidates_without_plan_rejected(self):
        """code-map 有前端页面候选但连 pages.json 都没有：前端代码工程必须含页面截图。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "gen/cards.json", {"title": "前端回归", "deck": "前端回归", "cards": [base_card()]})
            self._write_code_map(root)
            rep = run_check(root / "gen/cards.json")
            self.assertFalse(rep["ok"])
            self.assertIn("page_plan_missing", codes(rep))
            self.assertEqual(rep["page_shots"]["frontend_candidates"], 1)
            rep2 = run_check(root / "gen/cards.json", "--allow-missing-page-shots")
            self.assertTrue(rep2["ok"], codes(rep2))
            self.assertIn("page_plan_missing", [w["code"] for w in rep2["warnings"]])

    def test_code_map_frontend_candidates_with_empty_plan_rejected(self):
        """清单存在但 selected 为空（哪怕写了 reason）：只要 code-map 有页面候选就拦。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "gen/cards.json", {"title": "前端回归", "deck": "前端回归", "cards": [base_card()]})
            write(root / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [],
                                             "reason": "本次只讲后端接口，无前端页面"})
            self._write_code_map(root)
            rep = run_check(root / "gen/cards.json")
            self.assertFalse(rep["ok"])
            self.assertIn("page_plan_empty_despite_frontend", codes(rep))
            rep2 = run_check(root / "gen/cards.json", "--allow-missing-page-shots")
            self.assertTrue(rep2["ok"], codes(rep2))
            self.assertIn("page_plan_empty_despite_frontend", [w["code"] for w in rep2["warnings"]])

    def test_empty_plan_allowed_when_code_map_has_no_frontend_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "gen/cards.json", {"title": "后端回归", "deck": "后端回归", "cards": [base_card()]})
            write(root / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [],
                                             "reason": "纯后端接口工程，无前端页面"})
            self._write_code_map(root, candidates=[])
            rep = run_check(root / "gen/cards.json")
            self.assertTrue(rep["ok"], codes(rep))
            self.assertEqual(rep["page_shots"]["frontend_candidates"], 0)


# --------------------------------------------------------------------------- 页面扫描
class TestPageScan(unittest.TestCase):
    def test_scan_pages_multiplatform_and_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = five_platform_project(tmp)
            res = code_scan.scan_pages(str(code))
            by_plat = {}
            for c in res["candidates"]:
                by_plat.setdefault(c["platform"], []).append(c)
            self.assertEqual(set(by_plat), {"web", "h5", "miniprogram", "android", "ios"})
            files = [c["page_file"] for c in res["candidates"]]
            # 第三方 / 示例 / 组件目录不进候选
            for bad in ("node_modules", "examples/", "components/"):
                self.assertFalse(any(bad in f for f in files), bad)
            web = [c for c in by_plat["web"] if c["page_file"].endswith("views/welcome/welcome.vue")]
            self.assertEqual(len(web), 1)
            self.assertEqual(web[0]["kind"], "vue")
            h5 = [c for c in by_plat["h5"] if c["page_file"].endswith("pages/policy/policy_index.vue")]
            self.assertEqual(len(h5), 1)
            self.assertEqual(h5[0]["title"], "policy_index")
            self.assertEqual(h5[0]["route"], "/policy/policy_index")
            mp = [c for c in by_plat["miniprogram"] if c["page_file"].endswith("pages/index/index.wxml")][0]
            self.assertEqual(mp["route"], "/pages/index/index")
            self.assertIn("mp/pages/index/index.js", mp["related_files"])
            andr = by_plat["android"][0]
            self.assertEqual(andr["page_file"], "and/res/layout/citypass_activity_login.xml")
            self.assertIn("and/java/com/demo/LoginActivity.java", andr["related_files"])
            self.assertIn("and/res/values/strings.xml", andr["related_files"])
            self.assertEqual(andr["route"], "LoginActivity")
            ios = by_plat["ios"]
            xib = [c for c in ios if c["page_file"].endswith(".xib")][0]
            self.assertEqual(xib["kind"], "ios-xib")
            self.assertIn("ios/NQTPersonalCenterViewController.swift", xib["related_files"])
            swiftui = [c for c in ios if c["kind"] == "swiftui"]
            self.assertEqual([c["title"] for c in swiftui], ["HomeView"])
            # scan() 主结果也带上页面候选
            scanned = code_scan.scan(str(code), "页面测试", 800, 256, 1800000000100)
            self.assertIn("page_candidates", scanned)
            self.assertGreaterEqual(scanned["page_candidate_counts"].get("web", 0), 1)

    def test_plan_selects_one_per_platform_and_marks_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = five_platform_project(tmp)
            out = Path(tmp) / "topic/plan/pages.json"
            rc, so, se = run_main(["plan", "--root", str(code), "--out", str(out), "--per-platform", "1"])
            self.assertEqual(rc, 0, se)
            plan = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(plan["schema"], page_replica.SCHEMA)
            self.assertEqual(plan["root"], "../../code")
            selected = [p for p in plan["pages"] if p["selected"]]
            self.assertEqual(sorted(p["platform"] for p in selected),
                             ["android", "h5", "ios", "miniprogram", "web"])
            for p in plan["pages"]:
                if p["selected"]:
                    self.assertEqual(p["capture_kind"], "page_mock")
                    self.assertTrue(p["caption"].startswith(page_replica.CAPTION_MOCK_PREFIX))
                    self.assertTrue(p["sources"] and p["sources"][0]["file"])
                else:
                    self.assertTrue(p["reason"])
            # 清单可被 render 的校验器读通（blocks 为空 -> 报「blocks 为空」而不是清单错误）
            rc2, so2, se2 = run_main(["render", "--plan", str(out), "--out", str(Path(tmp) / "o")])
            self.assertEqual(rc2, 1)
            self.assertIn("blocks 为空", se2)

    def test_plan_on_project_without_pages_writes_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "pom.xml", "<project/>")
            write(Path(tmp) / "src/main/java/A.java", "class A {}")
            out = Path(tmp) / "plan/pages.json"
            rc, so, se = run_main(["plan", "--root", tmp, "--out", str(out)])
            self.assertEqual(rc, 0, se)
            plan = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(plan["pages"], [])
            self.assertTrue(plan.get("reason"))

    def test_scan_pages_detects_html_pages_and_skips_shells_bundles_docs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "web/index.html",
                  "<!DOCTYPE html><html><head><title>订单管理</title>"
                  "<link rel='stylesheet' href='css/app.css'></head><body>"
                  "<nav><a href='index.html'>首页</a><a href='list.html'>订单</a></nav>"
                  "<table><tr><td>订单号</td><td>状态</td></tr></table>"
                  "<button>查询</button></body></html>")
            write(root / "web/css/app.css", ".top{display:flex}")
            write(root / "web/list.html",
                  "<html><body><nav><a href='index.html'>首页</a><a href='list.html'>订单</a></nav>"
                  "<form><input placeholder='关键词'><button>搜索</button></form>"
                  "<table><tr><td>订单号</td><td>客户名称</td><td>订单状态</td><td>下单时间</td></tr></table>"
                  "<section>订单列表</section></body></html>")
            # 挂载壳 / 打包产物 / 文档站 / 第三方目录：都不该进候选
            write(root / "web/public/index.html",
                  "<html><body><div id='app'></div><script src='/js/app.js'></script></body></html>")
            write(root / "web/bundle.html",
                  "<html><body><div id='root'></div><script type='module' crossorigin "
                  "src='/assets/index-a1b2c3d4.js'></script></body></html>")
            write(root / "docs/guide.html",
                  "<html><body><nav>目录</nav><ul><li><a href='a.html'>章节</a></li></ul>"
                  "<table><tr><td>说明</td></tr></table></body></html>")
            write(root / "node_modules/pkg/index.html", "<html><body><button>第三方</button></body></html>")
            res = code_scan.scan_pages(str(root))
            files = [c["page_file"] for c in res["candidates"] if c["platform"] == "web"]
            self.assertIn("web/index.html", files)
            self.assertIn("web/list.html", files)
            self.assertNotIn("web/public/index.html", files)
            self.assertNotIn("web/bundle.html", files)
            self.assertFalse(any("docs/" in f or "node_modules" in f for f in files), files)
            idx = [c for c in res["candidates"] if c["page_file"] == "web/index.html"][0]
            self.assertEqual(idx["kind"], "html")
            self.assertEqual(idx["title"], "订单管理")
            self.assertIn("web/css/app.css", idx["related_files"])
            scanned = code_scan.scan(str(root), "HTML页面测试", 800, 256, 1800000000100)
            self.assertTrue(scanned["frontend_pages"]["has_pages"])
            self.assertGreaterEqual(scanned["frontend_pages"]["by_platform"].get("web", 0), 2)


# --------------------------------------------------------------------------- source_html 源码直出
VUE_LIST_SRC = """<template>
  <div class="page">
    <h2 class="title">订单列表</h2>
    <div v-if="loading" class="loading">加载中</div>
    <ul v-else class="list">
      <li v-for="(row, i) in rows" :key="row.id" class="row" :class="{active: row.active}">
        <span class="name">{{ row.name }}</span>
        <span class="st" v-show="row.active">进行中</span>
      </li>
    </ul>
    <button class="btn" @click="submit">提交审核</button>
  </div>
</template>
<style scoped>
.page { padding: 12px; }
.title { color: #333; font-size: 18px; }
.btn { width: 100%; height: 44px; }
</style>
"""


class TestSourceHtmlUnit(unittest.TestCase):
    def _render(self, tmp, rel, block, platform="h5", vp_w=390):
        ctx = page_replica.Ctx(platform)
        html = page_source_html.render_block(dict(block, file=rel), ctx, str(tmp), vp_w, platform)
        return html, ctx

    def test_vue_directives_interpolation_and_scoped_css(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "src/views/list.vue", VUE_LIST_SRC)
            html, ctx = self._render(tmp, "src/views/list.vue", {
                "data": {"loading": False, "rows": [
                    {"id": 1, "name": "示例订单A", "active": True},
                    {"id": 2, "name": "示例订单B", "active": False}]}})
            self.assertIn("订单列表", html)
            self.assertIn("示例订单A", html)
            self.assertIn('class="row active"', html)
            self.assertIn("进行中", html)
            self.assertNotIn("加载中", html)          # v-if=False 分支不渲染
            self.assertIn("<button", html)
            self.assertNotIn("onclick", html.lower())  # @click 被剥离
            self.assertNotIn("v-for", html)
            self.assertNotIn("{{", html)
            self.assertTrue(any(".page" in c for c in ctx.extra_css))
            self.assertEqual(ctx.source_parts[0]["kind"], "vue")
            self.assertEqual(ctx.source_parts[0]["part"], "template")
            texts = [t for t, _ in ctx.texts]
            self.assertIn("订单列表", texts)
            self.assertIn("示例订单A", texts)

    def test_wxml_wxss_and_static_html_and_jsx(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "mp/pages/order/index.wxml",
                  '<view class="page"><view class="tab">全部</view>'
                  '<view wx:if="{{empty}}" class="empty">暂无记录</view>'
                  '<view wx:else class="list"><view wx:for="{{items}}" wx:key="id" class="row">'
                  '<text>{{item.title}}</text></view></view>'
                  '<button class="btn" bindtap="go">新增</button></view>')
            write(root / "mp/pages/order/index.wxss", ".page{padding:24rpx}.row{font-size:28rpx}")
            html, ctx = self._render(tmp, "mp/pages/order/index.wxml", {
                "data": {"empty": False, "items": [{"id": 1, "title": "示例事项"}]}},
                platform="miniprogram", vp_w=375)
            self.assertIn("全部", html)
            self.assertIn("示例事项", html)
            self.assertIn("<button", html)
            self.assertNotIn("暂无记录", html)
            self.assertNotIn("wx:for", html)
            self.assertNotIn("bindtap", html)
            self.assertTrue(any("12.00px" in c for c in ctx.extra_css), ctx.extra_css)  # 24rpx→12px

            write(root / "web/pages/order.html",
                  '<!DOCTYPE html><html><head><title>订单管理</title>'
                  '<link rel="stylesheet" href="../css/app.css"><style>.x{color:red}</style>'
                  '<script>alert(1)</script></head><body>'
                  '<nav class="top"><a href="index.html">首页</a><a href="order.html">订单</a></nav>'
                  '<table><tr><td>订单号</td><td>状态</td></tr></table>'
                  '<button onclick="x()">查询</button><img src="a.png" alt="图标"></body></html>')
            write(root / "web/css/app.css",
                  "body{background:#f5f5f5}.top{display:flex}@import 'x.css';.bg{background:url(http://x/a.png)}")
            html, ctx = self._render(tmp, "web/pages/order.html", {}, platform="web", vp_w=1440)
            self.assertIn("订单号", html)
            self.assertIn("查询", html)
            self.assertNotIn("<script", html.lower())
            self.assertNotIn("onclick", html.lower())
            self.assertIn('class="src-img"', html)       # 图片走占位块，不引外链
            self.assertRegex(html, r'<img[^>]+class="src-img"[^>]+src="data:image/gif;base64,')
            self.assertNotIn('src="a.png"', html)
            self.assertEqual(ctx.source_parts[0]["kind"], "html")
            css = "\n".join(ctx.extra_css)
            self.assertIn(".src-page{background:#f5f5f5}", css)  # body 规则改写到画架内
            self.assertNotIn("@import", css)
            self.assertNotIn("http://", css)
            self.assertEqual(page_replica.browser_shot.audit_offline_html(html), [])

            write(root / "react/src/pages/OrderList.jsx",
                  'export default function OrderList() {\n'
                  '  const rows = [];\n'
                  '  return (\n'
                  '    <div className="page">\n'
                  '      <h2>订单列表</h2>\n'
                  '      {rows.map((row, i) => (\n'
                  '        <div key={row.id} className={row.active ? "row active" : "row"}>\n'
                  '          <span>{row.name}</span>\n'
                  '          {row.active && <em>进行中</em>}\n'
                  '        </div>\n'
                  '      ))}\n'
                  '      <button onClick={() => alert(1)}>提交</button>\n'
                  '    </div>\n'
                  '  );\n'
                  '}')
            html, ctx = self._render(tmp, "react/src/pages/OrderList.jsx", {
                "data": {"rows": [{"id": 1, "name": "示例A", "active": True},
                                  {"id": 2, "name": "示例B", "active": False}]}},
                platform="web", vp_w=1440)
            self.assertIn('class="row active"', html)
            self.assertIn("示例A", html)
            self.assertIn("进行中", html)
            self.assertNotIn("onclick", html.lower())
            self.assertEqual(html.count("进行中"), 1)   # active 才渲染
            self.assertEqual(ctx.source_parts[0]["kind"], "jsx")

    def test_unsupported_expr_or_missing_data_fails_with_blocks_hint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "src/page.vue",
                  '<template><div><p>{{ rows.filter(x => x.ok).length }} 条</p></div></template>')
            with self.assertRaises(page_source_html.SourceHtmlError) as cm:
                self._render(tmp, "src/page.vue", {"data": {"rows": []}})
            self.assertIn("blocks", str(cm.exception))
            write(root / "src/page2.vue",
                  '<template><div><p>{{ title }}</p></div></template>')
            with self.assertRaises(page_source_html.SourceHtmlError) as cm2:
                self._render(tmp, "src/page2.vue", {"data": {}})
            self.assertIn("data", str(cm2.exception))

    def test_scss_style_compiles_and_ignore_style_skips(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "src/page.vue",
                  '<template><div><p>企业服务</p></div></template>'
                  '<style lang="scss">$c: #333; .a { .b { color: $c; } }</style>')
            html, ctx = self._render(tmp, "src/page.vue", {})
            self.assertIn("企业服务", html)
            joined = "\n".join(ctx.extra_css)
            self.assertIn(".src-page .a .b", joined)
            self.assertIn("#333", joined)
            html2, ctx2 = self._render(tmp, "src/page.vue", {"ignore_style": True})
            self.assertIn("企业服务", html2)
            self.assertEqual(ctx2.extra_css, [])


class TestSourceHtmlEvidence(unittest.TestCase):
    def _page(self, **kw):
        page = {"name": "h5-orders", "platform": "h5", "title": "订单列表", "state": "data",
                "capture_kind": "page_mock", "selected": True, "viewport": [390, 844],
                "caption": "页面复刻（静态）：订单列表",
                "sources": [{"file": "src/views/list.vue", "lines": "1-17"}],
                "sample_texts": ["示例订单A"],
                "blocks": [{"type": "source_html", "file": "src/views/list.vue", "lines": "1-17",
                            "data": {"loading": False, "rows": [{"id": 1, "name": "示例订单A", "active": True}]}}]}
        page.update(kw)
        return page

    def _build(self, root, page):
        sources = page_replica.load_sources(str(root), page["sources"], page["name"])
        return page_replica.build_page_html(page, sources, root=str(root))

    def test_source_html_data_value_must_be_in_sample_texts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "src/views/list.vue", VUE_LIST_SRC)
            page = self._page(sample_texts=[])
            with self.assertRaises(page_replica.ReplicaError) as cm:
                self._build(root, page)
            self.assertIn("示例订单A", str(cm.exception))
            self.assertIn("sample_texts", str(cm.exception))

    def test_source_html_fills_sample_texts_used_and_render_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "src/views/list.vue", VUE_LIST_SRC)
            html, info = self._build(root, self._page())
            self.assertEqual(info["render_mode"], "source_html")
            self.assertEqual(info["sample_texts_used"], ["示例订单A"])
            self.assertEqual(info["source_parts"][0]["file"], "src/views/list.vue")
            self.assertIn("示例订单A", html)
            self.assertIn(page_replica.LABEL_TEXT, html)
            self.assertEqual(page_replica.browser_shot.audit_offline_html(html), [])

    def test_source_html_file_must_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "src/views/list.vue", VUE_LIST_SRC)
            page = self._page(blocks=[{"type": "source_html", "file": "src/views/nope.vue", "data": {}}])
            with self.assertRaises(page_replica.ReplicaError) as cm:
                self._build(root, page)
            self.assertIn("源码文件不存在", str(cm.exception))

    @unittest.skipUnless(HAS_CHROME, "本机没有可用 Chrome/Chromium/Edge")
    def test_render_cli_source_html_report_and_attach(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "code/src/views/list.vue", VUE_LIST_SRC)
            page = self._page(cards=[1], root=None)
            page.pop("root", None)
            write(root / "topic/plan/pages.json", {"schema": page_replica.SCHEMA, "root": "../../code",
                                                    "pages": [page]})
            write(root / "topic/gen/cards.json", {"cards": [base_card()]})
            out = root / "topic/gen/figs/pages"
            rc, so, se = run_main(["render", "--plan", str(root / "topic/plan/pages.json"), "--out", str(out),
                                   "--attach", str(root / "topic/gen/cards.json"),
                                   "--image-prefix", "figs/pages/", "--no-contact-sheet"])
            self.assertEqual(rc, 0, se)
            rep = json.loads((out / "_report.json").read_text(encoding="utf-8"))
            shot = rep["shots"][0]
            self.assertEqual(shot["render_mode"], "source_html")
            self.assertEqual(shot["capture_kind"], "page_mock")
            self.assertEqual(shot["source_parts"][0]["file"], "src/views/list.vue")
            self.assertIn("示例订单A", (out / "h5-orders.html").read_text(encoding="utf-8"))
            card = json.loads((root / "topic/gen/cards.json").read_text(encoding="utf-8"))["cards"][0]
            self.assertEqual(card["image_origin"], "page_mock")


# --------------------------------------------------------------------------- 实拍口径与交付
class TestLiveCaptionAndDelivery(unittest.TestCase):
    def test_page_shots_caption_prefix(self):
        self.assertEqual(page_shots.live_caption({"caption": "登录页"}), "页面实拍：登录页")
        self.assertEqual(page_shots.live_caption({"caption": "页面实拍：登录页"}), "页面实拍：登录页")
        self.assertEqual(page_shots.live_caption({}), "")

    def test_review_brief_counts_page_images(self):
        report = {"problems": [], "warnings": [],
                  "image_origins": {"page_live": 2, "page_mock": 3, "self": 1},
                  "ai_images": {"total": 0, "topic": 0, "card": 0, "max_per_topic": 1},
                  "page_shots": {"plan": "p", "selected": 4, "ok": 3, "referenced": 2, "relaxed": False}}
        md = delivery.review_brief_md(report, [], [], {"added": [], "updated": [], "retained": []},
                                      {"covered": 1, "total": 1, "rate": 100, "uncovered_chunks": []})
        self.assertIn("页面图：page_live 实拍 2 张，page_mock 静态复刻 3 张", md)
        self.assertIn("页面清单校验：选中 4 页，报告命中 3，已挂卡 2", md)

    def test_delivery_requires_pages_plan_for_code_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "ingest/chunks.json", {"chunks": [
                dict(id="b", rel="b.md", text="登录页包含手机号与密码。", heading=["b"], chars=500, loc={}, kind="text", images=[])]})
            write(root / "plan/atoms/part-01.json", [{
                "point_id": "login-form", "chunk_id": "b", "type": "qa", "category": "页面",
                "front": "登录页包含哪两个输入项？",
                "back": "<ul><li>手机号</li><li>密码</li></ul>"}])
            code = root / "code"
            write(code / "src/a.vue", "<template><div>登录</div></template>")
            argv = ["prepare", "--out", str(root), "--deck", "页面回归", "--category", "页面",
                    "--code-root", str(code), "--allow-no-topic-image"]
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                with self.assertRaises(ValueError) as cm:
                    delivery.main(argv)
            self.assertIn("plan/pages.json", str(cm.exception))
            # 补上空清单 + reason 后不再因缺清单被拒（继续走卡检）
            write(root / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [],
                                             "reason": "本次只讲后端接口，无前端页面"})
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(io.StringIO()):
                delivery.main(argv)
            out = json.loads(buf.getvalue())
            self.assertIn("pending", out)

    def test_delivery_rejects_empty_plan_when_code_map_has_frontend_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "ingest/chunks.json", {"chunks": [
                dict(id="b", rel="b.md", text="订单列表包含订单号与状态。", heading=["b"], chars=500, loc={}, kind="text", images=[])]})
            write(root / "plan/atoms/part-01.json", [{
                "point_id": "order-list", "chunk_id": "b", "type": "qa", "category": "页面",
                "front": "订单列表页包含哪两列？",
                "back": "<ul><li>订单号</li><li>状态</li></ul>"}])
            code = root / "code"
            write(code / "web/src/views/order/index.vue", "<template><div>订单列表</div></template>")
            write(root / "gen/code-map.json", {
                "page_candidates": [{"platform": "web", "page_file": "web/src/views/order/index.vue", "score": 30}],
                "frontend_pages": {"has_pages": True, "candidate_count": 1}})
            write(root / "plan/pages.json", {"schema": page_replica.SCHEMA, "root": "..", "pages": [],
                                             "reason": "本次只讲后端接口，无前端页面"})
            argv = ["prepare", "--out", str(root), "--deck", "页面回归", "--category", "页面",
                    "--code-root", str(code), "--allow-no-topic-image"]
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                with self.assertRaises(ValueError) as cm:
                    delivery.main(argv)
            msg = str(cm.exception)
            self.assertIn("前端页面候选", msg)
            self.assertIn("source_html", msg)
            # 旧专题显式放宽才放行（继续走卡检）
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(io.StringIO()):
                delivery.main(argv + ["--allow-missing-page-shots"])
            out = json.loads(buf.getvalue())
            self.assertIn("pending", out)


# --------------------------------------------------------------------------- 静态复刻保真回归（失真 BUG）
PNG_1PX = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


class TestSourceHtmlFidelity(unittest.TestCase):
    """对照真实小程序（jt_service）失真问题固化的回归：标签选择器、图片属性、动态 class、JS 宽松相等、
    内联 rpx、hidden、swiper 首项、远程图占位保尺寸、声明式样式隔离、小程序默认导航栏、fixed 容器化。"""

    def _render(self, tmp, rel, block, platform="miniprogram", vp_w=375):
        import base64
        ctx = page_replica.Ctx(platform)
        html = page_source_html.render_block(dict(block, file=rel), ctx, str(tmp), vp_w, platform)
        return html, ctx, base64

    def test_wxss_tag_selectors_and_image_attrs(self):
        import base64
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "img").mkdir()
            (root / "img/bg.png").write_bytes(base64.b64decode(PNG_1PX))
            write(root / "pages/index/index.wxml",
                  '<view class="wrap"><image class="bg_img" style="width:300rpx;height:120rpx" '
                  'src="../../img/bg.png" mode="aspectFill"/><text class="tt">标题</text></view>')
            write(root / "pages/index/index.wxss",
                  "view{display:flex} text{color:#f00} image{width:100rpx;height:50rpx}"
                  ".bg_img{position:absolute;left:0;top:0}")
            html, ctx, _ = self._render(tmp, "pages/index/index.wxml", {"data": {}})
            self.assertIn('<img class="bg_img"', html)
            self.assertIn('src="data:image/png;base64,', html)
            self.assertIn('data-mode="aspectFill"', html)
            self.assertIn("150.00px", html)              # 300rpx → 150px
            css = "\n".join(ctx.extra_css)
            self.assertIn("div{display:flex}", css)     # view → div
            self.assertIn("span{color:#f00}", css)       # text → span
            self.assertIn("img{width:50.00px", css)      # image → img 且 100rpx→50px
            self.assertNotRegex(css, r"(?m)^(?:view|text|image)\b")

    def test_remote_image_placeholder_keeps_class_size_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "p/index.wxml",
                  '<image class="banner" style="width:750rpx;height:200rpx" mode="widthFix" '
                  'src="{{base}}/a.png"/>')
            html, _, _ = self._render(tmp, "p/index.wxml", {"data": {"base": "https://cdn.example.com"}})
            self.assertRegex(html, r'<img class="src-img banner"')
            self.assertIn('data-mode="widthFix"', html)
            self.assertIn("375.00px", html)
            self.assertNotIn("cdn.example.com", html)

    def test_dynamic_class_and_js_loose_equality(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "p/index.wxml",
                  '<view class="tab {{active==\'2\'?\'on\':\'\'}}">A</view>'
                  '<view wx:if="{{num==\'0\'}}" class="zero">零</view>'
                  '<view wx:if="{{flag==1}}" class="one">一</view>')
            html, _, _ = self._render(tmp, "p/index.wxml", {"data": {"active": "2", "num": 0, "flag": True}})
            self.assertIn('class="tab on"', html)
            self.assertNotIn("{{", html)
            self.assertIn("零", html)   # 0 == '0' 在 JS 为 true
            self.assertIn("一", html)   # true == 1 在 JS 为 true
            self.assertTrue(page_source_html._js_eq(0, "0"))
            self.assertTrue(page_source_html._js_eq(1, "1"))
            self.assertTrue(page_source_html._js_eq(True, 1))
            self.assertFalse(page_source_html._js_eq(None, 0))

    def test_hidden_and_swiper_first_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "p/index.wxml",
                  '<view hidden class="h1">隐藏一</view>'
                  '<view hidden="{{show}}" class="h2">可见二</view>'
                  '<swiper class="sw"><swiper-item><text>第一屏</text></swiper-item>'
                  '<swiper-item><text>第二屏</text></swiper-item></swiper>')
            html, _, _ = self._render(tmp, "p/index.wxml", {"data": {"show": False}})
            self.assertNotIn("隐藏一", html)
            self.assertIn("可见二", html)
            self.assertIn("第一屏", html)
            self.assertNotIn("第二屏", html)

    def test_inline_rpx_and_missing_src_var_tolerated(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "p/index.wxml",
                  '<view style="padding:24rpx;font-size:28rpx">内容</view>'
                  '<image class="pic" src="{{jtPathServerImg+\'/jt/a.png\'}}"/>')
            html, _, _ = self._render(tmp, "p/index.wxml", {"data": {}})
            self.assertIn("12.00px", html)
            self.assertIn("14.00px", html)
            self.assertNotIn("rpx", html)
            self.assertIn("src-img pic", html)

    def test_decl_css_scoped_and_fixed_contained(self):
        css = page_replica.BASE_CSS
        scoped = page_replica.scope_decl_css(css)
        a, b = css.find(page_replica.DECL_CSS_START), css.find(page_replica.DECL_CSS_END)
        seg = scoped[a:b]
        self.assertIn(".decl .section{", seg)
        self.assertNotRegex(seg, r"(?m)^\.section\{")
        tail = scoped[b:]
        self.assertNotIn(".decl .src-page", tail)
        self.assertIn("transform:translateZ(0)", tail)      # fixed 相对源码页面容器定位
        self.assertIn(page_replica.wrap_decl("<p>x</p>"), '<div class="decl"><p>x</p></div>')

    def test_cards_writer_keeps_delivery_canonical_format(self):
        # page_replica 的 --attach 写回 gen/cards.json 必须与 delivery.py 同为 indent=2 + 结尾换行，
        # 否则累计台账 identity.json 的 cards_hash 失效，publish 拒绝覆盖。
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "cards.json"
            data = {"cards": [{"point_id": "x", "image": "figs/pages/a.png"}]}
            page_replica.write_cards_atomic(p, data)
            canonical = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            self.assertEqual(p.read_text(encoding="utf-8"), canonical)
            self.assertNotIn("indent=1", Path(page_replica.__file__).read_text(encoding="utf-8").split("def write_cards_atomic")[1].split("def write_json_atomic")[0])

    def test_delivery_freeze_refreshes_changed_image_in_place(self):
        # 已发布专题重渲染同名页面图后，delivery.freeze 应按新内容重新冻结（旧图不被沿用）
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base, staged = root / "gen", root / "stage"
            (base / "figs/pages").mkdir(parents=True)
            new_bytes = b"new-png-content"
            (base / "figs/pages/a.png").write_bytes(new_bytes)
            new_sha = hashlib.sha256(new_bytes).hexdigest()
            old_sha = "0" * 64
            card = {"point_id": "p", "front": "q", "back": "a", "image": "figs/pages/a.png"}
            prev = {"media_snapshot": {"figs/pages/a.png": "assets/%s/a.png" % old_sha}}
            delivery.freeze(card, base, staged, prev)
            self.assertEqual(card["media_snapshot"]["figs/pages/a.png"], "assets/%s/a.png" % new_sha)
            self.assertTrue((staged / "assets" / new_sha / "a.png").is_file())
            # 原始文件已不存在时仍沿用已冻结副本
            (base / "figs/pages/a.png").unlink()
            card2 = dict(card)
            card2.pop("media_snapshot")
            delivery.freeze(card2, base, staged, prev)
            self.assertEqual(card2["media_snapshot"]["figs/pages/a.png"], "assets/%s/a.png" % old_sha)

    def test_miniprogram_appbar_from_page_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "p/index.wxml", '<view class="x">正文</view>')
            write(root / "p/index.json", '{"navigationBarTitleText": "变更注册手机号"}')
            blocks = [{"type": "source_html", "file": "p/index.wxml"}]
            bar = page_replica.miniprogram_appbar({"title": "兜底"}, blocks, str(root))
            self.assertIn("mp-bar", bar)
            self.assertIn("变更注册手机号", bar)
            self.assertIn("ab-back", bar)
            write(root / "p/index.json", '{"navigationBarTitleText": "自定义", "navigationStyle": "custom"}')
            self.assertEqual(page_replica.miniprogram_appbar({"title": "兜底"}, blocks, str(root)), "")


if __name__ == "__main__":
    unittest.main()