#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码解读审计（七维覆盖 / 行号证据 / 反幻觉 / 分类型验收 / 六维评分）。

用法：
  python3 code_audit.py --out <主题目录> --code-root <工程根> [--code-map <gen/code-map.json>] \
      [--profile <gen/project_profile.json>] [--strict] [--sample-size 20] [--seed 20261228]

输出：<主题>/review/code-audit.json 与 code-audit.md。
默认退出码 0（fail/warn 都写报告，仅 --strict 对阻断项返回非 0）：
--strict 阻断项 = 敏感值泄露 / 缺边界声明 / 类型硬项 fail / 七维缺维且无依据。
"""
import argparse
import datetime
import glob
import json
import math
import os
import random
import re
from pathlib import Path

import code_profile as cp

DIMS = ["function", "architecture", "code", "syntax", "data", "api", "logic"]
DIM_CN = {"function": "功能", "architecture": "架构", "code": "代码", "syntax": "语法",
          "data": "库表", "api": "接口", "logic": "逻辑"}
DIM_ALIASES = {
    "function": {"function", "功能", "页面", "frontend", "ui"},
    "architecture": {"architecture", "架构", "arch", "架构图"},
    "code": {"code", "代码", "代码解读", "代码讲解"},
    "syntax": {"syntax", "语法", "语法基础", "language"},
    "data": {"data", "库表", "库表设计", "database", "db", "model", "存储"},
    "api": {"api", "接口", "接口设计", "endpoint"},
    "logic": {"logic", "逻辑", "逻辑设计", "流程", "规则"},
}
PAGE_ORIGINS = {"page_live", "page_mock"}
REF_RE = re.compile(
    r"([A-Za-z0-9_./\-\u4e00-\u9fff]+\.[A-Za-z0-9]+):(\d+)(?:\s*[-–~]\s*(\d+))?")
NOTE_REF_RE = re.compile(r"([A-Za-z0-9_./\-\u4e00-\u9fff]+\.(?:md|html|json)):(\d+)(?:-(\d+))?")


# ---------------------------------------------------------------- IO helpers
def _load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _line_count(path, cache):
    if path not in cache:
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                cache[path] = sum(1 for _ in f)
        except OSError:
            cache[path] = -1
    return cache[path]


def _card_text(card):
    parts = []
    for k in ("front", "back", "text", "extra", "source", "image_caption", "code",
              "code_notes", "code_result", "title", "summary", "tags", "point_id", "category"):
        v = card.get(k)
        if isinstance(v, (list, tuple)):
            parts.append(" ".join(str(x) for x in v))
        elif isinstance(v, str):
            parts.append(v)
    return "\n".join(parts)


def load_atoms(out):
    rows = []
    files = sorted(glob.glob(os.path.join(out, "plan", "atoms", "*.json"))) + \
            sorted(glob.glob(os.path.join(out, "atoms", "*.json")))
    seen = set()
    for p in files:
        if p in seen or ".before-" in os.path.basename(p):
            continue
        seen.add(p)
        d = _load_json(p)
        if isinstance(d, dict) and isinstance(d.get("atoms"), list):
            for a in d["atoms"]:
                if isinstance(a, dict):
                    rows.append(a)
        elif isinstance(d, list):
            rows.extend([a for a in d if isinstance(a, dict)])
        elif isinstance(d, dict) and ("front" in d or "text" in d):
            rows.append(d)
    return rows


def load_cards(out):
    for name in ("gen/cards.json", "cards.json"):
        p = os.path.join(out, name)
        if os.path.isfile(p):
            d = _load_json(p)
            if isinstance(d, dict) and isinstance(d.get("cards"), list):
                return [c for c in d["cards"] if isinstance(c, dict)]
            if isinstance(d, list):
                return [c for c in d if isinstance(c, dict)]
    return load_atoms(out)


def load_notes(out):
    docs = []
    for sub in ("解读笔记", "notes"):
        root = os.path.join(out, sub)
        if not os.path.isdir(root):
            continue
        for p in sorted(glob.glob(os.path.join(root, "**", "*.md"), recursive=True)):
            try:
                t = Path(p).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            docs.append({"file": os.path.relpath(p, out).replace(os.sep, "/"), "text": t})
    for name in ("00-scope.md",):
        p = os.path.join(out, name)
        if os.path.isfile(p):
            docs.append({"file": name, "text": Path(p).read_text(encoding="utf-8", errors="ignore")})
    return docs


# ---------------------------------------------------------------- evidence
def extract_refs(card):
    refs = []

    def add(path, s, e=None):
        path = str(path or "").strip().strip("\"'`")
        if not path or path.startswith("http") or path.startswith("//"):
            return
        try:
            s = max(1, int(s))
            e = int(e) if e else s
        except (TypeError, ValueError):
            return
        ref = (path, s, max(s, e))
        if ref not in refs:
            refs.append(ref)

    def walk(v):
        if isinstance(v, dict):
            # 兼容两种常用引用形状：{"file":..., "start"/"line"/"lines":...}
            # 与 {"path":..., "line_start":..., "line_end":...}
            path = v.get("file") or v.get("path")
            if path and any(k in v for k in ("line", "start", "lines", "line_start")):
                line = v.get("lines")
                if line is None:
                    line = v.get("line")
                if line is None:
                    line = v.get("start")
                if line is None:
                    line = v.get("line_start")
                end = v.get("end") if v.get("end") is not None else v.get("line_end")
                if isinstance(line, str):
                    m = re.match(r"(\d+)(?:-(\d+))?", line)
                    if m:
                        add(path, m.group(1), m.group(2) or end)
                elif isinstance(line, int) and not isinstance(line, bool):
                    add(path, line, end)
            for vv in v.values():
                walk(vv)
        elif isinstance(v, (list, tuple)):
            for vv in v:
                walk(vv)
        elif isinstance(v, str):
            for m in REF_RE.finditer(v):
                add(m.group(1), m.group(2), m.group(3))
            for m in NOTE_REF_RE.finditer(v):
                add(m.group(1), m.group(2), m.group(3))

    for k in ("source", "refs", "sources", "code_ref", "ref", "file", "evidence",
              "source_refs", "front", "back", "text", "extra", "image_caption"):
        if k in card:
            walk(card[k])
    return refs


def _basename_index(code_root, cache):
    if "_basenames" not in cache:
        idx = {}
        for dirpath, dirnames, filenames in os.walk(code_root):
            dirnames[:] = [d for d in dirnames if d not in cp.SKIP_DIRS and not d.startswith(".")]
            for fn in filenames:
                idx.setdefault(fn, []).append(os.path.relpath(os.path.join(dirpath, fn), code_root).replace(os.sep, "/"))
        cache["_basenames"] = idx
    return cache["_basenames"]


def resolve_ref(ref, out, code_root, cache):
    path, s, e = ref
    path = path.replace("\\", "/")
    if path.startswith("./"):
        path = path[2:]
    # 若路径带工程根目录名，去掉前缀再试
    cands = [path]
    cb = os.path.basename(code_root.rstrip("/"))
    if path.startswith(cb + "/"):
        cands.append(path[len(cb) + 1:])
    roots = [code_root, os.path.join(out, "解读笔记"), os.path.join(out, "notes"), out]
    for root in roots:
        for c in cands:
            fp = c if os.path.isabs(c) else os.path.join(root, c)
            if os.path.isfile(fp):
                n = _line_count(fp, cache)
                if 1 <= s <= e <= n:
                    return True, fp
                return False, "%s 行号越界：%s:%d-%d（文件共 %d 行）" % (
                    os.path.basename(fp), path, s, e, n)
    # 短路径（如 index.js:12）：在全工程按 basename 唯一匹配
    if "/" not in path and not os.path.isabs(path):
        matches = _basename_index(code_root, cache).get(path) or []
        if len(matches) == 1:
            fp = os.path.join(code_root, matches[0])
            n = _line_count(fp, cache)
            if 1 <= s <= e <= n:
                return True, fp
            return False, "%s 行号越界：%s:%d-%d（文件共 %d 行）" % (path, matches[0], s, e, n)
        if len(matches) > 1:
            return False, "短路径 %s 匹配到 %d 个同名文件，不唯一：%s" % (
                path, len(matches), "、".join(matches[:3]))
    return False, "文件不存在：%s" % path


def evidence_audit(cards, out, code_root, seed, sample_size):
    cache = {}
    rows = []
    with_refs = 0
    for i, c in enumerate(cards):
        refs = extract_refs(c)
        if refs:
            with_refs += 1
        rows.append((i, c, refs))
    total = len(cards)
    coverage = round(with_refs / total, 4) if total else 0.0
    pool = [r for r in rows if r[2]]
    rng = random.Random(seed)
    picked = rng.sample(pool, min(sample_size, len(pool))) if pool else []
    sample, ok = [], 0
    for i, c, refs in picked:
        ref = refs[0]
        good, detail = resolve_ref(ref, out, code_root, cache)
        if good:
            ok += 1
        sample.append({"card": i, "point_id": c.get("point_id") or c.get("kid") or "-",
                       "front": str(c.get("front") or c.get("text") or "")[:48],
                       "ref": "%s:%d-%d" % ref, "ok": bool(good),
                       "reason": "" if good else detail})
    accuracy = round(ok / len(sample), 4) if sample else 0.0
    return {
        "total": total, "with_evidence": with_refs,
        "coverage": coverage, "target_coverage": 0.90, "coverage_ok": coverage >= 0.90,
        "sample_size": len(sample), "sample_ok": ok, "accuracy": accuracy,
        "target_accuracy": 0.90, "accuracy_ok": accuracy >= 0.90 if sample else False,
        "sample": sample,
    }


# ---------------------------------------------------------------- classify
def normalize_dim(v):
    if not isinstance(v, str):
        return None
    low = v.strip().lower()
    for dim, names in DIM_ALIASES.items():
        if low in names:
            return dim
    return None


def infer_dim(card):
    d = normalize_dim(card.get("dim") or card.get("dimension"))
    if d:
        return d, "explicit"
    if card.get("syntax_concept") or card.get("syntax_category"):
        return "syntax", "field"
    origin = card.get("image_origin")
    if origin in PAGE_ORIGINS:
        return "function", "image_origin"
    if origin == "code_shot":
        return "code", "image_origin"
    if card.get("type") == "code" or card.get("code_ref"):
        return "code", "type"
    scope = str(card.get("image_scope") or "").lower()
    ftype = str(card.get("figure_type") or "").lower()
    if scope in ("page", "frontend", "screen") or ftype == "page":
        return "function", "image_scope"
    if ftype in ("architecture", "directory", "tree", "layered", "module"):
        return "architecture", "figure_type"
    if ftype in ("er", "erd", "table"):
        return "data", "figure_type"
    if ftype in ("workflow", "sequence", "state", "logic"):
        return "logic", "figure_type"
    if scope in ("architecture", "diagram", "figure", "directory", "tree"):
        return "architecture", "image_scope"
    text = " ".join(str(x) for x in (
        card.get("front", ""), card.get("back", ""), card.get("text", ""),
        card.get("point_id", ""), card.get("category", ""), card.get("tags", ""),
        card.get("syntax_concept", ""))).lower()
    rules = [
        ("syntax", r"语法|syntax|闭包|原型链|装饰器|@annotation|响应式原理"),
        ("data", r"库表|表结构|数据库表|字段|entity|erd|sql|存储键|localstorage|索引"),
        ("api", r"接口|api|endpoint|http|请求封装|request\b|调用链|返回值"),
        ("architecture", r"架构|模块划分|分层|目录结构|启动流程|整体设计"),
        ("logic", r"逻辑|规则|校验|分支|状态机|异常|流程"),
    ]
    for dim, rx in rules:
        if re.search(rx, text):
            return dim, "keyword"
    return None, "none"


def not_applicable_from(out, docs):
    reasons = {}
    p = os.path.join(out, "plan", "content-coverage.json")
    d = _load_json(p)
    if isinstance(d, dict):
        na = d.get("not_applicable")
        if isinstance(na, dict):
            for k, v in na.items():
                dim = normalize_dim(k) or (k if k in DIMS else None)
                if dim and v:
                    reasons[dim] = str(v)
        elif isinstance(na, list):
            for item in na:
                if isinstance(item, dict):
                    dim = normalize_dim(item.get("dim") or item.get("name"))
                    reason = item.get("reason") or item.get("basis") or ""
                    if dim and reason:
                        reasons[dim] = str(reason)
        dims = d.get("dimensions")
        if isinstance(dims, dict):
            for k, v in dims.items():
                dim = normalize_dim(k)
                if dim and isinstance(v, dict) and str(v.get("status", "")).lower() == "not_applicable":
                    reasons.setdefault(dim, str(v.get("reason") or v.get("basis") or ""))
    # 文本声明：如「库表：不适用（纯前端无数据库）」
    aliases = {"function": "功能|页面", "architecture": "架构", "code": "代码", "syntax": "语法",
               "data": "库表|数据库|存储", "api": "接口", "logic": "逻辑"}
    for doc in docs:
        for dim, names in aliases.items():
            if dim in reasons:
                continue
            m = re.search(r"(?:%s)[^。\n]{0,24}不适用[^。\n]{0,60}" % names, doc["text"])
            if m:
                reasons[dim] = "%s：%s" % (doc["file"], m.group(0).strip())
    return reasons


# ---------------------------------------------------------------- dimensions
def figure_files(out):
    out_files = []
    for sub in ("gen/figs", "figs", "gen/assets"):
        root = os.path.join(out, sub)
        if not os.path.isdir(root):
            continue
        for p in sorted(glob.glob(os.path.join(root, "**", "*.*"), recursive=True)):
            ext = os.path.splitext(p)[1].lower()
            if ext not in (".png", ".jpg", ".jpeg", ".svg", ".webp"):
                continue
            low = os.path.basename(p).lower()
            if any(k in low for k in ("arch", "tree", "dir", "module", "layer", "flow",
                                      "sequence", "seq", "state", "er", "table", "架构",
                                      "目录", "流程", "时序", "状态", "表结构")):
                out_files.append(os.path.relpath(p, out).replace(os.sep, "/"))
    return out_files


def page_candidates_info(code_map, profile):
    cands = 0
    if isinstance(code_map, dict):
        pc = code_map.get("page_candidates")
        if isinstance(pc, list) and pc:
            cands = len([x for x in pc if isinstance(x, dict)])
        else:
            fe = code_map.get("frontend_pages") or {}
            if isinstance(fe, dict) and fe.get("has_pages"):
                cands = int(fe.get("candidate_count") or 1)
    if not cands and isinstance(profile, dict):
        cc = profile.get("content_candidates") or {}
        try:
            cands = int(cc.get("pages") or 0)
        except (TypeError, ValueError):
            cands = 0
    return cands


def eval_page_plan(out, code_root, code_map, profile, cards):
    path = os.path.join(out, "plan", "pages.json")
    fe = page_candidates_info(code_map, profile)
    page_cards = [c for c in cards if c.get("image_origin") in PAGE_ORIGINS]
    res = {"path": path if os.path.isfile(path) else None, "frontend_candidates": fe,
           "selected": 0, "page_cards": len(page_cards),
           "by_origin": {"page_live": sum(1 for c in page_cards if c.get("image_origin") == "page_live"),
                         "page_mock": sum(1 for c in page_cards if c.get("image_origin") == "page_mock")},
           "checks": []}

    def ck(cid, ok, msg, sev="fail"):
        res["checks"].append({"id": cid, "status": "pass" if ok else sev, "msg": msg})
        return ok

    if not os.path.isfile(path):
        if fe > 0:
            ck("page_plan_missing", False,
               "有 %d 个前端页面候选但缺 plan/pages.json：必须选核心页面并出页面截图" % fe)
        else:
            ck("page_plan_missing", True, "无前端页面候选，未要求 plan/pages.json")
        return res
    plan = _load_json(path)
    if not isinstance(plan, dict):
        ck("page_plan_invalid", False, "plan/pages.json 不是合法 JSON")
        return res
    pages = [p for p in (plan.get("pages") or []) if isinstance(p, dict)]
    selected = [p for p in pages if p.get("selected")]
    res["selected"] = len(selected)
    if not selected:
        reason = plan.get("reason") or plan.get("empty_reason")
        if fe > 0:
            ck("page_plan_empty", False,
               "有 %d 个前端页面候选但清单无 selected 页面" % fe)
        elif reason:
            ck("page_plan_empty", True, "清单无选中页，已写 reason：%s" % str(reason)[:60])
        else:
            ck("page_plan_empty", False, "清单无 selected 页面且未写 reason")
        return res
    root = plan.get("root") or code_root
    missing_src, bad_src = 0, []
    for p in selected:
        srcs = [s for s in (p.get("sources") or []) if isinstance(s, dict)]
        if not srcs:
            bad_src.append("%s 缺 sources" % (p.get("name") or "?"))
            continue
        for s in srcs:
            f = str(s.get("file") or "")
            if f and not (os.path.isfile(f) or os.path.isfile(os.path.join(root, f))):
                missing_src += 1
                bad_src.append("%s 源码不存在:%s" % (p.get("name") or "?", f))
    ck("page_plan_sources", not bad_src,
       "选中 %d 页，sources 均可核对" % len(selected) if not bad_src
       else "页面清单源码问题：%s" % "；".join(bad_src[:4]))
    if page_cards:
        ck("page_cards", True, "已挂页面截图卡 %d 张（live=%d, mock=%d）" % (
            len(page_cards), res["by_origin"]["page_live"], res["by_origin"]["page_mock"]))
    else:
        ck("page_cards", False, "页面清单选中 %d 页，但卡片没有挂 page_live/page_mock 截图" % len(selected))
    if len(selected) < min(3, fe) and fe > 0:
        res["checks"].append({"id": "page_coverage", "status": "warn",
                              "msg": "选中 %d 页 < 页面候选 %d 的至少 3 页抽样建议" % (len(selected), fe)})
    if fe >= 10 and len(selected) < min(5, fe):
        res["checks"].append({"id": "page_coverage_low", "status": "warn",
                              "msg": "前端页面候选达 %d 页但仅预选/选中 %d 页；解读代码涉及前端页面应尽量多覆盖主要页面（实拍优先，跑不起来用静态模拟），"
                                     "若因专题范围收窄不选需说明理由" % (fe, len(selected))})
    return res


def dims_audit(cards, profile, out, docs, code_map, pageinfo, figure_list):
    counts = {d: 0 for d in DIMS}
    explicit = {d: 0 for d in DIMS}
    inferred = {}
    classified = []
    for c in cards:
        d, how = infer_dim(c)
        classified.append((c, d, how))
        if d:
            counts[d] += 1
            if how == "explicit":
                explicit[d] += 1
            else:
                inferred[d] = inferred.get(d, 0) + 1
    total = len(cards)
    na = not_applicable_from(out, docs)
    profile = profile or {}
    dm = profile.get("data_model") or {}
    api = profile.get("api_inventory") or {}
    storage_kind = dm.get("storage_kind") or "none"
    has_tables = bool(dm.get("tables")) or bool(dm.get("storage_keys"))
    has_api = bool(api.get("endpoints")) or bool(api.get("wrappers")) or int(api.get("frontend_calls") or 0) > 0

    code_cards = []
    code_shots = []
    for c, d, _ in classified:
        origin = c.get("image_origin")
        if origin == "code_shot":
            code_shots.append(c)
        elif d == "code" and c.get("type") == "code":
            code_cards.append(c)
    code_text_n = len(code_cards)
    code_shot_n = len(code_shots)
    code_ratio = round(code_text_n / total, 4) if total else 0.0
    shot_ratio = round(code_shot_n / total, 4) if total else 0.0
    syntax_cards = [c for c, d, _ in classified if d == "syntax"]
    syntax_categories = sorted({str(c.get("syntax_category")) for c in syntax_cards
                                if c.get("syntax_category") in ("language", "framework", "build")})
    syntax_ratio = round(len(syntax_cards) / total, 4) if total else 0.0
    logic_cards = [c for c, d, _ in classified if d == "logic"]
    arch_cards = [c for c, d, _ in classified if d == "architecture"]
    data_cards = [c for c, d, _ in classified if d == "data"]
    api_cards = [c for c, d, _ in classified if d == "api"]
    func_cards = [c for c, d, _ in classified if d == "function"]

    dims = {}

    def put(dim, status, reason, extra=None):
        entry = {"status": status, "cards": counts.get(dim, 0), "reason": reason}
        if extra:
            entry.update(extra)
        if dim in na:
            entry["not_applicable_reason"] = na[dim]
        dims[dim] = entry

    # 功能
    page_live = pageinfo["by_origin"]["page_live"]
    page_mock = pageinfo["by_origin"]["page_mock"]
    if pageinfo["page_cards"] > 0:
        put("function", "pass", "已含前端页面截图卡 %d 张（实拍 %d / 静态复刻 %d）" % (
            pageinfo["page_cards"], page_live, page_mock),
            {"page_live": page_live, "page_mock": page_mock})
    elif dims_na_ok("function", na):
        put("function", "not_applicable", na["function"])
    elif pageinfo["frontend_candidates"] > 0:
        put("function", "fail", "有 %d 个前端页面候选但无 page_live/page_mock 页面截图卡" % pageinfo["frontend_candidates"])
    else:
        put("function", "not_applicable", "工程画像未发现前端页面候选（无页面截图可拍）")
    # 架构
    if arch_cards:
        put("architecture", "pass", "架构维卡片 %d 张" % len(arch_cards),
            {"figure_files": len(figure_list)})
    elif figure_list:
        put("architecture", "warn", "存在 %d 个架构/流程/目录图文件，但未挂 architecture 维卡片" % len(figure_list),
            {"figure_files": len(figure_list)})
    elif dims_na_ok("architecture", na):
        put("architecture", "not_applicable", na["architecture"])
    else:
        put("architecture", "fail", "缺少架构图/架构维卡片")
    # 代码
    # 目标：文字代码卡 8–12 张且占 12–25%。总量大时 12 张封顶会与 12% 占比数学互斥
    # （如 110 张牌组 12% 需 ≥14 张），张数上限按总量动态放宽，占比仍严格按 12–25% 把关。
    code_lo = max(8, int(math.ceil(0.12 * total))) if total else 8
    code_hi = max(12, int(math.floor(0.25 * total))) if total else 12
    target_ok = (code_lo <= code_text_n <= code_hi and 0.12 <= code_ratio <= 0.25
                 and code_shot_n <= 5 and shot_ratio <= 0.25)
    if code_text_n == 0:
        put("code", "fail", "缺文字代码卡（type=code），要求 %d–%d 张、占比 12–25%%" % (code_lo, code_hi),
            {"code_cards": 0, "code_shots": code_shot_n})
    elif target_ok:
        put("code", "pass", "文字代码卡 %d 张（%.1f%%），代码截图 %d 张（%.1f%%）" % (
            code_text_n, code_ratio * 100, code_shot_n, shot_ratio * 100),
            {"code_cards": code_text_n, "code_shots": code_shot_n,
             "code_ratio": code_ratio, "code_shot_ratio": shot_ratio})
    else:
        put("code", "warn", "文字代码卡 %d 张（%.1f%%）/ 代码截图 %d 张（%.1f%%），目标 %d–%d 张(12–25%%)、截图 ≤5 张(≤25%%)" % (
            code_text_n, code_ratio * 100, code_shot_n, shot_ratio * 100, code_lo, code_hi),
            {"code_cards": code_text_n, "code_shots": code_shot_n,
             "code_ratio": code_ratio, "code_shot_ratio": shot_ratio})
    # 语法
    if not syntax_cards:
        if dims_na_ok("syntax", na):
            put("syntax", "not_applicable", na["syntax"])
        else:
            put("syntax", "fail", "缺语法维卡片（syntax_concept 绑定真实代码）；要求 6–12 张")
    else:
        ok = (6 <= len(syntax_cards) <= 12 and 0.10 <= syntax_ratio <= 0.15
              and set(syntax_categories) >= {"language", "framework", "build"})
        if ok:
            put("syntax", "pass", "语法卡 %d 张（%.1f%%），覆盖 language/framework/build" % (
                len(syntax_cards), syntax_ratio * 100),
                {"categories": syntax_categories, "ratio": syntax_ratio})
        else:
            put("syntax", "warn", "语法卡 %d 张（%.1f%%），分类覆盖 %s；目标 6–12 张(10–15%%) 且覆盖 language/framework/build 三类" % (
                len(syntax_cards), syntax_ratio * 100, syntax_categories or "无"),
                {"categories": syntax_categories, "ratio": syntax_ratio})
    # 库表 / 存储
    if data_cards:
        put("data", "pass", "库表/存储维卡片 %d 张（storage_kind=%s）" % (len(data_cards), storage_kind),
            {"storage_kind": storage_kind})
    elif dims_na_ok("data", na):
        put("data", "not_applicable", na["data"])
    elif storage_kind == "none" and not has_tables:
        put("data", "not_applicable", "工程无库表/实体/本地存储键（画像 storage_kind=none）")
    else:
        put("data", "fail", "存在库表/实体/存储键（storage_kind=%s，表 %d / 存储键 %d）但未输出库表设计卡" % (
            storage_kind, len(dm.get("tables") or []), len(dm.get("storage_keys") or [])))
    # 接口
    if api_cards:
        put("api", "pass", "接口维卡片 %d 张（endpoints=%d，frontend_calls=%d，wrappers=%d）" % (
            len(api_cards), len(api.get("endpoints") or []), int(api.get("frontend_calls") or 0),
            len(api.get("wrappers") or [])))
    elif dims_na_ok("api", na):
        put("api", "not_applicable", na["api"])
    elif has_api:
        put("api", "fail", "工程有接口/请求封装线索（endpoints=%d，frontend_calls=%d，wrappers=%d）但未输出接口设计卡" % (
            len(api.get("endpoints") or []), int(api.get("frontend_calls") or 0),
            len(api.get("wrappers") or [])))
    else:
        put("api", "not_applicable", "无后端接口/请求封装线索（纯前端或内存数据）")
    # 逻辑
    if logic_cards:
        put("logic", "pass", "逻辑维卡片 %d 张" % len(logic_cards))
    elif dims_na_ok("logic", na):
        put("logic", "not_applicable", na["logic"])
    else:
        put("logic", "fail", "缺逻辑维卡片（流程/规则/校验/分支/异常）")
    return dims, {"code_cards": code_text_n, "code_shots": code_shot_n,
                  "code_ratio": code_ratio, "code_shot_ratio": shot_ratio,
                  "syntax_cards": len(syntax_cards),
                  "syntax_ratio": syntax_ratio, "syntax_categories": syntax_categories,
                  "page_live": page_live, "page_mock": page_mock,
                  "figure_files": figure_list}


def dims_na_ok(dim, na):
    return dim in na and bool(str(na[dim]).strip())


# ---------------------------------------------------------------- type checks
def _check(checks, cid, ok, msg, sev="fail"):
    checks.append({"id": cid, "status": "pass" if ok else sev, "msg": msg})
    return ok


def type_checks(profile, cards, out, code_root, code_map, docs, pageinfo, text):
    ptype = (profile or {}).get("project_type") or "unknown"
    checks = []
    total_pages = 0
    mini = ((profile.get("routes") or {}).get("miniprogram") or {})
    uni = ((profile.get("routes") or {}).get("uni_app") or {})
    gradle = profile.get("gradle") or {}
    risk = profile.get("risk_flags") or []
    risk_names = sorted({r.get("name") for r in risk if r.get("name")})
    risk_mentioned = [n for n in risk_names if n in text]

    def page_plan_check():
        agg = "pass"
        for ch in pageinfo.get("checks") or []:
            checks.append(dict(ch))
            if ch["status"] == "fail":
                agg = "fail"
            elif ch["status"] == "warn" and agg == "pass":
                agg = "warn"
        return agg

    if ptype == "mini_program":
        total_pages = int(mini.get("total_pages") or 0)
        _check(checks, "mini_pages_parsed", total_pages > 0,
               "app.json 解析到主包 %d / 分包 %d / 共 %d 页" % (
                   mini.get("main_pages", 0), mini.get("sub_pages", 0), total_pages))
        wrappers = (profile.get("api_inventory") or {}).get("wrappers") or []
        if wrappers:
            w0 = wrappers[0].get("file") or ""
            ok = bool(re.search(r"request|封装|request\s*/\s*index", text, re.I)) or \
                any((w.get("file") or "") in text for w in wrappers[:4])
            _check(checks, "mini_request_wrapper", ok,
                   "已识别请求封装 %s（%d 个封装）%s" % (
                       w0, len(wrappers), "，笔记已提及" if ok else "，但笔记未提请求封装"))
            for w in (profile.get("api_inventory") or {}).get("unused_wrappers") or []:
                checks.append({"id": "mini_unused_wrapper", "status": "warn",
                               "msg": "%s 未被引用（references=0），需说明是真封装还是死代码" % w.get("file")})
        if risk_names:
            ok = bool(risk_mentioned)
            _check(checks, "mini_env_switches", ok,
                   "环境/调试开关 %d 个（%s），笔记提及 %s" % (
                       len(risk_names), "、".join(risk_names[:6]), "、".join(risk_mentioned[:6]) or "无"))
        if int(mini.get("sub_pages") or 0) > 0 and "分包" not in text:
            checks.append({"id": "mini_subpackage", "status": "warn",
                           "msg": "有 %d 个分包页面但笔记未提分包" % int(mini.get("sub_pages") or 0)})
        tabbar = int((profile.get("routes") or {}).get("miniprogram", {}).get("tabbar") or 0)
        if tabbar > 0 and not re.search(r"tabBar|选项卡|底部导航", text, re.I):
            checks.append({"id": "mini_tabbar", "status": "warn",
                           "msg": "TabBar 有 %d 项但笔记未提 TabBar" % tabbar})
        page_plan_check()
    elif ptype == "uni_app_m8":
        rfiles = uni.get("router_files") or []
        rpages = int(uni.get("router_pages") or 0)
        _check(checks, "uni_router_js", bool(rfiles) and rpages > 0 and bool(re.search(r"router\.js|router", text, re.I)),
               "router.js %d 个（估算 %d 页）%s" % (
                   len(rfiles), rpages, "，笔记已提及路由来源" if re.search(r"router\.js|router", text, re.I) else "，但笔记未提 router.js 路由来源"))
        cmds = []
        for b in profile.get("build_matrix") or []:
            for s in b.get("scripts") or []:
                if s.get("command"):
                    cmds.append(s["command"])
            if b.get("uni_targets"):
                cmds.extend("build:" + t for t in b["uni_targets"])
        has_uni_platform = any("UNI_PLATFORM" in c for c in cmds)
        platform_ok = bool(re.search(r"UNI_PLATFORM|build:(?:h5|mp-weixin|app-plus)|构建|platform", text, re.I))
        if has_uni_platform:
            _check(checks, "uni_platform_build", platform_ok,
                   "构建脚本含 UNI_PLATFORM（默认 %s）%s" % (
                       next((c for c in cmds if "build:h5" in c), "npm run build:h5"),
                       "，笔记已提构建/平台" if platform_ok else "，但笔记未提 UNI_PLATFORM/构建脚本"))
        if risk_names:
            _check(checks, "uni_env_switches", bool(risk_mentioned),
                   "环境/调试开关 %d 个（%s），笔记提及 %s" % (
                       len(risk_names), "、".join(risk_names[:6]), "、".join(risk_mentioned[:6]) or "无"))
        page_plan_check()
    elif ptype == "traditional_h5_oa":
        subs = profile.get("subapps") or []
        missing = []
        for s in subs:
            p = s.get("path") or ""
            if p == ".":
                continue
            if p not in text and os.path.basename(p) not in text:
                missing.append(p)
        _check(checks, "oa_subapp_boundary", not missing,
               "子应用边界 %d 个%s" % (len(subs), "，均已在笔记/00-scope 声明" if not missing
                                   else "，缺少边界提及：%s" % "、".join(missing[:6])))
        readmes = ((profile.get("routes") or {}).get("oa") or {}).get("readmes") or []
        if readmes:
            _check(checks, "oa_readme_reconcile", "README" in text or "readme" in text.lower(),
                   "README/页面配置线索 %d 份%s" % (
                       len(readmes), "，笔记已对账" if ("README" in text or "readme" in text.lower())
                       else "，但笔记未提 README 页面配置对账"))
        page_plan_check()
    elif ptype == "android_gradle":
        incl = gradle.get("included") or []
        commented = [x.get("module") if isinstance(x, dict) else x for x in (gradle.get("commented") or [])]
        not_incl = gradle.get("dirs_not_included") or []
        needed = []
        for m in incl + commented + not_incl:
            if m and m not in text and m not in needed:
                needed.append(m)
        _check(checks, "android_gradle_modules", not needed,
               "settings.gradle：生效 %s，注释 %s，未 include 目录 %s%s" % (
                   incl, commented, not_incl,
                   "，均已在笔记说明" if not needed else "，笔记缺少说明：%s" % "、".join(needed)))
        launchers, apps = [], []
        for b in profile.get("build_matrix") or []:
            apps.extend(b.get("manifest_application") or [])
            launchers.extend(b.get("manifest_launchers") or [])
        if apps:
            miss_app = []
            for a in apps:
                name = a.get("name") or ""
                short = name.rsplit(".", 1)[-1]
                if name not in text and short not in text:
                    miss_app.append(short or name)
            _check(checks, "android_manifest_application", not miss_app,
                   "Manifest Application：%s%s" % (
                       "、".join((a.get("name") or "").rsplit(".", 1)[-1] for a in apps),
                       "，笔记已说明" if not miss_app else "，笔记缺少：%s" % "、".join(miss_app)))
        if launchers:
            miss_l = []
            for a in launchers:
                name = a.get("name") or ""
                short = name.rsplit(".", 1)[-1]
                if name not in text and short not in text:
                    miss_l.append(short)
            if miss_l:
                checks.append({"id": "android_launcher", "status": "warn",
                               "msg": "Manifest LauncherActivity 未提及：%s" % "、".join(miss_l)})
    elif ptype == "java_spring":
        eps = (profile.get("api_inventory") or {}).get("endpoints") or []
        if eps:
            hit = False
            for e in eps:
                p = str(e.get("path") or "")
                if p and (p in text or p.strip("/").split("/")[-1] in text):
                    hit = True
                    break
            if not hit:
                hit = bool(re.search(r"Controller|接口|端点|endpoint", text, re.I))
            _check(checks, "java_endpoints", hit,
                   "接口注解端点 %d 个%s" % (len(eps), "，笔记已覆盖" if hit else "，笔记未提任何接口路径/Controller"))
        subs = [s.get("path") or "" for s in (profile.get("subapps") or [])]
        need_layers = [x for x in ("service", "dao", "api") if any(x in (s or "").lower() for s in subs)]
        missing_layers = []
        if any("service" in s.lower() for s in subs) and not re.search(r"service|服务", text, re.I):
            missing_layers.append("service")
        if any("api" in s.lower() for s in subs) and not re.search(r"api|接口定义|声明层", text, re.I):
            missing_layers.append("api")
        tables = (profile.get("data_model") or {}).get("tables") or []
        if tables and not re.search(r"dao|mapper|持久|数据访问|repository", text, re.I):
            missing_layers.append("dao/mapper")
        _check(checks, "java_api_service_dao", not missing_layers,
               "分层模块 %s；缺失层说明：%s" % (
                   "、".join(need_layers) or "未识别",
                   "、".join(missing_layers) if missing_layers else "无"))
        if eps:
            _check(checks, "java_double_validation", bool(re.search(r"校验|@Valid|@NotNull|参数检查|双层|validator", text, re.I)),
                   "接口双层校验说明%s" % ("已覆盖" if re.search(r"校验|@Valid|@NotNull|参数检查|双层|validator", text, re.I) else "缺失"))
        # Redis：只在工程/资料明确出现时强制
        redis_expected = "redis" in json.dumps(code_map or {}, ensure_ascii=False).lower() or \
            any("redis" in str(h).lower() for h in (profile.get("logic_hints") or [])) or \
            "redis" in text.lower()
        if redis_expected:
            _check(checks, "java_redis", "redis" in text.lower(),
                   "工程/资料出现 Redis 线索%s" % ("，笔记已覆盖" if "redis" in text.lower() else "，但笔记未提 Redis"))
        _check(checks, "java_logging", bool(re.search(r"日志|log(?:ger)?\b", text, re.I)),
               "日志链路说明%s" % ("已覆盖" if re.search(r"日志|log(?:ger)?\b", text, re.I) else "缺失"))
    elif ptype == "multi_end_matrix":
        matrix = ((profile.get("routes") or {}).get("matrix") or [])
        _check(checks, "multi_matrix_rows", len(matrix) >= 2,
               "端目录矩阵 %d 行：%s" % (len(matrix), "、".join(m.get("path", "") for m in matrix)))
        missing = []
        for m in matrix:
            p = m.get("path") or ""
            if p and p not in text and os.path.basename(p) not in text:
                missing.append(p)
        _check(checks, "multi_matrix_mentioned", not missing,
               "矩阵行均已在笔记出现" if not missing else "矩阵行缺少：%s" % "、".join(missing))
        _check(checks, "multi_version_dimension", bool(re.search(r"\d+\.\d+", text)),
               "端 × 子应用 × 版本：%s" % ("笔记含版本号" if re.search(r"\d+\.\d+", text) else "笔记未出现任何版本号"))
        page_plan_check()
    else:
        page_plan_check()
    # 聚合状态
    statuses = [c["status"] for c in checks]
    agg = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
    return {"type": ptype, "status": agg, "checks": checks}


# ---------------------------------------------------------------- anti hallucination / boundary
def anti_hallucination_audit(cards, docs):
    leaks, static_live, sugg = [], [], []
    # 敏感值：只记录位置，不记录原值
    for i, c in enumerate(cards):
        for kind in set(cp.find_secrets_in_text(_card_text(c))):
            # find_secrets_in_text 返回 (line_no, kind)
            leaks.append({"where": "cards[%d]" % i, "card": c.get("point_id") or c.get("kid") or "-",
                          "field": "text", "kind": kind[1]})
    for doc in docs:
        for ln, kind in cp.find_secrets_in_text(doc["text"]):
            leaks.append({"where": doc["file"], "line": ln, "kind": kind})
    for i, c in enumerate(cards):
        origin = c.get("image_origin")
        cap = str(c.get("image_caption") or "")
        body = str(c.get("front") or "") + " " + str(c.get("back") or "") + " " + str(c.get("text") or "")
        if origin == "page_mock":
            if not cap.startswith("页面复刻（静态）："):
                static_live.append({"card": c.get("point_id") or c.get("kid") or i,
                                    "reason": "page_mock 图注未以「页面复刻（静态）：」开头"})
            if re.search(r"页面实拍|真机|运行截图", body) and "静态" not in body and "复刻" not in body:
                static_live.append({"card": c.get("point_id") or c.get("kid") or i,
                                    "reason": "page_mock 卡片文案出现实拍/真机/运行截图表述"})
        elif origin not in PAGE_ORIGINS and c.get("image") and re.search(r"页面实拍|真机截图|运行截图", cap + body):
            static_live.append({"card": c.get("point_id") or c.get("kid") or i,
                                "reason": "页面图未标 image_origin（page_live/page_mock）却使用实拍类表述"})
        txt = body
        if re.search(r"(建议|可以改|推荐)[^。\n]{0,20}(改为|增加|改用|加上|引入)", txt) and "[AI建议]" not in txt:
            sugg.append({"card": c.get("point_id") or c.get("kid") or i,
                         "reason": "含改进建议但未标 [AI建议]"})
    return {"sensitive_leaks": leaks, "static_as_live": static_live,
            "unmarked_ai_suggestions": sugg}


def boundary_audit(out, profile, docs, text):
    scope_docs = [d["file"] for d in docs if d["file"].endswith("00-scope.md")]
    subs = [s.get("path") for s in (profile or {}).get("subapps") or [] if s.get("path") not in (None, "")]
    multi = len(subs) > 1
    corpus = text
    missing = []
    for p in subs:
        if p == ".":
            continue
        if p not in corpus and os.path.basename(p) not in corpus:
            missing.append(p)
    ok = bool(scope_docs) and not missing
    if not scope_docs and not multi:
        # 单工程也需有范围声明；允许笔记正文写明 范围/边界
        ok = bool(re.search(r"边界|范围|不包含|不在本轮", text)) and not missing
    return {"ok": ok, "scope_docs": scope_docs, "subapps": len(subs),
            "missing_subapps": missing,
            "reason": "边界声明齐全" if ok else
            ("缺 00-scope.md 边界文件" if not scope_docs else "边界未覆盖子应用：%s" % "、".join(missing[:6]))}


# ---------------------------------------------------------------- scores / reports
def score_all(ev, dims, anti, boundary, tcheck, visual):
    def dim_score(d):
        st = dims[d]["status"]
        return {"pass": 100, "warn": 60, "not_applicable": 100, "fail": 0}.get(st, 0)
    completeness = round(sum(dim_score(d) for d in DIMS) / len(DIMS), 1)
    acc = round(ev["accuracy"] * 100, 1)
    evid = round(ev["coverage"] * 100, 1)
    anti_s = max(0.0, 100.0 - 25 * len(anti["sensitive_leaks"]) - 15 * len(anti["static_as_live"])
                 - 5 * len(anti["unmarked_ai_suggestions"]))
    repro = 100.0
    if not boundary["ok"]:
        repro -= 25
    failed_types = sum(1 for c in (tcheck.get("checks") or []) if c["status"] == "fail")
    repro = max(0.0, repro - 15 * failed_types)
    vis = visual.get("score", 0.0)
    scores = {"准确性": acc, "证据充分性": evid, "完整性": completeness,
              "图示覆盖": round(vis, 1), "反幻觉与脱敏": round(anti_s, 1), "可复现": round(repro, 1)}
    overall = round(scores["准确性"] * 0.2 + scores["证据充分性"] * 0.2 + scores["完整性"] * 0.2 +
                    scores["图示覆盖"] * 0.1 + scores["反幻觉与脱敏"] * 0.2 + scores["可复现"] * 0.1, 1)
    grade = "A" if overall >= 90 else "B" if overall >= 80 else "C" if overall >= 65 else "D"
    return scores, overall, grade


def visual_score(dims, pageinfo, figure_list, quality):
    s = 0.0
    if dims["function"]["status"] in ("pass", "not_applicable"):
        s += 35 if (pageinfo.get("page_cards") or dims["function"]["status"] == "not_applicable") else 0
    if dims["architecture"]["status"] in ("pass", "not_applicable"):
        s += 25 if (figure_list or dims["architecture"]["status"] == "not_applicable") else 5
    if dims["code"]["status"] == "pass":
        s += 20
    elif quality.get("code_cards", 0) or quality.get("code_shots", 0):
        s += 10
    if dims["data"]["status"] in ("pass", "not_applicable"):
        s += 10
    if dims["api"]["status"] in ("pass", "not_applicable"):
        s += 10
    return min(100.0, s)


def render_md(rep):
    L = ["# 代码解读审计报告（%s）" % rep["theme"], "",
         "- 工程根：`%s`" % rep["code_root"],
         "- 工程类型：`%s`" % rep["project_type"],
         "- 卡片数：%d；生成时间：%s" % (rep["cards_total"], rep["generated_at"]),
         "- 结论：**%s**（总分 %.1f / 100，等级 %s）" % (
             rep["overall"]["status"], rep["scores_summary"]["overall"], rep["scores_summary"]["grade"]),
         "- strict 阻断：%s" % ("是：" + "；".join(rep["overall"]["blockers"]) if rep["overall"]["blockers"] else "否"),
         "", "## 一、证据与抽样", "",
         "- 证据覆盖率：%.1f%%（%d / %d，目标 ≥90%%）" % (
             rep["evidence"]["coverage"] * 100, rep["evidence"]["with_evidence"], rep["evidence"]["total"]),
         "- 固定种子抽样：%d 条，通过 %d 条，准确率 %.1f%%（目标 ≥90%%）" % (
             rep["evidence"]["sample_size"], rep["evidence"]["sample_ok"], rep["evidence"]["accuracy"] * 100)]
    bad = [s for s in rep["evidence"]["sample"] if not s["ok"]]
    for s in bad[:8]:
        L.append("  - 未通过：`%s`（%s）— %s" % (s["ref"], s["point_id"], s["reason"]))
    L += ["", "## 二、七维覆盖", "", "| 维度 | 状态 | 卡片 | 说明 |", "|---|---|---|---|"]
    for d in DIMS:
        e = rep["dimensions"][d]
        L.append("| %s（%s） | %s | %d | %s |" % (DIM_CN[d], d, e["status"], e["cards"], e["reason"]))
    L += ["", "## 三、占比指标", "",
          "- 文字代码卡：%d（%.1f%%）；代码截图：%d（%.1f%%）" % (
              rep["quality"]["code_cards"], rep["quality"]["code_ratio"] * 100,
              rep["quality"]["code_shots"], rep["quality"].get("code_shot_ratio", 0) * 100),
          "- 语法卡：%d（%.1f%%），分类覆盖：%s" % (
              rep["quality"]["syntax_cards"], rep["quality"]["syntax_ratio"] * 100,
              "、".join(rep["quality"]["syntax_categories"]) or "无"),
          "- 页面截图：live %d / mock %d；架构/流程/ER 图文件：%d" % (
              rep["quality"]["page_live"], rep["quality"]["page_mock"], len(rep["quality"]["figure_files"]))]
    tc = rep["type_checks"]
    L += ["", "## 四、分类型验收（%s：%s）" % (tc["type"], tc["status"]), ""]
    for c in tc["checks"]:
        L.append("- [%s] `%s`：%s" % (c["status"], c["id"], c["msg"]))
    L += ["", "## 五、边界与反幻觉", "",
          "- 边界：%s（%s）" % ("通过" if rep["boundary"]["ok"] else "未通过", rep["boundary"]["reason"]),
          "- 敏感值泄露：%d 处" % len(rep["anti_hallucination"]["sensitive_leaks"]),
          "- 静态复刻冒充实拍/来源不明：%d 处" % len(rep["anti_hallucination"]["static_as_live"]),
          "- 未标 [AI建议] 的改进建议：%d 处" % len(rep["anti_hallucination"]["unmarked_ai_suggestions"])]
    for key, label in (("sensitive_leaks", "泄露"), ("static_as_live", "页面来源"), ("unmarked_ai_suggestions", "AI建议")):
        for it in rep["anti_hallucination"][key][:10]:
            L.append("  - %s：%s" % (label, json.dumps(it, ensure_ascii=False)))
    L += ["", "## 六、六维评分", "", "| 维度 | 得分 |", "|---|---|"]
    for k, v in rep["scores"].items():
        L.append("| %s | %.1f |" % (k, v))
    L += ["", "> 凭据只记录位置与类别，不记录原值。默认退出码 0；`--strict` 对泄露/缺边界/类型硬项 fail/七维缺维无依据返回非 0。", ""]
    return "\n".join(L)


def audit(out, code_root, code_map_path=None, profile_path=None, strict=False,
          sample_size=20, seed=20261228, cards_override=None, notes_root=None,
          report_dir=None):
    out = os.path.abspath(os.path.expanduser(out))
    code_root = os.path.abspath(os.path.expanduser(code_root))
    if not os.path.isdir(out):
        raise SystemExit("专题目录不存在：%s" % out)
    if not os.path.isdir(code_root):
        raise SystemExit("工程目录不存在：%s" % code_root)
    code_map = None
    if code_map_path and os.path.isfile(code_map_path):
        code_map = _load_json(code_map_path)
    else:
        for rel in ("gen/code-map.json", "plan/code-map.json", "code-map.json"):
            p = os.path.join(out, rel)
            if os.path.isfile(p):
                code_map = _load_json(p)
                code_map_path = p
                break
    if code_map is None:
        code_map = {}
    profile = None
    if profile_path and os.path.isfile(profile_path):
        profile = _load_json(profile_path)
    if profile is None and isinstance(code_map, dict) and isinstance(code_map.get("project_profile"), dict):
        profile = code_map["project_profile"]
    if profile is None:
        for rel in ("gen/project_profile.json", "plan/project_profile.json",
                    "plan/code-profile.json"):
            p = os.path.join(out, rel)
            if os.path.isfile(p):
                profile = _load_json(p)
                break
    if profile is None:
        profile = cp.scan_profile(code_root, exclude_abs=[out], max_files=12000)

    cards = cards_override if isinstance(cards_override, list) else load_cards(out)
    atoms = load_atoms(out)
    docs = load_notes(out)
    if notes_root:
        nr = os.path.abspath(os.path.expanduser(notes_root))
        if nr != out:
            docs.extend(load_notes(nr))
    # 去重（同文件只算一次）
    seen_docs, uniq_docs = set(), []
    for d in docs:
        if d["file"] not in seen_docs:
            seen_docs.add(d["file"])
            uniq_docs.append(d)
    docs = uniq_docs
    text = "\n".join(_card_text(c) for c in cards) + "\n" + "\n".join(d["text"] for d in docs)
    ev = evidence_audit(cards, out, code_root, seed, sample_size)
    pageinfo = eval_page_plan(out, code_root, code_map, profile, cards)
    figs = figure_files(out)
    dims, quality = dims_audit(cards, profile, out, docs, code_map, pageinfo, figs)
    anti = anti_hallucination_audit(cards, docs)
    boundary = boundary_audit(out, profile, docs, text)
    tcheck = type_checks(profile, cards, out, code_root, code_map, docs, pageinfo, text)
    vis_payload = dict(quality)
    visual = {"score": visual_score(dims, pageinfo, figs, quality)}
    scores, overall, grade = score_all(ev, dims, anti, boundary, tcheck, visual)
    blockers = []
    if anti["sensitive_leaks"]:
        blockers.append("敏感值泄露 %d 处" % len(anti["sensitive_leaks"]))
    if not boundary["ok"]:
        blockers.append("缺边界：" + boundary["reason"])
    failed_dim = [DIM_CN[d] for d in DIMS if dims[d]["status"] == "fail"]
    if failed_dim:
        blockers.append("七维缺维且无依据：" + "、".join(failed_dim))
    failed_tc = [c["id"] for c in tcheck.get("checks") or [] if c["status"] == "fail"]
    if failed_tc:
        blockers.append("类型硬项缺失：" + "、".join(failed_tc))
    if anti["static_as_live"]:
        blockers.append("页面来源表述风险 %d 处" % len(anti["static_as_live"]))
    if not ev["coverage_ok"] or not ev["accuracy_ok"]:
        blockers.append("证据覆盖/抽样准确率未达标")
    has_warn = any(dims[d]["status"] == "warn" for d in DIMS) or \
        any(c["status"] == "warn" for c in tcheck.get("checks") or []) or \
        bool(anti["unmarked_ai_suggestions"]) or \
        (ev["sample_size"] and not ev["accuracy_ok"]) or (ev["total"] and not ev["coverage_ok"])
    overall_status = "fail" if blockers else ("warn" if has_warn else "pass")
    rep = {
        "theme": os.path.basename(out.rstrip("/")),
        "code_root": code_root,
        "code_map": code_map_path,
        "project_type": (profile or {}).get("project_type"),
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "strict": bool(strict),
        "cards_total": len(cards),
        "atoms_total": len(atoms),
        "evidence": ev,
        "dimensions": dims,
        "quality": quality,
        "type_checks": tcheck,
        "boundary": boundary,
        "anti_hallucination": anti,
        "scores": scores,
        "scores_summary": {"overall": overall, "grade": grade},
        "overall": {"status": overall_status,
                    "blockers": blockers if strict else [],
                    "all_issues": blockers,
                    "strict_would_fail": bool(blockers)},
    }
    rd = os.path.abspath(os.path.expanduser(report_dir)) if report_dir else os.path.join(out, "review")
    os.makedirs(rd, exist_ok=True)
    Path(rd, "code-audit.json").write_text(
        json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path(rd, "code-audit.md").write_text(render_md(rep), encoding="utf-8")
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="专题目录（含 plan/ gen/ 解读笔记/）")
    ap.add_argument("--code-root", dest="code_root", required=True)
    ap.add_argument("--code-map", dest="code_map", default=None)
    ap.add_argument("--profile", default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--sample-size", dest="sample_size", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261228)
    args = ap.parse_args(argv)
    rep = audit(args.out, args.code_root, args.code_map, args.profile,
                strict=args.strict, sample_size=args.sample_size, seed=args.seed)
    print(json.dumps({
        "report": os.path.join(os.path.abspath(args.out), "review", "code-audit.json"),
        "project_type": rep["project_type"], "overall": rep["overall"]["status"],
        "score": rep["scores_summary"],
        "dimensions": {d: rep["dimensions"][d]["status"] for d in DIMS},
        "blockers": rep["overall"]["blockers"],
    }, ensure_ascii=False, indent=2))
    if args.strict and rep["overall"]["strict_would_fail"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())