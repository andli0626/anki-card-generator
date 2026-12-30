#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""牌组/模型 ID 段分配顾问（只读，不改任何文件，绝不向 Anki 写入）。

统一口径在 `scripts/id_policy.py`，本脚本提供命令行查询与冲突校验。
背景：历史上多个专题用过相近的硬编码 ID（1780–1785、1009/1010、1800000000201…），
复制 deck.json 后容易撞 did；且 1800000000201 在真实库里可能是模型 ID 而非牌组 ID。

占用来源：
  1. 本地目录下所有 cards.json / deck*.json / *.apkg.json（默认扫 --root）；
  2. 可选只读 AnkiConnect（`modelNamesAndIds` + `deckNamesAndIds`，超时不阻塞、连不上自动跳过，
     `--no-anki` 或环境变量 ANKI_ID_POLICY_OFFLINE=1 可关闭）——避免牌组 ID 撞上已有模型 ID。

约定（与 plan_cards / build_apkg 一致）：
  - 新专题父牌组建议用 18000000xxxxx 段（以 01 结尾）；
  - 子牌组起始 = 父 ID + 100，顺序递增；
  - 默认共用模型 ID 为 1800000000200 / 1800000000202（见 id_policy.py），续写沿用台账原 ID。

输出 JSON；指定 --base 且有冲突时退出码 1；--root 不存在时退出码 2。

用法：
  python3 id_alloc.py --root /Volumes/.../10-牌组
  python3 id_alloc.py --root . --base 1800000000501 --subs 6
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import id_policy  # noqa: E402

# 兼容旧引用（tests/code/test_page_evidence.py 等直接 import id_alloc.walk_ids）
ID_KEYS = id_policy.ID_KEYS
SKIP_DIRS = id_policy.SKIP_DIRS
DEFAULT_PREFIX = id_policy.DEFAULT_PREFIX
PARENT_STEP = id_policy.PARENT_STEP
iter_json_files = id_policy.iter_json_files
walk_ids = id_policy.walk_ids
suggest_block = id_policy.suggest_block


def main():
    ap = argparse.ArgumentParser(description="Anki 牌组 ID 段分配顾问（只读，含本地台账与可选 AnkiConnect）")
    ap.add_argument("--root", default=".", help="要扫描的牌组/仓库根目录")
    ap.add_argument("--base", type=int, default=None, help="拟用父 deck_id；给了就做冲突校验")
    ap.add_argument("--subs", type=int, default=0, help="预计子牌组数量（用于校验/预留）")
    ap.add_argument("--prefix", type=int, default=DEFAULT_PREFIX, help="ID 段下界")
    ap.add_argument("--no-anki", action="store_true", help="不连 AnkiConnect，只扫本地台账 JSON")
    ap.add_argument("--url", default=None, help="AnkiConnect 地址（默认 ANKICONNECT_URL 或 http://127.0.0.1:8765）")
    ap.add_argument("--anki-timeout", type=float, default=1.0, help="AnkiConnect 只读查询超时秒数（默认 1.0）")
    args = ap.parse_args()

    root = os.path.abspath(os.path.expanduser(args.root))
    if not os.path.isdir(root):
        print(json.dumps({"ok": False, "error": "目录不存在: %s" % root}, ensure_ascii=False))
        sys.exit(2)

    local_used, scanned, hint = id_policy.scan_local_ids([root], prefix=args.prefix)
    anki_info = ({"connected": False, "disabled": True, "url": None}
                 if args.no_anki else
                 id_policy.query_anki_ids(url=args.url, timeout=args.anki_timeout))
    used = id_policy.merge_anki_into_used(dict(local_used), anki_info)
    for legacy_id in id_policy.LEGACY_RESERVED_IDS:
        used.setdefault(legacy_id, []).append("legacy:reserved-default")

    # 建议段沿本地已用最大段顺延（不被 Anki 无关超大 ID 带偏），候选块与本地+Anki 全部占用比对
    ints_local = sorted(local_used)
    in_seg_local = [x for x in ints_local if x >= args.prefix]
    local_hint = in_seg_local[-1] if in_seg_local else hint
    parent, child_start = suggest_block(used, args.subs, args.prefix, start_hint=local_hint)

    ints = sorted(used)
    in_seg = [x for x in ints if x >= args.prefix]
    result = {
        "root": root,
        "json_files_scanned": scanned,
        "used_id_count": len(ints),
        "max_id": ints[-1] if ints else None,
        "used_in_convention_segment": in_seg[-30:],
        "anki": {
            "queried": not args.no_anki and not anki_info.get("disabled"),
            "connected": bool(anki_info.get("connected")),
            "deck_count": len(anki_info.get("deck_names") or {}),
            "model_count": len(anki_info.get("model_names") or {}),
            "error": anki_info.get("error"),
        },
        "suggestion": {
            "parent_deck_id": parent,
            "subdeck_id_start": child_start,
            "subdeck_ids": [child_start + i for i in range(args.subs)],
            "note": "父牌组 ID 需避让本地台账与 Anki 模型/牌组占用；默认共用模型 "
                    "model_id=1800000000200、cloze_model_id=1800000000202 在字段兼容时继续沿用，"
                    "既有专题重跑优先复用 gen/deck.json 台账原 ID",
        },
        "collisions": [],
        "ok": True,
    }

    if args.base is not None:
        block = [args.base] + [args.base + PARENT_STEP + i for i in range(args.subs)]
        coll = []
        for x in block:
            if x in used:
                coll.append({"id": x, "used_by": used[x][:4]})
        result["proposed"] = {"parent_deck_id": args.base,
                              "subdeck_ids": block[1:], "collisions": coll}
        if coll:
            result["ok"] = False

    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
