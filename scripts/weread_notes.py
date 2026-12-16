#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信读书笔记导出 → 可摄取的分章原文（轨道 C 默认入口 C0-A）。

为什么需要它：
  逐屏截图 + OCR 成本高、依赖 GUI；而微信读书自带的「笔记 / 划线 / 想法」导出
  已经是干净文本。先把导出整理成分章 Markdown，就能直接走 A1 ingest → 出卡。

用法：
  python3 weread_notes.py --in ~/Downloads/微信读书笔记.txt --book "本体驱动的AI大模型" --out ./微信读书-本体
  python3 weread_notes.py --in ./notes/ --book "书名" --out ./微信读书-书名 --quiet

产出（--out 即任务目录）：
  source/<书名>.md        分章原文：划线用引用块、想法标「我的批注」、保留页码
  source/<书名>.book.json 章 → 划线/想法数 → 预估卡量（供 weread_map.py 合并）
  source/_unparsed.txt    没认出来的行（原样保留，便于补格式样例）

格式容错：章节标题（第X章 / Chapter N / Part N / 序言前言等）、划线（>、•、-、1. 或长句）、
想法（想法/点评/批注/笔记：…）、页码（P56 / 第 56 页 / 位置 1234 / 独行数字）。
首批只保证这几种形态；遇到新格式把它补进 tests/weread/fixtures/ 后再放宽规则。
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime

CHAPTER_RE = re.compile(
    r"^\s*(?:第\s*[0-9０-９一二三四五六七八九十百千]+\s*[章部篇节回讲]"
    r"|chapter\s+\d+\b|part\s+[0-9一二三四五六七八九十]+\b"
    r"|序\s*言|前\s*言|引\s*言|导\s*言|结\s*语|后\s*记|附\s*录|致\s*谢)", re.I)

META_RE = re.compile(
    r"^\s*(?:作\s*者|译\s*者|出版社|出版时间|出版日期|ISBN|字\s*数|页\s*数|微信读书|"
    r"书\s*名|原\s*名|评分|推荐值)\s*[:：]", re.I)

THOUGHT_RE = re.compile(
    r"^\s*(?:我的?)?(?:想\s*法|点\s*评|评\s*论|笔\s*记|批\s*注|思\s*考|读书笔记|划线想法)\s*[:：]?\s*(.*)$")

PAGE_RE = re.compile(
    r"^\s*(?:[（(]?\s*(?:[Pp]\.?|第)?\s*(\d{1,5})\s*页?\s*[)）]?"
    r"|位\s*置\s*[:：]?\s*(\d{1,6}))\s*$")

BULLET_RE = re.compile(r"^\s*(?:[>》]\s*|[•·\-–—*]\s*|\d{1,3}[.、)）]\s*)(.+)$")
MD_HEAD_RE = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*$")


# 导出文件头里的元信息行（作者：… / 出版社：… / 字数：…）→ book.json 的 meta 键
META_MAP = {
    "作者": "author", "译者": "translator", "出版社": "publisher",
    "出版时间": "pubdate", "出版日期": "pubdate", "ISBN": "isbn", "字数": "words",
    "页数": "pages", "书名": "title", "原名": "orig_title", "评分": "rating",
    "推荐值": "rating",
}


def parse_meta(meta_lines):
    """把「作者：黄佳」「《书名》」这类元信息行解析成 {key: value}，解析不了就跳过。"""
    meta = {}
    for raw in meta_lines or []:
        s = raw.strip()
        m = re.match(r"^《([^》]{1,60})》$", s)
        if m:
            meta.setdefault("title", m.group(1).strip())
            continue
        m = re.match(r"^\s*([^:：]{1,10}?)\s*[:：]\s*(.+?)\s*$", s)
        if not m:
            continue
        key = META_MAP.get(re.sub(r"\s+", "", m.group(1)))
        if key and m.group(2) and key not in meta:
            meta[key] = m.group(2).strip()
    return meta


def norm_title(t):
    t = re.sub(r"^第\s*([0-9０-９一二三四五六七八九十百千]+)\s*([章部篇节回讲])", r"第\1\2 ", t.strip())
    return re.sub(r"\s+", " ", t).strip()


def looks_like_heading(s):
    """章节标题：短、无句读、以「第X章 / Chapter N / 序言」开头。
    句子里出现「Chapter 2 里作者提出…。」这类引用不能当标题。"""
    s = s.strip()
    if not s or len(s) > 40:
        return False
    if re.search(r"[，。！？；、]", s):
        return False
    return bool(CHAPTER_RE.match(s))


def is_heading(line, prev_blank, next_line=None):
    """标题判定：短行、不像句子、下一行为空或正文。"""
    s = line.strip()
    if not s or len(s) > 40:
        return False
    if CHAPTER_RE.match(s):
        return True
    if re.match(r"^\d{1,2}\s*[.、．]\s*\S", s) and not re.search(r"[。！？；]$", s) and len(s) <= 20:
        return True
    return False


def classify(lines):
    """把导出行流归类：meta / heading / quote / thought / page / blank。"""
    rows = []
    i = 0
    n = len(lines)
    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s:
            rows.append(("blank", ""))
            i += 1
            continue
        m = MD_HEAD_RE.match(s)
        if m:
            rows.append(("heading", m.group(2).strip()))
            i += 1
            continue
        if META_RE.match(s) or re.match(r"^《[^》]{1,60}》$", s):
            rows.append(("meta", s))
            i += 1
            continue
        mt = THOUGHT_RE.match(s)
        if mt:
            body = mt.group(1).strip()
            j = i + 1
            extra = []
            while j < n and lines[j].strip() and not PAGE_RE.match(lines[j]):
                if THOUGHT_RE.match(lines[j]) or looks_like_heading(lines[j]):
                    break
                extra.append(lines[j].strip())
                j += 1
            rows.append(("thought", " ".join([body] + extra).strip()))
            i = j
            continue
        mp = PAGE_RE.match(s)
        if mp:
            # 「位置 3456」是阅读进度偏移，不是页码；只用页码那一组
            rows.append(("page", mp.group(1) or None))
            i += 1
            continue
        if looks_like_heading(s):
            rows.append(("heading", s))
            i += 1
            continue
        mb = BULLET_RE.match(raw)
        if mb:
            rows.append(("quote", mb.group(1).strip()))
            i += 1
            continue
        # 无项目符号的长句视为划线（微信读书「复制笔记」常见形态）
        if len(s) >= 12 and not re.search(r"[:：]$", s):
            rows.append(("quote", s))
        else:
            rows.append(("other", s))
        i += 1
    return rows


def build(rows, book):
    chapters = []
    cur = None
    pending_quote = None
    last_page = None
    unparsed = []

    def start_chapter(title):
        nonlocal cur
        cur = {"idx": len(chapters) + 1, "title": norm_title(title) or ("第%d章" % (len(chapters) + 1)),
               "quotes": [], "thoughts": [], "pages": [], "lines": []}
        chapters.append(cur)

    def ensure_chapter():
        nonlocal cur
        if cur is None:
            start_chapter("全文")

    for kind, text in rows:
        if kind == "heading":
            start_chapter(text)
            pending_quote = None
            continue
        if kind in ("meta", "blank"):
            continue
        ensure_chapter()
        if kind == "quote":
            cur["quotes"].append({"text": text, "page": None})
            pending_quote = cur["quotes"][-1]
            last_page = None
            cur["lines"].append(["quote", text, None])
            continue
        if kind == "page":
            if text is None:
                continue  # 「位置 3456」是进度偏移，不是页码
            try:
                pg = int(text)
            except ValueError:
                pg = None
            if pending_quote is not None and pg:
                pending_quote["page"] = pg
                for ln in reversed(cur["lines"]):
                    if ln[0] == "quote" and ln[1] == pending_quote["text"] and ln[2] is None:
                        ln[2] = pg
                        break
                cur["pages"].append(pg)
                last_page = pg
            continue
        if kind == "thought":
            cur["thoughts"].append({"text": text, "page": last_page})
            cur["lines"].append(["thought", text, last_page])
            continue
        unparsed.append(text)

    return chapters, unparsed


def render_md(book, chapters, meta_lines, stats):
    out = ["---",
           "book: \"%s\"" % book,
           "source: 微信读书笔记导出",
           "created: %s" % datetime.now().strftime("%Y-%m-%d %H:%M"),
           "type: weread-source",
           "---", "",
           "# %s" % book, ""]
    if meta_lines:
        out += ["> " + m for m in meta_lines]
        out += [""]
    out += ["> 一句话主张：待解读时补（全书主张，不超过 40 字）", ""]
    for ch in chapters:
        out.append("## %02d %s" % (ch["idx"], ch["title"]))
        out.append("")
        if ch["pages"]:
            out.append("*页码范围：p.%d–%d*" % (min(ch["pages"]), max(ch["pages"])))
            out.append("")
        # 保持划线/想法的原始交错顺序
        for kind, text, page in ch["lines"]:
            if kind == "quote":
                out.append("> %s" % text)
                out.append(">")
                out.append("> %s" % ("（p.%d）" % page if page else "（页码待补）"))
                out.append("")
            else:
                out.append("> **我的批注**：%s" % text)
                out.append("")
    out += ["---", "",
            "<!-- 统计：%d 章 / %d 划线 / %d 想法 / 预估 %d 张卡 -->" % (
                len(chapters), stats["quotes"], stats["thoughts"], stats["est_cards"]), ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="src", required=True, help="导出文件或目录（txt/md）")
    ap.add_argument("--book", required=True, help="书名（用于文件名与卡片来源）")
    ap.add_argument("--out", required=True, help="任务目录（会创建 source/）")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    src = os.path.expanduser(args.src)
    files = []
    if os.path.isdir(src):
        for name in sorted(os.listdir(src)):
            if name.lower().endswith((".txt", ".md", ".markdown")):
                files.append(os.path.join(src, name))
    elif os.path.isfile(src):
        files.append(src)
    if not files:
        raise SystemExit("没有找到可读取的 txt/md：%s" % src)

    lines, meta_lines = [], []
    for f in files:
        text = None
        for enc in ("utf-8", "utf-8-sig", "gb18030"):
            try:
                text = open(f, encoding=enc).read()
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise SystemExit("编码无法识别（试过 utf-8 / gb18030）：%s" % f)
        for ln in text.splitlines():
            m = META_RE.match(ln.strip())
            if m:
                meta_lines.append(ln.strip())
            lines.append(ln)

    rows = classify(lines)
    chapters, unparsed = build(rows, args.book)

    quotes = sum(len(c["quotes"]) for c in chapters)
    thoughts = sum(len(c["thoughts"]) for c in chapters)
    for c in chapters:
        c["est_cards"] = max(2, round(len(c["quotes"]) + 1.5 * len(c["thoughts"])))
    est = sum(c["est_cards"] for c in chapters)
    stats = {"quotes": quotes, "thoughts": thoughts, "est_cards": est}

    out_dir = os.path.join(args.out, "source")
    os.makedirs(out_dir, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", args.book)[:60]
    md_path = os.path.join(out_dir, safe + ".md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_md(args.book, chapters, meta_lines, stats))

    if unparsed:
        with open(os.path.join(out_dir, "_unparsed.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(unparsed))

    meta = parse_meta(meta_lines)
    meta.setdefault("title", args.book)
    book_json = {
        "book": args.book,
        "meta": meta,
        "source_md": os.path.relpath(md_path, args.out),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "chapters": [{"idx": c["idx"], "title": c["title"],
                      "quotes": len(c["quotes"]), "thoughts": len(c["thoughts"]),
                      "chars": sum(len(q["text"]) for q in c["quotes"]) + sum(len(t["text"]) for t in c["thoughts"]),
                      "pages": [min(c["pages"]), max(c["pages"])] if c["pages"] else [],
                      "est_cards": c["est_cards"]} for c in chapters],
        "totals": {"chapters": len(chapters), **stats},
        "warnings": (["未识别到章节标题，全部归入「全文」；请在导出里保留「第X章」行"]
                     if len(chapters) == 1 and chapters[0]["title"] == "全文" else []),
    }
    with open(os.path.join(out_dir, safe + ".book.json"), "w", encoding="utf-8") as f:
        json.dump(book_json, f, ensure_ascii=False, indent=2)

    if not args.quiet:
        print(json.dumps({
            "ok": True, "book": args.book, "md": md_path,
            "chapters": len(chapters), "quotes": quotes, "thoughts": thoughts,
            "est_cards": est, "unparsed": len(unparsed),
            "next": "把 source/ 交给 ingest_source.py（A1），或先跑 weread_map.py 看章节地图",
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
