#!/usr/bin/env python3
"""出包前对账：cards.json 里声明的牌组名，和本机 Anki 里真实的牌组名是否一致。

踩过的坑（代价：60 张卡翻倍）：cards.json 写 `父A::xx`，Anki 里实际是 `父B::xx`
（父牌组被人在 Anki 里改过名）。guid = 牌组名 + 正面，重导时父名一变，
60 张全被判成新卡，旧卡还留在原牌组，看起来就是「导入后翻倍」。

本脚本只读，做三件事：
  1. 声明牌组是否存在（父级也算）
  2. 父名漂移：同叶子名在 Anki 里挂在别的父下 → 直接给真实名，改 cards.json 而不是改 Anki
  3. 正面重复：Anki 某牌组下同一正面有多条笔记（多半是历史重导留下的副本）

用法：
  python3 deck_align.py --cards gen/cards.json [--deck 父牌组名] [--url http://127.0.0.1:8765]
退出码：0 一致 / 1 有漂移或重复 / 2 连不上 AnkiConnect
"""
import argparse
import json
import re
import sys
import urllib.request


def call(url, action, **params):
    req = urllib.request.Request(url, data=json.dumps({"action": action, "version": 6, "params": params}).encode())
    try:
        r = json.load(urllib.request.urlopen(req, timeout=10))
    except Exception as e:
        raise SystemExit("连不上 AnkiConnect（%s）：先开 Anki 并确认插件在跑" % e)
    if r.get("error"):
        raise SystemExit(r["error"])
    return r["result"]


def plain(s):
    # 出包时的 typetag（问答题/填空题）是包内加的，归一化时先摘掉，才贴近 cards.json 的原始正面
    s = re.sub(r'<div class="typetag[^"]*">.*?</div>', "", s or "", flags=re.S)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"[\s?？。]+", "", s).strip().lower()


def main():
    ap = argparse.ArgumentParser(description="cards.json 与 Anki 牌组名对账（只读）")
    ap.add_argument("--cards", required=True)
    ap.add_argument("--deck", default=None, help="只查该父牌组；默认取 cards.json 的 deck")
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--skip-dups", action="store_true", help="只查牌组名，不扫正面重复")
    args = ap.parse_args()

    data = json.load(open(args.cards, encoding="utf-8"))
    parent = args.deck or data.get("deck")
    declared = [d["name"] for d in (data.get("decks") or [])] or [parent]
    names = call(args.url, "deckNames")
    have = set(names)

    issues = []
    ok = []
    for dn in declared:
        if dn in have:
            ok.append(dn)
            continue
        leaf = dn.split("::")[-1]
        alt = [n for n in names if n.split("::")[-1] == leaf and n != dn]
        if alt:
            issues.append({"deck": dn, "kind": "parent_drift",
                           "msg": "声明的是 `%s`，Anki 里同叶子名挂在 `%s`；改 cards.json 对齐 Anki，别在 Anki 里改名" % (dn, alt[0]),
                           "actual": alt[0]})
        else:
            issues.append({"deck": dn, "kind": "missing",
                           "msg": "Anki 里没有 `%s`（父牌组缺失会让牌组树整支不显示）" % dn})

    dups = []
    if not args.skip_dups:
        q = 'deck:"%s"' % parent
        nids = call(args.url, "findNotes", query=q)
        if nids:
            info = call(args.url, "notesInfo", notes=nids)
            seen = {}
            ids = [cid for n in info for cid in n.get("cards", [])]
            decks = {x["note"]: x["deckName"] for x in (
                call(args.url, "cardsInfo", cards=ids) if ids else [])}
            for n in info:
                fields = n.get("fields") or {}
                first = next((fields[k] for k in ("Front", "正面", "Text") if k in fields),
                             min(fields.values(), key=lambda x: x.get("order", 0), default={}))
                key = plain(first.get("value"))
                if key:
                    seen.setdefault((decks.get(n["noteId"], parent), key), []).append(n["noteId"])
            for (deck, key), ids in seen.items():
                if len(ids) > 1:
                    dups.append({"deck": deck, "front_norm": key[:40], "notes": ids, "count": len(ids)})
        total = len(nids)
    else:
        total = None

    report = {"parent": parent, "anki_decks": len(names), "declared": len(declared),
              "ok": len(ok), "issues": issues, "duplicates": dups,
              "notes_in_parent": total,
              "cards_in_json": len(data.get("cards") or [])}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if issues:
        print("\n先修牌组名再出包：", file=sys.stderr)
        for i in issues:
            print("  - [%s] %s" % (i["kind"], i["msg"]), file=sys.stderr)
    if dups:
        print("\n发现 %d 组重复正面（import 会继续叠加），先清理副本或对齐牌组名：" % len(dups), file=sys.stderr)
        for d in dups[:10]:
            print("  - %s ×%d  noteIds=%s" % (d["front_norm"], d["count"], d["notes"]), file=sys.stderr)
    return 1 if (issues or dups) else 0


if __name__ == "__main__":
    sys.exit(main())
