#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""code_figure.py —— 轨道 D「代码工程解读」工程图统一入口（draw.io / archify / graphviz 按需路由）

代码工程解读要画架构图 / 设计图 / 流程图 / 时序图 / 状态机 / ER 时，按需选工具：

  drawio    —— drawio-skill：可编辑 .drawio（graphviz 自动布局）+ validate.py 结构校验 +
               draw.io CLI 导出 PNG；也能从源码/SQL/OpenAPI 直接建图（--from python|sql|openapi…）
  archify   —— archify：紧凑 spec/candidate → archify.mjs validate 校验 → export-svg → 截图 PNG
  graphviz  —— 现有 code_diagram.py 六类图（快速 / 缺外部工具兜底）

用法：
  python3 scripts/code_figure.py doctor [--json]
  python3 scripts/code_figure.py render --type architecture --tool drawio \
      --spec figs/arch.design.json --out figs/架构.png
  python3 scripts/code_figure.py render --type architecture --tool drawio \
      --from python /path/to/repo --out figs/模块依赖.png
  python3 scripts/code_figure.py render --type workflow --tool archify \
      --spec figs/flow.archify.json --out figs/流程.png --attach gen/cards.json --cards 3,7 --caption "看主流程"
  python3 scripts/code_figure.py render --type flow --tool graphviz \
      --spec figs/flow.json --out figs/流程.png

统一 --type：architecture / workflow / sequence / lifecycle / class / erd / dataflow / timeline
（别名：flow→workflow、state→lifecycle、er→erd）。
--tool auto（默认）按 spec 方言判定后端（IR 或紧凑设计图 spec→drawio；archify 紧凑 spec/candidate→archify；
code_diagram 六类 spec→graphviz）；选中的后端不可用或校验失败 → stderr JSON + 退出码 1，不静默降级。
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import code_diagram as cd  # noqa: E402
import diagram_render as dr  # noqa: E402

TYPES = ("architecture", "workflow", "sequence", "lifecycle", "class", "erd", "dataflow", "timeline")
TYPE_ALIASES = {"flow": "workflow", "state": "lifecycle", "er": "erd"}

TYPE_TO_ARCHIFY = {
    "architecture": "architecture", "workflow": "workflow", "sequence": "sequence",
    "lifecycle": "lifecycle", "class": "class", "erd": "erd",
    "dataflow": "dataflow", "timeline": "timeline",
}
TYPE_TO_GRAPHVIZ = {
    "architecture": "architecture", "workflow": "flow", "sequence": "sequence",
    "lifecycle": "state", "class": "class", "erd": "er",
}
IR_SCHEMA = "drawio-skill/diagram-ir/v1"
IR_KINDS = ("service", "database", "queue", "gateway", "external", "actor")
DESIGN_KIND_ALIASES = {
    "frontend": "service", "web": "service", "h5": "service", "page": "service", "ui": "service",
    "backend": "service", "module": "service", "controller": "service", "server": "service",
    "api": "gateway", "nginx": "gateway", "lb": "gateway", "gateway": "gateway",
    "db": "database", "mysql": "database", "postgres": "database", "redis": "database",
    "cache": "database", "table": "database", "storage": "database", "database": "database",
    "mq": "queue", "kafka": "queue", "rabbitmq": "queue", "queue": "queue", "topic": "queue",
    "third_party": "external", "third-party": "external", "external": "external", "thirdparty": "external",
    "user": "actor", "actor": "actor", "client": "actor",
}
CAPTION_PREFIXES = ("架构图", "类图", "时序图", "流程图", "ER", "状态图", "自绘")
WIDTH_WARN = 1440
ASPECT_WARN = 1.8
DRAWIO_NODE_WARN = 12
MAX_ATTACH_CARDS = 3


# ---------------------------------------------------------------- 类型与路由

def normalize_type(t):
    t = str(t or "").strip().lower()
    t = TYPE_ALIASES.get(t, t)
    if not t:
        raise ValueError("缺少 --type（可用：%s；别名 flow/state/er）" % " / ".join(TYPES))
    if t not in TYPES:
        raise ValueError("不支持的 --type：%s（可用：%s；别名 flow/state/er）" % (t, " / ".join(TYPES)))
    return t


def detect_spec_tool(spec):
    """按 spec 方言判定后端：drawio / archify / graphviz；认不出返回 None。"""
    if not isinstance(spec, dict):
        return None
    schema = str(spec.get("schema") or "")
    if schema.startswith("drawio-skill/"):
        return "drawio"
    if spec.get("schema_version") is not None and spec.get("diagram_type"):
        return "archify"
    if any(k in spec for k in ("components", "participants", "lanes", "mainPath")):
        return "archify"
    if "groups" in spec:
        return "drawio"
    if any(k in spec for k in ("layers", "classes", "actors", "entities")):
        return "graphviz"
    states = spec.get("states")
    if isinstance(states, list) and states:
        if any(isinstance(s, dict) and "kind" in s for s in states):
            return "graphviz"
        if any(isinstance(s, dict) and "type" in s for s in states):
            return "archify"
        if "transitions" in spec:
            return "graphviz"
    nodes = spec.get("nodes")
    if isinstance(nodes, list) and nodes:
        if any(isinstance(n, dict) and n.get("shape") for n in nodes):
            return "graphviz"
        if any(isinstance(n, dict) and ("lane" in n or "col" in n) for n in nodes):
            return "archify"
        if any(isinstance(n, dict) and n.get("group") for n in nodes):
            return "drawio"
        if "edges" in spec:
            if any(isinstance(n, dict) and n.get("parent") for n in nodes):
                return "archify"
            return "drawio"
    if "metadata" in spec and "nodes" in spec:
        return "drawio"
    return None


def resolve_tool(tool, spec, has_source=False):
    """显式 --tool 优先；auto 时按 spec 方言（或 --from 源）判定。"""
    tool = str(tool or "auto").lower()
    if tool not in ("auto", "drawio", "archify", "graphviz"):
        raise ValueError("不支持的 --tool：%s（可用：auto / drawio / archify / graphviz）" % tool)
    if tool != "auto":
        return tool
    if has_source:
        return "drawio"
    detected = detect_spec_tool(spec)
    if not detected:
        raise ValueError("无法从 spec 方言判断绘图工具（--tool auto）：请显式 --tool drawio|archify|graphviz，"
                         "或按 references/code-diagrams.md「工具路由」写对应 spec")
    return detected


# ---------------------------------------------------------------- 紧凑设计图 spec → drawio IR

def _parse_source(src):
    """'src/a.py:12' / 'src/a.py:12-20' / 'src/a.py' → drawio-skill provenance。"""
    s = str(src or "").strip()
    if not s:
        return None
    head, sep, tail = s.rpartition(":")
    if sep and head and tail and tail.split("-")[0].isdigit():
        line = int(tail.split("-")[0])
        return {"path": head, "line": line}
    return {"path": s}


def _design_kind(kind, warnings, nid):
    k = str(kind or "service").strip().lower()
    if k in IR_KINDS:
        return k
    if k in DESIGN_KIND_ALIASES:
        return DESIGN_KIND_ALIASES[k]
    warnings.append("节点 %s 的 kind=%s 不在 drawio-skill 已知类型，按 service 画" % (nid, kind))
    return "service"


def build_design_ir(spec):
    """紧凑「设计图 spec」→ drawio-skill Diagram IR。

    spec: {"title","subtitle","groups":[{"id","label"}],"nodes":[{"id","label","group","kind","note","source"}],
           "edges":[{"from","to","label","kind"}]}
    返回 (ir_dict, warnings)；节点/边不合法直接 ValueError。
    """
    if not isinstance(spec, dict):
        raise ValueError("设计图 spec 必须是 JSON 对象")
    title = str(spec.get("title") or "设计图").strip()
    nodes_in = spec.get("nodes")
    if not isinstance(nodes_in, list) or not nodes_in:
        raise ValueError("设计图 spec 需要非空 nodes（每个节点含 id 与 label）")
    warnings = []
    groups = {}
    for g in spec.get("groups") or []:
        if isinstance(g, dict) and g.get("id"):
            groups[str(g["id"])] = str(g.get("label") or g["id"])
    seen = set()
    nodes = []
    for i, n in enumerate(nodes_in):
        if not isinstance(n, dict):
            raise ValueError("nodes[%d] 必须是对象" % i)
        nid = str(n.get("id") or "").strip()
        label = str(n.get("label") or "").strip()
        if not nid or not label:
            raise ValueError("nodes[%d] 缺少 id 或 label" % i)
        if nid in ("0", "1"):
            raise ValueError("节点 id 不能用 draw.io 保留值 0 / 1：%s" % nid)
        if nid in seen:
            raise ValueError("节点 id 重复：%s" % nid)
        seen.add(nid)
        row = {"id": nid, "label": label, "kind": _design_kind(n.get("kind"), warnings, nid)}
        prov = _parse_source(n.get("source") or n.get("provenance"))
        if prov:
            row["provenance"] = prov
        grp = n.get("group")
        if grp:
            # drawio-skill 用顶层 group 画分层容器（支持 "a/b" 嵌套），容器标题取路径最后一段；
            # 其 ir_to_graph 不透传 groupLabel，所以这里直接把 groups 里的中文 label 当 group 路径
            glabel = groups.get(str(grp), str(grp))
            row["group"] = glabel
            row["groupLabel"] = glabel
        if n.get("width"):
            row["width"] = int(n["width"])
        if n.get("height"):
            row["height"] = int(n["height"])
        if n.get("note"):
            row.setdefault("properties", {})["note"] = str(n["note"])
        nodes.append(row)

    edges = []
    for i, e in enumerate(spec.get("edges") or []):
        if not isinstance(e, dict):
            raise ValueError("edges[%d] 必须是对象" % i)
        src, dst = str(e.get("from") or "").strip(), str(e.get("to") or "").strip()
        if not src or not dst:
            raise ValueError("edges[%d] 缺少 from / to" % i)
        for end, name in ((src, "from"), (dst, "to")):
            if end not in seen:
                raise ValueError("edges[%d].%s=%s 不是已声明的节点 id" % (i, name, end))
        eid = str(e.get("id") or ("e%d" % (i + 1)))
        if eid in ("0", "1"):
            raise ValueError("边 id 不能用 draw.io 保留值 0 / 1：%s" % eid)
        row = {"id": eid, "source": src, "target": dst}
        if e.get("label"):
            row["label"] = str(e["label"])
        if e.get("kind"):
            row["kind"] = str(e["kind"])
        edges.append(row)

    meta = {"title": title}
    if spec.get("subtitle"):
        meta["subtitle"] = str(spec["subtitle"])
    ir = {"schema": IR_SCHEMA, "metadata": meta, "nodes": nodes, "edges": edges}
    return ir, warnings


# ---------------------------------------------------------------- 小工具

def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _png_size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        size = cd.image_size(path)
        return (size[0], size[1]) if size else None


def _rel(path, base):
    try:
        return os.path.relpath(os.path.abspath(str(path)), os.path.abspath(str(base)))
    except ValueError:
        return str(path)


def _figure_meta_path(out_png):
    return os.path.splitext(str(out_png))[0] + ".figure.json"


def _fingerprint(payload):
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


# ---------------------------------------------------------------- 三后端渲染

def _probe_direction(ir_path, title, drawio_skill=None):
    """按 TB 试建 .drawio 量包围盒；太瘦高（高 > 宽*1.8）返回 (LR, (w, h))，否则 (TB, size)。"""
    tmp = Path(tempfile.mkdtemp(prefix="cf_probe_"))
    try:
        tmp_drawio = tmp / "probe.drawio"
        dr.build_drawio_from_source(ir_path, "ir", tmp_drawio, title=title, direction="TB",
                                    drawio_skill=drawio_skill)
        c = dr.drawio_content_size(tmp_drawio)
    except Exception:
        return "TB", None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if c and c[0] and c[1] > c[0] * ASPECT_WARN:
        return "LR", c
    return "TB", c


def _render_drawio(args, gtype, spec):
    out_png = os.path.abspath(args.out)
    stem = os.path.splitext(out_png)[0]
    out_drawio = stem + ".drawio"
    ir_path = stem + ".ir.json"
    warnings = []
    if args.source:
        kind, src = args.source
        if not os.path.exists(src):
            raise ValueError("--from 源不存在：%s" % src)
        built = dr.build_drawio_from_source(src, kind, out_drawio, title=args.title,
                                            direction=args.direction, ir_output=ir_path)
        validation = dr.validate_drawio_file(out_drawio)
        dr.export_drawio_png(dr.which_drawio(), out_drawio, out_png, width=args.width)
        size = dr._trim_whitespace(out_png)
        meta = {"provider": "drawio", "png": out_png, "drawio": built["drawio"],
                "ir": ir_path if os.path.isfile(ir_path) else None, "validation": validation,
                "width": size[0] if size else None, "height": size[1] if size else None}
        src_info = {"drawio": out_drawio, "ir": meta["ir"], "from": {"kind": kind, "source": src}}
        return meta, src_info, warnings

    if spec is None:
        raise ValueError("drawio 渲染需要 --spec 或 --from KIND PATH")
    if str(spec.get("schema") or "").startswith("drawio-skill/"):
        ir = spec
    else:
        ir, w = build_design_ir(spec)
        warnings += w
    title = args.title or (spec.get("title") if isinstance(spec, dict) else None)
    os.makedirs(os.path.dirname(ir_path) or ".", exist_ok=True)
    with open(ir_path, "w", encoding="utf-8") as f:
        json.dump(ir, f, ensure_ascii=False, indent=2)
    direction = args.direction or "TB"
    if not args.direction:
        picked, content = _probe_direction(ir_path, title)
        if picked == "LR":
            direction = "LR"
            warnings.append("TB 布局过高（%d宽×%d高），已自动改 LR 排布（可显式 --direction 覆盖）"
                            % (content[0], content[1]))
    meta = dr.render_drawio_ir(ir_path, out_png, out_drawio=out_drawio, ir_path=ir_path,
                               width=args.width, direction=direction, title=title)
    meta["direction"] = direction
    src_info = {"drawio": out_drawio, "ir": ir_path}
    return meta, src_info, warnings


def _render_archify(args, gtype, spec):
    if spec is None:
        raise ValueError("archify 渲染需要 --spec")
    dtype = TYPE_TO_ARCHIFY[gtype]
    out_png = os.path.abspath(args.out)
    work_dir = Path(os.path.splitext(out_png)[0] + ".archify")
    work_dir.mkdir(parents=True, exist_ok=True)
    cand = dr.build_archify_candidate(dtype, spec)
    cand_path = work_dir / "candidate.json"
    cand_path.write_text(json.dumps(cand, ensure_ascii=False, indent=2), encoding="utf-8")
    validation = dr.archify_validate(dtype, cand_path, repo_root=args.repo_root)
    meta = dr.render_archify(dtype, cand, out_png, str(work_dir))
    meta["validation"] = validation
    src_info = {"candidate": str(cand_path), "svg": meta.get("svg"), "work_dir": str(work_dir)}
    return meta, src_info, []


def _render_graphviz(args, gtype, spec):
    gv_type = TYPE_TO_GRAPHVIZ.get(gtype)
    if not gv_type:
        raise ValueError("graphviz 不支持 --type %s（支持：%s）" % (gtype, " / ".join(sorted(TYPE_TO_GRAPHVIZ))))
    if not args.spec:
        raise ValueError("graphviz 渲染需要 --spec（code_diagram.py 六类 spec）")
    if spec is not None and spec.get("type") and str(spec.get("type")) not in (gv_type, gtype):
        raise ValueError("spec.type=%s 与 --type %s 不一致（graphviz 用 %s）" % (spec.get("type"), gtype, gv_type))
    resolved_out = os.path.abspath(args.out)
    ns = argparse.Namespace(out=resolved_out, spec=args.spec, theme=None, font=None,
                            rankdir=args.direction, dpi=200, min_width=900)
    try:
        meta = cd.render_spec(ns)
    except SystemExit as e:
        msg = e.code if isinstance(e.code, str) else "rc=%s" % e.code
        raise RuntimeError("graphviz_render_failed: %s" % msg)
    warnings = list(meta.get("warnings") or [])
    src_info = {"dot": meta.get("dot"),
                "diagram_meta": os.path.splitext(resolved_out)[0] + ".diagram.json"}
    return meta, src_info, warnings


# ---------------------------------------------------------------- 挂卡 / 元数据

def attach_cards(cards_path, image_rel, indexes, caption, origin="code"):
    with open(cards_path, encoding="utf-8") as f:
        data = json.load(f)
    cards = data.get("cards", [])
    total = len(cards)
    bad = [i for i in indexes if not (1 <= i <= total)]
    if bad:
        raise ValueError("卡号越界：%s（共 %d 张），未写入" % (bad, total))
    cap = caption or ""
    if origin == "code" and not cap.startswith(CAPTION_PREFIXES):
        cap = "代码图：" + cap
    for i in indexes:
        c = cards[i - 1]
        c["image"] = image_rel
        c["image_caption"] = cap
        c["image_origin"] = origin
    with open(cards_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    ratio = sum(1 for c in cards if c.get("image")) / max(1, total)
    return {"attached": len(indexes), "total": total, "image_ratio": round(ratio, 3), "caption": cap}


def _post_resize(out_png, meta, warnings):
    size = _png_size(out_png)
    if size and size[0] > WIDTH_WARN:
        res = dr.fit_png_width(out_png, WIDTH_WARN)
        if res:
            size = res
        else:
            warnings.append("宽 %dpx 超 %dpx 且缺 Pillow 未缩小：拆图或减节点" % (size[0], WIDTH_WARN))
    if size and size[0] and size[1] > size[0] * ASPECT_WARN:
        warnings.append("高宽比过大（%d×%d）：手机需多次滑动，考虑拆图或改 --direction LR" % (size[1], size[0]))
    if size and size[1] and size[0] > size[1] * 6:
        warnings.append("图过扁（%d×%d）：单行节点多，手机端字偏小；拆图或改 archify 分泳道" % (size[0], size[1]))
    meta["width"], meta["height"] = (size[0], size[1]) if size else (None, None)
    return size


def _drawio_layout_warnings(spec, meta, warnings):
    """drawio 自动布局按全局 rank 排节点、不按分组分块：节点/分组多时分组框会被打散重叠（实测 19 节点出 1440×400 扁条）。"""
    if not isinstance(spec, dict) or not isinstance(spec.get("nodes"), list):
        return
    n = len(spec["nodes"])
    groups = spec.get("groups") if isinstance(spec.get("groups"), list) else []
    w, h = meta.get("width") or 0, meta.get("height") or 0
    aspect = (float(w) / h) if h else 0
    if n > DRAWIO_NODE_WARN or (n > 10 and aspect >= 3.2):
        warnings.append(
            "drawio 设计图 %d 节点 / %d 分组（%d×%d）：自动布局按全局 rank 摆放，同组节点会被打散、分组框可能重叠；"
            "拆成每张 ≤10 节点的子图，或改用 graphviz architecture（layers 分层）/ archify architecture"
            % (n, len(groups), w, h))


def _write_figure_meta(out_png, record):
    path = _figure_meta_path(out_png)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    return path


# ---------------------------------------------------------------- CLI 子命令

def cmd_doctor(args):
    info = dr.detect_backends()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def _run_render(args):
    # 只挂已有图：--attach + --image（不渲染，--type/--spec 都可省）
    if args.attach and not args.out:
        if not args.image:
            raise ValueError("--attach 需要 --out（渲图并挂卡）或 --image（挂已有图）")
        if not args.cards:
            raise ValueError("--attach 需要 --cards（卡号，1-based，逗号分隔）")
        img = args.image if os.path.isabs(args.image) else os.path.abspath(args.image)
        if not os.path.isfile(img):
            raise ValueError("--image 找不到图：%s" % args.image)
        idx = [int(x) for x in args.cards.split(",") if x.strip()]
        res = attach_cards(args.attach, _rel(img, os.path.dirname(os.path.abspath(args.attach))),
                           idx, args.caption)
        print(json.dumps({"ok": True, "status": "attached", **res}, ensure_ascii=False))
        return 0

    gtype = normalize_type(args.type)
    spec = None
    if args.spec:
        if not os.path.isfile(args.spec):
            raise ValueError("spec 不存在：%s" % args.spec)
        with open(args.spec, encoding="utf-8") as f:
            spec = json.load(f)
    tool = resolve_tool(args.tool, spec, has_source=bool(args.source))

    if not args.out:
        raise ValueError("缺少 --out（输出 PNG 路径）")
    if not args.spec and not args.source:
        raise ValueError("缺少 --spec（图描述 JSON）或 --from KIND PATH（drawio 从源构建）")
    if args.source and tool != "drawio":
        raise ValueError("--from 只用于 --tool drawio（当前 --tool %s）" % tool)

    out_png = os.path.abspath(args.out)
    base = os.path.dirname(out_png)
    os.makedirs(base or ".", exist_ok=True)
    fp = _fingerprint({"type": gtype, "tool": tool,
                       "spec": _sha256_file(args.spec) if args.spec else None,
                       "source": args.source, "direction": args.direction,
                       "width": args.width, "title": args.title})
    meta_path = _figure_meta_path(out_png)
    if (not args.force) and os.path.isfile(out_png) and os.path.isfile(meta_path):
        try:
            old = json.loads(Path(meta_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        if old.get("fingerprint") == fp:
            out = {"ok": True, "status": "keep", "tool": old.get("tool"), "type": gtype,
                   "png": out_png, "size": old.get("size"), "meta": meta_path, "warnings": []}
            if args.attach and args.cards:
                idx = [int(x) for x in args.cards.split(",") if x.strip()]
                if len(idx) > MAX_ATTACH_CARDS:
                    out.setdefault("warnings", []).append(
                        "一图挂 %d 张卡，超建议上限 %d（会被卡检报 image_overused）：拆图" % (len(idx), MAX_ATTACH_CARDS))
                out["attach"] = attach_cards(args.attach, _rel(out_png, os.path.dirname(os.path.abspath(args.attach))),
                                             idx, args.caption)
            print(json.dumps(out, ensure_ascii=False))
            return 0

    if tool == "drawio":
        meta, src_info, warnings = _render_drawio(args, gtype, spec)
    elif tool == "archify":
        meta, src_info, warnings = _render_archify(args, gtype, spec)
    else:
        meta, src_info, warnings = _render_graphviz(args, gtype, spec)

    _post_resize(out_png, meta, warnings)
    if tool == "drawio":
        _drawio_layout_warnings(spec, meta, warnings)
    size = {"w": meta.get("width"), "h": meta.get("height")}
    title = None
    if isinstance(spec, dict):
        title = spec.get("title") or ((spec.get("meta") or {}).get("title") if isinstance(spec.get("meta"), dict) else None)
    record = {
        "tool": tool, "type": gtype, "title": title or args.title or "",
        "png": _rel(out_png, base), "size": size,
        "source": {k: (_rel(v, base) if isinstance(v, str) and os.path.sep in v else v)
                   for k, v in (src_info or {}).items()},
        "validation": meta.get("validation"),
        "spec": _rel(args.spec, base) if args.spec else None,
        "spec_sha256": _sha256_file(args.spec) if args.spec else None,
        "fingerprint": fp, "direction": args.direction, "width": args.width,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "warnings": warnings, "attached_cards": [],
    }
    out = {"ok": True, "status": "rendered", "tool": tool, "type": gtype,
           "png": out_png, "size": size, "warnings": warnings, "meta": meta_path}

    if args.attach and args.cards:
        idx = [int(x) for x in args.cards.split(",") if x.strip()]
        if len(idx) > MAX_ATTACH_CARDS:
            warnings.append("一图挂 %d 张卡，超建议上限 %d（会被卡检报 image_overused）：拆图"
                            % (len(idx), MAX_ATTACH_CARDS))
        img_rel = _rel(out_png, os.path.dirname(os.path.abspath(args.attach)))
        res = attach_cards(args.attach, img_rel, idx, args.caption)
        record["attached_cards"] = idx
        out["attach"] = res
    record["warnings"] = warnings
    _write_figure_meta(out_png, record)
    print(json.dumps(out, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("doctor", help="探测 graphviz / draw.io / drawio-skill / archify / node / Chrome / Pillow")
    d.add_argument("--json", action="store_true", help="兼容参数（默认即 JSON 输出）")
    d.set_defaults(func=cmd_doctor)
    r = sub.add_parser("render", help="渲染工程图（drawio / archify / graphviz 按需路由）并可一次挂卡")
    r.add_argument("--type", default=None,
                   help="architecture|workflow|sequence|lifecycle|class|erd|dataflow|timeline（别名 flow/state/er）")
    r.add_argument("--tool", default="auto", choices=["auto", "drawio", "archify", "graphviz"],
                   help="绘图后端；auto=按 spec 方言判定（默认）")
    r.add_argument("--spec", default=None, help="图描述 JSON（方言见 references/code-diagrams.md 工具路由）")
    r.add_argument("--out", default=None, help="输出 PNG 路径（只挂已有图可省）")
    r.add_argument("--from", dest="source", nargs=2, metavar=("KIND", "PATH"), default=None,
                   help="drawio 专用：直接让 drawio-skill 从源构建（ir/python/js/go/rust/pyclasses/sql/openapi…）")
    r.add_argument("--direction", default=None, choices=["TB", "LR"], help="方向（drawio/graphviz）")
    r.add_argument("--width", type=int, default=1600, help="drawio 导出宽度（默认 1600，超 1440 自动缩）")
    r.add_argument("--title", default=None, help="覆盖图标题（drawio）")
    r.add_argument("--repo-root", dest="repo_root", default=None, help="archify 校验用的源码根（证据核对）")
    r.add_argument("--attach", metavar="CARDS_JSON", default=None, help="把图挂到 cards.json")
    r.add_argument("--image", default=None, help="只挂已有图时的图片路径")
    r.add_argument("--cards", default=None, help="--attach 的卡号，1-based，逗号分隔")
    r.add_argument("--caption", default="", help="图注（写清看什么）")
    r.add_argument("--force", action="store_true", help="忽略已有同指纹产物强制重渲")
    r.add_argument("--json", action="store_true", help="兼容参数（默认即 JSON 输出）")
    r.set_defaults(func=_run_render)
    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (RuntimeError, ValueError) as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())