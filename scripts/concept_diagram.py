#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""concept_diagram.py —— 知识点自绘图（书籍解读 / 技术笔记通用，手机优先）

书里没有图，但「机制怎么走、概念怎么分层、两种方案差在哪、论证链靠什么支撑」
用一张结构图讲，比一大段文字好背。本脚本只画**解释性结构图**，不做装饰插画：

  flow      机制 / 步骤 / 因果：A→B→C，边上写动作
  tree      分类 / 包含 / 概念层级：父 → 子（parent 字段）
  compare   A vs B 对照：2–3 列，超 3 列拒绝（手机上会挤成蚂蚁）
  chain     论证链：前提 → 主张 → 结论，反驳边用红色虚线
  timeline  演化 / 版本 / 历史：按 stages 顺序竖排

手机优先硬规范（脚本自检，不合规会告警）：
  - 默认竖排 rankdir=TB；宽 ≤1080px；
  - 节点 ≤12、标题 ≤14 字（超出自动折行）、边标签 ≤10 字；
  - 字号 节点 16pt / 注释 11pt / 边 12pt（200dpi 下手机放大仍可读）。

用法：
  python3 concept_diagram.py --spec flow.json --out img/01-rag-flow.png
  python3 concept_diagram.py --spec flow.json --out img/01.png --attach cards.json \
      --cards 3,7 --caption "自绘：RAG 四段，先看箭头再对比第二步"

spec 结构（按 type 取字段）：
{
  "title": "RAG 四段流程", "type": "flow", "theme": "paper",
  "nodes": [{"id": "a", "label": "切分", "note": "按语义分段", "role": "normal"}],
  "edges": [{"from": "a", "to": "b", "label": "向量化"},
            {"from": "c", "to": "b", "label": "反驳", "kind": "counter"}],
  "columns": ["维度", "微调", "RAG"],
  "rows": [["成本", "高", "低"], ["时效", "慢", "快"]],
  "stages": [{"label": "2020", "text": "GPT-3 出现"}],
  "root": {"label": "本体", "note": "共享概念模型"},
  "footnote": "看什么：先看主干三步，再看旁路"
}
"""

import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    from tree_diagram import THEMES, check_dot, esc, image_size, pick_font, render
except ImportError as exc:
    raise SystemExit("需要同目录的 tree_diagram.py：%s" % exc)

WIDTH_LIMIT = 1080
NODE_LIMIT = 12
NODE_FONT = 16
NOTE_FONT = 11
EDGE_FONT = 12


ASCII_TOKEN = r"[A-Za-z0-9_\.\-\+\[\]\(\)/:<>=]+"


def wrap(text, limit=14):
    """按字数折行（中文），保留已有 <br/>。

    ASCII 单词/标识符不切开：InputStreamReader、RuntimeException 这类长名字
    整体换到下一行，宁可某行超一点，也不要断成 InputStreamRea / der。
    """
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


def wrap_esc(text, limit=14):
    """先折行再逐段转义：折出的 <br/> 必须保留为真换行，不能转成 &lt;br/&gt;。"""
    s = wrap(text, limit)
    if not s:
        return ""
    return "<br/>".join(esc(part) for part in s.split("<br/>"))




def wrap_esc(text, limit=14):
    """先折行再逐段转义：折出的 <br/> 必须保留为真换行，不能转成 &lt;br/&gt;。"""
    s = wrap(text, limit)
    if not s:
        return ""
    return "<br/>".join(esc(part) for part in s.split("<br/>"))




def html_rows(rows, theme, header=False):
    out = []
    for i, row in enumerate(rows):
        cells = []
        for j, cell in enumerate(row):
            txt = wrap_esc(cell, 10 if j == 0 else 12)
            if header and i == 0:
                cells.append('<td align="left"><b>%s</b></td>' % txt)
            else:
                cells.append('<td align="left">%s</td>' % txt)
        out.append("<tr>%s</tr>" % "".join(cells))
    return "".join(out)


def norm_edges(edges):
    """边兼容三种写法：{"from","to",…} / ["a","b"] / ["a","b","标签"]。"""
    out = []
    for e in edges or []:
        if isinstance(e, dict):
            out.append({"from": e.get("from"), "to": e.get("to"),
                        "label": e.get("label") or "", "kind": e.get("kind") or ""})
        elif isinstance(e, (list, tuple)) and len(e) >= 2:
            out.append({"from": e[0], "to": e[1],
                        "label": e[2] if len(e) > 2 else "", "kind": ""})
        else:
            raise SystemExit("edges 格式不对：%r（应为 {from,to} 或 [from,to,label]）" % (e,))
    return out


def _is_linear_chain(nodes, edges):
    """边是否恰好是从头到尾的单链（此时才能安全折成两列蛇形）。"""
    if len(edges) != len(nodes) - 1:
        return False
    ids = [n["id"] for n in nodes]
    return all(edges[i]["from"] == ids[i] and edges[i]["to"] == ids[i + 1]
               for i in range(len(edges)))


def build_flow(spec, theme, font):
    nodes = spec.get("nodes") or []
    edges = norm_edges(spec.get("edges"))
    if not nodes:
        raise SystemExit("flow/tree/chain 需要 nodes")
    if len(nodes) > NODE_LIMIT:
        print("WARN 节点 %d 个 > %d，手机上会挤；建议拆成两张图" % (len(nodes), NODE_LIMIT),
              file=sys.stderr)
    lines = []
    for n in nodes:
        role = n.get("role") or "normal"
        fill = {"claim": theme["root"], "conclusion": theme["group"]}.get(role, theme["node"])
        label = '<b>%s</b>' % wrap_esc(n.get("label", n.get("id", "")), 14)
        if n.get("note"):
            label += '<br/><font point-size="%d" color="%s">%s</font>' % (
                NOTE_FONT, theme["muted"], wrap_esc(n["note"], 16))
        lines.append('  "%s" [label=<%s>, fillcolor="%s"];' % (n["id"], label, fill))
    for e in edges:
        style = "dashed" if e.get("kind") == "counter" else "solid"
        color = "#B4483C" if e.get("kind") == "counter" else theme["edge"]
        lab = e.get("label") or ""
        if len(lab) > 10:
            print("WARN 边标签「%s」超过 10 字，手机上会挤" % lab, file=sys.stderr)
        attrs = 'label="%s", fontsize=%d, style=%s, color="%s"' % (lab.replace('"', '\\"'),
            EDGE_FONT, style, color)
        lines.append('  "%s" -> "%s" [%s];' % (e["from"], e["to"], attrs))

    # 单列长链在手机上要滑好几次；折成两列蛇形后高度减半。
    cols = int(spec.get("cols") or 0)
    if not cols:
        # 默认：4 个以上节点的纯竖链自动两列（带边标签时单列会拉到 2000px+）
        cols = 2 if (len(nodes) >= 4 and _is_linear_chain(nodes, edges)
                     and spec.get("rankdir", "TB") == "TB") else 1
    if cols > 1 and _is_linear_chain(nodes, edges):
        ids = [n["id"] for n in nodes]
        lines = [ln for ln in lines if not ln.strip().startswith('"')]
        for n in nodes:
            role = n.get("role") or "normal"
            fill = {"claim": theme["root"], "conclusion": theme["group"]}.get(
                role, theme["node"])
            label = '<b>%s</b>' % wrap_esc(n.get("label", n.get("id", "")), 14)
            if n.get("note"):
                label += '<br/><font point-size="%d" color="%s">%s</font>' % (
                    NOTE_FONT, theme["muted"], wrap_esc(n["note"], 16))
            lines.append('  "%s" [label=<%s>, fillcolor="%s"];' % (n["id"], label, fill))
        rows = [ids[i:i + cols] for i in range(0, len(ids), cols)]
        for r in rows:
            if len(r) > 1:
                lines.append("  {rank=same; %s}" % "; ".join('"%s"' % x for x in r))
        for i in range(len(ids) - 1):
            lab = edges[i].get("label") or ""
            attrs = 'label="%s", fontsize=%d, style=solid, color="%s"' % (lab.replace('"', '\\"'),
                EDGE_FONT, theme["edge"])
            lines.append('  "%s" -> "%s" [%s];' % (ids[i], ids[i + 1], attrs))
    return lines


def build_tree(spec, theme, font):
    root = spec.get("root") or {}
    nodes = spec.get("nodes") or []
    if not nodes:
        raise SystemExit("tree 需要 nodes")
    lines = []
    rid = "ROOT"
    lines.append('  "%s" [label=<%s>, fillcolor="%s"];' % (
        rid,
        '<b>%s</b>%s' % (wrap(root.get("label", "根"), 14),
                         ('<br/><font point-size="%d" color="%s">%s</font>'
                          % (NOTE_FONT, theme["muted"], esc(root.get("note", ""))))
                         if root.get("note") else ""),
        theme["root"]))
    for n in nodes:
        label = '<b>%s</b>' % wrap_esc(n.get("label", n["id"]), 14)
        if n.get("note"):
            label += '<br/><font point-size="%d" color="%s">%s</font>' % (
                NOTE_FONT, theme["muted"], wrap_esc(n["note"], 16))
        lines.append('  "%s" [label=<%s>, fillcolor="%s"];' % (
            n["id"], label, theme["group"] if n.get("rows") else theme["node"]))
        if n.get("rows"):
            rows = "".join('<tr><td align="left">%s　<font color="%s">%s</font></td></tr>'
                           % (esc(a), theme["muted"], esc(b)) for a, b in n["rows"])
            lines[-1] = ('  "%s" [label=<<table border="0" cellborder="0" cellspacing="2">'
                         '<tr><td align="left"><b>%s</b></td></tr>%s</table>>, fillcolor="%s"];'
                         % (n["id"], wrap_esc(n["label"], 14), rows, theme["group"]))
    for n in nodes:
        parent = n.get("parent")
        if isinstance(parent, str) and parent.strip().lower() == "root":
            # 显式写 "parent": "root" 是常见误用：它不是真实节点 id，
            # 直接并入隐式根，避免多画一个名为 root 的孤立节点。
            lines.append('  "%s" -> "%s";' % (rid, n["id"]))
        elif parent:
            lines.append('  "%s" -> "%s";' % (parent, n["id"]))
        elif parent is None and spec.get("implicit_root", True):
            lines.append('  "%s" -> "%s";' % (rid, n["id"]))
    return lines


def build_compare(spec, theme, font):
    columns = spec.get("columns") or []
    rows = spec.get("rows") or []
    if not columns or len(columns) < 2:
        raise SystemExit("compare 需要 columns（≥2 列）")
    head = str(columns[0]).strip()
    dim_col = head in ("维度", "对比项", "项目", "指标", "项")
    max_cols = 4 if dim_col else 3
    if len(columns) > max_cols:
        raise SystemExit("compare 最多 %d 列（首列为「维度」时最多 1+3 列，手机一屏放不下）；请拆成两张图"
                         % max_cols)
    table = ('<<table border="0" cellborder="1" cellspacing="0" cellpadding="6">%s%s</table>>'
             % (html_rows([columns], theme, header=True), html_rows(rows, theme)))
    return ['  "T" [shape=plaintext, label=%s];' % table]


def build_timeline(spec, theme, font):
    stages = spec.get("stages") or []
    if not stages:
        raise SystemExit("timeline 需要 stages")
    lines = []
    prev = None
    for i, st in enumerate(stages):
        nid = "T%d" % i
        label = '<b>%s</b><br/><font point-size="%d">%s</font>' % (
            wrap_esc(st.get("label", ""), 10), NOTE_FONT, wrap_esc(st.get("text", ""), 20))
        lines.append('  "%s" [label=<%s>, fillcolor="%s"];' % (nid, label, theme["node"]))
        if prev:
            lines.append('  "%s" -> "%s" [arrowhead=normal, color="%s"];' % (prev, nid, theme["edge"]))
        prev = nid
    return lines


BUILDERS = {
    "flow": build_flow,
    "chain": build_flow,
    "tree": build_tree,
    "compare": build_compare,
    "timeline": build_timeline,
}


def build_dot(spec, theme_name, font):
    theme = THEMES[theme_name]
    kind = spec.get("type", "flow")
    if kind not in BUILDERS:
        raise SystemExit("type 只能是 %s" % " / ".join(sorted(BUILDERS)))
    rankdir = spec.get("rankdir", "TB")
    if rankdir != "TB" and not spec.get("allow_landscape"):
        print("WARN 默认竖排更适合手机；真要做横版请加 \"allow_landscape\": true",
              file=sys.stderr)
    head = [
        "digraph concept {",
        '  graph [rankdir=%s, bgcolor="%s", pad="0.30", nodesep="%s", ranksep="0.40",'
        ' fontname="%s", label="", labelloc="t"];'
        % (rankdir, theme["bg"], "0.16" if kind == "tree" else "0.28", font),
        '  node [shape=box, style="rounded,filled", fontname="%s", fontsize=%d,'
        ' color="%s", fillcolor="%s", margin="0.12,0.08"];'
        % (font, NODE_FONT, theme["node_border"], theme["node"]),
        '  edge [color="%s", penwidth=1.2, arrowhead=normal, arrowsize=0.7,'
        ' fontname="%s", fontsize=%d];' % (theme["edge"], font, EDGE_FONT),
        "",
    ]
    body = BUILDERS[kind](spec, theme, font)
    return "\n".join(head + body + ["}"])


def attach(cards_path, image, indexes, caption, origin="self"):
    with open(cards_path, encoding="utf-8") as f:
        data = json.load(f)
    cards = data.get("cards", [])
    total = len(cards)
    bad = [i for i in indexes if not (1 <= i <= total)]
    if bad:
        raise SystemExit("卡号越界：%s（共 %d 张），未写入" % (bad, total))
    cap = caption or ""
    if origin == "self" and not cap.startswith("自绘"):
        cap = "自绘：" + cap
    for i in indexes:
        c = cards[i - 1]
        c["image"] = image
        c["image_caption"] = cap
        c["image_origin"] = origin
    with open(cards_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    ratio = sum(1 for c in cards if c.get("image")) / max(1, total)
    print(json.dumps({"attached": len(indexes), "total": total,
                      "image_ratio": round(ratio, 3)}, ensure_ascii=False))
    return len(indexes)


def render_spec(args):
    """按 spec 渲图，返回 meta。"""
    if not args.out:
        raise SystemExit("缺少 --out")
    spec = json.load(open(args.spec, encoding="utf-8"))
    if args.theme:
        spec["theme"] = args.theme
    if args.rankdir:
        spec["rankdir"] = args.rankdir
    if args.cols:
        spec["cols"] = args.cols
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
    # 竖排图天然窄，200dpi 只有 400 多像素；提到最小宽度，避免手机放大发糊
    if size and size[0] < args.min_width:
        dpi = min(600, max(args.dpi, int(round(args.dpi * args.min_width / max(1, size[0])))))
        if dpi != args.dpi:
            dot_path = render(dot_src, args.out, dpi)
            size = image_size(args.out)

    # 超过手机安全线不要只报警：直接按比例降 dpi 重渲，保证一屏放得下
    if size and size[0] > WIDTH_LIMIT:
        fit_dpi = max(80, int(round(args.dpi * WIDTH_LIMIT / float(size[0]))))
        if fit_dpi < dpi:
            dot_path = render(dot_src, args.out, fit_dpi)
            size = image_size(args.out)
            dpi = fit_dpi

    warnings = []
    if font == "sans-serif":
        warnings.append("未找到中文字体，中文可能显示为方框；用 --font 指定")
    if size and size[0] > WIDTH_LIMIT:
        tip = "拆成两张图"
        if spec.get("type") == "tree" and len(spec.get("nodes") or []) > 4:
            tip = "tree 同级节点 >4 会横向铺开，改成 type=flow 竖排或拆成两层"
        warnings.append("已缩到安全线附近（当前宽 %dpx / 上限 %dpx）：%s"
                        % (size[0], WIDTH_LIMIT, tip))
    nodes = spec.get("nodes") or []
    if len(nodes) > NODE_LIMIT:
        warnings.append("节点 %d 个 > %d：拆成两张图" % (len(nodes), NODE_LIMIT))
    # 手机竖屏一屏约等于 1.1 倍宽；高宽比超过 1.5 就要滑很久
    if size and size[0] and size[1] > size[0] * 1.6:
        warnings.append("高 %dpx / 宽 %dpx，手机需多次滑动：加 \"cols\": 2 折成两列"
                        % (size[1], size[0]))

    meta = {"png": args.out, "dot": dot_path, "type": spec.get("type", "flow"),
            "theme": theme, "font": font, "dpi": dpi,
            "size": {"w": size[0], "h": size[1]} if size else None,
            "title": spec.get("title", ""), "warnings": warnings}
    with open(os.path.splitext(args.out)[0] + ".diagram.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def resolve_image_path(image, cards_path):
    """定位 --image：先按 cards.json 目录解析，再退回当前工作目录。"""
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
    ap.add_argument("--cols", type=int, default=None,
                    help="flow 折列数（2=蛇形两列，手机一屏更完整）；默认 7 节点以上自动 2")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--min-width", dest="min_width", type=int, default=900,
                    help="成图最小宽度（px）；不足自动提高 dpi 重渲染，保证手机不糊")
    ap.add_argument("--attach", metavar="CARDS_JSON", help="把图挂到现有 cards.json")
    ap.add_argument("--image", help="--attach 时写入的 image 路径")
    ap.add_argument("--cards", help="--attach 的卡号，1-based，逗号分隔")
    ap.add_argument("--caption", default="", help="图注（写清看什么）")
    ap.add_argument("--origin", default="self", choices=["self", "book", "code"])
    args = ap.parse_args()
    if not args.attach and not args.spec:
        raise SystemExit("--spec 必填；只有 --attach 挂已有图时可以省略")

    meta = None
    if args.attach:
        if not args.image or not args.cards:
            raise SystemExit("--attach 需要 --image 与 --cards")
        base = os.path.dirname(os.path.abspath(args.attach))
        if args.out:
            # 同一条命令既渲图又挂卡：先出图，再写回，避免「图上没生成就挂上去」
            meta = render_spec(args)
            stored_image = os.path.relpath(os.path.abspath(meta["png"]), base)
        else:
            png = resolve_image_path(args.image, args.attach)
            if not png:
                raise SystemExit(
                    "--attach 找不到图：%s；请在同一条命令里加 --out 先渲图，"
                    "或先把图放到该路径" % args.image)
            # 统一存成相对 cards.json 的路径，换目录后仍能定位
            stored_image = os.path.relpath(png, base)
        idx = [int(x) for x in args.cards.split(",") if x.strip()]
        attach(args.attach, stored_image, idx, args.caption, args.origin)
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
