#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""牌组/模型 ID 段分配顾问（只读，不改任何文件）。

背景：历史上多个专题用过相近的硬编码 ID（1780–1785、1009/1010、1800000000201…），
复制 deck.json 后容易撞 did。本脚本扫描目录下所有 cards.json / deck*.json，
汇总已占用 ID，并为新专题建议一段不冲突的 parent + 子牌组 ID。

用法：
  # 扫描并给出建议（默认扫当前目录）
  python3 id_alloc.py --root /Volumes/.../10-牌组

  # 指定父 ID 与子牌组数量做冲突校验
  python3 id_alloc.py --root . --base 1800000000501 --subs 6

约定（与 build_apkg.py 一致）：
  - 新专题父牌组建议用 18000000xxxxx 段；
  - 子牌组起始 = 父 ID + 100（--subdeck-id-start），顺序递增；
  - model/cloze 模型 ID 全库共用 1800000000200 / 1800000000202，不要每专题新造。

输出 JSON；指定 --base 且有冲突时退出码 1。
"""

import argparse
import json
import os
import sys

ID_KEYS = {"deck_id", "model_id", "cloze_model_id", "note_id", "did", "mid"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "build", "dist"}
DEFAULT_PREFIX = 1800000000000
# 父 ID 习惯以 01 结尾，子牌组从 +100 开始（见 plan_cards/build_apkg）
PARENT_STEP = 100


def iter_json_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn.endswith(".json") and (
                fn == "cards.json" or fn == "deck.json" or fn.startswith("deck")
                or fn.endswith(".apkg.json")
            ):
                yield os.path.join(dirpath, fn)


def walk_ids(obj, out, where):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ID_KEYS and isinstance(v, int) and not isinstance(v, bool):
                out.setdefault(v, []).append("%s#%s" % (where, k))
            if k in ("model", "cloze_model") and isinstance(v, dict) and type(v.get("id")) is int:
                out.setdefault(v["id"], []).append("%s#%s.id" % (where, k))
            if k in ("decks", "subdecks") and isinstance(v, list):
                for i, d in enumerate(v):
                    if isinstance(d, dict) and isinstance(d.get("id"), int):
                        out.setdefault(d["id"], []).append("%s#%s[%d].id" % (where, k, i))
            walk_ids(v, out, where)
    elif isinstance(obj, list):
        for it in obj:
            walk_ids(it, out, where)


def suggest_block(used, subs, prefix, start_hint=None):
    """找一个父 ID（xx01 风格），使其自身与 +100..+100+subs-1 均空闲。

    从已用最大 ID 所在百段的下一段开始（避免回退到模型 ID/历史小号），
    冲突则继续向后跳一个百段。至少为子牌组预留 1 个位置做冲突检查。
    """
    n = prefix + 1
    if start_hint and start_hint >= n:
        n = (start_hint // PARENT_STEP + 1) * PARENT_STEP + 1
    while n % PARENT_STEP != 1:
        n += 1
    reserve = max(subs, 1)
    while True:
        child_start = n + PARENT_STEP
        block = [n] + [child_start + i for i in range(reserve)]
        if all(x not in used for x in block):
            return n, child_start
        n += PARENT_STEP


def main():
    ap = argparse.ArgumentParser(description="Anki 牌组 ID 段分配顾问（只读）")
    ap.add_argument("--root", default=".", help="要扫描的牌组/仓库根目录")
    ap.add_argument("--base", type=int, default=None, help="拟用父 deck_id；给了就做冲突校验")
    ap.add_argument("--subs", type=int, default=0, help="预计子牌组数量（用于校验/预留）")
    ap.add_argument("--prefix", type=int, default=DEFAULT_PREFIX, help="ID 段下界")
    args = ap.parse_args()

    root = os.path.abspath(os.path.expanduser(args.root))
    if not os.path.isdir(root):
        print(json.dumps({"ok": False, "error": "目录不存在: %s" % root}, ensure_ascii=False))
        sys.exit(2)

    used = {}
    scanned = 0
    for jf in iter_json_files(root):
        scanned += 1
        try:
            data = json.load(open(jf, encoding="utf-8"))
        except (ValueError, OSError):
            continue
        rel = os.path.relpath(jf, root)
        walk_ids(data, used, rel)

    ints = sorted(used)
    in_seg = [x for x in ints if x >= args.prefix]
    hint = in_seg[-1] if in_seg else (ints[-1] if ints else None)
    parent, child_start = suggest_block(
        set(used.keys()), args.subs, args.prefix, start_hint=hint)

    result = {
        "root": root,
        "json_files_scanned": scanned,
        "used_id_count": len(ints),
        "max_id": ints[-1] if ints else None,
        "used_in_convention_segment": in_seg[-30:],
        "suggestion": {
            "parent_deck_id": parent,
            "subdeck_id_start": child_start,
            "subdeck_ids": [child_start + i for i in range(args.subs)],
            "note": "model_id=1800000000200、cloze_model_id=1800000000202 为全库共用，"
                    "除非字段结构不兼容，否则不要新造模型 ID",
        },
        "collisions": [],
        "ok": True,
    }

    if args.base is not None:
        block = [args.base] + [args.base + PARENT_STEP + i for i in range(args.subs)]
        coll = []
        for x in block:
            if x in used:
                coll.append({"id": x, "used_by": used[x][:3]})
        result["proposed"] = {"parent_deck_id": args.base,
                              "subdeck_ids": block[1:], "collisions": coll}
        if coll:
            result["ok"] = False

    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
