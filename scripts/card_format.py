#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""卡片字段的规范化：题型号别名、术语卡、编号答案逐行、共享左对齐 CSS。

出包（build_apkg.py）与预览（build_preview.py）共用这里的逻辑，
保证「预览长什么样，导进 Anki 就长什么样」。

历史数据兼容：
- type=basic  → 当作 qa（字段 front/back）
- type=vocab  → 当作 qa（字段 word/pos/meaning 自动转成 front/back）
- cloze 保持不动

编号答案：`①…；②…；③…` 这类一串到底的文本，会拆成
`<div class="enum-item"><span class="enum-mark">①</span>…</div>`，
每条独占一行；末尾没有编号的总结句落到 `.enum-tail`。
"""

import json
import os
import re

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLES_DIR = os.path.join(SKILL_DIR, "styles")
CONFIG_PATH = os.path.join(SKILL_DIR, "config.json")
ALIGN_CSS_PATH = os.path.join(STYLES_DIR, "_align.css")
ALIGN_MARKER = "全局共享排版规范"


def skill_config():
    """读技能根目录 config.json（本机全局配置）；缺失或损坏时返回空字典。"""
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
        return cfg if isinstance(cfg, dict) else {}
    except Exception:
        return {}


def default_style():
    """本机全局默认显示样式；config.json 未配时回退 paper。"""
    val = (skill_config().get("default_style") or "paper").strip()
    return val if val in ("classic", "paper", "cornell", "code", "dark") else "paper"


# 中文圈号 / 带括号数字 / 阿拉伯数字加点 / 全角数字
ENUMS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳⑴⑵⑶⑷⑸⑹⑺⑻⑼⑽"
ENUM_RE = re.compile(
    r"([%s]|\d{1,2}\s*[.．、]|（\d{1,2}）|\(\d{1,2}\))" % ENUMS
)
# 已结构化的答案不再重排
STRUCTURED_RE = re.compile(r"(?is)<(li|ul|ol|p|div|table|pre|h[1-6])\b")
TAG_RE = re.compile(r"(?s)<[^>]+>")
TAIL_MIN = 6


def align_css():
    """读共享排版 CSS；文件不存在时返回空串（不阻断出包）。"""
    if not os.path.isfile(ALIGN_CSS_PATH):
        return ""
    return open(ALIGN_CSS_PATH, encoding="utf-8").read()


def with_align_css(css):
    """把共享规范拼到样式 CSS 末尾，幂等（重复调用不会叠加）。"""
    extra = align_css()
    if not extra or ALIGN_MARKER in (css or ""):
        return css or ""
    return (css or "").rstrip() + "\n\n" + extra


def normalize_card(card):
    """返回 (标准题型, 规范化后的卡片字典)，不修改入参。"""
    c = dict(card)
    typ = c.get("type") or "qa"
    if typ == "basic":
        typ = "qa"
    elif typ == "vocab":
        typ = "qa"
        word = (c.get("word") or "").strip()
        pos = (c.get("pos") or "").strip()
        meaning = (c.get("meaning") or "").strip()
        if not c.get("front"):
            c["front"] = ("术语「%s」（%s）指的是什么？" % (word, pos)) if word else "术语解释"
        if not c.get("back"):
            head = "<b>%s</b>" % word if word else ""
            if pos:
                head += " <span class='enum-tail'>%s</span>" % pos
            c["back"] = (head + " " + meaning).strip()
    c["type"] = typ
    return typ, c


def normalize_answer(back):
    """把编号挤在一段里的答案拆成「一行一条」。

    - 已经是 HTML 结构化内容（li/ul/p/div…）→ 原样返回
    - 编号少于 2 个 → 原样返回（避免误伤句子里的「1.」）
    - 其余按编号切段，末项里 `。` 之后的总结句拆到 .enum-tail
    """
    if not back:
        return back
    text = str(back)
    if STRUCTURED_RE.search(text):
        return text
    # 纯 <br> 分行的编号已经是一行一条，只补容器样式类
    if re.search(r"(?i)<br\s*/?>", text) and ENUM_RE.search(text):
        return '<div class="enum-list">' + text + "</div>"

    plain = TAG_RE.sub("", text)
    marks = list(ENUM_RE.finditer(plain))
    if len(marks) < 2:
        return text

    lead = plain[:marks[0].start()].strip()
    items = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(plain)
        items.append(plain[m.start():end].strip())

    tail = ""
    last = items[-1]
    dot = last.find("。")
    if dot >= 0 and len(last[dot + 1:].strip()) >= TAIL_MIN:
        tail = last[dot + 1:].strip()
        items[-1] = last[:dot + 1]

    cleaned = []
    for seg in items:
        m = ENUM_RE.match(seg)
        mark = m.group(1) if m else ""
        body = seg[m.end():] if m else seg
        body = re.sub(r"[；;，,、\s]+$", "", body.strip())
        body = body.rstrip("。") if body.endswith("。") else body
        cleaned.append((mark, body))

    out = []
    if lead:
        out.append('<div class="enum-lead">%s</div>' % lead)
    out.append('<div class="enum-list">')
    for mark, body in cleaned:
        out.append('<div class="enum-item"><span class="enum-mark">%s</span>%s</div>'
                   % (mark, body))
    out.append("</div>")
    if tail:
        out.append('<div class="enum-tail">%s</div>' % tail)
    return "".join(out)


def normalize_front(front):
    """问题面：去掉可能被复制进来的居中样式，统一靠左由 CSS 兜底。"""
    if not front:
        return front
    return re.sub(r"(?i)\s*text-align\s*:\s*center\s*;?", "", str(front))
