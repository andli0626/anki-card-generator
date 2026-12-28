#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""topic_poster.py —— Anki 专题总结图的「排字合成」渲染器（文字/卡片/图标用 HTML+CSS+SVG，Chrome 无头截图）。

背景：本机扩散模型（Qwen-Image-2.1 Turbo）画小字中文必然出错（像素不够 + 画像素不是排版）。
专题总结图天然带「标题 + 3–6 个板块 + 每块 1–2 个关键词」多处中文，纯模型出图常乱码；
本脚本把「图」和「字」拆开：文字/卡片/图标/箭头全部由 HTML/CSS + 内联 SVG 渲染（100% 正确、约 1–2 秒、0 积分），
底图默认纯 CSS 矢量装饰（渐变天空 / 水彩叶 / 飞鸟 / 城市天际线 / 波浪），可选 --bg ai 调本机模型只生成无文字底图。

与 local-image-gen/scripts/poster.py 同源（GA成都 / 图文卡版式），改一处要同步另一处（见 LESSONS.md）。

用法：
  python3 topic_poster.py doctor
  python3 topic_poster.py render --overview overview.json --out x.png [--width 1200 --height 900]
                                 [--theme light|dark] [--bg css|ai] [--scale 2]

约定：日志写 stderr，结果 JSON 写 stdout（一行）。退出码：0 成功；2 有告警（文字溢出 / AI 底图回退）/无 Chrome；1 致命错误。
"""
import argparse
import hashlib
import html
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import diagram_render as dr  # noqa: E402  复用 which_chrome（支持 CHROME_BIN 与各平台路径）


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), file=sys.stderr, flush=True)


# ------------------------------------------------------------------ 色板（GA成都 / 图文卡·马卡龙色，按序循环）
PALETTE = {
    "blue":   {"c": "#2E86FF", "l": "#8DC0FF", "bg": "rgba(46,134,255,.13)",  "bd": "rgba(46,134,255,.36)",  "txt": "#1B5FC4", "sh": "rgba(46,134,255,.45)",  "ring": "rgba(255,255,255,.9)"},
    "cyan":   {"c": "#12B5D6", "l": "#86E0EE", "bg": "rgba(18,181,214,.13)",  "bd": "rgba(18,181,214,.36)",  "txt": "#0B7F97", "sh": "rgba(18,181,214,.45)",  "ring": "rgba(255,255,255,.9)"},
    "green":  {"c": "#2FBF71", "l": "#93E3B6", "bg": "rgba(47,191,113,.13)",  "bd": "rgba(47,191,113,.36)",  "txt": "#1B8A4E", "sh": "rgba(47,191,113,.45)",  "ring": "rgba(255,255,255,.9)"},
    "orange": {"c": "#FF8A3D", "l": "#FFC693", "bg": "rgba(255,138,61,.13)",  "bd": "rgba(255,138,61,.36)",  "txt": "#C55B12", "sh": "rgba(255,138,61,.45)",  "ring": "rgba(255,255,255,.9)"},
    "purple": {"c": "#8B6CF6", "l": "#C7B7FC", "bg": "rgba(139,108,246,.13)", "bd": "rgba(139,108,246,.36)", "txt": "#5B3FD0", "sh": "rgba(139,108,246,.45)", "ring": "rgba(255,255,255,.9)"},
    "pink":   {"c": "#FF6FA5", "l": "#FFB4CE", "bg": "rgba(255,111,165,.13)", "bd": "rgba(255,111,165,.36)", "txt": "#C43A72", "sh": "rgba(255,111,165,.45)", "ring": "rgba(255,255,255,.9)"},
    "indigo": {"c": "#4F6BFF", "l": "#9CAEFF", "bg": "rgba(79,107,255,.13)",  "bd": "rgba(79,107,255,.36)",  "txt": "#2A41C9", "sh": "rgba(79,107,255,.45)",  "ring": "rgba(255,255,255,.9)"},
    "red":    {"c": "#E8483F", "l": "#FF9E97", "bg": "rgba(232,72,63,.12)",   "bd": "rgba(232,72,63,.34)",   "txt": "#B02A23", "sh": "rgba(232,72,63,.45)",   "ring": "rgba(255,255,255,.9)"},
}
ORDER = ["blue", "cyan", "green", "orange", "purple", "indigo"]   # 红/粉留给避坑警示，不参与自动循环


def pick_color(card, idx):
    """卡片颜色：显式 card.color 优先（支持色名或 #RRGGBB），否则按 ORDER 循环。"""
    col = (card.get("color") or "").strip()
    if col in PALETTE:
        return PALETTE[col]
    if col.startswith("#") and len(col) == 7:
        base = {"c": col, "l": "#FFFFFF", "bg": "rgba(120,140,170,.10)", "bd": "rgba(120,140,170,.3)",
                "txt": "#334155", "sh": "rgba(60,80,110,.35)", "ring": "rgba(255,255,255,.9)"}
        return base
    return PALETTE[ORDER[idx % len(ORDER)]]


def css_vars(style):
    return ("--c:%s;--l:%s;--bg:%s;--bd:%s;--txt:%s;--sh:%s;--ring:%s;" %
            (style["c"], style["l"], style["bg"], style["bd"], style["txt"], style["sh"], style["ring"]))


# ------------------------------------------------------------------ 内联 SVG 线性图标（24×24，白色描边）
ICONS = {
    "leaf":   '<path d="M5 19C5 11 9.5 5.5 19 5c0 9.5-5.5 14-14 14z"/><path d="M5 19l6-6"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.4 8.4-8 10-4.6-1.6-8-5-8-10V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    "doc":    '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/><path d="M10 13h6M10 17h6"/>',
    "chart":  '<path d="M4 20h16"/><path d="M7 20v-6M12 20V9M17 20V5"/>',
    "book":   '<path d="M4 5c2.7-1.4 5.4-1 8 1 2.6-2 5.3-2.4 8-1v14c-2.7-1.4-5.4-1-8 1-2.6-2-5.3-2.4-8-1z"/><path d="M12 6v14"/>',
    "gear":   '<circle cx="12" cy="12" r="3.2"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.2 5.2l2.1 2.1M16.7 16.7l2.1 2.1M18.8 5.2l-2.1 2.1M7.3 16.7l-2.1 2.1"/>',
    "bolt":   '<path d="M13 2.5L4.5 14H11l-1 7.5L19 10h-6.5z"/>',
    "db":     '<ellipse cx="12" cy="5.5" rx="7.5" ry="2.8"/><path d="M4.5 5.5v6.5c0 1.6 3.4 2.8 7.5 2.8s7.5-1.2 7.5-2.8V5.5"/><path d="M4.5 12v6.5c0 1.6 3.4 2.8 7.5 2.8s7.5-1.2 7.5-2.8V12"/>',
    "cloud":  '<path d="M7 18.5h9.5a4 4 0 0 0 .5-8A6 6 0 0 0 6 9.8a4.3 4.3 0 0 0 1 8.7z"/>',
    "check":  '<circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.8 2.8 5.2-5.6"/>',
    "flag":   '<path d="M6 21V4"/><path d="M6 4.5h11l-2.5 4 2.5 4H6"/>',
    "link":   '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1.3 1.3"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.3-1.3"/>',
    "users":  '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6"/><path d="M16 5.5a3.5 3.5 0 0 1 0 6.5M18 14.5c2.2.8 3.5 2.8 3.5 5.5"/>',
    "clock":  '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "code":   '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5M13.5 4l-3 16"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/><path d="M3 17.5l9 5 9-5"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.3"/>',
    "rocket": '<path d="M12 3c3 2 4.8 5.4 4.8 8.8L14 15H10l-2.8-3.2C7.2 8.4 9 5 12 3z"/><circle cx="12" cy="9.6" r="1.6"/><path d="M9.8 15L7 19l3.2-1M14.2 15L17 19l-3.2-1"/>',
    "lock":   '<rect x="5" y="11" width="14" height="10" rx="2.5"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/><path d="M12 15v2.5"/>',
    "globe":  '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3c3 3 4.5 6 4.5 9s-1.5 6-4.5 9c-3-3-4.5-6-4.5-9S9 6 12 3z"/>',
    "flow":   '<circle cx="5.5" cy="6" r="2.2"/><circle cx="18.5" cy="12" r="2.2"/><circle cx="5.5" cy="18" r="2.2"/><path d="M7.5 7.4l8.8 3.4M7.5 16.6l8.8-3.4"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "wrench": '<path d="M14.5 6.5a4 4 0 0 0 5 5l-9 9a2.1 2.1 0 0 1-3-3l9-9a4 4 0 0 0-2-2z"/><path d="M14.5 6.5l-2 2"/>',
}
ICON_ALIASES = {
    "叶": "leaf", "叶子": "leaf", "绿叶": "leaf", "生长": "leaf",
    "盾": "shield", "盾牌": "shield", "安全": "shield", "防护": "shield",
    "文档": "doc", "文件": "doc", "规范": "doc", "报告": "doc",
    "图表": "chart", "统计": "chart", "增长": "chart", "性能": "chart",
    "书": "book", "手册": "book", "教程": "book", "阅读": "book",
    "齿轮": "gear", "配置": "gear", "设置": "gear", "工程": "gear",
    "闪电": "bolt", "速度": "bolt", "快": "bolt",
    "数据库": "db", "数据": "db", "存储": "db",
    "云": "cloud", "云服务": "cloud", "云端": "cloud",
    "检查": "check", "勾": "check", "完成": "check", "通过": "check", "检测": "check",
    "旗": "flag", "旗帜": "flag", "里程碑": "flag", "目标": "target",
    "链接": "link", "接口": "link", "关联": "link",
    "人": "users", "团队": "users", "用户": "users", "人员": "users",
    "时钟": "clock", "时间": "clock", "定时": "clock", "事务": "clock",
    "代码": "code", "开发": "code", "编码": "code",
    "层": "layers", "分层": "layers", "架构": "layers", "结构": "layers",
    "火箭": "rocket", "发布": "rocket", "上线": "rocket",
    "锁": "lock", "鉴权": "lock", "权限": "lock", "加密": "lock",
    "地球": "globe", "网络": "globe", "网关": "globe",
    "流程": "flow", "流转": "flow", "链路": "flow",
    "文件夹": "folder", "目录": "folder", "模块": "folder",
    "扳手": "wrench", "工具": "wrench", "构建": "wrench", "运维": "wrench",
}


def resolve_icon(name):
    n = (name or "").strip()
    if n in ICONS:
        return n
    if n.lower() in ICONS:
        return n.lower()
    if n in ICON_ALIASES:
        return ICON_ALIASES[n]
    return "target"


def icon_svg(name):
    inner = ICONS[resolve_icon(name)]
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>' % inner)


# ------------------------------------------------------------------ 背景装饰（纯矢量：天际线 / 波浪 / 叶子 / 云 / 飞鸟）
LEAF_PATH = "M0 0C15-7 27-24 25-48 8-43-9-26 0 0Z"


def _skyline(W, H, theme, seed=11):
    import random
    rnd = random.Random(seed)
    base = H - 4
    maxh = int(H * 0.19)
    rects = []
    x = -16
    while x < W + 16:
        bw = rnd.choice([22, 30, 38, 46, 58])
        bh = rnd.randint(int(maxh * 0.28), maxh)
        rects.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%d" rx="2.5"/>' % (x, base - bh, bw, bh + 12))
        if rnd.random() < 0.25:
            rects.append('<rect x="%.1f" y="%.1f" width="%.1f" height="14" rx="1.5"/>' % (x + bw * 0.28, base - bh - 12, bw * 0.44))
        if rnd.random() < 0.13:
            cx = x + bw / 2.0
            rects.append('<path d="M%.1f %.1f h2.6 v56 h-2.6z"/>' % (cx - 1.3, base - bh - 58))
            rects.append('<rect x="%.1f" y="%.1f" width="15" height="10" rx="3.5"/>' % (cx - 7.5, base - bh - 66))
        x += bw + rnd.choice([1, 3, 6])
    return '<g opacity="%s" fill="url(#skg)">%s</g>' % (".9" if theme == "light" else ".8", "".join(rects))


def _waves(W, H):
    y1 = H - 96
    y2 = H - 62
    d1 = ("M0 %d C %d %d, %d %d, %d %d S %d %d, %d %d L %d %d L 0 %d Z" %
          (y1, W * .18, y1 - 26, W * .32, y1 + 16, W * .5, y1 - 6, W * .82, y1 - 26, W, y1 + 2, W, H, H))
    d2 = ("M0 %d C %d %d, %d %d, %d %d S %d %d, %d %d L %d %d L 0 %d Z" %
          (y2, W * .2, y2 - 22, W * .42, y2 + 20, W * .64, y2 - 4, W * .86, y2 - 20, W, y2 + 4, W, H, H))
    return '<path d="%s" fill="url(#wv1)" opacity=".78"/><path d="%s" fill="url(#wv2)" opacity=".85"/>' % (d1, d2)


def _leaf_branch(tx, ty, scale=1.0, rot=0, flip=False, theme="light"):
    if theme == "light":
        c1, c2, stem = "#9BDD9F", "#3E9E62", "#4C9E6A"
    else:
        c1, c2, stem = "#2F8C7A", "#14524A", "#2A7365"
    sx = -scale if flip else scale
    s = ['<g transform="translate(%s,%s) rotate(%s) scale(%s,%s)" opacity=".82">' % (tx, ty, rot, sx, scale)]
    s.append('<path d="M0 0 C 16 -46, 44 -92, 94 -130" fill="none" stroke="%s" stroke-width="5" stroke-linecap="round" opacity=".8"/>' % stem)
    for (px, py, r, sc) in [(14, -34, -62, .8), (40, -70, -54, .95), (66, -100, -46, 1.0),
                            (36, -100, 34, .85), (62, -128, 42, .9), (8, -20, 122, .72)]:
        s.append('<path d="%s" transform="translate(%s,%s) rotate(%s) scale(%s)" fill="%s" stroke="%s" stroke-width="1.4" opacity=".8"/>'
                 % (LEAF_PATH, px, py, r, sc, c1, c2))
    s.append('</g>')
    return "".join(s)


def _cloud(x, y, s=1.0, op=.85, theme="light"):
    if theme == "dark":
        fill, op = "#2F5FA8", op * 0.42
    else:
        fill = "#FFFFFF"
    return ('<g transform="translate(%s,%s) scale(%s)" fill="%s" opacity="%s">'
            '<ellipse cx="0" cy="0" rx="58" ry="17"/><ellipse cx="-28" cy="-11" rx="27" ry="16"/>'
            '<ellipse cx="16" cy="-15" rx="34" ry="20"/></g>' % (x, y, s, fill, op))


def _bird(x, y, s=1.0, col="#54708F"):
    return ('<g transform="translate(%s,%s) scale(%s)"><path d="M0 6 Q7 -4 14 4 Q21 -4 28 6" '
            'fill="none" stroke="%s" stroke-width="2.2" stroke-linecap="round" opacity=".78"/></g>' % (x, y, s, col))


def decor_svg(W, H, theme="light"):
    if theme == "light":
        sky = ("#E2EFFD", "#B5D1F2"); w1 = ("#DDEBFC", "#C6DCF6"); w2 = ("#EAF4FF", "#D3E5F9")
        birdc = "#56769A"
    else:
        sky = ("#1E4283", "#0A1C44"); w1 = ("#173670", "#0C2048"); w2 = ("#1D4184", "#0F2757")
        birdc = "#7FC8FF"
    parts = [
        '<defs>',
        '<linearGradient id="skg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/></linearGradient>' % sky,
        '<linearGradient id="wv1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/></linearGradient>' % w1,
        '<linearGradient id="wv2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/></linearGradient>' % w2,
        '</defs>',
        _skyline(W, H, theme),
        _waves(W, H),
        _cloud(W * 0.075, H * 0.115, 0.95, .9, theme),
        _cloud(W * 0.155, H * 0.075, 0.62, .8, theme),
        _leaf_branch(-6, H * 0.50, 1.05, 0, False, theme),
        _leaf_branch(W + 8, H * 0.985, 0.92, 180, False, theme),
        _bird(W * 0.905, H * 0.058, 0.86, birdc),
        _bird(W * 0.943, H * 0.092, 0.62, birdc),
    ]
    return '<svg class="decor" viewBox="0 0 %d %d" width="%d" height="%d" preserveAspectRatio="none" aria-hidden="true">%s</svg>' % (W, H, W, H, "".join(parts))


# ------------------------------------------------------------------ 公共 CSS / JS
CSS_BASE = r"""
*{box-sizing:border-box;-webkit-font-smoothing:antialiased}
html,body{margin:0;padding:0;background:#fff}
body{width:@@W@@px;height:@@H@@px;overflow:hidden}
.poster{position:relative;width:@@W@@px;height:@@H@@px;overflow:hidden;font-family:"PingFang SC","Hiragino Sans GB","Heiti SC","Microsoft YaHei",sans-serif;color:#334155;
  background:linear-gradient(180deg,#FFFFFF 0%,#F5FAFF 48%,#E7F1FC 100%)}
.poster.dark{background:linear-gradient(180deg,#0A1733 0%,#0F2557 55%,#12306B 100%);color:#DCE8FF}
.decor{position:absolute;left:0;top:0;z-index:0;pointer-events:none}
.bgimg{position:absolute;left:0;top:0;width:100%;height:100%;z-index:0;background-size:cover;background-position:center}
.veil{position:absolute;left:0;top:0;width:100%;height:100%;z-index:0;pointer-events:none;
  background:linear-gradient(180deg,rgba(255,255,255,.14) 0%,rgba(255,255,255,.56) 15%,rgba(255,255,255,.82) 50%,rgba(255,255,255,.62) 86%,rgba(255,255,255,.20) 100%)}
.poster.dark .veil{background:linear-gradient(180deg,rgba(10,23,51,.18) 0%,rgba(10,23,51,.60) 15%,rgba(10,23,51,.86) 50%,rgba(10,23,51,.66) 86%,rgba(10,23,51,.24) 100%)}
svg.conn{position:absolute;left:0;top:0;z-index:1;pointer-events:none;overflow:visible}

.tblock{position:absolute;left:0;right:0;top:@@T1@@px;z-index:3;display:flex;flex-direction:column;align-items:center}
.title{width:@@TW@@px;overflow:hidden;text-align:center;white-space:nowrap;font-weight:800;color:#16253F;line-height:1.12;letter-spacing:.01em;font-size:@@TS@@px}
.poster.dark .title{color:#F4F8FF}
.title .hl{color:var(--accent)}
.ttl-serif .title{font-family:"Songti SC","STSong","SimSun",serif;font-weight:900}
.ttl-sans .title{font-family:"PingFang SC","Hiragino Sans GB","Heiti SC",sans-serif;font-weight:800}
.sub{margin-top:@@SG@@px;display:flex;align-items:center;justify-content:center;gap:14px;font-size:@@SS@@px;color:#5D6F87;font-weight:400;letter-spacing:.05em;white-space:nowrap;width:@@TW@@px;overflow:hidden}
.poster.dark .sub{color:#A9C3EA}
.sub .ln{width:38px;height:1.6px;background:currentColor;opacity:.45;border-radius:2px;flex:none}
.sub .stxt{display:inline-block}

.ic{flex:none;display:flex;align-items:center;justify-content:center;color:#fff;position:relative;
  background:radial-gradient(circle at 34% 26%,var(--l) 0%,var(--c) 68%);
  box-shadow:0 10px 20px -6px var(--sh), 0 0 0 6px var(--ring);border-radius:50%}
.ic svg{width:52%;height:52%;display:block}
.poster.dark .ic{box-shadow:0 10px 22px -4px var(--sh), 0 0 0 5px rgba(255,255,255,.08)}

/* row 布局（ga-chengdu） */
.row{position:absolute;left:@@MX@@px;right:@@MX@@px;top:@@ROWTOP@@px;bottom:@@ROWBOT@@px;z-index:2;display:grid;grid-template-columns:repeat(@@N@@,1fr);gap:@@GAP@@px}
.cell{min-width:0;display:flex;flex-direction:column;align-items:center;min-height:0}
.cell .ic{width:@@IC@@px;height:@@IC@@px;margin-bottom:calc(@@IC@@px / -2);z-index:2}
.card{width:100%;flex:1;min-height:0;overflow:hidden;border-radius:20px;padding:calc(@@IC@@px / 2 + 20px) 12px 18px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:10px;
  background:linear-gradient(180deg,rgba(255,255,255,.96) 0%,var(--bg) 100%);border:1.5px solid var(--bd);
  box-shadow:0 10px 24px -12px rgba(22,37,63,.28), inset 0 1px 0 rgba(255,255,255,.8)}
.poster.dark .card{background:linear-gradient(180deg,rgba(255,255,255,.13) 0%,rgba(255,255,255,.04) 100%);box-shadow:0 10px 24px -12px rgba(0,0,0,.55)}
.ct{font-size:@@CT@@px;font-weight:800;color:#16253F;line-height:1.28;width:100%;text-wrap:balance}
.poster.dark .ct{color:#F2F7FF}
.cd{font-size:@@CD@@px;color:#7D8CA1;line-height:1.38;width:100%;font-weight:400;text-wrap:balance}
.poster.dark .cd{color:#A9C0E4}

/* grid 布局（避坑/多条目） */
.grid{position:absolute;left:@@MX@@px;right:@@MX@@px;top:@@ROWTOP@@px;bottom:@@ROWBOT@@px;z-index:2;display:grid;grid-template-columns:repeat(@@GC@@,1fr);grid-template-rows:repeat(@@GR@@,1fr);gap:@@GG@@px}
.gcard{min-width:0;min-height:0;overflow:hidden;border-radius:18px;padding:12px 16px;display:flex;align-items:center;gap:14px;text-align:left;
  background:linear-gradient(135deg,rgba(255,255,255,.96),var(--bg));border:1.5px solid var(--bd);box-shadow:0 8px 20px -12px rgba(22,37,63,.26)}
.poster.dark .gcard{background:linear-gradient(135deg,rgba(255,255,255,.13),rgba(255,255,255,.04));box-shadow:0 8px 20px -12px rgba(0,0,0,.55)}
.gcard .ic{width:@@GIC@@px;height:@@GIC@@px;box-shadow:0 8px 16px -6px var(--sh), 0 0 0 4px var(--ring)}
.gcard .gt{flex:1;min-width:0;display:flex;flex-direction:column;gap:4px}

/* flow-cards 布局 */
.fcol{position:absolute;top:@@BODYTOP@@px;height:@@BODYH@@px;display:flex;flex-direction:column;gap:@@FG@@px;z-index:2}
.fcol.left{left:@@MX@@px;width:@@CW@@px}
.fcol.right{right:@@MX@@px;width:@@CW@@px}
.fcard{flex:1;min-height:0;min-width:0;overflow:hidden;display:flex;align-items:center;gap:12px;padding:0 14px;border-radius:15px;text-align:left;
  background:linear-gradient(120deg,rgba(255,255,255,.96) 0%,var(--bg) 92%);border:1.5px solid var(--bd);box-shadow:0 8px 18px -12px rgba(22,37,63,.28)}
.poster.dark .fcard{background:linear-gradient(120deg,rgba(255,255,255,.13) 0%,rgba(255,255,255,.04) 92%);box-shadow:0 8px 18px -12px rgba(0,0,0,.55)}
.fcard .ic{width:@@FIC@@px;height:@@FIC@@px;box-shadow:0 6px 12px -6px var(--sh), 0 0 0 4px var(--ring)}
.fcard .ft{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.fcard .ct{font-size:@@FCT@@px}
.fcard .cd{font-size:@@FCD@@px;white-space:nowrap;overflow:hidden}
.core{position:absolute;left:@@CX@@px;width:@@COREW@@px;top:@@CORETOP@@px;height:@@COREH@@px;z-index:2;overflow:hidden;border-radius:22px;padding:14px 18px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;text-align:center;
  background:linear-gradient(165deg,#FFFFFF 0%,#EAF3FF 100%);border:2px solid #BCD6F7;box-shadow:0 16px 36px -16px rgba(22,53,95,.42), inset 0 1px 0 #fff}
.poster.dark .core{background:linear-gradient(165deg,rgba(255,255,255,.16),rgba(120,170,255,.08));border-color:rgba(130,190,255,.45);box-shadow:0 16px 36px -16px rgba(0,0,0,.6)}
.core .ic{width:@@CIC@@px;height:@@CIC@@px;box-shadow:0 10px 20px -6px var(--sh), 0 0 0 6px var(--ring)}
.core .kt{font-size:@@CKT@@px;font-weight:800;color:#16253F;letter-spacing:.02em;line-height:1.2}
.poster.dark .core .kt{color:#F4F8FF}
.core .cl{font-size:@@CCL@@px;color:#334155;background:rgba(46,134,255,.08);border:1px solid rgba(46,134,255,.18);border-radius:10px;padding:4px 12px;line-height:1.4;max-width:100%;text-wrap:balance}
.poster.dark .core .cl{color:#DCE8FF;background:rgba(120,170,255,.12);border-color:rgba(120,170,255,.26)}

/* 底部胶囊标签 */
.pills{position:absolute;left:@@MX@@px;right:@@MX@@px;bottom:@@PB@@px;z-index:3;display:flex;justify-content:center;align-items:center;gap:@@PG@@px}
.pill{height:@@PH@@px;max-width:@@PMAX@@px;overflow:hidden;display:inline-flex;align-items:center;padding:0 26px;border-radius:999px;border:1.5px solid var(--bd);
  background:linear-gradient(180deg,rgba(255,255,255,.92),var(--bg));color:var(--txt);font-weight:700;font-size:@@PF@@px;white-space:nowrap;box-shadow:0 6px 14px -8px var(--sh)}
.poster.dark .pill{background:linear-gradient(180deg,rgba(255,255,255,.12),rgba(255,255,255,.04));color:var(--l)}
.pill .fit{display:inline-block}
"""

JS_FIT = r"""
(function(){
  var issues = [];
  function overflows(c){
    if (c.scrollWidth > c.clientWidth + 1) return true;
    if (c.classList.contains('fit')) return false;
    if (c.scrollHeight > c.clientHeight + 1) return true;
    var cr = c.getBoundingClientRect();
    for (var i=0;i<c.children.length;i++){
      var k=c.children[i], r=k.getBoundingClientRect();
      if (!r.width && !r.height) continue;
      if (r.bottom > cr.bottom + 0.5 || r.top < cr.top - 0.5 || r.right > cr.right + 0.5 || r.left < cr.left - 0.5) return true;
    }
    return false;
  }
  function shrink(box){
    if (!overflows(box)) return true;
    var fits = box.classList.contains('fit') ? [box] : Array.prototype.slice.call(box.querySelectorAll('.fit'));
    if (!fits.length) fits = [box];
    for (var guard=0; guard<400; guard++){
      if (!overflows(box)) return true;
      var changed = false;
      for (var i=0;i<fits.length;i++){
        var el = fits[i];
        var cur = parseFloat(el.style.fontSize || getComputedStyle(el).fontSize);
        var min = parseFloat(el.getAttribute('data-minfs') || '11');
        if (cur > min + 0.01){ el.style.fontSize = (Math.max(min, cur - 0.5)) + 'px'; changed = true; }
      }
      if (!changed) break;
    }
    return !overflows(box);
  }
  function run(){
    var boxes = document.querySelectorAll('[data-box]');
    for (var i=0;i<boxes.length;i++){
      var b = boxes[i];
      if (!shrink(b)) issues.push((b.getAttribute('data-tag') || b.className || 'box') + ':' + (b.textContent || '').trim().slice(0, 20));
    }
    /* ---- 连接箭头 ---- */
    var svg = document.querySelector('svg.conn');
    if (svg && typeof LINKS !== 'undefined' && LINKS.length){
      var NS='http://www.w3.org/2000/svg';
      var poster = document.querySelector('.poster');
      var pr = poster.getBoundingClientRect();
      var outMap = {}, inMap = {};
      for (var j=0;j<LINKS.length;j++){
        var a=LINKS[j][0], b2=LINKS[j][1];
        (outMap[a]=outMap[a]||[]).push(j);
        (inMap[b2]=inMap[b2]||[]).push(j);
      }
      var attr = svg.getAttribute('data-arrow');
      var defs = document.createElementNS(NS,'defs');
      var mk = document.createElementNS(NS,'marker');
      mk.setAttribute('id','ah'); mk.setAttribute('viewBox','0 0 10 10'); mk.setAttribute('refX','7.2');
      mk.setAttribute('refY','5'); mk.setAttribute('markerWidth','6'); mk.setAttribute('markerHeight','6');
      mk.setAttribute('orient','auto-start-reverse');
      var mp = document.createElementNS(NS,'path'); mp.setAttribute('d','M0 0L10 5L0 10z'); mp.setAttribute('fill', attr);
      mk.appendChild(mp); defs.appendChild(mk); svg.appendChild(defs);
      function R(id){ var el=document.getElementById(id); var r=el.getBoundingClientRect(); return {x:r.left-pr.left, y:r.top-pr.top, w:r.width, h:r.height}; }
      for (var k=0;k<LINKS.length;k++){
        var lk=LINKS[k], A=R(lk[0]), B=R(lk[1]), kind=lk[2];
        var outs=outMap[lk[0]], ins=inMap[lk[1]];
        var oi=outs.indexOf(k), on=outs.length, ii=ins.indexOf(k), inn=ins.length;
        var x1,y1,x2,y2,d;
        if (kind==='h'){
          x1 = A.x + A.w; y1 = A.y + A.h * (on===1 ? 0.5 : 0.18 + 0.64*oi/(on-1));
          x2 = B.x;       y2 = B.y + B.h * (inn===1 ? 0.5 : 0.18 + 0.64*ii/(inn-1));
          var dx = Math.max(26, Math.abs(x2-x1)*0.5);
          d = 'M'+x1+','+y1+' C'+(x1+dx)+','+y1+' '+(x2-dx)+','+y2+' '+x2+','+y2;
        } else {
          x1 = A.x + A.w/2; y1 = A.y + A.h; x2 = B.x + B.w/2; y2 = B.y - 1;
          d = 'M'+x1+','+y1+' L'+x2+','+y2;
        }
        var p = document.createElementNS(NS,'path');
        p.setAttribute('d', d); p.setAttribute('fill','none'); p.setAttribute('stroke', attr);
        p.setAttribute('stroke-width', kind==='h' ? '2.6' : '2.4'); p.setAttribute('stroke-linecap','round');
        p.setAttribute('marker-end','url(#ah)');
        svg.appendChild(p);
      }
    }
    document.documentElement.setAttribute('data-overflow', issues.join(' | '));
    document.documentElement.setAttribute('data-fit-done', '1');
  }
  if (document.readyState === 'complete') run();
  else window.addEventListener('load', function(){ if (document.fonts && document.fonts.ready) document.fonts.ready.then(run); else run(); });
})();
"""


def fill_tpl(tpl, **kw):
    out = tpl
    for k, v in kw.items():
        out = out.replace("@@%s@@" % k, str(v))
    return out


def esc(s):
    return html.escape(str(s), quote=True)


def title_html(text, hls):
    out = esc(text)
    for h in sorted([h for h in (hls or []) if h], key=len, reverse=True):
        eh = esc(h)
        if eh in out and ('>%s<' % eh) not in out:
            out = out.replace(eh, '<span class="hl">%s</span>' % eh, 1)
    return out


def est_title_size(n_chars, W, base=None):
    """标题初始字号（之后由页面内 JS 自动收缩到不溢出）。"""
    if base:
        return int(base)
    s = min(W * 0.064, (W * 0.86) / max(n_chars, 1))
    return int(max(34, min(92, s)))


# ------------------------------------------------------------------ 模板：ga-chengdu（横排卡片 / 网格）
def build_ga_chengdu(spec):
    W, H = spec["size"]
    cards = spec["cards"]
    n = len(cards)
    pills = spec.get("pills") or []
    layout = spec.get("layout")
    if layout not in ("row", "grid"):
        layout = "row" if n <= 7 else "grid"
    mx = round(W * 0.036)
    tw = round(W * 0.885)

    # 头部
    title_plain = spec["title"]
    ts = est_title_size(len(title_plain), W, spec.get("title_size"))
    t1 = round(H * 0.062)
    sg = round(H * 0.018)
    ss = round(W * 0.0175)
    head = (
        '<div class="tblock">'
        '<div class="title fit" data-box data-tag="title" data-minfs="30" id="title" style="font-size:%dpx">%s</div>'
        '<div class="sub fit" data-box data-tag="sub" data-minfs="13" id="sub"><span class="ln"></span><span class="stxt">%s</span><span class="ln"></span></div>'
        '</div>' % (ts, title_html(title_plain, spec.get("title_hl")), esc(spec.get("subtitle", "")))
    )
    if not spec.get("subtitle"):
        head = (
            '<div class="tblock">'
            '<div class="title fit" data-box data-tag="title" data-minfs="30" id="title" style="font-size:%dpx">%s</div>'
            '</div>' % (ts, title_html(title_plain, spec.get("title_hl")))
        )

    # 主体
    if layout == "row":
        gap = 34 if n <= 6 else 26
        ic = 90 if n <= 5 else (78 if n == 6 else 68)
        ct = 25 if n <= 5 else (22 if n == 6 else 19)
        cd = 16 if n <= 5 else (14.5 if n == 6 else 13.5)
        rowtop = round(H * 0.30)
        # 卡片高度封顶 0.50H，避免 3:2 / 4:3 等更高画幅里卡片被拉得过长
        rowbot = max(round(H * 0.135) + (0 if pills else round(H * 0.03)), H - rowtop - round(H * 0.50))
        cells = []
        for i, c in enumerate(cards):
            st = pick_color(c, i)
            cells.append(
                '<div class="cell" style="%s">'
                '<div class="ic">%s</div>'
                '<div class="card" data-box data-tag="card%d">'
                '<div class="ct fit" data-minfs="12">%s</div>%s'
                '</div></div>' % (
                    css_vars(st), icon_svg(c.get("icon", "")), i + 1, esc(c.get("title", "")),
                    ('<div class="cd fit" data-minfs="9">%s</div>' % esc(c["desc"])) if c.get("desc") else ""))
        body = '<div class="row" style="--n:%d">%s</div>' % (n, "".join(cells))
        links = json.dumps([["c%d" % i, "c%d" % (i + 1), "h"] for i in range(n - 1)])
        # 给每张卡片补 id
        for i in range(n):
            body = body.replace('<div class="card" data-box data-tag="card%d">' % (i + 1),
                                '<div class="card" data-box data-tag="card%d" id="c%d">' % (i + 1, i), 1)
        rowtop = round(H * 0.30)
        layout_css = fill_tpl(""".row{top:@@TOP@@px;bottom:@@BOT@@px;left:@@MX@@px;right:@@MX@@px;gap:@@GAP@@px}
.cell .ic{width:@@IC@@px;height:@@IC@@px;margin-bottom:calc(@@IC@@px / -2)}
.card{padding:calc(@@IC@@px / 2 + 16px) 12px 16px}
.ct{font-size:@@CT@@px}.cd{font-size:@@CD@@px}""",
                               TOP=rowtop, BOT=rowbot, MX=mx, GAP=gap, IC=ic, CT=ct, CD=cd)
        icons_links = links
    else:
        gc = 3 if n > 4 else 2
        gr = (n + gc - 1) // gc
        gic = 54 if gr <= 2 else 46
        rowtop = round(H * 0.27)
        rowbot = (round(H * 0.135) if pills else round(H * 0.03))
        gcards = []
        for i, c in enumerate(cards):
            st = pick_color(c, i)
            gcards.append(
                '<div class="gcard" data-box data-tag="g%d" style="%s">'
                '<div class="ic">%s</div>'
                '<div class="gt"><div class="ct fit" data-minfs="12">%s</div>%s</div>'
                '</div>' % (
                    i, css_vars(st), icon_svg(c.get("icon", "")), esc(c.get("title", "")),
                    ('<div class="cd fit" data-minfs="9">%s</div>' % esc(c["desc"])) if c.get("desc") else ""))
        body = '<div class="grid">%s</div>' % "".join(gcards)
        layout_css = fill_tpl(""".grid{left:@@MX@@px;right:@@MX@@px;top:@@TOP@@px;bottom:@@BOT@@px;grid-template-columns:repeat(@@GC@@,1fr);grid-template-rows:repeat(@@GR@@,1fr);gap:14px 20px}
.gcard .ic{width:@@GIC@@px;height:@@GIC@@px}""", MX=mx, TOP=rowtop, BOT=rowbot, GC=gc, GR=gr, GIC=gic)
        icons_links = "[]"

    # 底部胶囊
    pills_html = ""
    if pills:
        ph = round(H * 0.072)
        pf = round(W * 0.0172)
        pg = 20
        items = []
        for i, p in enumerate(pills):
            st = PALETTE[ORDER[(i + 2) % len(ORDER)]]
            items.append('<div class="pill" data-box data-tag="pill%d" style="%s"><span class="fit" data-minfs="13">%s</span></div>'
                         % (i + 1, css_vars(st), esc(p)))
        pills_html = '<div class="pills">%s</div>' % "".join(items)
        layout_css += fill_tpl("""
.pills{bottom:@@PB@@px;gap:@@PG@@px}
.pill{height:@@PH@@px;font-size:@@PF@@px;max-width:%dpx}""" % tw, PB=round(H * 0.032), PG=pg, PH=ph, PF=pf)
    return head, body, pills_html, layout_css, icons_links


# ------------------------------------------------------------------ Chrome 无头渲染

# ------------------------------------------------------------------ Chrome 无头渲染
def find_chrome():
    """返回可用的 Chrome/Chromium 路径（复用 diagram_render.which_chrome，支持 CHROME_BIN）。"""
    return dr.which_chrome()


def chrome_run(chrome, html_path, W, H, png_path=None, scale=2, dump_dom=False, timeout=120):
    prof = tempfile.mkdtemp(prefix="poster_chrome_")
    url = pathlib.Path(html_path).resolve().as_uri()
    args = [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--no-default-browser-check", "--disable-extensions", "--disable-sync",
            "--disable-background-networking", "--disable-component-update", "--mute-audio",
            "--user-data-dir=" + prof, "--virtual-time-budget=4000"]
    if dump_dom:
        args += ["--dump-dom", url]
    else:
        args += ["--force-device-scale-factor=%s" % scale, "--window-size=%d,%d" % (W, H),
                 "--screenshot=" + os.path.abspath(png_path), url]
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    return p


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError("输出不是 PNG：" + path)
    w, h = struct.unpack(">II", head[16:24])
    return w, h





# ------------------------------------------------------------------ AI 无文字底图（可选，仅底图；文字仍由 HTML 渲染）
BG_NO_TEXT_SUFFIX = "整幅画面中不要出现任何文字、汉字、英文字母、数字、标题、标签、图标框、水印、签名；中部大面积干净留白，供后期排版卡片与文字；无人物。"
DEFAULT_BG_PROMPT = {
    "light": ("扁平化商务海报纯背景，横版，浅灰蓝到白色的柔和渐变，画面明亮通透；底部淡蓝色城市天际线剪影与层叠的波浪形浅蓝色带，"
              "左上角与右下角水彩绿色叶片，左上角淡云朵，右上角两只飞鸟剪影；中部大面积干净留白。留白充足，无水印，无品牌标志。"),
    "dark": ("扁平化商务海报纯背景，横版，深藏青到午夜蓝的柔和渐变，画面通透明亮；底部霓虹蓝城市天际线剪影与层叠的波浪形，"
             "左上角与右下角深青色水彩叶片，右上角两只飞鸟剪影；中部大面积干净留白。留白充足，无水印，无品牌标志。"),
}


def ensure_ai_bg(spec, out_dir, say, seed=None, timeout=None, regen=False):
    """调本机离线模型（local_image_backend.generate）只生成一张无文字底图；失败返回 None（调用方回退 CSS 背景）。"""
    import local_image_backend as local_ai
    theme = spec.get("theme") or "light"
    prompt = DEFAULT_BG_PROMPT.get(theme, DEFAULT_BG_PROMPT["light"])
    if "不要出现" not in prompt and "无文字" not in prompt:
        prompt = prompt.rstrip("。") + "。" + BG_NO_TEXT_SUFFIX
    W, H = spec["size"]
    key = hashlib.sha1(("%s|%dx%d|%s|turbo_int8" % (prompt, W, H, seed)).encode("utf-8")).hexdigest()[:8]
    bg_dir = os.path.join(out_dir, "_bg")
    os.makedirs(bg_dir, exist_ok=True)
    png = os.path.join(bg_dir, "bg_" + key + ".png")
    if os.path.isfile(png) and not regen:
        say("AI 底图已缓存：%s" % png)
        return {"path": png, "rel": "_bg/bg_" + key + ".png", "cached": True}
    with open(os.path.join(bg_dir, "bg_" + key + ".prompt.txt"), "w", encoding="utf-8") as f:
        f.write(prompt)
    say("生成 AI 无文字底图（%dx%d，预计 3–4 分钟）…" % (W, H))
    t0 = time.time()
    res = local_ai.generate(prompt, png, W, H, seed=seed, timeout=timeout, log=say)
    if res.get("status") != "success" or not os.path.isfile(png):
        say("AI 底图生成失败：%s" % (res.get("error") or res.get("status")))
        return None
    say("AI 底图完成 %.1fs → %s" % (time.time() - t0, png))
    return {"path": png, "rel": "_bg/bg_" + key + ".png", "cached": False,
            "elapsed_s": round(time.time() - t0, 1), "seed": res.get("seed")}


# ------------------------------------------------------------------ 组装 HTML（只保留 ga-chengdu 版式：横排卡片 / 网格）
def build_html(spec, bg_ctx):
    W, H = spec["size"]
    theme = spec.get("theme", "light")
    accent = spec.get("accent") or ("#FF6A1F" if theme == "light" else "#FFD166")
    head, body, pills_html, layout_css, links = build_ga_chengdu(spec)
    ttl_font = spec.get("title_font", "serif")
    base_pad = fill_tpl(CSS_BASE, W=W, H=H, T1=round(H * 0.062), TW=round(W * 0.885), TS=64,
                        SG=round(H * 0.018), SS=round(W * 0.0175),
                        MX=round(W * 0.036), ROWTOP=round(H * 0.30), ROWBOT=round(H * 0.135),
                        N=len(spec["cards"]), GAP=34, IC=90, CT=22, CD=14.5, GC=3, GR=1, GG=14, GIC=54,
                        BODYTOP=0, BODYH=100, FG=10, CW=100, FIC=46, FCT=19, FCD=14, CX=0, COREW=100,
                        CORETOP=0, COREH=100, CIC=60, CKT=24, CCL=14, PB=round(H * 0.032), PG=20,
                        PH=48, PF=round(W * 0.0172), PMAX=300)
    decor = ""
    if bg_ctx.get("kind") == "img":
        op = bg_ctx.get("opacity", 0.9)
        blur = bg_ctx.get("blur", 0)
        decor = ('<div class="bgimg" style="background-image:url(\'%s\');opacity:%s;%s"></div><div class="veil"></div>'
                 % (bg_ctx["src"], op, ("filter:blur(%spx);" % blur) if blur else ""))
    else:
        decor = decor_svg(W, H, theme)
    arrow_color = "#6E9BD4" if theme == "light" else "#5FC8FF"
    return """<!doctype html>
<html lang="zh-CN" data-fit-done="0" data-overflow="">
<head>
<meta charset="utf-8">
<title>%(title)s</title>
<style>
%(base_css)s
%(layout_css)s
:root{--accent:%(accent)s}
</style>
</head>
<body>
<div class="poster %(theme_cls)s %(ttl_cls)s">
%(decor)s
<svg class="conn" viewBox="0 0 %(W)d %(H)d" width="%(W)d" height="%(H)d" data-arrow="%(arrow)s"></svg>
%(head)s
%(body)s
%(pills)s
</div>
<script>var LINKS = %(links)s;</script>
<script>%(js)s</script>
</body>
</html>
""" % {
        "title": esc(spec["title"]), "base_css": base_pad, "layout_css": layout_css, "accent": accent,
        "theme_cls": "dark" if theme == "dark" else "", "ttl_cls": "ttl-sans" if ttl_font == "sans" else "ttl-serif",
        "decor": decor, "W": W, "H": H, "arrow": arrow_color, "head": head, "body": body,
        "pills": pills_html, "links": links or "[]", "js": JS_FIT,
    }


# ------------------------------------------------------------------ Anki 专题总览 → 排字 spec
ANKI_SUBTITLE = "一图看懂本专题的板块与核心概念"
ANKI_PILLS = ["一图看懂", "板块脉络", "核心概念"]
FALLBACK_ICONS = ["leaf", "doc", "gear", "chart", "users", "flow", "target", "book", "layers", "globe", "check", "flag"]
ICON_HINTS = [
    (("安全", "防护", "风险", "警示", "审计", "合规", "权限", "隐私", "隔离"), "shield"),
    (("数据", "数据库", "存储", "实体", "字段", "表结构", "索引", "模型"), "db"),
    (("接口", "调用", "关联", "集成", "连接", "协议", "通信", "网关"), "link"),
    (("流程", "链路", "步骤", "编排", "循环", "执行", "调度", "事务", "机制"), "flow"),
    (("架构", "分层", "层级", "结构", "体系", "框架", "模块", "组件"), "layers"),
    (("部署", "发布", "上线", "交付", "启动", "版本", "运维"), "rocket"),
    (("云", "集群", "容器", "服务", "网络", "节点", "负载"), "cloud"),
    (("代码", "开发", "源码", "函数", "脚本", "编译", "工程", "实现"), "code"),
    (("配置", "环境", "工具", "参数", "设置", "安装", "依赖"), "gear"),
    (("时间", "时序", "周期", "计划", "定时", "生命周期", "阶段"), "clock"),
    (("用户", "团队", "角色", "人员", "协作", "交付团队", "客户"), "users"),
    (("目标", "核心", "定位", "聚焦", "重点", "原则"), "target"),
    (("指标", "性能", "增长", "统计", "度量", "分析", "评估", "对比"), "chart"),
    (("学习", "阅读", "文档", "手册", "知识", "教程", "书本", "规范"), "book"),
    (("校验", "检查", "验证", "测试", "验收", "通过", "清单"), "check"),
    (("里程碑", "阶段目标", "规划", "路线", "前景", "方向"), "flag"),
    (("目录", "文件", "文档", "资料", "仓库", "资料夹"), "folder"),
]


def guess_icons(cards):
    """按板块名+关键词给每张卡挑一个不重复的母题图标（命中关键词优先，否则按兜底池轮换）。"""
    out = []
    for c in cards:
        text = "%s %s" % (c.get("title") or "", c.get("desc") or "")
        best, best_score = None, 0
        for keys, ic in ICON_HINTS:
            if ic in out:
                continue
            sc = sum(1 for k in keys if k in text)
            if sc > best_score:
                best, best_score = ic, sc
        if not best:
            best = next((x for x in FALLBACK_ICONS if x not in out), "target")
        out.append(best)
    return out


def overview_to_spec(overview, width=1200, height=900, theme="light", pills=None):
    """把专题总览 overview {title, subtitle, sections:[{label, items}]} 转成排字合成 spec（ga-chengdu 横排/网格）。"""
    overview = overview or {}
    title = re.sub(r"\s+", " ", str(overview.get("title") or "知识专题")).strip() or "知识专题"
    sections = []
    for sec in overview.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        label = re.sub(r"\s+", " ", str(sec.get("label") or "")).strip()
        items = []
        for x in sec.get("items") or []:
            it = re.sub(r"\s+", " ", str(x or "")).strip()
            if it and it not in items and it != label:
                items.append(it)
        if label:
            sections.append({"label": label, "items": items})
    if len(sections) == 1 and len(sections[0]["items"]) >= 2:
        # 只有一个板块时用关键词撑成卡片，避免整张图只有一张卡
        label = sections[0]["label"]
        sections = [{"label": it, "items": [label]} for it in sections[0]["items"][:7]]
    if not sections:
        sections = [{"label": title, "items": []}]
    cards = []
    for sec in sections[:7]:
        card = {"title": sec["label"]}
        if sec["items"]:
            card["desc"] = " · ".join(sec["items"])
        cards.append(card)
    for c, ic in zip(cards, guess_icons(cards)):
        c["icon"] = ic
    multi = len(cards) > 1
    return {
        "template": "ga-chengdu",
        "size": [int(width), int(height)],
        "theme": "dark" if str(theme).lower() == "dark" else "light",
        "title": title,
        "title_hl": [],
        "title_font": "serif",
        "subtitle": ANKI_SUBTITLE if multi else "",
        "cards": cards,
        "pills": list(pills) if pills is not None else (list(ANKI_PILLS) if multi else []),
    }


def render_topic_poster(overview, out_png, width=1200, height=900, theme="light", bg="css",
                        bg_seed=None, bg_timeout=None, bg_regen=False, scale=2, pills=None, log_fn=None):
    """排字合成渲染专题总结图：返回 {ok, provider, template, theme, png, html, png_px, render_s, background, overflow, warnings, spec}。"""
    say = log_fn or (lambda *a: None)
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("chrome_unavailable: 未找到 Chrome/Chromium（可用 CHROME_BIN 指定）；排字合成需要无头浏览器截图")
    out_png = os.path.abspath(out_png)
    out_dir = os.path.dirname(out_png)
    os.makedirs(out_dir, exist_ok=True)
    spec = overview_to_spec(overview, width, height, theme, pills=pills)
    W, H = spec["size"]
    scale = int(scale or 2)
    warnings = []
    bg_ctx = {"kind": "css"}
    if str(bg or "css").lower() == "ai":
        r = ensure_ai_bg(spec, out_dir, say, seed=bg_seed, timeout=bg_timeout, regen=bg_regen)
        if r:
            bg_ctx = {"kind": "img", "src": os.path.relpath(r["path"], out_dir).replace(os.sep, "/"), "opacity": 0.9}
        else:
            warnings.append("AI 无文字底图生成失败，已回退为纯 CSS 矢量背景")
    html_doc = build_html(spec, bg_ctx)
    html_path = os.path.splitext(out_png)[0] + ".html"
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_doc)
    if os.path.isfile(out_png):
        os.remove(out_png)
    t0 = time.time()
    p1 = chrome_run(chrome, html_path, W, H, png_path=out_png, scale=scale)
    if not os.path.isfile(out_png):
        raise RuntimeError("Chrome 截图失败（退出码 %s）：%s" % (p1.returncode, (p1.stderr or "")[-400:]))
    render_s = round(time.time() - t0, 2)
    p2 = chrome_run(chrome, html_path, W, H, dump_dom=True)
    dom = p2.stdout or ""
    m = re.search(r'data-overflow="([^"]*)"', dom)
    overflow = [x.strip() for x in html.unescape(m.group(1)).split("|") if x.strip()] if m else []
    fit_done = 'data-fit-done="1"' in dom
    if not fit_done:
        warnings.append("页面脚本未完成（data-fit-done=0），溢出检测结果不可用")
    if overflow:
        warnings.append("有 %d 处文字仍溢出（已缩到最小字号）：%s" % (len(overflow), "；".join(overflow)))
    pw, ph = png_size(out_png)
    ok = (not overflow) and fit_done and not warnings
    return {
        "ok": ok, "provider": "topic-poster", "template": spec["template"], "theme": spec["theme"],
        "png": out_png, "html": html_path, "png_px": [pw, ph], "render_s": render_s,
        "background": bg_ctx.get("src") if bg_ctx.get("kind") == "img" else "css-vector",
        "overflow": overflow, "warnings": warnings, "spec": spec,
    }


def chrome_available():
    return find_chrome()


def _cli(argv=None):
    p = argparse.ArgumentParser(prog="topic_poster.py", description="Anki 专题总结图排字合成（HTML/CSS 排字 + Chrome 无头截图）")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="检查本机是否可用（只需 Chrome/Chromium）")
    r = sub.add_parser("render", help="按 overview JSON 渲染专题总结图")
    r.add_argument("--overview", required=True, help="专题总览 JSON（含 title/sections）")
    r.add_argument("--out", required=True, help="输出 PNG 路径")
    r.add_argument("--width", type=int, default=1200)
    r.add_argument("--height", type=int, default=900)
    r.add_argument("--theme", choices=["light", "dark"], default="light")
    r.add_argument("--bg", choices=["css", "ai"], default="css")
    r.add_argument("--scale", type=int, default=2)
    r.add_argument("--seed", type=int, default=None)
    r.add_argument("--timeout", type=int, default=None)
    args = p.parse_args(argv)
    if args.cmd == "doctor":
        c = find_chrome()
        print(json.dumps({"available": bool(c), "chrome": c or ""}, ensure_ascii=False))
        return 0 if c else 2
    try:
        with open(args.overview, encoding="utf-8") as f:
            overview = json.load(f)
        res = render_topic_poster(overview, args.out, width=args.width, height=args.height, theme=args.theme,
                                  bg=args.bg, bg_seed=args.seed, bg_timeout=args.timeout, scale=args.scale, log_fn=log)
    except Exception as e:
        log("错误：%s" % e)
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 1
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    sys.exit(_cli())
