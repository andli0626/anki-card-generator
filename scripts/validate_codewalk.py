#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多牌组 / 多类型 .apkg 硬校验。

检查：
  1. 不含 Default 牌组；所有牌组名带同一前缀（可选 --prefix）
  2. 笔记类型字段必须是 Category/Front/Back/Source/Chapter 或 Category/Text/Extra/Source/Chapter；
     旧版 4 字段包只告警不报错
  3. 每条笔记字段数与类型一致；Category 非空；Source 含「笔记生成：」
  4. cloze 卡 Text 含 {{c1::
  5. 无 </li></b>、<b>…</li>、</b></code> 断裂标签
  6. <img src> 引用的文件都在 media 映射里；media 映射里的文件都在 zip 里

用法：
  python3 validate_codewalk.py deck.apkg
  python3 validate_codewalk.py deck.apkg --prefix "鸿蒙开发·代码精讲"
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import zipfile

NEW_QA = ["Category", "Front", "Back", "Source", "Chapter"]
NEW_CZ = ["Category", "Text", "Extra", "Source", "Chapter"]
LEGACY = (["Front", "Back", "Source", "Chapter"], ["Text", "Extra", "Source", "Chapter"])
OK_FIELDS = (NEW_QA, NEW_CZ) + LEGACY


def check(path, prefix=None):
    errs, warns = [], []
    tmp = tempfile.mkdtemp()
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            media = json.loads(z.read("media")) if "media" in names else {}
            z.extractall(tmp)
        conn = sqlite3.connect(os.path.join(tmp, "collection.anki2"))
        conn.create_collation("unicase", lambda a, b: (a.casefold() > b.casefold()) - (a.casefold() < b.casefold()))
        decks = json.loads(conn.execute("select decks from col").fetchone()[0])
        models = json.loads(conn.execute("select models from col").fetchone()[0])
        rows = conn.execute("select mid, flds from notes").fetchall()
        cards = conn.execute("select count(*) from cards").fetchone()[0]
        conn.close()
    except Exception as e:
        return {"apkg": path, "ok": False, "errors": ["无法解析：" + str(e)]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    deck_names = [d["name"] for d in decks.values()]
    if "Default" in deck_names:
        errs.append("包内含 Default 牌组")
    if prefix and any(not (n == prefix or n.startswith(prefix + "::")) for n in deck_names):
        errs.append("牌组前缀不符：" + "、".join(deck_names))
    if len(deck_names) < 2:
        warns.append("只有 %d 个牌组，确认是否需要分子牌组" % len(deck_names))

    field_sets = {str(mid): [f["name"] for f in m["flds"]] for mid, m in models.items()}
    for mid, flds in field_sets.items():
        if flds in LEGACY:
            warns.append("旧版 4 字段模型（无 Category）：%s %s" % (mid, flds))
        elif flds not in (NEW_QA, NEW_CZ):
            errs.append("字段结构异常：%s %s" % (mid, flds))

    bad_fields = bad_time = bad_tag = bad_cloze = bad_cat = bad_chapter = 0
    for mid, raw in rows:
        parts = raw.split("\x1f")
        names_ = field_sets.get(str(mid), [])
        if len(parts) != len(names_):
            bad_fields += 1
            continue
        data = dict(zip(names_, parts))
        if "Category" in data and not data["Category"].strip():
            bad_cat += 1
        if "Chapter" in data and not data["Chapter"].strip():
            bad_chapter += 1
        if not re.search(r"笔记生成：\d{4}-\d{2}-\d{2} \d{2}:\d{2}", data.get("Source", "")):
            bad_time += 1
        for v in data.values():
            if re.search(r"</(li|b)></b>|<b>[^<]*</li>|</b></code>", v):
                bad_tag += 1
                break
        if models[str(mid)]["type"] == 1 and "{{c" not in data.get("Text", ""):
            bad_cloze += 1

    if bad_fields:
        errs.append("字段数不符 %d 条" % bad_fields)
    if bad_cat:
        errs.append("Category 为空 %d 条" % bad_cat)
    if bad_chapter:
        errs.append("Chapter 为空 %d 条" % bad_chapter)
    if bad_time:
        errs.append("Source 缺完整生成时间（YYYY-MM-DD HH:MM）%d 条" % bad_time)
    if bad_tag:
        errs.append("标签断裂 %d 条" % bad_tag)
    if bad_cloze:
        errs.append("cloze 缺 {{c  %d 条" % bad_cloze)

    used = set()
    for _, raw in rows:
        used |= set(re.findall(r'<img src="([^"]+)"', raw))
    media_names = set(media.values())
    if used - media_names:
        errs.append("引用了未入包图片：" + "、".join(sorted(used - media_names))[:120])
    if media_names - used:
        warns.append("包内有未引用媒体 %d 个" % len(media_names - used))
    if any(str(k) not in names for k in media):
        errs.append("media 映射指向的文件不在 zip 内")

    return {"apkg": path, "ok": not errs, "decks": deck_names, "notes": len(rows), "cards": cards,
            "media": len(media), "errors": errs, "warnings": warns}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("apkg")
    ap.add_argument("--prefix", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    r = check(args.apkg, args.prefix)
    print(json.dumps(r, ensure_ascii=False, indent=1) if args.json
          else ("OK  notes=%d cards=%d media=%d decks=%s" % (r.get("notes", 0), r.get("cards", 0),
                                                             r.get("media", 0), len(r.get("decks", [])))
                if r["ok"] else "FAIL  " + " | ".join(r["errors"])))
    for w in r.get("warnings", []):
        print("  ! " + w)
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
