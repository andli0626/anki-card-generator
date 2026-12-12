#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""weread_map.py —— 微信读书解读的章节地图（C1）

解决两件事：
  1. 读之前先知道「全书几章、每章多少笔记/字数、大概出多少张卡」，不再盲截；
  2. 页码会随字号/窗口漂移（同书两次会话可能整体偏移），所以**主键是「章名」，
     页码只作辅助**；合并旧地图时按章名对齐，页码变了只告警、不覆盖。

用法：
  # 从微信读书笔记导出（weread_notes.py 的产物）建图
  python3 weread_map.py --notes source/书名.book.json --out ./微信读书-书名

  # 从已有正文/OCR 的 chunks.json 建图（复用 plan_cards 的目录检测与卡量估算）
  python3 weread_map.py --chunks ingest/chunks.json --book "书名" --out ./微信读书-书名

  # 增量合并：第二次读同一本书时保留已有状态
  python3 weread_map.py --notes ... --merge ./微信读书-书名/book-map.json

产出：
  book-map.json  章 → 页范围 / 屏数 / 预估卡量 / 状态
  book-map.md    人读表格
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

STATES = ["待取原文", "已有笔记", "已有正文", "已解读", "已出卡"]


def norm_key(title):
    t = re.sub(r"\s+", "", title or "")
    t = re.sub(r"[，。！？；：、,.!?;:（）()【】\[\]《》\"'“”‘’]", "", t)
    return t.lower()


def screens_of(pages):
    if not pages or len(pages) < 2:
        return None
    return (pages[1] - pages[0]) // 2 + 1


def from_notes(path):
    data = json.load(open(path, encoding="utf-8"))
    chapters = []
    for c in data.get("chapters") or []:
        pages = c.get("pages") or []
        chapters.append({
            "idx": c.get("idx"),
            "title": c.get("title") or "",
            "pages": pages,
            "screens": screens_of(pages),
            "quotes": c.get("quotes", 0),
            "thoughts": c.get("thoughts", 0),
            "chars": c.get("chars", 0),
            "est_cards": c.get("est_cards", 0),
            "status": "已有笔记",
            "note": "",
        })
    return data.get("book") or "", chapters


def from_chunks(path, min_chars=500):
    import plan_cards
    data = json.load(open(path, encoding="utf-8"))
    chunks = data.get("chunks") or []
    if not chunks:
        raise SystemExit("chunks.json 为空")
    report = plan_cards.analyze_chapters(chunks, min_chars=min_chars)
    chapters = []
    import re as _re
    for c in report["chapters"]:
        title = c["title"]
        # 文档级标题（「《书名》第 2–5 章 原文整理」）不是章节，跳过；否则会被
        # 当成一章，还从「2–5」里解析出 p.2–5 这种假页码。
        if _re.search(r"(原文整理|合集|全书)$", title) or title.startswith("《"):
            continue
        # 从标题里的「（p.12–22）」补页码。旧正则没要求括号，标题里的
        # 「第 2–5 章」会被误读成页码，所以这里必须带括号才认。
        pages = []
        m = _re.search(r"[（(]\s*p?\.?\s*(\d{1,4})\s*[–\-~至]\s*(\d{1,4})", title)
        if m:
            pages = [int(m.group(1)), int(m.group(2))]
        chars = int(c.get("chars", 0) or 0)
        est = int(c.get("est_cards") or 0)
        if not est and chars:
            est = max(1, round(chars / 120.0))
        chapters.append({
            "idx": c["idx"], "title": title, "pages": pages,
            "screens": screens_of(pages), "quotes": 0, "thoughts": 0,
            "chars": chars, "est_cards": est,
            "status": "已有正文", "note": "" if c.get("substantive") else "篇幅偏短",
        })
    # 多文件素材（按章拆开的书稿）会先出后几章；按页码重新排序，
    # 没页码的排在最后并按原顺序。
    chapters.sort(key=lambda x: (x["pages"][0] if x["pages"] else 10 ** 6, x["idx"]))
    for i, ch in enumerate(chapters, 1):
        ch["idx"] = i
    return "", chapters


def merge(existing_path, new_chapters):
    old = json.load(open(existing_path, encoding="utf-8"))
    old_map = {norm_key(c.get("title")): c for c in old.get("chapters") or []}
    warnings = []
    merged = []
    for c in new_chapters:
        prev = old_map.get(norm_key(c["title"]))
        if prev:
            if prev.get("pages") and c.get("pages") and prev["pages"] != c["pages"]:
                warnings.append("「%s」页码变化 %s → %s（字号/窗口变了，保留旧页码，按章名对齐）"
                                % (c["title"], prev["pages"], c["pages"]))
                c["pages"] = prev["pages"]
                c["screens"] = prev.get("screens") or c.get("screens")
            c["status"] = prev.get("status") or c["status"]
            c["note"] = prev.get("note") or c.get("note", "")
            if prev.get("est_cards"):
                c["est_cards"] = max(int(prev["est_cards"]), int(c.get("est_cards") or 0))
        else:
            warnings.append("新增章节「%s」（旧地图里没有）" % c["title"])
        merged.append(c)
    for key, prev in old_map.items():
        if not any(norm_key(c["title"]) == key for c in merged):
            warnings.append("旧地图章节「%s」未出现在本次素材里，已保留" % prev.get("title"))
            merged.append(prev)
    return merged, warnings


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--notes", help="weread_notes.py 产出的 .book.json")
    ap.add_argument("--chunks", help="ingest/chunks.json")
    ap.add_argument("--book", default="", help="书名（--chunks 模式必填）")
    ap.add_argument("--out", required=True, help="任务目录")
    ap.add_argument("--merge", help="已有 book-map.json，按章名增量合并")
    ap.add_argument("--min-chars", dest="min_chars", type=int, default=500)
    ap.add_argument("--set-status", dest="set_status", default="",
                    help="更新状态，如 3=已出卡,4=已解读")
    args = ap.parse_args()

    if args.notes:
        book, chapters = from_notes(args.notes)
    elif args.chunks:
        book, chapters = from_chunks(args.chunks, args.min_chars)
    else:
        ap.error("需要 --notes 或 --chunks")
    book = args.book or book or "未命名书籍"

    warnings = []
    if args.merge and os.path.isfile(args.merge):
        chapters, warnings = merge(args.merge, chapters)

    if args.set_status:
        for part in args.set_status.split(","):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            try:
                idx = int(k.strip())
            except ValueError:
                continue
            for c in chapters:
                if c.get("idx") == idx:
                    c["status"] = v.strip()

    chapters.sort(key=lambda c: (c.get("idx") or 0))
    totals = {
        "chapters": len(chapters),
        "est_cards": sum(int(c.get("est_cards") or 0) for c in chapters),
        "quotes": sum(int(c.get("quotes") or 0) for c in chapters),
        "thoughts": sum(int(c.get("thoughts") or 0) for c in chapters),
        "screens": sum(int(c.get("screens") or 0) for c in chapters),
    }

    os.makedirs(args.out, exist_ok=True)
    out_json = os.path.join(args.out, "book-map.json")
    payload = {"book": book, "generated_at": datetime.now().isoformat(timespec="seconds"),
               "keys": "按章名对齐；页码只作辅助（会随字号/窗口漂移）",
               "chapters": chapters, "totals": totals, "warnings": warnings}
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    lines = ["# %s · 章节地图" % book, "",
             "| # | 章节 | 页码 | 屏数 | 笔记 | 想法 | 字数 | 预估卡 | 状态 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for c in chapters:
        pages = ("%d–%d" % (c["pages"][0], c["pages"][1])) if c.get("pages") else "—"
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            c.get("idx"), c.get("title"), pages, c.get("screens") or "—",
            c.get("quotes") or 0, c.get("thoughts") or 0, c.get("chars") or 0,
            c.get("est_cards") or 0, c.get("status")))
    lines += ["", "**合计**：%d 章 / 预估 %d 张卡 / %d 屏 / %d 条划线" % (
        totals["chapters"], totals["est_cards"], totals["screens"], totals["quotes"])]
    if warnings:
        lines += ["", "## 合并告警"] + ["- " + w for w in warnings]
    with open(os.path.join(args.out, "book-map.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(json.dumps({"ok": True, "book": book, "json": out_json,
                      "md": os.path.join(args.out, "book-map.md"),
                      "chapters": len(chapters), "est_cards": totals["est_cards"],
                      "warnings": warnings}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
