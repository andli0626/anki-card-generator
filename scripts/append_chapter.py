#!/usr/bin/env python3
"""增量追加一章到已出包的 cards.json（不覆盖旧卡、不丢配图）。

为什么需要它：`plan_cards.py merge` 会整份重写 `gen/cards.json`，
后补的一章（比如「08 页面效果与实现方式」）如果直接再 merge 一次，
已挂的配图会被清空、旧的 kid 编号也会重排。这个脚本只做一件事：
调 merge 到临时目录拿到新卡 → 校验不重复 → 追加到现有 cards.json。

用法：
  python3 append_chapter.py --cards gen/cards.json --chunks ingest/chunks.json \
    --atoms plan/atoms/08-pages.json \
    --subdeck-name "MWA::08 页面效果与实现方式" --deck-id 202612140005909 \
    [--category MWA] [--dry-run] [--allow-dup]

默认规则：
- 子牌组 id 不传时按 父deck_id + 100 + 章序号 推导（与 merge 的默认一致）
- 新卡 kid 从现有最大 K 号继续编号
- 正面归一化后与旧卡重复 → 报错退出（防止「换个说法又来一遍」）
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import card_quality as quality


def norm(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    s = re.sub(r"[\s?？。]+", "", s)
    return s.strip().lower()


def kid_max(cards):
    m = 0
    for c in cards:
        k = str(c.get("kid") or "")
        if k.startswith("K-") and k[2:].isdigit():
            m = max(m, int(k[2:]))
    return m


def main():
    ap = argparse.ArgumentParser(description="增量追加一章到已有 cards.json")
    ap.add_argument("--cards", required=True)
    ap.add_argument("--chunks", required=True)
    ap.add_argument("--atoms", nargs="+", required=True)
    ap.add_argument("--subdeck-name", required=True, help="完整子牌组名，如 父::08 章名")
    ap.add_argument("--deck-id", type=int, default=0, help="子牌组 id；不传按父 id+100+章序号推导")
    ap.add_argument("--category", default=None)
    ap.add_argument("--style", default=None)
    ap.add_argument("--type-mix", default=None)
    ap.add_argument("--allow-dup", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    merge_py = os.path.join(here, "plan_cards.py")
    data = json.load(open(args.cards, encoding="utf-8"))
    parent = data["deck"]
    if "::" not in args.subdeck_name:
        raise SystemExit("--subdeck-name 要写完整名（父::子），否则会被当成父牌组")
    if not args.subdeck_name.startswith(parent + "::"):
        raise SystemExit("子牌组名与父牌组不一致：父=%s 子=%s" % (parent, args.subdeck_name))

    m = re.match(r"(\d{1,2})[^\d]", args.subdeck_name.split("::", 1)[1].strip())
    idx = int(m.group(1)) if m else len(data.get("decks") or [])
    deck_id = args.deck_id or (int(data["deck_id"]) + 100 + idx)

    if os.path.exists(os.path.join(os.path.dirname(args.cards), "identity.json")):
        raise SystemExit("已有交付台账，请使用 delivery.py")
    taken = quality.validate_config(data)
    existing = next((int(d["id"]) for d in data.get("decks", []) if d["name"] == args.subdeck_name), None)
    if existing:
        if args.deck_id and args.deck_id != existing:
            raise SystemExit("同名牌组必须沿用原 ID")
        deck_id = existing
    elif args.deck_id and deck_id in taken:
        raise SystemExit("牌组 ID 已占用")
    else:
        while deck_id in taken:
            deck_id += 1
    workspace = tempfile.TemporaryDirectory(prefix="append-chapter-")
    tmp = workspace.name
    cmd = [sys.executable, merge_py, "merge", "--chunks", args.chunks, "--atoms", *args.atoms,
           "--out", tmp, "--deck", parent, "--deck-id", str(int(data["deck_id"])),
           "--subdeck", "none", "--notes", "none"]
    if args.category or data.get("category"):
        cmd += ["--category", args.category or data.get("category")]
    if args.style or data.get("style"):
        cmd += ["--style", args.style or data.get("style")]
    if args.type_mix:
        cmd += ["--type-mix", args.type_mix]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-2000:], file=sys.stderr)
        print(r.stderr[-2000:], file=sys.stderr)
        print("merge 失败，未改动 %s" % args.cards, file=sys.stderr)
        return 1
    new_cards = json.load(open(os.path.join(tmp, "gen", "cards.json"), encoding="utf-8"))["cards"]

    with open(os.path.join(tmp, "review", "merge.json"), encoding="utf-8") as fh:
        pending = json.load(fh)["pending"]
    if pending:
        raise SystemExit("本章有待处理卡，请先处理：" + json.dumps(pending, ensure_ascii=False))
    old = data["cards"]
    old_norm = {norm(c.get("front", "")): i + 1 for i, c in enumerate(old)}
    dups = [c.get("front", "") for c in new_cards if norm(c.get("front", "")) in old_norm]
    if dups and not args.allow_dup:
        print("新卡与已有卡正面重复，未改动（改用角度不同的问法，或加 --allow-dup）：", file=sys.stderr)
        for f in dups:
            print("  - %s  ← 对应旧卡 K-%04d" % (f, old_norm[norm(f)]), file=sys.stderr)
        return 1

    # 旧卡没写 kid 的历史牌组（手改过的 cards.json）按张数续号，别从 K-0001 重排
    start = max(kid_max(old), len(old)) + 1
    for i, c in enumerate(new_cards, start):
        c["kid"] = "K-%04d" % i
        c["deck"] = args.subdeck_name
        if args.category or data.get("category"):
            c["category"] = args.category or data.get("category")

    decks = data.setdefault("decks", [])
    if not any(d["name"] == args.subdeck_name for d in decks):
        decks.append({"id": deck_id, "name": args.subdeck_name})

    report = {"cards_before": len(old), "cards_new": len(new_cards), "cards_after": len(old) + len(new_cards),
              "subdeck": args.subdeck_name, "subdeck_id": deck_id,
              "kid_range": ["K-%04d" % start, "K-%04d" % (start + len(new_cards) - 1)],
              "decks_total": len(decks)}
    if args.dry_run:
        print(json.dumps(dict(report, dry_run=True), ensure_ascii=False, indent=1))
        workspace.cleanup()
        return 0

    backup = args.cards.replace(".json", ".before-append-%s.json" % re.sub(r"\D", "", args.subdeck_name)[:6])
    from pathlib import Path
    from publish_files import publish
    data["cards"] = old + new_cards
    quality.validate_config(data)
    guids = [c["guid"] for c in data["cards"] if c.get("guid")]
    if len(set(guids)) != len(guids):
        raise SystemExit("重复 GUID，未追加")
    ready = Path(tmp, "updated.json")
    ready.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    publish([(Path(args.cards), Path(backup)), (ready, Path(args.cards))])
    workspace.cleanup()
    print(json.dumps(dict(report, backup=backup), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
