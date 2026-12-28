#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按需代码截图：把真实源码行区间渲染成自包含 HTML 并截成 PNG，可挂回 cards.json。

为什么单独做：页面截图（page_shots/page_replica）回答「长什么样」，结构图（code_diagram）回答
「谁调谁」，但「一段 20–50 行的真实源码 + 重点行高亮 + 上下文定位」三者都不覆盖。代码截图不是
IDE 截图，而是由源码按行区间渲染（可复核、可校验源码是否已改动），适合需要看上下文/版式/定位的卡。

用法：
  1) 从已有 cards.json 生成候选清单（只读，默认 selected=false，人工勾选后渲染）：
     python3 code_shots.py plan --cards OUT/gen/cards.json --out OUT/plan/code-shots.json

  2) 按清单渲染（校验源码行区间/离线自包含/非空白图，写报告与总览图）：
     python3 code_shots.py render --manifest OUT/plan/code-shots.json \
       --code-root /path/to/repo --out OUT/figs/code \
       [--cards OUT/gen/cards.json] [--attach OUT/gen/cards.json --image-prefix figs/code/]

清单 plan/code-shots.json：
{
  "theme": "paper",
  "shots": [
    {"name": "01-render-entry", "file": "src/router/index.js", "start": 118, "end": 150,
     "focus": [128, 129, 136], "lang": "javascript", "title": "渲染入口 render()",
     "cards": [12], "caption": "代码截图：render() 先做权限校验再整页重绘",
     "reason": "需要展示关键分支前后 30 行上下文"}
  ]
}
也支持简写：{"name":"...", "card": 12, "pad_before": 6, "pad_after": 6} —— 自动取卡片 code_ref 的
文件与行区间，focus 默认取 code_notes 行号（与注释编号一致）。
"""

import argparse
import hashlib
import html
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import browser_shot  # noqa: E402
import card_format  # noqa: E402
import card_quality  # noqa: E402
import code_highlight  # noqa: E402
import page_shots  # noqa: E402

SCHEMA = "code_shots/v1"
CAPTION_PREFIX = "代码截图："
DEFAULT_MAX_COLS = 52
FONT_SIZE = 15
LINE_HEIGHT = 22
HEAD_HEIGHT = 34
PAD_Y = 12
GUTTER_W = 74
CHAR_W = 9.1
PAD_X = 12

LAYOUT_LANGS = {"yaml", "yml", "json", "sql", "html", "xml", "vue", "css", "scss", "toml"}

PALETTE = {
    "paper": {
        "bg": "#fcfaf3", "fg": "#33291e", "border": "#e3d7bf", "edge": "#c8a97e",
        "head_bg": "#f4ecdc", "head_fg": "#6b5b45", "gutter": "#8a7b66",
        "hl": "#f7e8c4", "hl_edge": "#b67a1f", "accent": "#b07a2e", "accent_fg": "#ffffff",
        "kw": "#a4472d", "str": "#4f7a3a", "com": "#8a8474", "num": "#9a5b1f",
        "fn": "#2f5d8a", "type": "#6b4b8a", "ann": "#8a5a2b",
        "cont": "#a09380",
    },
    "dark": {
        "bg": "#1c2127", "fg": "#e6e1d5", "border": "#3b434c", "edge": "#8b6f3f",
        "head_bg": "#20262d", "head_fg": "#b9c2cd", "gutter": "#9aa4b1",
        "hl": "#3a3222", "hl_edge": "#d6b16b", "accent": "#d6b16b", "accent_fg": "#1b1f24",
        "kw": "#ff9d7a", "str": "#a5d6a7", "com": "#7f8c99", "num": "#f2c46d",
        "fn": "#79c0ff", "type": "#d2a8ff", "ann": "#ffd580",
        "cont": "#7f8c99",
    },
}


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _sha256_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def _fail(msg):
    print("code_shots: " + msg, file=sys.stderr)
    raise SystemExit(1)


def _json_dump_atomic(path, data):
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _cards_dump_atomic(path, data):
    """与 delivery.py 写 gen/cards.json 的规范格式一致（indent=2 + 结尾换行），避免累计台账 cards_hash 失效。"""
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, path)


def _slug(text):
    import re
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "-", str(text or "")).strip("-")
    return (s[:24] or "shot")


def _card_plain_front(card):
    raw = card.get("front") or card.get("text") or ""
    import re
    txt = html.unescape(re.sub(r"<[^>]+>", "", str(raw))).strip().replace("\n", " ")
    return re.sub(r"\s+", " ", txt)


def _note_focus(card):
    """从卡片 code_notes 提取 focus 行（保持注释顺序作为编号）。"""
    items = card_format._code_note_items(card)
    out = []
    for idx, (line, _text) in enumerate(items, 1):
        if line:
            out.append({"line": int(line), "label": idx})
    return out


def _ensure_caption(cap, fallback):
    cap = str(cap or "").strip() or str(fallback or "").strip()
    if not cap:
        cap = "代码截图"
    if not cap.startswith(CAPTION_PREFIX):
        cap = CAPTION_PREFIX + cap
    return cap


def load_manifest(path):
    try:
        data = _load_json(path)
    except Exception as e:  # noqa: BLE001
        _fail("读取清单失败：%s（%s）" % (path, e))
    if isinstance(data, list):
        data = {"shots": data}
    shots = data.get("shots")
    if not isinstance(shots, list) or not shots:
        _fail("清单里没有 shots：%s" % path)
    names = []
    for i, s in enumerate(shots, 1):
        if not isinstance(s, dict):
            _fail("第 %d 个 shot 不是对象" % i)
        name = str(s.get("name") or "").strip()
        if not name or "/" in name or "\\" in name or name.startswith("."):
            _fail("第 %d 个 shot 缺少合法 name（不能含路径分隔符）" % i)
        if name in names:
            _fail("shot name 重复：%s" % name)
        names.append(name)
    return data


def parse_focus(shot, start, end):
    """返回 ({line: label_or_None}, [focus dicts 记录])；无 focus 时返回空。"""
    raw = shot.get("focus")
    if raw is None and shot.get("card") is not None and shot.get("_card"):
        raw = _note_focus(shot["_card"])
        if not raw:
            # 没写 focus 也没有注释：高亮整段（不带编号）
            return {ln: None for ln in range(start, end + 1)}, []
    if not raw:
        return {}, []
    focus = {}
    entries = []
    auto_label = 0
    for item in raw:
        if isinstance(item, dict):
            ln = item.get("line", item.get("ln"))
            label = item.get("label")
        else:
            ln = item
            label = None
        try:
            ln = int(ln)
        except (TypeError, ValueError):
            _fail("[%s] focus 行号无效：%r" % (shot.get("name"), item))
        if not (start <= ln <= end):
            _fail("[%s] focus 行 %d 不在区间 %d-%d 内" % (shot.get("name"), ln, start, end))
        if label is None:
            auto_label += 1
            label = auto_label
        focus[ln] = label
        entries.append({"line": ln, "label": label})
    return focus, entries


def wrap_line(line, max_cols=DEFAULT_MAX_COLS):
    """按视觉列宽折成多段（保留原始字符顺序）；返回 [seg, ...]。"""
    s = str(line).replace("\t", "  ").rstrip()
    if code_highlight.display_width(s) <= max_cols:
        return [s]
    parts, rest = [], s
    while code_highlight.display_width(rest) > max_cols:
        w, cut = 0, 0
        last_break = 0
        for i, ch in enumerate(rest):
            cw = 2 if code_highlight.display_width(ch) > 1 else 1
            if w + cw > max_cols:
                break
            w += cw
            cut = i + 1
            if ch in ",; " and cut >= max(8, max_cols // 2):
                last_break = cut
        if last_break and cut - last_break <= max_cols:
            cut = last_break
        if cut <= 0:
            cut = 1
        parts.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest or not parts:
        parts.append(rest)
    return parts


def build_rows(src_lines, start, focus_map, max_cols):
    """把源码行拆成展示行：返回 (rows, wrapped_lines)。rows 行含 ln/cont/focus/label/text。"""
    rows, wrapped = [], []
    for idx in range(start, start + len(src_lines)):
        raw = src_lines[idx - start]
        segs = wrap_line(raw, max_cols)
        if len(segs) > 1:
            wrapped.append(idx)
        in_focus = idx in focus_map
        label = focus_map.get(idx) if in_focus else None
        for j, seg in enumerate(segs):
            rows.append({
                "line": idx, "cont": j > 0, "text": seg,
                "focus": in_focus, "label": label if j == 0 else None,
            })
    return rows, wrapped


def shot_css(palette, width=620):
    p = palette
    return """/* code shot — self contained, no external resources */
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:%(bg)s;}
body{font-family:"SF Mono",Menlo,Consolas,"PingFang SC","Microsoft YaHei",monospace;}
.shot{width:%(width)dpx;background:%(bg)s;border-left:4px solid %(edge)s;overflow:hidden;}
.head{height:%(head_h)dpx;display:flex;align-items:center;gap:8px;padding:0 12px;
  background:%(head_bg)s;border-bottom:1px solid %(border)s;color:%(head_fg)s;
  font-size:12px;line-height:1;white-space:nowrap;overflow:hidden;}
.lang{flex:0 0 auto;padding:2px 7px;border-radius:999px;background:%(accent)s;color:%(accent_fg)s;
  font-size:10px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;}
.file{flex:0 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;font-weight:600;color:%(fg)s;font-size:12px;}
.range{flex:0 0 auto;color:%(gutter)s;font-size:11px;}
.title{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;color:%(head_fg)s;font-size:11.5px;text-align:right;}
pre.code{margin:0;padding:%(pad_y)dpx 0;font-family:inherit;font-size:%(font)dpx;line-height:%(lh)dpx;
  color:%(fg)s;white-space:pre;overflow:visible;background:transparent;}
code{font:inherit;background:none;padding:0;color:inherit;white-space:pre;}
.cl{display:block;height:%(lh)dpx;line-height:%(lh)dpx;white-space:pre;min-width:100%%;}
.cl.focus{background:%(hl)s;}
.ln{display:inline-block;width:%(gutter)dpx;padding-right:8px;text-align:right;vertical-align:bottom;
  color:%(gutter_fg)s;position:relative;user-select:none;}
.lc{display:inline-block;vertical-align:bottom;padding-left:4px;}
.cl.cont .ln{color:%(cont)s;font-size:13px;text-align:center;padding-right:0;}
.cl.focus .ln{color:%(hl_edge)s;font-weight:700;}
.cl.focus .ln::before{content:"";position:absolute;left:0;top:2px;bottom:2px;width:3px;
  border-radius:0 2px 2px 0;background:%(hl_edge)s;}
.cl.focus .ln[data-n]::after{content:attr(data-n);position:absolute;left:6px;top:50%%;transform:translateY(-50%%);
  width:15px;height:15px;line-height:15px;border-radius:50%%;background:%(accent)s;color:%(accent_fg)s;
  font-size:10px;font-weight:700;text-align:center;box-shadow:0 0 0 1.5px %(hl)s;}
.tok-kw{color:%(kw)s;font-weight:600;}
.tok-str{color:%(str)s;}
.tok-com{color:%(com)s;font-style:italic;}
.tok-num{color:%(num)s;}
.tok-fn{color:%(fn)s;}
.tok-type{color:%(type)s;}
.tok-ann{color:%(ann)s;}
""" % {
        "bg": p["bg"], "fg": p["fg"], "border": p["border"], "edge": p["edge"],
        "head_bg": p["head_bg"], "head_fg": p["head_fg"], "gutter": p["gutter"],
        "gutter_fg": p["gutter"], "hl": p["hl"], "hl_edge": p["hl_edge"],
        "accent": p["accent"], "accent_fg": p["accent_fg"], "cont": p["cont"],
        "kw": p["kw"], "str": p["str"], "com": p["com"], "num": p["num"],
        "fn": p["fn"], "type": p["type"], "ann": p["ann"],
        "width": int(width), "head_h": HEAD_HEIGHT, "pad_y": PAD_Y,
        "font": FONT_SIZE, "lh": LINE_HEIGHT, "gutter": GUTTER_W,
    }


def render_html(shot, src_lines, focus_map, max_cols, theme):
    rows, wrapped = build_rows(src_lines, shot["start"], focus_map, max_cols)
    texts = [r["text"] for r in rows]
    hl = code_highlight.highlight_lines(texts, shot.get("lang") or "")
    max_cols_actual = max([code_highlight.display_width(t) for t in texts] or [24])
    max_cols_actual = max(24, min(max_cols_actual, max_cols))
    width = int(max(460, min(680, GUTTER_W + PAD_X + max_cols_actual * CHAR_W + PAD_X + 16)))
    height = HEAD_HEIGHT + PAD_Y * 2 + len(rows) * LINE_HEIGHT
    palette = PALETTE.get(theme) or PALETTE["paper"]
    css = shot_css(palette, width)
    parts = []
    for j, r in enumerate(rows):
        cls = ["cl"]
        if r["focus"]:
            cls.append("focus")
        if r["cont"]:
            cls.append("cont")
        ln_attr = ""
        ln_text = "↪" if r["cont"] else str(r["line"])
        if r["focus"] and r.get("label") is not None:
            ln_attr = ' data-n="%d"' % r["label"]
        parts.append('<span class="%s"><span class="ln"%s>%s</span><span class="lc">%s</span></span>'
                     % (" ".join(cls), ln_attr, html.escape(ln_text), hl[j]))
    lang = html.escape(str(shot.get("lang") or "").strip())
    base_name = html.escape(os.path.basename(shot["file"]))
    rng = ("L%d–%d" % (shot["start"], shot["end"])) if shot["end"] != shot["start"] else ("L%d" % shot["start"])
    title = html.escape(str(shot.get("title") or "").strip())
    head = ['<span class="lang">%s</span>' % (lang or "CODE"),
            '<span class="file">%s</span>' % base_name,
            '<span class="range">%s</span>' % rng]
    if title:
        head.append('<span class="title">%s</span>' % title)
    doc = ("<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
           "<style>%s</style></head><body><div class=\"shot\"><div class=\"head\">%s</div>"
           "<pre class=\"code\"><code>%s</code></pre></div></body></html>"
           % (css, "".join(head), "".join(parts)))
    return doc, width, height, wrapped, rows


def resolve_shot(shot, cards_data, code_root):
    """补全 shot 的 file/start/end/lang/focus/cards/caption；返回规范化副本。"""
    s = dict(shot)
    card = None
    if s.get("card") is not None:
        if not cards_data:
            _fail("[%s] 用了 card 简写但没有提供 --cards/--attach" % s.get("name"))
        try:
            ci = int(s["card"])
        except (TypeError, ValueError):
            _fail("[%s] card 必须是 1-based 整数" % s.get("name"))
        if not (1 <= ci <= len(cards_data)):
            _fail("[%s] card 卡号越界：%s（共 %d 张）" % (s.get("name"), ci, len(cards_data)))
        card = cards_data[ci - 1]
        s["_card"] = card
        ref = str(card.get("code_ref") or "").strip()
        rpath, rstart, rend = card_format.code_ref_parts(ref)
        if not rpath or not rstart:
            _fail("[%s] 卡片第 %d 张没有合法 code_ref（当前：%s）" % (s.get("name"), ci, ref or "空"))
        file_rel = s.get("file") or rpath
        start = int(s.get("start") or rstart)
        end = int(s.get("end") or (rend or rstart))
        if not s.get("file") and not s.get("start") and not s.get("end"):
            start = max(1, start - int(s.get("pad_before") or 0))
            end = end + int(s.get("pad_after") or 0)
        if not s.get("lang"):
            s["lang"] = card.get("code_lang") or ""
        if not s.get("title"):
            s["title"] = ""
        if not s.get("cards"):
            s["cards"] = [ci]
        if not s.get("caption"):
            s["caption"] = _ensure_caption("", _card_plain_front(card)[:36])
    else:
        file_rel = s.get("file")
        if not file_rel:
            _fail("[%s] 缺少 file（或改用 card 简写）" % s.get("name"))
        try:
            start = int(s.get("start"))
            end = int(s.get("end") or start)
        except (TypeError, ValueError):
            _fail("[%s] start/end 必须是整数行号" % s.get("name"))
    if start < 1 or end < start:
        _fail("[%s] 行区间非法：%d-%d" % (s.get("name"), start, end))
    # 防越界路径：file 必须在 code_root 内
    root_abs = os.path.abspath(code_root)
    full = os.path.abspath(os.path.join(root_abs, file_rel))
    if os.path.commonpath([root_abs, full]) != root_abs:
        _fail("[%s] file 越出 code_root：%s" % (s.get("name"), file_rel))
    if not os.path.isfile(full):
        _fail("[%s] 源文件不存在：%s（相对 code_root=%s）" % (s.get("name"), file_rel, root_abs))
    with open(full, encoding="utf-8", errors="replace") as f:
        src_lines = f.read().splitlines()
    if end > len(src_lines):
        _fail("[%s] 行区间 %d-%d 超出源码行数 %d（%s）" % (s.get("name"), start, end, len(src_lines), file_rel))
    s["file"] = str(file_rel).replace("\\", "/")
    s["start"], s["end"] = int(start), int(end)
    s["lang"] = str(s.get("lang") or "").strip()
    s["_src_lines"] = src_lines[s["start"] - 1:s["end"]]
    s["_full_path"] = full
    s["caption"] = _ensure_caption(s.get("caption"), _card_plain_front(card)[:36] if card else s.get("name"))
    s["cards"] = [int(x) for x in (s.get("cards") or [])]
    return s


def cmd_plan(args):
    if not os.path.isfile(args.cards):
        _fail("--cards 不存在：%s" % args.cards)
    data = _load_json(args.cards)
    cards = data.get("cards") or []
    shots = []
    n = 0
    for i, c in enumerate(cards, 1):
        if not str(c.get("code") or "").strip():
            continue
        ref = str(c.get("code_ref") or "").strip()
        path, s0, e0 = card_format.code_ref_parts(ref)
        if not path or not s0:
            continue
        n += 1
        lang = str(c.get("code_lang") or "").lower()
        lines = str(c.get("code") or "").replace("\t", "  ").split("\n")
        max_w = max([code_highlight.display_width(x) for x in lines] or [0])
        notes = _note_focus(c)
        reasons = []
        if lang in LAYOUT_LANGS:
            reasons.append("版式型语言（%s）" % lang)
        if max_w > 60:
            reasons.append("有长行（视觉宽 %d 列）" % max_w)
        if len(notes) >= 2:
            reasons.append("有 %d 处逐行注释需对应高亮" % len(notes))
        if s0 and e0 and (e0 - s0 + 1) >= 14:
            reasons.append("片段较长（%d 行），截图便于看上下文" % (e0 - s0 + 1))
        shots.append({
            "name": "%02d-%s" % (n, _slug(path) + "-L" + str(s0)),
            "card": i,
            "file": path,
            "start": s0,
            "end": e0 or s0,
            "pad_before": 4,
            "pad_after": 4,
            "lang": c.get("code_lang") or "",
            "title": _card_plain_front(c)[:24],
            "cards": [i],
            "caption": _ensure_caption("", _card_plain_front(c)[:36]),
            "selected": False,
            "recommended": bool(reasons),
            "reason": "；".join(reasons) or "按需判断是否值得截图",
        })
    if not shots:
        _fail("cards.json 里没有可用的代码片段（需要 code + code_ref）")
    out = {"schema": SCHEMA, "note": "候选清单：勾选 selected=true 的条目后运行 code_shots.py render；selected=false 会被跳过。",
           "theme": args.theme, "shots": shots}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    _json_dump_atomic(args.out, out)
    rec = sum(1 for s in shots if s.get("recommended"))
    print(json.dumps({"out": args.out, "candidates": len(shots), "recommended": rec}, ensure_ascii=False))
    return 0


def _compress(src, dst, fmt, quality):
    from PIL import Image
    if fmt == "png":
        if src != dst:
            os.replace(src, dst)
        with Image.open(dst) as im:
            size = im.size
        return size, os.path.getsize(dst)
    with Image.open(src) as im0:
        im = im0.convert("RGB")
        im.save(dst, quality=quality, optimize=True)
        size = im.size
    return size, os.path.getsize(dst)


def cmd_render(args):
    manifest_path = args.manifest
    data = load_manifest(manifest_path)
    global_theme = args.theme or data.get("theme") or "paper"
    if global_theme not in PALETTE:
        _fail("未知 theme：%s（可选 paper/dark）" % global_theme)
    code_root = os.path.abspath(args.code_root)
    if not os.path.isdir(code_root):
        _fail("--code-root 不存在：%s" % code_root)
    cards_path_for_refs = args.cards or args.attach
    cards_data = None
    cards_doc = None
    if cards_path_for_refs:
        if not os.path.isfile(cards_path_for_refs):
            _fail("cards.json 不存在：%s" % cards_path_for_refs)
        cards_doc = _load_json(cards_path_for_refs)
        cards_data = cards_doc.get("cards") or []

    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)
    fmt = args.format
    ext = ".png" if fmt == "png" else ".jpg"
    dpr = max(1, int(args.dpr))
    report = {"schema": SCHEMA, "generator": "code_shots.py", "generated_at": time.strftime("%Y-%m-%d %H:%M"),
              "code_root": code_root, "manifest": os.path.abspath(manifest_path),
              "theme": global_theme, "status": "ok", "shots": []}
    rendered = []
    for raw_shot in data["shots"]:
        if raw_shot.get("selected") is False:
            continue
        name = raw_shot["name"]
        shot = resolve_shot(raw_shot, cards_data, code_root)
        theme = shot.get("theme") or global_theme
        if theme not in PALETTE:
            _fail("[%s] 未知 theme：%s" % (name, theme))
        focus_map, focus_entries = parse_focus(shot, shot["start"], shot["end"])
        max_cols = int(shot.get("max_cols") or DEFAULT_MAX_COLS)
        doc, css_w, css_h, wrapped, rows = render_html(shot, shot["_src_lines"], focus_map, max_cols, theme)
        issues = browser_shot.audit_offline_html(doc)
        if issues:
            _fail("[%s] 截图 HTML 未通过离线自包含审计：%s" % (name, "；".join(issues)))
        html_path = os.path.join(out_dir, name + ".html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(doc)
        tmp_png = os.path.join(out_dir, "_raw_" + name + ".png")
        info = browser_shot.capture_html(html_path, tmp_png, width=css_w, height=css_h,
                                         scale=dpr, timeout=args.timeout,
                                         chrome_hint=args.browser, block_network=True)
        blank, detail = browser_shot.is_blank_image(tmp_png)
        if blank:
            try:
                os.remove(tmp_png)
            except OSError:
                pass
            _fail("[%s] 截图疑似空白（%s）" % (name, detail))
        final = os.path.join(out_dir, name + ext)
        size, nbytes = _compress(tmp_png, final, fmt, args.jpeg_quality)
        try:
            if os.path.exists(tmp_png) and os.path.abspath(tmp_png) != os.path.abspath(final):
                os.remove(tmp_png)
        except OSError:
            pass
        item = {
            "name": name, "file": shot["file"], "start": shot["start"], "end": shot["end"],
            "focus": focus_entries, "lang": shot["lang"], "title": shot.get("title") or "",
            "caption": shot["caption"], "cards": shot.get("cards") or [],
            "image": os.path.basename(final), "rel": os.path.relpath(final, out_dir),
            "size": [size[0], size[1]], "kb": round(nbytes / 1024.0, 1),
            "image_sha256": _sha256_file(final),
            "source_sha256": _sha256_file(shot["_full_path"]),
            "range_sha256": _sha256_text("\n".join(shot["_src_lines"])),
            "line_hashes": [_sha256_text(x) for x in shot["_src_lines"]],
            "wrapped_lines": wrapped, "css_size": [css_w, css_h], "css_width": css_w,
            "rows": len(rows), "browser": info.get("driver"),
            "status": "ok",
        }
        report["shots"].append(item)
        rendered.append(item)
        print("  %-22s %s:%d-%d -> %s (%dx%d, %.1fKB, %d 行显示/%d 折行)"
              % (name, shot["file"], shot["start"], shot["end"], item["image"],
                 size[0], size[1], item["kb"], len(rows), len(wrapped)))

    if not rendered:
        _fail("没有 selected 的 shot 被渲染（清单里条目均为 selected=false）")

    sheet = None
    if not args.no_contact_sheet and len(rendered) > 0:
        sheet_items = [{"name": it["name"], "raw": os.path.join(out_dir, it["image"])} for it in rendered]
        sheet = page_shots.contact_sheet(sheet_items, os.path.join(out_dir, "_contact-sheet.jpg"),
                                         thumb_w=args.sheet_thumb, cols=args.sheet_cols)
        if sheet:
            report["contact_sheet"] = os.path.relpath(sheet, out_dir)

    attached = []
    if args.attach:
        attach_doc = _load_json(args.attach)
        cards = attach_doc.get("cards") or []
        prefix = args.image_prefix or "figs/code/"
        if prefix and not prefix.endswith("/"):
            prefix += "/"
        backup = args.attach + ".before-code-shots.bak"
        try:
            shutil.copy2(args.attach, backup)
        except OSError:
            backup = ""
        for it in rendered:
            for n in it["cards"]:
                if not isinstance(n, int) or n < 1 or n > len(cards):
                    _fail("[%s] 挂卡卡号越界：%r（共 %d 张）" % (it["name"], n, len(cards)))
            for n in it["cards"]:
                c = cards[n - 1]
                c["image"] = prefix + it["image"]
                c["image_caption"] = it["caption"]
                c["image_origin"] = "code_shot"
                c["image_scope"] = "card"
                c["image_fit"] = "contain"
                attached.append({"card": n, "image": c["image"], "caption": it["caption"]})
        _cards_dump_atomic(args.attach, attach_doc)
        report["attached"] = attached
        if backup:
            report["attach_backup"] = backup

    _json_dump_atomic(os.path.join(out_dir, "_report.json"), report)
    lines = ["# 代码截图报告（code_shot）", "",
             "- 类型：**代码截图**（按真实源码行区间渲染，非 IDE 截图；图注以「代码截图：」开头）",
             "- 源码根：`%s`" % code_root, "- 清单：`%s`" % os.path.abspath(manifest_path),
             "- 生成：%s" % report["generated_at"], "",
             "| 截图 | 源码位置 | 尺寸 | 体积 | 折行 | 图注 |", "|---|---|---|---|---|---|"]
    for it in rendered:
        lines.append("| %s | `%s:%d-%d` | %sx%s | %sKB | %s | %s |"
                     % (it["name"], it["file"], it["start"], it["end"], it["size"][0], it["size"][1],
                        it["kb"], ",".join(str(x) for x in it["wrapped_lines"]) or "—", it["caption"]))
    if attached:
        lines += ["", "## 已挂卡", ""] + ["- 卡 %d：`%s`（%s）" % (a["card"], a["image"], a["caption"]) for a in attached]
    lines += ["", "## 复核", "",
              ("打开 `%s` 总览，再逐张打开原图核对：行号/高亮行/编号与 `code_notes` 对应、"
               "长行续行标记正确、源码未更新（改过源码要重跑，check_cards 会报 `code_shot_stale`）。"
               % (report.get("contact_sheet") or "_contact-sheet.jpg"))]
    with open(os.path.join(out_dir, "_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(json.dumps({"shots": len(rendered), "out": out_dir, "attached": len(attached),
                      "contact_sheet": report.get("contact_sheet")}, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="按需代码截图（源码行区间 → 自包含 HTML → PNG，可挂回 cards.json）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("plan", help="从 cards.json 生成候选清单（只读）")
    p1.add_argument("--cards", required=True, help="cards.json 路径")
    p1.add_argument("--out", required=True, help="输出清单（如 plan/code-shots.json）")
    p1.add_argument("--theme", default="paper", choices=["paper", "dark"])
    p1.set_defaults(func=cmd_plan)

    p2 = sub.add_parser("render", help="按清单渲染截图并可选挂卡")
    p2.add_argument("--manifest", required=True, help="plan/code-shots.json")
    p2.add_argument("--code-root", required=True, help="被解读代码工程根目录")
    p2.add_argument("--out", default="figs/code", help="输出目录（默认 figs/code）")
    p2.add_argument("--cards", default=None, help="解析 card 简写用的 cards.json（默认同 --attach）")
    p2.add_argument("--attach", default=None, help="写回配图的 cards.json")
    p2.add_argument("--image-prefix", dest="image_prefix", default="figs/code/",
                    help="写进 cards.json 的 image 前缀（默认 figs/code/）")
    p2.add_argument("--theme", default=None, choices=["paper", "dark"])
    p2.add_argument("--format", choices=["png", "jpeg"], default="png")
    p2.add_argument("--jpeg-quality", dest="jpeg_quality", type=int, default=88)
    p2.add_argument("--dpr", type=int, default=2, help="像素密度倍数（默认 2）")
    p2.add_argument("--browser", default=None, help="浏览器可执行文件路径")
    p2.add_argument("--timeout", type=int, default=browser_shot.CHROME_TIMEOUT)
    p2.add_argument("--no-contact-sheet", dest="no_contact_sheet", action="store_true")
    p2.add_argument("--sheet-cols", dest="sheet_cols", type=int, default=2)
    p2.add_argument("--sheet-thumb", dest="sheet_thumb", type=int, default=560)
    p2.set_defaults(func=cmd_render)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as exc:
        print("code_shots: %s" % exc, file=sys.stderr)
        sys.exit(2)