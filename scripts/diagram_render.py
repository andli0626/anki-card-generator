#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""diagram_render.py —— 非 AI 确定性绘图后端（draw.io / archify / Pillow 兜底）

用途：给 Anki 卡片与专题总览图提供 0 积分、离线可复现的配图渲染，不调用任何文生图模型。

后端与优先级（由 card_illustration.py 组合调用）：
  1. drawio   —— 脚本生成 .drawio XML（纸感配色、固定坐标模板）→ draw.io CLI 无头导出 PNG，约 3 秒；
  2. archify  —— 把紧凑 JSON spec 映射为 archify candidate → `export-svg` 出纯 SVG → 极简 HTML +
                无头 Chrome 截图成 PNG（仅截画布，不带 Viewer 工具栏/节点索引），约 4～5 秒；
  3. pillow   —— 无 draw.io / archify / Chrome 时的内置兜底（复用 card_illustration.render_topic_png）。

约束（踩坑固化）：
  - draw.io XML 的每条边 source/target 都必须指向已存在的节点 ID，否则 draw.io 退出码 0 但边静默消失；
    写完后必须过 validate_drawio_xml()。
  - 节点换行用 <br/>，不是 \\n（html=1 下 \\n 会被吞掉）。
  - archify 的 SVG 含 CSS 变量（var(--...)），不能用 rsvg-convert 光栅化（会变黑块丢字），必须走浏览器。
  - archify 的 visual-check 是整页截图（含工具栏与 Node index），不能直接挂卡；只截纯 SVG。
  - 离线优先：缺工具只报明确原因并降级，不擅自安装软件、不联网。

CLI（供单独排查或直接出图；主流程通常经 card_illustration.py 调用）：
  python3 scripts/diagram_render.py doctor [--json]
  python3 scripts/diagram_render.py topic --spec overview.json --out topic.png [--source topic.drawio]
  python3 scripts/diagram_render.py archify --type workflow --spec wf.json --out wf.png
"""

import argparse
import html
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

DRAWIO_TIMEOUT = 45
ARCHIFY_TIMEOUT = 90


def _env_timeout(name, default):
    try:
        v = float(os.environ.get(name) or default)
        return v if v > 0 else default
    except ValueError:
        return default


# 允许用环境变量调大/调小（ARCHIFY 实测冷启动 validate + export 各约 40s，45s 会偶发超时）
ARCHIFY_TIMEOUT = _env_timeout("ANKI_ARCHIFY_TIMEOUT", ARCHIFY_TIMEOUT)
DRAWIO_TIMEOUT = _env_timeout("ANKI_DRAWIO_TIMEOUT", DRAWIO_TIMEOUT)
CHROME_TIMEOUT = _env_timeout("ANKI_CHROME_TIMEOUT", 45)


def _kill_process_group(proc):
    """杀掉子进程整组（start_new_session 后 pgid == pid），避免 node / 无头 Chrome 孙进程残留。"""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def run_cmd(cmd, timeout, cwd=None, env=None):
    """带超时的子进程执行（替代 subprocess.run）；超时或结束后清理整个进程组。"""
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc)
        try:
            out, err = proc.communicate(timeout=3)
        except Exception:
            out, err = "", ""
        raise subprocess.TimeoutExpired(cmd, timeout, output=out, stderr=err)
    finally:
        _kill_process_group(proc)  # 正常退出后也兜底清理组内残留孙进程
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)

# 纸感色板（与 anki-card-generator paper 样式同色系）
PAPER = {
    "bg": "#FBF8F1", "ink": "#1B2A41", "muted": "#7A6A50",
    "center_fill": "#F2E8D5", "center_line": "#8C6D2F",
    "card_fills": ["#EEF3FA", "#F7F1E3", "#EAF5EE", "#FBECEF", "#F2EEF9", "#EBF4F7"],
    "card_lines": ["#3B6EA5", "#B08D3E", "#3E8E62", "#C05A6B", "#7A5FA8", "#3F7F8C"],
}
FONT_FAMILY = "PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, sans-serif"


# ---------------------------------------------------------------- 后端探测

def which_drawio():
    """返回 draw.io CLI 可执行文件的绝对路径，找不到返回 None（只探测，不启动）。"""
    env = os.environ.get("DRAWIO_BIN")
    if env and os.path.isfile(env):
        return env
    for name in ("drawio", "draw.io"):
        p = shutil.which(name)
        if p:
            return p
    cands = [
        "/Applications/draw.io.app/Contents/MacOS/draw.io",
        os.path.expandvars(r"%ProgramFiles%\draw.io\draw.io.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\draw.io\draw.io.exe"),
        "/opt/drawio/drawio",
        "/usr/bin/drawio",
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def which_graphviz():
    return shutil.which("dot")


def which_chrome():
    """返回可用于无头截图的 Chrome/Chromium 路径。"""
    env = os.environ.get("CHROME_BIN")
    if env and os.path.isfile(env):
        return env
    cands = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    ]
    for c in cands:
        if os.path.isfile(c):
            return c
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                 "microsoft-edge", "msedge"):
        p = shutil.which(name)
        if p:
            return p
    return None


def _archify_supports_svg(path):
    """只认带 export-svg 命令的 archify 版本（旧版无此命令，无法纯 SVG 截图）。"""
    try:
        src = (path / "bin" / "archify.mjs").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return "export-svg" in src


def find_archify():
    """定位可用的 archify 技能目录（含 bin/archify.mjs 且支持 export-svg），找不到返回 None。"""
    home = Path.home()
    cands = []
    env = os.environ.get("ARCHIFY_HOME")
    if env:
        cands.append(Path(env).expanduser())
    # 同技能根并排（安装在 .user_skills 时即 .user_skills/archify）
    cands.append(Path(__file__).resolve().parent.parent.parent / "archify")
    cands += [
        home / ".user_skills" / "archify",
        home / "DoubaoWork" / "skills" / "archify",
        home / ".claude" / "skills" / "archify",
        home / ".codex" / "skills" / "archify",
        home / ".agents" / "skills" / "archify",
        home / ".workbuddy" / "skills" / "archify",
    ]
    # 豆包工作区运行副本（路径形如 .../DoubaoWork/<账号>/.doubaowork/agent_mode/workspace/.user_skills）
    base = home / "Library" / "Application Support" / "DoubaoWork"
    try:
        if base.is_dir():
            cands += sorted(base.glob("*/*/agent_mode/workspace/.user_skills/archify"))
    except OSError:
        pass
    for c in cands:
        try:
            if (c / "bin" / "archify.mjs").is_file() and _archify_supports_svg(c):
                return str(c.resolve())
        except OSError:
            continue
    return None


def _drawio_skill_ok(path):
    return (path / "scripts" / "diagramctl.py").is_file() and (path / "scripts" / "validate.py").is_file()


def find_drawio_skill():
    """定位 drawio-skill 技能目录（含 scripts/diagramctl.py 与 scripts/validate.py），找不到返回 None。"""
    home = Path.home()
    cands = []
    env = os.environ.get("DRAWIO_SKILL_HOME")
    if env:
        cands.append(Path(env).expanduser())
    # 同技能根并排（安装在 .user_skills 时即 .user_skills/drawio-skill）
    cands.append(Path(__file__).resolve().parent.parent.parent / "drawio-skill")
    cands += [
        home / ".user_skills" / "drawio-skill",
        home / "DoubaoWork" / "skills" / "drawio-skill",
        home / ".agents" / "skills" / "drawio-skill",
        home / ".claude" / "skills" / "drawio-skill",
        home / ".codex" / "skills" / "drawio-skill",
        home / ".workbuddy" / "skills" / "drawio-skill",
    ]
    # 豆包工作区运行副本（路径形如 .../DoubaoWork/<账号>/.doubaowork/agent_mode/workspace/.user_skills）
    base = home / "Library" / "Application Support" / "DoubaoWork"
    try:
        if base.is_dir():
            cands += sorted(base.glob("*/*/agent_mode/workspace/.user_skills/drawio-skill"))
    except OSError:
        pass
    for c in cands:
        try:
            if _drawio_skill_ok(c):
                return str(c.resolve())
        except OSError:
            continue
    return None


def _has_pil():
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


def detect_backends():
    archify = find_archify()
    return {
        "drawio": which_drawio(),
        "drawio_skill": find_drawio_skill(),
        "graphviz": which_graphviz(),
        "archify": archify,
        "node": shutil.which("node"),
        "chrome": which_chrome(),
        "pillow": _has_pil(),
    }


# ---------------------------------------------------------------- draw.io：XML 生成与导出

def _esc(text):
    """XML 属性转义；换行写进 HTML 的 <br/>（属性内需整体转义成 &lt;br/&gt;，XML 解析后即 <br/>）。"""
    s = str(text or "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = html.escape(s, quote=True)
    return s.replace("\n", "&lt;br/&gt;")


def _topic_positions(n):
    """在 800×600 逻辑画布上给 n 个板块卡片分配坐标（中心 260×84 在 (270,258)）。"""
    table = {
        1: [(290, 60)],
        2: [(40, 259), (540, 259)],
        3: [(40, 60), (540, 60), (290, 478)],
        4: [(40, 60), (540, 60), (40, 470), (540, 470)],
        5: [(40, 45), (540, 45), (290, 22), (40, 478), (540, 478)],
        6: [(40, 30), (540, 30), (290, 15), (40, 480), (540, 480), (290, 500)],
    }
    return table.get(n) or table[6]


def build_topic_drawio(spec, theme="paper"):
    """把专题总览 spec 转成 draw.io XML 字符串。

    spec: {"title": str, "subtitle": str(可选), "sections": [{"label": str, "items": [str, ...]}, ...]}
    返回 (xml_text, texts)：texts 是画进图里的全部文字（供防剧透检查）。
    """
    pal = PAPER
    title = str(spec.get("title") or "知识专题").strip()
    subtitle = str(spec.get("subtitle") or "").strip()
    sections = [s for s in (spec.get("sections") or []) if isinstance(s, dict) and str(s.get("label") or "").strip()][:6]
    if not sections:
        sections = [{"label": "核心主题", "items": []}]
    pos = _topic_positions(len(sections))

    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    texts = [title, subtitle]

    def vertex(cid, value, x, y, w, h, fill, stroke, size, bold=True):
        style = ("rounded=1;whiteSpace=wrap;html=1;arcSize=14;"
                 "fillColor=%s;strokeColor=%s;strokeWidth=2;fontColor=%s;"
                 "fontSize=%d;fontFamily=%s;verticalAlign=middle;" % (fill, stroke, pal["ink"], size, FONT_FAMILY))
        if bold:
            style += "fontStyle=1;"
        cells.append('<mxCell id="%s" value="%s" style="%s" vertex="1" parent="1">'
                     '<mxGeometry x="%d" y="%d" width="%d" height="%d" as="geometry"/></mxCell>'
                     % (cid, _esc(value), style, x, y, w, h))

    # 中心标题节点
    center_value = title
    if subtitle:
        center_value = "%s\n%s" % (title, subtitle)
        texts.append(subtitle)
    vertex("ncenter", center_value, 270, 258, 260, 84, pal["center_fill"], pal["center_line"], 22)

    # 板块卡片节点 + 中心放射连线
    for i, sec in enumerate(sections):
        label = str(sec.get("label") or "").strip()
        items = [str(x).strip() for x in (sec.get("items") or []) if str(x).strip()][:2]
        texts.append(label)
        texts.extend(items)
        lines = [label]
        if items:
            lines.append(" · ".join(items))
        value = "\n".join(lines)
        x, y = pos[i]
        fill = pal["card_fills"][i % len(pal["card_fills"])]
        stroke = pal["card_lines"][i % len(pal["card_lines"])]
        vertex("n%d" % i, value, x, y, 220, 82, fill, stroke, 14, bold=True)
        edge_style = ("edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;"
                      "html=1;strokeColor=%s;strokeWidth=2;endArrow=open;endFill=0;" % stroke)
        cells.append('<mxCell id="e%d" value="" style="%s" edge="1" parent="1" '
                     'source="ncenter" target="n%d"><mxGeometry relative="1" as="geometry"/></mxCell>'
                     % (i, edge_style, i))

    xml = ('<mxfile host="app.diagrams.net"><diagram name="topic" id="anki-topic">'
           '<mxGraphModel dx="960" dy="600" grid="0" gridSize="10" guides="1" tooltips="1" '
           'connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="800" pageHeight="600" '
           'math="0" shadow="0" background="%s"><root>%s</root></mxGraphModel></diagram></mxfile>'
           % (pal["bg"], "".join(cells)))
    errors = validate_drawio_xml(xml)
    if errors:
        raise ValueError("drawio_xml_invalid: " + "; ".join(errors))
    return xml, texts


def validate_drawio_xml(xml):
    """检查 draw.io XML：边 source/target 必须指向存在的节点；返回错误列表。"""
    errors = []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        return ["XML 解析失败：%s" % e]
    cells = list(root.iter("mxCell"))
    by_id = {c.get("id"): c for c in cells if c.get("id")}
    vertices = {c.get("id") for c in cells if c.get("vertex") == "1"}
    for c in cells:
        if c.get("edge") == "1":
            for end in ("source", "target"):
                ref = c.get(end)
                if ref is not None and ref not in vertices:
                    errors.append("边 %s 的 %s=%s 不存在" % (c.get("id"), end, ref))
            geom = c.find("mxGeometry")
            if geom is None:
                errors.append("边 %s 缺少 mxGeometry" % c.get("id"))
    for c in cells:
        if c.get("id") in ("0", "1"):
            continue
    if "0" not in by_id or "1" not in by_id:
        errors.append("缺少保留根节点 0 / 1")
    return errors


def export_drawio_png(drawio_bin, drawio_path, png_path, width=1200, theme="paper", timeout=DRAWIO_TIMEOUT):
    """用 draw.io CLI 无头导出 PNG（原子落盘：先写临时文件再替换）。"""
    if not drawio_bin:
        raise RuntimeError("drawio_unavailable: 未找到 draw.io CLI（brew install --cask drawio）")
    os.makedirs(os.path.dirname(os.path.abspath(png_path)) or ".", exist_ok=True)
    tmp_png = str(png_path) + ".tmp.png"
    if os.path.exists(tmp_png):
        os.remove(tmp_png)
    cmd = [drawio_bin, "-x", "-f", "png", "--width", str(int(width)), "-o", tmp_png, str(drawio_path)]
    try:
        proc = run_cmd(cmd, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("drawio_timeout: draw.io 导出超过 %ss" % timeout)
    except OSError as e:
        raise RuntimeError("drawio_exec_failed: %s" % e)
    if proc.returncode != 0 or not os.path.isfile(tmp_png) or os.path.getsize(tmp_png) < 100:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        raise RuntimeError("drawio_export_failed: rc=%s %s" % (proc.returncode, " | ".join(detail)))
    os.replace(tmp_png, png_path)
    return png_path


def render_topic_drawio(spec, out_png, source_path=None, width=1200, drawio_bin=None, theme="paper"):
    """生成 .drawio 源文件并导出 PNG。返回 meta（含 provider/source/texts）。"""
    drawio_bin = drawio_bin or which_drawio()
    if not drawio_bin:
        raise RuntimeError("drawio_unavailable: 未找到 draw.io CLI")
    xml, texts = build_topic_drawio(spec, theme=theme)
    out_png = str(out_png)
    os.makedirs(os.path.dirname(os.path.abspath(out_png)) or ".", exist_ok=True)
    source_path = str(source_path or (os.path.splitext(out_png)[0] + ".drawio"))
    os.makedirs(os.path.dirname(os.path.abspath(source_path)) or ".", exist_ok=True)
    with open(source_path, "w", encoding="utf-8") as f:
        f.write(xml)
    export_drawio_png(drawio_bin, source_path, out_png, width=width, theme=theme)
    return {"provider": "drawio", "png": out_png, "source": source_path, "texts": texts}


# ---------------------------------------------------------------- archify：候选 JSON 与纯 SVG 截图

ARCHIFY_TYPES = ("workflow", "sequence", "architecture", "tree", "lifecycle",
                 "erd", "class", "dataflow", "timeline")
ARCHIFY_COMPONENT_TYPES = {"frontend", "backend", "database", "cloud", "security", "messagebus", "external"}
_LIFECYCLE_TYPES = {"start", "active", "waiting", "decision", "success", "failure", "neutral", "external"}
_CLASS_KINDS = {"class", "abstract", "interface", "enum", "record"}


def _safe_id(text, prefix, seen):
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", str(text or "")).strip("-").lower() or prefix
    if not re.match(r"^[A-Za-z]", s):
        s = prefix + "-" + s
    base, n = s, 2
    while s in seen:
        s = "%s-%d" % (base, n)
        n += 1
    seen.add(s)
    return s


def build_archify_candidate(dtype, spec):
    """把紧凑 spec 或完整 archify candidate 规整成可导出 SVG 的 candidate 字典。

    完整 candidate：含 schema_version + diagram_type 的 dict，原样透传（只补 meta.output）。
    紧凑 spec：
      tree:        {"title","subtitle","nodes":[{"id","label","sublabel","parent"}]}
      workflow:    {"title","nodes":[{"id","label","sublabel","type","lane"}],"edges":[{"from","to","label"}]}
      sequence:    {"title","participants":[{"id","label","sublabel","type"}],
                    "messages":[{"from","to","label","variant"}]}
      architecture:{"title","components":[{"id","label","sublabel","type"}],"connections":[{"from","to","label"}]}
      lifecycle:   {"title","states":[{"id","label","type"}],"mainPath":[id...],"transitions":[{"from","to","label"}]}
      erd / class / dataflow / timeline: 直接传对应 archify candidate（含 schema_version）
    """
    if dtype not in ARCHIFY_TYPES:
        raise ValueError("不支持的 archify 类型：%s（可用：%s）" % (dtype, ", ".join(ARCHIFY_TYPES)))
    if isinstance(spec, dict) and spec.get("schema_version") is not None and spec.get("diagram_type"):
        cand = json.loads(json.dumps(spec))
        meta = cand.setdefault("meta", {})
        title = meta.get("title") or spec.get("title") or "示意图"
        meta["title"] = str(title)
        out = str(meta.get("output") or "diagram.html")
        if not out.endswith(".html"):
            out = "diagram.html"
        meta["output"] = Path(out).name
        return cand

    spec = spec if isinstance(spec, dict) else {}
    title = str(spec.get("title") or spec.get("topic") or "示意图").strip()
    meta = {"title": title, "output": "diagram.html"}
    if spec.get("subtitle"):
        meta["subtitle"] = str(spec["subtitle"])
    lg = spec.get("legend")
    if lg is False or lg == "hidden":
        meta["legend"] = {"mode": "hidden"}      # 中文卡片里英文图例是噪声，紧凑 spec 用 legend:false 关掉
    elif isinstance(lg, dict):
        meta["legend"] = lg

    if dtype == "tree":
        nodes = spec.get("nodes") or []
        if not nodes:
            raise ValueError("tree spec 需要 nodes（至少 1 个节点）")
        seen = set()
        out_nodes = []
        for n in nodes:
            nid = str(n.get("id") or _safe_id(n.get("label"), "n", seen))
            seen.add(nid)
            row = {"id": nid, "label": str(n.get("label") or nid)}
            if n.get("sublabel"):
                row["sublabel"] = str(n["sublabel"])
            if n.get("parent"):
                row["parent"] = str(n["parent"])
            out_nodes.append(row)
        return {"schema_version": 1, "diagram_type": "tree", "meta": meta, "nodes": out_nodes}

    if dtype == "workflow":
        nodes = spec.get("nodes") or []
        if not nodes:
            raise ValueError("workflow spec 需要 nodes（至少 1 个节点）")
        seen = set()
        lanes = []
        lane_ids = []
        for n in nodes:
            lid = str(n.get("lane") or "main")
            if lid not in lane_ids:
                lane_ids.append(lid)
        for lid in lane_ids:
            lanes.append({"id": lid, "label": str(spec.get("lane_labels", {}).get(lid) or lid)})
        col_by_lane = {}
        out_nodes = []
        for n in nodes:
            nid = str(n.get("id") or _safe_id(n.get("label"), "n", seen))
            seen.add(nid)
            lid = str(n.get("lane") or "main")
            col = n.get("col")
            if col is None:
                col = col_by_lane.get(lid, 0)
                col_by_lane[lid] = col + 1
            ntype = str(n.get("type") or "backend")
            if ntype not in ARCHIFY_COMPONENT_TYPES:
                ntype = "backend"
            row = {"id": nid, "lane": lid, "col": int(col), "type": ntype,
                   "label": str(n.get("label") or nid)}
            if n.get("sublabel"):
                row["sublabel"] = str(n["sublabel"])
            out_nodes.append(row)
        out_edges = []
        for i, e in enumerate(spec.get("edges") or []):
            if not e.get("from") or not e.get("to"):
                continue
            row = {"id": "e%d" % i, "from": str(e["from"]), "to": str(e["to"])}
            if e.get("label"):
                row["label"] = str(e["label"])
            out_edges.append(row)
        return {"schema_version": 2, "diagram_type": "workflow", "meta": meta,
                "lanes": lanes, "nodes": out_nodes, "edges": out_edges}

    if dtype == "sequence":
        parts = spec.get("participants") or []
        msgs = spec.get("messages") or []
        if not parts or not msgs:
            raise ValueError("sequence spec 需要 participants 与 messages")
        seen = set()
        out_parts = []
        for p in parts:
            if isinstance(p, str):
                p = {"id": p, "label": p}
            pid = str(p.get("id") or _safe_id(p.get("label"), "p", seen))
            seen.add(pid)
            ptype = str(p.get("type") or "backend")
            if ptype not in ARCHIFY_COMPONENT_TYPES:
                ptype = "backend"
            row = {"id": pid, "type": ptype, "label": str(p.get("label") or pid)}
            if p.get("sublabel"):
                row["sublabel"] = str(p["sublabel"])
            out_parts.append(row)
        known = {p["id"] for p in out_parts}
        out_msgs = []
        y = 160
        for i, m in enumerate(msgs):
            if m.get("from") not in known or m.get("to") not in known:
                raise ValueError("sequence messages 引用了不存在的 participant：%s → %s"
                                 % (m.get("from"), m.get("to")))
            row = {"id": "m%d" % i, "from": str(m["from"]), "to": str(m["to"]),
                   "y": int(m.get("y") or y), "label": str(m.get("label") or "")}
            if m.get("variant"):
                row["variant"] = str(m["variant"])
            out_msgs.append(row)
            y += 32
        return {"schema_version": 1, "diagram_type": "sequence", "meta": meta,
                "participants": out_parts, "messages": out_msgs}

    if dtype == "architecture":
        comps = spec.get("components") or []
        if not comps:
            raise ValueError("architecture spec 需要 components")
        seen = set()
        out_comps = []
        for i, c in enumerate(comps):
            cid = str(c.get("id") or _safe_id(c.get("label"), "c", seen))
            seen.add(cid)
            ctype = str(c.get("type") or "backend")
            if ctype not in ARCHIFY_COMPONENT_TYPES:
                ctype = "backend"
            row = {"id": cid, "type": ctype, "label": str(c.get("label") or cid)}
            if c.get("sublabel"):
                row["sublabel"] = str(c["sublabel"])
            out_comps.append(row)
        out_conns = []
        for i, e in enumerate(spec.get("connections") or spec.get("edges") or []):
            if not e.get("from") or not e.get("to"):
                continue
            row = {"id": "c%d" % i, "from": str(e["from"]), "to": str(e["to"])}
            if e.get("label"):
                row["label"] = str(e["label"])
            out_conns.append(row)
        return {"schema_version": 1, "diagram_type": "architecture", "meta": meta,
                "layout": {"mode": "auto"}, "components": out_comps, "connections": out_conns}

    if dtype == "lifecycle":
        states = spec.get("states") or []
        if not states:
            raise ValueError("lifecycle spec 需要 states")
        seen = set()
        out_states = []
        for s in states:
            sid = str(s.get("id") or _safe_id(s.get("label"), "s", seen))
            seen.add(sid)
            st = str(s.get("type") or "active")
            if st not in _LIFECYCLE_TYPES:
                st = "active"
            row = {"id": sid, "type": st, "label": str(s.get("label") or sid)}
            if s.get("sublabel"):
                row["sublabel"] = str(s["sublabel"])
            out_states.append(row)
        main_path = [str(x) for x in (spec.get("mainPath") or [])]
        trans = []
        for i, t in enumerate(spec.get("transitions") or []):
            if not t.get("from") or not t.get("to"):
                continue
            row = {"id": "t%d" % i, "from": str(t["from"]), "to": str(t["to"])}
            if t.get("label"):
                row["label"] = str(t["label"])
            trans.append(row)
        return {"schema_version": 3, "diagram_type": "lifecycle", "meta": meta,
                "mainPath": main_path, "states": out_states, "transitions": trans}

    raise ValueError("%s 类型需要直接提供 archify 格式 candidate JSON（含 schema_version 与 diagram_type）" % dtype)


def _svg_size(svg_text):
    m = re.search(r"<svg\b[^>]*>", svg_text)
    tag = m.group(0) if m else ""
    vb = re.search(r'viewBox="([^"]+)"', tag)
    if vb:
        nums = re.split(r"[\s,]+", vb.group(1).strip())
        if len(nums) == 4:
            try:
                return abs(float(nums[2])), abs(float(nums[3]))
            except ValueError:
                pass
    w = re.search(r'\bwidth="([\d.]+)', tag)
    h = re.search(r'\bheight="([\d.]+)', tag)
    if w and h:
        return float(w.group(1)), float(h.group(1))
    return 1080.0, 600.0


def _screenshot_local_html(chrome_bin, html_path, out_png, width, height, scale):
    """截图本地 HTML：统一走共享离线浏览器后端 browser_shot（Playwright 优先，CLI 兜底）。"""
    import browser_shot
    browser_shot.capture_html(html_path, out_png, width=width, height=height,
                              scale=scale, selector=".wrap", timeout=CHROME_TIMEOUT,
                              chrome_hint=chrome_bin, block_network=True)


def render_archify(dtype, spec, out_png, work_dir, theme="light", archify_home=None,
                   node_bin=None, chrome_bin=None):
    """archify candidate → 纯 SVG → 极简直筒 HTML → 无头 Chrome 截图（只截画布）。

    返回 {"provider": "archify", "png", "source": candidate.json, "svg", "width", "height"}。
    """
    archify_home = archify_home or find_archify()
    node_bin = node_bin or shutil.which("node")
    chrome_bin = chrome_bin or which_chrome()
    if not archify_home:
        raise RuntimeError("archify_unavailable: 未找到 archify 技能（设置 ARCHIFY_HOME 或安装 archify）")
    if not node_bin:
        raise RuntimeError("archify_unavailable: 未找到 node")
    if not chrome_bin:
        raise RuntimeError("chrome_unavailable: 未找到 Chrome/Chromium（archify SVG 需要浏览器渲染）")
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    cand = build_archify_candidate(dtype, spec)
    cand_path = work_dir / "candidate.json"
    cand_path.write_text(json.dumps(cand, ensure_ascii=False, indent=2), encoding="utf-8")
    svg_path = work_dir / "diagram.svg"
    if svg_path.exists():
        svg_path.unlink()
    runner = str(Path(archify_home) / "bin" / "archify.mjs")
    cmd = [node_bin, runner, "export-svg", dtype, cand_path.name, svg_path.name, "--theme", theme]
    try:
        proc = run_cmd(cmd, timeout=ARCHIFY_TIMEOUT, cwd=str(work_dir))
    except subprocess.TimeoutExpired:
        raise RuntimeError("archify_timeout: export-svg 超过 %ss" % ARCHIFY_TIMEOUT)
    except OSError as e:
        raise RuntimeError("archify_exec_failed: %s" % e)
    if proc.returncode != 0 or not svg_path.is_file():
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()[-4:]
        raise RuntimeError("archify_export_failed: rc=%s %s" % (proc.returncode, " | ".join(detail)))
    svg_text = svg_path.read_text(encoding="utf-8")
    if "<svg" not in svg_text:
        raise RuntimeError("archify_export_failed: 输出中没有 <svg> 画布")
    w, h = _svg_size(svg_text)
    pad = 16
    wrap_w, wrap_h = int(round(w + pad * 2)), int(round(h + pad * 2))
    scale = 1.5 if wrap_w < 960 else 1.0
    html_path = work_dir / "diagram.html"
    html_path.write_text(
        '<!doctype html><html><head><meta charset="utf-8"><style>'
        'html,body{margin:0;padding:0;background:%s;}'
        '.wrap{padding:%dpx;box-sizing:border-box;width:%dpx;height:%dpx;}'
        '.wrap svg{display:block;width:100%%;height:auto;}'
        '</style></head><body><div class="wrap">%s</div></body></html>'
        % (PAPER["bg"], pad, wrap_w, wrap_h, svg_text),
        encoding="utf-8")
    tmp_png = str(out_png) + ".tmp.png"
    if os.path.exists(tmp_png):
        os.remove(tmp_png)
    os.makedirs(os.path.dirname(os.path.abspath(str(out_png))) or ".", exist_ok=True)
    _screenshot_local_html(chrome_bin, html_path, tmp_png, wrap_w, wrap_h, scale)
    if not os.path.isfile(tmp_png) or os.path.getsize(tmp_png) < 100:
        raise RuntimeError("chrome_screenshot_failed: 截图文件缺失或为空")
    os.replace(tmp_png, str(out_png))
    trimmed = _trim_whitespace(str(out_png))
    if trimmed:
        w_px, h_px = trimmed
    else:
        w_px, h_px = int(round(wrap_w * scale)), int(round(wrap_h * scale))
    return {"provider": "archify", "png": str(out_png), "source": str(cand_path),
            "svg": str(svg_path), "width": w_px, "height": h_px}


def archify_validate(dtype, candidate_path, repo_root=None, quality="showcase",
                     archify_home=None, node_bin=None, timeout=ARCHIFY_TIMEOUT):
    """调 archify.mjs validate 做候选校验；有未过检查直接抛 RuntimeError。"""
    archify_home = archify_home or find_archify()
    node_bin = node_bin or shutil.which("node")
    if not archify_home:
        raise RuntimeError("archify_unavailable: 未找到 archify 技能（设置 ARCHIFY_HOME 或安装 archify）")
    if not node_bin:
        raise RuntimeError("archify_unavailable: 未找到 node")
    runner = str(Path(archify_home) / "bin" / "archify.mjs")
    cmd = [node_bin, runner, "validate", str(dtype), str(candidate_path), "--json"]
    if quality:
        cmd += ["--quality", str(quality)]
    if repo_root:
        cmd += ["--repo-root", str(repo_root)]
    try:
        proc = run_cmd(cmd, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("archify_validate_timeout: validate 超过 %ss" % timeout)
    except OSError as e:
        raise RuntimeError("archify_exec_failed: %s" % e)
    try:
        rep = json.loads(proc.stdout or "{}")
    except ValueError:
        rep = {}
    failed = [str(c.get("name")) for c in (rep.get("checks") or []) if c.get("ok") is False]
    if proc.returncode != 0 or rep.get("ok") is False:
        detail = [str(d.get("message")) for d in (rep.get("diagnostics") or [])
                  if d.get("severity") == "error" and d.get("message")]
        if not detail and rep.get("error"):
            detail = [str(rep["error"]).strip().splitlines()[0]]
        if not detail:
            detail = failed
        if not detail:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        raise RuntimeError("archify_invalid: rc=%s %s" % (proc.returncode, " ; ".join(map(str, detail[:4]))))
    return {"ok": True, "checks": len(rep.get("checks") or []), "failed": failed}


# ---------------------------------------------------------------- drawio-skill：IR 构建 / 校验 / 导出

DRAWIO_SKILL_TIMEOUT = 90


def _drawio_skill_script(skill_home, name):
    return str(Path(skill_home) / "scripts" / name)


def build_drawio_from_source(source, source_type, out_drawio, title=None, direction=None,
                             ir_output=None, drawio_skill=None, timeout=DRAWIO_SKILL_TIMEOUT):
    """调 drawio-skill 的 diagramctl.py build 生成可编辑 .drawio（graphviz 自动布局）。"""
    skill = drawio_skill or find_drawio_skill()
    if not skill:
        raise RuntimeError("drawio_skill_unavailable: 未找到 drawio-skill 技能（设置 DRAWIO_SKILL_HOME 或安装 drawio-skill）")
    cmd = [sys.executable, _drawio_skill_script(skill, "diagramctl.py"), "build",
           str(source), "--from", str(source_type or "auto"), "-o", str(out_drawio)]
    if title:
        cmd += ["--title", str(title)]
    if direction:
        cmd += ["--direction", str(direction)]
    if ir_output:
        cmd += ["--ir-output", str(ir_output)]
    try:
        proc = run_cmd(cmd, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("drawio_build_timeout: diagramctl build 超过 %ss" % timeout)
    except OSError as e:
        raise RuntimeError("drawio_build_failed: %s" % e)
    if proc.returncode != 0 or not os.path.isfile(str(out_drawio)):
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()[-4:]
        raise RuntimeError("drawio_build_failed: rc=%s %s" % (proc.returncode, " | ".join(detail)))
    return {"drawio": str(out_drawio), "ir": str(ir_output) if ir_output else None}


def validate_drawio_file(drawio_path, drawio_skill=None, timeout=DRAWIO_SKILL_TIMEOUT):
    """用 drawio-skill 的 validate.py 做结构校验；有 error 直接抛错。返回 {errors, warnings, findings}。"""
    skill = drawio_skill or find_drawio_skill()
    if not skill:
        raise RuntimeError("drawio_skill_unavailable: 未找到 drawio-skill 技能（设置 DRAWIO_SKILL_HOME 或安装 drawio-skill）")
    cmd = [sys.executable, _drawio_skill_script(skill, "validate.py"), str(drawio_path), "--json"]
    try:
        proc = run_cmd(cmd, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("drawio_validate_timeout: validate.py 超过 %ss" % timeout)
    try:
        rep = json.loads(proc.stdout or "{}")
    except ValueError:
        rep = {}
    errors = int(rep.get("errors") or 0)
    warnings = int(rep.get("warnings") or 0)
    findings = rep.get("findings") or []
    if proc.returncode != 0 or errors:
        msgs = ["[%s] %s" % (f.get("code"), f.get("message")) for f in findings
                if str(f.get("severity")) == "error"][:4]
        if not msgs:
            msgs = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        raise RuntimeError("drawio_invalid: %d error(s) %s" % (errors, " ; ".join(msgs)))
    return {"errors": errors, "warnings": warnings, "findings": findings}


def drawio_content_size(drawio_path):
    """读根层 mxCell 包围盒 → (w, h)；只用来预估高宽比（不算导出缩放）。解析失败返回 None。"""
    try:
        root = ET.parse(str(drawio_path)).getroot()
    except Exception:
        return None
    w = h = 0.0
    for cell in root.iter("mxCell"):
        if cell.get("vertex") != "1":
            continue
        if cell.get("parent") not in (None, "1"):
            continue  # 组内子节点坐标是相对父容器的，跳过
        g = cell.find("mxGeometry")
        if g is None:
            continue
        try:
            x = float(g.get("x") or 0)
            y = float(g.get("y") or 0)
            gw = float(g.get("width") or 0)
            gh = float(g.get("height") or 0)
        except (TypeError, ValueError):
            continue
        w = max(w, x + gw)
        h = max(h, y + gh)
    return (int(round(w)), int(round(h))) if w > 0 and h > 0 else None


def render_drawio_ir(ir, out_png, out_drawio=None, ir_path=None, width=1600, direction="TB",
                     title=None, drawio_skill=None, drawio_bin=None, timeout=DRAWIO_SKILL_TIMEOUT):
    """drawio-skill build --from ir → validate.py → draw.io CLI 导出 PNG。返回 meta。"""
    drawio_skill = drawio_skill or find_drawio_skill()
    if not drawio_skill:
        raise RuntimeError("drawio_skill_unavailable: 未找到 drawio-skill 技能（设置 DRAWIO_SKILL_HOME 或安装 drawio-skill）")
    drawio_bin = drawio_bin or which_drawio()
    if not drawio_bin:
        raise RuntimeError("drawio_unavailable: 未找到 draw.io CLI（brew install --cask drawio）")
    out_png = str(out_png)
    out_drawio = str(out_drawio or (os.path.splitext(out_png)[0] + ".drawio"))
    os.makedirs(os.path.dirname(os.path.abspath(out_drawio)) or ".", exist_ok=True)
    if isinstance(ir, (str, os.PathLike)):
        ir_path = str(ir_path or ir)
    else:
        ir_path = str(ir_path or (os.path.splitext(out_drawio)[0] + ".ir.json"))
        os.makedirs(os.path.dirname(os.path.abspath(ir_path)) or ".", exist_ok=True)
        with open(ir_path, "w", encoding="utf-8") as f:
            json.dump(ir, f, ensure_ascii=False, indent=2)
    build_drawio_from_source(ir_path, "ir", out_drawio, title=title, direction=direction,
                             drawio_skill=drawio_skill, timeout=timeout)
    validation = validate_drawio_file(out_drawio, drawio_skill=drawio_skill, timeout=timeout)
    export_drawio_png(drawio_bin, out_drawio, out_png, width=width)
    size = _trim_whitespace(out_png)
    return {"provider": "drawio", "png": out_png, "drawio": out_drawio, "ir": ir_path,
            "validation": validation, "content": drawio_content_size(out_drawio),
            "width": size[0] if size else None, "height": size[1] if size else None}


def _trim_whitespace(path, pad=12, tol=10):
    """裁掉截图四周的空白边（保留 12px 留白）；需要 Pillow，失败则原样不动。"""
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return None
    try:
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            bg = Image.new("RGB", rgb.size, rgb.getpixel((0, 0)))
            diff = ImageChops.difference(rgb, bg).convert("L")
            mask = diff.point(lambda v: 255 if v > tol else 0)
            bbox = mask.getbbox()
            if not bbox:
                return None
            l, t, r, b = bbox
            l, t = max(0, l - pad), max(0, t - pad)
            r, b = min(rgb.width, r + pad), min(rgb.height, b + pad)
            if (r - l) < 40 or (b - t) < 40 or (l, t, r, b) == (0, 0, rgb.width, rgb.height):
                return None
            out = rgb.crop((l, t, r, b))
            out.save(path, "PNG", optimize=True)
            return out.size
    except Exception:
        return None


def fit_png_width(path, max_width=1440):
    """宽超过 max_width 时等比缩小（需 Pillow）；返回最终 (w, h) 或 None。"""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(path) as im:
            w, h = im.size
            if w <= max_width:
                return (w, h)
            nh = max(1, int(round(h * max_width / float(w))))
            out = im.convert("RGB").resize((max_width, nh), Image.LANCZOS)
            out.save(path, "PNG", optimize=True)
            return (max_width, nh)
    except Exception:
        return None


# ---------------------------------------------------------------- 防剧透断言

_SPOILER_SPLIT = re.compile(r"[。；;，,！!？?\n|｜/]+")


def _plain_text(s):
    s = str(s or "")
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</(li|p|div|tr)>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s)


def spoiler_fragments(records):
    """从答案面（back/extra + 完形答案）提取不可出现在正面图里的短语。"""
    frags = set()
    for r in records:
        if not isinstance(r, dict):
            continue
        for key in ("back", "extra"):
            text = _plain_text(r.get(key))
            for piece in _SPOILER_SPLIT.split(text):
                p = re.sub(r"^(?:答案|判据|结论|要点|错因)?[:：\s\-•·]+", "", piece).strip(" -•·<>:：\"'“”")
                p = re.sub(r"^(?:正确|错误)\s*", "", p).strip()
                if len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", p)) >= 4:
                    frags.add(p)
        for m in re.finditer(r"\{\{c\d+::(.*?)\}\}", str(r.get("text") or ""), re.S):
            ans = _plain_text(m.group(1)).strip()
            if len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", ans)) >= 3:
                frags.add(ans)
    return frags


def find_spoiler_hits(texts, fragments):
    blob = "\n".join(str(t) for t in (texts or []) if t)
    if not blob:
        return []
    return sorted({f for f in (fragments or []) if f and f in blob})


# ---------------------------------------------------------------- CLI

def cmd_doctor(args):
    info = detect_backends()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_topic(args):
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    out = Path(args.out).resolve()
    src = Path(args.source).resolve() if args.source else out.with_suffix(".drawio")
    meta = render_topic_drawio(spec, str(out), source_path=str(src), width=args.width)
    print(json.dumps(meta, ensure_ascii=False))
    return 0


def cmd_archify(args):
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    out = Path(args.out).resolve()
    work = Path(args.work_dir).resolve() if args.work_dir else out.parent / ("archify-" + out.stem)
    meta = render_archify(args.type, spec, str(out), str(work))
    print(json.dumps(meta, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("doctor", help="探测 draw.io / archify / Chrome / Graphviz / Pillow 可用性")
    d.add_argument("--json", action="store_true", help="兼容参数（默认即 JSON 输出）")
    d.set_defaults(func=cmd_doctor)
    t = sub.add_parser("topic", help="用 draw.io 模板渲染专题总览图")
    t.add_argument("--spec", required=True, help="总览 spec JSON：{title, subtitle, sections:[{label, items}]}")
    t.add_argument("--out", required=True, help="输出 PNG 路径")
    t.add_argument("--source", default=None, help=".drawio 源文件路径（默认与 PNG 同名）")
    t.add_argument("--width", type=int, default=1200)
    t.set_defaults(func=cmd_topic)
    a = sub.add_parser("archify", help="用 archify 渲染结构图（纯 SVG 画布截图）")
    a.add_argument("--type", required=True, choices=list(ARCHIFY_TYPES))
    a.add_argument("--spec", required=True, help="紧凑 spec 或 archify candidate JSON")
    a.add_argument("--out", required=True, help="输出 PNG 路径")
    a.add_argument("--work-dir", dest="work_dir", default=None, help="中间产物目录（默认 <out 目录>/archify-<stem>）")
    a.set_defaults(func=cmd_archify)
    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (RuntimeError, ValueError) as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())