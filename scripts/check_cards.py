#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""出卡质量闸门：结构、原子性、可答性、空话、去重、追溯、信条、题型、信息条、覆盖。

用法：
  python3 check_cards.py --cards OUT/gen/cards.json [--chunks OUT/ingest/chunks.json]

输出 JSON，有问题退出码 1（0 错才允许批量出包）。
"""

import argparse
import hashlib
from pathlib import Path
import card_format as cf
import card_quality as quality
import page_analysis as pa
import unicodedata
import html
import json
import os
import re
import sys
from difflib import SequenceMatcher

TYPES = {"qa", "cloze", "judge", "mcq", "code", "img"}
LAYERS = {"source", "read", "mine"}
IMAGE_ORIGINS = {"book", "self", "code", "code_shot", "web", "ai", "ai_local", "poster", "page_live", "page_mock"}
IMAGE_SCOPES = {"card", "topic"}
# 页面配图两类来源（集中口径，别处一律引用这里）：
#   page_live = 页面在本机真实运行后截的图（page_shots.py），图注必须以「页面实拍：」开头；
#   page_mock = 页面跑不起来时按源码证据绘制的静态复刻（page_replica.py），图注必须以「页面复刻（静态）：」开头，
#               且图注里不得出现「实拍/真机截图/运行截图/真机」等字样冒充真实运行截图。
PAGE_LIVE_PREFIX = "页面实拍："
PAGE_MOCK_PREFIX = "页面复刻（静态）："
PAGE_MOCK_FORBIDDEN = ("实拍", "真机截图", "运行截图", "真机")
PAGE_ORIGINS = {"page_live", "page_mock"}
# 代码截图（code_shots.py）：按真实源码行区间渲染，图注必须以「代码截图：」开头，报告记录行哈希用于查过期
CODE_SHOT_ORIGIN = "code_shot"
CODE_SHOT_PREFIX = "代码截图："


def page_origin_caption_problem(origin, caption):
    """页面配图的图注与来源类型一致性检查；返回问题描述（None=通过）。"""
    cap = str(caption or "")
    if origin == "page_live":
        if not cap.startswith(PAGE_LIVE_PREFIX):
            return ("image_origin=page_live（运行实拍）的图注必须以「%s」开头，当前：%s"
                    % (PAGE_LIVE_PREFIX, cap[:40] or "空"))
    elif origin == "page_mock":
        if not cap.startswith(PAGE_MOCK_PREFIX):
            return ("image_origin=page_mock（静态复刻）的图注必须以「%s」开头，当前：%s"
                    % (PAGE_MOCK_PREFIX, cap[:40] or "空"))
        for w in PAGE_MOCK_FORBIDDEN:
            if w in cap:
                return ("静态复刻图注不得出现「%s」：静态复刻不是真机/真实运行截图，标成实拍会误导读者（%s）"
                        % (w, cap[:40]))
    return None


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def _find_page_report(cards, cards_dir, args):
    """定位页面截图报告 _report.json：显式 --page-report 优先，其次卡片图片所在目录，再看 gen/figs/pages。"""
    explicit = getattr(args, "page_report", None)
    if explicit:
        p = os.path.abspath(os.path.expanduser(explicit))
        cand = os.path.join(p, "_report.json") if os.path.isdir(p) else p
        return cand if os.path.isfile(cand) else None
    cands = []
    for c in cards:
        if c.get("image_origin") in PAGE_ORIGINS and c.get("image"):
            img = c["image"]
            if not os.path.isabs(img):
                for base in (cards_dir, os.path.dirname(cards_dir)):
                    cands.append(os.path.join(os.path.dirname(os.path.join(base, img)), "_report.json"))
    cands += [os.path.join(cards_dir, "figs", "pages", "_report.json"),
              os.path.join(os.path.dirname(cards_dir), "figs", "pages", "_report.json")]
    for cand in cands:
        if os.path.isfile(cand):
            return cand
    return None


def _norm_line_spec(spec):
    """'94' 与 '94-94' 视为同一区间（page_replica 报告会把单行规整成 a-b）。"""
    m = re.match(r"^\s*(\d+)\s*(?:[-–~]\s*(\d+))?\s*$", str(spec or ""))
    if not m:
        return str(spec or "").strip()
    return "%d-%d" % (int(m.group(1)), int(m.group(2) or m.group(1)))


def frontend_page_candidates(code_map):
    """从 code-map.json 取前端页面候选列表（兼容 page_candidates 与 frontend_pages 摘要）。"""
    if not isinstance(code_map, dict):
        return []
    cands = code_map.get("page_candidates")
    if isinstance(cands, list):
        return [c for c in cands if isinstance(c, dict)]
    fe = code_map.get("frontend_pages") or {}
    if isinstance(fe, dict) and fe.get("has_pages"):
        return [{}] * int(fe.get("candidate_count") or 1)
    return []


def _page_plan_pages(plan):
    return [p for p in (plan.get("pages") or []) if isinstance(p, dict)]


def _cand_examples(cands, limit=3):
    files = [str(c.get("page_file")) for c in cands if c.get("page_file")]
    if not files:
        return "code-map 页面候选"
    return "、".join(files[:limit]) + ("…" if len(files) > limit else "")


def check_page_shots(cards, cards_dir, args, bad, warn, code_root=None, code_map=None):
    """页面清单 plan/pages.json 与页面截图报告的一致性校验（page_live / page_mock 防混）。

    存在 plan/pages.json 时检查：
      - 选中页面缺图 / 图片不存在 / 报告哈希不符 / 卡片没引用 / 卡片引用的图不属于清单里的选中页；
      - 把静态复刻标成实拍（来源与报告类型冲突）、图注与来源类型不一致；
      - 页面卡关联的源码文件不存在、报告来源与清单不一致、源码复刻后又被改过（告警）。
    code-map 里有前端页面候选时（前端代码工程）：
      - 缺 plan/pages.json 或清单没有 selected 页面 → 硬错 page_plan_missing / page_plan_empty_despite_frontend
        （笔记必须包含前端页面截图：能跑实拍，跑不起来用 source_html/blocks 静态模拟）；
        只有旧专题显式加 --allow-missing-page-shots 才降级为告警。
    旧专题放宽可显式加 --allow-missing-page-shots（上述缺失类降为告警，冒充类仍拦）。
    """
    relaxed = bool(getattr(args, "allow_missing_page_shots", False))
    fe_cands = frontend_page_candidates(code_map)
    stats = {"plan": None, "report": None, "selected": 0, "ok": 0, "referenced": 0,
             "by_origin": {"page_live": 0, "page_mock": 0}, "missing": [], "unreferenced": [],
             "frontend_candidates": len(fe_cands), "relaxed": relaxed}
    for c in cards:
        if c.get("image") and c.get("image_origin") in PAGE_ORIGINS:
            stats["by_origin"][c["image_origin"]] += 1

    def missing(code, card, msg):
        (warn if relaxed else bad)(code, card, msg + ("（旧专题兼容 --allow-missing-page-shots，已降为告警）" if relaxed else ""))

    plan_path, explicit = None, bool(getattr(args, "pages_plan", None))
    if explicit:
        plan_path = os.path.abspath(os.path.expanduser(args.pages_plan))
    else:
        for cand in (os.path.join(cards_dir, "plan", "pages.json"),
                     os.path.join(os.path.dirname(cards_dir), "plan", "pages.json")):
            if os.path.isfile(cand):
                plan_path = cand
                break
    if not plan_path:
        if fe_cands and not relaxed:
            bad("page_plan_missing", "-",
                "代码工程扫描到 %d 个前端页面候选（如 %s），但没有 plan/pages.json：前端代码工程的笔记必须包含"
                "前端页面截图——先跑 page_replica.py plan --root <工程> --out plan/pages.json，能运行就 page_shots.py 实拍，"
                "跑不起来就 page_replica.py（source_html 源码直出 / blocks）静态模拟"
                % (len(fe_cands), _cand_examples(fe_cands)))
        elif fe_cands:
            warn("page_plan_missing", "-",
                 "前端代码工程缺 plan/pages.json（旧专题兼容 --allow-missing-page-shots，已降为告警）")
        return stats
    stats["plan"] = plan_path
    if not os.path.isfile(plan_path):
        bad("page_plan_missing", "-", "页面清单不存在：%s" % plan_path)
        return stats
    try:
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    except ValueError as e:
        bad("page_plan_invalid", "-", "页面清单不是合法 JSON：%s（%s）" % (plan_path, e))
        return stats
    pages = _page_plan_pages(plan)
    selected = [p for p in pages if p.get("selected")]
    stats["selected"] = len(selected)
    root = None
    if plan.get("root"):
        rp = Path(os.path.expanduser(str(plan["root"])))
        root = rp if rp.is_absolute() else (Path(plan_path).parent / rp)
        root = Path(os.path.normpath(str(root)))
    if root is None and code_root:
        root = Path(code_root)
    if not selected:
        reason = plan.get("reason") or plan.get("empty_reason")
        if fe_cands:
            missing("page_plan_empty_despite_frontend", "-",
                    "code-map 扫描到 %d 个前端页面候选（如 %s），页面清单却没有 selected 页面：前端代码工程的笔记"
                    "必须包含前端页面截图——选核心页面后能运行就 page_shots.py 实拍（capture_kind=page_live），"
                    "跑不起来就用 page_replica.py 的 source_html 源码直出（或 blocks）做静态模拟（capture_kind=page_mock）"
                    % (len(fe_cands), _cand_examples(fe_cands)))
        elif not reason:
            bad("page_plan_empty_no_reason", "-",
                "页面清单没有 selected 页面，也没写 reason：代码工程确实没有前端页面时，写空清单并在顶层 reason 说明")
        return stats

    report_path = _find_page_report(cards, cards_dir, args)
    if not report_path:
        missing("page_report_missing", "-",
                "找不到页面复刻/实拍报告 _report.json（应有 <gen>/figs/pages/_report.json）："
                "选中页面须先跑 page_replica.py render（静态复刻）或 page_shots.py（实拍）")
        return stats
    stats["report"] = report_path
    report_dir = os.path.dirname(report_path)
    try:
        rep = json.loads(Path(report_path).read_text(encoding="utf-8"))
    except ValueError as e:
        bad("page_report_invalid", "-", "页面报告不是合法 JSON：%s（%s）" % (report_path, e))
        return stats
    if rep.get("capture_kind") not in PAGE_ORIGINS:
        bad("page_report_invalid", "-",
            "页面报告缺 capture_kind（应为 page_live / page_mock）：%s" % report_path)
    rep_shots = [s for s in (rep.get("shots") or []) if isinstance(s, dict) and s.get("status", "ok") == "ok"]
    shot_by_name = {s.get("name"): s for s in rep_shots}
    selected_names = {p.get("name") for p in selected}
    shot_by_file = {os.path.basename(s.get("file") or ""): s for s in rep_shots if s.get("name") in selected_names}

    for p in selected:
        name = p.get("name") or "?"
        want_kind = p.get("capture_kind") or "page_mock"
        plan_sources = [(str(s.get("file") or ""), _norm_line_spec(s.get("lines")))
                        for s in (p.get("sources") or []) if isinstance(s, dict)]
        if not plan_sources:
            bad("page_source_missing", name, "页面清单里选中页 %s 没写 sources（源码文件与行号）" % name)
        for f, _ln in plan_sources:
            if f and root and not (Path(root) / f).is_file() and not Path(f).is_file():
                bad("page_source_missing", name, "页面卡关联的源码文件不存在：%s（root=%s）" % (f, root))
        shot = shot_by_name.get(name)
        if not shot:
            missing("page_shot_missing", name,
                    "选中页面 %s 在报告 %s 里没有成功截图（跑 page_replica.py render 或 page_shots.py）" % (name, report_path))
            stats["missing"].append(name)
            continue
        stats["ok"] += 1
        if shot.get("capture_kind") != want_kind:
            bad("page_kind_mismatch", name,
                "页面 %s 清单要求 capture_kind=%s，报告记录的是 %s：静态复刻与实拍不能互冒"
                % (name, want_kind, shot.get("capture_kind")))
        fname = shot.get("file") or ""
        img = os.path.join(report_dir, fname)
        if not fname or not os.path.isfile(img):
            missing("page_shot_file_missing", name, "选中页面 %s 的图片文件不存在：%s" % (name, img))
            continue
        h = shot.get("png_sha256") or shot.get("file_sha256")
        if not h:
            missing("page_hash_missing", name, "报告缺图片哈希（png_sha256）：%s" % name)
        elif h != _sha256_file(img):
            missing("page_hash_mismatch", name,
                    "图片哈希与报告不符（图被改过或换过）：%s；请重跑 page_replica.py render" % img)
        if want_kind == "page_mock":
            if not shot.get("html"):
                missing("page_html_missing", name, "静态复刻报告缺同名 HTML：%s" % name)
            else:
                html = os.path.join(report_dir, shot["html"])
                if not os.path.isfile(html):
                    missing("page_html_missing", name, "静态复刻的 HTML 不存在：%s" % html)
                elif shot.get("html_sha256") and shot["html_sha256"] != _sha256_file(html):
                    missing("page_html_hash_mismatch", name, "复刻 HTML 哈希与报告不符：%s" % html)
            if (shot.get("label_bar") or rep.get("label_bar")) and shot.get("label_bar") != rep.get("label_bar") \
                    and shot.get("label_bar"):
                warn("page_label_mismatch", name, "报告里该页的标识条与报告头不一致：%s" % shot.get("label_bar"))
        rep_sources = [(str(s.get("file") or ""), _norm_line_spec(s.get("lines")))
                       for s in (shot.get("sources") or []) if isinstance(s, dict)]
        if plan_sources and rep_sources and sorted(plan_sources) != sorted(rep_sources):
            bad("page_source_mismatch", name,
                "报告里的来源 %s 与清单 %s 不一致：清单改过或报告是旧的，请重跑 render"
                % (rep_sources, plan_sources))
        for s in shot.get("sources") or []:
            f, h0 = s.get("file"), s.get("sha256")
            if f and h0 and root:
                fp = Path(f) if os.path.isabs(f) else Path(root) / f
                if fp.is_file() and _sha256_file(str(fp)) != h0:
                    warn("page_source_changed", name,
                         "源码在复刻之后改过（sha256 变了）：%s；请重跑 page_replica.py render" % f)
        users = [c for c in cards if c.get("image") and os.path.basename(str(c["image"])) == os.path.basename(fname)
                 and c.get("image_origin") in PAGE_ORIGINS]
        if not users:
            missing("page_shot_unreferenced", name,
                    "选中页面 %s 的图没有被任何卡片引用（应先渲染再挂卡 image=figs/pages/%s）" % (name, fname))
            stats["unreferenced"].append(name)
        else:
            stats["referenced"] += 1

    # 卡片侧的页面图：必须属于清单里的选中页面，且卡片标注的来源与报告记录的类型一致
    for kid, c in enumerate(cards, 1):
        origin = c.get("image_origin")
        if origin not in PAGE_ORIGINS or not c.get("image"):
            continue
        base = os.path.basename(str(c["image"]))
        shot = shot_by_file.get(base)
        if not shot:
            bad("page_image_not_in_plan", kid,
                "卡片引用的图 %s 不属于页面清单里任何选中页面的报告截图（清单与报告对不上，或图挂错了页）" % base)
            continue
        if shot.get("capture_kind") != origin:
            bad("page_origin_conflict", kid,
                "卡片把 %s 标成 image_origin=%s，但报告记录的类型是 %s：静态复刻不得冒充实拍（反之亦然）"
                % (base, origin, shot.get("capture_kind")))
    return stats


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def check_page_analysis(cards, cards_dir, args, bad, warn):
    """页面解剖分析门禁（阶段 1：默认告警；--require-page-analysis 才升硬错误）。

    校验：选中页在 plan/page-analysis.json 有记录（page_analysis_missing）、
    记录里的源码 sha256 未过期（page_analysis_stale）、
    选中页有带 page/page_aspect 的解剖卡（page_analysis_uncovered）、
    卡片 page_aspect 取值合法且与 page 匹配（page_aspect_invalid）。
    """
    allow_missing = bool(getattr(args, "allow_missing_page_analysis", False))
    strict = bool(getattr(args, "require_page_analysis", False)) and not allow_missing

    def report(code, loc, msg):
        (bad if strict else warn)(code, loc, msg)

    stats = {"plan": None, "analysis": None, "selected": 0, "covered": 0, "deep": 0,
             "missing": [], "stale": [], "uncovered": [], "aspects": {}, "strict": strict}
    plan_arg = getattr(args, "pages_plan", None)
    if plan_arg:
        plan_path = os.path.abspath(os.path.expanduser(plan_arg))
    else:
        plan_path = os.path.join(cards_dir, os.pardir, "plan", "pages.json")
        plan_path = os.path.abspath(plan_path)
    if not os.path.isfile(plan_path):
        return stats
    stats["plan"] = plan_path
    try:
        with open(plan_path, encoding="utf-8") as f:
            pdata = json.load(f)
    except (OSError, ValueError):
        return stats
    pages = pdata.get("pages") if isinstance(pdata, dict) else None
    if not isinstance(pages, list):
        return stats
    selected = [p for p in pages if isinstance(p, dict) and p.get("selected")]
    stats["selected"] = len(selected)
    if not selected:
        return stats
    sel_names = {p.get("name") for p in selected}
    plan_dir = os.path.dirname(plan_path)
    root = pdata.get("root")
    if root:
        rp = os.path.expanduser(str(root))
        root_dir = rp if os.path.isabs(rp) else os.path.normpath(os.path.join(plan_dir, rp))
    else:
        root_dir = os.path.dirname(plan_dir)
    ana_arg = getattr(args, "page_analysis", None)
    ana_path = (os.path.abspath(os.path.expanduser(ana_arg)) if ana_arg
                else os.path.join(plan_dir, "page-analysis.json"))
    stats["analysis"] = ana_path

    # 卡片侧：page → 已覆盖 aspect（并校验字段合法性）
    aspects_by_page = {}
    for idx, c in enumerate(cards, 1):
        # 硬问题一律回报真实卡号 kid（而非整数下标），delivery.review() 才能按 kid 关联到卡
        kid = c.get("kid") or "K-%04d" % idx
        pg = c.get("page")
        asp = c.get("page_aspect")
        ref = c.get("page_analysis_ref")
        if not (pg or asp or ref):
            continue
        if asp not in pa.ASPECTS:
            report("page_aspect_invalid", kid,
                   "page_aspect=%r 不在合法取值 %s（appearance/component/data/interaction/lifecycle/gap/contract）"
                   % (asp, "/".join(pa.ASPECTS)))
        if not pg or not isinstance(pg, str):
            report("page_aspect_invalid", kid,
                   "卡片标了 page_aspect=%r 但没有写 page（页面清单里的页面 name）" % (asp,))
            continue
        if pg not in sel_names:
            report("page_aspect_invalid", kid,
                   "卡片 page=%s 不是页面清单里 selected 的页面" % pg)
            continue
        if ref:
            ok_ref = (ref == pg or str(ref).endswith("/" + pg) or str(ref).endswith("#" + pg)
                      or str(ref).endswith("page-analysis.json"))
            if not ok_ref:
                report("page_aspect_invalid", kid,
                       "page_analysis_ref=%r 与 page=%s 对不上（应为 page-analysis.json 或 page-analysis.json#%s）"
                       % (ref, pg, pg))
        if asp in pa.ASPECTS:
            aspects_by_page.setdefault(pg, set()).add(asp)
    stats["aspects"] = {k: sorted(v) for k, v in aspects_by_page.items()}

    if not os.path.isfile(ana_path):
        for p in selected:
            stats["missing"].append(p.get("name"))
            report("page_analysis_missing", p.get("name"),
                   "选中页面 %s 缺页面解剖分析：跑 `page_analysis.py scan --root <工程> --pages %s --out %s`"
                   % (p.get("name"), plan_path, ana_path))
        return stats
    try:
        with open(ana_path, encoding="utf-8") as f:
            analysis = json.load(f)
    except (OSError, ValueError) as e:
        report("page_analysis_missing", os.path.basename(ana_path),
               "页面解剖分析无法解析：%s（%s），请重跑 page_analysis.py scan" % (ana_path, e))
        return stats
    if not isinstance(analysis, dict) or analysis.get("schema") != pa.SCHEMA:
        report("page_analysis_missing", os.path.basename(ana_path),
               "页面解剖分析 schema 不是 %s：请重跑 page_analysis.py scan" % pa.SCHEMA)
        return stats
    by_name = {r.get("name"): r for r in (analysis.get("pages") or []) if isinstance(r, dict)}

    for p in selected:
        name = p.get("name")
        rec = by_name.get(name)
        if not rec:
            stats["missing"].append(name)
            report("page_analysis_missing", name,
                   "选中页面 %s 不在 plan/page-analysis.json 中：重跑 page_analysis.py scan" % name)
            continue
        stats["covered"] += 1
        stale = False
        for ev in rec.get("evidence") or []:
            f = ev.get("file")
            h = ev.get("sha256")
            if not f or not h:
                continue
            fp = f if os.path.isabs(f) else os.path.join(root_dir, f)
            if os.path.isfile(fp) and _sha256_file(fp) != h:
                stats["stale"].append(name)
                report("page_analysis_stale", name,
                       "页面解剖分析的源码证据 %s 在分析后被修改（sha256 不一致）：重跑 page_analysis.py scan" % f)
                stale = True
                break
        depth = p.get("analysis_depth") or "overview"
        covered = aspects_by_page.get(name, set())
        if depth == "deep":
            stats["deep"] += 1
            req = [a for a in (p.get("analysis_required_aspects") or []) if a in pa.ASPECTS]
            if not req:
                present = []
                if rec.get("components"):
                    present.append("component")
                if rec.get("data_fields"):
                    present.append("data")
                if rec.get("events"):
                    present.append("interaction")
                if rec.get("lifecycle"):
                    present.append("lifecycle")
                if rec.get("unresolved"):
                    present.append("gap")
                if not present:
                    present = ["component"]
                req = present[:min(2, len(present))]
            gap_aspects = [a for a in req if a not in covered]
            if gap_aspects:
                stats["uncovered"].append(name)
                report("page_analysis_uncovered", name,
                       "deep 页面 %s 缺少解剖卡方面：%s（需在 atoms 里加 page=%s + page_aspect=... 的卡，可覆盖：%s；源码现有 %s）"
                       % (name, "/".join(gap_aspects), name, "/".join(pa.ASPECTS), "/".join(sorted(covered)) or "无"))
        elif not covered:
            stats["uncovered"].append(name)
            report("page_analysis_uncovered", name,
                   "选中页面 %s 还没有解剖卡（至少 1 张带 page=%s + page_aspect=appearance 等字段的卡）"
                   % (name, name))
    return stats


def _find_code_shot_report(cards, cards_dir, args, media_base=None):
    """定位代码截图报告 _report.json：--code-shots-report 优先，其次卡片图片所在目录，再看 gen/figs/code。"""
    explicit = getattr(args, "code_shots_report", None)
    if explicit:
        p = os.path.abspath(os.path.expanduser(explicit))
        cand = os.path.join(p, "_report.json") if os.path.isdir(p) else p
        return cand if os.path.isfile(cand) else p
    cands = []
    for c in cards:
        if c.get("image_origin") == CODE_SHOT_ORIGIN and c.get("image"):
            img = c["image"]
            if not os.path.isabs(img):
                bases = [cards_dir, os.path.dirname(cards_dir)]
                if media_base:
                    bases.insert(0, media_base)
                for base in bases:
                    cands.append(os.path.join(os.path.dirname(os.path.join(base, img)), "_report.json"))
    cands += [os.path.join(cards_dir, "figs", "code", "_report.json"),
              os.path.join(os.path.dirname(cards_dir), "figs", "code", "_report.json")]
    if media_base:
        cands.append(os.path.join(media_base, "figs", "code", "_report.json"))
    for cand in cands:
        if os.path.isfile(cand):
            return cand
    return None


def _find_code_shots_manifest(cards_dir, media_base=None):
    roots = [cards_dir, os.path.dirname(cards_dir)]
    if media_base:
        roots += [media_base, os.path.dirname(media_base)]
    for r in roots:
        cand = os.path.join(r, "plan", "code-shots.json")
        if os.path.isfile(cand):
            return cand
    return None


def check_code_shots(cards, cards_dir, args, bad, warn, code_root=None, media_base=None):
    """代码截图（image_origin=code_shot）校验：报告/图片/哈希、行区间与 code_ref、源码过期、重复与过量。"""
    stats = {"report": None, "total": 0, "ok": 0, "stale": 0, "cards": []}
    shot_cards = [(i, c) for i, c in enumerate(cards, 1)
                  if c.get("image_origin") == CODE_SHOT_ORIGIN and c.get("image")]
    manifest = _find_code_shots_manifest(cards_dir, media_base)
    manifest_selected = []
    if manifest:
        try:
            mdata = json.loads(Path(manifest).read_text(encoding="utf-8"))
            manifest_selected = [s for s in (mdata.get("shots") or [])
                                 if isinstance(s, dict) and s.get("selected") is not False]
        except ValueError:
            bad("code_shots_manifest_invalid", "-", "代码截图清单不是合法 JSON：%s" % manifest)
            manifest_selected = []
    if not shot_cards:
        if manifest_selected:
            bad("code_shot_report_missing", "-",
                "代码截图清单 %s 有 %d 条选中截图，但没有任何卡片挂 code_shot 图：请先跑 code_shots.py render "
                "并挂卡（或把未采用的条目 selected 设为 false）" % (manifest, len(manifest_selected)))
        return stats

    report_path = _find_code_shot_report(cards, cards_dir, args, media_base)
    rep, report_dir = None, None
    if report_path and os.path.isfile(report_path):
        stats["report"] = report_path
        report_dir = os.path.dirname(report_path)
        try:
            rep = json.loads(Path(report_path).read_text(encoding="utf-8"))
        except ValueError as e:
            bad("code_shot_report_missing", "-", "代码截图报告不是合法 JSON：%s（%s）" % (report_path, e))
            rep = None
    else:
        bad("code_shot_report_missing", "-",
            "找不到代码截图报告 _report.json（应位于 gen/figs/code/_report.json）：请跑 code_shots.py render"
            + ("（已指定 %s）" % report_path if report_path else ""))
    rep_shots = []
    if isinstance(rep, dict):
        rep_shots = [s for s in (rep.get("shots") or []) if isinstance(s, dict)]
    by_image = {}
    for s in rep_shots:
        for key in (s.get("image"), s.get("rel")):
            if key:
                by_image.setdefault(os.path.basename(str(key)), s)

    seen_images = set()
    dup_reported = set()
    for kid, c in shot_cards:
        stats["total"] += 1
        img = str(c.get("image") or "")
        base = os.path.basename(img)
        seen_images.add(base)
        stats["cards"].append(kid)
        cap = str(c.get("image_caption") or "")
        if not cap.startswith(CODE_SHOT_PREFIX):
            bad("code_shot_caption_mismatch", kid,
                "image_origin=code_shot 的图注必须以「%s」开头（当前：%s）" % (CODE_SHOT_PREFIX, cap[:40] or "空"))
        img_cands = [img] if os.path.isabs(img) else [os.path.join(cards_dir, img),
                                                       os.path.join(os.path.dirname(cards_dir), img)]
        if report_dir:
            img_cands.append(os.path.join(report_dir, base))
        img_path = next((x for x in img_cands if os.path.isfile(x)), None)
        if not img_path:
            bad("code_shot_missing", kid, "代码截图文件不存在：%s" % img)
            continue
        shot = by_image.get(base)
        if rep is not None and not shot:
            bad("code_shot_report_missing", kid,
                "代码截图 %s 不在报告 %s 的 shots 里：图不是 code_shots.py 渲染的，或报告与图不配套" % (base, report_path))
            continue
        if shot:
            want_sha = shot.get("image_sha256")
            if want_sha and _sha256_file(img_path) != want_sha:
                bad("code_shot_missing", kid,
                    "代码截图哈希与报告不符（图被改过或换过）：%s；请重跑 code_shots.py render" % img_path)
                continue
            try:
                s0 = int(shot.get("start"))
                e0 = int(shot.get("end"))
            except (TypeError, ValueError):
                bad("code_shot_out_of_range", kid, "报告里 %s 缺合法 start/end" % base)
                s0 = e0 = 0
            if s0 < 1 or e0 < s0:
                bad("code_shot_out_of_range", kid, "报告里 %s 行区间非法：%s-%s" % (base, s0, e0))
            for f in (shot.get("focus") or []):
                ln = f.get("line") if isinstance(f, dict) else f
                try:
                    ln = int(ln)
                except (TypeError, ValueError):
                    continue
                if s0 and e0 and not (s0 <= ln <= e0):
                    bad("code_shot_out_of_range", kid,
                        "代码截图 %s 的高亮行 L%d 不在截图区间 L%d–%d 内" % (base, ln, s0, e0))
            ref_path, rs, re_ = cf.code_ref_parts(c.get("code_ref"))
            if ref_path:
                if shot.get("file") and os.path.normpath(ref_path) != os.path.normpath(str(shot.get("file"))):
                    bad("code_shot_out_of_range", kid,
                        "卡片 code_ref 文件 %s 与代码截图文件 %s 不一致（截错文件）" % (ref_path, shot.get("file")))
                elif rs and s0 and not (s0 <= rs and (re_ or rs) <= e0):
                    bad("code_shot_out_of_range", kid,
                        "卡片 code_ref %s 不在代码截图范围 L%d–%d 内：截图应覆盖引用片段（可加 pad_before/pad_after）"
                        % (c.get("code_ref"), s0, e0))
            # 同卡同时有文字代码块且范围重叠：重复展示同一段代码
            if str(c.get("code") or "").strip() and c.get("code_ref") and ref_path == shot.get("file"):
                r2s, r2e = cf.code_ref_parts(c.get("code_ref"))[1:]
                if r2s and max(r2s, s0 or 0) <= min(r2e or r2s, e0 or 0) and (kid, base) not in dup_reported:
                    dup_reported.add((kid, base))
                    warn("code_shot_duplicate_code", kid,
                         "同一张卡既有文字代码块（%s）又配了重叠区间的代码截图 %s：二选一，别重复展示同一段代码"
                         % (c.get("code_ref"), base))
            if code_root:
                root = os.path.abspath(code_root)
                fp = os.path.join(root, str(shot.get("file") or ""))
                if not os.path.isfile(fp):
                    bad("code_shot_out_of_range", kid,
                        "代码截图报告里的源文件不存在：%s（code_root=%s）" % (shot.get("file"), root))
                else:
                    try:
                        src_lines = Path(fp).read_text(encoding="utf-8", errors="replace").splitlines()
                    except OSError as e:
                        src_lines = None
                        warn("code_shot_stale", kid, "读取源码失败，跳过过期校验：%s（%s）" % (fp, e))
                    if src_lines is not None:
                        if e0 > len(src_lines):
                            bad("code_shot_out_of_range", kid,
                                "代码截图区间 L%d–%d 超出当前源码行数 %d：%s" % (s0, e0, len(src_lines), shot.get("file")))
                        else:
                            hashes = shot.get("line_hashes") or []
                            cur = [hashlib.sha256(x.encode("utf-8")).hexdigest()
                                   for x in src_lines[s0 - 1:e0]]
                            if hashes and hashes != cur:
                                stats["stale"] += 1
                                bad("code_shot_stale", kid,
                                    "源码在截图之后改过（%s L%d–%d 行哈希与报告不符）：请重跑 code_shots.py render 并重新挂卡"
                                    % (shot.get("file"), s0, e0))
        stats["ok"] += 1

    # 用量：每专题 0–5 张、占卡比例 ≤25%
    n_cards = len(cards)
    if len(seen_images) > 5 or (n_cards and len(shot_cards) / float(n_cards) > 0.25):
        warn("code_shot_overuse", "-",
             "代码截图用了 %d 张（涉及 %d 张卡，占 %.1f%%）：建议每专题 0–5 张、≤25%% 的卡；"
             "短片段/纯结构说明用文字代码块或结构图，别把卡组做成截图集"
             % (len(seen_images), len(shot_cards), 100.0 * len(shot_cards) / max(1, n_cards)))
    return stats

IMG_TAG_RE = re.compile(r"(?is)<img\b|!\[[^\]]*\]\(")
QUOTE_MAX = 80
EVAL_WORDS = ["我认为", "我觉得", "我看", "其实", "应该", "更好", "显然", "我判断"]
EMPTY_WORDS = ["整体良好", "注意规范", "很重要", "详见原文", "如上所述", "众所周知", "总而言之"]
NUM = re.compile(r"\d+(?:\.\d+)?")
IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_.\-]{2,}")
STOP_IDENT = {"the", "and", "for", "with", "this", "that", "www", "http", "https", "html", "css", "json"}
# 知识点类型：六类解读知识点 + 七类技术知识点（article 档下必填）
KPOINTS = {"claim", "chain", "concept", "case", "premise", "bound",
           "def", "mech", "cmp", "flow", "num", "pit", "code"}
# 事实清单状态：只标注、不联网核实，所以没有「已核实」这一档
CLAIM_STATUSES = {"unverified", "self_contradict", "suspect", "ocr"}
CLAIM_STATUS_LABEL = {"unverified": "原文声称·未核实", "self_contradict": "原文内部矛盾",
                      "suspect": "存疑", "ocr": "OCR 待校对"}
CLAIM_NEEDS_ADDRESS = {"self_contradict", "suspect", "ocr"}

# ---- 代码示例卡（type=code + code 字段）：手机可读与真实性闸门 ----
CODE_MAX_LINES = 18          # 一屏上限
CODE_MAX_WIDTH = 72          # 单行字符上限，超过就要横向拖很久
CODE_SKIP_RE = re.compile(r"^\s*(?:⋮|\.\.\.|…)\s*(\d+)?\s*$")

# ---- 内嵌示例代码（知识卡里手写 <pre class="code">，不是 type=code 的源码摘抄）----
# 手机 11.5px 等宽字体下，约 44 个 ASCII 字符就是一行；超过 76 字符会折成两行以上。
INLINE_CODE_MAX_LINES = 14
INLINE_CODE_MAX_WIDTH = 76
INLINE_CODE_RE = re.compile(r'(?is)<pre\s+class="code"[^>]*>(.*?)</pre>')
INLINE_OUT_BLOCK_RE = re.compile(r'(?is)<pre\s+class=["\']out["\'][^>]*>')
INLINE_OUTPUT_RE = re.compile(r"(?:输出|OUTPUT)[\s:：]")
CODE_REF_RE = re.compile(
    r"^(?P<path>.*?):(?P<start>\d+)(?:\s*[-–~]\s*(?P<end>\d+))?\s*$")


def code_ref_parts(ref):
    m = CODE_REF_RE.match((ref or "").strip())
    if not m:
        return (ref or "").strip(), 0, 0
    return m.group("path"), int(m.group("start")), int(m.group("end") or 0)


def snippet_lines(code):
    """去掉空行与省略行后的真实代码行（用于逐字比对）。"""
    out = []
    for raw in str(code or "").replace("\t", "  ").split("\n"):
        if not raw.strip() or CODE_SKIP_RE.match(raw):
            continue
        out.append(raw.strip())
    return out


def verify_snippet(code, src_lines, start, end=0):
    """在源码 start..end 行内按序找卡里的每个代码行（忽略缩进与首尾空白）。

    返回 (ok, detail)：detail 里带第一个对不上的行号与最接近的源码行，方便按内容重新定位。
    """
    need = snippet_lines(code)
    if not need:
        return True, ""
    lo = max(0, start - 1)
    hi = min(len(src_lines), (end or (start + len(need) + 20)) )
    window = [ln.strip() for ln in src_lines[lo:hi]]
    i = 0
    for k, want in enumerate(need):
        found = -1
        for j in range(i, len(window)):
            if window[j] == want:
                found = j
                i = j + 1
                break
        if found < 0:
            near, best = "", 0.0
            for j, cand in enumerate(window):
                r = SequenceMatcher(None, want, cand).ratio()
                if r > best:
                    best, near = r, cand
            return False, ("第 %d 个代码行在 %d–%d 行内找不到：`%s`；最接近（%.0f%%）是 `%s`"
                           % (k + 1, lo + 1, hi, want[:50], best * 100, near[:50]))
    return True, ""


def plain(s):
    s = re.sub(r"(?is)<pre[^>]*>(.*?)</pre>", lambda m: "\n" + re.sub(r"<[^>]+>", "", m.group(1)) + "\n", s or "")
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</li>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def norm(s):
    return re.sub(r"[\s\W_]+", "", plain(s)).lower()


def bullets(back):
    n = len(re.findall(r"(?i)<li", back or ""))
    if n:
        return n
    lines = [l for l in plain(back).split("\n") if l.strip()]
    return len(lines)


CN_NUM = {"十四": "14", "十三": "13", "十二": "12", "十一": "11", "十": "10",
          "两": "2", "二十": "20", "十五": "15"}


def inline_code_checks(c, kid, warn, stats):
    """知识卡里手写的 `<pre class="code">` 示例代码体检（全部是警告，不阻断）。

    技术类精读（Java/Python/前端语法、命令手册）的卡大多是「判据 + 一段示例代码」，
    这类代码不在 `code` 字段上，`type=code` 那套校验覆盖不到，所以单独查：
    行宽（手机折行）、行数（一屏）、注释（有没有解释）、运行结果（有没有 `// 输出：`）、
    旧写法残留（`<pre class="out">` 会变成第二个框）、花括号配对（残码）。
    """
    text = "\n".join(str(c.get(k) or "") for k in ("front", "back", "extra", "code"))
    if str(c.get("type") or "") == "code":
        return  # type=code 的源码摘抄走 code_snippet_* 那一套，不重复查
    if INLINE_OUT_BLOCK_RE.search(text):
        warn("code_out_legacy", kid,
             "还在用 <pre class=\"out\"> 单独放运行结果：手机上会变成两个框，"
             "把结果并进代码块末尾写成 `// 输出：…`（scripts/inline_code.py --normalize）")
    codes = [b for b in INLINE_CODE_RE.findall(text) if b.strip()]
    if not codes:
        return
    if len(codes) > 1:
        warn("code_multi_block", kid,
             "一张卡里有 %d 个代码块：合并成一段，手机上一屏只留一个框" % len(codes))
    stats["cards"] += 1
    worst_w, lines_total, widest = 0, 0, ""
    for b in codes[:1]:
        body = re.sub(r"(?is)<code[^>]*>|</code>", "", b)
        body = html.unescape(re.sub(r"(?i)<br\s*/?>", "\n", body))
        rows = [r.rstrip() for r in body.split("\n") if r.strip()]
        lines_total += len(rows)
        for r in rows:
            if len(r) > worst_w:
                worst_w, widest = len(r), r
    stats["_lines"] += lines_total
    stats["max_line"] = max(stats.get("max_line", 0), worst_w)
    if lines_total > INLINE_CODE_MAX_LINES:
        warn("code_inline_too_long", kid,
             "代码 %d 行，超过手机一屏上限 %d 行；只留能说明这一问的几行"
             % (lines_total, INLINE_CODE_MAX_LINES))
    if worst_w > INLINE_CODE_MAX_WIDTH:
        warn("code_inline_wide", kid,
             "有行 %d 字符（%s），手机 11.5px 下会折成两行；"
             "拆成两句或把注释换到上一行" % (worst_w, widest[:46]))
    first = codes[0]
    if not re.search(r"(//|#|/\*|<!--|--\s)", first):
        warn("code_no_annotation", kid,
             "代码里一句注释都没有：至少给关键行补 `// 这行在干什么`")
    else:
        stats["with_annotation"] += 1
    has_out = bool(INLINE_OUTPUT_RE.search(first))
    if has_out:
        stats["with_output"] += 1
    runs = re.search(r"(System\.out\.print|console\.log|print\(|fmt\.Print|echo )", first)
    if runs and not has_out:
        explains = re.search(r"(输出|结果|打印)", plain(c.get("back") or "") + plain(c.get("extra") or ""))
        if explains:
            stats["with_output"] += 1
        else:
            warn("code_no_output", kid,
                 "代码会打印东西，但没写运行结果：补一行 `// 输出：…` 或在判据里写明输出")
    op, cl = first.count("{"), first.count("}")
    if op != cl:
        warn("code_brace_unbalanced", kid,
             "花括号不配对（{ ×%d / } ×%d）：多半抄漏了收尾括号，代码跑不起来" % (op, cl))

# 代码解读模式：从 source 文本里抽相对文件路径（去掉 URL 后使用）
# 扩展名按长度降序排列并加词边界，避免 `app.json` 被截成 `app.js`（误报 code_source_missing）
CODE_PATH_RE = re.compile(
    r"(?:[\w.\-]+/)*[\w.\-]+\.(?:properties|markdown|gradle|swift|java|yaml|json|jsx|tsx|vue|"
    r"sql|xml|yml|txt|sh|go|kts|kt|py|js|ts|md)(?![A-Za-z0-9_])")
CODE_LINE_RE = re.compile(
    r"((?:[\w.\-]+/)*[\w.\-]+\.(?:java|py|vue|ts|tsx|js|jsx|go|kt|swift|sql|xml|yml|yaml))"
    r"[:#L]+(\d+)")
# 卡面 HTML：只认这些标签；`<变量` / `<listsData.length-1}}` 之类会被 Anki 当标签吞字
HTML_TAG_RE = re.compile(r"</?([A-Za-z][A-Za-z0-9]*)\b[^>]*>")
CARD_HTML_TAGS = {
    "ol", "ul", "li", "br", "b", "i", "em", "strong", "span", "code", "pre", "sub", "sup",
    "u", "mark", "s", "div", "p", "small", "hr", "blockquote", "table", "thead", "tbody",
    "tr", "td", "th", "img", "a", "q", "details", "summary", "figure", "figcaption", "font",
}


def source_paths(source):
    """从「文件 §章节（原文：url）」「path:12」中提取本地相对路径（去重保序）。"""
    text = re.sub(r"https?://\S+", " ", source or "")
    out = []
    for m in CODE_PATH_RE.finditer(text):
        p = m.group(0).rstrip(".:#)）】]")
        if p and p not in out:
            out.append(p)
    return out


def cn_num_norm(text):
    """中文数字归一，避免「十四周岁」被当成找不到的 14。"""
    s = text or ""
    for cn, ar in CN_NUM.items():
        s = s.replace(cn, ar)
    return s


def extract_quotes(raw):
    """抽出卡面里的直接引用：<q>…</q> 与「…」。同一句被正反面各写一次只算一处。"""
    out = []
    out += re.findall(r"(?is)<q[^>]*>(.*?)</q>", raw or "")
    out += re.findall(r"「([^」\n]{1,200})」", raw or "")
    cleaned = [re.sub(r"(?is)<[^>]+>", "", q).strip() for q in out if q.strip()]
    return list(dict.fromkeys(cleaned))


def load_quote_source(path):
    """把原文（md/txt 目录 / chunks.json）拼成一条归一化长串，用于引用逐字校验。"""
    path = os.path.abspath(os.path.expanduser(path))
    texts = []
    if os.path.isdir(path):
        for root, _, files in os.walk(path):
            for name in sorted(files):
                if name.lower().endswith((".md", ".markdown", ".txt")):
                    try:
                        texts.append(open(os.path.join(root, name), encoding="utf-8").read())
                    except UnicodeDecodeError:
                        continue
    elif path.lower().endswith(".json"):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("chunks"):
            texts = [c.get("text", "") for c in data["chunks"]]
        else:
            texts = [json.dumps(data, ensure_ascii=False)]
    else:
        texts = [Path(path).read_text(encoding="utf-8")]
    return norm("\n".join(texts)), path



STANDARD_TOPIC_PROVIDERS = {"topic-poster", "local-ai", "drawio", "pillow"}


def _topic_non_ai_evidence(topic_img_cards, cards_arg, media_base, illustration_policy):
    """确定性判定非 poster/ai_local 专题图是否具备标准命令/策略证据（不做任何网络或服务探测）。"""
    cfg_tp = illustration_policy.get("topic_provider")
    if cfg_tp in ("drawio", "pillow"):
        return True, "explicit-config", []

    cards_dir = os.path.dirname(os.path.abspath(cards_arg))
    base = str(media_base or cards_dir)
    search_bases = []
    for b in (base, os.path.dirname(base.rstrip(os.sep)) or base, cards_dir):
        if b and b not in search_bases:
            search_bases.append(b)

    manifest_files = []
    for b in search_bases:
        mp = os.path.join(b, "figs", "illustrations", "manifest.json")
        if os.path.isfile(mp) and mp not in manifest_files:
            manifest_files.append(mp)

    img_abs_map = {}
    for idx, c in enumerate(topic_img_cards):
        img = str(c.get("image") or "").strip()
        if not img:
            continue
        cands = [img] if os.path.isabs(img) else [os.path.join(b, img) for b in search_bases]
        for p in cands:
            if os.path.isfile(p):
                ap = os.path.abspath(p)
                img_abs_map[idx] = ap
                mp = os.path.join(os.path.dirname(ap), "manifest.json")
                if os.path.isfile(mp) and mp not in manifest_files:
                    manifest_files.append(mp)
                break

    entries = []
    for mp in manifest_files:
        try:
            data = json.loads(Path(mp).read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for it in (data.get("images") or []):
            if isinstance(it, dict) and it.get("scope") == "topic":
                entries.append((it, os.path.dirname(mp)))

    def matches(idx_c):
        idx, c = idx_c
        img = str(c.get("image") or "").strip()
        c_abs = img_abs_map.get(idx)
        for it, mdir in entries:
            if it.get("origin") != c.get("image_origin"):
                continue
            if it.get("provider") not in STANDARD_TOPIC_PROVIDERS:
                continue
            im = str(it.get("image") or "")
            im_abs = os.path.abspath(im if os.path.isabs(im) else os.path.join(mdir, im)) if im else ""
            iref = str(it.get("image_ref") or "")
            if (c_abs and im_abs == c_abs) or (iref and iref == img):
                return True
        return False

    unmatched = [str(c.get("kid") or c.get("point_id") or "?")
                 for i, c in enumerate(topic_img_cards) if not matches((i, c))]
    return (not unmatched), "manifest", unmatched

def check(argv=None, media_base=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", required=True)
    ap.add_argument("--chunks", default=None, help="给了就做 grounding 与覆盖检查")
    ap.add_argument("--max-front", type=int, default=70)
    ap.add_argument("--dup-threshold", type=float, default=0.86)
    ap.add_argument("--min-image-ratio", type=float, default=None,
                    help="配图卡比例下限（默认按 --profile 的建议区间；显式给值可覆盖）")
    ap.add_argument("--max-image-ratio", type=float, default=None,
                    help="配图卡比例上限（默认按 --profile 的建议区间；显式给值可覆盖）")
    ap.add_argument("--require-all-images", dest="require_all_images", action="store_true",
                    help="仅当专题明确要求每张卡都有主题配图时开启：缺图报硬问题 image_required；"
                         "默认按需配图，不强制每张卡都有图")
    ap.add_argument("--allow-missing-image", dest="allow_missing_image", action="store_true",
                    help="旧命令兼容参数：默认已按需配图、允许部分卡没有配图，此参数保留但无额外作用")
    ap.add_argument("--allow-no-topic-image", "--allow-no-self-image",
                    dest="allow_no_topic_image", action="store_true",
                    help="旧专题兼容：允许没有专题总结图（默认每个专题至少需要一条带专题总结图的笔记："
                         "image_scope=topic + image_origin=self(本地非 AI 绘制, 默认) / ai_local(本机离线模型) / ai(公网文生图) + "
                         "图注「专题图：」开头）；--allow-no-self-image 为同义别名")
    ap.add_argument("--profile", choices=["tech", "book", "article"], default="tech",
                    help="tech=技术/教材；book=书籍解读；article=文章解读（layer 必填、"
                         "查知识点类型与事实标注）。默认按需配图，按建议比例区间告警："
                         "tech 15–45%% / book 20–50%% / article 20–45%%；"
                         "加 --require-all-images 才逐卡必配")
    ap.add_argument("--quote-source", dest="quote_source", default=None,
                    help="原文路径（md/txt 目录或 chunks.json）：校验卡内引用是否逐字可查")
    ap.add_argument("--claims", default=None,
                    help="plan/claims.json：校验卡上的 claim id 与事实清单状态（不给则不查）")
    ap.add_argument("--web-media-root", dest="web_media_root", default=None,
                    help="文章原文媒体目录（如 source/media）：校验 image_origin=web 的图确实来自原文")
    ap.add_argument("--figure-map", dest="figure_map", default=None,
                    help="figs/figure-map.json：校验 image_origin=book 的图确有来源")
    ap.add_argument("--code-root", dest="code_root", default=None,
                    help="代码工程根目录；给了就校验 source/refs 里的文件路径是否存在")
    ap.add_argument("--code-map", dest="code_map", default=None,
                    help="code_scan.py 产出的 code-map.json；给了就做模块覆盖检查")
    ap.add_argument("--no-code-snippet-check", dest="no_code_snippet_check",
                    action="store_true",
                    help="跳过代码示例卡的片段比对（默认开启：code 字段必须能在 code_ref 行区间逐字命中）")
    ap.add_argument("--ai-policy", dest="ai_policy", choices=["topic-only", "off", "allow"], default=None,
                    help="AI 配图策略：默认取 config.json illustration.ai_policy（topic-only）；"
                         "topic-only=AI 只允许专题总结图，off=完全禁用 AI 图，allow=不限制（仅排障用）")
    ap.add_argument("--ai-max-per-topic", dest="ai_max_per_topic", type=int, default=None,
                    help="每专题允许的 AI 图张数（默认取 config.json illustration.ai_max_per_topic=1）")
    ap.add_argument("--allow-legacy-ai", dest="allow_legacy_ai", action="store_true",
                    help="旧专题兼容：把 AI 配图超配额/非专题 AI 图从硬错误降为告警（新专题不要加）")
    ap.add_argument("--allow-local-ai-fallback", dest="allow_local_ai_fallback", action="store_true",
                    help="显式允许无标准 manifest 证据的非 poster/ai_local 专题图（默认按 config 策略与落盘 manifest 判定，不实时探测服务）；"
                         "仅在用户明确要求非 AI 绘制或保留历史自绘图时开启")
    ap.add_argument("--no-local-ai", dest="no_local_ai", action="store_true",
                    help="用户明确要求「不用本地 AI 生成图片」时加：任何 image_origin=ai_local 的卡都算硬问题 "
                         "local_ai_image_forbidden（专题图与单卡都拦，不受 --allow-legacy-ai 影响）；"
                         "不放松专题图证据门禁")
    ap.add_argument("--pages-plan", dest="pages_plan", default=None,
                    help="plan/pages.json：校验页面配图（page_live/page_mock）与清单、报告一致；"
                         "缺省自动在 cards 的 gen/plan 或专题根 plan/ 下查找，存在即校验")
    ap.add_argument("--page-report", dest="page_report", default=None,
                    help="页面截图报告 _report.json（或其所在目录）；缺省按卡片图片目录/ gen/figs/pages 自动查找")
    ap.add_argument("--code-shots-report", dest="code_shots_report", default=None,
                    help="代码截图报告 _report.json（或其所在目录）；缺省按卡片图片目录/gen/figs/code 自动查找")
    ap.add_argument("--allow-missing-page-shots", dest="allow_missing_page_shots", action="store_true",
                    help="旧专题兼容：页面清单存在但缺图/缺报告/图没被引用时降为告警；"
                         "把静态复刻标成实拍等来源冒充仍拦")
    ap.add_argument("--page-analysis", dest="page_analysis", default=None,
                    help="plan/page-analysis.json（页面解剖分析）；缺省取页面清单同目录的 page-analysis.json")
    ap.add_argument("--require-page-analysis", dest="require_page_analysis", action="store_true",
                    help="页面解剖分析门禁升为硬错误（缺分析/过期/未覆盖/字段不合法都拦）；"
                         "默认阶段先告警")
    ap.add_argument("--allow-missing-page-analysis", dest="allow_missing_page_analysis", action="store_true",
                    help="兼容开关：即使开启 --require-page-analysis 也把页面解剖分析缺失降为告警")
    args = ap.parse_args(argv)
    illustration_policy = cf.illustration_policy()
    ai_policy = args.ai_policy or illustration_policy["ai_policy"]
    ai_max_per_topic = (illustration_policy["ai_max_per_topic"] if args.ai_max_per_topic is None
                        else max(0, args.ai_max_per_topic))

    require_image = args.require_all_images
    if args.min_image_ratio is None:
        if require_image:
            args.min_image_ratio = 1.0
        elif args.profile == "book":
            # 书籍解读：原文图 + 自绘结构图都会配，比例天然更高
            args.min_image_ratio = 0.20
        elif args.profile == "article":
            # 文章解读：原文配图（web）+ 自绘结构图，比例区间 20–45%
            args.min_image_ratio = 0.20
        else:
            args.min_image_ratio = 0.15
    if args.max_image_ratio is None:
        if require_image:
            args.max_image_ratio = 1.0
        elif args.profile == "book":
            args.max_image_ratio = 0.50
        else:
            args.max_image_ratio = 0.45
    is_article = args.profile == "article"
    web_media_root = os.path.abspath(os.path.expanduser(args.web_media_root)) if args.web_media_root else None
    if web_media_root and not os.path.isdir(web_media_root):
        print("提示：--web-media-root 不存在：%s（跳过 web 配图溯源）" % web_media_root, file=sys.stderr)
        web_media_root = None

    quote_text, quote_path = (None, None)
    if args.quote_source:
        quote_text, quote_path = load_quote_source(args.quote_source)

    figure_names = set()
    fig_map_path = args.figure_map
    if not fig_map_path:
        cdir = os.path.dirname(os.path.abspath(args.cards))
        for cand in (os.path.join(cdir, "figs", "figure-map.json"),
                     os.path.join(cdir, "..", "figs", "figure-map.json")):
            if os.path.isfile(cand):
                fig_map_path = cand
                break
    if fig_map_path and os.path.isfile(fig_map_path):
        try:
            fm = json.loads(Path(fig_map_path).read_text(encoding="utf-8"))
            figure_names = {os.path.basename(f.get("path") or f.get("name") or "")
                            for f in fm.get("figures") or []}
        except ValueError:
            figure_names = set()

    cfg = json.loads(Path(args.cards).read_text(encoding="utf-8"))
    cards = cfg.get("cards") or []
    problems, warnings = [], []

    # 事实清单（可选）：article 档用它校验 claim id、状态与「是否被处理」
    claims, claim_by_id, claims_path = [], {}, None
    if args.claims:
        claims_path = args.claims
        try:
            raw_claims = json.loads(Path(args.claims).read_text(encoding="utf-8"))
            claims = raw_claims.get("claims") if isinstance(raw_claims, dict) else raw_claims
            claims = [x for x in (claims or []) if isinstance(x, dict)]
            claim_by_id = {str(x.get("id")): x for x in claims if x.get("id")}
        except (ValueError, OSError) as e:
            warnings.append({"code": "claims_unreadable", "card": "-",
                             "msg": "claims 清单读不出来（%s）：%s" % (args.claims, e)})
            claims, claim_by_id, claims_path = [], {}, None

    # 代码解读模式：根目录与 code-map（未显式指定时在 cards 同目录/上级 gen 找）
    code_root = os.path.abspath(os.path.expanduser(args.code_root)) if args.code_root else None
    code_map = None
    cm_path = args.code_map
    if not cm_path:
        cdir = os.path.dirname(os.path.abspath(args.cards))
        for cand in (os.path.join(cdir, "code-map.json"),
                     os.path.join(cdir, "..", "code-map.json"),
                     os.path.join(cdir, "..", "gen", "code-map.json")):
            if os.path.isfile(cand):
                cm_path = cand
                break
    if cm_path and os.path.isfile(cm_path):
        try:
            code_map = json.loads(Path(cm_path).read_text(encoding="utf-8"))
        except ValueError:
            code_map = None
    if code_root and not os.path.isdir(code_root):
        warnings.append({"code": "code_root_missing", "card": "-",
                         "msg": "--code-root 目录不存在：%s（跳过文件溯源）" % code_root})
        code_root = None
    file_line_cache = {}
    file_text_cache = {}
    code_stats = {"code_cards": 0, "snippet_checked": 0, "snippet_failed": 0,
                  "avg_lines": 0, "_lines": 0}
    inline_stats = {"cards": 0, "with_annotation": 0, "with_output": 0,
                    "avg_lines": 0, "_lines": 0, "max_line": 0}

    def bad(code, kid, msg):
        problems.append({"code": code, "card": kid, "msg": msg})

    def warn(code, kid, msg):
        warnings.append({"code": code, "card": kid, "msg": msg})

    if not isinstance(cards, list) or not cards:
        bad("empty_cards", "-", "无候选卡")
        cards = []
    try:
        quality.validate_config(cfg)
    except (TypeError, ValueError) as e:
        return {"ok": False, "problems": [{"card": "-", "code": "config", "msg": str(e)}], "warnings": []}
    if not cfg.get("deck"):
        bad("no_deck", "-", "cards.json 缺少 deck")
    qa = cfg.get("model") or {}
    if len(qa.get("fields") or ["正面", "背面"]) != 2:
        bad("model_fields", "-", "问答模型必须两字段（正面/背面）")

    parent_deck = cfg.get("deck") or ""
    declared_decks = {d.get("name") for d in (cfg.get("decks") or []) if isinstance(d, dict)}
    deck_counts = {}
    code_ref_cards = 0
    card_code_files = []

    chunks = {}
    ci_chunks = {}
    if args.chunks:
        data = json.loads(Path(args.chunks).read_text(encoding="utf-8"))
        chunks = quality.index_chunks(data)
        # chunk_id 是人手抄进卡片的，大小写常和 doc_key（全大写）不一致
        ci_chunks = {k.upper(): k for k in chunks}

    seen, guids, kids, covered = {}, set(), set(), set()
    similar = {}
    types = {}
    missing_stamp = 0
    quote_cards = 0
    image_origins = {}
    image_use = {}
    image_missing = []
    kpoints = {}
    layer_counts = {}
    claim_refs = set()
    for i, c in enumerate(cards, 1):
        defect = quality.shape(c)
        if defect:
            bad("schema", "K-%04d" % i, defect)
            cards[i-1] = {}
            continue
        kid = c.get("kid") or "K-%04d" % i
        if kid in kids:
            bad("duplicate_kid", "-", "重复卡号 " + kid)
        kids.add(kid)
        if c.get("guid") in guids:
            bad("duplicate_guid", "-", "重复 GUID " + c["guid"])
        if c.get("guid"):
            guids.add(c["guid"])
        typ = c.get("type") or "qa"
        types[typ] = types.get(typ, 0) + 1
        if typ not in TYPES:
            bad("type_invalid", kid, "type=%s 不在允许集合" % typ)
        cat_val = str(c.get("category") or "").strip()
        if not cat_val:
            bad("no_category", kid, "缺 category（分类）")
        elif cat_val.startswith("未分类"):
            bad("uncategorized_category", kid, "category 仍是占位值「%s」，须填真实分类" % cat_val)
        if not c.get("source"):
            bad("no_source", kid, "缺 source（来源）")
        if not re.search(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}", str(c.get("source")) + str(c.get("generated_at"))):
            missing_stamp += 1

        raw_deck = (c.get("deck") or "").strip()
        cdeck = raw_deck or parent_deck
        if cdeck:
            deck_counts[cdeck] = deck_counts.get(cdeck, 0) + 1
        if raw_deck:
            if raw_deck != parent_deck and raw_deck not in declared_decks:
                bad("deck_not_declared", kid,
                    "卡级 deck「%s」不在 cards.json 顶层 decks 清单（出包会缺 id/路由）" % raw_deck)
            if raw_deck != parent_deck and not raw_deck.startswith(parent_deck + "::"):
                bad("deck_parent", kid, "目标不在父牌组下 " + raw_deck)
            if raw_deck != parent_deck and "::" not in raw_deck:
                warn("deck_not_hierarchical", kid,
                     "子牌组建议用 `%s::章节名` 的 :: 分层命名" % parent_deck)

        # 代码解读模式：source/refs 中的文件应能在 --code-root 下找到
        if code_root:
            refs = [r.get("path") for r in (c.get("refs") or [])
                    if isinstance(r, dict) and r.get("path")]
            paths, missing, existed = [], [], []
            source_text = c.get("source") or ""
            source_line_refs = [(m.group(1), int(m.group(2)))
                                for m in CODE_LINE_RE.finditer(source_text)]
            for p in refs + source_paths(source_text):
                if not p or p.startswith("http") or p in paths:
                    continue
                paths.append(p)
                full = os.path.join(code_root, p)
                if os.path.isfile(full):
                    existed.append(p)
                    matched = [ln for rel, ln in source_line_refs
                               if rel == p or p.endswith("/" + rel) or rel.endswith("/" + p)]
                    if matched:
                        try:
                            if p not in file_line_cache:
                                with open(full, "rb") as fh:
                                    file_line_cache[p] = sum(1 for _ in fh)
                            for ln in matched:
                                if ln > file_line_cache[p]:
                                    warn("code_line_out_of_range", kid,
                                         "%s 只有 %d 行，却引用到第 %s 行"
                                         % (p, file_line_cache[p], ln))
                                    break
                        except OSError:
                            pass
                else:
                    missing.append(p)
            if existed:
                code_ref_cards += 1
                card_code_files.append((c, existed))
            if missing:
                warn("code_source_missing", kid,
                     "来源文件在代码工程中找不到：%s（若来源是文档/网页可忽略，或去掉 --code-root）"
                     % "、".join(missing[:3]))

        # ---- 代码示例卡：手机可读上限 + 片段逐字命中 + 不摘压缩库 ----
        snippet = str(c.get("code") or "")
        if snippet.strip() and not args.no_code_snippet_check:
            code_stats["code_cards"] += 1
            body_lines = snippet.replace("\t", "  ").split("\n")
            real_lines = [ln for ln in body_lines if ln.strip() and not CODE_SKIP_RE.match(ln)]
            code_stats["_lines"] += len(real_lines)
            if len(real_lines) > CODE_MAX_LINES:
                warn("code_snippet_too_long", kid,
                     "代码片段 %d 行，超过手机一屏上限 %d 行；切成两张卡或只留关键段"
                     % (len(real_lines), CODE_MAX_LINES))
            wide = [ln for ln in real_lines if len(ln) > CODE_MAX_WIDTH]
            if wide:
                warn("code_line_too_wide", kid,
                     "有 %d 行超过 %d 字符（最长 %d）；手机上要横向拖很久"
                     % (len(wide), CODE_MAX_WIDTH, max(len(x) for x in wide)))
            if not (c.get("code_notes") or []):
                warn("code_card_no_note", kid,
                     "有代码段但没有 code_notes：退化成截图式卡，补 2–5 条逐行注释")
            ref = str(c.get("code_ref") or "").strip()
            path, s0, e0 = code_ref_parts(ref)
            if not s0:
                bad("code_ref_missing", kid,
                    "type=code 带代码片段时必须写 code_ref（如 `src/a.js:120-135`）")
            elif not code_root:
                pass  # 没给代码根就没法比对，只做结构检查
            else:
                full = os.path.join(code_root, path)
                if not os.path.isfile(full):
                    warn("code_source_missing", kid,
                         "code_ref 指向的文件不存在：%s（相对 --code-root）" % path)
                else:
                    try:
                        if path not in file_text_cache:
                            with open(full, encoding="utf-8", errors="ignore") as fh:
                                file_text_cache[path] = fh.read().splitlines()
                        src_lines = file_text_cache[path]
                    except OSError:
                        src_lines = []
                    if src_lines:
                        if e0 and e0 > len(src_lines):
                            warn("code_line_out_of_range", kid,
                                 "%s 只有 %d 行，code_ref 却写到第 %d 行"
                                 % (path, len(src_lines), e0))
                        else:
                            ok, detail = verify_snippet(snippet, src_lines, s0, e0)
                            code_stats["snippet_checked"] += 1
                            if not ok:
                                code_stats["snippet_failed"] += 1
                                bad("code_snippet_mismatch", kid,
                                    "代码片段与源码 %s:%d 起的内容对不上——%s"
                                    % (path, s0, detail))
                        if code_map:
                            sf = code_map.get("single_file") or {}
                            end = e0 or (s0 + len(real_lines))
                            for v in sf.get("vendored") or []:
                                vs, ve = v.get("start_line"), v.get("end_line")
                                if sf.get("file") != path or not vs or not ve:
                                    continue
                                if s0 <= ve and end >= vs:
                                    bad("code_vendored_excerpt", kid,
                                        "片段落在内联第三方库区间 %d–%d（%s）：压缩库不能当业务代码讲"
                                        % (vs, ve, v.get("reason", "")))
                                    break

        img = c.get("image")
        inline_img = bool(IMG_TAG_RE.search("\n".join(
            str(c.get(k) or "") for k in ("front", "back", "text", "extra"))))
        has_image = bool(img) or inline_img
        if typ == "img" and not has_image:
            bad("image_missing", kid, "看图题缺图")
        if img:
            image_use.setdefault(os.path.normpath(img), []).append(kid)
            # 图片路径可能是相对 cards.json 的，也可能是相对任务根目录的
            # （weread_figures 写回的就是 figs/xxx.png）。两处都找，避免误报。
            base = str(media_base or os.path.dirname(os.path.abspath(args.cards)))
            cands = [img] if os.path.isabs(img) else [
                os.path.join(base, img),
                os.path.join(os.path.dirname(base), img),
            ]
            if not any(os.path.isfile(x) for x in cands):
                bad("image_missing", kid, "配图找不到：%s（已查 %s）"
                    % (img, "、".join(os.path.dirname(x) or "." for x in cands[:2])))
        if has_image:
            if not c.get("image_caption"):
                warn("image_no_caption", kid, "配图卡建议写 image_caption（图注）")
            origin = c.get("image_origin")
            if origin:
                image_origins[origin] = image_origins.get(origin, 0) + 1
            if origin and origin not in IMAGE_ORIGINS:
                warn("image_origin_invalid", kid,
                     "image_origin=%s 不在 %s" % (origin, "/".join(sorted(IMAGE_ORIGINS))))
            elif origin == "page_live" or origin == "page_mock":
                cap_now = str(c.get("image_caption") or "")
                prob = page_origin_caption_problem(origin, cap_now)
                if prob:
                    bad("page_caption_mismatch", kid, prob)
            elif origin == "code_shot":
                if not str(c.get("image_caption") or "").startswith(CODE_SHOT_PREFIX):
                    bad("code_shot_caption_mismatch", kid,
                        "image_origin=code_shot（代码截图）的图注必须以「%s」开头，当前：%s"
                        % (CODE_SHOT_PREFIX, str(c.get("image_caption") or "")[:40] or "空"))
            elif origin == "self" and c.get("image_scope") != "topic":
                if not str(c.get("image_caption") or "").startswith("自绘"):
                    warn("image_origin_mismatch", kid,
                         "自绘图图注要以「自绘：」开头，别让读者以为它来自原书")
            elif origin == "ai_local":
                cap_ai_local = str(c.get("image_caption") or "")
                if c.get("image_scope") != "topic" and not cap_ai_local.startswith("AI图"):
                    warn("image_origin_mismatch", kid,
                         "本机离线模型出图（image_origin=ai_local）单卡图注要以「AI图：」开头，"
                         "让读者知道这是 AI 绘图而不是原书插图或自绘")
                elif c.get("image_scope") == "topic" and "自绘" in cap_ai_local:
                    warn("topic_image_origin_mismatch", kid,
                         "image_origin=ai_local 但图注标了「自绘」，来源标注冲突")
            elif origin == "poster":
                cap_poster = str(c.get("image_caption") or "")
                if c.get("image_scope") != "topic":
                    warn("image_origin_mismatch", kid,
                         "排字合成（image_origin=poster）只用于 image_scope=topic 的专题总结图；"
                         "单卡配图请用原文图、diagram 或 render --provider drawio/Pillow")
                elif "自绘" in cap_poster:
                    warn("topic_image_origin_mismatch", kid,
                         "image_origin=poster 但图注标了「自绘」，来源标注冲突")
            elif origin == "book" and figure_names:
                if os.path.basename(img or "") not in figure_names:
                    warn("image_not_in_figure_map", kid,
                         "image_origin=book 但 figure-map.json 里没有这张图：%s" % img)
            elif origin == "web" and web_media_root:
                base_name = os.path.basename(img or "")
                # ingest 会把媒体改名为「文档key-原名」，所以除了全名相等，
                # 还接受「原文名是 basename 的后缀」（如 …-03.jpg ← 03.jpg）
                try:
                    names = os.listdir(web_media_root)
                except OSError:
                    names = []
                hit = base_name in names or any(base_name.endswith("-" + n) for n in names)
                if not hit:
                    warn("image_origin_web_missing", kid,
                         "image_origin=web 但原文媒体目录里没有这张图：%s（已查 %s）"
                         % (img, web_media_root))
            elif not origin:
                warn("image_origin_missing", kid,
                         "配图建议标 image_origin（ai/ai_local/poster/self/book/code/web/page_live/page_mock），避免来源混淆")
            scope = c.get("image_scope")
            if scope and scope not in IMAGE_SCOPES:
                warn("image_scope_invalid", kid,
                     "image_scope=%s 不在 card/topic（普通配图可留空或写 card，专题总结图写 topic）" % scope)
            caption = str(c.get("image_caption") or "")
            if scope == "topic":
                if origin not in ("ai", "ai_local", "self", "poster"):
                    warn("topic_image_origin_mismatch", kid,
                         "image_scope=topic 的专题总结图来源须为 poster（排字合成，默认）、"
                         "ai_local（本机离线模型）、ai（公网 AI）或 self（draw.io/Pillow 本地自绘），当前为 %s"
                         % (origin or "空"))
                if not caption.startswith("专题图"):
                    warn("topic_image_caption_mismatch", kid,
                         "专题总结图图注要以「专题图：」开头，便于一眼识别整套笔记的总览图")
                elif origin == "self" and "自绘" not in caption:
                    warn("topic_image_caption_mismatch", kid,
                         "本地自绘的专题总结图图注须含「（自绘）」，避免读者误以为它是 AI 生成或原书插图")
                elif origin in ("ai", "ai_local", "poster") and "自绘" in caption:
                    warn("topic_image_origin_mismatch", kid,
                         "image_origin=%s 但图注标了「自绘」，来源标注冲突" % origin)
            elif origin == "ai" and not caption.startswith("主题图"):
                warn("image_origin_mismatch", kid,
                     "单卡 AI 配图已停用：AI 只允许用于 image_scope=topic 的专题总结图（图注「专题图：」开头）；"
                     "旧专题遗留单卡 AI 图图注须以「主题图：」开头（并加 --allow-legacy-ai）")
        else:
            if c.get("image_origin"):
                warn("image_origin_without_image", kid, "写了 image_origin 却没有 image")
            if require_image:
                image_missing.append(kid)
                bad("image_required", kid,
                    "本专题启用了 --require-all-images：每张 Anki 笔记至少需要一张主题配图："
                    "用原文图，或跑 `card_illustration.py render` / `diagram`（本地绘制，0 AI 积分）；"
                    "本机离线模型可用时单卡也可用 `render --provider ai-local`（image_origin=ai_local，0 公网积分）；"
                    "公网 AI 绘图只允许每专题 1 张专题总结图；默认按需配图时不需要强制每张卡有图")

        if typ == "cloze":
            text = c.get("text") or ""
            if text.count("{{c") != 1:
                bad("cloze_count", kid, "填空一句必须恰好 1 个挖空，实际 %d 个" % text.count("{{c"))
            if not quality.valid_cloze(text):
                bad("cloze_empty", kid, "填空卡没有 {{c1::}} 挖空")
            # 挖空内容本身是 `<applet>` 这类标签名时，若渲染前就被当标签剥掉，
            # 卡面只剩一个空的【】，学员看不到答案。这里按「渲染后的题干」拦。
            front_text, back_text = plain(text.replace("{{c1::", "").replace("}}", "")), plain(c.get("extra"))
            if not back_text.strip():
                bad("empty_extra", kid, "填空卡 Extra 为空：至少写 1 条判断依据，否则卡背只剩页脚")
            _fmt = re.compile(r"(?i)</?(?:code|b|i|em|strong|span|br|sub|sup|u|mark)(?:\s[^>]*)?>")
            for _inner in re.findall(r"{{c\d+::(.*?)}}", text, flags=re.S):
                if not _fmt.sub("", _inner).strip():
                    bad("cloze_blank_vanished", kid,
                        "挖空内容为空（或只有排版标签），卡面会留一个空【】；改成可读的文字判据")
                    break
        else:
            front_text, back_text = plain(c.get("front")), plain(c.get("back"))
            if not front_text.strip():
                bad("empty_front", kid, "正面为空")
            if not back_text.strip():
                bad("empty_back", kid, "背面为空")
            # 代码片段里的 ?（如 (?:pattern)、o+?、三元 ? :）不算「第二个问句」
            q_src = re.sub(r"<code>.*?</code>", "", str(c.get("front") or ""), flags=re.S)
            q_marks = q_src.count("？") + q_src.count("?")
            if typ in ("qa", "code") and q_marks != 1:
                bad("not_single_question", kid, "问答应恰好 1 个问号（<code> 内不计），实际 %d 个" % q_marks)
            if typ == "qa" and len(front_text) > args.max_front:
                bad("front_too_long", kid, "正面 %d 字，超 %d" % (len(front_text), args.max_front))
            if typ == "judge":
                verdict = re.search(r"答案\s*[:：]?\s*(正确|错误|对|错)", back_text)
                if not verdict:
                    bad("judge_no_answer", kid, "判断题背面必须写「答案：正确/错误」")
                elif not back_text[verdict.end():].strip("。 \n，；:："):
                    bad("judge_no_reason", kid, "判断题缺理由或正确表述")
                elif verdict[1] in ("错误", "错") and not re.search(r"应为|应当|正确|应是|改为|实际|而是", back_text[verdict.end():]):
                    bad("judge_no_correction", kid, "请补充正确表述")
            if typ == "mcq":
                opts = re.findall(r"(?m)^\s*([A-D])[.、．:：)][ \t]*\S", unicodedata.normalize('NFKC', front_text))
                if sorted(opts) != list("ABCD"):
                    bad("mcq_options", kid, "A/B/C/D 各一项，选项之间请分行")
                if not re.search(r"答案\s*:?\s*[A-D](?![A-Za-z]|\s*[,、/]?\s*[A-D]\b)", unicodedata.normalize('NFKC', back_text)):
                    bad("mcq_no_answer", kid, "选择题须给出唯一答案 A/B/C/D")

        if typ in ("qa", "judge", "mcq"):
            n = bullets(c.get("back"))
            if n < 2 or n > 6:
                bad("bullet_count", kid, "背面要点 %d 条，要求 2–4 条（上限 6）" % n)
            if len(back_text) > 420:
                bad("back_too_long", kid, "背面 %d 字，超 420" % len(back_text))

        # 内嵌示例代码（知识卡里的 <pre class="code">）：手机可读 + 有注释 + 有输出
        inline_code_checks(c, kid, warn, inline_stats)

        # 卡面裸 <：源码表达式/标签字符串不转义会被 Anki 当 HTML 标签吞掉后面的文字
        for fname in ("front", "back", "text", "extra", "code_result", "image_caption"):
            rawv = c.get(fname)
            if not isinstance(rawv, str) or "<" not in rawv:
                continue
            bad_tags = [m.group(0)[:24] for m in HTML_TAG_RE.finditer(rawv)
                        if m.group(1).lower() not in CARD_HTML_TAGS]
            if bad_tags:
                warn("html_unescaped_lt", kid,
                     "卡面 %s 含未转义的 <（%s）：渲染时会被当 HTML 标签吞掉文字，请写成 &lt; / &gt;"
                     % (fname, "、".join(bad_tags[:2])))
                break

        joined = plain(c.get("back")) + plain(c.get("extra"))
        for w in EMPTY_WORDS:
            if w in joined:
                bad("empty_words", kid, "出现空话「%s」" % w)

        # 原文 / 解读分层：没有 layer 又出现评价性措辞，容易被当成作者原话
        layer = c.get("layer")
        if layer and layer not in LAYERS:
            warn("layer_invalid", kid, "layer=%s 不在 source/read/mine" % layer)
        elif not layer:
            hits = [w for w in EVAL_WORDS if w in joined]
            if is_article:
                bad("layer_missing", kid,
                    "article 档要求每张卡标 layer=source/read/mine（原文/我的转述/我的判断）")
            elif hits:
                warn("layer_missing", kid, "背面有评价性措辞（%s），请标 layer=source/read/mine"
                     % "、".join(hits[:3]))
        if layer:
            layer_counts[layer] = layer_counts.get(layer, 0) + 1

        # 知识点类型：article 档下必填，并用于「是否只做了摘抄」的结构检查
        kp = c.get("kpoint")
        if kp:
            kpoints[kp] = kpoints.get(kp, 0) + 1
            if kp not in KPOINTS:
                warn("kpoint_invalid", kid, "kpoint=%s 不在允许集合 %s"
                     % (kp, "/".join(sorted(KPOINTS))))
        elif is_article:
            warn("kpoint_missing", kid,
                 "article 档建议标 kpoint（主张 claim/论证链 chain/概念 concept/案例 case/"
                 "前提假设 premise/边界 bound 等）")

        # 事实标注：卡上的 claim id 必须能在清单里找到
        cid_claim = c.get("claim")
        if cid_claim:
            claim_refs.add(str(cid_claim))
            if claims_path and str(cid_claim) not in claim_by_id:
                bad("claim_unknown", kid, "claim=%s 不在 %s" % (cid_claim, claims_path))
        elif claims_path and re.search(r"\d", joined):
            # 卡背有数字/统计却没标事实条目：看清单里有没有能对上的数字
            nums = set(NUM.findall(plain(joined)))
            matched = False
            for cl in claims:
                if nums and nums & set(NUM.findall(str(cl.get("text") or ""))):
                    matched = True
                    break
            if not matched:
                warn("claim_unmarked", kid,
                     "卡背含数字/统计但没标 claim，事实清单里也找不到对应条目：%s"
                     % "、".join(sorted(nums)[:4]))

        # 直接引用：逐字可查 + 长度上限（每卡 ≤1 处、≤80 字为写作口径）
        quotes = extract_quotes((c.get("front") or "") + (c.get("back") or "") + (c.get("extra") or ""))
        if quotes:
            quote_cards += 1
            if len(quotes) > 1:
                warn("quote_too_many", kid, "一张卡有 %d 处直接引用，建议只留 1 处" % len(quotes))
            for q in quotes:
                if len(q) > QUOTE_MAX:
                    warn("quote_too_long", kid, "引用 %d 字，超过 %d 字上限" % (len(q), QUOTE_MAX))
                if quote_text is not None and norm(q) not in quote_text:
                    warn("quote_not_verbatim", kid, "引用在原文里找不到（逐字比对失败）：%s…" % q[:24])

        key = (cdeck, quality.question(c))
        if key in seen:
            bad("duplicate", kid, "题干与 %s 重复" % seen[key])
            bad("duplicate", seen[key], "题干与 %s 重复" % kid)
        seen[key] = kid
        # 按首尾分桶预筛近似项，仅提示语义复核，不自动删卡。
        text = key[1]
        for prefix in (text[:4], text[-4:]):
            bucket = similar.setdefault((cdeck, prefix), {})
            match = next((p for pk, p in bucket.items() if pk != text and
                          2 * min(len(pk), len(text)) >= args.dup_threshold * (len(pk) + len(text)) and
                          SequenceMatcher(None, pk, text).ratio() >= args.dup_threshold), None)
            bucket[text] = kid
            if match:
                warn("near_duplicate", kid, "与 %s 近似，复核差异" % match)
                break

        if args.chunks:
            cids = [ci_chunks.get(k.upper(), k) for k in quality.references(c)]
            unknown = set(cids) - chunks.keys()
            if unknown or not cids:
                bad("unknown_chunk", kid, "缺少或未知来源块 " + ", ".join(sorted(unknown)))
            else:
                covered.update(cids)
                src = "\n".join(chunks[x]["text"] for x in cids)
                if typ == "cloze" and quality.valid_cloze(c.get("text", "")):
                    answer = quality.visible(quality.CLOZE.search(c["text"])[1].partition("::")[0])
                    if re.sub(r"\s+", "", answer) not in re.sub(r"\s+", "", html.unescape(src)):
                        bad("cloze_ungrounded", kid, "挖空答案在来源块中找不到，请核对原句")
                missing = quality.unsupported(c, front_text, back_text, src)
                if missing:
                    bad("ungrounded_number", kid, "原文缺少数字或单位依据 " + ", ".join(missing))
                # 书籍/文章解读以转述为主，术语不要求逐字出现在原文（否则每个同义替换都报错）；
                # 技术/教材 profile 才做术语落地检查。
                if getattr(args, "profile", "tech") not in ("book", "article"):
                    idents = [w for w in IDENT.findall(back_text) if w.lower() not in STOP_IDENT]
                    miss2 = [w for w in idents if w not in src]
                    if len(miss2) >= 2:
                        warn("ungrounded_term", kid, "术语 %s 在原文找不到" % ", ".join(miss2[:5]))

    coverage = None
    if chunks:
        uncovered = [cid for cid in chunks if cid not in covered]
        coverage = {"chunks": len(chunks), "covered": len(covered),
                    "rate": round(len(covered) / max(1, len(chunks)), 3),
                    "uncovered_sample": uncovered[:12]}
        if len(uncovered) / max(1, len(chunks)) > 0.3:
            warn("low_coverage", "-", "未出卡块占比 %.0f%%，可能漏章" % (
                100 * len(uncovered) / max(1, len(chunks))))

    total = len(cards)
    # 子牌组碎片：总量不小但某章只有 1–3 张，建议并回上一级（仅警告）
    child_decks = {n: k for n, k in deck_counts.items() if n != parent_deck}
    if total >= 20:
        for dname, dcnt in child_decks.items():
            if dcnt < 4:
                warn("subdeck_too_fragmented", dname,
                     "子牌组仅 %d 张卡（<4），考虑并入上一级，避免牌组过碎" % dcnt)

    # ---- 事实清单（可选）与 article 档的解读结构检查 ----
    claims_result = None
    if claims_path:
        status_counts = {}
        for cl in claims:
            st = str(cl.get("status") or "")
            status_counts[st] = status_counts.get(st, 0) + 1
            if st not in CLAIM_STATUSES:
                warn("claim_status_invalid", str(cl.get("id") or "-"),
                     "status=%s 不在 %s（本流程不联网核实，没有「已核实」这一档）"
                     % (st, "/".join(sorted(CLAIM_STATUSES))))
            elif st in CLAIM_NEEDS_ADDRESS:
                addressed = str(cl.get("addressed_in") or "").strip() or (str(cl.get("id")) in claim_refs)
                if not addressed:
                    warn("claim_unaddressed", str(cl.get("id") or "-"),
                         "状态为「%s」的事实条目既没有卡引用，也没写 addressed_in"
                         "（解读稿哪一节交代了它）" % CLAIM_STATUS_LABEL.get(st, st))
        claims_result = {"path": claims_path, "total": len(claims),
                         "by_status": status_counts, "referenced_by_cards": len(claim_refs)}
    if is_article and cards:
        if not kpoints.get("claim"):
            warn("kpoint_structure", "-",
                 "全篇没有 kpoint=claim（主张）类卡：只做了摘抄，解读不成立")
        if not (kpoints.get("premise") or kpoints.get("bound")):
            warn("kpoint_structure", "-",
                 "全篇没有 kpoint=premise/bound（前提假设/边界）类卡：缺「作者默认了什么、边界在哪」")
        own = layer_counts.get("read", 0) + layer_counts.get("mine", 0)
        if own / max(1, len(cards)) < 0.15:
            warn("layer_ratio_low", "-",
                 "转述+我的判断只占 %.0f%%（<15%%），基本是原文摘抄" % (100.0 * own / max(1, len(cards))))

    # 配图统计：其余按需，但每次生成 Anki 笔记至少有一条带专题总结图
    # （image_scope=topic + image_origin=poster(排字合成，默认) / ai_local(本机离线模型) / ai(公网文生图) / self(本地自绘)
    #  + 图注「专题图：」开头；默认排字合成，0 积分）
    def _has_image(c):
        return bool(c.get("image")) or bool(IMG_TAG_RE.search(
            "\n".join(str(c.get(k) or "") for k in ("front", "back", "text", "extra"))))
    img_cards = sum(1 for c in cards if _has_image(c))
    self_cards = sum(1 for c in cards if _has_image(c) and c.get("image_origin") == "self")
    topic_cards = sum(1 for c in cards if _has_image(c)
                      and c.get("image_origin") in ("ai", "ai_local", "poster", "self")
                      and c.get("image_scope") == "topic"
                      and str(c.get("image_caption") or "").startswith("专题图"))
    poster_topic_cards = [c.get("id") for c in cards if _has_image(c)
                          and c.get("image_origin") == "poster" and c.get("image_scope") == "topic"]
    ai_topic_cards = [c.get("id") for c in cards if _has_image(c)
                      and c.get("image_origin") == "ai" and c.get("image_scope") == "topic"]
    ai_card_cards = [c.get("id") for c in cards if _has_image(c)
                     and c.get("image_origin") == "ai" and c.get("image_scope") != "topic"]
    ai_total = len(ai_topic_cards) + len(ai_card_cards)
    ai_exceeded = len(ai_topic_cards) > ai_max_per_topic
    # 本机离线模型出图（image_origin=ai_local）：不计公网 AI 配额；仅 ai_policy=off 时一并禁用
    local_ai_topic_cards = [c.get("id") for c in cards if _has_image(c)
                            and c.get("image_origin") == "ai_local" and c.get("image_scope") == "topic"]
    local_ai_card_cards = [c.get("id") for c in cards if _has_image(c)
                           and c.get("image_origin") == "ai_local" and c.get("image_scope") != "topic"]
    local_ai_total = len(local_ai_topic_cards) + len(local_ai_card_cards)

    if getattr(args, "no_local_ai", False) and local_ai_total:
        # 用户明确要求不用本地 AI：零容忍硬问题（不随 --allow-legacy-ai 降级），生成侧另有 --no-local-ai 拦截
        bad("local_ai_image_forbidden", "%d 张" % local_ai_total,
            "用户已明确不用本地 AI 生成图片（--no-local-ai），但发现 %d 张 image_origin=ai_local 配图"
            "（专题 %d / 单卡 %d）：请改用排字合成 poster、draw.io/Pillow 自绘或原文图后重跑；"
            "专题图用 `python3 scripts/card_illustration.py topic --atoms \"OUT\"/plan/atoms/part-*.json --no-local-ai --force` 重画，"
            "单卡用 `render --provider pillow|drawio|auto`。"
            % (local_ai_total, len(local_ai_topic_cards), len(local_ai_card_cards)))

    def _ai_problem(code, card, msg):
        if args.allow_legacy_ai:
            warn(code, card, msg + "（旧专题兼容 --allow-legacy-ai，已降为告警）")
        else:
            bad(code, card, msg)

    if ai_policy in ("topic-only", "off") and ai_card_cards:
        _ai_problem(
            "ai_image_non_topic", ",".join(str(x) for x in ai_card_cards if x)[:80] or "%d 张" % len(ai_card_cards),
            "发现 %d 张单卡公网 AI 配图（image_origin=ai 且非 image_scope=topic）：公网 AI 绘图只允许每专题 1 张专题总结图；"
            "单卡配图请改用原文图、archify `diagram`、`render --provider drawio/Pillow`（0 积分），"
            "或本机离线模型可用时 `render --provider ai-local`（image_origin=ai_local，0 公网积分）。"
            "旧专题续写可显式加 --allow-legacy-ai" % len(ai_card_cards))
    if ai_policy == "off" and (ai_total or local_ai_total):
        _ai_problem(
            "ai_image_disabled", "%d 张" % (ai_total + local_ai_total),
            "当前 ai_policy=off 禁用 AI 绘图，但发现 %d 张 image_origin=ai 与 %d 张 image_origin=ai_local 的配图："
            "请改为本地非 AI/原文图；旧专题兼容可显式加 --allow-legacy-ai" % (ai_total, local_ai_total))
    if ai_exceeded:
        _ai_problem(
            "ai_image_over_budget", ",".join(str(x) for x in ai_topic_cards if x)[:80],
            "专题公网 AI 图 %d 张，超过配额 %d（每专题仅允许 1 张专题总结图）：保留 1 张，其余改本地/原文图；"
            "旧专题续写可显式加 --allow-legacy-ai" % (len(ai_topic_cards), ai_max_per_topic))

    topic_required = not args.allow_no_topic_image
    if cards and topic_required and topic_cards < 1:
        bad("topic_illustration_required", "-",
            "每次生成 Anki 笔记至少要有一条笔记带专题总结图"
            "（image_scope=topic、image_origin=poster / ai_local / ai / self、图注以「专题图：」开头）："
            "累计交付 prepare 前用一条 0 积分命令直出并写回："
            "`card_illustration.py topic --atoms \"OUT\"/plan/atoms/part-*.json`"
            "（默认本机 Chrome 可用就排字合成 poster（文字 100% 正确、约 1–2 秒）；无 Chrome 才本机离线模型 ai_local；"
            "都不行降级 draw.io/Pillow 自绘；显式 --provider ai 走纯模型 AI，每专题公网配额 1 张）；"
            "已有 gen/cards.json 的旧式独立 merge 流程用 --cards OUT/gen/cards.json；"
            "旧专题兼容可加 --allow-no-topic-image（--allow-no-self-image 为同义别名）")

    # 专题图非 poster/ai_local 的判定只看确定性证据（config 策略 / 落盘 manifest.json / 显式 flag），
    # 绝不实时 probe ComfyUI 或 Chrome：同一批产物在任何时候、任何机器上跑卡检结论一致。
    topic_policy_mode = "not-required"
    topic_unverified = []
    if cards and topic_required and topic_cards >= 1 and ai_policy != "off" \
            and not getattr(args, "allow_local_ai_fallback", False) \
            and not local_ai_topic_cards and not poster_topic_cards:
        topic_img_cards = [c for c in cards if _has_image(c) and c.get("image_scope") == "topic"
                           and c.get("image_origin") in ("self", "ai")]
        ev_ok, ev_mode, topic_unverified = _topic_non_ai_evidence(
            topic_img_cards, args.cards, media_base, illustration_policy)
        topic_policy_mode = ev_mode if ev_ok else "unverified"
        if not ev_ok:
            bad("topic_illustration_local_required", "-",
                "专题总结图非 poster/ai_local（当前来源：%s）且缺少确定性降级证据（未通过 manifest 核对的卡：%s）。"
                "卡检不做实时服务探测；放行条件为以下之一："
                "① 由 `card_illustration.py topic` 标准命令生成并在 manifest.json 留有 drawio/pillow 降级记录（同一 image 与 origin）；"
                "② config.json 的 illustration.topic_provider 显式设为 drawio/pillow；"
                "③ 用户明确要求非 AI 绘制或保留旧图时加 `--allow-local-ai-fallback`（或 ai_policy=off）。"
                "请用标准命令重画（`python3 scripts/card_illustration.py topic --atoms \"OUT\"/plan/atoms/part-*.json --force`，"
                "环境有 Chrome 会自动出 poster，无 Chrome 会落 drawio/pillow 并写 manifest），不要用自写脚本塞 self 绕过。"
                % (",".join(sorted({str(c.get("image_origin")) for c in topic_img_cards})),
                   ",".join(topic_unverified)[:80] or "-"))
    elif cards and topic_required and topic_cards >= 1:
        if local_ai_topic_cards or poster_topic_cards:
            topic_policy_mode = "poster-or-local-ai"
        elif args.allow_local_ai_fallback or ai_policy == "off":
            topic_policy_mode = "explicit-flag-or-policy"

    result = {"cards": total, "types": types,
              "type_pct": {k: round(v / max(1, total) * 100, 1) for k, v in types.items()},
              "profile": args.profile,
              "empty_fields": {f: {"empty": sum(1 for c in cards if not c.get(f)), "total": total}
                               for f in ("summary", "concept", "links", "tags", "image", "image_caption")},
              "quotes": {"cards": quote_cards,
                         "source_checked": bool(quote_text is not None),
                         "source": quote_path},
              "image_origins": image_origins,
              "ai_images": {"total": ai_total, "topic": len(ai_topic_cards),
                            "card": len(ai_card_cards), "policy": ai_policy,
                            "max_per_topic": ai_max_per_topic, "exceeded": ai_exceeded},
              "local_ai_images": {"total": local_ai_total, "topic": len(local_ai_topic_cards),
                                  "card": len(local_ai_card_cards)},
              "typeset_images": {"total": len(poster_topic_cards), "topic": len(poster_topic_cards)},
              "topic_illustration_policy": {"mode": topic_policy_mode, "unverified_cards": topic_unverified},
              "decks": {"parent": parent_deck, "declared": sorted(n for n in declared_decks if n),
                        "cards_by_deck": deck_counts},
              "problems": problems, "warnings": warnings, "coverage": coverage,
              "ok": not problems}
    result["kpoints"] = kpoints
    result["layers"] = layer_counts
    result["claims"] = claims_result
    # 页面配图（page_live / page_mock）：存在 plan/pages.json 时校验覆盖、哈希、来源与图注一致
    result["page_shots"] = check_page_shots(
        cards, os.path.dirname(os.path.abspath(args.cards)), args, bad, warn,
        code_root=code_root, code_map=code_map)
    # 页面解剖分析（plan/page-analysis.json）：缺分析/过期/未覆盖/字段不合法
    result["page_analysis"] = check_page_analysis(
        cards, os.path.dirname(os.path.abspath(args.cards)), args, bad, warn)
    # 代码截图（code_shot）：报告/哈希/行区间与 code_ref/源码过期/重复与用量
    code_shot_stats = check_code_shots(
        cards, os.path.dirname(os.path.abspath(args.cards)), args, bad, warn, code_root=code_root,
        media_base=media_base)
    result["code_shots"] = code_shot_stats
    result["ok"] = not problems
    # 配图比例：默认按需配图，按 profile 建议区间告警；只有显式 --require-all-images 才逐卡必配
    img_ratio = round(img_cards / max(1, len(cards)), 3)
    result["image"] = {"cards": img_cards, "total": len(cards), "ratio": img_ratio,
                       "min": args.min_image_ratio, "max": args.max_image_ratio,
                       "required": require_image, "missing": image_missing,
                       "self": self_cards, "topic": topic_cards,
                       "topic_required": topic_required}
    if cards and img_ratio > args.max_image_ratio:
        warn("image_too_many", "%d/%d" % (img_cards, len(cards)),
             "配图卡 %.1f%% 超过建议上限 %.0f%%，除非原文以图为主，否则只保留真正帮助理解的图" % (
                 img_ratio * 100, args.max_image_ratio * 100))
    if not require_image and len(cards) >= 10 and img_ratio < args.min_image_ratio:
        warn("image_too_few", "%d/%d" % (img_cards, len(cards)),
             "配图卡仅 %.1f%%，低于建议下限 %.0f%%：如确有结构、流程或对比需要图解，"
             "可按需补原文图或主题图（见 topic-illustrations.md），不要为凑比例加装饰图" % (
                 img_ratio * 100, args.min_image_ratio * 100))
    # 一图最多 3 卡：超过就是把牌组做成图册了
    overused = {p: ks for p, ks in image_use.items() if len(ks) > 3}
    result["image"]["files"] = {os.path.basename(p): len(ks) for p, ks in image_use.items()}
    for p, ks in sorted(overused.items(), key=lambda x: -len(x[1])):
        warn("image_overused", ",".join(ks[:6]),
             "同一张图挂了 %d 张卡（上限 3）：%s；请拆成不同图或改成文字判据"
             % (len(ks), os.path.basename(p)))

    mix_target = (cfg.get("type_mix") or "")
    if mix_target and total >= 10:
        want = {}
        for part in mix_target.split(","):
            if ":" in part:
                k, v = part.split(":", 1)
                try:
                    want[k.strip()] = float(v)
                except ValueError:
                    pass
        if want:
            for k, pct in want.items():
                actual = round(types.get(k, 0) / total * 100, 1)
                if abs(actual - pct) > 12:
                    warn("type_mix_off", k,
                         "目标 %.0f%% 实际 %.1f%%，差 %.1fpp；补拆/删减该题型" % (pct, actual, actual - pct))

    if missing_stamp:
        warnings.append({"code": "no_timestamp", "card": "%d 张" % missing_stamp,
                         "msg": "未写生成时间，出包时由 build_apkg 统一补（-生成于 YYYY-MM-DD HH:MM）"})

    # 模块覆盖（基于 source/refs 路径前缀与牌组名匹配；只对建议拆套/子牌组的模块告警）
    code_result = None
    if code_map:
        coverage_mods = []
        for m in code_map.get("modules") or []:
            mp = (m.get("path") or ".").rstrip("/")
            if mp == ".":
                continue
            name = m.get("name") or os.path.basename(mp)

            def in_module(c):
                refs = [r.get("path", "") for r in (c.get("refs") or []) if isinstance(r, dict)]
                files = refs + source_paths(c.get("source"))
                if any(f == mp or f.startswith(mp + "/") for f in files):
                    return True
                deckstr = "%s %s" % (c.get("deck") or "", cfg.get("deck") or "")
                return bool(name) and name in deckstr

            hit = sum(1 for c in cards if in_module(c))
            suggested = bool(m.get("suggest_subdeck")) or (m.get("est_cards") or 0) >= 10
            coverage_mods.append({"module": name, "path": mp, "cards": hit,
                                  "suggested_subdeck": suggested})
            if suggested and hit == 0:
                warn("module_no_cards", name,
                     "建议覆盖的模块「%s」暂无溯源到它的卡片；本期不做请在解读计划标注范围，"
                     "避免被当成漏读" % name)
        code_result = {"root": code_root, "map": cm_path or args.code_map,
                       "cards_with_existing_code_ref": code_ref_cards,
                       "modules": coverage_mods}

    # 单文件应用：每个应用脚本分区至少被一张卡溯源到，避免整段漏读
    sf_map = (code_map or {}).get("single_file") or {}
    if sf_map.get("sections"):
        spans = []
        for c in cards:
            for r in (c.get("refs") or []):
                if isinstance(r, dict) and r.get("line_start"):
                    spans.append((int(r["line_start"]), int(r.get("line_end") or r["line_start"])))
            _, cs, ce = code_ref_parts(c.get("code_ref"))
            if cs:
                spans.append((cs, ce or cs))
        uncovered = []
        for sec in sf_map["sections"]:
            if sec.get("kind") != "app" or (sec.get("nonempty") or 0) < 100:
                continue
            hit = any(s0 <= sec["end_line"] and (e0 or s0) >= sec["start_line"] for s0, e0 in spans)
            if not hit:
                uncovered.append("%d–%d" % (sec["start_line"], sec["end_line"]))
        if uncovered:
            warn("single_file_section_uncovered", "-",
                 "这些应用脚本分区没有任何卡溯源：%s（本期不读就在阅读计划里标注范围）"
                 % "、".join(uncovered))

    # 代码示例卡统计：即使没给 code-map 也输出，便于判断「代码卡配额」是否达标
    n_code = code_stats["code_cards"] or 1
    snippet_stats = dict(code_stats)
    snippet_stats.pop("_lines", None)
    snippet_stats["avg_lines"] = round(code_stats["_lines"] / float(n_code), 1)
    snippet_stats["ratio"] = round(100.0 * code_stats["code_cards"] / max(1, len(cards)), 1)
    if code_result is None:
        code_result = {"root": code_root}
    code_result["code_cards"] = snippet_stats
    if code_stats["code_cards"] and snippet_stats["ratio"] < 8:
        warnings.append({"code": "code_card_low_ratio", "card": "-",
                         "msg": "代码卡只占 %.1f%%；技术精讲类建议 12%%–25%%（8–12 张/60 张）"
                                % snippet_stats["ratio"]})

    code_result["code_shots"] = {
        "total": code_shot_stats.get("total", 0),
        "stale": code_shot_stats.get("stale", 0),
        "cards": code_shot_stats.get("cards", []),
    }
    result["code"] = code_result

    # 内嵌示例代码统计：技术类精读看这几个数就够了
    lines_total = inline_stats.pop("_lines", 0)
    if inline_stats["cards"]:
        inline_stats["avg_lines"] = round(lines_total / float(inline_stats["cards"]), 1)
        inline_stats["coverage"] = round(100.0 * inline_stats["cards"] / max(1, len(cards)), 1)
        inline_stats["annotation_rate"] = round(
            100.0 * inline_stats["with_annotation"] / inline_stats["cards"], 1)
        inline_stats["output_rate"] = round(
            100.0 * inline_stats["with_output"] / inline_stats["cards"], 1)
    else:
        inline_stats["coverage"] = inline_stats["annotation_rate"] = inline_stats["output_rate"] = 0
    result["inline_code"] = inline_stats

    return result


def main():
    result = check()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
