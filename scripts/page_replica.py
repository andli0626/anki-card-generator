#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""页面静态复刻：页面在本机跑不起来时，按源码证据绘制自包含 HTML 再截成图（page_mock）。

两条截图路径，优先级固定：
  1. 页面能在本机真实启动 → page_shots.py 实拍（image_origin=page_live，图注「页面实拍：」）；
  2. 缺私服依赖 / 后端 / 设备宿主，跑不起来 → 本脚本按源码做静态复刻
     （image_origin=page_mock，图注「页面复刻（静态）：」，图顶部固定标识条「页面静态复刻（非真机）· 依据源码绘制」）。

硬约束（违反即报错退出，不产出可挂卡的空图、不留半成品）：
  - HTML 自包含离线：无 <script>、无 CDN / 外链字体 / 远程图片 / @import / iframe；浏览器层阻断 HTTP(S)；
  - 每页必须填存在的源码文件与行号，渲染出的文案必须能在这些源码里找到；示例数据只能写进 sample_texts 并在报告单列；
  - 静态复刻不得冒充实拍：图注 / 报告 / image_origin 三处一致。

用法：
  python3 page_replica.py plan   --root <工程根> --out <plan/pages.json>
  python3 page_replica.py render --plan <plan/pages.json> --out <figs/pages> [--attach cards.json --image-prefix figs/pages/]
"""
import argparse
import hashlib
import html as html_mod
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import browser_shot  # noqa: E402
import page_source_html  # noqa: E402

SCHEMA = "page_replica/v1"
REPORT_SCHEMA = "page_report/v2"
LABEL_TEXT = "页面静态复刻（非真机）· 依据源码绘制"
LABEL_BAR_H = 28
CAPTION_MOCK_PREFIX = "页面复刻（静态）："
CAPTION_LIVE_PREFIX = "页面实拍："
MOCK_FORBIDDEN_WORDS = ("实拍", "真机截图", "运行截图", "真机")

PLATFORMS = {
    "web": {"viewport": [1440, 900], "label": "桌面 Web"},
    "h5": {"viewport": [390, 844], "label": "移动 H5"},
    "miniprogram": {"viewport": [375, 812], "label": "微信小程序"},
    "android": {"viewport": [360, 800], "label": "Android 原生"},
    "ios": {"viewport": [375, 812], "label": "iOS 原生"},
}


class ReplicaError(Exception):
    pass


def _fail(msg):
    raise ReplicaError(msg)


def esc(s):
    return html_mod.escape("" if s is None else str(s), quote=True)


def _nz(s):
    return re.sub(r"\s+", "", str(s or ""))


# --------------------------------------------------------------------------- 源码证据
def parse_lines(spec, total, file_label=""):
    """'12' / '1-120' / None → (start, end)，1-based 闭区间。"""
    if spec in (None, ""):
        return (1, total) if total > 0 else (1, 0)
    m = re.match(r"^\s*(\d+)\s*(?:[-–~]\s*(\d+))?\s*$", str(spec))
    if not m:
        _fail("源码行号格式不对：%s（%s），应写 12 或 12-40" % (spec, file_label))
    a = int(m.group(1))
    b = int(m.group(2) or a)
    if a < 1 or b < a or (total and b > total):
        _fail("源码行号越界：%s %s（文件共 %d 行）" % (file_label, spec, total))
    return a, b


def load_sources(root, sources, page_name):
    """读取并校验每页声明的源码证据，返回 [{file, lines, start, end, sha256, n_lines, text}]。"""
    if not isinstance(sources, list) or not sources:
        _fail("[%s] 没有声明 sources（每页必须填存在的源码文件与行号）" % page_name)
    out = []
    for s in sources:
        if not isinstance(s, dict) or not s.get("file"):
            _fail("[%s] sources 条目缺 file：%r" % (page_name, s))
        rel = str(s["file"])
        path = Path(rel) if os.path.isabs(rel) else (Path(root) / rel)
        if not path.is_file():
            _fail("[%s] 源码文件不存在：%s" % (page_name, path))
        raw = path.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        lines = text.split("\n")
        n_lines = len(lines) - (1 if lines and lines[-1] == "" else 0)
        a, b = parse_lines(s.get("lines"), n_lines, rel)
        out.append({
            "file": rel, "lines": "%d-%d" % (a, b), "start": a, "end": b,
            "sha256": hashlib.sha256(raw).hexdigest(), "n_lines": n_lines,
            "role": s.get("role") or "page",
            "text": "\n".join(lines[a - 1:b]),
        })
    return out


def verify_texts(texts, sources, sample_texts, page_name):
    """渲染出的每条可见文案必须能在 sources 行区间内找到，或已被 sample_texts 显式声明。

    返回 (sample_used, missing)：
      sample_used —— 实际用到并写进报告的示例文案；missing —— 既不在源码也不在 sample_texts 的文案。
    """
    blob = _nz("\n".join(s["text"] for s in sources))
    samples = {}
    for s in sample_texts or []:
        samples[_nz(s)] = str(s)
    used, missing = [], []
    for item in texts:
        txt = item[0] if isinstance(item, (tuple, list)) else item
        key = _nz(txt)
        if not key:
            continue
        if key in blob:
            continue
        if key in samples:
            if samples[key] not in used:
                used.append(samples[key])
            continue
        # 也允许「源码模板 + 示例数据」拼出的复句（如「发布部门：{{ dept }}」→「发布部门：南京市工信局」）：
        # 按空白与冒号拆段后，逐段必须落在源码证据里或命中 sample_texts，命中的示例段记入 used
        parts = [p for p in re.split(r"[\s:：]+", str(txt)) if p]
        if len(parts) > 1 and all((p in blob or p in samples) for p in parts):
            for part in parts:
                if part in samples and samples[part] not in used:
                    used.append(samples[part])
            continue
        missing.append(str(txt))
    return used, missing


# --------------------------------------------------------------------------- CSS / 画架
BASE_CSS = r"""
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:#c9ced8}
body{width:__W__px;height:__TOTAL_H__px;overflow:hidden;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif;color:#1f2329;font-size:14px;line-height:1.5}
#shot{width:__W__px;height:__TOTAL_H__px;display:flex;flex-direction:column}
.replica-label{flex:0 0 __LABEL_H__px;height:__LABEL_H__px;background:#fff3cd;border-bottom:1px solid #e0bf55;color:#6b4e00;font-size:12.5px;font-weight:700;letter-spacing:.6px;display:flex;align-items:center;justify-content:center;white-space:nowrap}
.frame{position:relative;flex:1 1 auto;height:__H__px;width:__W__px;display:flex;flex-direction:column;overflow:hidden;background:#f5f6f8}
.pg{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;overflow:hidden}
/* ---- web 壳 ---- */
.chrome-web{flex:0 0 44px;height:44px;background:#e9edf2;display:flex;align-items:center;padding:0 14px;border-bottom:1px solid #d5dae1}
.dot{width:11px;height:11px;border-radius:50%;display:inline-block;margin-right:6px}
.dot.r{background:#ff5f57}.dot.y{background:#febc2e}.dot.g{background:#28c840}
.addr{flex:1;margin-left:10px;background:#fff;border-radius:14px;height:26px;line-height:26px;padding:0 12px;font-size:12px;color:#5f6b7a;white-space:nowrap;overflow:hidden}
.web-layout{flex:1 1 auto;min-height:0;display:flex}
.wb-side{flex:0 0 __SIDE_W__px;width:__SIDE_W__px;background:#1d2c48;color:#fff;padding:16px 12px;display:flex;flex-direction:column}
.wb-side-title{font-size:17px;font-weight:700;padding:6px 10px 18px;white-space:nowrap;overflow:hidden}
.wb-side-item{display:flex;align-items:center;height:40px;padding:0 12px;border-radius:8px;font-size:14px;color:#c7d2e5;margin-bottom:4px;white-space:nowrap}
.wb-side-item.on{background:#2f6bff;color:#fff;font-weight:600}
.wb-main{flex:1 1 auto;min-width:0;display:flex;flex-direction:column;overflow:hidden}
.wb-nav{flex:0 0 56px;height:56px;background:#fff;border-bottom:1px solid #e5e8ee;display:flex;align-items:center;padding:0 24px;gap:26px}
.wb-brand{font-size:17px;font-weight:700;color:#1d2c48;white-space:nowrap}
.wb-menu{display:flex;gap:22px;font-size:14px;color:#4a5568;white-space:nowrap}
.wb-menu .on{color:#2f6bff;font-weight:600}
.wb-right{margin-left:auto;font-size:13px;color:#2f6bff;font-weight:600;white-space:nowrap}
.wb-body{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;overflow:hidden;background:#f3f5f8;padding-top:6px}
/* ---- 手机状态栏 ---- */
.sb{flex:0 0 auto;display:flex;align-items:center;justify-content:space-between;color:#111;font-weight:600}
.sb-h5{height:44px;padding:0 24px;font-size:14px;background:#fff}
.sb-miniprogram{height:44px;padding:0 24px;font-size:14px;background:#fff}
.sb-ios{height:47px;padding:0 26px 0 30px;font-size:15px;background:#fff}
.sb-android{height:28px;padding:0 14px;font-size:12px;background:#fff}
.sb-r{display:flex;align-items:center}
.sb-r .bar{display:inline-block;width:3px;background:#111;border-radius:1px;margin-left:2px}
.sb-r .b1{height:4px}.sb-r .b2{height:6px}.sb-r .b3{height:8px}
.sb-r .bat{display:inline-block;width:22px;height:11px;border:1.4px solid #111;border-radius:3px;margin-left:6px;position:relative}
.sb-r .bat::after{content:"";position:absolute;left:1.5px;top:1.5px;bottom:1.5px;width:13px;background:#111;border-radius:1px}
/* ---- 原生导航 / 胶囊 / 底部条 ---- */
.appbar{flex:0 0 44px;height:44px;display:flex;align-items:center;padding:0 14px;background:#fff;position:relative}
.ab-title{flex:1;font-size:17px;font-weight:700;text-align:center;white-space:nowrap;overflow:hidden}
.ab-back{flex:0 0 12px;width:10px;height:10px;border-left:2px solid #111;border-bottom:2px solid #111;transform:rotate(45deg);margin-left:3px}
.ab-right{flex:0 0 auto;min-width:12px;font-size:14px;color:#2f6bff;text-align:right;white-space:nowrap}
.and-bar{border-bottom:1px solid #eceef1}
.and-bar .ab-title{text-align:left;margin-left:8px;font-size:18px}
.and-bar .ab-back{flex-basis:14px}
.ios-bar{border-bottom:1px solid #e9eaee}
.wx-cap{position:absolute;right:10px;top:51px;width:86px;height:30px;border-radius:15px;border:1px solid rgba(0,0,0,.12);background:rgba(255,255,255,.92);display:flex;align-items:center;justify-content:space-around;z-index:9}
.wx-cap .d{display:flex;gap:3px}
.wx-cap .d i{display:block;width:5px;height:5px;border-radius:50%;background:#111}
.wx-cap .d i.m{width:8px;height:8px;margin-top:-2px}
.wx-cap .sep{width:1px;height:18px;background:rgba(0,0,0,.14)}
.wx-cap .o{display:block;width:15px;height:15px;border:2px solid #111;border-radius:50%;position:relative}
.wx-cap .o::after{content:"";position:absolute;left:4px;top:4px;width:4px;height:4px;background:#111;border-radius:50%}
.hind{flex:0 0 22px;height:22px;display:flex;align-items:center;justify-content:center;background:#fff}
.hind i{display:block;width:130px;height:5px;border-radius:3px;background:#111}
.anav{flex:0 0 46px;height:46px;background:#fff;display:flex;align-items:center;justify-content:space-around;border-top:1px solid #eceef1}
.a-back{width:0;height:0;border-top:8px solid transparent;border-bottom:8px solid transparent;border-right:13px solid #7b8390}
.a-home{width:15px;height:15px;border:2px solid #7b8390;border-radius:50%}
.a-rec{width:14px;height:14px;border:2px solid #7b8390;border-radius:3px}
/* ---- 声明式块 ---- */
.tabs{flex:0 0 44px;height:44px;display:flex;background:#fff;border-bottom:1px solid #eef0f3}
.tab{flex:1;display:flex;align-items:center;justify-content:center;font-size:15px;color:#646a73;position:relative;white-space:nowrap}
.tab.on{color:#1f2329;font-weight:700}
.tab.on::after{content:"";position:absolute;bottom:0;left:50%;transform:translateX(-50%);width:22px;height:3px;border-radius:2px;background:#2f6bff}
.search{flex:0 0 auto;display:flex;gap:8px;padding:10px 12px;background:#fff;align-items:center}
.search-box{flex:1;height:36px;border-radius:18px;background:#f2f3f5;display:flex;align-items:center;padding:0 13px;color:#9aa0a8;font-size:13px;gap:8px;white-space:nowrap;overflow:hidden}
.ico-search{flex:0 0 12px;width:12px;height:12px;border:1.6px solid #9aa0a8;border-radius:50%;position:relative;display:inline-block}
.ico-search::after{content:"";position:absolute;right:-4px;bottom:-3px;width:6px;height:1.6px;background:#9aa0a8;transform:rotate(45deg)}
.search-btn{flex:0 0 auto;height:36px;padding:0 15px;border-radius:18px;background:#2f6bff;color:#fff;font-size:13px;font-weight:600;display:flex;align-items:center;white-space:nowrap}
.filters{flex:0 0 auto;display:flex;gap:8px;padding:9px 12px 11px;background:#fff;border-bottom:1px solid #f0f1f3;overflow:hidden}
.chip{flex:0 0 auto;height:30px;padding:0 12px;border-radius:15px;background:#f2f3f5;color:#4e5969;font-size:13px;display:flex;align-items:center;white-space:nowrap}
.chip.on{background:#e8f0ff;color:#2f6bff;font-weight:600}
.banner{flex:0 0 auto;margin:12px;border-radius:14px;padding:16px;background:#2f6bff;color:#fff}
.banner-title{font-size:17px;font-weight:700}
.banner-sub{font-size:12.5px;margin-top:4px;opacity:.92}
.banner-tag{display:inline-block;margin-top:9px;font-size:11.5px;background:rgba(255,255,255,.22);border-radius:10px;padding:2px 9px;white-space:nowrap}
.section{flex:0 0 auto;display:flex;align-items:baseline;padding:14px 14px 8px}
.section-title{font-size:15px;font-weight:700}
.section-sub{font-size:12px;color:#86909c;margin-left:8px}
.section-more{margin-left:auto;font-size:12px;color:#2f6bff;white-space:nowrap}
.cards{display:flex;flex-direction:column;gap:10px;padding:0 12px}
.card{background:#fff;border-radius:12px;padding:13px 14px;box-shadow:0 1px 2px rgba(20,30,50,.06)}
.card-top{display:flex;align-items:center;gap:8px}
.card-title{flex:1;min-width:0;font-size:14.5px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.card-badge{flex:0 0 auto;font-size:11px;color:#2f6bff;background:#e8f0ff;border-radius:4px;padding:1px 6px;white-space:nowrap}
.card-sub{font-size:12.5px;color:#4e5969;margin-top:4px}
.card-desc{font-size:12.5px;color:#4e5969;margin-top:6px;line-height:1.55}
.card-tags{display:flex;gap:6px;margin-top:9px;flex-wrap:nowrap;overflow:hidden}
.card-tag{flex:0 0 auto;font-size:11px;color:#4e5969;background:#f2f3f5;border-radius:4px;padding:1px 6px;white-space:nowrap}
.card-meta{font-size:12px;color:#86909c;margin-top:8px;display:flex;gap:12px;white-space:nowrap;overflow:hidden}
.list{background:#fff;margin:0 12px;border-radius:12px;overflow:hidden}
.row{display:flex;align-items:center;min-height:48px;padding:9px 14px;border-bottom:1px solid #f2f3f5;gap:10px}
.row:last-child{border-bottom:0}
.row-main{flex:1;min-width:0}
.row-label{font-size:14px}
.row-desc{font-size:12px;color:#86909c;margin-top:3px}
.row-value{flex:0 0 auto;font-size:13px;color:#86909c;white-space:nowrap}
.row-arrow{flex:0 0 auto;color:#c0c6cf;font-size:18px;line-height:1}
.grid{display:grid;gap:10px;padding:4px 12px}
.g-item{display:flex;flex-direction:column;align-items:center;gap:6px;padding:6px 0}
.g-ico{width:44px;height:44px;border-radius:12px;background:#e8f0ff;color:#2f6bff;font-weight:700;font-size:17px;display:flex;align-items:center;justify-content:center;white-space:nowrap}
.g-label{font-size:12.5px;color:#1f2329;white-space:nowrap}
.form{background:#fff;margin:0 12px;border-radius:12px;padding:2px 14px}
.f-row{display:flex;align-items:center;min-height:50px;border-bottom:1px solid #f2f3f5;gap:10px}
.f-row:last-child{border-bottom:0}
.f-label{flex:0 0 auto;min-width:60px;font-size:14px;white-space:nowrap}
.f-input{flex:1;font-size:14px;white-space:nowrap;overflow:hidden}
.f-ph{color:#b0b6bf}
.f-action{flex:0 0 auto;font-size:13px;color:#2f6bff;font-weight:600;white-space:nowrap}
.btns{display:flex;flex-direction:column;gap:10px;padding:16px 14px}
.btn{height:46px;border-radius:23px;display:flex;align-items:center;justify-content:center;font-size:15.5px;font-weight:700;white-space:nowrap}
.btn.primary{background:#2f6bff;color:#fff}
.btn.ghost{background:#fff;color:#2f6bff;border:1px solid #2f6bff}
.btn.light{background:#e8f0ff;color:#2f6bff}
.btn.text{height:auto;background:transparent;padding:4px;font-size:14px;font-weight:600}
.txt{padding:6px 14px;font-size:14px}
.txt.sm{font-size:12.5px;color:#4e5969}
.txt.lg{font-size:18px;font-weight:700}
.txt.muted{color:#86909c;font-size:12px}
.txt.center{text-align:center}
.txt.strong{font-weight:700}
.notice{display:flex;align-items:flex-start;gap:8px;padding:10px 16px;font-size:12px;color:#4e5969;line-height:1.6}
.chk{flex:0 0 14px;width:14px;height:14px;border-radius:50%;border:1.5px solid #2f6bff;margin-top:2px;display:inline-block}
.chk.on{background:#2f6bff;box-shadow:inset 0 0 0 2px #fff}
.notice-link{color:#2f6bff;white-space:nowrap}
.profile{flex:0 0 auto;background:#2f6bff;color:#fff;padding:18px 16px 20px;display:flex;align-items:center;gap:14px}
.avatar{flex:0 0 56px;width:56px;height:56px;border-radius:50%;background:rgba(255,255,255,.26);display:flex;align-items:center;justify-content:center;font-size:20px;font-weight:700}
.p-name{font-size:18px;font-weight:700;white-space:nowrap}
.p-sub{font-size:12.5px;opacity:.92;margin-top:4px;white-space:nowrap}
.p-stats{display:flex;gap:26px;padding:12px 18px;background:#fff}
.p-stat{display:flex;flex-direction:column;align-items:center}
.p-stat b{font-size:16px}
.p-stat span{font-size:11.5px;color:#86909c;margin-top:2px}
.empty{flex:1 1 auto;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:30px 24px;gap:10px}
.empty-ico{width:84px;height:84px;border-radius:50%;background:#eef1f5;position:relative}
.empty-ico::before{content:"";position:absolute;left:24px;top:28px;width:36px;height:26px;border:2px solid #c0c6cf;border-radius:4px}
.empty-ico::after{content:"";position:absolute;left:33px;top:38px;width:18px;height:2px;background:#c0c6cf}
.empty-title{font-size:15px;color:#4e5969;font-weight:600}
.empty-desc{font-size:12.5px;color:#86909c;text-align:center;line-height:1.6}
.tabbar{flex:0 0 54px;height:54px;background:#fff;border-top:1px solid #eef0f3;display:flex}
.tb{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;font-size:11.5px;color:#86909c;gap:4px}
.tb i{display:block;width:20px;height:20px;border-radius:6px;background:#dfe3ea}
.tb.on{color:#2f6bff;font-weight:600}
.tb.on i{background:#2f6bff}
.divider{flex:0 0 auto;height:8px;background:#f2f3f5}
/* ---- 源码直出（source_html） ---- */
.src-page{width:100%;min-height:100%;flex:1 1 auto;background:#fff;position:relative;transform:translateZ(0);overflow-x:hidden}
/* 零特异性底座：页面自己的 WXSS/CSS 永远优先，这里只兜底小程序默认外观 */
:where(.src-page){font-size:16px;line-height:1.5;color:#000}
:where(.src-page input,.src-page textarea){border:0;outline:0;background:transparent;font:inherit;color:inherit;padding:0;margin:0;line-height:inherit;-webkit-appearance:none;appearance:none;border-radius:0}
:where(.src-page button){font:inherit;color:inherit;background:transparent;border:0;padding:0;margin:0;line-height:inherit}
:where(.src-page button)::after{border:0}
:where(.src-page img){display:inline-block;vertical-align:middle}
:where(.src-page img[data-mode="aspectFill"]){object-fit:cover}
:where(.src-page img[data-mode="aspectFit"]){object-fit:contain}
:where(.src-page img[data-mode="widthFix"]){height:auto}
:where(.src-page img.src-img){width:24px;height:24px;background:#e6e9ef;border-radius:4px;object-fit:cover}
:where(.src-page img.src-img[data-mode="widthFix"]){aspect-ratio:750/360}
.mp-bar{padding:0 96px 0 44px}.mp-bar .ab-back{border-color:inherit;position:absolute;left:16px;top:17px}
"""


# --------------------------------------------------------------------------- 文案收集上下文
class Ctx:
    def __init__(self, platform):
        self.platform = platform
        self.texts = []
        self.extra_css = []
        self.source_parts = []
        self.root = None
        self.viewport_w = 0
        self.extra_sources = []
        self.unresolved_components = []
        self.style_warnings = []
        self.local_bg_images_inlined = 0
        self.ui_stats = {"ui_components_rendered": 0, "child_components_expanded": 0}
        self._uik_css_injected = False

    def T(self, s, where=""):
        s = "" if s is None else str(s)
        if s.strip():
            self.texts.append((s, where))
        return esc(s)


def _item(x):
    if isinstance(x, dict):
        return x
    return {"label": str(x)}


def status_bar_html(platform):
    icons = ('<span class="sb-r"><i class="bar b1"></i><i class="bar b2"></i><i class="bar b3"></i>'
             '<i class="bat"></i></span>')
    cls = {"h5": "sb-h5", "miniprogram": "sb-miniprogram", "ios": "sb-ios", "android": "sb-android"}[platform]
    return '<div class="sb %s"><span>9:41</span>%s</div>' % (cls, icons)


def bottom_chrome(platform):
    if platform == "android":
        return '<div class="anav"><i class="a-back"></i><i class="a-home"></i><i class="a-rec"></i></div>'
    return '<div class="hind"><i></i></div>'


# --------------------------------------------------------------------------- 块渲染器
def r_navbar(b, ctx):
    title = b.get("title") or ""
    back = bool(b.get("back"))
    right = b.get("right") or ""
    if ctx.platform == "web":
        parts = ['<div class="wb-nav"><div class="wb-brand">%s</div>' % ctx.T(title, "navbar.title")]
        items = b.get("items") or []
        if items:
            parts.append('<div class="wb-menu">')
            for i, it in enumerate(items):
                d = _item(it)
                on = d.get("active", i == 0)
                parts.append('<span%s>%s</span>' % (' class="on"' if on else "", ctx.T(d.get("label"), "navbar.items")))
            parts.append("</div>")
        if right:
            parts.append('<div class="wb-right">%s</div>' % ctx.T(right, "navbar.right"))
        parts.append("</div>")
        return "".join(parts)
    cls = {"h5": "appbar", "miniprogram": "appbar wx-bar", "android": "appbar and-bar", "ios": "appbar ios-bar"}[ctx.platform]
    parts = ['<div class="%s">' % cls]
    parts.append('<i class="ab-back"></i>' if back else "<span></span>")
    parts.append('<div class="ab-title">%s</div>' % ctx.T(title, "navbar.title"))
    parts.append('<div class="ab-right">%s</div>' % (ctx.T(right, "navbar.right") if right else ""))
    parts.append("</div>")
    return "".join(parts)


def r_sidebar(b, ctx):
    items = b.get("items") or []
    parts = ['<div class="wb-side">']
    if b.get("title"):
        parts.append('<div class="wb-side-title">%s</div>' % ctx.T(b["title"], "sidebar.title"))
    for i, it in enumerate(items):
        d = _item(it)
        on = d.get("active", i == 0)
        parts.append('<div class="wb-side-item%s">%s</div>'
                     % (" on" if on else "", ctx.T(d.get("label"), "sidebar.items")))
    parts.append("</div>")
    return "".join(parts)


def r_tabs(b, ctx):
    items = b.get("items") or []
    active = int(b.get("active", 0))
    parts = ['<div class="tabs">']
    for i, it in enumerate(items):
        parts.append('<div class="tab%s">%s</div>' % (" on" if i == active else "", ctx.T(_item(it).get("label"), "tabs")))
    parts.append("</div>")
    return "".join(parts)


def r_search(b, ctx):
    parts = ['<div class="search"><div class="search-box"><i class="ico-search"></i>']
    if b.get("value"):
        parts.append("<span>%s</span>" % ctx.T(b["value"], "search.value"))
    elif b.get("placeholder"):
        parts.append("<span>%s</span>" % ctx.T(b["placeholder"], "search.placeholder"))
    parts.append("</div>")
    if b.get("button"):
        parts.append('<div class="search-btn">%s</div>' % ctx.T(b["button"], "search.button"))
    parts.append("</div>")
    return "".join(parts)


def r_filters(b, ctx):
    items = b.get("items") or []
    parts = ['<div class="filters">']
    for i, it in enumerate(items):
        d = _item(it)
        on = d.get("active", i == 0)
        parts.append('<div class="chip%s">%s</div>' % (" on" if on else "", ctx.T(d.get("label"), "filters")))
    parts.append("</div>")
    return "".join(parts)


def r_banner(b, ctx):
    parts = ['<div class="banner">']
    if b.get("title"):
        parts.append('<div class="banner-title">%s</div>' % ctx.T(b["title"], "banner.title"))
    if b.get("subtitle"):
        parts.append('<div class="banner-sub">%s</div>' % ctx.T(b["subtitle"], "banner.subtitle"))
    if b.get("tag"):
        parts.append('<div><span class="banner-tag">%s</span></div>' % ctx.T(b["tag"], "banner.tag"))
    parts.append("</div>")
    return "".join(parts)


def r_section(b, ctx):
    parts = ['<div class="section"><span class="section-title">%s</span>' % ctx.T(b.get("title"), "section.title")]
    if b.get("subtitle"):
        parts.append('<span class="section-sub">%s</span>' % ctx.T(b["subtitle"], "section.subtitle"))
    if b.get("more"):
        parts.append('<span class="section-more">%s</span>' % ctx.T(b["more"], "section.more"))
    parts.append("</div>")
    return "".join(parts)


def r_cards(b, ctx):
    parts = ['<div class="cards">']
    for it in b.get("items") or []:
        parts.append('<div class="card"><div class="card-top">')
        parts.append('<span class="card-title">%s</span>' % ctx.T(it.get("title"), "cards.title"))
        if it.get("badge"):
            parts.append('<span class="card-badge">%s</span>' % ctx.T(it["badge"], "cards.badge"))
        parts.append("</div>")
        if it.get("subtitle"):
            parts.append('<div class="card-sub">%s</div>' % ctx.T(it["subtitle"], "cards.subtitle"))
        if it.get("desc"):
            parts.append('<div class="card-desc">%s</div>' % ctx.T(it["desc"], "cards.desc"))
        if it.get("tags"):
            parts.append('<div class="card-tags">')
            for tg in it["tags"]:
                parts.append('<span class="card-tag">%s</span>' % ctx.T(tg, "cards.tags"))
            parts.append("</div>")
        if it.get("meta"):
            parts.append('<div class="card-meta">')
            for m in (it["meta"] if isinstance(it["meta"], list) else [it["meta"]]):
                parts.append("<span>%s</span>" % ctx.T(m, "cards.meta"))
            parts.append("</div>")
        parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


def r_list(b, ctx):
    parts = ['<div class="list">']
    for it in b.get("items") or []:
        parts.append('<div class="row"><div class="row-main">')
        parts.append('<div class="row-label">%s</div>' % ctx.T(it.get("label"), "list.label"))
        if it.get("desc"):
            parts.append('<div class="row-desc">%s</div>' % ctx.T(it["desc"], "list.desc"))
        parts.append("</div>")
        if it.get("value"):
            parts.append('<div class="row-value">%s</div>' % ctx.T(it["value"], "list.value"))
        if it.get("arrow"):
            parts.append('<div class="row-arrow">›</div>')
        parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


def r_grid(b, ctx):
    cols = int(b.get("cols") or 4)
    parts = ['<div class="grid" style="grid-template-columns:repeat(%d,1fr)">' % cols]
    for it in b.get("items") or []:
        label = ctx.T(it.get("label"), "grid.label")
        glyph = it.get("glyph")
        g = ctx.T(glyph, "grid.glyph") if glyph else label[:1]
        parts.append('<div class="g-item"><div class="g-ico">%s</div><div class="g-label">%s</div></div>' % (g, label))
    parts.append("</div>")
    return "".join(parts)


def r_form(b, ctx):
    parts = ['<div class="form">']
    for f in b.get("fields") or []:
        parts.append('<div class="f-row"><div class="f-label">%s</div>' % ctx.T(f.get("label"), "form.label"))
        if f.get("value"):
            parts.append('<div class="f-input">%s</div>' % ctx.T(f["value"], "form.value"))
        elif f.get("placeholder"):
            parts.append('<div class="f-input f-ph">%s</div>' % ctx.T(f["placeholder"], "form.placeholder"))
        else:
            parts.append('<div class="f-input"></div>')
        if f.get("action"):
            parts.append('<div class="f-action">%s</div>' % ctx.T(f["action"], "form.action"))
        parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


def r_buttons(b, ctx):
    parts = ['<div class="btns">']
    for it in b.get("items") or []:
        d = _item(it)
        kind = d.get("kind") or "primary"
        parts.append('<div class="btn %s">%s</div>' % (kind, ctx.T(d.get("label") or d.get("text"), "buttons")))
    parts.append("</div>")
    return "".join(parts)


def r_text(b, ctx):
    size = b.get("size") or ""
    align = " center" if b.get("align") == "center" else ""
    cls = "txt%s%s%s" % ((" " + size) if size else "", align, " strong" if b.get("strong") else "")
    return '<div class="%s">%s</div>' % (cls, ctx.T(b.get("text"), "text"))


def r_notice(b, ctx):
    parts = ['<div class="notice"><i class="chk%s"></i><div>' % (" on" if b.get("checked", True) else "")]
    parts.append(ctx.T(b.get("text"), "notice.text"))
    if b.get("link"):
        parts.append('<span class="notice-link">%s</span>' % ctx.T(b["link"], "notice.link"))
    parts.append("</div></div>")
    return "".join(parts)


def r_profile(b, ctx):
    parts = ['<div class="profile"><div class="avatar">%s</div><div>' % ctx.T(b.get("avatar"), "profile.avatar")]
    parts.append('<div class="p-name">%s</div>' % ctx.T(b.get("name"), "profile.name"))
    if b.get("sub"):
        parts.append('<div class="p-sub">%s</div>' % ctx.T(b["sub"], "profile.sub"))
    parts.append("</div></div>")
    if b.get("stats"):
        parts.append('<div class="p-stats">')
        for s in b["stats"]:
            parts.append('<div class="p-stat"><b>%s</b><span>%s</span></div>'
                         % (ctx.T(s.get("value"), "profile.stats.value"), ctx.T(s.get("label"), "profile.stats.label")))
        parts.append("</div>")
    return "".join(parts)


def r_empty(b, ctx):
    parts = ['<div class="empty"><div class="empty-ico"></div>']
    if b.get("title"):
        parts.append('<div class="empty-title">%s</div>' % ctx.T(b["title"], "empty.title"))
    if b.get("desc"):
        parts.append('<div class="empty-desc">%s</div>' % ctx.T(b["desc"], "empty.desc"))
    parts.append("</div>")
    return "".join(parts)


def r_tabbar(b, ctx):
    items = b.get("items") or []
    active = int(b.get("active", 0))
    parts = ['<div class="tabbar">']
    for i, it in enumerate(items):
        parts.append('<div class="tb%s"><i></i><span>%s</span></div>'
                     % (" on" if i == active else "", ctx.T(_item(it).get("label"), "tabbar")))
    parts.append("</div>")
    return "".join(parts)


def r_spacer(b, ctx):
    return '<div style="flex:0 0 auto;height:%dpx"></div>' % int(b.get("height") or 8)


def r_divider(b, ctx):
    return '<div class="divider"></div>'


def r_html(b, ctx):
    frag = str(b.get("html") or "")
    css = str(b.get("css") or "")
    issues = browser_shot.audit_offline_html(frag + "\n" + css)
    if issues:
        _fail("html 片段违反离线约束：%s" % "；".join(issues))
    texts = b.get("texts") or []
    if not texts:
        _fail("html 片段必须用 texts 声明它的可见文案（便于源码证据校验）")
    for t in texts:
        ctx.T(t, "html.texts")
    stripped = _nz(re.sub(r"<[^>]+>", "", frag))
    if stripped and stripped not in _nz("".join(str(t) for t in texts)):
        _fail("html 片段的可见文字没有被 texts 完整覆盖：%s" % stripped[:60])
    return ("<style>%s</style>" % css if css else "") + frag


def r_source_html(b, ctx):
    """源码直出块：抽 .vue/.wxml/.html/.jsx 的模板+样式做离线静态网页模拟（见 page_source_html.py）。"""
    if not ctx.root:
        _fail("source_html 块需要工程根目录才能读取源码（必须通过 page_replica.py render --plan 调用）")
    try:
        return page_source_html.render_block(b, ctx, ctx.root, ctx.viewport_w, ctx.platform)
    except page_source_html.SourceHtmlError as e:
        raise ReplicaError(str(e))


RENDERERS = {
    "navbar": r_navbar, "sidebar": r_sidebar, "tabs": r_tabs, "search": r_search, "filters": r_filters,
    "banner": r_banner, "section": r_section, "cards": r_cards, "list": r_list, "grid": r_grid,
    "form": r_form, "buttons": r_buttons, "text": r_text, "notice": r_notice, "profile": r_profile,
    "empty": r_empty, "tabbar": r_tabbar, "spacer": r_spacer, "divider": r_divider, "html": r_html,
    "source_html": r_source_html,
}
SOURCE_WRAPPER_TYPES = {"source_html", "navbar", "sidebar", "tabbar", "spacer", "divider"}


def render_block(b, ctx):
    if not isinstance(b, dict):
        _fail("block 必须是对象：%r" % (b,))
    fn = RENDERERS.get(b.get("type"))
    if not fn:
        _fail("未知块类型：%s（可用：%s）" % (b.get("type"), "/".join(sorted(RENDERERS))))
    return fn(b, ctx)


# --------------------------------------------------------------------------- 组装一页
def page_viewport(page):
    vp = page.get("viewport") or PLATFORMS[page["platform"]]["viewport"]
    if not (isinstance(vp, (list, tuple)) and len(vp) == 2 and all(isinstance(x, int) and x > 0 for x in vp)):
        _fail("[%s] viewport 必须是 [宽, 高] 两个正整数：%r" % (page.get("name"), vp))
    return int(vp[0]), int(vp[1])


DECL_CSS_START = "/* ---- 声明式块 ---- */"
DECL_CSS_END = "/* ---- 源码直出（source_html） ---- */"


def scope_decl_css(css):
    """把声明式块样式限定到 .decl 容器内，避免 .section/.card/.row 等通用类名污染源码直出页面。"""
    a, b = css.find(DECL_CSS_START), css.find(DECL_CSS_END)
    if a < 0 or b < 0 or b <= a:
        return css
    head, mid, tail = css[:a], css[a:b], css[b:]

    def _repl(m):
        sels = []
        for one in m.group(1).split(","):
            one = one.strip()
            if one:
                sels.append(("" if one.startswith("@") else ".decl ") + one)
        return ",".join(sels) + "{"

    mid = re.sub(r"([^{}@]+)\{", _repl, mid)
    return head + mid + tail


def wrap_decl(frag):
    return '<div class="decl">%s</div>' % frag


def miniprogram_appbar(page, blocks, root):
    """小程序默认导航栏：按同名页面 json 的 navigationBarTitleText 生成；custom/无 json 不生成。"""
    if not root:
        return ""
    rel = None
    for b in blocks:
        if isinstance(b, dict) and b.get("type") == "source_html":
            f = str(b.get("file") or "")
            if f.endswith(".wxml"):
                rel = f
                break
    if not rel:
        return ""
    jp = Path(root) / (os.path.splitext(rel)[0] + ".json")
    if not jp.is_file():
        return ""
    try:
        cfg = json.loads(jp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(cfg, dict):
        return ""
    if str(cfg.get("navigationStyle") or "").lower() == "custom":
        return ""
    title = str(cfg.get("navigationBarTitleText") or page.get("title") or "").strip()
    if not title:
        return ""
    bg = str(cfg.get("navigationBarBackgroundColor") or "#ffffff")
    fg = "#ffffff" if str(cfg.get("navigationBarTextStyle") or "").lower() == "white" else "#111111"
    return ('<div class="appbar mp-bar" style="background:%s;color:%s">'
            '<i class="ab-back" style="border-color:%s"></i>'
            '<div class="ab-title">%s</div><div class="ab-right"></div></div>'
            % (esc(bg), fg, fg, esc(title)))


def build_page_html(page, sources, root=None):
    """生成自包含 HTML。返回 (html_text, info)。可见文案在构建时收集并立刻做源码证据校验。"""
    name = page.get("name") or "?"
    platform = page.get("platform")
    if platform not in PLATFORMS:
        _fail("[%s] platform 必须是 %s 之一，当前 %r" % (name, "/".join(PLATFORMS), platform))
    w, h = page_viewport(page)
    blocks = page.get("blocks") or []
    if not blocks:
        _fail("[%s] blocks 为空：没有可复刻的界面结构（先按源码填写声明式页面块，或放一个 source_html 块源码直出）" % name)
    ctx = Ctx(platform)
    ctx.root = root
    ctx.viewport_w = w
    side_w = 208
    if platform == "web":
        sidebar = next((b for b in blocks if isinstance(b, dict) and b.get("type") == "sidebar"), None)
        if sidebar:
            side_w = int(sidebar.get("width") or 208)
        rest = [b for b in blocks if b is not sidebar]
        main_parts = []
        for b in rest:
            if isinstance(b, dict) and b.get("type") == "navbar" and not main_parts:
                main_parts.append(render_block(b, ctx))
            else:
                main_parts.append(render_block(b, ctx))
        # 非导航块放进 .wb-body，保证底色与内边距统一；声明式块包在 .decl 里避免样式串进源码直出页
        top_bits, body_bits = [], []
        for b, frag in zip(rest, main_parts):
            if isinstance(b, dict) and b.get("type") == "navbar":
                top_bits.append(frag)
            elif isinstance(b, dict) and b.get("type") == "source_html":
                body_bits.append(frag)
            else:
                body_bits.append(wrap_decl(frag))
        body = '<div class="web-layout">%s<div class="wb-main">%s<div class="wb-body">%s</div></div></div>' % (
            render_block(sidebar, ctx) if sidebar else "", "".join(top_bits), "\n".join(body_bits))
        top = ('<div class="chrome-web"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span>'
               '<span class="addr">%s</span></div>' % esc(page.get("route") or "本地复刻"))
        bottom = ""
        frame_cls = "frame p-web"
    else:
        navbar = tabbar = None
        rest = []
        for b in blocks:
            if isinstance(b, dict) and b.get("type") == "navbar" and navbar is None:
                navbar = b
            elif isinstance(b, dict) and b.get("type") == "tabbar" and tabbar is None:
                tabbar = b
            else:
                rest.append(b)
        auto_bar = "" if navbar else (miniprogram_appbar(page, blocks, root) if platform == "miniprogram" else "")
        top = status_bar_html(platform) + (render_block(navbar, ctx) if navbar else auto_bar)
        tab_html = wrap_decl(render_block(tabbar, ctx)) if tabbar else ""
        bottom = tab_html + bottom_chrome(platform)
        parts = []
        for b in rest:
            frag = render_block(b, ctx)
            parts.append(frag if (isinstance(b, dict) and b.get("type") == "source_html") else wrap_decl(frag))
        body = '<div class="pg">%s</div>' % "\n".join(parts)
        frame_cls = "frame p-" + platform
    cap_html = ('<div class="wx-cap"><span class="d"><i></i><i class="m"></i><i></i></span>'
                '<span class="sep"></span><span class="o"></span></div>') if platform == "miniprogram" else ""
    total_h = LABEL_BAR_H + h
    base_css = (BASE_CSS.replace("__W__", str(w)).replace("__H__", str(h)).replace("__TOTAL_H__", str(total_h))
                .replace("__LABEL_H__", str(LABEL_BAR_H)).replace("__SIDE_W__", str(side_w)))
    base_css = scope_decl_css(base_css)
    # 源码直出的项目 CSS 放在 BASE_CSS 之前：画架/外壳规则（body 尺寸、overflow）永远由 BASE_CSS 兜底
    extra_css = "\n".join(x for x in ctx.extra_css if x)
    css = (extra_css + "\n" + base_css) if extra_css else base_css
    html_text = (
        "<!DOCTYPE html>\n<html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<title>%s · 页面静态复刻</title><style>%s</style></head>\n<body>\n"
        "<div id=\"shot\"><div class=\"replica-label\">%s</div>\n"
        "<div class=\"%s\" style=\"width:%dpx;height:%dpx\">%s%s%s</div>\n</div>\n</body></html>\n"
        % (esc(page.get("title") or name), css, esc(LABEL_TEXT), frame_cls, w, h, top, body, cap_html + bottom))

    issues = browser_shot.audit_offline_html(html_text)
    if issues:
        _fail("[%s] HTML 不是自包含离线页面：%s" % (name, "；".join(issues)))
    # 展开过的本地子组件文件并入证据来源（原地 extend，让后续 report 的 sources 同步包含子组件哈希与区间）
    if root and getattr(ctx, "extra_sources", None):
        known_files = {str(s.get("file")) for s in sources}
        add_specs = [s for s in ctx.extra_sources if str(s.get("file")) not in known_files]
        if add_specs:
            sources.extend(load_sources(root, add_specs, name))
    samples = page.get("sample_texts") or []
    if not isinstance(samples, list):
        _fail("[%s] sample_texts 必须是字符串数组" % name)
    used, missing = verify_texts(ctx.texts, sources, samples, name)
    if missing:
        _fail("[%s] 这些渲染文案在声明的源码行区间里找不到，也没有写进 sample_texts：%s"
              % (name, "、".join("「%s」" % m for m in missing[:8])))
    block_types = {b.get("type") for b in blocks if isinstance(b, dict)}
    if "source_html" not in block_types:
        render_mode = "blocks"
    elif block_types <= SOURCE_WRAPPER_TYPES:
        render_mode = "source_html"
    else:
        render_mode = "mixed"
    info = {"texts": [t for t, _ in ctx.texts], "sample_texts_used": used,
            "viewport": [w, h], "total_size": [w, total_h],
            "render_mode": render_mode, "source_parts": list(ctx.source_parts),
            "fidelity": {
                "ui_components_rendered": (ctx.ui_stats or {}).get("ui_components_rendered", 0),
                "child_components_expanded": (ctx.ui_stats or {}).get("child_components_expanded", 0),
                "unresolved_components": list(ctx.unresolved_components or []),
                "style_warnings": list(ctx.style_warnings or []),
                "local_bg_images_inlined": ctx.local_bg_images_inlined or 0,
            }}
    return html_text, info


# --------------------------------------------------------------------------- 计划校验 / 报告
def load_plan(plan_path):
    p = Path(plan_path)
    if not p.is_file():
        _fail("页面清单不存在：%s" % plan_path)
    try:
        plan = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        _fail("页面清单不是合法 JSON：%s（%s）" % (plan_path, e))
    if not isinstance(plan, dict) or not isinstance(plan.get("pages"), list):
        _fail("页面清单缺 pages 数组：%s" % plan_path)
    return plan


def plan_root_dir(plan_path, plan, override=None):
    if override:
        return Path(override).expanduser().resolve()
    root = plan.get("root")
    if not root:
        _fail("页面清单没写 root，也没传 --root")
    rp = Path(root).expanduser()
    if rp.is_absolute():
        return rp.resolve()
    return (Path(plan_path).resolve().parent / rp).resolve()


def caption_problems(caption, kind, page_name):
    cap = str(caption or "")
    probs = []
    if not cap:
        return ["[%s] 缺 caption（图注）" % page_name]
    if kind == "page_mock":
        if not cap.startswith(CAPTION_MOCK_PREFIX):
            probs.append("[%s] page_mock 图注必须以「%s」开头：%s" % (page_name, CAPTION_MOCK_PREFIX, cap[:40]))
        for w in MOCK_FORBIDDEN_WORDS:
            if w in cap:
                probs.append("[%s] 静态复刻图注不得出现「%s」（会误导成实拍/真机）：%s" % (page_name, w, cap[:40]))
    elif kind == "page_live":
        if not cap.startswith(CAPTION_LIVE_PREFIX):
            probs.append("[%s] page_live 图注必须以「%s」开头：%s" % (page_name, CAPTION_LIVE_PREFIX, cap[:40]))
    return probs


def validate_pages(plan, root, selected_only=True):
    """校验清单结构，返回全部页（按声明顺序）与选中页列表。任何结构问题直接报错。"""
    pages = plan.get("pages") or []
    names = [p.get("name") for p in pages]
    dup = {n for n in names if n and names.count(n) > 1}
    if dup:
        _fail("页面 name 重复：%s" % ", ".join(sorted(dup)))
    selected = []
    for p in pages:
        if not isinstance(p, dict) or not p.get("name"):
            _fail("pages 条目缺 name：%r" % (p,))
        name = p["name"]
        if not re.match(r"^[a-z0-9][a-z0-9\-_.]*$", name):
            _fail("[%s] name 只用小写字母/数字/-/_.（会作为文件名）" % name)
        if not p.get("selected"):
            if not p.get("reason"):
                _fail("[%s] selected=false 的页面必须写 reason（为什么这次不复刻）" % name)
            continue
        if p.get("platform") not in PLATFORMS:
            _fail("[%s] platform 必须是 %s 之一，当前 %r" % (name, "/".join(PLATFORMS), p.get("platform")))
        kind = p.get("capture_kind") or "page_mock"
        if kind != "page_mock":
            _fail("[%s] page_replica.py 只产出 capture_kind=page_mock 的静态复刻；实拍请用 page_shots.py（page_live）" % name)
        probs = caption_problems(p.get("caption"), kind, name)
        if probs:
            _fail("；".join(probs))
        validate_pages_sources(root, p)
        selected.append(p)
    if selected_only:
        return pages, selected
    return pages


def validate_pages_sources(root, p):
    load_sources(root, p.get("sources"), p["name"])


def write_cards_atomic(path, data):
    """写回 gen/cards.json 时保持 delivery.py 的规范格式（indent=2 + 结尾换行），
    否则累计台账 identity.json 的 cards_hash 会对不上，publish 报「历史清单或包已被改动」。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        try:
            os.chmod(tmp, 0o644)
        except OSError:
            pass
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        try:
            os.chmod(tmp, 0o644)
        except OSError:
            pass
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def image_size(path):
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(path) as im:
        return list(im.size)


def contact_sheet(items, out_dir, out_path, cols=3):
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    if not items:
        return None
    thumb_w = 420
    tiles = []
    for it in items:
        im = Image.open(os.path.join(out_dir, it["file"])).convert("RGB")
        w, h = im.size
        im = im.resize((thumb_w, int(h * thumb_w / w)), Image.LANCZOS)
        tiles.append((it["name"], im))
    th = max(t.size[1] for _, t in tiles) + 24
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (thumb_w * cols, th * rows), "#111318")
    draw = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(tiles):
        x = (i % cols) * thumb_w
        y = (i // cols) * th
        draw.text((x + 8, y + 6), name, fill="#e6e8ee")
        sheet.paste(im, (x, y + 24))
    sheet.save(out_path, optimize=True)
    return out_path


# --------------------------------------------------------------------------- render
def cmd_render(args):
    plan_path = Path(args.plan).resolve()
    plan = load_plan(plan_path)
    root = plan_root_dir(plan_path, plan, args.root)
    out_dir = Path(args.out).resolve()
    pages, selected = validate_pages(plan, root)
    if not selected:
        _fail("清单里没有 selected=true 的页面：没有可复刻的页面（确实无前端页面时写空清单与理由，不要跑 render）")
    dpr = float(args.dpr or 1.0)
    if dpr <= 0:
        _fail("--dpr 必须为正数")

    # 挂卡参数先做全量预检：卡号越界在动手前就报错，避免产出一半
    cards_path, cards_data, attach_plan = None, None, []
    if args.attach:
        cards_path = Path(args.attach).resolve()
        if not cards_path.is_file():
            _fail("--attach 指定的 cards.json 不存在：%s" % cards_path)
        cards_data = json.loads(cards_path.read_text(encoding="utf-8"))
        cards = cards_data.get("cards") or []
        prefix = args.image_prefix or "figs/pages/"
        if not prefix.endswith("/"):
            prefix += "/"
        for p in selected:
            for n in p.get("cards") or []:
                if not isinstance(n, int) or n < 1 or n > len(cards):
                    _fail("[%s] cards 卡号越界或不是整数：%r（共 %d 张卡）" % (p["name"], n, len(cards)))
                attach_plan.append((p, n, prefix + p["name"] + ".png"))

    out_dir.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=str(out_dir)))
    shots = []
    chosen_browser = None
    try:
        planned = []
        for p in selected:
            name = p["name"]
            sources = load_sources(root, p.get("sources"), name)
            html_text, info = build_page_html(p, sources, root=root)
            html_file = staging / (name + ".html")
            png_file = staging / (name + ".png")
            html_file.write_text(html_text, encoding="utf-8")
            w, h = info["total_size"]
            exp = (round(w * dpr), round(h * dpr))
            try:
                cap = browser_shot.capture_html(html_file, png_file, width=w, height=h, scale=dpr,
                                                selector=None, timeout=args.timeout,
                                                chrome_hint=args.browser, block_network=True)
            except RuntimeError as e:
                _fail("[%s] 浏览器截图失败：%s" % (name, e))
            if not png_file.is_file() or png_file.stat().st_size < 100:
                _fail("[%s] 截图没有产物：%s" % (name, png_file))
            blank, detail = browser_shot.is_blank_image(str(png_file))
            if blank:
                _fail("[%s] 截出来是空白图（%s）：拒绝产出可挂卡的空图" % (name, detail))
            actual = image_size(str(png_file))
            if actual and actual != list(exp):
                _fail("[%s] 截图尺寸 %s 与预期 %s 不符（视口 %dx%d × dpr %s）" % (name, actual, list(exp), info["viewport"][0], info["viewport"][1], dpr))
            chosen_browser = cap.get("browser")
            planned.append((p, sources, info, html_text, png_file, blank_detail_ok(detail)))
            shots.append({
                "name": name, "platform": p["platform"], "title": p.get("title") or name,
                "state": p.get("state") or "default", "route": p.get("route") or "",
                "file": name + ".png", "html": name + ".html",
                "caption": p["caption"], "capture_kind": "page_mock",
                "render_mode": info.get("render_mode") or "blocks",
                "source_parts": info.get("source_parts") or [],
                "fidelity": info.get("fidelity") or {},
                "viewport": info["viewport"], "size": actual or list(exp),
                "kb": round(png_file.stat().st_size / 1024.0, 1),
                "png_sha256": browser_shot.file_sha256(str(png_file)),
                "html_sha256": hashlib.sha256(html_text.encode("utf-8")).hexdigest(),
                "sources": [{"file": s["file"], "lines": s["lines"], "role": s["role"], "sha256": s["sha256"]}
                            for s in sources],
                "sample_texts": list(p.get("sample_texts") or []),
                "sample_texts_used": info["sample_texts_used"],
                "cards": list(p.get("cards") or []),
                "blocked_requests": cap.get("blocked_requests") or [],
                "network_blocked": cap.get("network_blocked"),
                "driver": cap.get("driver"),
                "blank_check": detail,
                "status": "ok", "root": str(root),
            })
            print("  %-24s %-11s %sx%s  %sKB" % (name, p["platform"], (actual or exp)[0], (actual or exp)[1],
                                               shots[-1]["kb"]))
        # 全部成功后才落盘：先把图片/HTML 覆盖到输出目录，再写报告
        for p, sources, info, html_text, png_file, _ in planned:
            os.replace(str(png_file), str(out_dir / (p["name"] + ".png")))
            os.replace(str(staging / (p["name"] + ".html")), str(out_dir / (p["name"] + ".html")))
        report = {
            "schema": REPORT_SCHEMA, "capture_kind": "page_mock", "generator": "page_replica.py",
            "plan": str(plan_path), "project": plan.get("project") or root.name, "root": str(root),
            "generated_at": time.strftime("%Y-%m-%d %H:%M"),
            "browser": chosen_browser, "driver": shots[0].get("driver") if shots else None,
            "network_blocked": shots[0].get("network_blocked") if shots else None,
            "label_bar": LABEL_TEXT, "label_bar_height": LABEL_BAR_H, "label_bar_text": LABEL_TEXT,
            "shots": shots,
        }
        if not args.no_contact_sheet:
            sheet = contact_sheet(shots, out_dir, out_dir / "_contact-sheet.jpg", cols=args.sheet_cols)
            if sheet:
                report["contact_sheet"] = os.path.basename(sheet)
        write_json_atomic(out_dir / "_report.json", report)
        md = []
        md.append("# 页面静态复刻报告\n")
        md.append("- 计划：`%s`" % plan_path)
        md.append("- 工程根：`%s`" % root)
        md.append("- 类型：**page_mock 静态复刻（按源码绘制，非真机、非运行截图）**")
        md.append("- 画面标识条：%s" % LABEL_TEXT)
        md.append("- 截图驱动：%s（网络阻断：%s）" % (report["driver"], report["network_blocked"]))
        md.append("- 浏览器：`%s`" % report["browser"])
        md.append("- 生成：%s\n" % report["generated_at"])
        md.append("| 图 | 平台 | 状态 | 方式 | 视口 | 尺寸 | 体积 | 图注 | 挂卡 |")
        md.append("|---|---|---|---|---|---|---|---|---|")
        for s in shots:
            md.append("| %s | %s | %s | %s | %sx%s | %sx%s | %sKB | %s | %s |" % (
                s["name"], s["platform"], s["state"], s.get("render_mode") or "blocks",
                s["viewport"][0], s["viewport"][1],
                s["size"][0], s["size"][1], s["kb"], s["caption"].replace("|", "\\|"),
                ",".join(str(c) for c in s["cards"]) or "—"))
        md.append("\n## 源码证据与哈希\n")
        for s in shots:
            md.append("### %s（%s）\n" % (s["name"], s["caption"]))
            md.append("- 图片：`%s`（sha256 `%s`）" % (s["file"], s["png_sha256"]))
            md.append("- HTML：`%s`（sha256 `%s`）" % (s["html"], s["html_sha256"]))
            for src in s["sources"]:
                md.append("- 来源：`%s:%s`（%s，sha256 `%s`）" % (src["file"], src["lines"], src["role"], src["sha256"][:16]))
            md.append("- 示例文案（sample_texts 声明，非源码原文）：%s"
                      % ("、".join("「%s」" % x for x in s["sample_texts_used"]) or "无"))
            fid = s.get("fidelity") or {}
            md.append("- 静态模拟保真：UI 组件渲染 %d 个、子组件展开 %d 次、CSS 本地背景图内联 %d 处"
                      % (fid.get("ui_components_rendered", 0), fid.get("child_components_expanded", 0),
                         fid.get("local_bg_images_inlined", 0)))
            if fid.get("unresolved_components"):
                md.append("- 未完全展开的组件/区域（建议用 blocks 补画或在 data 预计算后重渲）：%s"
                          % "；".join("%s（%s）" % (x.get("name"), x.get("reason")) for x in fid["unresolved_components"][:10]))
            if fid.get("style_warnings"):
                md.append("- 样式编译提示：%s" % "；".join(str(w)[:120] for w in fid["style_warnings"][:10]))
            md.append("")
        md.append("## 复核\n")
        md.append("先打开 `%s` 看全量缩略图，再逐张 Read 原图核对：没截错页、文字不溢出、元素不重叠、"
                  "没有把未证实状态画进去；页面图只能以 `page_mock` 身份出现在卡片里，图注以「%s」开头。"
                  % (report.get("contact_sheet") or "_contact-sheet.jpg", CAPTION_MOCK_PREFIX))
        (out_dir / "_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")

        attached = []
        if args.attach and attach_plan:
            for p, n, rel in attach_plan:
                c = cards_data["cards"][n - 1]
                c["image"] = rel
                c["image_caption"] = p["caption"]
                c["image_origin"] = "page_mock"
                c["image_scope"] = "card"
                attached.append({"card": n, "image": rel, "page": p["name"]})
            write_cards_atomic(cards_path, cards_data)
        print(json.dumps({"shots": len(shots), "out": str(out_dir), "attached": len(attached),
                          "contact_sheet": report.get("contact_sheet")}, ensure_ascii=False))
        return 0
    except ReplicaError as e:
        shutil.rmtree(str(staging), ignore_errors=True)
        print("[page_replica] ERROR: %s" % e, file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 —— 兜底同样不留半成品
        shutil.rmtree(str(staging), ignore_errors=True)
        print("[page_replica] ERROR: 未预期失败：%s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1
    finally:
        if staging.exists():
            shutil.rmtree(str(staging), ignore_errors=True)


def blank_detail_ok(detail):
    return bool(detail)


# --------------------------------------------------------------------------- plan
def _slug(platform, stem, used):
    s = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-") or "page"
    base = "%s-%s" % (platform, s)
    name, i = base, 2
    while name in used:
        name = "%s-%d" % (base, i)
        i += 1
    used.add(name)
    return name


def _line_count(path):
    try:
        text = Path(path).read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return 0
    return len(text.split("\n")) - (1 if text.endswith("\n") else 0)


def select_candidate_indices(by_platform, per_platform=None, max_select=20):
    """返回 {(plat, idx): reason_tag}：默认每端最佳页保底 + 跨端/跨模块轮询补足到 max_select。"""
    order = ("web", "h5", "miniprogram", "android", "ios")
    sorted_map = {p: sorted(by_platform.get(p) or [], key=lambda c: (-(c.get("score") or 0), c["page_file"]))
                  for p in order}
    if per_platform is not None and int(per_platform) > 0:
        return {(p, i): "per_platform" for p, items in sorted_map.items() for i in range(min(int(per_platform), len(items)))}
    picked = {}
    if max_select is None or int(max_select) <= 0:
        max_select = 20
    max_select = int(max_select)
    # 第 1 轮：每端最佳页保底
    for p in order:
        if sorted_map[p] and len(picked) < max_select:
            picked[(p, 0)] = "best_of_platform"
    # 后续轮：跨端轮询 + 同端优先挑不同目录模块
    while len(picked) < max_select:
        progressed = False
        for p in order:
            if len(picked) >= max_select:
                break
            used_dirs = {str(Path(sorted_map[p][i]["page_file"]).parent) for (pp, i) in picked if pp == p}
            next_i = None
            for i, c in enumerate(sorted_map[p]):
                if (p, i) not in picked and str(Path(c["page_file"]).parent) not in used_dirs:
                    next_i = i
                    break
            if next_i is None:
                for i in range(len(sorted_map[p])):
                    if (p, i) not in picked:
                        next_i = i
                        break
            if next_i is not None:
                picked[(p, next_i)] = "diverse_fill"
                progressed = True
        if not progressed:
            break
    return picked


def build_plan_pages(candidates, root, per_platform=None, max_select=20):
    """把代码扫描候选变成页面清单：默认每端最佳页保底并轮询补足到 max_select，其余写原因说明。"""
    by_platform = {}
    for c in candidates:
        by_platform.setdefault(c["platform"], []).append(c)
    picked = select_candidate_indices(by_platform, per_platform=per_platform, max_select=max_select)
    used = set()
    pages = []
    for plat in ("web", "h5", "miniprogram", "android", "ios"):
        items = sorted(by_platform.get(plat) or [], key=lambda c: (-(c.get("score") or 0), c["page_file"]))
        for i, c in enumerate(items):
            name = _slug(plat, Path(c["page_file"]).stem if plat not in ("h5", "web") else
                         ("-".join(Path(c["page_file"]).parts[-3:-1]) or Path(c["page_file"]).stem), used)
            title = c.get("title") or Path(c["page_file"]).stem
            srcs = [{"file": c["page_file"], "lines": "1-%d" % max(1, _line_count(Path(root) / c["page_file"])),
                     "role": "page"}]
            for rel in (c.get("related_files") or [])[:2]:
                srcs.append({"file": rel, "lines": "1-%d" % max(1, _line_count(Path(root) / rel)),
                             "role": "related"})
            tag = picked.get((plat, i))
            sel = tag is not None
            reason = ("预选：本端代表页（每端最佳页保底）；需补 source_html/data 或 blocks 并核对 sources 行号，跑不起来也要静态模拟"
                      if tag == "best_of_platform" else
                      "预选：按跨端与模块多样性补足选页；尽量保留截图，要删减需写清业务理由"
                      if tag == "diverse_fill" else
                      "候选页面（未进首批预选，非不重要）：涉及主要功能/业务链路的建议改 selected=true 补截图")
            entry = {
                "name": name, "platform": plat, "title": title, "route": c.get("route") or "",
                "state": "default", "capture_kind": "page_mock", "selected": sel,
                "reason": reason,
                "viewport": list(PLATFORMS[plat]["viewport"]), "sources": srcs,
                "analysis_depth": "overview",
                "sample_texts": [], "blocks": [], "cards": [],
                "caption": CAPTION_MOCK_PREFIX + title,
            }
            pages.append(entry)
    return pages


def cmd_plan(args):
    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        _fail("--root 不是目录：%s" % root)
    import code_scan
    result = code_scan.scan_pages(str(root))
    cands = result.get("candidates") or []
    per_platform = args.per_platform if getattr(args, "per_platform", None) else None
    if per_platform is not None and per_platform <= 0:
        per_platform = None
    max_select = getattr(args, "max_select", 20) or 20
    pages = build_plan_pages(cands, root, per_platform=per_platform, max_select=max_select)
    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    plan = {
        "schema": SCHEMA, "project": root.name,
        "root": os.path.relpath(str(root), str(out.parent)),
        "generated_at": time.strftime("%Y-%m-%d %H:%M"),
        "note": ("由 page_replica.py plan 从代码扫描生成。涉及前端页面的代码解读应尽量包含页面截图：能在本机真实运行优先 page_shots.py 实拍（capture_kind=page_live），"
                 "跑不起来用 page_replica.py 静态模拟（capture_kind=page_mock）：selected=true 的页面优先用 source_html 块（自动展开同目录 Vue 子组件、UI 组件库、SCSS/Less 子集），"
                 "交互复杂再补声明式 blocks，并核对 sources 行号；只有确实无前端页面或文件纯工具/类型声明不涉界面时才可写空 pages/不选页并写清 reason。"),
        "candidates_scanned": len(cands),
        "candidates_by_platform": result.get("counts") or {},
        "pages": pages,
    }
    if not pages:
        plan["reason"] = "未扫描到前端页面候选（Web/H5/小程序/Android/iOS 页面模板均未发现）"
    write_json_atomic(out, plan)
    print(json.dumps({"out": str(out), "candidates": len(cands), "pages": len(pages),
                      "selected": sum(1 for p in pages if p["selected"]),
                      "by_platform": result.get("counts") or {}}, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="页面静态复刻：按源码证据绘制自包含 HTML 并截成标注清楚的静态页面图（page_mock）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("plan", help="从工程扫描出多端页面候选并生成 plan/pages.json")
    p1.add_argument("--root", required=True, help="工程根目录")
    p1.add_argument("--out", required=True, help="输出清单路径（如 <专题>/plan/pages.json）")
    p1.add_argument("--per-platform", dest="per_platform", type=int, default=None,
                    help="显式指定每端预选页数（兼容旧口径；不传则用默认策略：每端最佳页保底+跨端/跨模块轮询补足）")
    p1.add_argument("--max-select", dest="max_select", type=int, default=20,
                    help="默认策略下预选 selected=true 的最大页面数（默认 20；仅在不传 --per-platform 时生效）")
    p2 = sub.add_parser("render", help="按 pages.json 渲染静态复刻页面并截图、写报告、可选挂卡")
    p2.add_argument("--plan", required=True, help="plan/pages.json")
    p2.add_argument("--out", required=True, help="输出目录（如 gen/figs/pages）")
    p2.add_argument("--root", default=None, help="覆盖清单里的 root（工程根目录）")
    p2.add_argument("--attach", default=None, help="写回配图的 cards.json（与 --image-prefix 配合）")
    p2.add_argument("--image-prefix", dest="image_prefix", default="figs/pages/", help="写进 cards.json 的 image 前缀")
    p2.add_argument("--browser", default=None, help="浏览器可执行文件路径（默认自动探测 Chrome/Chromium/Edge）")
    p2.add_argument("--dpr", type=float, default=1.0)
    p2.add_argument("--timeout", type=int, default=browser_shot.CHROME_TIMEOUT)
    p2.add_argument("--no-contact-sheet", dest="no_contact_sheet", action="store_true")
    p2.add_argument("--sheet-cols", dest="sheet_cols", type=int, default=3)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "plan":
            return cmd_plan(args)
        return cmd_render(args)
    except ReplicaError as e:
        print("[page_replica] ERROR: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())