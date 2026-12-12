#!/usr/bin/env python3
"""只读解析本机 Anki 库，输出结构画像（JSON）。

用途：给「按用户既有格式出卡」提供事实依据——有哪些笔记类型、字段怎么命名、
牌组怎么命名、标签用不用、内容是否富文本。

安全：绝不打开原始 collection.anki2 写入。先把库复制到系统临时目录再解析，结束即删。

用法：
  python3 anki_profile.py                     # 人读摘要
  python3 anki_profile.py --json-out p.json   # 同时落 JSON
  python3 anki_profile.py --json-only         # 只打 JSON（给人读的走 stderr）
  python3 anki_profile.py --list              # 只列 profile
  python3 anki_profile.py --profile "账户 1"
"""

import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from collections import Counter

SKIP_DIRS = {"addons21", "backups", "logs"}


def anki_roots():
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        yield os.path.join(home, "Library", "Application Support", "Anki2")
    elif os.name == "nt":
        appdata = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
        yield os.path.join(appdata, "Anki2")
    else:
        yield os.path.join(home, ".local", "share", "Anki2")
        yield os.path.join(home, ".var", "app", "net.ankiweb.Anki", "data", "Anki2")


def find_profiles():
    out = []
    for root in anki_roots():
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            d = os.path.join(root, name)
            db = os.path.join(d, "collection.anki2")
            if os.path.isdir(d) and name not in SKIP_DIRS and os.path.exists(db):
                out.append((name, db))
    return out


def _unicase(a, b):
    a, b = a.casefold(), b.casefold()
    return (a > b) - (a < b)


def _connect(path):
    conn = sqlite3.connect(path)
    # 新版库的 decks 表用了自定义排序规则 unicase，不注册会直接报
    # "no such collation sequence: unicase"
    conn.create_collation("unicase", _unicase)
    return conn


def _table_exists(conn, name):
    return bool(conn.execute(
        "select 1 from sqlite_master where type='table' and name=?", (name,)
    ).fetchone())


def read_profile(db_path):
    size = os.path.getsize(db_path)
    tmpdir = tempfile.mkdtemp(prefix="anki-profile-")
    copy = os.path.join(tmpdir, "collection.anki2")
    shutil.copy2(db_path, copy)
    try:
        conn = _connect(copy)
        cur = conn.cursor()
        ver = cur.execute("select ver from col").fetchone()[0]
        stats = cur.execute("select count(*) from notes").fetchone()[0]
        card_count = cur.execute("select count(*) from cards").fetchone()[0]

        notetypes = {}
        has_nt_table = _table_exists(conn, "notetypes")
        # notes 表的类型外键：新库仍是 mid（指向 notetypes.id），个别版本叫 notetype_id
        note_cols = {r[1] for r in cur.execute("PRAGMA table_info(notes)")}
        nt_key_col = "notetype_id" if "notetype_id" in note_cols else "mid"
        note_counts = dict(cur.execute(
            f"select {nt_key_col}, count(*) from notes group by 1").fetchall())
        if has_nt_table:
            rows = cur.execute("select id, name from notetypes").fetchall()
            fields, templates = {}, {}
            for ntid, ord_, fname in cur.execute(
                    "select ntid, ord, name from fields order by ntid, ord").fetchall():
                fields.setdefault(ntid, []).append(fname)
            for ntid, cnt in cur.execute(
                    "select ntid, count(*) from templates group by 1").fetchall():
                templates[int(ntid)] = cnt
            for ntid, name in rows:
                notetypes[int(ntid)] = {
                    "name": name,
                    "fields": fields.get(int(ntid), []),
                    "templates": templates.get(int(ntid), 0),
                    "notes": note_counts.get(int(ntid), 0),
                }
        else:
            models = json.loads(cur.execute("select models from col").fetchone()[0])
            for key, m in models.items():
                notetypes[int(key)] = {
                    "name": m.get("name"),
                    "fields": [f["name"] for f in m.get("flds", [])],
                    "templates": len(m.get("tmpls", [])),
                    "notes": note_counts.get(int(key), 0),
                }

        decks = {}
        deck_counts = dict(cur.execute("select did, count(*) from cards group by 1").fetchall())
        for did, name in cur.execute("select id, name from decks").fetchall():
            decks[int(did)] = {"name": name, "cards": deck_counts.get(int(did), 0)}

        tag_counter = Counter()
        html_notes = 0
        total_notes = 0
        for (flds, tags) in cur.execute("select flds, tags from notes"):
            total_notes += 1
            for t in (tags or "").split():
                tag_counter[t] += 1
            if "<b>" in flds or "<br" in flds or "<img" in flds:
                html_notes += 1
        conn.close()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    top_type = max(notetypes.values(), key=lambda v: v["notes"], default=None)
    two_field = [t for t in notetypes.values() if len(t["fields"]) == 2]
    pair_hint = None
    # 优先级：中文字段「正面/背面」> Front/Back > 其他两字段类型（同档按使用量）
    ranked = sorted(two_field, key=lambda t: (
        0 if set(f.strip() for f in t["fields"]) == {"正面", "背面"} else
        1 if set(f.strip() for f in t["fields"]) == {"Front", "Back"} else 2,
        -t["notes"],
    ))
    if ranked and ranked[0]["notes"] > 0:
        pair_hint = ranked[0]

    return {
        "db": db_path,
        "size_mb": round(size / 1048576, 1),
        "schema_version": ver,
        "notes": stats,
        "cards": card_count,
        "notetypes": sorted(notetypes.values(), key=lambda v: -v["notes"]),
        "decks": sorted(decks.values(), key=lambda v: -v["cards"]),
        "tags": {"used": bool(tag_counter), "top": tag_counter.most_common(15)},
        "html_share": round(html_notes / total_notes, 3) if total_notes else 0,
        "recommend": {
            "dominant_type": top_type["name"] if top_type else None,
            "two_field_pair": pair_hint,
            "new_type_suggestion": pair_hint is None,
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=None)
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--json-only", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    profiles = find_profiles()
    if not profiles:
        sys.stderr.write("未找到 Anki 数据目录，请确认 Anki 已安装并至少打开过一次。\n")
        sys.exit(2)
    if args.list:
        for name, db in profiles:
            print(f"{name}\t{db}")
        return

    chosen = profiles[0]
    if args.profile:
        matched = [p for p in profiles if p[0] == args.profile]
        if not matched:
            sys.stderr.write(f"没有名为 {args.profile} 的 profile，可选：{[p[0] for p in profiles]}\n")
            sys.exit(2)
        chosen = matched[0]

    profile = read_profile(chosen[1])
    profile["profile"] = chosen[0]
    payload = json.dumps(profile, ensure_ascii=False, indent=2)

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            f.write(payload)

    if args.json_only:
        print(payload)
        return

    print(f"profile：{chosen[0]}")
    print(f"库：{profile['db']}（{profile['size_mb']} MB，schema {profile['schema_version']}）")
    print(f"规模：{profile['notes']} 张笔记 / {profile['cards']} 张卡片")
    print(f"富文本占比：{profile['html_share']}（含 <b>/<br>/<img> 的笔记比例）")
    print("笔记类型（按使用量）：")
    for t in profile["notetypes"][:8]:
        print(f"  - {t['name']}：{t['notes']} 条，{len(t['fields'])} 字段 {t['fields']}")
    print("牌组（按卡片数）：")
    for d in profile["decks"][:12]:
        print(f"  - {d['name']}：{d['cards']}")
    print("标签：", profile["tags"]["top"][:8] if profile["tags"]["used"] else "基本未使用")
    pair = profile["recommend"]["two_field_pair"]
    if pair:
        print(f"建议：沿用「{pair['name']}」（{pair['fields']}），不新建类型")
    else:
        print("建议：新建「正面/背面」两字段类型，勿覆盖既有类型")
    if args.json_out:
        print(f"JSON 已写入 {args.json_out}")


if __name__ == "__main__":
    main()
