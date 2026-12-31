#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""topic_poster.py —— Anki 专题总结图的「排字合成」渲染器（文字/卡片/图标用 HTML+CSS+SVG，Chrome 无头截图）。

背景：本机扩散模型（Qwen-Image-2.1 Turbo）画小字中文必然出错（像素不够 + 画像素不是排版）。
专题总结图天然带「标题 + 3–6 个板块 + 每块 1–2 个关键词」多处中文，纯模型出图常乱码；
本脚本把「图」和「字」拆开：文字/卡片/图标/箭头全部由 HTML/CSS + 内联 SVG 渲染（100% 正确、约 1–2 秒、0 积分），
底图默认纯 CSS 矢量装饰，可选 --bg ai 调本机模型只生成无文字底图。

风格不再固定：渲染器吃「主题风格包（style.json）的 poster 契约」——皮肤（背景/墨色/色板/装饰/卡片/徽章/胶囊）
与版式（行 / 网格 / 步骤 / 泳道 / 分层 / 清单 / 警示 / 中心辐射）都随命中的风格包动态决定；
未传契约时保持旧 GA成都（cankao）默认皮肤与版式，行为不变。

用法：
  python3 topic_poster.py doctor [--binary-only]   # 默认真实渲染最小探针图验证浏览器可用
  python3 topic_poster.py render --overview overview.json --out x.png [--width 1200 --height 900]
                                 [--theme light|dark] [--bg css|ai] [--scale 2] [--style gov|tech|...]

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

import browser_shot as bs  # noqa: E402  共享离线浏览器截图后端（Playwright 单会话优先，CLI 兜底）
import diagram_render as dr  # noqa: E402  复用 which_chrome（支持 CHROME_BIN 与各平台路径）


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), file=sys.stderr, flush=True)


# ------------------------------------------------------------------ 色板（GA成都 / 图文卡·马卡龙色，按序循环）
PALETTE = {
    "blue":   {"c": "#2E86FF", "l": "#8DC0FF", "bg": "rgba(46,134,255,.16)",  "bd": "rgba(46,134,255,.38)",  "txt": "#1B5FC4", "sh": "rgba(46,134,255,.45)",  "ring": "rgba(255,255,255,.62)"},
    "cyan":   {"c": "#12B5D6", "l": "#86E0EE", "bg": "rgba(18,181,214,.16)",  "bd": "rgba(18,181,214,.38)",  "txt": "#0B7F97", "sh": "rgba(18,181,214,.45)",  "ring": "rgba(255,255,255,.62)"},
    "green":  {"c": "#2FBF71", "l": "#93E3B6", "bg": "rgba(47,191,113,.16)",  "bd": "rgba(47,191,113,.38)",  "txt": "#1B8A4E", "sh": "rgba(47,191,113,.45)",  "ring": "rgba(255,255,255,.62)"},
    "orange": {"c": "#FF8A3D", "l": "#FFC693", "bg": "rgba(255,138,61,.16)",  "bd": "rgba(255,138,61,.38)",  "txt": "#C55B12", "sh": "rgba(255,138,61,.45)",  "ring": "rgba(255,255,255,.62)"},
    "purple": {"c": "#8B6CF6", "l": "#C7B7FC", "bg": "rgba(139,108,246,.16)", "bd": "rgba(139,108,246,.38)", "txt": "#5B3FD0", "sh": "rgba(139,108,246,.45)", "ring": "rgba(255,255,255,.62)"},
    "pink":   {"c": "#FF6FA5", "l": "#FFB4CE", "bg": "rgba(255,111,165,.15)", "bd": "rgba(255,111,165,.38)", "txt": "#C43A72", "sh": "rgba(255,111,165,.45)", "ring": "rgba(255,255,255,.62)"},
    "indigo": {"c": "#4F6BFF", "l": "#9CAEFF", "bg": "rgba(79,107,255,.16)",  "bd": "rgba(79,107,255,.38)",  "txt": "#2A41C9", "sh": "rgba(79,107,255,.45)",  "ring": "rgba(255,255,255,.62)"},
    "red":    {"c": "#E8483F", "l": "#FF9E97", "bg": "rgba(232,72,63,.15)",   "bd": "rgba(232,72,63,.36)",   "txt": "#B02A23", "sh": "rgba(232,72,63,.45)",   "ring": "rgba(255,255,255,.62)"},
}
ORDER = ["blue", "cyan", "green", "orange", "purple", "indigo"]   # 红/粉留给避坑警示，不参与自动循环


# ------------------------------------------------------------------ 颜色派生（风格包给 hex 色板，这里派生浅/深/底/边/影）
def _hex_rgb(col):
    h = str(col or "").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6:
        return (46, 134, 255)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (46, 134, 255)


def _rgb_hex(rgb):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(x)))) for x in rgb)


def mix_color(a, b, t):
    ra, rb = _hex_rgb(a), _hex_rgb(b)
    return _rgb_hex([ra[i] + (rb[i] - ra[i]) * t for i in range(3)])


def rgba_color(col, alpha):
    r, g, b = _hex_rgb(col)
    return "rgba(%d,%d,%d,%.2f)" % (r, g, b, alpha)


def derive_color(hexcol):
    """由单个 hex 主色派生一套卡片色（c 主色 / l 浅色 / bg 淡底 / bd 描边 / txt 深字 / sh 投影 / ring 环）。"""
    h = str(hexcol or "").strip()
    if not (h.startswith("#") and len(h) in (4, 7)):
        h = "#2E86FF"
    return {
        "c": h, "l": mix_color(h, "#FFFFFF", 0.44), "bg": rgba_color(h, 0.16),
        "bd": rgba_color(h, 0.38), "txt": mix_color(h, "#000000", 0.30),
        "sh": rgba_color(h, 0.42), "ring": "rgba(255,255,255,.55)",
    }


def pick_color(card, idx, palette=None):
    """卡片颜色：显式 card.color 优先（色名或 #RRGGBB）；否则用风格包色板（循环）或旧马卡龙 ORDER 循环。"""
    col = (card.get("color") or "").strip()
    if col in PALETTE:
        return PALETTE[col]
    if col.startswith("#") and len(col) in (4, 7):
        return derive_color(col)
    if palette:
        return derive_color(palette[int(idx) % len(palette)])
    return PALETTE[ORDER[int(idx) % len(ORDER)]]


def css_vars(style):
    return ("--c:%s;--l:%s;--bg:%s;--bd:%s;--txt:%s;--sh:%s;--ring:%s;" %
            (style["c"], style["l"], style["bg"], style["bd"], style["txt"], style["sh"], style["ring"]))


# ------------------------------------------------------------------ 皮肤（风格包 poster 契约 → 归一化）
DEFAULT_SKIN = {
    "template": "ga-chengdu", "theme": "light", "layout": "row", "title_font": "serif",
    "accent": "#FF6A1F",
    "bg": "linear-gradient(180deg,#FFFFFF 0%,#F5FAFF 48%,#E7F1FC 100%)",
    "ink": "#16253F", "sub": "#5D6F87", "muted": "#7D8CA1",
    "palette": None, "decor": ["skyline"],
    "card": {"bg": "linear-gradient(180deg,rgba(255,255,255,.96) 0%,var(--bg) 100%)",
             "border": "var(--bd)", "radius": 20,
             "shadow": "0 10px 24px -12px rgba(22,37,63,.28), inset 0 1px 0 rgba(255,255,255,.8)"},
    "badge": {"radius": "50%", "bg": "radial-gradient(circle at 34% 26%,var(--l) 0%,var(--c) 68%)",
              "shadow": "0 10px 20px -6px var(--sh), 0 0 0 6px var(--ring)"},
    "pill": {"bg": "linear-gradient(180deg,rgba(255,255,255,.92),var(--bg))", "border": "var(--bd)",
             "color": "var(--txt)", "shadow": "0 6px 14px -8px var(--sh)"},
    "mini_bg": "#FFFFFF", "bg_prompt": None,
}
DARK_GENERIC = {
    "accent": "#FFD166",
    "bg": "linear-gradient(180deg,#0A1733 0%,#0F2557 55%,#12306B 100%)",
    "ink": "#F4F8FF", "sub": "#A9C3EA", "muted": "#A9C0E4",
    "card": {"bg": "linear-gradient(180deg,rgba(255,255,255,.13) 0%,rgba(255,255,255,.04) 100%)",
             "border": "rgba(255,255,255,.20)", "radius": 20,
             "shadow": "0 10px 24px -12px rgba(0,0,0,.55)"},
    "badge": {"radius": "50%", "bg": "radial-gradient(circle at 34% 26%,var(--l) 0%,var(--c) 68%)",
              "shadow": "0 10px 22px -4px var(--sh), 0 0 0 5px rgba(255,255,255,.08)"},
    "pill": {"bg": "linear-gradient(180deg,rgba(255,255,255,.12),rgba(255,255,255,.04))",
             "border": "rgba(255,255,255,.22)", "color": "#CFE4FF",
             "shadow": "0 6px 14px -8px rgba(0,0,0,.5)"},
    "mini_bg": "rgba(255,255,255,.10)", "bg_prompt": None,
}
LIGHT_GENERIC = {
    "accent": "#FF6A1F",
    "bg": "linear-gradient(180deg,#FFFFFF 0%,#F5FAFF 48%,#E7F1FC 100%)",
    "ink": "#16253F", "sub": "#5D6F87", "muted": "#7D8CA1",
    "card": {"bg": "linear-gradient(180deg,rgba(255,255,255,.96) 0%,var(--bg) 100%)",
             "border": "var(--bd)", "radius": 20,
             "shadow": "0 10px 24px -12px rgba(22,37,63,.28), inset 0 1px 0 rgba(255,255,255,.8)"},
    "badge": {"radius": "50%", "bg": "radial-gradient(circle at 34% 26%,var(--l) 0%,var(--c) 68%)",
              "shadow": "0 10px 20px -6px var(--sh), 0 0 0 6px var(--ring)"},
    "pill": {"bg": "linear-gradient(180deg,rgba(255,255,255,.92),var(--bg))", "border": "var(--bd)",
             "color": "var(--txt)", "shadow": "0 6px 14px -8px var(--sh)"},
    "mini_bg": "#FFFFFF", "bg_prompt": None,
}


def _skin_merge(dst, src):
    for k, v in (src or {}).items():
        if k == "alt":
            continue
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            dst[k].update(v)
        else:
            dst[k] = json.loads(json.dumps(v))


def normalize_skin(contract=None, theme=None, layout=None):
    """把风格包 poster 契约归一化成渲染皮肤；contract 为空 → 旧 GA成都内置皮肤（builtin=True，行为不变）。"""
    base = json.loads(json.dumps(DEFAULT_SKIN))
    if not isinstance(contract, dict) or not contract:
        base["builtin"] = True
        want = str(theme or "light").lower()
        if want == "dark":
            _skin_merge(base, DARK_GENERIC)
        base["theme"] = "dark" if want == "dark" else "light"
        base["layout"] = layout or base.get("layout") or "row"
        base["template"] = "ga-chengdu"
        return base
    _skin_merge(base, contract)
    declared = "dark" if str(base.get("theme") or "light").lower() == "dark" else "light"
    want = "dark" if str(theme or declared).lower() == "dark" else "light"
    if want != declared:
        alt = contract.get("alt") if isinstance(contract.get("alt"), dict) else None
        if alt and ("dark" if str(alt.get("theme") or want).lower() == "dark" else "light") == want:
            _skin_merge(base, alt)
        else:
            _skin_merge(base, DARK_GENERIC if want == "dark" else LIGHT_GENERIC)
    base["theme"] = want
    base["builtin"] = False
    base["layout"] = layout or base.get("layout") or "row"
    return base


def _radius(v, default="16px"):
    if isinstance(v, (int, float)):
        return "%spx" % v
    return str(v or default)


def skin_css(skin):
    """风格包皮肤覆盖 CSS（后置 + .poster.skin 更高特异性，压过旧 GA成都/深色默认样式）。"""
    if not skin or skin.get("builtin"):
        return ""
    c = skin.get("card") or {}
    b = skin.get("badge") or {}
    p = skin.get("pill") or {}
    out = [
        ".poster.skin{background:%s;color:%s}" % (skin.get("bg"), skin.get("ink")),
        ".poster.skin .title{color:%s}" % skin.get("ink"),
        ".poster.skin .sub{color:%s}" % skin.get("sub"),
        ".poster.skin .ct{color:%s}" % skin.get("ink"),
        ".poster.skin .cd{color:%s}" % skin.get("muted"),
        ".poster.skin .core .kt{color:%s}" % skin.get("ink"),
        ".poster.skin .core .cl{color:%s;background:%s;border-color:%s}" % (
            skin.get("ink"), skin.get("mini_bg"), c.get("border")),
    ]
    for sel in (".card", ".gcard", ".fcard", ".core", ".hcard", ".hubcore"):
        out.append(".poster.skin %s{background:%s;border-color:%s;border-radius:%s;box-shadow:%s}" % (
            sel, c.get("bg"), c.get("border"), _radius(c.get("radius"), "16px"), c.get("shadow") or "none"))
    out.append(".poster.skin .ic{background:%s;border-radius:%s;box-shadow:%s}" % (
        b.get("bg"), _radius(b.get("radius"), "50%"), b.get("shadow") or "none"))
    out.append(".poster.skin .pill{background:%s;border-color:%s;color:%s;box-shadow:%s}" % (
        p.get("bg"), p.get("border"), p.get("color"), p.get("shadow") or "none"))
    return "\n".join(out)


def skin_inline_vars(skin):
    """挂到 .poster 上的少量具体值变量，供新布局里的装饰/正文引用（不做跨元素 var 嵌套）。"""
    return ("--sk-ink:%s;--sk-sub:%s;--sk-muted:%s;--sk-mini:%s;--sk-accent:%s;" %
            (skin.get("ink"), skin.get("sub"), skin.get("muted"), skin.get("mini_bg"), skin.get("accent")))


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
    return '<g opacity="%s" fill="url(#skg)">%s</g>' % (".72" if theme == "light" else ".62", "".join(rects))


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
    s = ['<g transform="translate(%s,%s) rotate(%s) scale(%s,%s)" opacity=".68">' % (tx, ty, rot, sx, scale)]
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


def _decor_paper(W, H, theme, sk):
    ink = sk.get("ink") or "#16253F"
    op = ".5" if theme == "light" else ".35"
    parts = ['<defs><radialGradient id="pp1" cx="12%%" cy="8%%" r="55%%"><stop offset="0" stop-color="%s" stop-opacity=".07"/><stop offset="1" stop-color="%s" stop-opacity="0"/></radialGradient>'
             '<radialGradient id="pp2" cx="88%%" cy="92%%" r="50%%"><stop offset="0" stop-color="%s" stop-opacity=".06"/><stop offset="1" stop-color="%s" stop-opacity="0"/></radialGradient></defs>'
             % (ink, ink, ink, ink),
             '<rect x="0" y="0" width="%d" height="%d" fill="url(#pp1)"/>' % (W, H),
             '<rect x="0" y="0" width="%d" height="%d" fill="url(#pp2)"/>' % (W, H)]
    # 淡纸纹横线
    import random
    rnd = random.Random(7)
    for i in range(26):
        y = rnd.randint(8, H - 8)
        x0 = rnd.randint(0, max(1, W - 180))
        ln = rnd.randint(60, 220)
        parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1" opacity=".05"/>' % (x0, y, x0 + ln, y, ink))
    parts.append('<rect x="18" y="18" width="%d" height="%d" rx="10" fill="none" stroke="%s" stroke-width="1.6" opacity="%s"/>'
                 % (W - 36, H - 36, ink, ".10" if theme == "light" else ".14"))
    return "".join(parts), op


def _decor_meander(W, H, theme, sk):
    acc = sk.get("accent") or "#B3261E"
    s = 28
    def keypath(x0, y0, n):
        d = []
        for i in range(n):
            x = x0 + i * s * 1.5
            d.append("M%.1f %.1f h%.1f v-%.1f h-%.1f v%.1f h%.1f" % (x, y0, s * 1.2, s, s * 0.75, s * 0.62, s * 0.38))
        return " ".join(d)
    n = max(2, int((W * 0.30) / (s * 1.5)))
    parts = [
        '<g fill="none" stroke="%s" stroke-width="3" stroke-linecap="square" opacity=".22">' % acc,
        '<path d="%s"/>' % keypath(26, 30, n),
        '<path d="%s"/>' % keypath(26, 76, n),
        '<g transform="translate(%d,%d) rotate(180)">' % (W - 26, H - 30),
        '<path d="%s"/></g>' % keypath(-n * s * 1.5, 0, n),
        '<g transform="translate(%d,%d) rotate(180)">' % (W - 26, H - 24),
        '<path d="%s"/></g>' % keypath(-n * s * 1.5, -46, n),
        '</g>',
    ]
    return "".join(parts), ".22"


def _decor_seal(W, H, theme, sk):
    acc = sk.get("accent") or "#B3261E"
    sz = 52
    x, y = W - sz - 42, int(H * 0.165)
    k = sz / 60.0
    parts = [
        '<g transform="translate(%d,%d) scale(%.2f)" opacity=".78">' % (x, y, k),
        '<rect x="0" y="0" width="60" height="60" rx="6" fill="none" stroke="%s" stroke-width="4"/>' % acc,
        '<rect x="9" y="28" width="42" height="4" rx="1" fill="%s"/>' % acc,
        '<rect x="9" y="10" width="16" height="4" rx="1" fill="%s"/><rect x="35" y="10" width="16" height="4" rx="1" fill="%s"/>' % (acc, acc),
        '<rect x="28" y="8" width="4" height="46" rx="1" fill="%s"/>' % acc,
        '<rect x="9" y="40" width="16" height="4" rx="1" fill="%s"/><rect x="35" y="40" width="16" height="4" rx="1" fill="%s"/>' % (acc, acc),
        '<rect x="9" y="48" width="42" height="4" rx="1" fill="%s"/>' % acc,
        '</g>',
    ]
    return "".join(parts), ".78"


def _decor_grid(W, H, theme, sk):
    col = sk.get("accent") or "#1F6FEB"
    parts = ['<g stroke="%s" stroke-width="1" opacity="%s">' % (col, ".10" if theme == "light" else ".14")]
    step = 48
    for x in range(0, W + step, step):
        parts.append('<line x1="%d" y1="0" x2="%d" y2="%d"/>' % (x, x, H))
    for y in range(0, H + step, step):
        parts.append('<line x1="0" y1="%d" x2="%d" y2="%d"/>' % (y, W, y))
    parts.append('</g>')
    return "".join(parts), ".10"


def _decor_circuit(W, H, theme, sk):
    col = sk.get("accent") or "#1F6FEB"
    c2 = (sk.get("palette") or [col, "#12A5B8"])[1]
    op = ".55" if theme == "light" else ".7"
    def trace(x0, y0, pts, colr):
        d = "M%d %d " % (x0, y0) + " ".join("L%d %d" % (x0 + px, y0 + py) for px, py in pts)
        out = ['<path d="%s" fill="none" stroke="%s" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" opacity=".55"/>' % (d, colr)]
        for px, py in [(0, 0)] + pts:
            out.append('<circle cx="%d" cy="%d" r="4.5" fill="%s" opacity=".7"/>' % (x0 + px, y0 + py, colr))
        return "".join(out)
    parts = [
        trace(20, H * 0.30, [(60, 0), (60, 40), (130, 40), (130, 0)], col),
        trace(20, H * 0.42, [(90, 0), (90, 60), (170, 60)], c2),
        trace(W - 20, H * 0.62, [(-70, 0), (-70, -50), (-150, -50)], c2),
        trace(W - 20, H * 0.76, [(-110, 0), (-110, -70), (-40, -70), (-40, -110)], col),
    ]
    return "".join(parts), op


def _decor_ink(W, H, theme, sk):
    ink = sk.get("ink") or "#2E2A22"
    acc = sk.get("accent") or "#8C3B32"
    y = H - 10
    parts = [
        '<path d="M0 %d C %d %d, %d %d, %d %d S %d %d, %d %d L %d %d L 0 %d Z" fill="%s" opacity=".10"/>' % (
            y, W * .12, y - 56, W * .24, y - 22, W * .36, y - 44, W * .52, y - 70, W * .64, y - 30, W, y - 40, H, ink),
        '<path d="M0 %d C %d %d, %d %d, %d %d S %d %d, %d %d L %d %d L 0 %d Z" fill="%s" opacity=".07"/>' % (
            y + 6, W * .18, y - 26, W * .34, y - 6, W * .5, y - 20, W * .72, y - 40, W * .86, y - 10, W, y - 16, H, ink),
        '<path d="M24 92 C 120 60, 190 74, 250 54 C 200 88, 120 96, 24 92 Z" fill="%s" opacity=".14"/>' % acc,
        '<path d="M36 116 C 100 100, 150 106, 200 96 C 160 116, 96 122, 36 116 Z" fill="%s" opacity=".10"/>' % acc,
    ]
    return "".join(parts), ".9"


def _decor_hex(W, H, theme, sk):
    import math
    col = (sk.get("palette") or ["#20C2D6"])[2] if len(sk.get("palette") or []) > 2 else (sk.get("accent") or "#F5A623")
    r = 30
    dx = r * 1.732
    dy = r * 1.5
    parts = ['<g fill="none" stroke="%s" stroke-width="1.4" opacity="%s">' % (col, ".12" if theme == "dark" else ".10")]
    rows = int(H / dy) + 2
    cols = int(W / dx) + 2
    for j in range(rows):
        for i in range(cols):
            cx = i * dx + (dx / 2 if j % 2 else 0)
            cy = j * dy
            if cx > W + r or cy > H + r:
                continue
            pts = []
            for k in range(6):
                a = math.radians(60 * k)
                pts.append("%.1f,%.1f" % (cx + r * math.cos(a), cy + r * math.sin(a)))
            parts.append('<polygon points="%s"/>' % " ".join(pts))
    parts.append('</g>')
    return "".join(parts), ".12"


def _decor_radar(W, H, theme, sk):
    col = (sk.get("palette") or ["#20C2D6"])[2 % max(1, len(sk.get("palette") or ["#20C2D6"]))] if sk.get("palette") else "#20C2D6"
    cx, cy = W - 90, 96
    parts = ['<g fill="none" stroke="%s" stroke-width="2" opacity=".22">' % col]
    for rr in (36, 70, 104, 138):
        parts.append('<circle cx="%d" cy="%d" r="%d"/>' % (cx, cy, rr))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d"/>' % (cx, cy, cx - 138, cy + 40))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d"/>' % (cx, cy, cx - 120, cy - 70))
    parts.append('</g><circle cx="%d" cy="%d" r="5" fill="%s" opacity=".55"/>' % (cx, cy, col))
    return "".join(parts), ".22"


def _decor_alert(W, H, theme, sk):
    acc = sk.get("accent") or "#F5A623"
    h = 26
    parts = ['<g opacity=".55">']
    parts.append('<rect x="0" y="%d" width="%d" height="%d" fill="%s" opacity=".16"/>' % (H - h, W, h, acc))
    parts.append('<g fill="%s" opacity=".38">' % acc)
    step = 46
    for x in range(-h, W + h, step):
        parts.append('<polygon points="%d,%d %d,%d %d,%d %d,%d"/>' % (x, H - h, x + 14, H - h, x + 14 + h, H, x + h, H))
    parts.append('</g></g>')
    return "".join(parts), ".55"


def _decor_minimal(W, H, theme, sk):
    acc = sk.get("accent") or "#D7263D"
    ink = sk.get("ink") or "#111111"
    parts = [
        '<line x1="44" y1="34" x2="%d" y2="34" stroke="%s" stroke-width="1.4" opacity=".30"/>' % (W - 44, ink),
        '<rect x="46" y="52" width="16" height="16" fill="%s" opacity=".88"/>' % acc,
        '<rect x="%d" y="%d" width="74" height="74" fill="none" stroke="%s" stroke-width="1.4" opacity=".35"/>' % (W - 120, H - 116, ink),
        '<line x1="44" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1.4" opacity=".22"/>' % (H - 34, W - 44, H - 34, ink),
    ]
    return "".join(parts), ".8"


def _decor_dots(W, H, theme, sk):
    col = sk.get("accent") or "#1F6FEB"
    parts = ['<g fill="%s" opacity="%s">' % (col, ".14" if theme == "light" else ".20")]
    step = 36
    for j, y in enumerate(range(22, H, step)):
        for i, x in enumerate(range(22 + (18 if j % 2 else 0), W, step)):
            if (i + j) % 5 == 0:
                parts.append('<circle cx="%d" cy="%d" r="2.2"/>' % (x, y))
    parts.append('</g>')
    return "".join(parts), ".14"


DECOR_FNS = {
    "paper": _decor_paper, "meander": _decor_meander, "seal": _decor_seal, "grid": _decor_grid,
    "circuit": _decor_circuit, "ink": _decor_ink, "hex": _decor_hex, "radar": _decor_radar,
    "alert": _decor_alert, "minimal": _decor_minimal, "dots": _decor_dots,
}


def decor_svg(W, H, theme="light", skin=None):
    """背景装饰 SVG：内置皮肤或 decor 含 skyline 走旧 GA成都矢量（天际线/波浪/叶/云/飞鸟）；否则按皮肤 decor 列表分派。"""
    decor = list((skin or {}).get("decor") or ["skyline"])
    builtin = True if skin is None else bool(skin.get("builtin"))
    if builtin and decor == ["skyline"]:
        return _decor_skyline_legacy(W, H, theme)
    if "skyline" in decor:
        parts = [_decor_skyline_legacy(W, H, theme)]
        for d in decor:
            fn = DECOR_FNS.get(d)
            if fn:
                seg, _ = fn(W, H, theme, skin)
                parts.append(seg)
        return ('<svg class="decor" viewBox="0 0 %d %d" width="%d" height="%d" preserveAspectRatio="none" aria-hidden="true">%s</svg>'
                % (W, H, W, H, "".join(parts)))
    parts = []
    for d in decor:
        fn = DECOR_FNS.get(d)
        if fn:
            seg, _ = fn(W, H, theme, skin or {})
            parts.append(seg)
    return ('<svg class="decor" viewBox="0 0 %d %d" width="%d" height="%d" preserveAspectRatio="none" aria-hidden="true">%s</svg>'
            % (W, H, W, H, "".join(parts)))


def _decor_skyline_legacy(W, H, theme="light"):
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
        _leaf_branch(-6, H + 8, 0.82, -8, False, theme),
        _leaf_branch(W + 8, H * 0.985, 0.82, 180, False, theme),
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
  box-shadow:0 8px 18px -6px var(--sh), 0 0 0 4px var(--ring);border-radius:50%}
.ic svg{width:52%;height:52%;display:block}
.poster.dark .ic{box-shadow:0 10px 22px -4px var(--sh), 0 0 0 5px rgba(255,255,255,.08)}

/* row 布局（ga-chengdu） */
.row{position:absolute;left:@@MX@@px;right:@@MX@@px;top:@@ROWTOP@@px;bottom:@@ROWBOT@@px;z-index:2;display:grid;grid-template-columns:repeat(@@N@@,1fr);gap:@@GAP@@px}
.cell{min-width:0;display:flex;flex-direction:column;align-items:center;min-height:0}
.cell .ic{width:@@IC@@px;height:@@IC@@px;margin-bottom:calc(@@IC@@px / -2);z-index:2}
.card{width:100%;flex:1;min-height:0;overflow:hidden;position:relative;border-radius:20px;padding:calc(@@IC@@px / 2 + 20px) 12px 18px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:10px;
  background:linear-gradient(180deg,#FFFFFF 0%,var(--bg) 100%);border:1.5px solid var(--bd);
  box-shadow:0 10px 24px -12px rgba(22,37,63,.28), inset 0 1px 0 rgba(255,255,255,.8)}
.card::before{content:"";position:absolute;left:0;top:0;right:0;height:4px;
  background:linear-gradient(90deg,var(--c) 0%,var(--l) 100%)}
.poster.dark .card{background:linear-gradient(180deg,rgba(255,255,255,.14) 0%,rgba(255,255,255,.05) 100%);box-shadow:0 10px 24px -12px rgba(0,0,0,.55)}
.ct{font-size:@@CT@@px;font-weight:800;color:#16253F;line-height:1.28;width:100%;text-wrap:balance}
.poster.dark .ct{color:#F2F7FF}
.cd{font-size:@@CD@@px;color:#66788E;line-height:1.42;width:100%;font-weight:400;text-wrap:balance}
.poster.dark .cd{color:#A9C0E4}

/* grid 布局（避坑/多条目） */
.grid{position:absolute;left:@@MX@@px;right:@@MX@@px;top:@@ROWTOP@@px;bottom:@@ROWBOT@@px;z-index:2;display:grid;grid-template-columns:repeat(@@GC@@,1fr);grid-template-rows:repeat(@@GR@@,1fr);gap:@@GG@@px}
.gcard{min-width:0;min-height:0;overflow:hidden;border-radius:18px;padding:12px 16px;display:flex;align-items:center;gap:14px;text-align:left;
  background:linear-gradient(135deg,#FFFFFF 55%,var(--bg));border:1.5px solid var(--bd);border-left:5px solid var(--c);box-shadow:0 8px 20px -12px rgba(22,37,63,.26)}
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
.core .ic{width:@@CIC@@px;height:@@CIC@@px;box-shadow:0 8px 18px -6px var(--sh), 0 0 0 4px var(--ring)}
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
      mk.setAttribute('refY','5'); mk.setAttribute('markerWidth','7.5'); mk.setAttribute('markerHeight','7.5');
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
        p.setAttribute('stroke-width', kind==='h' ? '3.2' : '2.8'); p.setAttribute('stroke-linecap','round');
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
def _spec_palette(spec):
    sk = spec.get("skin") if isinstance(spec.get("skin"), dict) else {}
    pal = sk.get("palette")
    return pal if isinstance(pal, list) and pal else None


def build_ga_chengdu(spec):
    W, H = spec["size"]
    cards = spec["cards"]
    palette = _spec_palette(spec)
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
        rowtop = round(H * 0.275)
        # 卡片高度封顶 0.44H：内容少时不至于上下大片留白，3:2 / 4:3 等更高画幅也不会被拉得过长
        rowbot = max(round(H * 0.135) + (0 if pills else round(H * 0.03)), H - rowtop - round(H * 0.44))
        cells = []
        for i, c in enumerate(cards):
            st = pick_color(c, i, palette)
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
            st = pick_color(c, i, palette)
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

    # 底部胶囊（统一样式，避免彩虹杂色）
    pills_html, layout_css = _pills_block(spec, layout_css)
    return head, body, pills_html, layout_css, icons_links


# ------------------------------------------------------------------ 多版式（步骤 / 泳道 / 分层 / 清单 / 警示 / 中心辐射）
LAYOUT_BY_SIGNAL = {
    "steps": "steps", "swimlane": "columns", "layers": "layers", "pitfalls": "alert",
    "relations": "hub", "topology": "hub", "checklist": "checklist", "dark": "row", "concept": "hub",
}
_SIGNAL_CACHE = {}


def _signal_keywords():
    """读取 cankao variants 的结构关键词（与 card_illustration.layout_signal_scores 同一份数据）。"""
    if "kw" in _SIGNAL_CACHE:
        return _SIGNAL_CACHE["kw"]
    kw = {}
    try:
        with open(os.path.join(HERE, "..", "references", "illustration-styles", "cankao", "style.json"), encoding="utf-8") as f:
            data = json.load(f) or {}
        for vid, v in (data.get("variants") or {}).items():
            if isinstance(v, dict):
                kw[vid] = (list(v.get("keywords") or []), list(v.get("anti_keywords") or []))
    except (OSError, ValueError):
        kw = {}
    _SIGNAL_CACHE["kw"] = kw
    return kw


def signal_layout_from_text(text, default="row", threshold=3):
    """按总览文字的结构信号（steps/swimlane/layers/pitfalls/relations/topology/checklist）挑版式，低于阈值用 default。"""
    kw = _signal_keywords()
    text = str(text or "")
    best = None
    for vid, (keys, antis) in kw.items():
        if vid not in LAYOUT_BY_SIGNAL:
            continue
        sc = sum(text.count(k) for k in keys) - 2 * sum(text.count(k) for k in antis)
        if sc >= threshold and (best is None or sc > best[0]):
            best = (sc, vid)
    if not best:
        return default
    return LAYOUT_BY_SIGNAL.get(best[1], default)


def _head_block(spec):
    W, H = spec["size"]
    title_plain = spec["title"]
    ts = est_title_size(len(title_plain), W, spec.get("title_size"))
    th = title_html(title_plain, spec.get("title_hl"))
    if spec.get("subtitle"):
        return (
            '<div class="tblock">'
            '<div class="title fit" data-box data-tag="title" data-minfs="30" id="title" style="font-size:%dpx">%s</div>'
            '<div class="sub fit" data-box data-tag="sub" data-minfs="13" id="sub"><span class="ln"></span><span class="stxt">%s</span><span class="ln"></span></div>'
            '</div>' % (ts, th, esc(spec.get("subtitle", "")))
        )
    return (
        '<div class="tblock">'
        '<div class="title fit" data-box data-tag="title" data-minfs="30" id="title" style="font-size:%dpx">%s</div>'
        '</div>' % (ts, th)
    )


def _pill_style(spec):
    """胶囊统一样式：由皮肤墨色（ink）派生一套克制的灰蓝 tint，避免每枚胶囊颜色循环造成的彩虹杂色。"""
    sk = spec.get("skin") if isinstance(spec.get("skin"), dict) else {}
    ink = sk.get("ink") or ("#F4F8FF" if str(sk.get("theme") or spec.get("theme")) == "dark" else "#16253F")
    r, g, b = _hex_rgb(ink)
    dark_text = (r * 299 + g * 587 + b * 114) / 1000 < 140
    if dark_text:  # 浅色主题：墨色深 → 白底 + 墨色字
        return {"c": ink, "l": mix_color(ink, "#FFFFFF", 0.72),
                "bg": "rgba(%d,%d,%d,.07)" % (r, g, b), "bd": "rgba(%d,%d,%d,.22)" % (r, g, b),
                "txt": mix_color(ink, "#000000", 0.10), "sh": "rgba(%d,%d,%d,.25)" % (r, g, b),
                "ring": "rgba(255,255,255,.9)"}
    # 深色主题：墨色近白 → 半透明白胶囊 + 浅色字
    return {"c": ink, "l": ink, "bg": "rgba(255,255,255,.12)", "bd": "rgba(255,255,255,.26)",
            "txt": ink, "sh": "rgba(0,0,0,.45)", "ring": "rgba(255,255,255,.08)"}


def _pills_block(spec, layout_css):
    W, H = spec["size"]
    tw = round(W * 0.885)
    pills = spec.get("pills") or []
    if not pills:
        return "", layout_css
    ph = round(H * 0.072)
    pf = round(W * 0.0172)
    pg = 20
    st = _pill_style(spec)
    items = []
    for i, p in enumerate(pills):
        items.append('<div class="pill" data-box data-tag="pill%d" style="%s"><span class="fit" data-minfs="13">%s</span></div>'
                     % (i + 1, css_vars(st), esc(p)))
    html = '<div class="pills">%s</div>' % "".join(items)
    layout_css += fill_tpl("""
.pills{bottom:@@PB@@px;gap:@@PG@@px}
.pill{height:@@PH@@px;font-size:@@PF@@px;max-width:%dpx}""" % tw, PB=round(H * 0.032), PG=pg, PH=ph, PF=pf)
    return html, layout_css


def _body_top_bot(spec, top_ratio=0.275):
    W, H = spec["size"]
    top = round(H * top_ratio)
    bot = round(H * 0.135) if (spec.get("pills") or []) else round(H * 0.03)
    return top, bot


def _split_items(card):
    desc = str(card.get("desc") or "").strip()
    if not desc:
        return []
    parts = [x.strip() for x in re.split(r"\s*[·•]\s*", desc) if x.strip()]
    return parts or [desc]


# ---- 步骤时间轴（steps）：横排卡片 + 虚线轨道 + 序号徽章
def build_steps(spec):
    W, H = spec["size"]
    cards = spec["cards"]
    palette = _spec_palette(spec)
    n = len(cards)
    head = _head_block(spec)
    mx = round(W * 0.036)
    top, bot = _body_top_bot(spec)
    # 步骤卡内容少（标题 + 一行说明），主体高度同样封顶 0.44H，避免卡片上下大片留白
    bot = max(bot, H - top - round(H * 0.44))
    gap = 30 if n <= 5 else 22
    ic = 82 if n <= 5 else (70 if n == 6 else 62)
    ct = 23 if n <= 5 else (20 if n == 6 else 18)
    cd = 15 if n <= 5 else (13.5 if n == 6 else 12.5)
    cells = []
    links = []
    for i, c in enumerate(cards):
        st = pick_color(c, i, palette)
        cells.append(
            '<div class="cell" id="c%d" style="%s">'
            '<div class="ic">%s</div>'
            '<div class="card" data-box data-tag="step%d">'
            '<div class="sno">%02d</div>'
            '<div class="ct fit" data-minfs="12">%s</div>%s'
            '</div></div>' % (
                i, css_vars(st), icon_svg(c.get("icon", "")), i + 1, i + 1, esc(c.get("title", "")),
                ('<div class="cd fit" data-minfs="9">%s</div>' % esc(c["desc"])) if c.get("desc") else ""))
        if i < n - 1:
            links.append(["c%d" % i, "c%d" % (i + 1), "h"])
    body = '<div class="row steps" style="--n:%d">%s</div>' % (n, "".join(cells))
    layout_css = fill_tpl("""
.row.steps{top:@@TOP@@px;bottom:@@BOT@@px;left:@@MX@@px;right:@@MX@@px;gap:@@GAP@@px}
.row.steps::before{content:"";position:absolute;left:calc(50%/@@N@@);right:calc(50%/@@N@@);top:calc(@@IC@@px / 2 - 1.5px);height:3px;z-index:0;
  background:repeating-linear-gradient(90deg,var(--sk-sub,#94a3b8) 0 9px,transparent 9px 18px);opacity:.4;border-radius:2px}
.row.steps .cell{z-index:1}
.row.steps .cell .ic{width:@@IC@@px;height:@@IC@@px;margin-bottom:calc(@@IC@@px / -2);z-index:2}
.row.steps .card{padding:calc(@@IC@@px / 2 + 26px) 12px 16px;position:relative}
.row.steps .ct{font-size:@@CT@@px}.row.steps .cd{font-size:@@CD@@px}
.row.steps .sno{position:absolute;left:12px;top:8px;font:800 13px/1 ui-monospace,Menlo,monospace;letter-spacing:.06em;color:var(--c);opacity:.9}
""", TOP=top, BOT=bot, MX=mx, GAP=gap, N=n, IC=ic, CT=ct, CD=cd)
    pills_html, layout_css = _pills_block(spec, layout_css)
    return head, body, pills_html, layout_css, json.dumps(links)


# ---- 分层结构（layers）：纵向层级条带
def build_layers(spec):
    W, H = spec["size"]
    cards = spec["cards"]
    palette = _spec_palette(spec)
    n = len(cards)
    head = _head_block(spec)
    mx = round(W * 0.042)
    top, bot = _body_top_bot(spec)
    gap = 14 if n <= 5 else 10
    lt = 24 if n <= 5 else 21
    ld = 15 if n <= 5 else 13.5
    rows = []
    for i, c in enumerate(cards):
        st = pick_color(c, i, palette)
        rows.append(
            '<div class="layer" data-box data-tag="layer%d" id="c%d" style="%s">'
            '<div class="lic">%s</div>'
            '<div class="lt fit" data-minfs="13">%s</div>%s'
            '<div class="lno">%02d / %02d</div>'
            '</div>' % (
                i + 1, i, css_vars(st), icon_svg(c.get("icon", "")), esc(c.get("title", "")),
                ('<div class="ld fit" data-minfs="9">%s</div>' % esc(c["desc"])) if c.get("desc") else "",
                i + 1, n))
    body = '<div class="layers">%s</div>' % "".join(rows)
    layout_css = fill_tpl("""
.layers{position:absolute;left:@@MX@@px;right:@@MX@@px;top:@@TOP@@px;bottom:@@BOT@@px;z-index:2;display:flex;flex-direction:column;gap:@@GAP@@px}
.layer{flex:1;min-height:0;min-width:0;position:relative;overflow:hidden;display:flex;align-items:center;gap:18px;padding:8px 20px 8px 18px;border-radius:16px;
  background:var(--bg);border:1.5px solid var(--bd);border-left:7px solid var(--c)}
.layers .layer:nth-child(even){margin-left:@@IND@@px}
.layers .layer:nth-child(odd){margin-right:@@IND@@px}
.layer .lic{flex:none;width:@@LIC@@px;height:@@LIC@@px;border-radius:14px;display:flex;align-items:center;justify-content:center;color:#fff;background:linear-gradient(135deg,var(--c),var(--l));box-shadow:0 8px 16px -8px var(--sh)}
.layer .lic svg{width:56%;height:56%;display:block}
.layer .lt{flex:none;max-width:44%;font-size:@@LT@@px;font-weight:800;color:var(--sk-ink,#16253F);line-height:1.25;white-space:nowrap;overflow:hidden;text-align:left}
.layer .ld{flex:1;min-width:0;font-size:@@LD@@px;color:var(--sk-muted,#7D8CA1);line-height:1.35;text-align:left;overflow:hidden}
.layer .lno{flex:none;font:800 13px/1 ui-monospace,Menlo,monospace;color:var(--sk-sub,#5D6F87);opacity:.75;letter-spacing:.06em}
""", MX=mx, TOP=top, BOT=bot, GAP=gap, IND=round(W * 0.022), LIC=round(H * (0.075 if n <= 4 else 0.062)), LT=lt, LD=ld)
    pills_html, layout_css = _pills_block(spec, layout_css)
    return head, body, pills_html, layout_css, "[]"


# ---- 主题泳道（columns）：列头着色 + 列内条目卡
def build_columns(spec):
    W, H = spec["size"]
    cards = spec["cards"]
    palette = _spec_palette(spec)
    n = len(cards)
    head = _head_block(spec)
    mx = round(W * 0.036)
    top, bot = _body_top_bot(spec)
    gap = 22 if n <= 4 else 16
    cols = []
    for i, c in enumerate(cards):
        st = pick_color(c, i, palette)
        items = _split_items(c)
        minis = "".join('<div class="mini fit" data-minfs="10">%s</div>' % esc(x) for x in items[:6])
        if not minis:
            minis = '<div class="mini fit" data-minfs="10">%s</div>' % esc(c.get("title", ""))
        cols.append(
            '<div class="col" style="%s">'
            '<div class="colh" data-box data-tag="colh%d" id="c%d"><span class="cic">%s</span>'
            '<span class="ct fit" data-minfs="12">%s</span></div>'
            '<div class="colb" data-box data-tag="col%d">%s</div></div>' % (
                css_vars(st), i + 1, i, icon_svg(c.get("icon", "")), esc(c.get("title", "")), i + 1, minis))
    body = '<div class="cols" style="--n:%d">%s</div>' % (n, "".join(cols))
    layout_css = fill_tpl("""
.cols{position:absolute;left:@@MX@@px;right:@@MX@@px;top:@@TOP@@px;bottom:@@BOT@@px;z-index:2;display:grid;grid-template-columns:repeat(@@N@@,1fr);gap:@@GAP@@px}
.col{min-width:0;min-height:0;display:flex;flex-direction:column;overflow:hidden;border-radius:16px;background:var(--bg);border:1.5px solid var(--bd);box-shadow:0 10px 22px -16px var(--sh)}
.colh{flex:none;display:flex;align-items:center;gap:10px;padding:11px 12px;background:linear-gradient(135deg,var(--c) 0%,var(--l) 100%)}
.colh .cic{flex:none;width:36px;height:36px;border-radius:10px;background:rgba(255,255,255,.24);color:#fff;display:flex;align-items:center;justify-content:center}
.colh .cic svg{width:60%;height:60%;display:block}
.poster .colh .ct{flex:1;min-width:0;color:#fff;font-size:@@CT@@px;font-weight:800;line-height:1.22;text-align:left;text-wrap:balance}
.colb{flex:1;min-height:0;display:flex;flex-direction:column;gap:8px;padding:10px 10px;overflow:hidden}
.mini{flex:1;min-height:0;display:flex;align-items:center;padding:7px 10px;border-radius:10px;background:var(--sk-mini,#fff);border:1.3px solid var(--bd);
  font-size:@@MD@@px;line-height:1.3;font-weight:700;color:var(--sk-ink,#16253F);text-align:left;overflow:hidden;text-wrap:balance}
""", MX=mx, TOP=top, BOT=bot, N=n, GAP=gap, CT=20 if n <= 5 else 18, MD=15 if n <= 5 else 13.5)
    pills_html, layout_css = _pills_block(spec, layout_css)
    return head, body, pills_html, layout_css, "[]"


# ---- 条款清单（checklist）：勾选行（1–2 列）
def build_checklist(spec):
    W, H = spec["size"]
    cards = spec["cards"]
    palette = _spec_palette(spec)
    n = len(cards)
    head = _head_block(spec)
    mx = round(W * 0.042)
    top, bot = _body_top_bot(spec)
    gc = 2 if n >= 4 else 1
    gr = (n + gc - 1) // gc
    rows = []
    for i, c in enumerate(cards):
        st = pick_color(c, i, palette)
        rows.append(
            '<div class="chk" data-box data-tag="chk%d" style="%s">'
            '<div class="chkbox">%s</div>'
            '<div class="chkt"><div class="chkttl fit" data-minfs="12">%s</div>%s</div>'
            '</div>' % (
                i + 1, css_vars(st), icon_svg("check"), esc(c.get("title", "")),
                ('<div class="chkd fit" data-minfs="9">%s</div>' % esc(c["desc"])) if c.get("desc") else ""))
    body = '<div class="checks">%s</div>' % "".join(rows)
    span_css = ""
    if gc == 2 and n % 2 == 1 and n >= 3:
        span_css = "\n.checks .chk:last-child{grid-column:1 / -1}"
    layout_css = fill_tpl("""
.checks{position:absolute;left:@@MX@@px;right:@@MX@@px;top:@@TOP@@px;bottom:@@BOT@@px;z-index:2;display:grid;grid-template-columns:repeat(@@GC@@,1fr);grid-template-rows:repeat(@@GR@@,1fr);gap:14px 18px}
.chk{min-width:0;min-height:0;overflow:hidden;display:flex;align-items:center;gap:12px;padding:11px 16px 11px 14px;border-radius:12px;
  background:var(--sk-mini,#fff);border:1.4px solid var(--bd);border-left:6px solid var(--c);box-shadow:0 8px 16px -14px var(--sh)}
.chkbox{flex:none;width:32px;height:32px;border-radius:99px;background:var(--c);color:#fff;display:flex;align-items:center;justify-content:center;box-shadow:0 6px 12px -8px var(--sh)}
.chkbox svg{width:64%;height:64%;display:block}
.chkt{flex:1;min-width:0;display:flex;flex-direction:column;gap:3px}
.chkttl{font-size:@@TT@@px;font-weight:800;color:var(--sk-ink,#16253F);line-height:1.26;text-align:left;text-wrap:balance}
.chkd{font-size:@@DD@@px;color:var(--sk-muted,#7D8CA1);line-height:1.34;text-align:left;overflow:hidden}
""", MX=mx, TOP=top, BOT=bot, GC=gc, GR=gr, TT=22 if gc == 2 else 24, DD=14.5 if gc == 2 else 15.5) + span_css
    pills_html, layout_css = _pills_block(spec, layout_css)
    return head, body, pills_html, layout_css, "[]"


# ---- 风险警示（alert）：2 列警示卡（顶部色条 + 斜纹角标）
def build_alert(spec):
    W, H = spec["size"]
    cards = spec["cards"]
    palette = _spec_palette(spec)
    n = len(cards)
    head = _head_block(spec)
    mx = round(W * 0.036)
    top, bot = _body_top_bot(spec)
    gc = 2 if n >= 2 else 1
    gr = (n + gc - 1) // gc
    items = []
    for i, c in enumerate(cards):
        st = pick_color(c, i, palette)
        items.append(
            '<div class="alert" data-box data-tag="alert%d" style="%s">'
            '<div class="aic">%s</div>'
            '<div class="att"><div class="attl fit" data-minfs="12">%s</div>%s</div>'
            '</div>' % (
                i + 1, css_vars(st), icon_svg(c.get("icon") or "shield"), esc(c.get("title", "")),
                ('<div class="atd fit" data-minfs="9">%s</div>' % esc(c["desc"])) if c.get("desc") else ""))
    body = '<div class="alerts">%s</div>' % "".join(items)
    span_css = ""
    if gc == 2 and n % 2 == 1 and n >= 3:
        span_css = "\n.alerts .alert:last-child{grid-column:1 / -1}"
    layout_css = fill_tpl("""
.alerts{position:absolute;left:@@MX@@px;right:@@MX@@px;top:@@TOP@@px;bottom:@@BOT@@px;z-index:2;display:grid;grid-template-columns:repeat(@@GC@@,1fr);grid-template-rows:repeat(@@GR@@,1fr);gap:16px 18px}
.alert{position:relative;min-width:0;min-height:0;overflow:hidden;border-radius:14px;padding:14px 18px 12px;display:flex;align-items:center;gap:13px;text-align:left;
  background:var(--bg);border:1.4px solid var(--bd)}
.alert::before{content:"";position:absolute;left:0;top:0;right:0;height:5px;background:linear-gradient(90deg,var(--c),var(--l))}
.alert::after{content:"";position:absolute;right:6px;bottom:6px;width:56px;height:56px;opacity:.14;pointer-events:none;
  background:repeating-linear-gradient(45deg,var(--c) 0 7px,transparent 7px 14px);border-radius:10px}
.alert .aic{flex:none;width:48px;height:48px;border-radius:12px;background:linear-gradient(135deg,var(--c),var(--l));color:#fff;display:flex;align-items:center;justify-content:center;box-shadow:0 8px 16px -8px var(--sh)}
.alert .aic svg{width:58%;height:58%;display:block}
.alert .att{flex:1;min-width:0;display:flex;flex-direction:column;gap:4px}
.alert .attl{font-size:@@TT@@px;font-weight:800;color:var(--sk-ink,#F4F8FF);line-height:1.25;text-wrap:balance}
.alert .atd{font-size:@@DD@@px;color:var(--sk-muted,#A9C0E4);line-height:1.36}
""", MX=mx, TOP=top, BOT=bot, GC=gc, GR=gr, TT=21 if gr >= 3 else 22, DD=14.5 if gr >= 3 else 15) + span_css
    pills_html, layout_css = _pills_block(spec, layout_css)
    return head, body, pills_html, layout_css, "[]"


# ---- 中心辐射（hub）：左卡 → 中心核心 → 右卡
def build_hub(spec):
    W, H = spec["size"]
    cards = spec["cards"]
    palette = _spec_palette(spec)
    n = len(cards)
    head = _head_block(spec)
    mx = round(W * 0.036)
    top, bot = _body_top_bot(spec, 0.265)
    hub = cards[0] if cards else {"title": spec.get("title", "")}
    rest = cards[1:]
    k = (len(rest) + 1) // 2
    left, right = rest[:k], rest[k:]
    hub_st = pick_color(hub, 0, palette)

    def side_html(items, offset, side):
        out = []
        for j, c in enumerate(items):
            idx = offset + j
            st = pick_color(c, idx, palette)
            out.append(
                '<div class="hcard" data-box data-tag="%s%d" id="%s%d" style="%s">'
                '<div class="hic">%s</div>'
                '<div class="ht"><div class="httl fit" data-minfs="11">%s</div>%s</div>'
                '</div>' % (
                    side, j, side, j, css_vars(st), icon_svg(c.get("icon", "")), esc(c.get("title", "")),
                    ('<div class="htd fit" data-minfs="8">%s</div>' % esc(c["desc"])) if c.get("desc") else ""))
        return "".join(out)

    left_html = side_html(left, 1, "l")
    right_html = side_html(right, 1 + len(left), "r")
    hub_html = (
        '<div class="hubcore" data-box data-tag="hub" id="hub" style="%s">'
        '<div class="ic">%s</div>'
        '<div class="httl fit" data-minfs="13">%s</div>%s'
        '</div>' % (
            css_vars(hub_st), icon_svg(hub.get("icon") or "target"), esc(hub.get("title", "")),
            ('<div class="htd fit" data-minfs="9">%s</div>' % esc(hub["desc"])) if hub.get("desc") else ""))
    body = ('<div class="hub"><div class="hubside left">%s</div><div class="hubmid">%s</div>'
            '<div class="hubside right">%s</div></div>' % (left_html, hub_html, right_html))
    links = [["l%d" % j, "hub", "h"] for j in range(len(left))] + \
            [["hub", "r%d" % j, "h"] for j in range(len(right))]
    layout_css = fill_tpl("""
.hub{position:absolute;left:@@MX@@px;right:@@MX@@px;top:@@TOP@@px;bottom:@@BOT@@px;z-index:2;display:grid;grid-template-columns:1fr 1.12fr 1fr;gap:24px;align-items:center}
.hubside{min-width:0;min-height:0;display:flex;flex-direction:column;gap:@@GAP@@px;justify-content:center}
.hubmid{min-width:0;min-height:0;display:flex;align-items:center;justify-content:center}
.hcard{flex:none;min-width:0;max-height:38%;overflow:hidden;display:flex;align-items:center;gap:10px;padding:13px 14px;border-radius:12px;
  background:var(--sk-mini,#fff);border:1.4px solid var(--bd);border-left:5px solid var(--c);box-shadow:0 8px 16px -12px var(--sh)}
.hcard .hic{flex:none;width:@@HIC@@px;height:@@HIC@@px;border-radius:10px;background:linear-gradient(135deg,var(--c),var(--l));color:#fff;display:flex;align-items:center;justify-content:center}
.hcard .hic svg{width:58%;height:58%;display:block}
.hcard .ht{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.hcard .httl{font-size:@@HT@@px;font-weight:800;color:var(--sk-ink,#16253F);line-height:1.22;text-align:left;text-wrap:balance}
.hcard .htd{font-size:@@HD@@px;color:var(--sk-muted,#7D8CA1);line-height:1.3;text-align:left;overflow:hidden}
.hubcore{width:100%;height:auto;max-height:86%;min-height:0;overflow:hidden;border-radius:22px;padding:22px 18px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;text-align:center;
  background:var(--bg);border:2px solid var(--bd);box-shadow:0 16px 34px -18px var(--sh)}
.hubcore .ic{width:@@CIC@@px;height:@@CIC@@px;margin:0}
.hubcore .httl{font-size:@@CT@@px;font-weight:800;color:var(--sk-ink,#16253F);line-height:1.24;letter-spacing:.01em}
.hubcore .htd{font-size:@@CD@@px;color:var(--sk-muted,#7D8CA1);line-height:1.38}
""", MX=mx, TOP=top, BOT=bot, GAP=12 if len(rest) <= 4 else 8,
       HIC=round(min(W, H) * 0.042), HT=18 if n <= 5 else 16, HD=13 if n <= 5 else 12, CIC=round(min(W, H) * 0.075), CT=25 if n <= 5 else 22, CD=14.5)
    pills_html, layout_css = _pills_block(spec, layout_css)
    return head, body, pills_html, layout_css, json.dumps(links)


LAYOUT_BUILDERS = {
    "steps": build_steps, "layers": build_layers, "columns": build_columns,
    "checklist": build_checklist, "alert": build_alert, "hub": build_hub,
}


def fit_layout(layout, n_cards):
    """版式与卡片数的适配兜底：不满足最少/最多卡片数时回退 row/grid。"""
    n = int(n_cards or 0)
    lay = str(layout or "row")
    if lay == "grid":
        return "grid"
    if lay in ("row", "ga-chengdu", "ga_chengdu"):
        return "row" if n <= 7 else "grid"
    if lay == "steps" or lay == "columns":
        return lay if 2 <= n <= 6 else ("row" if n <= 7 else "grid")
    if lay == "layers":
        return lay if 2 <= n <= 7 else ("row" if n <= 7 else "grid")
    if lay in ("alert", "checklist"):
        return lay if n >= 2 else "row"
    if lay == "hub":
        return lay if 3 <= n <= 7 else ("row" if n <= 7 else "grid")
    return "row" if n <= 7 else "grid"


def build_layout(spec):
    """按 spec['layout'] 分派版式构建器。"""
    lay = spec.get("layout") or "row"
    if lay in ("row", "grid"):
        return build_ga_chengdu(spec)
    fn = LAYOUT_BUILDERS.get(lay)
    if not fn:
        return build_ga_chengdu(spec)
    return fn(spec)


# ------------------------------------------------------------------ Chrome 无头渲染
def find_chrome():
    """返回可用的 Chrome/Chromium 路径（复用 diagram_render.which_chrome，支持 CHROME_BIN）。"""
    return dr.which_chrome()


FIT_READY_JS = "document.documentElement.getAttribute('data-fit-done') === '1'"


def capture_poster_html(chrome, html_path, W, H, png_path, scale=2, timeout=45):
    """一次浏览器会话完成排字脚本等待、截图与 DOM 读取；Playwright 失败可回落 CLI。"""
    return bs.capture_html(
        html_path, png_path, W, H, scale=scale, timeout=timeout, chrome_hint=chrome,
        block_network=True, with_dom=True, wait_js=FIT_READY_JS, allow_cli_fallback=True)


def probe_render(timeout=30):
    """真实渲染一张最小测试图验证浏览器可用（doctor 与诊断用，不做模型联网）。"""
    c = find_chrome()
    if not c:
        return {"available": False, "chrome": "", "probed": True, "error": "chrome_binary_missing"}
    tiny = ("<!doctype html><html data-fit-done=\"0\" data-overflow=\"\"><body style=\"margin:0;"
            "background:#fff;color:#222;font-size:20px\">排字探针<div id=\"ok\">ok</div><script>"
            "document.documentElement.setAttribute('data-fit-done','1');</script></body></html>")
    try:
        with tempfile.TemporaryDirectory(prefix="poster-probe-") as td:
            hp = os.path.join(td, "probe.html")
            pp = os.path.join(td, "probe.png")
            pathlib.Path(hp).write_text(tiny, encoding="utf-8")
            info = capture_poster_html(c, hp, 320, 200, pp, scale=1, timeout=timeout)
            blank, detail = bs.is_blank_image(pp)
            if blank:
                return {"available": False, "chrome": c, "probed": True,
                        "driver": info.get("driver"), "error": "blank_probe_image: %s" % detail}
            return {"available": True, "chrome": c, "probed": True,
                    "driver": info.get("driver"), "png_px": list(png_size(pp))}
    except Exception as e:
        return {"available": False, "chrome": c, "probed": True, "error": str(e)[:400]}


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
    """调本机离线模型（local_image_backend.generate）只生成一张无文字底图；失败返回 None（调用方回退 CSS 背景）。
    底图 prompt 跟随命中风格包（skin.bg_prompt）；内置/无契约皮肤用旧 GA成都文案。"""
    import local_image_backend as local_ai
    theme = spec.get("theme") or "light"
    sk = spec.get("skin") if isinstance(spec.get("skin"), dict) else {}
    prompt = sk.get("bg_prompt") or DEFAULT_BG_PROMPT.get(theme, DEFAULT_BG_PROMPT["light"])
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


# ------------------------------------------------------------------ 组装 HTML（按皮肤 + 版式渲染）
def build_html(spec, bg_ctx):
    W, H = spec["size"]
    theme = spec.get("theme", "light")
    skin = spec.get("skin") if isinstance(spec.get("skin"), dict) else normalize_skin(None, theme, spec.get("layout"))
    accent = spec.get("accent") or skin.get("accent") or ("#FF6A1F" if theme == "light" else "#FFD166")
    head, body, pills_html, layout_css, links = build_layout(spec)
    ttl_font = spec.get("title_font", skin.get("title_font") or "serif")
    base_pad = fill_tpl(CSS_BASE, W=W, H=H, T1=round(H * 0.062), TW=round(W * 0.885), TS=64,
                        SG=round(H * 0.018), SS=round(W * 0.0175),
                        MX=round(W * 0.036), ROWTOP=round(H * 0.30), ROWBOT=round(H * 0.135),
                        N=len(spec["cards"]), GAP=34, IC=90, CT=22, CD=14.5, GC=3, GR=1, GG=14, GIC=54,
                        BODYTOP=0, BODYH=100, FG=10, CW=100, FIC=46, FCT=19, FCD=14, CX=0, COREW=100,
                        CORETOP=0, COREH=100, CIC=60, CKT=24, CCL=14, PB=round(H * 0.032), PG=20,
                        PH=48, PF=round(W * 0.0172), PMAX=300)
    sk_css = skin_css(skin)
    decor = ""
    if bg_ctx.get("kind") == "img":
        op = bg_ctx.get("opacity", 0.9)
        blur = bg_ctx.get("blur", 0)
        decor = ('<div class="bgimg" style="background-image:url(\'%s\');opacity:%s;%s"></div><div class="veil"></div>'
                 % (bg_ctx["src"], op, ("filter:blur(%spx);" % blur) if blur else ""))
    else:
        decor = decor_svg(W, H, theme, skin)
    if (skin or {}).get("builtin"):
        arrow_color = "#4C7CBE" if theme == "light" else "#6FD1FF"
    else:
        arrow_color = skin.get("arrow") or skin.get("sub") or "#6E9BD4"
    p_cls = ["poster"]
    if theme == "dark":
        p_cls.append("dark")
    if not (skin or {}).get("builtin"):
        p_cls.append("skin")
    p_cls.append("ttl-sans" if ttl_font == "sans" else "ttl-serif")
    p_style = skin_inline_vars(skin)
    return """<!doctype html>
<html lang="zh-CN" data-fit-done="0" data-overflow="">
<head>
<meta charset="utf-8">
<title>%(title)s</title>
<style>
%(base_css)s
%(layout_css)s
%(skin_css)s
:root{--accent:%(accent)s}
</style>
</head>
<body>
<div class="%(p_cls)s" style="%(p_style)s">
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
        "title": esc(spec["title"]), "base_css": base_pad, "layout_css": layout_css, "skin_css": sk_css,
        "accent": accent, "p_cls": " ".join(p_cls), "p_style": p_style,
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


def overview_to_spec(overview, width=1200, height=900, theme=None, pills=None, poster=None, layout=None):
    """把专题总览 overview {title, subtitle, sections:[{label, items}]} 转成排字合成 spec。
    poster=风格包 poster 契约（皮肤），layout=版式（缺省取皮肤 layout；不满足卡片数时自动兜底）。"""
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
    eff_layout_arg = layout
    if not eff_layout_arg and isinstance(poster, dict):
        if str(poster.get("layout_policy") or "") == "signal":
            ov_text = " ".join([title, str(overview.get("subtitle") or "")] +
                               ["%s %s" % (c.get("title", ""), c.get("desc", "")) for c in cards])
            eff_layout_arg = signal_layout_from_text(ov_text, default=poster.get("layout") or "row")
        if not eff_layout_arg:
            eff_layout_arg = poster.get("layout")
    skin = normalize_skin(poster if isinstance(poster, dict) and poster else None, theme, eff_layout_arg)
    eff_layout = fit_layout(layout or skin.get("layout"), len(cards))
    skin["layout"] = eff_layout
    return {
        "template": skin.get("template") or "ga-chengdu",
        "size": [int(width), int(height)],
        "theme": "dark" if skin.get("theme") == "dark" else "light",
        "title": title,
        "title_hl": [],
        "title_font": skin.get("title_font") or "serif",
        "accent": skin.get("accent"),
        "subtitle": ANKI_SUBTITLE if multi else "",
        "cards": cards,
        "pills": list(pills) if pills is not None else (list(ANKI_PILLS) if multi else []),
        "skin": skin,
        "layout": eff_layout,
    }


def render_topic_poster(overview, out_png, width=1200, height=900, theme=None, bg="css",
                        bg_seed=None, bg_timeout=None, bg_regen=False, scale=2, pills=None, log_fn=None,
                        poster=None, layout=None):
    """排字合成渲染专题总结图：返回 {ok, provider, template, theme, layout, png, html, png_px, render_s, background, overflow, warnings, spec}。
    poster=风格包 poster 契约（皮肤/装饰/底图 prompt）；layout=版式（缺省随皮肤默认或 signal 选出的版式）。"""
    say = log_fn or (lambda *a: None)
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("chrome_unavailable: 未找到 Chrome/Chromium（可用 CHROME_BIN 指定）；排字合成需要无头浏览器截图")
    out_png = os.path.abspath(out_png)
    out_dir = os.path.dirname(out_png)
    os.makedirs(out_dir, exist_ok=True)
    spec = overview_to_spec(overview, width, height, theme, pills=pills, poster=poster, layout=layout)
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
    info = capture_poster_html(chrome, html_path, W, H, out_png, scale=scale)
    render_s = round(time.time() - t0, 2)
    dom = info.get("dom") or ""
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
        "layout": spec["layout"], "driver": info.get("driver") or "",
        "png": out_png, "html": html_path, "png_px": [pw, ph], "render_s": render_s,
        "background": bg_ctx.get("src") if bg_ctx.get("kind") == "img" else "css-vector",
        "overflow": overflow, "warnings": warnings, "spec": spec,
    }


def chrome_available():
    return find_chrome()


def _cli(argv=None):
    p = argparse.ArgumentParser(prog="topic_poster.py", description="Anki 专题总结图排字合成（HTML/CSS 排字 + Chrome 无头截图）")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("doctor", help="检查本机是否可用（默认实渲小图探针，--binary-only 只查浏览器路径）")
    d.add_argument("--binary-only", action="store_true", help="只检查 Chrome/Chromium 路径存在，不启动浏览器")
    r = sub.add_parser("render", help="按 overview JSON 渲染专题总结图")
    r.add_argument("--overview", required=True, help="专题总览 JSON（含 title/sections）")
    r.add_argument("--out", required=True, help="输出 PNG 路径")
    r.add_argument("--width", type=int, default=1200)
    r.add_argument("--height", type=int, default=900)
    r.add_argument("--theme", choices=["light", "dark"], default=None,
                   help="不传跟随 --style 风格包的深浅；显式 light/dark 覆盖")
    r.add_argument("--style", default=None, help="内置风格包名（cankao/gov/tech/humanities/safety/minimal/paper），读取其 poster 契约")
    r.add_argument("--layout", default=None, help="版式：row/grid/steps/layers/columns/checklist/alert/hub（不传取皮肤默认）")
    r.add_argument("--bg", choices=["css", "ai"], default="css")
    r.add_argument("--scale", type=int, default=2)
    r.add_argument("--seed", type=int, default=None)
    r.add_argument("--timeout", type=int, default=None)
    args = p.parse_args(argv)
    if args.cmd == "doctor":
        if args.binary_only:
            c = find_chrome()
            res = {"available": bool(c), "chrome": c or "", "probed": False}
        else:
            res = probe_render()
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("available") else 2
    poster = None
    if getattr(args, "style", None):
        sp = os.path.join(HERE, "..", "references", "illustration-styles", args.style, "style.json")
        try:
            with open(sp, encoding="utf-8") as f:
                poster = (json.load(f) or {}).get("poster")
        except (OSError, ValueError) as e:
            log("错误：读取风格包 %s 失败：%s" % (args.style, e))
            print(json.dumps({"ok": False, "error": "style_unreadable"}, ensure_ascii=False))
            return 1
    try:
        with open(args.overview, encoding="utf-8") as f:
            overview = json.load(f)
        res = render_topic_poster(overview, args.out, width=args.width, height=args.height, theme=args.theme,
                                  bg=args.bg, bg_seed=args.seed, bg_timeout=args.timeout, scale=args.scale,
                                  log_fn=log, poster=poster, layout=getattr(args, "layout", None))
    except Exception as e:
        log("错误：%s" % e)
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 1
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    sys.exit(_cli())
