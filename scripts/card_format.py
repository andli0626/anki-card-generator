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
import re

import code_highlight

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLES_DIR = os.path.join(SKILL_DIR, "styles")
CONFIG_PATH = os.path.join(SKILL_DIR, "config.json")
ALIGN_CSS_PATH = os.path.join(STYLES_DIR, "_align.css")
CODE_CSS_PATH = os.path.join(STYLES_DIR, "_code.css")
ALIGN_MARKER = "全局共享排版规范"
# 共享规范文件的第一行注释，用来定位「模型 CSS 里哪一段是共享规范」
ALIGN_BANNER = "/* 全局共享排版规范"
# 代码呈现叠加层 banner：独立于各样式 style.css（paper 由 AnkiHub 同步，不能手改），
# 出包/预览时追加在所有样式规则之后，可幂等替换升级。
CODE_CSS_BANNER = "/* ===== 代码呈现层（styles/_code.css）"
# 自包含样式的首行标记：paper-sheet 自带整套排版/手机端规则，不再追加 _align.css
# （_align.css 的 `.card > *{margin-left:0!important}` 会把 .sheet 白卡拉偏，.enum-mark 蓝色也会盖掉棕色）
SELF_CONTAINED_MARKER = "/* paper-sheet"


def is_self_contained(css):
    """该 CSS 是否为自包含样式（paper-sheet），无需/不能追加共享排版规范。"""
    return SELF_CONTAINED_MARKER in (css or "")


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


ILLUSTRATION_DEFAULTS = {
    "ai_policy": "topic-only",     # topic-only｜off｜allow
    "ai_max_per_topic": 1,         # 每专题允许的 AI 图张数（只算专题总结图）
    "topic_provider": "auto",      # auto｜drawio｜pillow｜ai（AI 仅用于专题总结图）
    "card_provider": "local",      # 单卡配图只允许本地/原文图
}


def illustration_policy():
    """配图 AI 策略（config.json 的 illustration 段）；缺省：AI 只给专题总结图，每专题最多 1 张。"""
    pol = dict(ILLUSTRATION_DEFAULTS)
    cfg = skill_config().get("illustration")
    if not isinstance(cfg, dict):
        return pol
    if cfg.get("ai_policy") in ("topic-only", "off", "allow"):
        pol["ai_policy"] = cfg["ai_policy"]
    try:
        pol["ai_max_per_topic"] = max(0, int(cfg.get("ai_max_per_topic", pol["ai_max_per_topic"])))
    except (TypeError, ValueError):
        pass
    if cfg.get("topic_provider") in ("auto", "drawio", "pillow", "ai"):
        pol["topic_provider"] = cfg["topic_provider"]
    if cfg.get("card_provider") in ("local", "allow-ai"):
        pol["card_provider"] = cfg["card_provider"]
    return pol


# 中文圈号 / 带括号数字 / 阿拉伯数字加点 / 全角数字
ENUMS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳⑴⑵⑶⑷⑸⑹⑺⑻⑼⑽"
ENUM_RE = re.compile(
    r"([%s]|(?<![\w.．])\d{1,2}\s*(?:[.．](?!\d)|、)|（\d{1,2}）|\(\d{1,2}\))" % ENUMS
)
# 已结构化的答案不再重排
STRUCTURED_RE = re.compile(r"(?is)<(li|ul|ol|p|div|table|pre|h[1-6])\b")
TAG_RE = re.compile(r"(?s)<[^>]+>")
TAIL_MIN = 6


def align_css():
    """读共享排版 CSS；文件不存在时返回空串（不阻断出包）。"""
    if not os.path.isfile(ALIGN_CSS_PATH):
        return ""
    with open(ALIGN_CSS_PATH, encoding="utf-8") as f:
        return f.read()


def split_align(css):
    """把一段 CSS 拆成 (样式自身部分, 共享规范部分)。

    共享规范永远是追加在末尾的一整段（以 ALIGN_BANNER 开头），
    所以从 banner 处截断即可；没带规范时第二项为空串。
    """
    css = css or ""
    i = css.find(ALIGN_BANNER)
    if i < 0:
        return css, ""
    return css[:i], css[i:]


def rebase_align(css):
    """把 CSS 里的共享规范整段替换成当前 styles/_align.css。

    旧实现是「有标记就跳过」，导致 `_align.css` 升级（新增手机端代码块规则等）
    之后，已经拼过旧规范的样式永远拿不到新规则。这里改成幂等替换：
    规范段每次都取当前文件内容，样式自身部分原样保留。
    """
    if is_self_contained(css):
        return css
    extra = align_css()
    base, _old = split_align(css)
    if not extra:
        return css or ""
    return base.rstrip() + "\n\n" + extra


def with_align_css(css):
    """把共享规范拼到样式 CSS 末尾（版本化幂等：旧规范会被新规范替换）。"""
    return rebase_align(css)


_CODE_THEME_RE = re.compile(r"/\* @theme:(\w+) \*/\n(.*?)\n/\* @end:\1 \*/", re.S)
_CODE_NIGHT_MARKER = "/* ---------- 深色/夜间主题 ---------- */"


def code_css(theme=None):
    """读代码呈现叠加层；文件不存在时返回空串（不阻断出包）。

    深色主题（code/dark）的 token 变量以 `@theme:<key>` 注释块内嵌在 `_code.css` 里，
    由本函数按主题挑选并移到 `.nightMode` 规则之前（不手改受保护的 styles/code|dark/style.css）。
    """
    if not os.path.isfile(CODE_CSS_PATH):
        return ""
    with open(CODE_CSS_PATH, encoding="utf-8") as f:
        raw = f.read()
    blocks = dict(_CODE_THEME_RE.findall(raw))
    base = _CODE_THEME_RE.sub("", raw).rstrip()
    if theme in blocks and _CODE_NIGHT_MARKER in base:
        base = base.replace(_CODE_NIGHT_MARKER, blocks[theme].strip() + "\n\n" + _CODE_NIGHT_MARKER, 1)
    return base + "\n"


def with_code_css(css, theme=None):
    """在完整样式 CSS（样式自身 + 共享规范）末尾追加代码呈现层，幂等替换旧层。

    独立成层的原因：paper 的 style.css 与 AnkiHub 同步（PAPER_SHA 校验），
    代码样式增强不能写进 style.css，否则会被同步覆盖/判为不一致。
    theme 不传时按样式 CSS 里的 `--code-bg` 标记自动识别 code/dark 主题。
    """
    css = css or ""
    i = css.find(CODE_CSS_BANNER)
    base = css[:i] if i >= 0 else css
    if theme is None:
        if "--code-bg: #161b22" in base:
            theme = "code"
        elif "--code-bg: #14171b" in base:
            theme = "dark"
    extra = code_css(theme)
    if not extra:
        return base.rstrip()
    return base.rstrip() + "\n\n" + extra.rstrip() + "\n"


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
    # 在原文上切分。跳过属性、代码及嵌套标签，禁止切断内联 HTML。
    plain = text
    marks, depth, start = [], 0, 0
    for tag in re.finditer(r"</?[A-Za-z][^>]*>|$", text):
        if depth == 0:
            marks.extend(ENUM_RE.finditer(text, start, tag.start()))
        if tag.group().startswith("</"):
            depth = max(0, depth - 1)
        elif tag.group() and not re.match(r"<(?:img|br|hr|input|wbr)\b|.*?/>$", tag.group(), re.I):
            depth += 1
        start = tag.end()
    if len(marks) < 2:
        return text

    lead = plain[:marks[0].start()].strip()
    items = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(plain)
        items.append(plain[m.start():end].strip())

    tail = ""
    last = items[-1]
    dot = last.find("。") if "<" not in last else -1
    if dot >= 0 and len(last[dot + 1:].strip()) >= TAIL_MIN:
        tail = last[dot + 1:].strip()
        items[-1] = last[:dot + 1]

    cleaned = []
    for seg in items:
        m = ENUM_RE.match(seg)
        mark = m.group(1) if m else ""
        body = seg[m.end():] if m else seg
        body = re.sub(r"(?i)(?:<br\s*/?>\s*)+$", "", body)
        body = re.sub(r"[；;，,、\s]+$", "", body.strip())
        body = body.rstrip("。") if body.endswith("。") else body
        cleaned.append((mark, body))

    out = []
    if lead:
        out.append('<div class="enum-lead">%s</div>' % lead)
    out.append('<div class="enum-list">')
    for mark, body in cleaned:
        out.append('<div class="enum-item"><span class="enum-mark">%s</span><span class="enum-body">%s</span></div>'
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


# ---------------------------------------------------------------- 代码示例卡

CODE_HINT = "长行可左右滑动"
CODE_SKIP_RE = re.compile(r"^\s*(?:⋮|\.\.\.|…)\s*(\d+)?\s*$")
CODE_REF_RE = re.compile(
    r"^(?P<path>.*?):(?P<start>\d+)(?:\s*[-–~]\s*(?P<end>\d+))?\s*$")


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def code_ref_parts(ref):
    """`path:12-30` → (path, 12, 30)；解析失败返回 (ref, 0, 0)。"""
    m = CODE_REF_RE.match((ref or "").strip())
    if not m:
        return (ref or "").strip(), 0, 0
    return m.group("path"), int(m.group("start")), int(m.group("end") or 0)


def _code_note_items(card):
    """规范化 code_notes：返回 [(line_or_None, text), ...]，跳过空文本。"""
    notes = card.get("code_notes") or []
    if not isinstance(notes, (list, tuple)):
        return []
    items = []
    for n in notes:
        if isinstance(n, dict):
            line = n.get("line") or n.get("ln")
            text = n.get("text") or n.get("note") or ""
        else:
            line, text = None, n
        if not str(text).strip():
            continue
        try:
            line = int(str(line).strip()) if line not in (None, "") else None
        except (TypeError, ValueError):
            line = None
        items.append((line, str(text)))
    return items


def _note_line_map(card):
    """行号 → 注释序号（1-based，多处注释同一行取第一处）。"""
    m = {}
    for idx, (line, _text) in enumerate(_code_note_items(card), 1):
        if line and line not in m:
            m[line] = idx
    return m


def render_code_block(card):
    """把 `code` 字段渲染成手机可读的代码块（语法高亮 + 行号 + 横向滑动 + 重点行标记）。

    - 行号起点取 `code_ref` 的起始行；`⋮` / `...` / `⋮3` 这类省略行不加行号并顺延行号；
    - `code_notes` 里带 line 的条目会在对应代码行加 `.has-note` 与 `data-n="序号"`，
      行号槽用 CSS `::after` 画编号圆标，与背面的 `.codenote-no` 一一对应；
    - 只有最长行超过手机一屏（视觉宽 > 44 列）时才显示「长行可左右滑动」提示。
    """
    code = str(card.get("code") or "")
    if not code.strip():
        return ""
    ref = str(card.get("code_ref") or "").strip()
    path, start, end = code_ref_parts(ref)
    lang = str(card.get("code_lang") or "").strip()
    lines = code.replace("\t", "  ").split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    notes_by_line = _note_line_map(card)
    hl_lines = code_highlight.highlight_lines(lines, lang)
    max_cols = max([code_highlight.display_width(x) for x in lines] or [0])
    ln = start or 1
    out = []
    for i, raw in enumerate(lines):
        s = raw.rstrip()
        m = CODE_SKIP_RE.match(s)
        if m:
            n = int(m.group(1) or 1)
            out.append('<span class="cl code-skip"><span class="ln">⋮</span>'
                       '<span class="lc">省略 %d 行</span></span>' % n)
            ln += n
            continue
        nidx = notes_by_line.get(ln)
        if nidx:
            out.append('<span class="cl has-note" data-n="%d"><span class="ln" data-n="%d">%d</span>'
                       '<span class="lc">%s</span></span>'
                       % (nidx, nidx, ln, hl_lines[i] if s.strip() else " "))
        else:
            out.append('<span class="cl"><span class="ln">%d</span>'
                       '<span class="lc">%s</span></span>'
                       % (ln, hl_lines[i] if s.strip() else " "))
        ln += 1
    bar = []
    if lang:
        bar.append('<span class="cb-lang">%s</span>' % _esc(lang))
    if ref:
        base_name = os.path.basename(path) or path
        rng = ""
        if start and end and end != start:
            rng = "L%d–%d" % (start, end)
        elif start:
            rng = "L%d" % start
        bar.append('<span class="cb-ref" title="%s">'
                   '<span class="cb-file">%s</span>%s</span>'
                   % (_esc(ref), _esc(base_name),
                      ('<span class="cb-range">%s</span>' % rng) if rng else ""))
    if max_cols > 44:
        bar.append('<span class="cb-hint">%s</span>' % CODE_HINT)
    ref_attr = (' data-ref="%s"' % _esc(ref)) if ref else ""
    return ('<div class="codeblock"%s><div class="codebar">%s</div>'
            '<pre class="code"><code>%s</code></pre></div>'
            % (ref_attr, "".join(bar), "".join(out)))


def render_code_notes(card):
    """逐行/逐段注释：`code_notes` 支持 [{"line":6634,"text":"…"}] 或 ["…"]。

    每条带序号圆标 `.codenote-no`（与代码块重点行 `data-n` 对应）+ 行号胶囊 `.codenote-ln`。
    """
    items = _code_note_items(card)
    if not items:
        return ""
    rows = []
    for idx, (line, text) in enumerate(items, 1):
        tag = ('<span class="codenote-ln">L%s</span>' % _esc(line)) if line else ""
        rows.append('<div class="codenote"><span class="codenote-no">%d</span>%s'
                    '<span class="codenote-tx">%s</span></div>'
                    % (idx, tag, _esc(text)))
    return ('<div class="codenotes"><div class="codenotes-h">逐行注释</div>%s</div>'
            % "".join(rows))


def render_code_result(result):
    """`code_result` 的结构化运行结果块（浅绿底、可折行，不横滑）。"""
    if result is None or not str(result).strip():
        return ""
    return ('<div class="coderesult"><div class="coderesult-h">运行结果</div>'
            '<pre class="out">%s</pre></div>' % _esc(str(result)))


def highlight_pre_blocks(text, default_lang=""):
    """字段内 `<pre class="code">` 的离线高亮（幂等），供 card_render 后处理调用。"""
    return code_highlight.highlight_pre_blocks(text, default_lang)


def with_code_block(card, front, back):
    """`type: code` 且带 `code` 字段时：代码块进正面、注释进背面；否则原样返回。"""
    if (card.get("type") or "qa") != "code":
        return front, back
    block = render_code_block(card)
    if not block:
        return front, back
    return front + block, render_code_notes(card) + (back or "")

