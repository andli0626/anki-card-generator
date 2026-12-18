#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Anki 导出包体检：出包后、导入前跑一遍，把会导致「导入成功但界面看不到／缺图／字段错位」的问题拦下来。

用法：
  python3 verify_apkg.py --apkg <文件.apkg> [--expect-cards 58] [--deck "主题::子牌组"]
  python3 verify_apkg.py --apkg <文件.apkg> --json         # 机器可读

退出码：0 全部通过 / 1 有问题（problems 非空）/ 2 文件无法读取。

检查项：
  1. 包结构：collection.anki2、media 清单完整
  2. 牌组：一个或多个有效牌组，卡片路由完整、无 Default 残留
  3. 层级完整：分层牌组的每一级父牌组都有独立条目（本次踩的坑）
  4. 卡片数：与预期一致（--expect-cards），且 >0
  5. 模型字段：notes 的字段数与模型定义一致
  6. 媒体：清单与包内文件一一对应，字段无本地绝对路径
  7. 字段内容：正面/背面非空
"""

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
import zipfile

import media_util


def collation(a, b):
    a, b = str(a).casefold(), str(b).casefold()
    return (a > b) - (a < b)


def find_missing_parents(names):
    present = set(names)
    missing = []
    for name in names:
        parts = str(name).split("::")
        for i in range(1, len(parts)):
            parent = "::".join(parts[:i])
            if parent not in present and parent not in missing:
                missing.append(parent)
    return missing


def verify(path, expect_cards=None, deck=None, expect_deck_count=None):
    problems, warnings = [], []
    # 先给 ok 兜底：任何提前 return（文件不存在/不是 zip/缺 collection.anki2）
    # 都要带着结论返回，否则调用方 r["ok"] 直接 KeyError。
    result = {"apkg": path, "problems": problems, "warnings": warnings, "ok": False}

    if not os.path.isfile(path):
        problems.append("文件不存在：%s" % path)
        return result
    if not zipfile.is_zipfile(path):
        problems.append("不是有效的 apkg（zip）文件")
        return result

    with tempfile.TemporaryDirectory(prefix="verify-apkg-") as tmp:
        try:
            with zipfile.ZipFile(path) as z:
                names = set(z.namelist())
                if len(names) != len(z.namelist()):
                    problems.append("重复 ZIP 条目")
                z.extractall(tmp)
            db = os.path.join(tmp, "collection.anki2")
            if "collection.anki2" not in names or not os.path.isfile(db):
                problems.append("包内缺少 collection.anki2")
                return result

            con = sqlite3.connect(db)
            con.create_collation("unicase", collation)
            cur = con.cursor()

            # 兼容新旧 Anki：新版本把 decks 放在独立表，旧版本在 col.decks
            try:
                decks = {str(r[0]): {"name": r[1]} for r in cur.execute("select id,name from decks")}
            except sqlite3.OperationalError:
                raw = cur.execute("select decks from col").fetchone()[0]
                decks = json.loads(raw) if raw else {}
            deck_names = [d.get("name") or "" for d in decks.values()]
            result["deck_names"] = deck_names

            non_default = [n for n in deck_names if n != "Default"]
            if "Default" in deck_names:
                problems.append("包内残留 Default 牌组（id=1），导入会撞用户默认牌组")
            if any(k != str(d.get("id", k)) or k == "1" for k, d in decks.items()):
                problems.append("默认或不一致的牌组 ID")
            used_dids = {r[0] for r in cur.execute("select distinct did from cards")}
            carrying = [decks[str(did)].get("name") or "" for did in used_dids
                        if str(did) in decks]
            if set(map(str, used_dids)) - decks.keys():
                problems.append("卡片引用了未声明的牌组 ID")
            if len(deck_names) != len(set(deck_names)):
                problems.append("牌组名称重复")
            result["cards_by_deck"] = {decks[str(did)]["name"]: n for did, n in
                cur.execute("select did,count(*) from cards group by did") if str(did) in decks}
            if cur.execute("select 1 from cards c left join notes n on c.nid=n.id where n.id is null limit 1").fetchone():
                problems.append("卡片引用了不存在的笔记")
            if cur.execute("select 1 from notes n left join cards c on c.nid=n.id where c.id is null limit 1").fetchone():
                problems.append("存在无卡片的笔记")
            if cur.execute("select guid from notes group by guid having count(*)>1 or trim(guid)='' or guid is null").fetchone():
                problems.append("GUID 重复或为空")
            result["decks_with_cards"] = carrying
            if not carrying:
                problems.append("没有任何承载卡片的牌组")
            else:
                result["deck"] = carrying[0] if len(carrying) == 1 else (deck or carrying[0])
                if expect_deck_count is not None and len(carrying) != expect_deck_count:
                    problems.append("承载卡片的子牌组数不符：期望 %d，实际 %d（%s）" % (
                        expect_deck_count, len(carrying), carrying))
                if deck:
                    # 传父牌组名时允许包内是它本身或其任意 :: 子牌组；
                    # 传完整子牌组名且包内只有一个牌组时仍走精确匹配。
                    under = [n for n in carrying
                             if n == deck or n.startswith(deck + "::")]
                    if len(under) == len(carrying):
                        result["deck_match"] = "exact" if len(carrying) == 1 and carrying[0] == deck else "prefix"
                    else:
                        problems.append("牌组名不符：期望 %s（或其 :: 子牌组），实际 %s"
                                        % (deck, carrying))

            missing_parents = find_missing_parents(non_default)
            result["missing_parent_decks"] = missing_parents
            if missing_parents:
                problems.append(
                    "牌组层级不完整，缺少父牌组：%s —— Anki 主界面牌组树将整支不显示，"
                    "而卡片实际已入库（AnkiConnect 能查到）。重新出包或用 createDeck 补建父级。" %
                    ", ".join(missing_parents))

            # 卡片数
            cards = cur.execute("select count(*) from cards").fetchone()[0]
            notes = cur.execute("select count(*) from notes").fetchone()[0]
            result["cards"] = cards
            result["notes"] = notes
            if cards <= 0:
                problems.append("包内没有卡片")
            if expect_cards is not None and cards != expect_cards:
                problems.append("卡片数不符：期望 %d，实际 %d" % (expect_cards, cards))

            # 模型字段与笔记字段数
            try:
                models = json.loads(cur.execute("select models from col").fetchone()[0])
            except (sqlite3.OperationalError, TypeError):
                models = {}
            model_info = {}
            for mid, m in models.items():
                model_info[str(mid)] = {"name": m.get("name"),
                                        "fields": [f["name"] for f in m.get("flds", [])]}
            result["models"] = model_info

            field_mismatch = 0
            blank_field = 0
            for flds, mid in cur.execute("select flds, mid from notes"):
                mi = model_info.get(str(mid))
                parts = str(flds).split("\x1f")
                if not mi or len(parts) != len(mi["fields"]) or len(parts) < 2:
                    field_mismatch += 1
                elif not any(p.strip() for p in parts) or (len(parts) == 2 and (not parts[0].strip() or
                        (not models[str(mid)].get("type") and not parts[1].strip()))):
                    blank_field += 1
            result["field_mismatch"] = field_mismatch
            result["blank_notes"] = blank_field
            if field_mismatch:
                problems.append("%d 条笔记的字段数与模型定义不一致" % field_mismatch)
            if blank_field:
                problems.append("%d 条笔记的必填字段为空" % blank_field)

            # 媒体：media 清单是 {"0": "hash-名.png", ...}，
            # genanki 把文件写成「键」（数字序号 0/1/2…），不是「值」（文件名）。
            # 拿值去 zip 里比对会误报「文件未进包」——两种命名都兼容。
            media_json = {}
            if "media" not in names:
                problems.append("缺少 media 清单")
            else:
                with open(os.path.join(tmp, "media"), encoding="utf-8") as f:
                    media_json = json.load(f)
                if not isinstance(media_json, dict) or any(not k.isdigit() or not isinstance(v, str) or
                        not v or os.path.basename(v) != v for k, v in media_json.items()):
                    raise ValueError("media 清单格式错误")
                if len(media_json) != len(set(media_json.values())) or {n for n in names if n.isdigit()} - media_json.keys():
                    problems.append("媒体清单重复或存在未登记的文件")
            media_files = sorted(str(v) for v in media_json.values())
            missing_media = []
            for k, v in media_json.items():
                key, val = str(k), str(v)
                if key not in names and val not in names:
                    missing_media.append(val)
            result["media"] = {"count": len(media_json), "files": media_files,
                               "missing_in_package": missing_media}
            if missing_media:
                problems.append("media 清单中的文件未进包：%s" % ", ".join(missing_media[:5]))

            # 字段里 <img src> 引用的名字必须能在包内找到，否则 Anki 显示「缺失媒体文件」
            media_names = set(media_files)
            dangling = set()
            for (flds,) in cur.execute("select flds from notes"):
                for ref in media_util.scan_refs(str(flds)):
                    if not ref.startswith(("http:", "https:", "data:", "//")) and ref not in media_names:
                        dangling.add(ref)
            result["media"]["dangling_refs"] = sorted(dangling)
            if dangling:
                problems.append("字段引用了包内找不到的媒体：%s" % ", ".join(sorted(dangling)[:5]))

            abs_refs = 0
            for flds, mid in cur.execute("select flds, mid from notes"):
                if re.search(r'(?:src|href)\s*=\s*["\']/(?:Users|home|private)/', str(flds)):
                    abs_refs += 1
            result["absolute_path_refs"] = abs_refs
            if abs_refs:
                problems.append("%d 条笔记字段里仍有本地绝对路径，导入后可能缺图" % abs_refs)

        except Exception as exc:  # noqa: BLE001
            problems.append("读取包失败：%s" % exc)
        finally:
            if "con" in locals():
                con.close()

    result["ok"] = not problems
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apkg", required=True)
    ap.add_argument("--expect-cards", type=int, default=None)
    ap.add_argument("--deck", default=None, help="完整子牌组名，或父牌组名（允许其下任意 :: 子牌组）")
    ap.add_argument("--expect-deck-count", dest="expect_deck_count", type=int, default=None,
                    help="期望承载卡片的牌组数（多子牌组包用）")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    args = ap.parse_args()

    r = verify(args.apkg, args.expect_cards, args.deck, args.expect_deck_count)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("体检结果：%s" % ("通过" if r["ok"] else "不通过"))
        print("  牌组：%s" % r.get("deck_names"))
        print("  笔记/卡片：%s / %s" % (r.get("notes"), r.get("cards")))
        print("  媒体：%s" % r.get("media", {}).get("count"))
        if r.get("problems"):
            print("问题：")
            for p in r["problems"]:
                print("  ✗ " + p)
        if r.get("warnings"):
            print("警告：")
            for w in r["warnings"]:
                print("  ! " + w)
    sys.exit(0 if r["ok"] else 1)


if __name__ == "__main__":
    main()
