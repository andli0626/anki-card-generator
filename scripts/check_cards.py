#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""出卡质量闸门：结构、原子性、可答性、空话、去重、追溯、信条、题型、信息条、覆盖。

用法：
  python3 check_cards.py --cards OUT/gen/cards.json [--chunks OUT/ingest/chunks.json]

输出 JSON，有问题退出码 1（0 错才允许批量出包）。
"""

import argparse
import html
import json
import os
import re
import sys
from difflib import SequenceMatcher

TYPES = {"qa", "cloze", "judge", "mcq", "code", "img"}
EMPTY_WORDS = ["整体良好", "注意规范", "很重要", "详见原文", "如上所述", "众所周知", "总而言之"]
NUM = re.compile(r"\d+(?:\.\d+)?")
IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_.\-]{2,}")
STOP_IDENT = {"the", "and", "for", "with", "this", "that", "www", "http", "https", "html", "css", "json"}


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


def cn_num_norm(text):
    """中文数字归一，避免「十四周岁」被当成找不到的 14。"""
    s = text or ""
    for cn, ar in CN_NUM.items():
        s = s.replace(cn, ar)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", required=True)
    ap.add_argument("--chunks", default=None, help="给了就做 grounding 与覆盖检查")
    ap.add_argument("--max-front", type=int, default=70)
    ap.add_argument("--dup-threshold", type=float, default=0.86)
    args = ap.parse_args()

    cfg = json.load(open(args.cards, encoding="utf-8"))
    cards = cfg.get("cards") or []
    problems, warnings = [], []

    def bad(code, kid, msg):
        problems.append({"code": code, "card": kid, "msg": msg})

    def warn(code, kid, msg):
        warnings.append({"code": code, "card": kid, "msg": msg})

    if not cfg.get("deck"):
        bad("no_deck", "-", "cards.json 缺少 deck")
    qa = cfg.get("model") or {}
    if len(qa.get("fields") or ["正面", "背面"]) != 2:
        bad("model_fields", "-", "问答模型必须两字段（正面/背面）")

    chunks = {}
    if args.chunks:
        data = json.load(open(args.chunks, encoding="utf-8"))
        chunks = {c["id"]: c for c in data["chunks"]}

    seen = []
    types = {}
    missing_stamp = 0
    for i, c in enumerate(cards, 1):
        kid = c.get("kid") or "K-%04d" % i
        typ = c.get("type") or "qa"
        types[typ] = types.get(typ, 0) + 1
        if typ not in TYPES:
            bad("type_invalid", kid, "type=%s 不在允许集合" % typ)
        if not c.get("category"):
            bad("no_category", kid, "缺 category（分类）")
        if not c.get("source"):
            bad("no_source", kid, "缺 source（来源）")
        if not re.search(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}", str(c.get("source")) + str(c.get("generated_at"))):
            missing_stamp += 1

        img = c.get("image")
        if img:
            base = os.path.dirname(os.path.abspath(args.cards))
            img_path = img if os.path.isabs(img) else os.path.join(base, img)
            if not os.path.isfile(img_path):
                bad("image_missing", kid, "配图找不到：%s" % img)
            if not c.get("image_caption"):
                warn("image_no_caption", kid, "配图卡建议写 image_caption（图注）")

        if typ == "cloze":
            text = c.get("text") or ""
            if text.count("{{c") != 1:
                bad("cloze_count", kid, "填空一句必须恰好 1 个挖空，实际 %d 个" % text.count("{{c"))
            if "{{c" not in text:
                bad("cloze_empty", kid, "填空卡没有 {{c1::}} 挖空")
            front_text, back_text = plain(text.replace("{{c1::", "").replace("}}", "")), plain(c.get("extra"))
        else:
            front_text, back_text = plain(c.get("front")), plain(c.get("back"))
            if not front_text.strip():
                bad("empty_front", kid, "正面为空")
            if not back_text.strip():
                bad("empty_back", kid, "背面为空")
            q_marks = front_text.count("？") + front_text.count("?")
            if typ in ("qa", "code") and q_marks != 1:
                bad("not_single_question", kid, "问答应恰好 1 个问号，实际 %d 个" % q_marks)
            if typ == "qa" and len(front_text) > args.max_front:
                bad("front_too_long", kid, "正面 %d 字，超 %d" % (len(front_text), args.max_front))
            if typ == "judge":
                if "答案" not in back_text or not re.search(r"(正确|错误|对|错)", back_text):
                    bad("judge_no_answer", kid, "判断题背面必须写「答案：正确/错误」")
            if typ == "mcq":
                letters = len(re.findall(r"(?m)^\s*[A-DＡ-Ｄ][.、．:：]", front_text))
                if letters < 4:
                    bad("mcq_options", kid, "选择题需 4 个 A/B/C/D 选项，实际 %d" % letters)
                if "答案" not in back_text:
                    bad("mcq_no_answer", kid, "选择题背面必须写「答案：X」")

        if typ in ("qa", "judge", "mcq"):
            n = bullets(c.get("back"))
            if n < 2 or n > 6:
                bad("bullet_count", kid, "背面要点 %d 条，要求 2–4 条（上限 6）" % n)
            if len(back_text) > 420:
                bad("back_too_long", kid, "背面 %d 字，超 420" % len(back_text))

        joined = plain(c.get("back")) + plain(c.get("extra"))
        for w in EMPTY_WORDS:
            if w in joined:
                bad("empty_words", kid, "出现空话「%s」" % w)

        key = norm(c.get("front") or c.get("text"))
        for pk, p in seen:
            if SequenceMatcher(None, pk, key).ratio() >= args.dup_threshold:
                bad("duplicate", kid, "与 %s 近重复（相似度 ≥%.2f）" % (p, args.dup_threshold))
                break
        seen.append((key, kid))

        if chunks and typ != "cloze":
            cid = c.get("chunk_id")
            cids = [x for x in (c.get("chunks") or []) if x in chunks] or ([cid] if cid in chunks else [])
            if cids:
                src = "\n".join(chunks[x]["text"] for x in cids)
                src_n, back_n = cn_num_norm(src), cn_num_norm(back_text)
                missing = [n for n in NUM.findall(back_n) if n not in src_n]
                if missing:
                    warn("ungrounded_number", kid, "数字 %s 在原文找不到" % ", ".join(missing[:5]))
                idents = [w for w in IDENT.findall(back_text) if w.lower() not in STOP_IDENT]
                miss2 = [w for w in idents if w not in src]
                if len(miss2) >= 2:
                    warn("ungrounded_term", kid, "术语 %s 在原文找不到" % ", ".join(miss2[:5]))
            elif cid:
                bad("unknown_chunk", kid, "chunk_id %s 不在 chunks.json" % cid)

    coverage = None
    if chunks:
        covered = {c.get("chunk_id") for c in cards if c.get("chunk_id")}
        uncovered = [cid for cid in chunks if cid not in covered]
        coverage = {"chunks": len(chunks), "covered": len(covered),
                    "rate": round(len(covered) / max(1, len(chunks)), 3),
                    "uncovered_sample": uncovered[:12]}
        if len(uncovered) / max(1, len(chunks)) > 0.3:
            warn("low_coverage", "-", "未出卡块占比 %.0f%%，可能漏章" % (
                100 * len(uncovered) / max(1, len(chunks))))

    total = len(cards)
    result = {"cards": total, "types": types,
              "type_pct": {k: round(v / max(1, total) * 100, 1) for k, v in types.items()},
              "problems": problems, "warnings": warnings, "coverage": coverage,
              "ok": not problems}
    img_cards = sum(1 for c in cards if c.get("image"))
    if cards and img_cards > max(1, int(len(cards) * 0.3)):
        warn("image_too_many", "%d/%d" % (img_cards, len(cards)),
             "配图卡超过 30%，除非原文以图为主，否则按需再砍")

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

    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if not problems else 1)


if __name__ == "__main__":
    main()
