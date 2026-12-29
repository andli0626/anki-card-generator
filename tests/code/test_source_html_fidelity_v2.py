#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""静态网页模拟保真增强（v1.30.0）回归测试：

- UI 组件库标签（Element/Vant/AntD）渲染真实结构与文案，不再塌成空 div；弹窗开关可控；
- SCSS/Less 子集编译（变量/嵌套/&/mixin/插值/@media）、普通 CSS 作用域隔离与容错告警；
- CSS 本地背景图 url() 内联 data URI 且通过离网检查；
- Vue 本地子组件（props/默认值/本地 data/具名与默认插槽/多级嵌套/循环截断/并入 sources 证据）与同文件 JSX 函数组件展开；
- plan 默认选页策略（每端保底+跨端/跨模块补足）与 code_audit page_coverage_low 告警；
- 端到端渲染真实 Element 后台页与 Vant 移动端页 PNG 并核对 fidelity 报告。

不联网、不启动后端、不操作 Anki；Chrome 类用例在无浏览器环境自动跳过。
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import browser_shot  # noqa: E402
import code_audit  # noqa: E402
import page_replica  # noqa: E402
import page_source_html as psh  # noqa: E402

HAS_CHROME = browser_shot.which_chrome() is not None


def write(path, text, mode="w"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def run_replica_main(argv):
    so, se = io.StringIO(), io.StringIO()
    with redirect_stdout(so), redirect_stderr(se):
        rc = page_replica.main(argv)
    return rc, so.getvalue(), se.getvalue()


class TestUIKitRendering(unittest.TestCase):
    def _render(self, template, data=None, platform="web", extra_css=""):
        with tempfile.TemporaryDirectory() as tmp:
            rel = "src/views/page.vue"
            sfc = ("<template>%s</template>\n<script>export default {}</script>\n"
                   "<style lang=\"scss\">%s</style>" % (template, extra_css))
            write(Path(tmp) / rel, sfc)
            ctx = page_replica.Ctx(platform)
            html = psh.render_block({"type": "source_html", "file": rel, "data": data or {}},
                                    ctx, tmp, 1440 if platform == "web" else 390, platform)
            return html, ctx

    def test_element_components_render_real_markup(self):
        tpl = (
            '<div><el-button type="primary" size="small">查询订单</el-button>'
            '<el-button type="success" :plain="true">导出</el-button>'
            '<el-input v-model="kw" placeholder="请输入订单号" clearable />'
            '<el-select v-model="st" placeholder="请选择状态"><el-option label="已完成" value="done" /></el-select>'
            '<el-switch :model-value="true" active-text="启用" />'
            '<el-tag type="danger">超时</el-tag>'
            '<el-table :data="rows"><el-table-column label="单号" prop="no" />'
            '<el-table-column label="金额" prop="amt" /></el-table>'
            '<el-tabs model-value="a"><el-tab-pane label="待办事项" name="a"><p>待办面板</p></el-tab-pane>'
            '<el-tab-pane label="已完成事项" name="b"><p>完成面板</p></el-tab-pane></el-tabs>'
            '<el-pagination :total="50" :page-size="10" />'
            '<el-dialog title="审批弹窗" :visible="false"><p>不应出现的弹窗正文</p></el-dialog>'
            '</div>'
        )
        html, ctx = self._render(tpl, {"kw": "PD-001", "st": "done", "rows": [{"no": "A01", "amt": 99}, {"no": "B02", "amt": 100}]})
        self.assertIn("查询订单", html)
        self.assertIn("uik-btn-primary", html)
        self.assertIn("placeholder=\"请输入订单号\"", html)
        self.assertIn("PD-001", html)  # input value
        self.assertIn("已完成", html)  # el-select 选中值显示 option 的 label
        self.assertIn("启用", html)
        self.assertIn("超时", html)
        self.assertIn("单号", html)
        self.assertIn("A01", html)
        self.assertIn("B02", html)
        self.assertIn("待办面板", html)
        self.assertNotIn("完成面板", html)  # 非激活 tab 不显示
        self.assertNotIn("不应出现的弹窗正文", html)  # dialog 默认关闭
        self.assertNotIn("<el-button", html)
        self.assertNotIn("<el-input", html)
        self.assertGreaterEqual(ctx.ui_stats["ui_components_rendered"], 10)
        self.assertTrue(ctx.extra_css and ".src-page .uik-" in "".join(ctx.extra_css) or "uik-btn" in "".join(ctx.extra_css))

    def test_dialog_open_state_via_data(self):
        tpl = '<div><el-dialog title="派单详情" v-model="dlg"><p>处理人：李四</p></el-dialog></div>'
        # 用纯属性 :visible 绑定 data 变量（JS 中 v-model 会绑定 modelValue，模板里常见 :visible.sync）
        tpl2 = '<div><el-dialog title="派单详情" :visible="dlg"><p>处理人信息区</p></el-dialog></div>'
        html_closed, _ = self._render(tpl2, {"dlg": False})
        self.assertNotIn("处理人信息区", html_closed)
        html_open, _ = self._render(tpl2, {"dlg": True})
        self.assertIn("派单详情", html_open)
        self.assertIn("处理人信息区", html_open)
        # v-model 布尔值同样可打开 dialog
        html_vm, _ = self._render(tpl, {"dlg": True})
        self.assertIn("处理人：李四", html_vm)

    def test_vant_and_antd_components(self):
        van = ('<div><van-nav-bar title="便民办事" left-text="返回" right-text="设置" />'
               '<van-search placeholder="搜索事项名称" />'
               '<van-cell-group inset><van-cell title="材料清单" value="共 5 份" is-link />'
               '<van-cell title="办理进度" value="审核中" /></van-cell-group>'
               '<van-tabbar><van-tabbar-item text="首页" /><van-tabbar-item text="我的办件" /></van-tabbar></div>')
        html, _ = self._render(van, platform="h5")
        for s in ("便民办事", "返回", "搜索事项名称", "材料清单", "共 5 份", "我的办件", "uik-navbar", "uik-tabbar"):
            self.assertIn(s, html)
        self.assertNotIn("<van-cell", html)

        ant = ('<div><a-page-header title="工单管理" subtitle="运维中心" />'
               '<a-button type="primary">新建工单</a-button>'
               '<a-input placeholder="输入标题" />'
               '<a-card title="本月统计">已闭环 32 单</a-card></div>')
        html2, _ = self._render(ant, platform="web")
        for s in ("工单管理", "运维中心", "新建工单", "输入标题", "本月统计", "已闭环 32 单"):
            self.assertIn(s, html2)
        self.assertNotIn("<a-button", html2)


class TestStyleFidelity(unittest.TestCase):
    def test_scss_less_subset_and_scoping(self):
        scss = ("$main: #2f54eb; $pad: 16px; @mixin flex-c { display: flex; justify-content: center; }"
                ".box { color: $main; padding: $pad; @include flex-c; .title { font-weight: bold; } "
                "&-item { margin-top: 4px; } &:hover { color: #000; } width: #{100 / 4}px; }"
                "@media (max-width: 768px) { .box { padding: 4px; } }")
        css_text = psh.sanitize_css(scss, 1440, "web")
        self.assertIn("#2f54eb", css_text)
        self.assertIn(".src-page .box", css_text)
        self.assertIn(".src-page .box .title", css_text)
        self.assertIn(".src-page .box-item", css_text)
        self.assertIn("@media", css_text)
        self.assertNotIn("$main", css_text)

        less_css = psh.sanitize_css("@c: #1677ff; .lc { .sub { color: @c; } }", 1440, "web")
        self.assertIn("#1677ff", less_css)
        self.assertIn(".src-page .lc .sub", less_css)

    def test_sanitize_css_scope_isolation_and_fontface(self):
        css_in = ".card { color: red; } @font-face { font-family: 'X'; src: url(http://x/f.woff); }"
        out = psh.sanitize_css(css_in, 1440, "web")
        self.assertIn(".src-page .card", out)
        self.assertNotIn("@font-face", out)

    def test_local_background_url_inlined_offline_safe(self):
        # 最小合法 PNG（1x1）
        import base64
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src/assets").mkdir(parents=True)
            (root / "src/assets/banner.png").write_bytes(png)
            sfc = ('<template><div class="hero"><span>顶部横幅</span></div></template>'
                   '<style lang="scss">.hero { background-image: url("../assets/banner.png"); background-size: cover; height: 80px; }'
                   '.bg2 { background: url("https://evil.example.com/a.png"); }</style>')
            write(root / "src/views/hero.vue", sfc)
            ctx = page_replica.Ctx("web")
            html = psh.render_block({"file": "src/views/hero.vue"}, ctx, tmp, 1440, "web")
            css = "\n".join(ctx.extra_css)
            self.assertIn("url(data:image/png;base64,", css)
            self.assertNotIn("evil.example.com", css)
            self.assertGreaterEqual(ctx.local_bg_images_inlined, 1)
            full = "<!doctype html><html><head><style>%s</style></head><body>%s</body></html>" % (css, html)
            self.assertEqual(browser_shot.audit_offline_html(full), [])

    def test_style_scope_does_not_leak_to_card(self):
        css = ".card { background: #fff; border: 1px solid #ccc; }"
        out = psh.sanitize_css(css, 1440, "web")
        for rule in out.split("}"):
            sel = rule.split("{")[0].strip() if "{" in rule else ""
            if sel:
                self.assertTrue(sel.startswith(".src-page") or sel.startswith("@media"), sel)


class TestChildComponentsAndEvidence(unittest.TestCase):
    def _setup_project(self, root):
        write(root / "src/components/TagLine.vue",
              '<template><div class="tagline"><span class="label">{{ label }}</span><b>{{ inner }}</b>'
              '<slot name="right"><i>右侧默认</i></slot></div></template>\n'
              '<script>export default { props: { label: { type: String, default: "默认标签" } }, '
              'data() { return { inner: "内置状态" } } }</script>\n'
              '<style lang="scss">.tagline { .label { color: #555; } }</style>\n')
        write(root / "src/components/CardBox.vue",
              '<template><div class="cardbox"><h4>{{ heading }}</h4><TagLine label="子标签" />'
              '<slot><span>空插槽占位</span></slot></div></template>\n'
              '<script>import TagLine from "./TagLine.vue"; export default { components: { TagLine }, props: { heading: String } }</script>\n')
        write(root / "src/views/parent.vue",
              '<template><div class="parent"><CardBox :heading="title"><template #default><span>来自父级内容</span></template>'
              '<template #right><span>右槽</span></template></CardBox></div></template>\n'
              '<script>import CardBox from "../components/CardBox.vue"; export default { components: { CardBox } }</script>\n')

    def test_nested_child_expansion_and_sources_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._setup_project(root)
            page = {
                "name": "web-parent", "platform": "web", "title": "父页面", "state": "data",
                "capture_kind": "page_mock", "selected": True, "viewport": [1440, 900],
                "caption": "页面复刻（静态）：父页面",
                "sources": [{"file": "src/views/parent.vue", "lines": "1-2"}],
                "sample_texts": ["订单汇总"],
                "blocks": [{"type": "source_html", "file": "src/views/parent.vue", "data": {"title": "订单汇总"}}],
            }
            sources = page_replica.load_sources(str(root), page["sources"], page["name"])
            html, info = page_replica.build_page_html(page, sources, root=str(root))
            self.assertIn("订单汇总", html)
            self.assertIn("子标签", html)
            self.assertIn("内置状态", html)  # 子组件本地 data
            self.assertIn("来自父级内容", html)
            files = [s["file"] for s in sources]
            self.assertIn("src/components/CardBox.vue", files)
            self.assertIn("src/components/TagLine.vue", files)
            self.assertTrue(info["fidelity"]["child_components_expanded"] >= 2)
            self.assertFalse(info["fidelity"]["unresolved_components"])

    def test_circular_child_reference_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "src/components/A.vue",
                  '<template><div><span>A组件</span><B /></div></template>'
                  '<script>import B from "./B.vue"; export default { components: { B } }</script>')
            write(root / "src/components/B.vue",
                  '<template><div><span>B组件</span><A /></div></template>'
                  '<script>import A from "./A.vue"; export default { components: { A } }</script>')
            write(root / "src/views/main.vue",
                  '<template><div><A /></div></template>'
                  '<script>import A from "../components/A.vue"; export default { components: { A } }</script>')
            ctx = page_replica.Ctx("web")
            html = psh.render_block({"file": "src/views/main.vue"}, ctx, tmp, 1440, "web")
            self.assertIn("A组件", html)
            self.assertIn("B组件", html)
            self.assertTrue(any("循环引用" in x.get("reason", "") for x in ctx.unresolved_components))

    def test_jsx_same_file_function_component_expands(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jsx = ('import React from "react";\n'
                   'function StatCard({ label, value }) {\n'
                   '  return (<div className="stat"><span>{label}</span><strong>{value}</strong></div>);\n'
                   '}\n'
                   'export default function Page() {\n'
                   '  const cards = [{ id: 1, label: "待审核", value: 12 }, { id: 2, label: "已通过", value: 30 }];\n'
                   '  return (<div className="page"><StatCard label="累计" value={42} />'
                   '{cards.map((c) => <StatCard key={c.id} label={c.label} value={c.value} />)}</div>);\n'
                   '}\n')
            write(root / "src/Page.jsx", jsx)
            ctx = page_replica.Ctx("web")
            html = psh.render_block({"type": "source_html", "file": "src/Page.jsx",
                                     "data": {"cards": [{"id": 1, "label": "待审核", "value": 12}]}},
                                    ctx, tmp, 1440, "web")
            self.assertIn("累计", html)
            self.assertIn("42", html)
            self.assertIn("待审核", html)
            self.assertEqual(html.count('class="stat"'), 2)
            self.assertNotIn("<StatCard", html)


class TestPlanAndAudit(unittest.TestCase):
    def test_default_plan_selects_more_than_one_per_platform(self):
        cands = []
        for i in range(8):
            cands.append({"platform": "web", "page_file": f"src/views/m{i}/page{i}.vue", "score": 100 - i})
        for i in range(4):
            cands.append({"platform": "h5", "page_file": f"src/pages/h{i}.vue", "score": 90 - i})
        pages = page_replica.build_plan_pages(cands, ".", per_platform=None, max_select=10)
        sel = [p for p in pages if p["selected"]]
        self.assertEqual(len(sel), 10)
        self.assertTrue(any(p["platform"] == "web" for p in sel))
        self.assertTrue(any(p["platform"] == "h5" for p in sel))
        self.assertGreater(sum(1 for p in sel if p["platform"] == "web"), 1)  # 不止每端 1 页
        self.assertTrue(all(p.get("reason") for p in pages))
        # 显式 per_platform 兼容
        legacy = page_replica.build_plan_pages(cands, ".", per_platform=1, max_select=20)
        self.assertEqual(sum(1 for p in legacy if p["selected"]), 2)
        # CLI plan 的 max-select 参数透传
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pages.json"
            rc, so, se = run_replica_main(["plan", "--root", tmp, "--out", str(out), "--max-select", "5"])
            self.assertEqual(rc, 0, se)

    def test_code_audit_page_coverage_low_warn(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "plan").mkdir(parents=True)
            pages = [{"name": f"p{i}", "selected": i < 2, "sources": [{"file": f"f{i}.vue"}],
                      "blocks": [{"type": "source_html"}]} for i in range(12)]
            for p in pages:
                write(out / p["sources"][0]["file"], "<template><p>x</p></template>")
            write(out / "plan/pages.json", json.dumps({"pages": pages}, ensure_ascii=False))
            cm = {"page_candidates": [{"page_file": f"f{i}.vue"} for i in range(12)]}
            res = code_audit.eval_page_plan(str(out), str(out), cm, {}, [])
            ids = {c["id"]: c["status"] for c in res["checks"]}
            self.assertEqual(ids.get("page_coverage_low"), "warn")
            # 选中 >=5 页后告警消失
            pages[2]["selected"] = pages[3]["selected"] = pages[4]["selected"] = True
            write(out / "plan/pages.json", json.dumps({"pages": pages}, ensure_ascii=False))
            res2 = code_audit.eval_page_plan(str(out), str(out), cm, {}, [])
            self.assertNotIn("page_coverage_low", {c["id"] for c in res2["checks"]})


@unittest.skipUnless(HAS_CHROME, "本机没有可用 Chrome/Chromium/Edge")
class TestHighFidelityRenderE2E(unittest.TestCase):
    def test_element_admin_page_full_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src/assets").mkdir(parents=True)
            # 1x1 背景纹理
            (root / "src/assets/dot.png").write_bytes(
                __import__("base64").b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
            write(root / "src/components/SummaryCard.vue",
                  '<template><div class="sum-card"><div class="sum-title">{{ title }}</div>'
                  '<div class="sum-num">{{ value }}</div><div class="sum-desc"><slot name="tip">较昨日持平</slot></div></div></template>\n'
                  '<script>export default { props: { title: String, value: [String, Number] } }</script>\n'
                  '<style lang="scss">.sum-card { background: #fff; border-radius: 8px; padding: 16px; '
                  '.sum-title { color: #8c8c8c; font-size: 13px; } .sum-num { font-size: 28px; font-weight: 700; margin-top: 6px; color: #1f2329; } '
                  '.sum-desc { font-size: 12px; color: #52c41a; margin-top: 6px; } }</style>\n')
            admin_vue = (
                '<template>\n<div class="admin-layout">\n'
                '  <aside class="side-bar"><div class="logo">政务服务中台</div>'
                '  <div class="menu-item active">审批事项管理</div><div class="menu-item">办件跟踪查询</div>'
                '<div class="menu-item">材料目录配置</div><div class="menu-item">统计报表中心</div></aside>\n'
                '  <div class="main-area">\n'
                '    <el-breadcrumb separator="/"><el-breadcrumb-item>首页</el-breadcrumb-item><el-breadcrumb-item>审批管理</el-breadcrumb-item></el-breadcrumb>\n'
                '    <div class="stat-row"><SummaryCard title="今日收件" value="1,286" /><SummaryCard title="审批通过" value="936" /></div>\n'
                '    <el-card shadow="never"><div slot="header" class="clearfix">办件列表</div>\n'
                '      <el-form inline><el-form-item label="申请人"><el-input v-model="name" placeholder="请输入姓名" /></el-form-item>'
                '<el-button type="primary" icon="el-icon-search">查询</el-button></el-form>\n'
                '      <el-table :data="list" border stripe><el-table-column label="办件编号" prop="code" />'
                '<el-table-column label="事项名称" prop="item" /><el-table-column label="状态" prop="status" /></el-table>\n'
                '      <el-pagination layout="prev, pager, next" :total="100" :page-size="10" />\n'
                '    </el-card>\n'
                '    <el-dialog title="办件详情预览" :visible="showDetail" width="520px">'
                '<el-descriptions :column="1"><el-descriptions-item label="事项">居住证申领</el-descriptions-item></el-descriptions></el-dialog>\n'
                '  </div>\n</div></template>\n'
                '<script>import SummaryCard from "../components/SummaryCard.vue"; export default { components: { SummaryCard } }</script>\n'
                '<style lang="scss">$side: #001529; .admin-layout { display: flex; background: #f0f2f5; min-height: 680px; '
                '.side-bar { width: 210px; background: $side; color: #fff; .logo { padding: 20px; font-size: 17px; font-weight: bold; } '
                '.menu-item { padding: 13px 24px; color: rgba(255,255,255,0.75); &.active { background: #1890ff; color: #fff; } } } '
                '.main-area { flex: 1; padding: 18px; .stat-row { display: flex; gap: 16px; margin: 14px 0; } }</style>\n'
            )
            write(root / "src/views/admin.vue", admin_vue)
            page = {
                "name": "web-admin", "platform": "web", "title": "审批事项管理", "state": "default",
                "capture_kind": "page_mock", "selected": True, "viewport": [1440, 860],
                "caption": "页面复刻（静态）：审批事项管理后台",
                "sources": [{"file": "src/views/admin.vue", "lines": "1-16"}],
                "sample_texts": ["1,286", "936", "BJ20261201001", "居住证申领", "审核中", "BJ20261201002", "营业执照变更", "已办结"],
                "blocks": [{"type": "source_html", "file": "src/views/admin.vue",
                            "data": {"name": "", "showDetail": False,
                                     "list": [{"code": "BJ20261201001", "item": "居住证申领", "status": "审核中"},
                                              {"code": "BJ20261201002", "item": "营业执照变更", "status": "已办结"}]}}],
            }
            plan_dir = root / "plan"
            write(plan_dir / "pages.json", json.dumps({
                "schema": page_replica.SCHEMA, "project": "demo", "root": "..", "pages": [page]
            }, ensure_ascii=False))
            out_dir = root / "gen/figs/pages"
            rc, so, se = run_replica_main(["render", "--plan", str(plan_dir / "pages.json"), "--out", str(out_dir)])
            self.assertEqual(rc, 0, se)
            rep = json.loads((out_dir / "_report.json").read_text(encoding="utf-8"))
            shot = rep["shots"][0]
            self.assertEqual(shot["render_mode"], "source_html")
            self.assertGreaterEqual(shot["fidelity"]["child_components_expanded"], 2)
            self.assertGreaterEqual(shot["fidelity"]["ui_components_rendered"], 8)
            self.assertTrue((out_dir / "web-admin.png").is_file())
            self.assertTrue((out_dir / "_contact-sheet.jpg").is_file())
            src_files = [s["file"] for s in shot["sources"]]
            self.assertIn("src/components/SummaryCard.vue", src_files)


if __name__ == "__main__":
    unittest.main()
