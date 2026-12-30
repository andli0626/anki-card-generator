#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一的牌组 / 模型 ID 策略（兼容红线③的唯一口径入口）。

原则：
  1. 既有模型 ID 与字段结构不动：默认共用问答模型 1800000000200、填空模型 1800000000202；
     具体牌组重跑 merge 时优先复用本专题台账 gen/deck.json 的 model_id / cloze_model_id。
  2. 父牌组 ID 不再硬编码 1800000000201（该号在真实库里曾被模型占用，且多个新专题共用会串牌组）：
     优先级为 显式 --deck-id > 本专题 gen/deck.json 台账 > id_policy 自动避让分配。
  3. 自动分配 / 冲突校验同时参考：
       - 本地目录下 cards.json / deck*.json / *.apkg.json 里已记录的 ID；
       - 可选只读 AnkiConnect（仅 modelNamesAndIds、deckNamesAndIds，绝不写 Anki）里全部
         牌组 ID 与模型 ID——牌组 ID 既不能撞别的牌组，也不能撞已有模型 ID。
     Anki 不可达、未安装插件或超时（默认 1 秒）时静默回退本地扫描；设环境变量
     ANKI_ID_POLICY_OFFLINE=1 可完全关闭 AnkiConnect 探测（CI / 离线环境）。
  4. 子牌组 ID 从 父 ID + 100 起递增，跳过所有已占用 ID（见 plan_cards.cmd_merge）。

只读顾问 CLI 见 id_alloc.py（内部共用本模块函数）：
  python3 id_alloc.py --root <牌组根> [--base 1800000000501] [--subs 6] [--no-anki]
"""

import json
import os
import sys
import tempfile
import urllib.request

ID_KEYS = {"deck_id", "model_id", "cloze_model_id", "note_id", "did", "mid"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "build", "dist",
             ".task", ".code-review-graph", ".delivery.lock"}
DEFAULT_PREFIX = 1800000000000
PARENT_STEP = 100

# 全库默认共用模型 ID（红线③：字段兼容时不新造模型；既有值不改）
DEFAULT_QA_MODEL_ID = 1800000000200
DEFAULT_CLOZE_MODEL_ID = 1800000000202
# 历史硬编码默认父 deck_id（在真实库里曾是模型 ID），自动分配时同样避让，避免任何人误用
LEGACY_RESERVED_IDS = (1800000000201,)

ANKI_ALLOWED_ACTIONS = ("deckNamesAndIds", "modelNamesAndIds")  # 白名单：只允许这两个只读查询


def anki_url_default():
    url = os.environ.get("ANKICONNECT_URL")
    if url:
        return url.rstrip("/")
    return "http://127.0.0.1:%s" % os.environ.get("ANKICONNECT_PORT", "8765")


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def iter_json_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames
                             if d not in SKIP_DIRS and not d.startswith(".git"))
        for fn in sorted(filenames):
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
                    if isinstance(d, dict) and type(d.get("id")) is int:
                        out.setdefault(d["id"], []).append("%s#%s[%d].id" % (where, k, i))
            walk_ids(v, out, where)
    elif isinstance(obj, list):
        for it in obj:
            walk_ids(it, out, where)


def scan_local_ids(roots, prefix=DEFAULT_PREFIX):
    """扫描若干本地目录，返回 (used_map, scanned_files, hint_max_id)。"""
    used = {}
    scanned = 0
    seen_roots = set()
    for r in roots or []:
        if not r:
            continue
        ar = os.path.abspath(os.path.expanduser(str(r)))
        if ar in seen_roots or not os.path.isdir(ar):
            continue
        seen_roots.add(ar)
        for jf in iter_json_files(ar):
            scanned += 1
            try:
                data = _read_json(jf)
            except (ValueError, OSError):
                continue
            walk_ids(data, used, os.path.relpath(jf, ar))
    ints = sorted(used)
    in_seg = [x for x in ints if x >= prefix]
    hint = in_seg[-1] if in_seg else (ints[-1] if ints else None)
    return used, scanned, hint


def query_anki_ids(url=None, timeout=1.0, urlopen=None):
    """只读查询 AnkiConnect 的牌组与模型 ID 表；失败返回 connected=False 而不抛错。"""
    url = (url or anki_url_default()).rstrip("/")
    result = {"connected": False, "url": url, "disabled": False,
              "deck_names": {}, "model_names": {}, "error": None}
    if os.environ.get("ANKI_ID_POLICY_OFFLINE", "").strip().lower() in ("1", "true", "yes"):
        result["disabled"] = True
        result["error"] = "disabled by ANKI_ID_POLICY_OFFLINE"
        return result
    opener = urlopen or urllib.request.urlopen

    def call(action):
        if action not in ANKI_ALLOWED_ACTIONS:
            raise ValueError("id_policy 禁止非只读 AnkiConnect 动作: %s" % action)
        payload = json.dumps({"action": action, "version": 6}).encode("utf-8")
        req = urllib.request.Request(
            url, data=payload, headers={"Content-Type": "application/json"})
        with opener(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if body.get("error") or body.get("result") is None:
            raise RuntimeError(str(body.get("error") or "empty result"))
        return body["result"]

    try:
        models = call("modelNamesAndIds")
        decks = call("deckNamesAndIds")
        if not isinstance(models, dict) or not isinstance(decks, dict):
            raise ValueError("AnkiConnect 返回结构不是 dict")
        result["model_names"] = {str(k): int(v) for k, v in models.items()}
        result["deck_names"] = {str(k): int(v) for k, v in decks.items()}
        result["connected"] = True
    except Exception as exc:  # noqa: BLE001 - 离线/插件异常一律回退本地扫描
        result["error"] = str(exc)[:200]
    return result


def merge_anki_into_used(used, anki_info):
    """把 Anki 的牌组 ID 与模型 ID 一起并入占用表（模型 ID 也不能给牌组用）。"""
    if not anki_info or not anki_info.get("connected"):
        return used
    for name, did in anki_info["deck_names"].items():
        used.setdefault(did, []).append("anki:deck:%s" % name)
    for name, mid in anki_info["model_names"].items():
        used.setdefault(mid, []).append("anki:model:%s" % name)
    return used


def suggest_block(used, subs, prefix, start_hint=None):
    """找一个父 ID（xx01 风格），使其自身与 +100..+100+subs-1 均不在 used 中。

    从 start_hint（通常是本地已用最大 ID）所在百段的下一段开始；无 hint 则从 prefix+1 起。
    冲突则向后跳一个百段。至少为子牌组预留 1 个位置做冲突检查。
    """
    n = prefix + 1
    if start_hint and start_hint >= n:
        n = (start_hint // PARENT_STEP + 1) * PARENT_STEP + 1
    while n % PARENT_STEP != 1:
        n += 1
    reserve = max(int(subs or 0), 1)
    used_set = used if isinstance(used, (set, frozenset)) else set(used.keys())
    while True:
        child_start = n + PARENT_STEP
        block = [n] + [child_start + i for i in range(reserve)]
        if all(x not in used_set for x in block):
            return n, child_start
        n += PARENT_STEP


def default_scan_roots(out_dir, id_scan_root=None):
    """merge 默认扫描：本专题目录 + 同级兄弟专题目录（若上级目录不是 / 或系统临时根）。"""
    roots = []
    out_abs = os.path.abspath(out_dir)
    roots.append(out_abs)
    parent = os.path.dirname(out_abs)
    protected = {os.path.abspath(tempfile.gettempdir()), "/private/tmp", "/", os.path.expanduser("~")}
    if parent and parent not in protected and os.path.dirname(parent) != parent:
        roots.append(parent)
    if id_scan_root:
        roots.append(id_scan_root)
    return roots


def resolve_merge_ids(explicit_deck_id=None, explicit_model_id=None, explicit_cloze_model_id=None,
                      out_dir=".", id_scan_root=None, subs_hint=1,
                      include_anki=True, anki_url=None):
    """给 plan_cards merge 解析 (deck_id, model_id, cloze_model_id) 及其来源与额外占用 ID。"""
    prior = {}
    deck_json = os.path.join(out_dir, "gen", "deck.json")
    if os.path.isfile(deck_json):
        try:
            data = _read_json(deck_json)
            if isinstance(data, dict):
                prior = data
        except (ValueError, OSError):
            prior = {}

    model_id = explicit_model_id or prior.get("model_id") or DEFAULT_QA_MODEL_ID
    cloze_model_id = explicit_cloze_model_id or prior.get("cloze_model_id") or DEFAULT_CLOZE_MODEL_ID
    model_id, cloze_model_id = int(model_id), int(cloze_model_id)

    roots = default_scan_roots(out_dir, id_scan_root)
    local_used, scanned, hint = scan_local_ids(roots)
    anki_info = (query_anki_ids(url=anki_url, timeout=1.0)
                 if include_anki else {"connected": False, "disabled": True, "error": "disabled by flag"})
    all_used = merge_anki_into_used(dict(local_used), anki_info)
    # 当前拟用模型 ID 也不能被父/子牌组占用
    all_used.setdefault(model_id, []).append("reserved:model_id")
    all_used.setdefault(cloze_model_id, []).append("reserved:cloze_model_id")
    for legacy_id in LEGACY_RESERVED_IDS:
        all_used.setdefault(legacy_id, []).append("legacy:reserved-default")

    if explicit_deck_id is not None:
        deck_id, source = int(explicit_deck_id), "explicit"
    elif prior.get("deck_id") is not None:
        deck_id, source = int(prior["deck_id"]), "ledger"
    else:
        deck_id, _child_start = suggest_block(all_used, max(1, subs_hint), DEFAULT_PREFIX,
                                              start_hint=hint)
        source = "allocated"

    meta = {
        "json_files_scanned": scanned,
        "scan_roots": roots,
        "anki_connected": bool(anki_info.get("connected")),
        "anki_disabled": bool(anki_info.get("disabled")),
        "anki_error": anki_info.get("error"),
        "anki_deck_count": len(anki_info.get("deck_names") or {}),
        "anki_model_count": len(anki_info.get("model_names") or {}),
    }
    return {
        "deck_id": deck_id,
        "model_id": model_id,
        "cloze_model_id": cloze_model_id,
        "deck_id_source": source,
        "meta": meta,
        "used_ids": set(all_used.keys()),
    }
