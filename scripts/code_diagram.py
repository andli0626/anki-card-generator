#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""code_diagram.py —— 代码工程分析图（架构 / UML / 逻辑，手机优先）

轨道 D「代码工程解读」专用绘图脚本，与 tree_diagram.py（目录树）、
concept_diagram.py（书籍/概念解释图）互补。本脚本画的是**代码结构的正式表达**：

  architecture  分层架构 / C4 容器图：层（cluster）+ 组件 + 跨层调用方向
  class         UML 类图：类名/属性/方法三栏 + 继承/实现/关联/聚合/组合/依赖
  sequence      UML 时序图：参与者 + 生命线 + 同步/异步/返回/自调用消息
  flow          代码逻辑流程图：起止/处理/判断菱形/IO + 带标签分支
  er            ER 图：实体 + 字段(PK/FK) + 基数关系
  state         状态机图：初始/中间/终止状态 + 带事件标签的迁移

统一规范：paper 配色与卡片同色系；默认竖排，宽 ≤1080px 自动按需提/降 dpi；
节点超量告警；产出 PNG + 同名 .json 元数据；--attach 把图挂到 cards.json。

用法：
  python3 code_diagram.py --spec arch.json --out figs/01-arch.png
  python3 code_diagram.py --spec class.json --out figs/02-class.png \
      --attach cards.json --cards 3,7 --caption "看继承树与组合关系"

spec 通用字段：{"title","type","theme","rankdir","footnote","allow_landscape"}
各 type 的专用字段见 references/code-diagrams.md。
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    from tree_diagram import THEMES, check_dot, esc, image_size, pick_font, render
except ImportError as exc:
    raise SystemExit("需要同目录的 tree_diagram.py：%s" % exc)

WIDTH_LIMIT = 1080
NODE_LIMIT = 12          # 主节点（类/组件/实体/状态/流程节点）上限
ACTOR_LIMIT = 6          # 时序图参与者上限
MSG_LIMIT = 14           # 时序图消息上限
NODE_FONT = 15
NOTE_FONT = 10
EDGE_FONT = 11

ASCII_TOKEN = r"[A-Za-z0-9_\.\-\+\[\]\(\)/:<>=]+"


# ---------------------------------------------------------------- 文本工具
def warn(msg):
    print("WARN " + msg, file=sys.stderr)


def wrap(text, limit=13):
    """按字数折行（优先中文），保留已有 <br/>；ASCII 标识符整体换行不切断。"""
    s = str(text or "")
    if not s:
        return ""
    if "<br/>" in s:
        return s
    tokens = re.findall(ASCII_TOKEN + r"|\s+|.", s)
    out, line = [], ""
    for tk in tokens:
        if len(line) + len(tk) > limit and line.strip():
            out.append(line.rstrip())
            line = "" if tk.isspace() else tk
            continue
        line += tk
        if len(line) >= limit and not re.fullmatch(ASCII_TOKEN, tk or ""):
            out.append(line.rstrip())
            line = ""
    if line:
        out.append(line.rstrip())
    return "<br/>".join(p for p in out if p)


def wrap_esc(text, limit=13):
    """先折行再逐段转义，保留 <br/> 为真换行。"""
    s = wrap(text, limit)
    return "<br/>".join(esc(p) for p in s.split("<br/>")) if s else ""


def circled(n):
    return chr(0x2460 + n - 1) if 1 <= n <= 20 else "(%d)" % n


def attr_label(text):
    """普通 label="..." 属性的安全转义（非 HTML label）。"""
    return str(text or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


# ---------------------------------------------------------------- builders
def build_architecture(spec, theme, font):
    """分层架构：每层一个 cluster，层内节点，flows 为跨层/跨组件调用。"""
    layers = spec.get("layers") or []
    flows = spec.get("flows") or []
    if not layers:
        raise SystemExit("architecture 需要 layers")
    total = sum(len(l.get("nodes") or []) for l in layers)
    if total > NODE_LIMIT:
        warn("组件 %d 个 > %d，架构图会超宽；按子系统拆图" % (total, NODE_LIMIT))
    lines = []
    for li, layer in enumerate(layers):
        cid = "cluster_%d" % li
        llab = layer.get("label", "层%d" % (li + 1))
        fill = theme["group"] if li % 2 == 0 else theme["node"]
        lines.append("  subgraph %s {" % cid)
        lines.append('    label="%s";' % attr_label(llab))
        lines.append('    style=filled; fillcolor="%s"; color="%s";' % (fill, theme["node_border"]))
        lines.append('    fontsize=%d; fontname="%s";' % (NODE_FONT, font))
        if layer.get("note"):
            lines.append('    tooltip="%s";' % attr_label(layer["note"]))
        for n in (layer.get("nodes") or []):
            lab = '<b>%s</b>' % wrap_esc(n.get("label", n["id"]), 12)
            if n.get("note"):
                lab += '<br/><font point-size="%d" color="%s">%s</font>' % (
                    NOTE_FONT, theme["muted"], wrap_esc(n["note"], 15))
            lines.append('    "%s" [label=<%s>, shape=box, style="rounded,filled", '
                         'fillcolor="%s", color="%s", fontsize=%d];'
                         % (n["id"], lab, theme["node"], theme["node_border"], NODE_FONT))
        lines.append("  }")
    for f in flows:
        lab = f.get("label") or ""
        style = "dashed" if f.get("kind") == "async" else "solid"
        attrs = 'color="%s", style=%s, fontsize=%d, fontcolor="%s"' % (
            theme["edge"], style, EDGE_FONT, theme["muted"])
        if lab:
            attrs = 'label="%s", %s' % (attr_label(lab), attrs)
        lines.append('  "%s" -> "%s" [%s];' % (f.get("from"), f.get("to"), attrs))
    return lines


def build_class(spec, theme, font):
    classes = spec.get("classes") or []
    relations = spec.get("relations") or []
    if not classes:
        raise SystemExit("class 需要 classes")
    if len(classes) > NODE_LIMIT:
        warn("类 %d 个 > %d，手机上会挤；按包/职责拆成两张类图" % (len(classes), NODE_LIMIT))
    lines = []
    for c in classes:
        cid = c["id"]
        rows = []
        if c.get("stereotype"):
            rows.append('<tr><td align="center"><font point-size="%d" color="%s">%s</font></td></tr>'
                        % (NOTE_FONT, theme["muted"], esc(c["stereotype"])))
        rows.append('<tr><td align="center" bgcolor="%s"><b>%s</b></td></tr>'
                    % (theme["group"], wrap_esc(c.get("name", cid), 16)))
        for a in (c.get("attrs") or []):
            rows.append('<tr><td align="left">%s</td></tr>' % wrap_esc(a, 18))
        for mth in (c.get("methods") or []):
            rows.append('<tr><td align="left"><i>%s</i></td></tr>' % wrap_esc(mth, 18))
        if c.get("note"):
            rows.append('<tr><td align="left"><font point-size="%d" color="%s">%s</font></td></tr>'
                        % (NOTE_FONT, theme["muted"], wrap_esc(c["note"], 18)))
        label = '<<table border="1" cellborder="0" cellspacing="0" cellpadding="4">%s</table>>' % "".join(rows)
        lines.append('  "%s" [label=%s, shape=plaintext];' % (cid, label))
    # UML 关系：arrowhead 指向目标；聚合/组合菱形在起点端（整体）
    cfg = {
        "inherit":    ("onormal",  "solid",  "",          None),   # 泛化：空心三角→父类
        "implements": ("onormal",  "dashed", "",          None),   # 实现：空心三角虚线→接口
        "associate":  ("normal",   "solid",  "",          None),   # 关联：实线箭头
        "depend":     ("open",     "dashed", "",          None),   # 依赖：虚线开放箭头
        "aggregate":  ("none",     "solid",  "odiamond",  "back"), # 聚合：空心菱形在整体端
        "compose":    ("none",     "solid",  "diamond",   "back"), # 组合：实心菱形在整体端
    }
    for r in relations:
        kind = r.get("kind", "associate")
        head, style, tail_arrow, direction = cfg.get(kind, cfg["associate"])
        attrs = ['arrowhead="%s"' % head, 'style=%s' % style,
                 'color="%s"' % theme["edge"], 'fontsize=%d' % EDGE_FONT]
        if tail_arrow:
            attrs += ['arrowtail="%s"' % tail_arrow, 'dir=%s' % direction]
        if r.get("label"):
            attrs.insert(0, 'label="%s"' % attr_label(r["label"]))
        lines.append('  "%s" -> "%s" [%s];' % (r.get("from"), r.get("to"), ", ".join(attrs)))
    return lines


def build_sequence(spec, theme, font):
    actors = spec.get("actors") or []
    messages = spec.get("messages") or []
    if not actors:
        raise SystemExit("sequence 需要 actors")
    if len(actors) > ACTOR_LIMIT:
        warn("时序图参与者 %d 个 > %d，横向会超宽；拆成两段时序" % (len(actors), ACTOR_LIMIT))
    if len(messages) > MSG_LIMIT:
        warn("时序图消息 %d 条 > %d，纵向过长；拆图或只画主干" % (len(messages), MSG_LIMIT))
    a_ids = [a["id"] for a in actors]
    aid_set = set(a_ids)
    lines = []
    # 参与者方框（顶部一排、水平有序）
    for a in actors:
        lab = '<b>%s</b>' % wrap_esc(a.get("label", a["id"]), 10)
        if a.get("stereotype"):
            lab = '<font point-size="%d" color="%s">%s</font><br/>%s' % (
                NOTE_FONT, theme["muted"], esc(a["stereotype"]), lab)
        fill = theme["root"] if a.get("role") == "actor" else theme["group"]
        lines.append('  "%s" [label=<%s>, shape=box, fillcolor="%s", fontsize=%d];'
                     % (a["id"], lab, fill, NODE_FONT))
    lines.append('  {rank=same; %s}' % "; ".join('"%s"' % i for i in a_ids))
    for i in range(len(a_ids) - 1):
        lines.append('  "%s" -> "%s" [style=invis, weight=30];' % (a_ids[i], a_ids[i + 1]))
    # 每条消息为「每一行」：每个参与者在该行都有一个点（占位也画），保证 rank 对齐；
    # 列内用 dotted 生命线串联（强 weight 保证纵向顺序），消息箭头 constraint=false 不影响布局。
    for k, msg in enumerate(messages):
        frm, to = msg.get("from"), msg.get("to")
        if frm not in aid_set or to not in aid_set:
            raise SystemExit("时序消息 #%d 的 from/to 必须是参与者 id（%s -> %s）"
                             % (k + 1, frm, to))
        row = ["m%02d_%s" % (k, aid) for aid in a_ids]
        for aid, nid in zip(a_ids, row):
            lines.append('  "%s" [label="", shape=point, width=0.02, height=0.02];' % nid)
        lines.append('  {rank=same; %s}' % "; ".join('"%s"' % n for n in row))
        kind = msg.get("kind", "sync")
        head = {"sync": "normal", "async": "open", "return": "open", "self": "normal"}.get(kind, "normal")
        style = "dashed" if kind == "return" else "solid"
        pen = "2.4" if msg.get("activate") else "1.3"
        lab = "%s %s" % (circled(k + 1), msg.get("label", ""))
        fp = "m%02d_%s" % (k, frm)
        tp = "m%02d_%s" % (k, to)
        lines.append('  "%s" -> "%s" [label="%s", arrowhead="%s", style=%s, penwidth=%s, '
                     'fontsize=%d, fontcolor="%s", color="%s", constraint=false];'
                     % (fp, tp, attr_label(lab), head, style, pen,
                        EDGE_FONT, theme["muted"], theme["edge"]))
    # 生命线：actor -> 每行的点（纵向 dotted 串联）
    for aid in a_ids:
        chain = [aid] + ["m%02d_%s" % (k, aid) for k in range(len(messages))]
        for i in range(len(chain) - 1):
            lines.append('  "%s" -> "%s" [style=dotted, color="%s", arrowhead=none, weight=30];'
                         % (chain[i], chain[i + 1], theme["muted"]))
    # 注释挂在某条消息的 to 点旁
    for note in (spec.get("notes") or []):
        idx = int(note.get("after", 0)) - 1
        if 0 <= idx < len(messages):
            to = messages[idx].get("to")
            nid = "note%d" % idx
            lines.append('  "%s" [label=<%s>, shape=note, fillcolor="%s", fontsize=%d];'
                         % (nid, wrap_esc(note.get("label", ""), 12), theme["node"], NOTE_FONT))
            # 与所挂消息同一行 → 连线水平，不斜穿生命线
            lines.append('  {rank=same; "%s"; "m%02d_%s"}' % (nid, idx, to))
            lines.append('  "%s" -> "m%02d_%s" [style=dashed, arrowhead=none, '
                         'color="%s", constraint=false];'
                         % (nid, idx, to, theme["muted"]))
    return lines


FLOW_SHAPES = {
    "start":      ("ellipse",       "group"),
    "end":        ("doublecircle",  "root"),
    "decision":   ("diamond",       "root"),
    "io":         ("parallelogram", "node"),
    "process":    ("box",           "node"),
    "subroutine": ("box3d",         "group"),
}


def build_flow(spec, theme, font):
    nodes = spec.get("nodes") or []
    edges = spec.get("edges") or []
    if not nodes:
        raise SystemExit("flow 需要 nodes")
    if len(nodes) > NODE_LIMIT:
        warn("流程节点 %d 个 > %d，纵向会很长；拆图或合并相邻步骤" % (len(nodes), NODE_LIMIT))
    lines = []
    for n in nodes:
        shape, fill_key = FLOW_SHAPES.get(n.get("shape", "process"), FLOW_SHAPES["process"])
        lab = '<b>%s</b>' % wrap_esc(n.get("label", n["id"]), 13)
        if n.get("note"):
            lab += '<br/><font point-size="%d" color="%s">%s</font>' % (
                NOTE_FONT, theme["muted"], wrap_esc(n["note"], 16))
        style = '"rounded,filled"' if shape in ("box", "parallelogram", "diamond") else 'filled'
        lines.append('  "%s" [label=<%s>, shape=%s, style=%s, fillcolor="%s", fontsize=%d];'
                     % (n["id"], lab, shape, style, theme[fill_key], NODE_FONT))
    for e in edges:
        frm, to = e.get("from"), e.get("to")
        lab = e.get("label") or ""
        color = "#B4483C" if e.get("kind") in ("no", "false", "reject") else theme["edge"]
        attrs = 'color="%s", fontcolor="%s", fontsize=%d, fontname="%s"' % (
            color, color, EDGE_FONT, font)
        if lab:
            attrs = 'label="%s", %s' % (attr_label(lab), attrs)
        lines.append('  "%s" -> "%s" [%s];' % (frm, to, attrs))
    return lines


def build_er(spec, theme, font):
    ents = spec.get("entities") or []
    rels = spec.get("relations") or []
    if not ents:
        raise SystemExit("er 需要 entities")
    if len(ents) > NODE_LIMIT:
        warn("ER 实体 %d 个 > %d，拆成子域 ER 图" % (len(ents), NODE_LIMIT))
    lines = []
    for en in ents:
        eid = en["id"]
        rows = ['<tr><td bgcolor="%s" align="center"><b>%s</b></td></tr>'
                % (theme["group"], wrap_esc(en.get("name", eid), 16))]
        if en.get("note"):
            rows.append('<tr><td align="center"><font point-size="%d" color="%s">%s</font></td></tr>'
                        % (NOTE_FONT, theme["muted"], esc(en["note"])))
        for a in (en.get("attrs") or []):
            key = (a.get("key") or "").upper()
            badge = ('<font color="#B4483C"><b>[%s]</b></font> ' % key) if key in ("PK", "FK", "UK") else ""
            typ = (' <font point-size="%d" color="%s">%s</font>'
                   % (NOTE_FONT, theme["muted"], esc(a["type"]))) if a.get("type") else ""
            rows.append('<tr><td align="left">%s%s%s</td></tr>' % (badge, esc(a.get("name", "")), typ))
        label = '<<table border="1" cellborder="0" cellspacing="0" cellpadding="4">%s</table>>' % "".join(rows)
        lines.append('  "%s" [label=%s, shape=plaintext];' % (eid, label))
    for r in rels:
        lab, card = r.get("label") or "", r.get("card") or ""
        full = " · ".join(x for x in (lab, card) if x)
        attrs = 'color="%s", fontcolor="%s", fontsize=%d, arrowhead=none' % (
            theme["edge"], theme["muted"], EDGE_FONT)
        if full:
            attrs = 'label="%s", %s' % (attr_label(full), attrs)
        lines.append('  "%s" -> "%s" [%s];' % (r.get("from"), r.get("to"), attrs))
    return lines


def build_state(spec, theme, font):
    states = spec.get("states") or []
    trans = spec.get("transitions") or []
    if not states:
        raise SystemExit("state 需要 states")
    if len(states) > NODE_LIMIT:
        warn("状态 %d 个 > %d，拆成子状态机" % (len(states), NODE_LIMIT))
    lines = []
    for st in states:
        sid = st["id"]
        kind = st.get("kind", "normal")
        if kind == "start":
            lines.append('  "%s" [label="", shape=circle, fillcolor="%s", style=filled, '
                         'width=0.18, height=0.18];' % (sid, theme["edge"]))
        elif kind == "end":
            if st.get("label"):
                # 命名终态：双圆放不下文字，改用粗边圆角框 + 牛眼标记，语义仍可读
                lab = '◉ <b>%s</b>' % wrap_esc(st["label"], 12)
                lines.append('  "%s" [label=<%s>, shape=box, style="rounded,filled,bold", '
                             'fillcolor="%s", color="%s", fontsize=%d, penwidth=2];'
                             % (sid, lab, theme["root"], theme["edge"], NODE_FONT))
            else:
                lines.append('  "%s" [label="", shape=doublecircle, fillcolor="%s", style=filled, '
                             'width=0.2, height=0.2];' % (sid, theme["edge"]))
        else:
            lab = '<b>%s</b>' % wrap_esc(st.get("label", sid), 14)
            if st.get("note"):
                lab += '<br/><font point-size="%d" color="%s">%s</font>' % (
                    NOTE_FONT, theme["muted"], wrap_esc(st["note"], 16))
            lines.append('  "%s" [label=<%s>, shape=box, style="rounded,filled", '
                         'fillcolor="%s", fontsize=%d];' % (sid, lab, theme["node"], NODE_FONT))
    for t in trans:
        lab = t.get("label") or ""
        attrs = 'color="%s", fontcolor="%s", fontsize=%d, fontname="%s"' % (
            theme["edge"], theme["muted"], EDGE_FONT, font)
        if lab:
            attrs = 'label="%s", %s' % (attr_label(lab), attrs)
        lines.append('  "%s" -> "%s" [%s];' % (t.get("from"), t.get("to"), attrs))
    return lines


BUILDERS = {
    "architecture": build_architecture,
    "class": build_class,
    "sequence": build_sequence,
    "flow": build_flow,
    "er": build_er,
    "state": build_state,
}
DEFAULT_RANKDIR = {
    "architecture": "TB", "class": "LR", "sequence": "LR",
    "flow": "TB", "er": "LR", "state": "TB",
}


def build_dot(spec, theme_name, font):
    theme = THEMES[theme_name]
    kind = spec.get("type", "flow")
    if kind not in BUILDERS:
        raise SystemExit("type 只能是 %s" % " / ".join(sorted(BUILDERS)))
    rankdir = spec.get("rankdir", DEFAULT_RANKDIR.get(kind, "TB"))
    head = [
        "digraph code_diagram {",
        '  graph [rankdir=%s, bgcolor="%s", pad="0.30", nodesep="0.24", ranksep="0.42",'
        ' fontname="%s", label="", labelloc="t", splines=polyline];'
        % (rankdir, theme["bg"], font),
        '  node [shape=box, style="rounded,filled", fontname="%s", fontsize=%d,'
        ' color="%s", fillcolor="%s", margin="0.10,0.06"];'
        % (font, NODE_FONT, theme["node_border"], theme["node"]),
        '  edge [color="%s", penwidth=1.2, arrowhead=normal, arrowsize=0.7,'
        ' fontname="%s", fontsize=%d];' % (theme["edge"], font, EDGE_FONT),
        "",
    ]
    body = BUILDERS[kind](spec, theme, font)
    return "\n".join(head + body + ["}"])


# ---------------------------------------------------------------- 渲染/挂卡
def render_spec(args):
    if not args.out:
        raise SystemExit("缺少 --out")
    spec = json.load(open(args.spec, encoding="utf-8"))
    if args.theme:
        spec["theme"] = args.theme
    if args.rankdir:
        spec["rankdir"] = args.rankdir
    theme = spec.get("theme", "paper")
    if theme not in THEMES:
        theme = "paper"
    check_dot()
    font = pick_font(args.font)
    dot_src = build_dot(spec, theme, font)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    dot_path = render(dot_src, args.out, args.dpi)
    size = image_size(args.out)
    dpi = args.dpi
    if size and size[0] < args.min_width:
        dpi = min(700, max(args.dpi, int(round(args.dpi * args.min_width / max(1, size[0])))))
        if dpi != args.dpi:
            dot_path = render(dot_src, args.out, dpi)
            size = image_size(args.out)
    if size and size[0] > WIDTH_LIMIT:
        # 目标留 4% 余量，且至少降 1 dpi；避免「超 2px 时 round 后 fit==dpi 不重渲」
        target = int(WIDTH_LIMIT * 0.96)
        fit = min(dpi - 1, max(80, int(round(dpi * target / float(size[0])))))
        if fit < dpi:
            dot_path = render(dot_src, args.out, fit)
            size = image_size(args.out)
            dpi = fit
    warnings = []
    if font == "sans-serif":
        warnings.append("未找到中文字体，中文可能显示方框；用 --font 指定")
    if size and size[0] > WIDTH_LIMIT:
        warnings.append("宽 %dpx 仍超 %dpx：拆图或减少节点" % (size[0], WIDTH_LIMIT))
    if size and size[0] and size[1] > size[0] * 1.8:
        warnings.append("高宽比过大（%d×%d）：手机需多次滑动，考虑拆图" % (size[1], size[0]))
    meta = {"png": args.out, "dot": dot_path, "type": spec.get("type", "flow"),
            "theme": theme, "font": font, "dpi": dpi,
            "size": {"w": size[0], "h": size[1]} if size else None,
            "title": spec.get("title", ""), "warnings": warnings}
    with open(os.path.splitext(args.out)[0] + ".diagram.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def attach(cards_path, image, indexes, caption):
    with open(cards_path, encoding="utf-8") as f:
        data = json.load(f)
    cards = data.get("cards", [])
    total = len(cards)
    bad = [i for i in indexes if not (1 <= i <= total)]
    if bad:
        raise SystemExit("卡号越界：%s（共 %d 张），未写入" % (bad, total))
    cap = caption or ""
    if not cap.startswith(("架构图", "类图", "时序图", "流程图", "ER", "状态图", "自绘")):
        cap = "代码图：" + cap
    for i in indexes:
        c = cards[i - 1]
        c["image"] = image
        c["image_caption"] = cap
        c["image_origin"] = "code"
    with open(cards_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    ratio = sum(1 for c in cards if c.get("image")) / max(1, total)
    print(json.dumps({"attached": len(indexes), "total": total,
                      "image_ratio": round(ratio, 3)}, ensure_ascii=False))
    return len(indexes)


def resolve_image_path(image, cards_path):
    base = os.path.dirname(os.path.abspath(cards_path))
    cands = ([image] if os.path.isabs(image)
             else [os.path.join(base, image), os.path.abspath(image)])
    for p in cands:
        if os.path.isfile(p):
            return os.path.abspath(p)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", help="图描述 JSON（仅 --attach 挂已有图时可省）")
    ap.add_argument("--out", help="输出 PNG；--attach 模式可省")
    ap.add_argument("--theme", default=None, choices=sorted(THEMES),
                    help="配色，默认取 spec.theme 或 paper")
    ap.add_argument("--font", default=None, help="中文字体名，出现方框时显式指定")
    ap.add_argument("--rankdir", default=None, choices=["TB", "LR"])
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--min-width", dest="min_width", type=int, default=900,
                    help="成图最小宽度（px）；不足自动提 dpi 重渲")
    ap.add_argument("--attach", metavar="CARDS_JSON", help="把图挂到现有 cards.json")
    ap.add_argument("--image", help="--attach 时写入的 image 路径")
    ap.add_argument("--cards", help="--attach 的卡号，1-based，逗号分隔")
    ap.add_argument("--caption", default="", help="图注（写清看什么）")
    args = ap.parse_args()
    if not args.attach and not args.spec:
        raise SystemExit("--spec 必填；只有 --attach 挂已有图时可以省略")

    meta = None
    if args.attach:
        if not args.cards:
            raise SystemExit("--attach 需要 --cards（卡号）")
        if not args.out and not args.image:
            raise SystemExit("--attach 需要 --out（渲图并挂卡）或 --image（挂已有图）二者之一")
        base = os.path.dirname(os.path.abspath(args.attach))
        if args.out:
            if not args.spec:
                raise SystemExit("渲图并挂卡（--out）需要 --spec")
            meta = render_spec(args)
            stored_image = os.path.relpath(os.path.abspath(meta["png"]), base)
        else:
            png = resolve_image_path(args.image, args.attach)
            if not png:
                raise SystemExit("--attach 找不到图：%s；加 --out 同命令渲图，或先把图放到该路径"
                                 % args.image)
            stored_image = os.path.relpath(png, base)
        idx = [int(x) for x in args.cards.split(",") if x.strip()]
        attach(args.attach, stored_image, idx, args.caption)
        if meta:
            print(json.dumps({"png": meta["png"], "type": meta["type"],
                              "size": meta["size"], "font": meta["font"],
                              "warnings": meta["warnings"]}, ensure_ascii=False))
        return
    meta = render_spec(args)
    print(json.dumps({"png": meta["png"], "type": meta["type"], "size": meta["size"],
                      "font": meta["font"], "warnings": meta["warnings"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
