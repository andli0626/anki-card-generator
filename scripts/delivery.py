#!/usr/bin/env python3
"""逐卡审核、隔离、累计交付。只读输入，不连接 Anki。"""
import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import zipfile

import build_apkg
import build_preview
import card_quality as quality
import card_render
import check_cards
import ingest_source
import media_util
import plan_cards
from publish_files import publish
import verify_apkg


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _frontend_candidates(args, root):
    """从 --code-map 或 <gen>/code-map.json 取前端页面候选（没有就空列表）。"""
    paths = []
    if getattr(args, "code_map", None):
        paths.append(Path(args.code_map))
    paths += [root / "gen/code-map.json", root / "code-map.json"]
    for p in paths:
        try:
            if p.is_file():
                return check_cards.frontend_page_candidates(read(p))
        except (ValueError, OSError):
            continue
    return []


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def checksum(path):
    with path.open('rb') as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1048576), b''):
            h.update(block)
        return h.hexdigest()


def unique(rows, field):
    result = {}
    for row in rows:
        key = row.get(field)
        if not isinstance(key, str) or not key.strip() or key in result:
            raise ValueError("缺失或重复 " + field + " " + str(key))
        result[key] = row
    return result


def freeze(card, base, staged, previous=None):
    refs = [r for key in ("front", "back", "text", "extra", "summary")
            for r in media_util.scan_refs(card.get(key, ""))]
    if card.get("image"):
        refs.append(card["image"])
    saved = (previous or {}).get("media_snapshot", {})
    assets = {}
    for raw in dict.fromkeys(refs):
        if raw in saved:
            # 已冻结的副本只在原始文件缺失时沿用；原始文件仍在但内容已变（如重渲染页面静态复刻图）
            # 时按新内容重新冻结，让修订进入语义审核，而不是继续发布旧图。
            candidate = Path(base) / raw
            if not candidate.is_file() or checksum(candidate) == Path(saved[raw]).parent.name:
                assets[raw] = saved[raw]
                continue
        _, files, missing = media_util.build_media_map([], str(base), [raw])
        if missing:
            raise ValueError("请补齐媒体 " + raw)
        source = Path(next(iter(files.values())))
        relative = Path("assets", checksum(source), source.name)
        target = staged / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copy2(source, target)
        assets[raw] = relative.as_posix()
    if assets:
        card["media_snapshot"] = assets


def restore_assets(cards, base, staged):
    for c in cards:
        for name in c.get("media_snapshot", {}).values():
            target = staged / name
            if (staged.resolve() / "assets") not in target.resolve().parents:
                raise ValueError("历史媒体路径异常")
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(base / name, target)
            if checksum(target) != target.parent.name:
                raise ValueError("媒体内容不符 " + name)


def validate_package(path, cfg, tmp):
    checked = verify_apkg.verify(str(path), expect_cards=len(cfg["cards"]), deck=cfg["deck"])
    if not checked["ok"]:
        raise ValueError(checked["problems"])
    with zipfile.ZipFile(path) as z:
        db = z.extract("collection.anki2", tmp)
    con = sqlite3.connect(db)
    try:
        actual = set(con.execute("select n.guid,c.did,n.mid from notes n join cards c on n.id=c.nid"))
    finally:
        con.close()
    decks = {d["name"]: int(d["id"]) for d in cfg.get("decks", [])}
    decks[cfg["deck"]] = int(cfg["deck_id"])
    expected = {(c["guid"], decks[c.get("deck") or cfg["deck"]],
                 int(cfg["cloze_model" if c.get("type") == "cloze" else "model"]["id"])) for c in cfg["cards"]}
    if expected != actual or len(expected) != len(cfg["cards"]):
        raise ValueError("实际 GUID、模型或牌组与台账不符")


def baseline(root, stage, args):
    gen = root / "gen"
    ledger = gen / "identity.json"
    cards = gen / "cards.json"
    package = root / "delivery" / "cards.apkg"
    if ledger.exists():
        history = read(ledger)
        if checksum(cards) != history["cards_hash"] or checksum(package) != history["package_hash"]:
            raise ValueError("历史清单或包已被改动，停止覆盖")
        cfg = read(cards)
        if history["identities"] != {c["point_id"]: c["guid"] for c in cfg["cards"]}:
            raise ValueError("台账身份不一致")
    elif cards.exists():
        if not args.baseline_apkg:
            raise ValueError("已有 gen/cards.json，首次迁移须提供 --baseline-apkg 并为旧卡填写 point_id")
        package = Path(args.baseline_apkg)
        cfg = read(cards)
        cfg.setdefault("model", {"id": 1800000000001, "fields": ["正面", "背面"]})
        cfg.setdefault("cloze_model", {"id": 1800000000002, "fields": ["Text", "Extra"]})
        cfg.setdefault("deck_id", 1800000000003)
        history = {}
        prepared = card_render.prepare(cfg, str(gen))[0]
        for c, p in zip(cfg["cards"], prepared):
            c["guid"] = build_apkg.note_guid(p, c.get("deck") or cfg["deck"])
            freeze(c, gen, stage / "gen")
    elif package.exists() or args.baseline_apkg:
        raise ValueError("缺少历史 gen/cards.json，不能推断身份")
    else:
        return {}, {}
    quality.validate_config(cfg)
    unique(cfg["cards"], "point_id")
    unique(cfg["cards"], "guid")
    validate_package(package, cfg, stage / "baseline")
    if args.deck and args.deck != cfg["deck"]:
        raise ValueError("牌组更名需要人工核对，已保留历史交付")
    for flag, expected in [(args.deck_id, cfg["deck_id"]), (args.model_id, cfg["model"]["id"]),
                           (args.cloze_model_id, cfg["cloze_model"]["id"])]:
        if flag is not None and int(expected) != flag:
            raise ValueError("禁止改变历史模型或牌组 ID")
    for i, c in enumerate(cfg["cards"], 1):
        c.setdefault("kid", "K-%04d" % i)
    unique(cfg["cards"], "kid")
    return cfg, history


def merge(args, root, stage, old, chunks):
    deck = old.get("deck") or args.deck
    if not deck:
        raise ValueError("首次交付需要 --deck")
    if old:
        write(stage / "gen/deck.json", {
            "deck_id": old.get("deck_id"),
            "model_id": (old.get("model") or {}).get("id"),
            "cloze_model_id": (old.get("cloze_model") or {}).get("id"),
            "subdecks": old.get("decks", []),
        })
    index = root / "plan/split-index.json"
    batches = args.atoms
    if not batches and index.exists():
        batches = [str(root / "plan/atoms" / ("part-%s.json" % p["part"]))
                   for p in read(index)["parts"] if p["budget_cards"] or
                   (root / "plan/atoms" / ("part-%s.json" % p["part"])).exists()]
    if not batches:
        batches = [str(p) for p in sorted((root / "plan/atoms").glob("*.json"))
                   if not p.name.endswith(".before-illustration.json")]
    argv = ["merge", "--out", str(stage), "--chunks", str(chunks), "--deck", deck,
            "--notes", "none", "--atoms", *(batches or [str(root / "plan/atoms/*.json")]),
            "--subdeck", args.subdeck, "--category", args.category or old.get("category", "")]
    if getattr(args, "deck_category", None):
        argv.extend(["--deck-category", args.deck_category])
    for flag, value in [("--style", args.style or old.get("style")),
                        ("--deck-id", old.get("deck_id", args.deck_id)),
                        ("--model-id", old.get("model", {}).get("id", args.model_id)),
                        ("--cloze-model-id", old.get("cloze_model", {}).get("id", args.cloze_model_id))]:
        if value is not None:
            argv.extend([flag, str(value)])
    # 首次未指定 --deck-id 时，plan_cards/id_policy 按真实专题根（而非 /tmp staging）的兄弟目录避让分配
    argv.extend(["--id-scan-root", str(root.parent)])
    try:
        with redirect_stdout(io.StringIO()):
            plan_cards.main(argv)
    except SystemExit as e:
        if not str(e).startswith("没有可合并的 atoms"):
            raise
        return {"deck": deck, "cards": []}, {"problems": [], "warnings": [], "ok": False}
    cfg = read(stage / "gen/cards.json")
    if old:
        cfg.update(model=old["model"], cloze_model=old["cloze_model"])
    argv = ["--cards", str(stage / "gen/cards.json"), "--chunks", str(chunks), "--profile", args.profile]
    for opt in ("claims", "code_root", "quote_source", "figure_map", "code_map", "web_media_root"):
        if getattr(args, opt):
            argv.extend(["--" + opt.replace('_', '-'), getattr(args, opt)])
    # 页面清单：存在就校验（覆盖/哈希/来源/图注一致）；代码解读交付必须写 plan/pages.json
    # （有前端页面就渲染静态复刻或实拍并挂卡；确实无前端页面就写空清单 + reason）
    plan_path = root / "plan/pages.json"
    is_code = bool(getattr(args, "code_root", None) or getattr(args, "code_map", None))
    if plan_path.exists():
        argv.extend(["--pages-plan", str(plan_path), "--page-report", str(root / "gen/figs/pages")])
        if is_code and not getattr(args, "allow_missing_page_shots", False):
            cands = _frontend_candidates(args, root)
            if cands:
                try:
                    plan_data = read(plan_path)
                except ValueError as e:
                    raise ValueError("plan/pages.json 不是合法 JSON：%s（%s）" % (plan_path, e))
                selected = [p for p in (plan_data.get("pages") or [])
                            if isinstance(p, dict) and p.get("selected")]
                if not selected:
                    raise ValueError(
                        "code-map 扫描到 %d 个前端页面候选（如 %s），但 plan/pages.json 没有 selected 页面："
                        "前端代码工程的笔记必须包含前端页面截图——选核心页面后能运行就 page_shots.py 实拍，"
                        "跑不起来就用 page_replica.py 的 source_html 源码直出（或 blocks）静态模拟并挂卡"
                        % (len(cands), check_cards._cand_examples(cands)))
    elif is_code and not getattr(args, "allow_missing_page_shots", False):
        raise ValueError(
            "代码解读交付缺少 plan/pages.json：先跑 `page_replica.py plan --root <工程> --out plan/pages.json` 侦察页面，"
            "选核心页面后能运行就 page_shots.py 实拍、不能运行就 page_replica.py render 静态复刻并挂卡；"
            "工程确实没有前端页面时写 pages=[] 并加顶层 reason 说明")
    if getattr(args, "allow_missing_page_shots", False):
        argv.append("--allow-missing-page-shots")
    if getattr(args, "page_analysis", None):
        argv.extend(["--page-analysis", getattr(args, "page_analysis")])
    if getattr(args, "require_page_analysis", False):
        argv.append("--require-page-analysis")
    if getattr(args, "allow_missing_page_analysis", False):
        argv.append("--allow-missing-page-analysis")
    if getattr(args, "require_all_images", False):
        argv.append("--require-all-images")
    if getattr(args, "ai_policy", None):
        argv.extend(["--ai-policy", args.ai_policy])
    if getattr(args, "allow_legacy_ai", False):
        argv.append("--allow-legacy-ai")
    if getattr(args, "allow_local_ai_fallback", False):
        argv.append("--allow-local-ai-fallback")
    if getattr(args, "no_local_ai", False):
        argv.append("--no-local-ai")
    old_cards = old.get("cards", [])
    # 累计交付/重导：历史账本里已有专题总结图（排字合成 poster/本机模型/公网 AI/本地自绘）时，本批只新增其它卡不重报缺专题图
    inherited_topic = any(c.get("image") and c.get("image_origin") in ("ai", "ai_local", "self", "poster")
                          and c.get("image_scope") == "topic" for c in old_cards)
    if (getattr(args, "allow_no_topic_image", False) or getattr(args, "allow_no_self_image", False)
            or inherited_topic):
        argv.append("--allow-no-topic-image")
    original = unique(old_cards, "point_id")
    # 对明确沿用的图片检查已冻结的副本，原始资料可能已经移动。
    check_cfg = dict(cfg, cards=[])
    for card in cfg["cards"]:
        saved = original.get(card.get("point_id"), {})
        image = card.get("image") or saved.get("image")
        if image and image in saved.get("media_snapshot", {}):
            card = dict(card, image=saved["media_snapshot"][image])
        check_cfg["cards"].append(card)
    write(stage / "gen/candidates.json", check_cfg)
    argv[1] = str(stage / "gen/candidates.json")
    return cfg, check_cards.check(argv, media_base=root / "gen")


PACKET_DROP_FIELDS = {"generated_at", "kid", "guid", "media_snapshot", "chunk_id", "chunks"}
PACKET_FP_LEN = 16


def compact_card_view(card):
    """给 Agent 语义复核看的精简卡片视图（不改变指纹所用的原始 card）。"""
    if not isinstance(card, dict):
        return card
    drop = set(PACKET_DROP_FIELDS)
    if card.get("type") == "cloze":
        drop.update(("front", "back"))
    return {k: v for k, v in card.items()
            if k not in drop and v is not None and v != "" and v != [] and v != {}}


def compact_evidence(chunk):
    out = {k: chunk[k] for k in ("rel", "heading", "loc") if chunk.get(k)}
    out["text"] = chunk.get("text", "")
    return out


def build_review_packet(tasks):
    """同一份原文证据只存一次；任务只带精简候选与短指纹。"""
    evidence, rows = {}, []
    for t in tasks:
        c = t["candidate"]
        ids = quality.references(c)
        for cid, src in zip(ids, t["evidence"]):
            if cid not in evidence:
                evidence[cid] = compact_evidence(src)
        row = {"point_id": t["point_id"], "fingerprint": t["fingerprint"][:PACKET_FP_LEN],
               "evidence_ids": ids, "candidate": compact_card_view(c),
               "warnings": [{k: v for k, v in w.items() if k != "card"}
                            for w in t.get("warnings", [])]}
        if t.get("previous"):
            row["previous"] = compact_card_view(t["previous"])
        rows.append(row)
    return {"version": 1, "evidence": evidence, "tasks": rows}


def fingerprint_ok(vote_fp, full_fp, all_full_fps):
    if not isinstance(vote_fp, str):
        return False
    if vote_fp == full_fp:
        return True
    if len(vote_fp) < PACKET_FP_LEN or not re.fullmatch(r"[0-9a-fA-F]+", vote_fp):
        return False
    short = vote_fp.lower()
    matches = [fp for fp in all_full_fps if fp.startswith(short)]
    return len(matches) == 1 and matches[0] == full_fp


def review(args, root, stage, old, history, cfg, report, sources):
    existing = unique(old.get("cards", []), "point_id")
    approved = dict(existing)
    cards = cfg["cards"]
    errors = defaultdict(list)
    kid_by_index, page_kids = {}, defaultdict(list)
    for idx, c in enumerate(cards, 1):
        kid = c.get("kid") or "K-%04d" % idx
        kid_by_index[idx] = kid
        pg = c.get("page")
        if isinstance(pg, str) and pg:
            page_kids[pg].append(kid)
    known_kids = set(kid_by_index.values())
    for problem in report["problems"]:
        code = problem.get("code") or "check_error"
        msg = problem.get("msg")
        pk = problem.get("card")
        if pk == "-":
            msg = "%s: %s" % (code, msg)
            if code == "topic_illustration_required":
                msg += ('。prepare 前用一条本地非 AI 命令直出专题图（draw.io 优先、Pillow 兜底，0 积分）；'
                        '或 topic --provider ai 生成专题图（默认本机离线模型可用就直接调本机、0 公网积分，'
                        '本机不可用退回旧三步；显式 --ai-backend online 才走公网 AI，每专题最多 1 张）')
            raise ValueError(msg)
        if isinstance(pk, str) and pk in known_kids:
            errors[pk].append(msg)
        elif isinstance(pk, int) and not isinstance(pk, bool) and pk in kid_by_index:
            # 兼容卡检历史上用 1 基整数下标回报的卡级问题，映射回真实 kid
            errors[kid_by_index[pk]].append(msg)
        elif isinstance(pk, str) and pk in page_kids:
            # 页面级硬问题（如 page_analysis_uncovered）：挂到该页已有卡片上，让对应卡进入待处理
            for k in page_kids[pk]:
                errors[k].append("%s: %s" % (code, msg))
        else:
            # fail-closed：任何无法关联到卡片的硬问题都必须阻断出包，绝不静默放行
            raise ValueError("卡检发现无法关联到卡片的硬问题（card=%r）：%s: %s" % (pk, code, msg))
    tasks, changes = [], {"added": [], "updated": [], "retained": []}
    pending = read(stage / "review/merge.json")["pending"]
    decisions = Path(args.decisions) if args.decisions else root / "review/decisions.json"
    votes = unique(read(decisions), "point_id") if decisions.exists() else {}
    counts = Counter(c.get("point_id") for c in cards)
    warnings = defaultdict(list)
    for warning in report["warnings"]:
        warnings[warning["card"]].append(warning)
    for item in pending:
        atom = item.get("atom")
        if isinstance(atom, dict) and isinstance(atom.get("point_id"), str):
            counts[atom["point_id"]] += 1
    ids = [int(c["kid"][2:]) for c in existing.values() if c["kid"].startswith("K-") and c["kid"][2:].isdigit()]
    next_id = max(ids, default=0)
    previous_questions = {quality.question(c): k for k, c in existing.items()}
    revisions = dict(history.get("revisions", {}))
    prepared_items = []
    for c in cards:
        key = c.get("point_id", "").strip()
        why = list(errors[c["kid"]])
        prev = existing.get(key)
        if not key or key != c.get("point_id") or counts[key] != 1:
            why.append("请提供唯一且稳定的 point_id")
        if key != previous_questions.get(quality.question(c), key):
            why.append("题干已对应另一历史身份，请核对 point_id")
        if prev:
            if (prev.get("type", "qa") != c["type"] or prev.get("deck") != c.get("deck")
                    or c.get("guid", prev["guid"]) != prev["guid"]):
                why.append("历史题型、牌组或 GUID 冲突，请核对身份")
            c["guid"] = prev["guid"]
            if prev.get("image") and not c.get("image"):
                for k in ("image", "image_caption", "image_origin", "image_scope"):
                    if k in prev:
                        c[k] = prev[k]
        try:
            freeze(c, root / "gen", stage / "gen", prev)
        except ValueError as e:
            why.append(str(e))
        evidence = [sources[k] for k in quality.references(c)]
        payload = {k: v for k, v in c.items() if k not in ("generated_at", "kid", "guid")}
        revision = digest([payload, evidence, cfg["deck"], args.profile])
        fingerprint = digest([revision, c.get("guid"), revisions.get(key), cfg.get("deck_id"),
                              cfg.get("model"), cfg.get("cloze_model")])
        unchanged = prev and revisions.get(key) == revision
        prepared_items.append({"c": c, "key": key, "prev": prev, "why": why,
                               "evidence": evidence, "fingerprint": fingerprint,
                               "revision": revision, "unchanged": unchanged})
    all_fps = [it["fingerprint"] for it in prepared_items]
    for it in prepared_items:
        c, key, prev, why = it["c"], it["key"], it["prev"], it["why"]
        fingerprint, revision, unchanged = it["fingerprint"], it["revision"], it["unchanged"]
        vote = votes.get(key, {})
        if not why and not unchanged:
            tasks.append({"point_id": key, "fingerprint": fingerprint, "candidate": c,
                          "evidence": it["evidence"], "previous": prev,
                          "warnings": warnings[c["kid"]]})
            if not fingerprint_ok(vote.get("fingerprint"), fingerprint, all_fps):
                why.append("待语义审核或依据已更新")
            elif vote.get("decision") != "pass" or not isinstance(vote.get("reason"), str) or not vote["reason"].strip():
                why.append(str(vote.get("reason") or "缺少审核结论或理由"))
        if why:
            pending.append({"point_id": key, "reason": "；".join(why), "card": c})
            continue
        if unchanged:
            continue
        if prev:
            c["kid"] = prev["kid"]
        else:
            next_id += 1
            c["kid"] = "K-%04d" % next_id
            prepared = card_render.prepare({"cards": [c]}, str(stage / "gen"), with_media=False)[0][0]
            c["guid"] = build_apkg.note_guid(prepared, c.get("deck") or cfg["deck"])
        changes["updated" if prev else "added"].append(key)
        approved[key] = c
        revisions[key] = revision
    updated = set(changes["updated"])
    changes["retained"] = [key for key in existing if key not in updated]
    return approved, revisions, tasks, pending, changes


def inventory(root, stage, sources, approved, pending, data):
    path = root / "plan/points.json"
    planned = unique(read(path), "point_id") if path.exists() else {}
    touched = set()
    for p in pending:
        atom = p.get("atom") or {}
        key = p.get("point_id") or (atom.get("point_id") if isinstance(atom, dict) else None)
        if isinstance(key, str) and key:
            touched.add(key)
    for key, point in planned.items():
        if key not in approved and key not in touched and not point.get("skip_reason", "").strip():
            pending.append({"point_id": key, "reason": "计划中的知识点缺少卡片或跳过理由"})
            touched.add(key)
    ids = list(dict.fromkeys([*planned, *approved, *sorted(touched)]))
    points = [{"point_id": key, "plan": planned.get(key), "delivered": key in approved,
               "pending": key in touched, "chunks": quality.references(approved[key]) if key in approved else []}
              for key in ids]
    covered = {k for c in approved.values() for k in quality.references(c) if k in sources}
    gaps = [k for k in sources if k not in covered]
    files = [r for r in data.get("files", []) if r.get("status") in ("skipped", "failed")]
    write(stage / "plan/knowledge-points.json", {"points": points, "uncovered_chunks": gaps,
          "source_files_to_check": files, "covered": len(covered), "total": len(sources),
          "rate": round(len(covered) / max(1, len(sources)), 4)})


def plan(args, root):
    if not args.inputs:
        raise ValueError("plan 需要 --in 指定输入文件或目录")
    ingest = root / "ingest"
    inputs = [arg for name in args.inputs for arg in ("--in", name)]
    ingest_source.main([*inputs, "--out", str(ingest), "--quiet"])
    paths = ["--chunks", str(ingest / "chunks.json"), "--out", str(root / "plan")]
    split = ["split", *paths, "--topic", args.deck or root.name, "--per-1k", args.per_1k,
             "--max-cards", str(args.max_cards), "--budget-chars", str(args.budget_chars),
             "--profile", args.profile]
    if args.by_page:
        split.append("--by-page")
    with redirect_stdout(io.StringIO()):
        plan_cards.main(["chapters", *paths])
        plan_cards.main(split)
    return {"manifest": str(ingest / "manifest.json"), "plan": read(root / "plan/split-index.json"),
            "brief": str(root / "plan/brief.md"), "rules": str(root / "plan/writing-rules.md")}


def review_brief_md(report, tasks, pending, changes, kp, code_audit=None):
    pcodes = Counter(p.get("code") or "?" for p in report.get("problems", []))
    wcodes = Counter(w.get("code") or "?" for w in report.get("warnings", []))
    lines = [
        "# 审核与交付简报", "",
        "- 待语义审核：**%d** 条（读 `review/review-packet.json`，`decisions.json` 可填其中的 16 位 `fingerprint`）" % len(tasks),
        "- 本次待处理：**%d** 条；卡检 problems=%d / warnings=%d" % (
            len(pending), len(report.get("problems", [])), len(report.get("warnings", []))),
        "- 变更统计：新增 %d / 更新 %d / 保留 %d" % (
            len(changes["added"]), len(changes["updated"]), len(changes["retained"])),
        "- 来源块覆盖：%d/%d（%s），未覆盖 %d 块" % (
            kp.get("covered", 0), kp.get("total", 0), kp.get("rate", 0), len(kp.get("uncovered_chunks", []))),
    ]
    if pcodes:
        lines.append("- problem 分布：" + "，".join("%s×%d" % kv for kv in pcodes.most_common(10)))
    if wcodes:
        lines.append("- warning 分布（非阻断，按需抽查）：" + "，".join("%s×%d" % kv for kv in wcodes.most_common(10)))
    ef = report.get("empty_fields") or {}
    ef_parts = ["%s %d/%d" % (k, v.get("empty", 0), v.get("total", 0))
                for k, v in ef.items() if v.get("empty")]
    if ef_parts:
        lines.append("- 空字段分布（可选字段未填/总数）：" + "，".join(ef_parts))
    ai = report.get("ai_images")
    if isinstance(ai, dict) and ai:
        origins = report.get("image_origins") or {}
        lai = report.get("local_ai_images") or {}
        lines.append("- 配图来源：ai %d（专题 %d / 普通卡 %d，配额 %d/专题），self %d，book %d，code %d，web %d；"
                     "ai_local %d（专题 %d / 普通卡 %d，本机离线模型，0 公网积分）；"
                     "poster %d（排字合成专题图，0 积分）" % (
            ai.get("total", 0), ai.get("topic", 0), ai.get("card", 0), ai.get("max_per_topic", 1),
            origins.get("self", 0), origins.get("book", 0), origins.get("code", 0), origins.get("web", 0),
            lai.get("total", 0), lai.get("topic", 0), lai.get("card", 0),
            (report.get("typeset_images") or {}).get("total", 0)))
        lines.append("- 页面图：page_live 实拍 %d 张，page_mock 静态复刻 %d 张（静态复刻非真机/非运行截图，图注以「页面复刻（静态）：」开头）" % (
            origins.get("page_live", 0), origins.get("page_mock", 0)))
        ps = report.get("page_shots") or {}
        if ps.get("plan"):
            lines.append("- 页面清单校验：选中 %d 页，报告命中 %d，已挂卡 %d%s" % (
                ps.get("selected", 0), ps.get("ok", 0), ps.get("referenced", 0),
                "（旧专题放宽 --allow-missing-page-shots）" if ps.get("relaxed") else ""))
    if changes["added"] or changes["updated"]:
        lines.append("- 新增 ID（前 30）：" + "、".join(changes["added"][:30]))
        lines.append("- 更新 ID（前 30）：" + "、".join(changes["updated"][:30]))
    if kp.get("uncovered_chunks"):
        lines.append("- 未覆盖块 ID（前 30）：" + "、".join(kp["uncovered_chunks"][:30]))
    if code_audit:
        lines += ["", "## 代码解读审计（review/code-audit.md）", ""]
        if code_audit.get("error"):
            lines.append("- 审计未完成：%s" % code_audit["error"])
        else:
            dims = code_audit.get("dimensions") or {}
            dim_cn = {"function": "功能", "architecture": "架构", "code": "代码",
                      "syntax": "语法", "data": "库表", "api": "接口", "logic": "逻辑"}
            lines.append("- 工程类型：`%s`" % code_audit.get("project_type"))
            lines.append("- 七维覆盖：" + "、".join(
                "%s=%s" % (dim_cn[k], dims[k]["status"]) for k in dim_cn if k in dims))
            ss = code_audit.get("scores_summary") or {}
            lines.append("- 总分：%.1f（等级 %s）" % (ss.get("overall", 0), ss.get("grade", "-")))
            issues = (code_audit.get("overall") or {}).get("all_issues") or []
            lines.append("- 审计问题（%d）：%s" % (len(issues), "；".join(issues[:6]) if issues else "无"))
    lines += ["", "## 待处理明细", ""]
    for p in pending:
        raw = p.get("card") or p.get("atom") or {}
        key = raw.get("point_id") if isinstance(raw, dict) else None
        lines.append("- %s — %s" % (key or p.get("ref") or p.get("point_id") or "缺少编号", p["reason"]))
    return "\n".join(lines) + "\n"


def notes(stage, cfg, sources, history, data, changes):
    # 按知识点保留章节元数据，补交包可以只给修复章节的 chunks。
    updated = set(changes["updated"])
    refs, rows, by_file = {}, [], defaultdict(list)
    for c in cfg["cards"]:
        key = c["point_id"]
        chunk = sources.get(c.get("chunk_id"), {})
        ref = history.get("locations", {}).get(key, {})
        if not ref or key in updated:
            ref = {"rel": chunk.get("rel") or "历史资料", "heading": chunk.get("heading", [])}
        refs[key] = ref
        item = dict(c, chunk_id=key, front=c.get("front") or c.get("text", ""),
                    back=c.get("back") or c.get("extra", ""))
        rows.append(item)
        by_file[ref["rel"]].append(item)
    for rel, cards in by_file.items():
        doc = plan_cards.doc_name(rel, by_file)
        plan_cards.write_cornell(stage / "notes/康奈尔" / (doc + ".md"), cards, refs, doc)
    meta = {m["rel"]: m.get("meta", {}) for m in data.get("files", [])}
    plan_cards.write_obsidian(stage, cfg["deck"], rows, refs, meta, cfg["generated_at"])
    return refs


def _run_code_audit(args, root, stage, cards):
    """代码解读交付（传 --code-root）自动跑七维审计，写 stage/review/code-audit.*。
    旧路径不传 --code-root 不受影响；--no-code-audit 可显式关闭。异常只记录不阻断交付。"""
    if not getattr(args, "code_root", None) or getattr(args, "no_code_audit", False):
        return None
    try:
        import code_audit
        return code_audit.audit(
            str(root), args.code_root,
            code_map_path=getattr(args, "code_map", None),
            cards_override=cards or [],
            notes_root=str(root),
            report_dir=str(stage / "review"))
    except Exception as exc:  # 审计是兜底检查，不能因自身异常丢掉交付
        return {"error": "%s: %s" % (type(exc).__name__, exc)}


def run(args, root, stage):
    chunks = Path(args.chunks) if args.chunks else root / "ingest/chunks.json"
    data = read(chunks)
    sources = quality.index_chunks(data)
    build_apkg.ensure_genanki()
    old, history = baseline(root, stage, args)
    cfg, report = merge(args, root, stage, old, chunks)
    approved, revisions, tasks, pending, changes = review(args, root, stage, old, history, cfg, report, sources)
    # 补交可只提供修改过的批次；未涉及的历史待处理项继续显示。
    prior = root / "review/pending.json"
    if prior.exists() and args.atoms:
        def pending_key(p):
            atom = p.get("atom")
            key = p.get("point_id") or (atom.get("point_id") if isinstance(atom, dict) else None)
            return key if isinstance(key, str) else None
        seen = {c.get("point_id") for c in cfg["cards"]} | {pending_key(p) for p in pending}
        pending.extend(p for p in read(prior) if pending_key(p) and pending_key(p) not in seen)
    delivered = unique(old.get("cards", []), "point_id") if args.action == "prepare" else approved
    inventory(root, stage, sources, delivered, pending, data)
    review_dir = stage / "review"
    write(review_dir / "tasks.json", tasks)
    (review_dir / "review-packet.json").write_text(
        json.dumps(build_review_packet(tasks), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    write(review_dir / "pending.json", pending)
    write(review_dir / "quality.json", report)
    write(review_dir / "changes.json", changes)
    kp = read(stage / "plan/knowledge-points.json")
    audit_cards = list(approved.values()) if args.action != "prepare" else list(cfg.get("cards") or [])
    code_audit = _run_code_audit(args, root, stage, audit_cards)
    (review_dir / "brief.md").write_text(
        review_brief_md(report, tasks, pending, changes, kp, code_audit=code_audit),
        encoding="utf-8")
    rows = ["# 待处理卡片", "", "共 %d 条。完整候选与来源见 pending.json。" % len(pending), ""]
    for p in pending:
        raw = p.get("card") or p.get("atom") or {}
        key = raw.get("point_id") if isinstance(raw, dict) else None
        rows.append("- %s — %s" % (key or p.get("ref") or p.get("point_id") or "缺少编号", p["reason"]))
    (review_dir / "待处理.md").write_text("\n".join(rows), encoding="utf-8")
    files = [(p, root / p.relative_to(stage)) for p in review_dir.iterdir()]
    files.append((stage / "plan/knowledge-points.json", root / "plan/knowledge-points.json"))
    result = {"published": False, "history": len(old.get("cards", [])), "pending": len(pending),
              "semantic_tasks": len(tasks), "review": str(root / "review"),
              "brief": str(root / "review/brief.md"),
              "review_packet": str(root / "review/review-packet.json")}
    if code_audit:
        result["code_audit"] = str(root / "review/code-audit.json") if "error" not in code_audit \
            else "error: " + str(code_audit["error"])
    update = changes["added"] or changes["updated"] or (args.style and args.style != old.get("style"))
    if args.action == "prepare" or not approved or not cfg["cards"] or not (update or (old and not history)):
        publish(files)
        return result
    gen = stage / "gen"
    cfg["cards"] = list(approved.values())
    unique(cfg["cards"], "guid")
    unique(cfg["cards"], "kid")
    counts = Counter(c.get("deck") or cfg["deck"] for c in cfg["cards"])
    decks = {d["name"]: d for d in old.get("decks", [])}
    decks.update({d["name"]: d for d in cfg.get("decks", []) if d["name"] in counts})
    cfg["decks"] = list(decks.values())
    restore_assets(cfg["cards"], root / "gen", gen)
    write(gen / "cards.json", cfg)
    meta = read(gen / "deck.json")
    meta.update(subdecks=cfg["decks"], cards_by_deck=dict(counts))
    write(gen / "deck.json", meta)
    out = stage / "delivery"
    out.mkdir()
    package = out / "cards.apkg"
    build_apkg.build(str(gen / "cards.json"), str(package), str(out / "cards.tsv"))
    validate_package(package, cfg, stage / "verify")
    with redirect_stdout(io.StringIO()):
        build_preview.main(["--cards", str(gen / "cards.json"), "--out", str(out / "卡片总表")])
    locations = notes(stage, cfg, sources, history, data, changes)
    files.extend((p, root / p.relative_to(stage)) for folder in ("notes", "obsidian")
                 for p in (stage / folder).rglob("*.md"))
    ledger = {"locations": locations, "generation": history.get("generation", 0) + 1, "identities": {k: c["guid"] for k, c in approved.items()},
              "revisions": revisions, "cards_hash": checksum(gen / "cards.json"), "package_hash": checksum(package),
              "previous_package_hash": history.get("package_hash")}
    write(gen / "identity.json", ledger)
    write(gen / "history" / ("%06d.json" % ledger["generation"]), dict(ledger, changes=changes))
    files.extend((p, root / p.relative_to(stage)) for p in (gen / "history").iterdir())
    write(out / "changes.json", changes)
    ai = report.get("ai_images") or {}
    lai = report.get("local_ai_images") or {}
    porig = report.get("image_origins") or {}
    (out / "交付说明.md").write_text(
        "# %s\n\n第 %d 次累计交付，共 %d 张。新增 %d 张，更新 %d 张，保留 %d 张。\n\n"
        "本次待处理 %d 条，详情见 ../review/待处理.md。请只导入 cards.apkg，TSV 仅供查阅。\n\n"
        "本专题配图：AI %d/%d 张（公网 AI，仅专题总结图可用），本机离线模型 %d 张（ai_local，0 公网积分），"
        "排字合成 %d 张（poster，专题总结图，0 积分），其余为原文图/本地非 AI 绘制（0 AI 积分）。\n"
        "页面图：page_live 实拍 %d 张，page_mock 静态复刻 %d 张（静态复刻按源码绘制，非真机/非运行截图）。\n" %
        (cfg["deck"], ledger["generation"], len(approved), len(changes["added"]), len(changes["updated"]),
         len(changes["retained"]), len(pending),
         ai.get("total", 0), ai.get("max_per_topic", 1), lai.get("total", 0),
         (report.get("typeset_images") or {}).get("total", 0),
         porig.get("page_live", 0), porig.get("page_mock", 0)), encoding="utf-8")
    assets = {gen / path for c in cfg["cards"] for path in c.get("media_snapshot", {}).values()}
    for p in [*assets, gen / "cards.json", gen / "deck.json", *out.iterdir(), gen / "identity.json"]:
        files.append((p, root / p.relative_to(stage)))
    publish(files)
    result.update(published=True, cards=len(approved), package=str(root / "delivery/cards.apkg"), changes=changes)
    return result


DEFAULT_COPY_CANDIDATES = (
    "~/.codex/skills/anki-card-generator",
    "~/Library/Application Support/DoubaoWork/Default/.doubaowork/agent_mode/workspace/.user_skills/anki-card-generator",
    "~/.claude/skills/anki-card-generator",
    "~/.agents/skills/anki-card-generator",
)


def discover_runtime_copy():
    """按候选顺序自动发现运行副本，返回真实（解软链）路径；找不到返回 None。"""
    home = Path.home()
    for cand in DEFAULT_COPY_CANDIDATES:
        p = Path(cand).expanduser()
        if (p / "VERSION").is_file():
            return p.resolve()
    # 兜底：本机已知实体目录通配（DoubaoWork workspace 内）
    for p in home.glob("Library/Application Support/DoubaoWork/*/.doubaowork/agent_mode/workspace/.user_skills/anki-card-generator"):
        if (p / "VERSION").is_file():
            return p.resolve()
    return None


def doctor(copy):
    root = Path(__file__).resolve().parents[1]
    discovered = False
    if copy is None:
        copy = discover_runtime_copy()
        discovered = True
        if copy is None:
            return {"same": False, "source": str(root), "copy": None, "differences": [],
                    "config_same": True, "config_overrides": [],
                    "discovered": False,
                    "error": "未找到运行副本；请用 --copy 显式指定（候选: %s）" % ", ".join(DEFAULT_COPY_CANDIDATES)}
    other = Path(copy).expanduser().resolve()
    def manifest(base):
        paths = [base / name for name in ("SKILL.md", "config.json", "VERSION")]
        for name in ("scripts", "styles", "templates", "references"):
            paths.extend(p for p in (base / name).rglob("*") if p.is_file() and not p.name.startswith(".")
                         and "__pycache__" not in p.parts)
        return {str(p.relative_to(base)): checksum(p) for p in paths if p.is_file()}
    left, right = manifest(root), manifest(other)
    # config.json 是用户本地样式/配置覆盖，差异单列 config_overrides，不影响代码一致性 same
    cfg_same = left.get("config.json") == right.get("config.json")
    diff = sorted(k for k in left.keys() | right.keys()
                  if k != "config.json" and left.get(k) != right.get(k))
    return {"same": not diff, "source": str(root), "copy": str(other), "differences": diff,
            "config_same": cfg_same, "config_overrides": ([] if cfg_same else ["config.json"]),
            "discovered": discovered}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "prepare", "publish", "doctor"))
    parser.add_argument("--in", dest="inputs", action="append")
    parser.add_argument("--per-1k", default="3-6")
    parser.add_argument("--max-cards", type=int, default=0)
    parser.add_argument("--budget-chars", type=int, default=4000)
    parser.add_argument("--by-page", action="store_true")
    parser.add_argument("--copy", default=None,
                        help="运行副本目录（doctor 用；默认自动发现：软链入口→实体目录，取第一个含 VERSION 的候选）")
    parser.add_argument("--out", help="专题根目录")
    parser.add_argument("--atoms", nargs="+")
    for key in ("deck", "style", "category", "deck-category", "chunks", "decisions", "baseline-apkg", "claims", "quote-source",
                "code-root", "code-map", "web-media-root", "figure-map"):
        parser.add_argument("--" + key)
    for key in ("deck-id", "model-id", "cloze-model-id"):
        parser.add_argument("--" + key, type=int)
    parser.add_argument("--profile", choices=("tech", "book", "article"), default="tech")
    parser.add_argument("--subdeck", choices=("chapter", "none"), default="none")
    parser.add_argument("--require-all-images", dest="require_all_images", action="store_true",
                        help="仅当专题明确要求每张卡都有主题配图时开启：透传 check_cards 的逐卡必配检查；"
                             "默认按需配图，不强制每张卡有图")
    parser.add_argument("--allow-missing-image", dest="allow_missing_image", action="store_true",
                        help="旧命令兼容参数：默认已按需配图，此参数保留但无额外作用")
    parser.add_argument("--allow-no-topic-image", "--allow-no-self-image",
                        dest="allow_no_topic_image", action="store_true",
                        help="旧专题兼容：允许没有专题总结图（默认每个专题至少需要一条带专题总结图的笔记："
                             "排字合成 image_origin=poster（默认，0 积分）/ 本机离线模型 ai_local / 公网 AI / 自绘 self + "
                             "image_scope=topic）；--allow-no-self-image 为同义别名")
    parser.add_argument("--ai-policy", dest="ai_policy", choices=("topic-only", "off", "allow"), default=None,
                        help="透传 check_cards --ai-policy：默认取 config.json illustration.ai_policy（topic-only）")
    parser.add_argument("--allow-legacy-ai", dest="allow_legacy_ai", action="store_true",
                        help="旧专题兼容：把历史单卡 AI 图/超配额 AI 图从硬错误降为告警（新专题不要加）")
    parser.add_argument("--allow-local-ai-fallback", dest="allow_local_ai_fallback", action="store_true",
                        help="显式允许缺标准 manifest 证据的 self/ai 专题图（卡检默认按落盘 manifest 与静态策略判定，不实时探测本机服务）；"
                             "仅在用户明确要求非 AI 绘制时开启")
    parser.add_argument("--no-local-ai", dest="no_local_ai", action="store_true",
                        help="用户明确要求「不用本地 AI 生成图片」时加：透传 check_cards --no-local-ai，"
                             "任何 image_origin=ai_local 的卡都算硬问题；出图侧同步给 card_illustration 加同名参数")
    parser.add_argument("--allow-missing-page-shots", dest="allow_missing_page_shots", action="store_true",
                        help="旧专题兼容：存在 plan/pages.json 但缺页面图/缺报告/图没被引用时降为告警；"
                             "把静态复刻标成实拍等来源冒充仍拦")
    parser.add_argument("--page-analysis", dest="page_analysis", default=None,
                        help="页面解剖分析 plan/page-analysis.json（默认取 plan/pages.json 同目录）")
    parser.add_argument("--require-page-analysis", dest="require_page_analysis", action="store_true",
                        help="页面解剖分析门禁升为硬错误（缺分析/过期/未覆盖/字段不合法都拦）；默认告警")
    parser.add_argument("--allow-missing-page-analysis", dest="allow_missing_page_analysis", action="store_true",
                        help="兼容开关：即使 --require-page-analysis 也把页面解剖分析缺失降为告警")
    parser.add_argument("--no-code-audit", dest="no_code_audit", action="store_true",
                        help="传 --code-root 时默认在 prepare/publish 自动跑 code_audit（七维覆盖/证据/反幻觉），"
                             "此开关显式关闭")
    args = parser.parse_args(argv)
    if args.action == "doctor":
        report = doctor(args.copy)
        print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))
        return int(not report["same"])
    if not args.out:
        parser.error("需要 --out 专题根目录")
    root = Path(args.out).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    lock = root / ".delivery.lock"
    try:
        lock.mkdir()
    except FileExistsError:
        parser.error("已有交付任务，检查 " + str(lock))
    try:
        with tempfile.TemporaryDirectory(prefix="anki-delivery-") as tmp:
            report = plan(args, root) if args.action == "plan" else run(args, root, Path(tmp))
    finally:
        lock.rmdir()
    print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        # 命令行入口只输出一行可读错误，避免整段 traceback 进入 Agent 上下文
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False,
                         separators=(",", ":")), file=sys.stderr)
        raise SystemExit(1)
