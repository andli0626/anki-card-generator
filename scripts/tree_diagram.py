#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tree_diagram.py —— 工程结构图生成器（目录树 / 模块分层 / 包结构 / 依赖方向）

把「一个工程的目录或模块怎么组织」画成可直接挂到 Anki 卡片的结构图。
输出 PNG（graphviz），同时写一份同名 .json 元数据，供 cards.json 引用与复盘。

两种用法
--------
1) 自动扫描（最省事，适合目录树）：
   python3 scripts/tree_diagram.py --from-dir <工程根> --depth 2 \
       --out img/01-repo-tree.png --title "工程目录"

2) 声明式（适合模块分层 / 包结构 / 想把关键文件写进图里）：
   写 tree.json：
   {
     "title": "war 内部结构",
     "theme": "paper",
     "root": {"label": "epoint-igs-web", "note": "war · 唯一部署单元"},
     "nodes": [
       {"id": "java", "parent": "ROOT", "label": "src/main/java",
        "note": "仅 4 个类"},
       {"id": "res", "parent": "ROOT", "label": "src/main/resources",
        "rows": [["jdbc.properties", "主库连接"], ["jws.properties", "功能开关"]]},
       {"id": "web", "parent": "ROOT", "label": "src/main/webapp",
        "rows": [["igs/", "业务前端 25 个子目录"], ["WEB-INF/web.xml", "装配总入口"]]}
     ]
   }
   python3 scripts/tree_diagram.py --spec tree.json --out img/02-war-tree.png

   有 parent 的节点按父子连线；没有 parent 的节点平铺在根下。

挂卡辅助
--------
   python3 scripts/tree_diagram.py --attach cards.json \
       --image img/02-war-tree.png --cards 3,7,11 --caption "看三个分支与关键文件"

   —— 只改 cards.json 里指定卡号的 image/image_caption，不动其它字段；
      卡号是 1-based，与卡片总表顺序一致。

依赖：graphviz 的 dot（brew install graphviz）。中文缺字时用 --font 指定本机字体。
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections import OrderedDict

SKIP_DIRS = {
    ".git", ".svn", ".idea", ".mvn", "target", "node_modules", "__pycache__",
    "dist", "build", ".gradle", ".settings", "logs", "tmp", ".DS_Store",
}

# 结构性外壳目录：扫描时直接跳过，避免每个模块都挂一个 src/ 叶子节点
COLLAPSE_DIRS = {"src", "main", "java", ".venv"}

THEMES = {
    "paper": {  # 与卡片 paper 样式同色系
        "bg": "#FBF8F1", "node": "#FFFDF7", "node_border": "#B9A88C",
        "root": "#E8E2D2", "group": "#EFE7D6", "edge": "#8C7A5E",
        "muted": "#7A6A50",
    },
    "classic": {
        "bg": "#FFFFFF", "node": "#F7FAFF", "node_border": "#9DB2CE",
        "root": "#DCE6F5", "group": "#E8F0FB", "edge": "#5B7392",
        "muted": "#5B7392",
    },
    "code": {
        "bg": "#0D1117", "node": "#161B22", "node_border": "#3D444D",
        "root": "#21262D", "group": "#1B222B", "edge": "#8B949E",
        "muted": "#8B949E",
    },
}

FONT_CANDIDATES = [
    ("PingFang SC", "/System/Library/Fonts/PingFang.ttc"),
    ("Hiragino Sans GB", "/System/Library/Fonts/Hiragino Sans GB.ttc"),
    ("Songti SC", "/System/Library/Fonts/Supplemental/Songti.ttc"),
    ("Noto Sans CJK SC", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    ("Source Han Sans SC", "/usr/share/fonts/truetype/adobe-source-han-sans/SourceHanSansSC-Regular.otf"),
    ("WenQuanYi Zen Hei", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
]


# ---------------------------------------------------------------- 基础工具
def die(msg, code=2):
    print("错误：" + msg, file=sys.stderr)
    sys.exit(code)


def check_dot():
    if not shutil.which("dot"):
        die("未找到 graphviz 的 dot 命令。macOS 执行 brew install graphviz；"
            "Ubuntu 执行 sudo apt install graphviz。")
    try:
        subprocess.run(["dot", "-V"], capture_output=True, check=True)
    except subprocess.CalledProcessError:
        die("dot 存在但无法执行，请重装 graphviz。")


def pick_font(explicit=None):
    if explicit:
        return explicit
    for name, path in FONT_CANDIDATES:
        if os.path.exists(path):
            return name
    return "sans-serif"


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def html_rows(rows, theme):
    """rows: [[左, 右], ...] → graphviz HTML 表格行"""
    out = []
    for left, right in rows:
        out.append(
            '<tr><td align="left">%s%s</td></tr>' % (
                esc(left),
                ('　<font color="%s">%s</font>' % (theme["muted"], esc(right))) if right else "",
            )
        )
    return "".join(out)


def node_label(label, note=None, rows=None, theme=None, point=11):
    """生成 HTML-like label；有 rows 就排成表，否则两行（主标题 + 弱化注释）"""
    if rows:
        body = '<tr><td align="left"><b>%s</b></td></tr>%s' % (esc(label), html_rows(rows, theme))
        return "<<table border=\"0\" cellborder=\"0\" cellspacing=\"3\">%s</table>>" % body
    parts = ["<b>%s</b>" % esc(label)]
    if note:
        parts.append('<br/><font point-size="%d">%s</font>' % (point, esc(note)))
    return "<%s>" % "".join(parts)


def count_java(path):
    n = 0
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        n += sum(1 for f in files if f.endswith(".java"))
    return n


def count_children(path):
    try:
        return len([d for d in os.listdir(path) if os.path.isdir(os.path.join(path, d))
                    and d not in SKIP_DIRS])
    except OSError:
        return 0


# ---------------------------------------------------------------- 自动扫描
def entry_note(path, annotate_java=True):
    bits = []
    jn = count_java(path) if annotate_java else 0
    if jn:
        bits.append("java %d" % jn)
    try:
        total = len([x for x in os.listdir(path) if x not in SKIP_DIRS and x != ".DS_Store"])
    except OSError:
        total = 0
    if total:
        bits.append("%d 项" % total)
    return " · ".join(bits) or "空"


def scan_tree(root, depth, expand=(), annotate_java=True):
    """返回 (nodes, edges)；src/main/java 这类外壳目录自动跳过"""
    nodes = OrderedDict()
    edges = []
    root = os.path.abspath(root)
    root_name = os.path.basename(root.rstrip("/")) or root

    def rel(p):
        return os.path.relpath(p, root).replace(os.sep, "/")

    nodes["ROOT"] = {"label": root_name, "note": "根目录", "root": True}

    def walk(path, level):
        if level > depth:
            return
        try:
            entries = sorted(
                [d for d in os.listdir(path)
                 if os.path.isdir(os.path.join(path, d)) and d not in SKIP_DIRS],
                key=lambda x: (not x.startswith("."), x.lower()),
            )
        except OSError:
            return
        parent = "ROOT" if path == root else rel(path)
        visible = [d for d in entries if d not in COLLAPSE_DIRS]
        for name in visible:
            child = os.path.join(path, name)
            nid = rel(child)
            meta = {"label": name + "/", "note": entry_note(child, annotate_java)}
            if name in expand or nid in expand:
                kids = [d for d in sorted(os.listdir(child))
                        if os.path.isdir(os.path.join(child, d)) and d not in SKIP_DIRS]
                if kids:
                    meta["rows"] = [[k + "/", entry_note(os.path.join(child, k), annotate_java)]
                                    for k in kids]
            nodes[nid] = meta
            edges.append((parent, nid))
            if "rows" not in meta:      # 已用表格展开的目录不再画子节点，避免重复
                walk(child, level + 1)

    walk(root, 1)
    return nodes, edges


# ---------------------------------------------------------------- 生成 dot
def build_dot(nodes, edges, title, theme_name, font, rankdir="LR",
              note_size=11, node_size=15):
    theme = THEMES[theme_name]
    lines = [
        "digraph tree {",
        '  graph [rankdir=%s, bgcolor="%s", pad="0.45", nodesep="0.35", ranksep="0.85",'
        ' fontname="%s", label="", labelloc="t"];' % (rankdir, theme["bg"], font),
        '  node [shape=box, style="rounded,filled", fontname="%s", fontsize=%d,'
        ' color="%s", fillcolor="%s", margin="0.18,0.12"];'
        % (font, node_size, theme["node_border"], theme["node"]),
        '  edge [color="%s", penwidth=1.2, arrowhead=none];' % theme["edge"],
        "",
    ]
    for nid, meta in nodes.items():
        fill = theme["root"] if meta.get("root") else (
            theme["group"] if meta.get("rows") else theme["node"])
        label = node_label(meta.get("label", nid), meta.get("note", ""),
                           meta.get("rows"), theme, note_size)
        lines.append('  "%s" [label=%s, fillcolor="%s"];' % (nid, label, fill))
    for a, b in edges:
        lines.append('  "%s" -> "%s";' % (a, b))
    lines.append("}")
    return "\n".join(lines)


def render(dot_src, out_png, dpi=200):
    dot_path = out_png + ".dot"
    with open(dot_path, "w", encoding="utf-8") as f:
        f.write(dot_src)
    cmd = ["dot", "-Tpng", "-Gdpi=%d" % dpi, dot_path, "-o", out_png]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        die("dot 渲染失败：\n" + (proc.stderr or proc.stdout))
    return dot_path


def image_size(path):
    """读取 PNG 像素尺寸（跨平台）：PNG IHDR 直读 → Pillow → macOS sips。

    此前只调 macOS 的 sips，在 Linux/Windows 上恒返回 None，
    导致 code_diagram / concept_diagram / tree_diagram 的超宽缩放与尺寸元数据失效。
    """
    try:
        import struct
        with open(path, "rb") as f:
            head = f.read(24)
        if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
            return struct.unpack(">II", head[16:24])
    except Exception:
        pass
    try:
        from PIL import Image
        with Image.open(path) as im:
            return int(im.size[0]), int(im.size[1])
    except Exception:
        pass
    try:
        out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", path],
                             capture_output=True, text=True).stdout
        w = re.search(r"pixelWidth: (\d+)", out)
        h = re.search(r"pixelHeight: (\d+)", out)
        if w and h:
            return int(w.group(1)), int(h.group(1))
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- 挂卡
def attach_cards(cards_path, image, indexes, caption=None, group=None):
    with open(cards_path, encoding="utf-8") as f:
        data = json.load(f)
    cards = data.get("cards", [])
    total = len(cards)
    hit, miss = 0, []
    for idx in indexes:
        if not (1 <= idx <= total):
            miss.append(idx)
            continue
        card = cards[idx - 1]
        card["image"] = image
        if caption:
            card["image_caption"] = caption
        if group:
            card["group"] = group
        hit += 1
    with open(cards_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    ratio = sum(1 for c in cards if c.get("image")) / max(total, 1)
    print(json.dumps({"attached": hit, "out_of_range": miss, "total": total,
                      "image_ratio": round(ratio, 3)}, ensure_ascii=False))
    return hit


# ---------------------------------------------------------------- 输出 mermaid
def to_mermaid(nodes, edges):
    lines = ["graph LR"]
    for nid, meta in nodes.items():
        text = str(meta.get("label", nid)).replace('"', "'")
        if meta.get("note"):
            text += "<br/><small>%s</small>" % str(meta["note"]).replace('"', "'")
        lines.append('  %s["%s"]' % (re.sub(r"\W", "_", nid) or "root", text))
    for a, b in edges:
        lines.append("  %s --> %s" % (re.sub(r"\W", "_", a), re.sub(r"\W", "_", b)))
    return "\n".join(lines)


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser(description="工程结构图生成器（graphviz）")
    ap.add_argument("--from-dir", help="自动扫描该目录生成目录树")
    ap.add_argument("--spec", help="声明式 JSON 描述文件")
    ap.add_argument("--out", help="输出 PNG 路径（--attach 模式下可省略）")
    ap.add_argument("--title", default="", help="图标题（自动扫描模式用目录名）")
    ap.add_argument("--depth", type=int, default=2, help="自动扫描层数，默认 2")
    ap.add_argument("--expand", default="", help="自动扫描时要展开子目录的目录名，逗号分隔")
    ap.add_argument("--theme", default="paper", choices=sorted(THEMES), help="配色，默认 paper")
    ap.add_argument("--font", default=None, help="中文字体名，缺字时显式指定")
    ap.add_argument("--rankdir", default="LR", choices=["LR", "TB"], help="布局方向")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--no-java-count", action="store_true", help="自动扫描时不统计 java 文件")
    ap.add_argument("--mermaid", action="store_true", help="额外输出同名 .mmd（可贴 Markdown）")
    ap.add_argument("--attach", metavar="CARDS_JSON", help="把图挂到现有 cards.json 的指定卡上")
    ap.add_argument("--image", help="--attach 时写入 cards.json 的 image 相对路径")
    ap.add_argument("--cards", help="--attach 时的卡号，1-based，逗号分隔")
    ap.add_argument("--caption", default="", help="--attach 时的图注（写清看什么）")
    ap.add_argument("--group", default="", help="--attach 时可选，改写这些卡的 group")
    args = ap.parse_args()

    if args.attach:
        if not args.image or not args.cards:
            die("--attach 需要同时给 --image 与 --cards")
        idx = [int(x) for x in args.cards.split(",") if x.strip()]
        attach_cards(args.attach, args.image, idx, args.caption or None, args.group or None)
        return

    if not args.out:
        die("缺少 --out（或在 --attach 模式下省略）")
    check_dot()
    font = pick_font(args.font)
    title = args.title

    if args.from_dir:
        root = args.from_dir
        if not os.path.isdir(root):
            die("目录不存在：%s" % root)
        expand = [x.strip() for x in args.expand.split(",") if x.strip()]
        nodes, edges = scan_tree(root, args.depth, expand, not args.no_java_count)
        title = title or (os.path.basename(os.path.abspath(root.rstrip("/"))) + " 目录结构")
    elif args.spec:
        with open(args.spec, encoding="utf-8") as f:
            spec = json.load(f)
        theme_name = args.theme if args.theme != "paper" else spec.get("theme", "paper")
        args.theme = theme_name
        rankdir = spec.get("rankdir", args.rankdir)
        args.rankdir = rankdir
        nodes, edges = OrderedDict(), []
        root = spec.get("root") or {"label": "root"}
        nodes["ROOT"] = dict(root, root=True)
        for n in spec.get("nodes", []):
            nid = n["id"]
            nodes[nid] = {k: v for k, v in n.items() if k not in ("id", "parent")}
            parent = n.get("parent", "ROOT")
            edges.append((parent, nid))
        title = title or spec.get("title", "")
    else:
        die("需要 --from-dir 或 --spec")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    dot_src = build_dot(nodes, edges, title, args.theme, font, args.rankdir)
    dot_path = render(dot_src, args.out, args.dpi)

    meta = {
        "png": args.out, "dot": dot_path, "theme": args.theme, "font": font,
        "rankdir": args.rankdir, "title": title,
        "nodes": list(nodes.keys()), "edges": [list(e) for e in edges],
    }
    size = image_size(args.out)
    if size:
        meta["size"] = {"w": size[0], "h": size[1]}
    with open(os.path.splitext(args.out)[0] + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)

    if args.mermaid:
        with open(os.path.splitext(args.out)[0] + ".mmd", "w", encoding="utf-8") as f:
            f.write(to_mermaid(nodes, edges))

    print(json.dumps({
        "png": args.out, "nodes": len(nodes), "edges": len(edges),
        "size": meta.get("size"), "font": font,
        "warning": None if font != "sans-serif" else "未找到中文字体，中文可能显示为方框；用 --font 指定",
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
