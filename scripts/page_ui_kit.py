#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""前端 UI 组件库常见标签的离线静态保真映射（供 page_source_html.py 调用）。

背景：静态复刻 <template> 时，<el-input>、<van-cell>、<a-button> 等自定义标签在浏览器里
只是未知行内元素，若直接映射成空 <div> 会把输入框、按钮、表格、单元格全丢成空白。
这里把常见组件渲染为有真实视觉结构的 HTML，并配一套限定在 .src-page 内的最小保真 CSS。

约束：
- 所有可见文案必须来自源码属性、子节点或 data（统一经 ctx.T 登记做源码证据校验）；
- 图标/箭头/空态插画等装饰符号用 CSS 形状或不登记进 ctx.T 的几何字符，避免污染证据校验；
- 内置 CSS 用 .src-page .uik-* 低优先级类选择器，保留原组件标签 class 以便项目样式覆盖；
- 不执行任何 JS、不发起网络请求。
"""

from page_source_html import El, ExprNode, _esc, _val_str, eval_expr, convert_rpx  # noqa: E402

# 支持的前缀：Element UI/Plus(el)、Vant(van)、Ant Design / Ant Design Vue(a)、uView(u)
UI_LIB_PREFIXES = ("el-", "van-", "a-", "u-")
THEME_VAR_CLASS = {"el": "uik-el", "van": "uik-van", "a": "uik-a", "u": "uik-u"}

# JSX 常见单词组件名 → 组件库 kebab 组件名（仅在没有同名本地组件时兜底）
JSX_SHORT_COMPONENTS = {
    "Button": "button", "Input": "input", "Textarea": "textarea", "Select": "select",
    "Form": "form", "FormItem": "form-item", "Table": "table", "Tag": "tag", "Badge": "badge",
    "Card": "card", "Tabs": "tabs", "TabPane": "tab-pane", "Modal": "dialog", "Dialog": "dialog",
    "Drawer": "drawer", "Switch": "switch", "Checkbox": "checkbox", "Radio": "radio",
    "Alert": "alert", "Avatar": "avatar", "Divider": "divider", "Pagination": "pagination",
    "Steps": "steps", "Step": "step", "Menu": "menu", "MenuItem": "menu-item", "Empty": "empty",
    "Progress": "progress", "Icon": "icon", "Spin": "loading",
}

THEME_CSS_VARS = {
    "el": "--uik-c:#409eff;--uik-c-l:#ecf5ff;--uik-c-bd:#b3d8ff",
    "van": "--uik-c:#1989fa;--uik-c-l:#ecf5ff;--uik-c-bd:#91caff",
    "a": "--uik-c:#1677ff;--uik-c-l:#e6f4ff;--uik-c-bd:#91caff",
    "u": "--uik-c:#2979ff;--uik-c-l:#ecf2ff;--uik-c-bd:#a9c4ff",
}

UI_KIT_CSS = """
/* ---- UI 组件库最小保真样式（仅当页面用到对应组件时注入） ---- */
.src-page .uik, .src-page .uik *{box-sizing:border-box}
.src-page .uik-el{--uik-c:#409eff;--uik-c-l:#ecf5ff;--uik-c-bd:#b3d8ff}
.src-page .uik-van{--uik-c:#1989fa;--uik-c-l:#ecf5ff;--uik-c-bd:#91caff}
.src-page .uik-a{--uik-c:#1677ff;--uik-c-l:#e6f4ff;--uik-c-bd:#91caff}
.src-page .uik-u{--uik-c:#2979ff;--uik-c-l:#ecf2ff;--uik-c-bd:#a9c4ff}
.src-page .uik-btn{display:inline-flex;align-items:center;justify-content:center;gap:4px;padding:0 15px;height:32px;border:1px solid #dcdfe6;border-radius:4px;background:#fff;color:#606266;font-size:14px;line-height:1;white-space:nowrap;cursor:default;vertical-align:middle}
.src-page .uik-btn-primary{background:var(--uik-c);border-color:var(--uik-c);color:#fff}
.src-page .uik-btn-success{background:#67c23a;border-color:#67c23a;color:#fff}
.src-page .uik-btn-warning{background:#e6a23c;border-color:#e6a23c;color:#fff}
.src-page .uik-btn-danger{background:#f56c6c;border-color:#f56c6c;color:#fff}
.src-page .uik-btn-info{background:#909399;border-color:#909399;color:#fff}
.src-page .uik-van.uik-btn{border-radius:6px;height:44px;min-width:88px}
.src-page .uik-van.uik-btn-default{background:#fff;border-color:#ebedf0;color:#323233}
.src-page .uik-btn-plain{background:#fff!important;color:var(--uik-c)!important;border-color:var(--uik-c-bd)!important}
.src-page .uik-btn-round{border-radius:20px}
.src-page .uik-btn-small,.src-page .uik-btn-mini{height:26px;padding:0 10px;font-size:12px}
.src-page .uik-btn-large{height:40px;padding:0 20px;font-size:15px}
.src-page .uik-btn-block{display:flex;width:100%}
.src-page .uik-btn-disabled{opacity:.5}
.src-page .uik-form-item{display:flex;align-items:flex-start;gap:10px;margin-bottom:14px;font-size:14px}
.src-page .uik-form-item-col{flex-direction:column;gap:6px}
.src-page .uik-fi-label{flex:0 0 auto;min-width:70px;max-width:180px;line-height:32px;color:#606266;text-align:right;white-space:nowrap}
.src-page .uik-fi-ctrl{flex:1 1 auto;min-width:0;display:flex;align-items:center;flex-wrap:wrap;gap:6px}
.src-page .uik-van .uik-fi-label,.src-page .uik-fi-label-left{text-align:left;min-width:60px}
.src-page .uik-input{display:flex;align-items:center;gap:6px;width:100%;min-width:120px;height:32px;padding:0 11px;border:1px solid #dcdfe6;border-radius:4px;background:#fff;font-size:14px;color:#303133}
.src-page .uik-input input{flex:1 1 auto;min-width:0;width:100%;font-size:14px;color:#303133}
.src-page .uik-input input::placeholder,.src-page .uik-ph{color:#a8abb2}
.src-page .uik-input-sm{height:26px;font-size:12px}
.src-page .uik-textarea{height:auto;min-height:68px;padding:6px 11px;align-items:flex-start}
.src-page .uik-textarea textarea{width:100%;min-height:54px;resize:none;font-size:14px;color:#303133}
.src-page .uik-caret{display:inline-block;width:0;height:0;border-left:4px solid transparent;border-right:4px solid transparent;border-top:5px solid #a8abb2}
.src-page .uik-search{padding:8px 10px;background:#fff;display:flex}
.src-page .uik-search .uik-input{border-radius:16px;background:#f7f8fa;border-color:transparent}
.src-page .uik-mag{display:inline-block;width:11px;height:11px;border:1.5px solid #969799;border-radius:50%;position:relative;flex:0 0 auto}
.src-page .uik-mag:after{content:"";position:absolute;width:5px;height:1.5px;background:#969799;right:-4px;bottom:-2px;transform:rotate(45deg)}
.src-page .uik-choice{display:inline-flex;align-items:center;gap:6px;margin-right:14px;font-size:14px;color:#606266;line-height:1.4;vertical-align:middle}
.src-page .uik-radio{width:15px;height:15px;border:1px solid #dcdfe6;border-radius:50%;display:inline-block;position:relative;flex:0 0 auto;background:#fff}
.src-page .uik-check{width:15px;height:15px;border:1px solid #dcdfe6;border-radius:3px;display:inline-block;position:relative;flex:0 0 auto;background:#fff}
.src-page .uik-on{border-color:var(--uik-c);background:var(--uik-c)}
.src-page .uik-radio.uik-on:after{content:"";position:absolute;left:4px;top:4px;width:5px;height:5px;border-radius:50%;background:#fff}
.src-page .uik-check.uik-on:after{content:"";position:absolute;left:4px;top:1px;width:4px;height:8px;border:solid #fff;border-width:0 2px 2px 0;transform:rotate(45deg)}
.src-page .uik-choice-group{display:flex;flex-wrap:wrap;align-items:center;min-height:32px}
.src-page .uik-switch{display:inline-block;width:40px;height:22px;border-radius:11px;background:#dcdfe6;position:relative;vertical-align:middle;transition:none}
.src-page .uik-switch i{position:absolute;left:2px;top:2px;width:18px;height:18px;border-radius:50%;background:#fff}
.src-page .uik-switch.uik-on{background:var(--uik-c)}
.src-page .uik-switch.uik-on i{left:20px}
.src-page .uik-slider{height:6px;border-radius:3px;background:#ebeef5;position:relative;flex:1 1 auto;min-width:80px}
.src-page .uik-slider i{display:block;height:100%;border-radius:3px;background:var(--uik-c)}
.src-page .uik-slider b{position:absolute;top:-4px;width:14px;height:14px;border-radius:50%;background:#fff;border:2px solid var(--uik-c);margin-left:-7px}
.src-page .uik-rate{color:#f7ba2a;font-size:18px;letter-spacing:2px;line-height:1.2}
.src-page .uik-inum{display:inline-flex;align-items:center;border:1px solid #dcdfe6;border-radius:4px;height:30px;background:#fff}
.src-page .uik-inum span{width:28px;text-align:center;color:#606266;font-size:15px}
.src-page .uik-inum b{min-width:42px;padding:0 8px;text-align:center;border-left:1px solid #dcdfe6;border-right:1px solid #dcdfe6;font-weight:400;font-size:13px;color:#303133}
.src-page .uik-table-wrap{width:100%;overflow-x:hidden;margin:6px 0;font-size:13px}
.src-page table.uik-table{width:100%;border-collapse:collapse;table-layout:fixed;background:#fff;color:#606266}
.src-page table.uik-table th{background:#f5f7fa;color:#909399;font-weight:600;text-align:left;padding:9px 10px;border-bottom:1px solid #ebeef5;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.src-page table.uik-table td{padding:10px;border-bottom:1px solid #ebeef5;color:#606266;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.src-page table.uik-table .uik-td-empty{text-align:center;color:#909399;padding:22px 0}
.src-page .uik-tag{display:inline-flex;align-items:center;padding:2px 8px;border-radius:4px;font-size:12px;line-height:18px;background:var(--uik-c-l);border:1px solid var(--uik-c-bd);color:var(--uik-c);margin-right:6px;vertical-align:middle}
.src-page .uik-tag-success{background:#f0f9eb;border-color:#c2e7b0;color:#67c23a}
.src-page .uik-tag-warning{background:#fdf6ec;border-color:#f5dab1;color:#e6a23c}
.src-page .uik-tag-danger{background:#fef0f0;border-color:#fbc4c4;color:#f56c6c}
.src-page .uik-tag-info{background:#f4f4f5;border-color:#e9e9eb;color:#909399}
.src-page .uik-badge-wrap{position:relative;display:inline-flex;margin-right:14px}
.src-page .uik-badge{position:absolute;right:-10px;top:-8px;min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:#f56c6c;color:#fff;font-size:11px;line-height:18px;text-align:center}
.src-page .uik-card{border:1px solid #ebeef5;border-radius:6px;background:#fff;box-shadow:0 2px 8px rgba(0,0,0,.04);margin:8px 0;overflow:hidden}
.src-page .uik-card-hd{padding:10px 14px;border-bottom:1px solid #ebeef5;font-weight:600;color:#303133;display:flex;justify-content:space-between;align-items:center}
.src-page .uik-card-bd{padding:14px;color:#606266}
.src-page .uik-alert{padding:10px 14px;border-radius:4px;margin:6px 0;background:var(--uik-c-l);color:var(--uik-c);font-size:13px;border-left:3px solid var(--uik-c)}
.src-page .uik-alert-success{background:#f0f9eb;color:#67c23a;border-color:#67c23a}
.src-page .uik-alert-warning{background:#fdf6ec;color:#e6a23c;border-color:#e6a23c}
.src-page .uik-alert-error{background:#fef0f0;color:#f56c6c;border-color:#f56c6c}
.src-page .uik-tabs{margin:6px 0}
.src-page .uik-tabs-hd{display:flex;align-items:center;gap:24px;border-bottom:1px solid #e4e7ed;padding:0 4px;overflow:hidden}
.src-page .uik-tab{padding:10px 0;color:#606266;font-size:14px;white-space:nowrap;border-bottom:2px solid transparent;margin-bottom:-1px}
.src-page .uik-tab-on{color:var(--uik-c);border-bottom-color:var(--uik-c);font-weight:500}
.src-page .uik-tabs-bd{padding-top:10px}
.src-page .uik-collapse-item{border-bottom:1px solid #ebeef5}
.src-page .uik-collapse-hd{padding:12px 8px;display:flex;justify-content:space-between;color:#303133;font-size:14px}
.src-page .uik-collapse-bd{padding:4px 8px 14px;color:#606266;font-size:13px}
.src-page .uik-menu-v{display:flex;flex-direction:column;border-right:1px solid #e4e7ed;min-width:140px}
.src-page .uik-menu-h{display:flex;align-items:center;border-bottom:1px solid #e4e7ed;gap:18px}
.src-page .uik-menu-item{padding:10px 16px;color:#303133;font-size:14px;border-left:3px solid transparent}
.src-page .uik-menu-h .uik-menu-item{border-left:0;border-bottom:2px solid transparent;padding:12px 4px}
.src-page .uik-menu-on{color:var(--uik-c);background:var(--uik-c-l);border-left-color:var(--uik-c)}
.src-page .uik-menu-h .uik-menu-on{background:transparent;border-bottom-color:var(--uik-c)}
.src-page .uik-crumb{display:flex;align-items:center;flex-wrap:wrap;font-size:14px;color:#606266;margin:4px 0 10px}
.src-page .uik-crumb span.sep{margin:0 8px;color:#c0c4cc}
.src-page .uik-steps{display:flex;align-items:flex-start;margin:10px 0;gap:8px}
.src-page .uik-step{flex:1 1 0;display:flex;flex-direction:column;align-items:center;gap:6px;font-size:12px;color:#909399;position:relative}
.src-page .uik-step-n{width:24px;height:24px;border-radius:50%;border:2px solid #c0c4cc;display:flex;align-items:center;justify-content:center;color:#909399;font-size:12px;background:#fff}
.src-page .uik-step-on .uik-step-n{border-color:var(--uik-c);background:var(--uik-c);color:#fff}
.src-page .uik-step-on{color:var(--uik-c)}
.src-page .uik-pager{display:flex;align-items:center;gap:6px;padding:10px 0;font-size:13px;color:#606266}
.src-page .uik-pg-n{min-width:28px;height:28px;padding:0 6px;border-radius:4px;background:#f4f4f5;display:flex;align-items:center;justify-content:center}
.src-page .uik-pg-on{background:var(--uik-c);color:#fff}
.src-page .uik-avatar{width:40px;height:40px;border-radius:50%;background:#c0c4cc;color:#fff;display:inline-flex;align-items:center;justify-content:center;font-size:14px;overflow:hidden;vertical-align:middle}
.src-page .uik-avatar-sq{border-radius:6px}
.src-page .uik-icon{display:inline-block;width:16px;height:16px;position:relative;vertical-align:middle;margin-right:4px}
.src-page .uik-empty{display:flex;flex-direction:column;align-items:center;justify-content:center;padding:24px 0;color:#909399;font-size:13px;gap:10px}
.src-page .uik-empty-art{width:76px;height:56px;border-radius:8px;background:linear-gradient(135deg,#f4f5f7,#e8ebf0);border:1px dashed #d3d8e0}
.src-page .uik-skel{padding:8px 0}
.src-page .uik-skel i{display:block;height:14px;border-radius:4px;background:#f2f3f5;margin-bottom:10px}
.src-page .uik-skel i:nth-child(2){width:86%}.src-page .uik-skel i:nth-child(3){width:62%}
.src-page .uik-divider{border-top:1px solid #ebeef5;margin:14px 0;color:#606266;font-size:13px;text-align:center}
.src-page .uik-pg-track{height:8px;border-radius:4px;background:#ebeef5;overflow:hidden;margin:6px 0}
.src-page .uik-pg-track i{display:block;height:100%;background:var(--uik-c)}
.src-page .uik-scrim{position:absolute;left:0;right:0;top:0;bottom:0;background:rgba(0,0,0,.36);z-index:50;display:flex;align-items:center;justify-content:center}
.src-page .uik-dlg{width:82%;max-width:480px;background:#fff;border-radius:8px;box-shadow:0 8px 28px rgba(0,0,0,.18);overflow:hidden}
.src-page .uik-dlg-hd{display:flex;justify-content:space-between;align-items:center;padding:14px 18px;font-size:16px;font-weight:600;color:#303133}
.src-page .uik-dlg-bd{padding:10px 18px;color:#606266;font-size:14px;min-height:60px}
.src-page .uik-dlg-ft{padding:10px 18px 16px;display:flex;justify-content:flex-end;gap:10px}
.src-page .uik-close{font-style:normal;color:#909399;font-size:18px}
.src-page .uik-sheet{align-self:flex-end;width:100%;background:#fff;border-radius:14px 14px 0 0;padding-bottom:12px}
.src-page .uik-navbar{display:flex;align-items:center;justify-content:space-between;height:46px;padding:0 14px;background:#fff;border-bottom:1px solid #ebedf0;font-size:16px;color:#323233}
.src-page .uik-nav-t{font-weight:600;font-size:17px}
.src-page .uik-nav-l,.src-page .uik-nav-r{min-width:56px;color:#1989fa;font-size:14px;display:flex;align-items:center}
.src-page .uik-nav-r{justify-content:flex-end}
.src-page .uik-back-i{flex:0 0 auto;display:inline-block;width:9px;height:9px;margin-right:4px;border-left:2px solid #323233;border-bottom:2px solid #323233;transform:rotate(45deg)}
.src-page:has(.uik-tabbar){height:100%;min-height:0;max-height:100%;flex:0 1 100%;overflow:hidden;padding-bottom:0}
.src-page:has(.uik-tabbar) .uik-cell-group{margin-bottom:8px}
.src-page .uik-tabbar{display:flex;align-items:stretch;height:50px;background:#fff;border-top:1px solid #ebedf0;position:fixed;left:0;right:0;bottom:0;z-index:6;box-shadow:0 -2px 8px rgba(0,0,0,.03)}
.src-page .uik-tbi{flex:1 1 0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;font-size:11px;color:#646566}
.src-page .uik-tbi-on{color:var(--uik-c)}
.src-page .uik-tb-ic{width:17px;height:17px;border-radius:5px;border:1.6px solid currentColor;box-sizing:border-box}
.src-page .uik-cell-group-title{padding:12px 14px 6px;font-size:13px;color:#969799;background:transparent}
.src-page .uik-cell-group{background:#fff}
.src-page .uik-vcard{display:flex;gap:10px;padding:12px 14px;background:#fff;border-bottom:8px solid #f5f6fa}
.src-page .uik-vcard-thumb{flex:0 0 76px;width:76px;height:76px;border-radius:6px;background:linear-gradient(135deg,#e8f0ff,#d6e8ff);display:flex;align-items:center;justify-content:center;color:#91caff;font-size:12px}
.src-page .uik-vcard-bd{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:space-between}
.src-page .uik-vcard-title{font-size:14px;font-weight:600;color:#323233;line-height:1.4}
.src-page .uik-pic-ico{width:30px;height:24px;border:1.8px solid #91caff;border-radius:3px;display:block;position:relative}
.src-page .uik-pic-ico::after{content:"";position:absolute;left:5px;bottom:4px;width:14px;height:10px;background:#91caff;transform:skewX(-24deg)}
.src-page .uik-vcard-desc{font-size:12px;color:#969799;margin-top:4px}
.src-page .uik-vcard-price{color:#ee0a24;font-size:15px;font-weight:700;margin-top:6px}
.src-page .uik-cell{display:flex;align-items:center;justify-content:space-between;padding:12px 14px;background:#fff;border-bottom:1px solid #f2f3f5;font-size:14px;color:#323233;gap:10px}
.src-page .uik-cell-l{flex:0 0 auto;display:flex;flex-direction:column;gap:3px}
.src-page .uik-cell-sub{font-size:12px;color:#969799}
.src-page .uik-cell-v{flex:1 1 auto;text-align:right;color:#969799;display:flex;align-items:center;justify-content:flex-end;gap:4px}
.src-page .uik-arrow{display:inline-block;width:7px;height:7px;border-right:1.5px solid #c8c9cc;border-top:1.5px solid #c8c9cc;transform:rotate(45deg)}
.src-page .uik-grid{display:grid;gap:1px;background:#ebedf0;margin:6px 0}
.src-page .uik-gi{background:#fff;padding:14px 6px;display:flex;flex-direction:column;align-items:center;gap:7px;font-size:12px;color:#323233;text-align:center}
.src-page .uik-gi-ic{width:28px;height:28px;border-radius:8px;background:var(--uik-c-l);border:1px solid var(--uik-c-bd)}
.src-page .uik-notice{display:flex;align-items:center;gap:8px;background:#fffbe8;color:#ed6a0c;padding:8px 12px;font-size:13px}
.src-page .uik-row{display:flex;flex-wrap:wrap;width:100%}
.src-page .uik-container{display:flex;flex-direction:row;align-items:stretch;width:100%}
.src-page .uik-container-col{flex-direction:column}
.src-page .uik-aside{background:#f5f7fa;flex:0 0 auto}
.src-page .uik-main{flex:1 1 auto;min-width:0;padding:12px}
.src-page .uik-hd-ft{background:#fff;border-bottom:1px solid #ebeef5;display:flex;align-items:center;padding:0 14px}
.src-page .uik-child{display:block}
"""


def split_ui_tag(tag):
    """tag 形如 'el-button'/'van-nav-bar' 时返回 ('el', 'button')/('van', 'nav-bar')，否则 None。"""
    t = str(tag or "").lower()
    for p in UI_LIB_PREFIXES:
        if t.startswith(p) and len(t) > len(p):
            return p[:-1], t[len(p):]
    return None


def _kebab_to_camel(name):
    parts = str(name or "").split("-")
    return parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:] if p)


def _norm_key(name):
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


class _Props:
    """在 UI 组件渲染里安全地取属性：支持静态值、:bind、v-model 与 {{}} 插值，失败返回 None。"""

    def __init__(self, renderer, el, scope):
        self.r = renderer
        self.el = el
        self.scope = scope
        self.raw = {}
        for k, v in el.attrs:
            self.raw[str(k).lower()] = v

    def has(self, *names):
        for n in names:
            if n.lower() in self.raw or ("v-bind:" + n.lower()) in self.raw or (":" + n.lower()) in self.raw:
                return True
        return False

    def get(self, *names, **kw):
        default = kw.get("default")
        for n in names:
            nl = n.lower()
            for cand in (nl, ":" + nl, "v-bind:" + nl):
                if cand in self.raw:
                    v = self.raw[cand]
                    return self._eval(v) if cand.startswith((":", "v-bind")) else self._static(v)
        if "v-model" in self.raw and any(
                n.lower() in ("value", "model-value", "modelvalue", "visible", "checked", "active", "current")
                for n in names):
            return self._eval(self.raw["v-model"])
        return default

    def _eval(self, val):
        expr = val.code if isinstance(val, ExprNode) else str(val)
        try:
            return eval_expr(expr, self.scope, "ui-prop")
        except Exception:  # noqa: BLE001
            return None

    def _static(self, val):
        s = "" if val is None else str(val)
        if "{{" in s:
            return self.r._interp_plain(s, self.scope, tolerant=True)
        return s

    def flag(self, *names):
        for n in names:
            nl = n.lower()
            if nl in self.raw and not isinstance(self.raw[nl], ExprNode):
                rv = self.raw[nl]
                if rv is None or str(rv).strip() == "":
                    return True
        v = self.get(*names)
        if v is None or v is False:
            return False
        if isinstance(v, str):
            return v.strip().lower() not in ("", "false", "0", "null", "undefined")
        return bool(v)

    def text(self, *names):
        v = self.get(*names)
        return "" if v is None else _val_str(v)


def render_ui_kit(r, el, scope, lib, comp):
    """尝试把 (lib, comp) 渲染成保真 HTML；未收录的组件返回 None，交由调用方回退。"""
    # 返回 (html, ok)
    p = _Props(r, el, scope)
    ucls = THEME_VAR_CLASS.get(lib, "uik-el")
    orig_tag_cls = el.tag.replace(".", "-")
    r._uik_count += 1

    def T(s):
        s = _val_str(s)
        return r.ctx.T(s) if s else ""

    def children_html():
        return r.render_nodes(el.children, scope)

    def base_attrs(extra_cls="", tag="div", inline_style="", extra_attrs=""):
        cls = " ".join(x for x in ("uik", ucls, extra_cls, orig_tag_cls) if x).strip()
        st = (" style=\"%s\"" % _esc(convert_rpx(inline_style, r.vp_w))) if inline_style else ""
        return '<%s class="%s"%s%s>' % (tag, _esc(cls), st, extra_attrs)

    if comp in ("row",) or (lib in ("el", "van", "a") and comp == "row"):
        st = "display:flex;flex-wrap:wrap;"
        gap = p.get("gutter")
        if gap:
            try:
                st += "margin-left:-%spx;margin-right:-%spx;" % (float(gap) / 2, float(gap) / 2)
            except (TypeError, ValueError):
                pass
        return base_attrs("uik-row", "div", st) + children_html() + "</div>"

    if comp == "col":
        span = p.get("span") or 24
        try:
            pct = max(1.0, min(100.0, float(span) / 24.0 * 100.0))
        except (TypeError, ValueError):
            pct = 100.0
        st = "flex:0 0 %.2f%%;max-width:%.2f%%;" % (pct, pct)
        return base_attrs("uik-col", "div", st) + children_html() + "</div>"

    if comp == "container":
        col = "col" if any(isinstance(c, El) and str(c.tag).endswith(("-main", "-header", "-footer")) for c in el.children) else ""
        return base_attrs("uik-container " + ("uik-container-col" if col else "")) + children_html() + "</div>"
    if comp in ("header", "footer"):
        h = p.text("height") or "60px"
        return base_attrs("uik-hd-ft", "div", "height:%s;min-height:%s" % (h, h)) + children_html() + "</div>"
    if comp == "aside":
        w = p.text("width") or "200px"
        return base_attrs("uik-aside", "div", "width:%s" % w) + children_html() + "</div>"
    if comp == "main":
        return base_attrs("uik-main") + children_html() + "</div>"

    if comp in ("button", "van-button") or comp == "button":
        btype = (p.text("type") or "default").lower()
        tmap = {"default": "", "primary": "primary", "success": "success", "warning": "warning",
                "danger": "danger", "info": "info"}
        cls = "uik-btn uik-btn-" + tmap.get(btype, "default") if tmap.get(btype) else "uik-btn"
        if p.flag("plain", "ghost"):
            cls += " uik-btn-plain"
        if p.flag("round"):
            cls += " uik-btn-round"
        if p.flag("block"):
            cls += " uik-btn-block"
        if p.flag("disabled", "loading"):
            cls += " uik-btn-disabled"
        size = (p.text("size") or "").lower()
        if size in ("small", "mini", "large"):
            cls += " uik-btn-" + size
        inner = children_html()
        if not inner.strip():
            inner = T(p.get("label", "text"))
        color = p.text("color")
        st = ("background:%s;border-color:%s;color:#fff;" % (color, color)) if color else ""
        return base_attrs(cls, "button", st, ' type="button"') + inner + "</button>"

    if comp in ("input", "textarea"):
        is_area = comp == "textarea" or (p.text("type").lower() == "textarea")
        ph = p.get("placeholder", "message") or ""
        val = p.get("model-value", "value") or ""
        size = (p.text("size") or "").lower()
        cls = "uik-input" + (" uik-textarea" if is_area else "") + (" uik-input-sm" if size == "small" else "")
        if p.flag("disabled", "readonly"):
            cls += " uik-input-ro"
        if is_area:
            vtxt = T(val)
            inner = '<textarea placeholder="%s">%s</textarea>' % (T(ph), vtxt)
        else:
            vtxt = T(val)
            inner = '<input type="text" value="%s" placeholder="%s">' % (vtxt, T(ph))
        extra_style = "background:transparent" if lib == "van" else ""
        return base_attrs(cls, "div", extra_style) + inner + "</div>"

    if comp in ("select", "cascader", "date-picker", "time-picker", "picker"):
        ph = p.get("placeholder") or ""
        val = p.get("model-value", "value")
        vstr = _val_str(val) if val is not None else ""
        shown = vstr or _val_str(ph)
        # 若子级有 option 且匹配当前 value，显示其 label 而不是裸 value（贴近真实下拉框）
        if vstr:
            for opt in (c for c in el.children if isinstance(c, El) and split_ui_tag(c.tag) and split_ui_tag(c.tag)[1] in ("option", "select-option")):
                op = _Props(r, opt, scope)
                if _val_str(op.get("value")) == vstr:
                    lbl = op.text("label", "name")
                    if lbl:
                        shown = lbl
                    break
        inner = '<span class="%s">%s</span>' % ("" if vstr else "uik-ph", T(shown) if shown else "")
        return base_attrs("uik-input") + inner + '<i class="uik-caret"></i></div>'

    if comp == "search":
        ph = p.get("placeholder", "label") or ""
        vstr = _val_str(p.get("model-value", "value") or "")
        inp = '<input type="text" value="%s" placeholder="%s">' % (T(vstr), T(ph))
        return base_attrs("uik-search") + '<div class="uik-input"><i class="uik-mag"></i>' + inp + "</div></div>"

    if comp == "form":
        return base_attrs("uik-form") + children_html() + "</div>"

    if comp == "form-item":
        label = p.text("label", "title")
        inner = children_html()
        if not inner.strip():
            inner = '<div class="uik-input"><span class="uik-ph"></span></div>'
        lbl_html = T(label) if label else ""
        cls = "uik-form-item" + (" uik-form-item-col" if (p.text("label-position") == "top") else "")
        return base_attrs(cls) + '<div class="uik-fi-label">%s</div><div class="uik-fi-ctrl">%s</div>' % (lbl_html, inner) + "</div>"

    if comp == "field":  # van-field
        label = p.text("label")
        ph = p.get("placeholder") or ""
        val = _val_str(p.get("model-value", "value") or "")
        shown = val or _val_str(ph)
        inp = '<div class="uik-input" style="border:0;padding:0;min-width:80px"><span class="%s">%s</span></div>' % (
            "" if val else "uik-ph", T(shown) if shown else "")
        return base_attrs("uik-cell van-cell") + '<div class="uik-cell-l">%s</div>' % T(label) + '<div class="uik-cell-v">' + inp + "</div></div>"

    if comp == "switch":
        on = p.flag("model-value", "value", "checked") or p.flag("checked-children")
        core = base_attrs("uik-switch" + (" uik-on" if on else ""), "span") + "<i></i></span>"
        at, it = p.text("active-text"), p.text("inactive-text")
        if at or it:
            lbl = (T(at) if at and on else "") or (T(it) if it and not on else "")
            return '<span style="display:inline-flex;align-items:center;gap:6px">' + core + '<span>%s</span></span>' % lbl
        return core

    if comp in ("radio", "checkbox"):
        kind = "uik-radio" if comp == "radio" else "uik-check"
        mv = p.get("model-value", "value", "checked")
        lbl = p.get("label")
        inner_txt = children_html()
        if not inner_txt.strip() and lbl is not None:
            inner_txt = T(lbl)
        if isinstance(mv, bool):
            on = mv
        else:
            on = False  # 具体选中态由 group 统一回填
        item = base_attrs("uik-choice", "span") + '<i class="%s%s"></i>' % (kind, " uik-on" if on else "") + "<span>%s</span></span>" % inner_txt
        # 用隐藏标记交给 group 处理 checked 态，简单场景直接由 group 重写
        return item.replace('class="uik-choice', 'data-uik-choice="%s" class="uik-choice' % (_esc(_val_str(lbl)) if lbl is not None else ""), 1)

    if comp in ("radio-group", "checkbox-group"):
        mv = p.get("model-value", "value")
        kind = "uik-radio" if comp == "radio-group" else "uik-check"
        inner = children_html()
        parts = inner.split('data-uik-choice="')
        fixed = [parts[0]]
        for seg in parts[1:]:
            val_s, rest = seg.split('"', 1)
            on = _js_loose_match(mv, val_s) or (isinstance(mv, list) and val_s in [_val_str(x) for x in mv])
            rest = rest.replace('class="' + kind + '"', 'class="' + kind + (" uik-on" if on else "") + '"', 1)
            fixed.append(val_s + '"' + rest)
        inner = "".join(fixed)
        return base_attrs("uik-choice-group") + inner + "</div>"

    if comp == "slider":
        try:
            pct = max(0.0, min(100.0, float(p.get("model-value", "value") or 0)))
        except (TypeError, ValueError):
            pct = 0.0
        return base_attrs("uik-slider") + '<i style="width:%.1f%%"></i><b style="left:%.1f%%"></b>' % (pct, pct) + "</div>"

    if comp == "rate":
        n = 5
        try:
            on_n = max(0, min(5, int(float(p.get("model-value", "value") or 0))))
        except (TypeError, ValueError):
            on_n = 0
        stars = "".join('<span style="color:%s">★</span>' % ("#f7ba2a" if i < on_n else "#e4e7ed") for i in range(n))
        return base_attrs("uik-rate") + stars + "</div>"

    if comp == "input-number":
        val = p.get("model-value", "value")
        return base_attrs("uik-inum") + "<span>-</span><b>%s</b><span>+</span>" % T(val) + "</div>"

    if comp == "table":
        return _render_table(r, el, scope, p, ucls, orig_tag_cls)

    if comp == "tag":
        t = (p.text("type") or "").lower()
        cls = "uik-tag uik-tag-" + t if t in ("success", "warning", "danger", "info") else "uik-tag"
        inner = children_html() or T(p.get("text", "label"))
        return base_attrs(cls, "span") + inner + "</span>"

    if comp == "badge":
        content = p.get("value", "content") or ""
        inner = children_html()
        b = '<span class="uik-badge">%s</span>' % (T(content) if content != "" else "") if str(content) != "0" or content == 0 else ""
        return base_attrs("uik-badge-wrap", "span") + inner + b + "</span>"

    if comp == "card" and lib == "van":
        title = p.text("title", "name")
        desc = p.text("desc", "description")
        price = p.text("price", "amount")
        pr = price
        hd = '<div class="uik-vcard-title">%s</div>' % T(title) if title else ""
        dc = '<div class="uik-vcard-desc">%s</div>' % T(desc) if desc else ""
        pc = '<div class="uik-vcard-price">%s</div>' % T(pr) if pr else ""
        return base_attrs("uik-vcard") + '<div class="uik-vcard-thumb"><i class="uik-pic-ico"></i></div><div class="uik-vcard-bd">%s%s%s%s</div></div>' % (hd, dc, pc, children_html())
    if comp == "card":
        title = p.text("header", "title")
        hd = '<div class="uik-card-hd"><span>%s</span></div>' % T(title) if title else ""
        return base_attrs("uik-card") + hd + '<div class="uik-card-bd">' + children_html() + "</div></div>"

    if comp == "alert":
        t = (p.text("type") or "info").lower()
        cls = "uik-alert" + (" uik-alert-" + t if t in ("success", "warning", "error") else "")
        title = p.text("title", "message", "description")
        inner = children_html()
        return base_attrs(cls) + '<div>%s</div>%s' % (T(title) if title else "", inner) + "</div>"

    if comp in ("tabs",):
        panes = [c for c in el.children if isinstance(c, El) and split_ui_tag(c.tag) and split_ui_tag(c.tag)[1] in ("tab-pane", "tab")]
        active_idx = 0
        mv = p.get("model-value", "active", "value")
        labels = []
        for i, pane in enumerate(panes):
            pp = _Props(r, pane, scope)
            labels.append(pp.text("label", "title"))
            if mv is not None and (str(mv) == str(pp.get("name")) or str(mv) == str(i)):
                active_idx = i
        hd = "".join(
            '<div class="uik-tab%s">%s</div>' % (" uik-tab-on" if i == active_idx else "", T(lb))
            for i, lb in enumerate(labels) if lb is not None
        )
        if panes:
            body = '<div class="uik-tabs-bd">' + r.render_nodes(panes[active_idx].children, scope) + "</div>"
        else:
            body = '<div class="uik-tabs-bd">' + children_html() + "</div>" if el.children else ""
        return base_attrs("uik-tabs") + '<div class="uik-tabs-hd">%s</div>' % hd + body + "</div>"

    if comp in ("tab-pane", "tab"):
        return base_attrs("uik-tabpane") + children_html() + "</div>"

    if comp == "collapse":
        items = [c for c in el.children if isinstance(c, El) and split_ui_tag(c.tag) and split_ui_tag(c.tag)[1] == "collapse-item"]
        if items:
            out = []
            for i, it in enumerate(items):
                pp = _Props(r, it, scope)
                title = pp.text("title") or pp.text("name")
                body = r.render_nodes(it.children, scope) if i == 0 else ""
                out.append('<div class="uik-collapse-item"><div class="uik-collapse-hd"><span>%s</span><i class="uik-caret"></i></div>%s</div>' % (
                    T(title) if title else "", ('<div class="uik-collapse-bd">' + body + "</div>") if body else ""))
            return base_attrs("uik-collapse") + "".join(out) + "</div>"
        return base_attrs("uik-collapse") + children_html() + "</div>"

    if comp in ("menu", "menu-item", "submenu", "dropdown-menu", "dropdown-item"):
        if comp in ("menu", "dropdown-menu"):
            mode = (p.text("mode") or "vertical").lower()
            cls = "uik-menu-h" if mode == "horizontal" else "uik-menu-v"
            return base_attrs("uik-menu " + cls) + children_html() + "</div>"
        if comp == "submenu":
            title = p.text("title", "label")
            return base_attrs("uik-menu-item") + T(title) + children_html() + "</div>"
        return base_attrs("uik-menu-item") + (children_html() or T(p.get("label", "title"))) + "</div>"

    if comp == "breadcrumb":
        items = []
        for c in el.children:
            if isinstance(c, El):
                txt = r.render_nodes(c.children, scope)
                items.append('<span class="sep">/</span>' if items else "")
                items.append("<span>%s</span>" % txt)
        return base_attrs("uik-crumb") + "".join(items) + "</div>"
    if comp == "breadcrumb-item":
        return base_attrs("") + children_html() + "</div>"

    if comp in ("steps", "step"):
        if comp == "steps":
            items = [c for c in el.children if isinstance(c, El)]
            out = []
            for i, it in enumerate(items):
                pp = _Props(r, it, scope)
                t = pp.text("title", "label")
                out.append('<div class="uik-step%s"><div class="uik-step-n">%d</div><span>%s</span></div>' % (
                    " uik-step-on" if i == 0 else "", i + 1, T(t) if t else ""))
            return base_attrs("uik-steps") + "".join(out) + "</div>"
        return base_attrs("uik-step") + children_html() + "</div>"

    if comp == "pagination":
        try:
            total = max(1, min(7, int(p.get("total") or 5)))
        except (TypeError, ValueError):
            total = 5
        cur = p.get("current-page", "current", "page") or 1
        try:
            cur_i = max(1, int(cur))
        except (TypeError, ValueError):
            cur_i = 1
        nums = "".join('<span class="uik-pg-n%s">%d</span>' % (" uik-pg-on" if i == cur_i else "", i) for i in range(1, total + 1))
        return base_attrs("uik-pager") + '<span class="uik-pg-n">‹</span>' + nums + '<span class="uik-pg-n">›</span></div>'

    if comp == "avatar":
        inner = children_html()
        sq = " uik-avatar-sq" if p.text("shape") == "square" else ""
        return base_attrs("uik-avatar" + sq, "span") + (inner if inner.strip() else '<i class="uik-tb-ic" style="opacity:.5"></i>') + "</span>"

    if comp == "image":
        src_val = _val_str(p.get("src") or "")
        uri = r._resolve_image(src_val)
        if uri:
            from page_source_html import _IMG_MIME  # noqa: F401
            st = "width:100px;height:100px;object-fit:cover;display:inline-block;"
            return '<img src="%s" style="%s" alt="">' % (_esc(uri), st)
        return base_attrs("uik-img-box", "div") + '<img class="src-img" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">' + "</div>"

    if comp == "icon":
        name = (p.text("name") or "").lower()
        glyph = "›" if "right" in name or name == "arrow" else ("‹" if "left" in name else ("✓" if "success" in name or "check" in name else ""))
        if glyph:
            return '<i class="uik-icon" style="text-align:center;font-style:normal;line-height:16px">' + glyph + "</i>"
        return '<i class="uik-icon"></i>'

    if comp == "empty":
        desc = p.text("description", "text")
        return base_attrs("uik-empty") + '<div class="uik-empty-art"></div>' + ('<div>%s</div>' % T(desc) if desc else "") + "</div>"

    if comp in ("skeleton", "loading"):
        return base_attrs("uik-skel") + "<i></i><i></i><i></i></div>"

    if comp == "divider":
        return base_attrs("uik-divider") + children_html() + "</div>"

    if comp == "progress":
        try:
            pct = max(0, min(100, int(float(p.get("percentage", "value") or 0))))
        except (TypeError, ValueError):
            pct = 0
        return base_attrs("uik-pg-wrap") + '<div class="uik-pg-track"><i style="width:%d%%"></i></div></div>' % pct

    if comp in ("dialog", "drawer", "popup", "modal"):
        vis = p.get("model-value", "visible", "show", "open")
        if vis is None:
            return ""  # 未显式打开时不画弹窗（默认关闭态）
        truthy = vis if isinstance(vis, bool) else str(vis).lower() not in ("", "false", "0", "null")
        if not truthy:
            return ""
        title = p.text("title")
        inner = children_html()
        if lib == "van" and comp == "popup" or (comp == "drawer"):
            return '<div class="uik uik-scrim" style="align-items:flex-end">' + \
                '<div class="uik-sheet"><div class="uik-dlg-hd"><span>%s</span><i class="uik-close">×</i></div>' \
                '<div class="uik-dlg-bd">%s</div></div></div>' % (T(title) if title else "", inner)
        return '<div class="uik uik-scrim">' + \
            '<div class="uik-dlg"><div class="uik-dlg-hd"><span>%s</span><i class="uik-close">×</i></div>' \
            '<div class="uik-dlg-bd">%s</div></div></div>' % (T(title) if title else "", inner)

    if comp == "nav-bar" or (comp == "navbar"):
        title = p.text("title")
        lt = p.text("left-text")
        rt = p.text("right-text")
        left_arrow = '<i class="uik-back-i"></i>' if p.flag("left-arrow") else ""
        return base_attrs("uik-navbar") + \
            '<span class="uik-nav-l">%s%s</span><div class="uik-nav-t">%s</div><span class="uik-nav-r">%s</span>' % (
                left_arrow, T(lt) if lt else "", T(title) if title else "", T(rt) if rt else "") + "</div>"

    if comp == "tabbar":
        items = [c for c in el.children if isinstance(c, El)]
        active = p.get("model-value", "value") or 0
        try:
            active_i = int(active)
        except (TypeError, ValueError):
            active_i = 0
        out = []
        for i, it in enumerate(items):
            pp = _Props(r, it, scope)
            txt = pp.text("text", "label", "title")
            nm = pp.get("name")
            on = (nm is not None and str(nm) == str(active)) or (nm is None and i == active_i)
            out.append('<div class="uik-tbi%s"><i class="uik-tb-ic"></i><span>%s</span></div>' % (
                " uik-tbi-on" if on else "", T(txt) if txt else ""))
        return base_attrs("uik-tabbar") + "".join(out) + "</div>"

    if comp == "tabbar-item":
        txt = p.text("text", "title", "label") or children_html()
        return base_attrs("uik-tbi", "div") + '<i class="uik-tb-ic"></i><span>%s</span>' % (T(txt) if txt else "") + "</div>"

    if comp == "cell":
        title = p.text("title")
        sub = p.text("label")
        val = p.get("value")
        inner = children_html()
        left = T(title) if title else ""
        if sub:
            left = '<div>%s</div><div class="uik-cell-sub">%s</div>' % (left, T(sub))
        right = inner if inner.strip() else (T(val) if val is not None and val != "" else "")
        arrow = '<i class="uik-arrow"></i>' if p.flag("is-link", "arrow") else ""
        return base_attrs("uik-cell van-cell") + '<div class="uik-cell-l">%s</div>' % left + \
            '<div class="uik-cell-v">%s%s</div>' % (right, arrow) + "</div>"

    if comp == "cell-group":
        gt = p.text("title")
        ghd = '<div class="uik-cell-group-title">%s</div>' % T(gt) if gt else ""
        return base_attrs("uik-cell-group") + ghd + children_html() + "</div>"

    if comp == "grid":
        cn = p.get("column-num", "span") or 4
        try:
            cn = max(1, min(5, int(cn)))
        except (TypeError, ValueError):
            cn = 4
        items = [c for c in el.children if isinstance(c, El)]
        out = []
        for it in items:
            pp = _Props(r, it, scope)
            txt = pp.text("text", "title", "label")
            out.append('<div class="uik-gi"><i class="uik-gi-ic"></i><span>%s</span></div>' % (T(txt) if txt else ""))
        return base_attrs("uik-grid", "div", "grid-template-columns:repeat(%d,1fr)" % cn) + "".join(out) + "</div>"

    if comp == "grid-item":
        txt = p.text("text", "title")
        return base_attrs("uik-gi") + '<i class="uik-gi-ic"></i><span>%s</span>' % (T(txt) if txt else children_html()) + "</div>"

    if comp == "notice-bar":
        txt = p.get("text", "content") or children_html()
        return base_attrs("uik-notice") + ('<span>%s</span>' % T(txt) if isinstance(txt, (str, int, float)) else txt) + "</div>"

    if comp in ("list", "sticky", "swipe-cell", "dropdown", "tooltip", "popover", "space"):
        return children_html()

    return None


def _js_loose_match(a, b):
    if a is None or b is None:
        return False
    return str(a) == str(b) or str(a).lower() == str(b).lower()


def _render_table(r, el, scope, p, ucls, orig_tag_cls):
    cols = []
    for c in el.children:
        if isinstance(c, El):
            st = split_ui_tag(c.tag)
            if st and st[1] == "table-column":
                cp = _Props(r, c, scope)
                lbl = cp.text("label", "title")
                prop = cp.text("prop", "data-index", "key")
                if lbl or prop:
                    cols.append((lbl, prop))
    if not cols:
        raw_cols = scope.get("columns") if isinstance(scope, dict) else None
        if isinstance(raw_cols, list):
            for item in raw_cols:
                if isinstance(item, dict):
                    cols.append((_val_str(item.get("label") or item.get("title") or ""), _val_str(item.get("prop") or item.get("dataIndex") or item.get("key") or "")))
                elif isinstance(item, str):
                    cols.append((item, item))
    rows = []
    for attr_name in (":data", "v-bind:data", ":data-source", "v-bind:data-source", ":list"):
        for k, v in el.attrs:
            if str(k).lower() == attr_name:
                expr = v.code if isinstance(v, ExprNode) else str(v)
                try:
                    val = eval_expr(expr, scope, "table-data")
                    if isinstance(val, list):
                        rows = val
                except Exception:  # noqa: BLE001
                    rows = []
    if not cols and not rows:
        return None
    if not cols and rows and isinstance(rows[0], dict):
        cols = [(_val_str(k), _val_str(k)) for k in list(rows[0].keys())[:6]]
    thead = "".join("<th>%s</th>" % (r.ctx.T(lbl) if lbl else "") for lbl, _ in cols)
    trs = []
    for row in rows[:8]:
        if isinstance(row, dict):
            tds = []
            for _, prop in cols:
                cv = row.get(prop, "")
                if cv is None:
                    cv = ""
                tds.append("<td>%s</td>" % (r.ctx.T(_val_str(cv)) if cv != "" else ""))
            trs.append("<tr>" + "".join(tds) + "</tr>")
    if not trs:
        trs.append('<tr><td colspan="%d" class="uik-td-empty"></td></tr>' % max(1, len(cols)))
    html = '<div class="uik %s uik-table-wrap %s"><table class="uik-table"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
        ucls, orig_tag_cls, thead, "".join(trs))
    return html
