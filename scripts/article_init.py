#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文章解读层骨架（A2.5）：解读稿 + 分节精读 + 事实/概念候选。

只填**事实线索**（元信息、小节名、字数、预估卡量、候选片段），判断一律留 `> 待确认`，
由解读人（Agent）读原文补全。已存在的文件默认保留，只补齐缺失文件；--force 才重写骨架
（使用说明.md 永不覆盖）——与 interpret_init.py 的语义一致。

用法：
  python3 scripts/article_init.py --chunks OUT/ingest/chunks.json --source OUT/source --out OUT
  python3 scripts/article_init.py --chunks OUT/ingest/chunks.json --source OUT/source --out OUT \
      --title "某文章" --heading-level 2 --force

产出：
  OUT/notes/解读-<标题>.md          一页解读稿（十块，见 templates/文章解读.md）
  OUT/notes/精读-<序号> <小节>.md    每小节一份（小节 > 8 时按字数聚合成 ≤ 8 份）
  OUT/plan/claims.candidates.json   事实候选（数字/统计/引用/外链），status 一律 unverified
  OUT/plan/concepts.candidates.json 概念候选（术语 + 出处 chunk）
  OUT/plan/claims.json              事实清单（空，Agent 填状态；卡片用 claim 引用 id）
  OUT/plan/concepts.json            概念表（空，Agent 填定义与差别）
  OUT/使用说明.md                   命令与口径（永不覆盖）
  OUT/figs/ OUT/plan/atoms/ OUT/gen/

事实口径：**不联网核实**。状态只有 unverified（原文声称·未核实）/ self_contradict（原文内部矛盾）/
suspect（存疑）/ ocr（OCR 待校对）四种，没有「已核实」。
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
TPL_DIR = os.path.join(os.path.dirname(HERE), "templates")

MAX_NOTES = 8

NUM_UNIT = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|％|倍|万|亿|千|元|美元|年|月|天|小时|分钟|秒|人|家|个|次|"
    r"GB|MB|TB|ms|s|km|米|公里|吨|台|款|项|条|篇|页|章|节|折)")
YEAR = re.compile(r"(?:19|20)\d{2}\s*年")
ATTRIB = re.compile(
    r"(?:据|根据)[^，。；\n]{0,20}?(?:数据|报告|研究|调查|统计|显示|称)"
    r"|(?:数据显示|研究表明|报告显示|调查发现|统计显示|有数据显示)")
QUOTE = re.compile(r"「[^」]{12,}」|“[^”]{12,}”")

TERM_BRACKET = re.compile(r"「[^」]{1,12}」|《[^》]{1,20}》|“[^”]{1,12}”")
TERM_EN = re.compile(r"\b[A-Z][A-Za-z0-9+.#\-]{1,}(?:\s+[A-Z][A-Za-z0-9+.#\-]+){0,3}\b")
TERM_DEF = re.compile(r"(?:所谓|所谓的)\s*([^\s，。；、]{2,12})"
                      r"|([^\s，。；、]{2,12})\s*(?:是指|指的是|定义为|称为)")

CLAIMS_SCHEMA = {
    "id": "C01 起的稳定 id；卡片用 claim 字段引用",
    "text": "事实条目（原文片段，≤120 字）",
    "chunk_id": "出处 chunk id",
    "status": "unverified 原文声称·未核实 / self_contradict 原文内部矛盾 / suspect 存疑 / ocr OCR 待校对"
              "（本流程不联网核实，没有「已核实」）",
    "note": "存疑或矛盾的具体理由",
    "addressed_in": "解读稿哪一节交代了它，如 notes/解读-x.md §事实清单摘要",
}
CONCEPTS_SCHEMA = {
    "term": "术语",
    "definition": "文中定义（转述，≤80 字）",
    "diff": "与常识或相邻概念的差别",
    "chunk_id": "出处 chunk id",
    "obsidian_page": "本次产出的概念页名（单篇内对齐用）",
}


def slug(name, limit=40):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", (name or "")).strip("._")[:limit] or "未命名"


def write_if_absent(path, content, force=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path) and not force:
        return "kept"
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return "written"


def load_template(name, fallback):
    p = os.path.join(TPL_DIR, name)
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return f.read()
    return fallback


def fill(tpl, mapping):
    out = tpl
    for k, v in mapping.items():
        out = out.replace("{%s}" % k, str(v))
    return out


def section_of(chunk, level):
    """按标题栈第 level 级取小节名；层级不够就退回最深一级，没有标题记「未分节」。"""
    heads = chunk.get("heading") or []
    if not heads:
        return "未分节"
    if len(heads) >= level:
        return heads[level - 1]
    return heads[-1]


def collect_sections(chunks, level):
    """按首次出现顺序聚合小节：{name: {chars, chunk_ids, est}}。"""
    secs = {}
    for c in chunks:
        name = section_of(c, level)
        s = secs.setdefault(name, {"chars": 0, "chunk_ids": [], "est": 0})
        s["chars"] += int(c.get("chars") or len(c.get("text") or ""))
        s["chunk_ids"].append(c["id"])
    for s in secs.values():
        s["est"] = max(1, round(s["chars"] / 1000.0 * 3.5))
    return secs


def group_sections(secs):
    """小节 > MAX_NOTES 时按累计字数聚合成 ≤ MAX_NOTES 组，避免一堆碎文件。"""
    names = list(secs)
    if len(names) <= MAX_NOTES:
        return [[n] for n in names]
    total = sum(secs[n]["chars"] for n in names) or 1
    target = total / float(MAX_NOTES)
    groups, cur, acc = [], [], 0
    for n in names:
        cur.append(n)
        acc += secs[n]["chars"]
        if acc >= target and len(groups) < MAX_NOTES - 1:
            groups.append(cur)
            cur, acc = [], 0
    if cur:
        groups.append(cur)
    return groups


def snippet(text, m, width=24, limit=120):
    s = max(0, m.start() - width)
    e = min(len(text), m.end() + width)
    return re.sub(r"\s+", " ", text[s:e]).strip()[:limit]


def claim_candidates(chunks, links):
    out, seen = [], set()

    def add(kind, text, chunk_id, note=""):
        key = (kind, re.sub(r"\s+", "", text))
        if key in seen:
            return
        seen.add(key)
        rec = {"cand_id": "CAND-%03d" % (len(out) + 1), "kind": kind,
               "text": text, "chunk_id": chunk_id, "status": "unverified"}
        if note:
            rec["note"] = note
        out.append(rec)

    for c in chunks:
        text = c.get("text") or ""
        for rx, kind in ((NUM_UNIT, "number"), (YEAR, "year"), (ATTRIB, "attribution"),
                         (QUOTE, "quote")):
            for m in rx.finditer(text):
                add(kind, snippet(text, m), c["id"])
    # 外链：按锚文本回查所在 chunk，找不到就留空 chunk_id 并注明，由解读人补
    for lk in links or []:
        anchor = (lk.get("text") or "").strip()
        cid = None
        if anchor:
            for c in chunks:
                if anchor and anchor in (c.get("text") or ""):
                    cid = c["id"]
                    break
        add("link", "%s（%s）" % (anchor or "(无锚文本)", lk.get("url")), cid,
            "" if cid else "锚文本未在正文定位，chunk_id 待补")
    return out


def concept_candidates(chunks):
    out = {}
    for c in chunks:
        text = c.get("text") or ""
        found = []
        for m in TERM_BRACKET.finditer(text):
            found.append(m.group(0).strip("「」《》“”"))
        for m in TERM_EN.finditer(text):
            found.append(m.group(0).strip())
        for m in TERM_DEF.finditer(text):
            found.append((m.group(1) or m.group(2) or "").strip())
        for t in found:
            t = t.strip()
            if not t or len(t) < 2:
                continue
            rec = out.setdefault(t, {"term": t, "count": 0, "chunk_ids": []})
            rec["count"] += 1
            if c["id"] not in rec["chunk_ids"]:
                rec["chunk_ids"].append(c["id"])
    return [{"term": v["term"], "count": v["count"], "chunk_ids": v["chunk_ids"][:3]}
            for v in sorted(out.values(), key=lambda x: (-x["count"], x["term"]))]


def usage_md(title, out):
    return """# %s · 文章解读与 Anki 出卡

## 这是什么
公众号/网页文章的解读层产物：一页解读稿 + 分节精读 + 事实清单 + 概念表，再走轨道 A 出卡。

## 口径
- 事实核查**不联网**：状态只有 unverified / self_contradict / suspect / ocr，没有「已核实」。
- 原文与图片只留本机，不整篇外发；每张卡最多 1 处直接引用、≤80 字。
- 卡片必须标 layer（source 原文 / read 我的转述 / mine 我的判断）与 kpoint（知识点类型）。

## 命令
```bash
SK=~/.agents/skills/anki-card-generator
OUT=%s
python3 $SK/scripts/fetch_web.py --url "<链接>" --out $OUT/source
python3 $SK/scripts/article_ocr.py --source $OUT/source          # 仅一图流/长图文章
python3 $SK/scripts/ingest_source.py --in $OUT/source --out $OUT/ingest
python3 $SK/scripts/plan_cards.py split --chunks $OUT/ingest/chunks.json --out $OUT/plan --topic "%s"
python3 $SK/scripts/article_init.py --chunks $OUT/ingest/chunks.json --source $OUT/source --out $OUT
# 写完 atoms 后：
python3 $SK/scripts/plan_cards.py merge --chunks $OUT/ingest/chunks.json \\
  --atoms $OUT/plan/atoms/part-*.json --out $OUT --deck "<父牌组>" --deck-id <id_alloc 分配>
python3 $SK/scripts/check_cards.py --cards $OUT/gen/cards.json --chunks $OUT/ingest/chunks.json \\
  --profile article --quote-source $OUT/source --claims $OUT/plan/claims.json \\
  --web-media-root $OUT/source/media
```
""" % (title, out, title)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chunks", required=True, help="ingest/chunks.json")
    ap.add_argument("--source", required=True, help="source 目录（读 fetch.json，可缺）")
    ap.add_argument("--out", required=True, help="任务目录")
    ap.add_argument("--title", default=None)
    ap.add_argument("--heading-level", dest="heading_level", type=int, default=2)
    ap.add_argument("--force", action="store_true", help="重写已存在的骨架（使用说明除外）")
    args = ap.parse_args()

    data = json.load(open(args.chunks, encoding="utf-8"))
    chunks = data.get("chunks") or []
    if not chunks:
        raise SystemExit("chunks.json 里没有块：%s" % args.chunks)
    files = [r for r in (data.get("files") or []) if r.get("status") == "ok"]
    meta = {}
    for r in files:
        meta.update(r.get("meta") or {})

    fetch_info = {}
    fp = os.path.join(args.source, "fetch.json")
    if os.path.isfile(fp):
        try:
            fetch_info = json.load(open(fp, encoding="utf-8"))
        except ValueError:
            fetch_info = {}

    title = (args.title or fetch_info.get("title") or meta.get("标题") or "").strip()
    if not title:
        doc_titles = [c["heading"][0] for c in chunks if len(c.get("heading") or []) == 1]
        title = doc_titles[0] if doc_titles else os.path.splitext(os.path.basename(chunks[0]["rel"]))[0]

    def g(key, default="未获取"):
        v = fetch_info.get(key) or meta.get(key) or ""
        return v if v else default

    secs = collect_sections(chunks, args.heading_level)
    groups = group_sections(secs)
    out = os.path.abspath(args.out)
    notes_dir = os.path.join(out, "notes")
    status = {}

    # ---- 全篇解读稿 ----
    index_rows = []
    for i, grp in enumerate(groups, 1):
        first = grp[0]
        label = first if len(grp) == 1 else "%s 等 %d 节" % (first, len(grp))
        fname = "精读-%02d %s.md" % (i, slug(label))
        index_rows.append("| %d | %s | %d | %d | `notes/%s` |" % (
            i, label, sum(secs[n]["chars"] for n in grp),
            sum(secs[n]["est"] for n in grp), fname))
    tpl = load_template("文章解读.md", "# {标题} · 解读\n\n> 待确认\n")
    note = fill(tpl, {
        "标题": title,
        "作者": g("作者") if not fetch_info.get("author") else fetch_info["author"],
        "公众号": fetch_info.get("account") or "未获取",
        "发布时间": fetch_info.get("publish_time") or "未获取",
        "抓取时间": fetch_info.get("fetched_at") or meta.get("导出时间") or "未获取",
        "原文地址": fetch_info.get("url") or meta.get("原文地址") or "未获取",
        "平台判定": fetch_info.get("original") or "未声明",
        "小节索引": "\n".join(index_rows) if index_rows else "| - | 未分节 | 0 | 0 | - |",
        "生成时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    status["解读-%s.md" % slug(title)] = write_if_absent(
        os.path.join(notes_dir, "解读-%s.md" % slug(title)), note, args.force)

    # ---- 分节精读 ----
    tpl_sec = load_template("文章精读.md", "# 精读：{小节}\n\n> 待确认\n")
    no_note = []
    for i, grp in enumerate(groups, 1):
        first = grp[0]
        label = first if len(grp) == 1 else "%s 等 %d 节" % (first, len(grp))
        fname = "精读-%02d %s.md" % (i, slug(label))
        body = fill(tpl_sec, {
            "小节": label,
            "标题": title,
            "字数": sum(secs[n]["chars"] for n in grp),
            "预估卡量": sum(secs[n]["est"] for n in grp),
            "chunk_ids": "、".join(x for n in grp for x in secs[n]["chunk_ids"][:6]),
        })
        st = write_if_absent(os.path.join(notes_dir, fname), body, args.force)
        status[fname] = st
        if st == "kept":
            no_note.append(label)

    # ---- 候选与空清单 ----
    plan_dir = os.path.join(out, "plan")
    os.makedirs(os.path.join(plan_dir, "atoms"), exist_ok=True)
    os.makedirs(os.path.join(out, "figs"), exist_ok=True)
    os.makedirs(os.path.join(out, "gen"), exist_ok=True)

    cands = claim_candidates(chunks, fetch_info.get("links"))
    status["claims.candidates.json"] = write_if_absent(
        os.path.join(plan_dir, "claims.candidates.json"),
        json.dumps({"note": "脚本候选，status 一律 unverified；由解读人裁剪进 claims.json 并补状态",
                    "candidates": cands}, ensure_ascii=False, indent=2), args.force)
    conc = concept_candidates(chunks)
    status["concepts.candidates.json"] = write_if_absent(
        os.path.join(plan_dir, "concepts.candidates.json"),
        json.dumps({"note": "脚本候选，只给术语与出处；定义与差别由解读人补",
                    "candidates": conc}, ensure_ascii=False, indent=2), args.force)
    status["claims.json"] = write_if_absent(
        os.path.join(plan_dir, "claims.json"),
        json.dumps({"schema": CLAIMS_SCHEMA, "claims": []}, ensure_ascii=False, indent=2),
        args.force)
    status["concepts.json"] = write_if_absent(
        os.path.join(plan_dir, "concepts.json"),
        json.dumps({"schema": CONCEPTS_SCHEMA, "concepts": []}, ensure_ascii=False, indent=2),
        args.force)

    write_if_absent(os.path.join(out, "使用说明.md"), usage_md(title, out), False)

    print(json.dumps({
        "out": out, "title": title, "sections": len(secs), "note_files": len(groups),
        "claims_candidates": len(cands), "concepts_candidates": len(conc),
        "kept_existing": no_note, "status": status,
        "meta_missing": [k for k in ("author", "publish_time") if not fetch_info.get(k)],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
