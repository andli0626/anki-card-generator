#!/usr/bin/env python3
"""把 JSON 卡片清单打成可导入的 Anki 包（.apkg），同时出 .tsv 备用。

cards.json 结构（最小）：
{
  "deck": "全栈交付",
  "deck_id": 1800000000003,
  "style": "paper",
  "model": {"name": "全栈交付·问答", "id": 1800000000001, "fields": ["正面", "背面"]},
  "cloze_model": {"name": "全栈交付·填空", "id": 1800000000002, "fields": ["Text", "Extra"]},
  "cards": [
    {"type": "qa", "front": "问题…", "back": "<ul><li>答案…</li></ul>",
     "source": "02 §2.1", "category": "事务", "tags": ["前端"]},
    {"type": "cloze", "text": "@State 变化会触发 {{c1::UI 刷新}}", "extra": "仅组件内部可改"}
  ]
}

题型：qa 问答 / cloze 填空 / judge 判断 / mcq 选择 / code 代码 / img 看图。
- qa/judge/mcq/code/img 共用两字段模型（正面/背面），靠渲染区分；
- cloze 走独立 CLOZE 模型（Text/Extra）；
- 每张卡在答案可见面底部渲染统一信息条：分类 / 生成时间 / 来源；
- 样式由 styles/<key>/ 决定，换样式只换 css 与模板，不改数据。

设计要点：
- 复用既有笔记类型 id（同 id 同字段 → 导入时合并到原类型，不新建、不改旧模板）
- 剔除 genanki 自带的 Default 牌组（id=1 会撞用户已重命名的默认牌组）
- 稳定 guid：同一 (deck, front) 重复导入是更新/跳过，不会堆重复卡
- 媒体：字段引用本地图片/音频时自动收集进包并重写为包内文件名
- genanki 缺失时自动 `pip install --target <cache>`（某些环境禁用 --user）
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media_util  # noqa: E402
import card_format  # noqa: E402

from pathlib import Path
import card_quality as quality
import card_render
import verify_apkg
from card_render import load_style, meta_html, ZOOM_SCRIPT, TYPE_CHIP, VALID_TYPES
from publish_files import publish


def deps_dir():
    if os.environ.get("ANKI_SKILL_DEPS"):
        return os.environ["ANKI_SKILL_DEPS"]
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        base = os.path.join(home, "Library", "Caches", "anki-card-generator")
    else:
        base = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.join(home, ".cache")),
                            "anki-card-generator")
    return os.path.join(base, "pydeps")


def ensure_genanki():
    target = deps_dir()
    sys.path.insert(0, target)
    try:
        import genanki  # noqa: F401
        return target
    except ImportError:
        pass
    os.makedirs(target, exist_ok=True)
    cmd = [sys.executable, "-m", "pip", "install", "--quiet", "--target", target, "genanki"]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:  # --user 被禁、代理、离线都会落到这里
        raise SystemExit(
            "genanki 安装失败，请手动执行：\n  " + " ".join(cmd) +
            "\nstderr:\n" + (e.stderr or "")[-800:]
        )
    import importlib
    importlib.invalidate_caches()
    sys.path.insert(0, target)
    try:
        import genanki  # noqa: F401
    except ImportError:
        raise SystemExit(
            "genanki 已安装到 %s 但仍无法导入。请手动验证：\n"
            "  PYTHONPATH=%s %s -c \"import genanki;print(genanki.__file__)\"" % (target, target, sys.executable)
        )
    return target


def find_missing_parents(deck_names):
    """返回分层牌组里缺失的父牌组名（Anki 主界面靠父级渲染牌组树）。"""
    present = set(deck_names)
    missing = []
    for name in deck_names:
        parts = str(name).split("::")
        for i in range(1, len(parts)):
            parent = "::".join(parts[:i])
            if parent not in present and parent not in missing:
                missing.append(parent)
    return missing


def ensure_parent_decks(decks, leaf_id, leaf_name, reserved=()):
    """为 `::` 分层的牌组补齐各级父牌组条目。

    genanki 只写完整名（如 `本体论笔记::第3章 …`）一个 deck，Anki 导入后
    decks 表里没有父级，主界面牌组树整支不显示（卡片实际已入库）。
    这里在出包阶段就补上父级，父 id 用稳定哈希，重复出包不会漂移。
    返回补建的父牌组名列表。
    """
    if "::" not in leaf_name:
        return []
    parts = leaf_name.split("::")
    template = decks.get(str(leaf_id)) or next(iter(decks.values()), {})
    added = []
    for i in range(1, len(parts)):
        name = "::".join(parts[:i])
        if any(d.get("name") == name for d in decks.values()):
            continue
        did = int(hashlib.sha1(name.encode("utf-8")).hexdigest()[:12], 16) % (10 ** 13)
        while str(did) in decks or did < 2 or did in reserved:
            did += 1
        parent = dict(template)
        parent.update({
            "id": did, "name": name, "usn": -1, "dyn": 0, "conf": 1,
            "desc": "", "mod": template.get("mod", 1425278051),
        })
        for k in ("newToday", "revToday", "lrnToday", "timeToday"):
            parent[k] = [0, 0]
        decks[str(did)] = parent
        added.append(name)
    return added


def slug(text):
    return hashlib.sha1(text.strip().encode("utf-8")).hexdigest()[:16]


def strip_to_text(html):
    """给 .tsv 用：去标签，图片留 [图] 占位。"""
    html = media_util.MD_IMG.sub("[图]", html)
    html = media_util.IMG_TAG.sub("[图]", html)
    html = re.sub(r"<hr\s+id=answer>|<div class=\"divider\"><span>答案</span></div>", "\n", html)
    html = html.replace("<br>", "\n").replace("<br/>", "\n")
    return re.sub(r"<[^>]+>", "", html).strip()


def note_guid(c, deck):
    import genanki
    if c.get("_explicit_guid"):
        return c["_explicit_guid"]
    if c["type"] == "cloze":
        return genanki.guid_for(deck, "cloze", c["_guid"])
    return genanki.guid_for(deck, c["_guid"])


def build(cards_path, out_path, tsv_path=None, with_source=True, with_media=True,
          dry_run=False, style=None, stamp_time=True, require_media=True):
    if dry_run:
        sys.path.insert(0, deps_dir())
    else:
        ensure_genanki()
    import genanki

    cards_path = os.path.abspath(cards_path)
    if not dry_run and any(p and Path(p).resolve() == Path(cards_path).resolve() for p in (out_path, tsv_path)):
        raise ValueError("输出路径与输入清单冲突")
    base_dir = os.path.dirname(cards_path)
    with open(cards_path, encoding="utf-8") as f:
        cfg = json.load(f)

    deck_name = cfg["deck"]
    cards = cfg["cards"]
    model_cfg = cfg.get("model", {})
    fields = model_cfg.get("fields", ["正面", "背面"])
    if len(fields) != 2:
        raise SystemExit("问答模型只支持两字段（正面/背面）")

    style = style or cfg.get("style") or card_format.default_style()
    reserved = quality.validate_config(cfg)
    if not cards:
        raise ValueError("不能交付空包")
    css, qa, cloze, style_meta = card_render.templates(cfg, style)
    cloze_cfg = cfg.get("cloze_model") or {}
    cloze_fields = cloze_cfg.get("fields", ["Text", "Extra"])
    has_cloze = any((c.get("type") or "qa") == "cloze" for c in cards)

    model = genanki.Model(
        int(model_cfg.get("id", 1800000000001)),
        model_cfg.get("name", "全栈交付·问答"),
        fields=[{"name": n} for n in fields],
        templates=[{"name": "卡片1", "qfmt": qa[0] + ZOOM_SCRIPT, "afmt": qa[1] + ZOOM_SCRIPT}],
        css=css,
    )
    cloze_model = None
    if has_cloze:
        qq, aa = (x + ZOOM_SCRIPT for x in cloze)
        cloze_model = genanki.Model(
            int(cloze_cfg.get("id", 1800000000002)),
            cloze_cfg.get("name", deck_name + "·填空"),
            model_type=genanki.Model.CLOZE,
            fields=[{"name": n} for n in cloze_fields],
            templates=[{"name": "填空", "qfmt": qq, "afmt": aa}],
            css=css,
        )

    prepared, sources, missing, stamp_at = card_render.prepare(cfg, base_dir, with_source, with_media, stamp_time)
    if missing and require_media and not dry_run:
        raise SystemExit("缺少媒体，已中止出包：" + ", ".join(missing))

    # ---- 牌组注册表：父牌组 + cfg.decks 声明的子牌组；卡级 deck 决定路由 ----
    deck_ids = {deck_name: int(cfg.get("deck_id", 1800000000003))}
    for d in cfg.get("decks") or []:
        if isinstance(d, dict) and d.get("name") and d.get("id") is not None:
            deck_ids[d["name"]] = int(d["id"])
    deck_objs = {name: genanki.Deck(did, name) for name, did in deck_ids.items()}

    def effective_deck(card):
        name = (card.get("deck") or deck_name or "").strip() or deck_name
        if name != deck_name and not name.startswith(deck_name + "::"):
            raise ValueError("卡片不属于目标牌组 " + name)
        if name not in deck_objs:
            # 手写 cards.json 直接给了未声明的牌组名：用稳定哈希 id 补注册，
            # 同名牌组重复出包 id 不漂移；正式流程应由 plan_cards merge 分配 id。
            did = int(hashlib.sha1(name.encode("utf-8")).hexdigest()[:12], 16) % (10 ** 13)
            taken = set(deck_ids.values()) | reserved | {0, 1}
            while did in taken:
                did += 1
            deck_ids[name] = did
            deck_objs[name] = genanki.Deck(did, name)
        return name

    guids = set()
    counts = {}
    per_deck = {}
    for c in prepared:
        typ = c.get("type") or "qa"
        counts[typ] = counts.get(typ, 0) + 1
        eff_name = effective_deck(c)
        guid = note_guid(c, eff_name)
        if guid in guids:
            raise ValueError("重复 GUID " + guid)
        guids.add(guid)
        eff_deck = deck_objs[eff_name]
        per_deck[eff_name] = per_deck.get(eff_name, 0) + 1
        tags = list(c.get("tags") or [])
        if typ == "judge" and "判断题" not in tags:
            tags.append("判断题")
        if typ == "mcq" and "选择题" not in tags:
            tags.append("选择题")
        if typ == "cloze":
            eff_deck.add_note(genanki.Note(
                model=cloze_model,
                fields=[c["text"], c["extra"]],
                tags=tags,
                # guid 必须用「该卡实际所在牌组名」：子牌组卡的 deck 参与 guid 哈希；
                # 无 deck 字段时 eff_name==deck_name，与旧公式逐字节一致。
                guid=guid,
            ))
        else:
            eff_deck.add_note(genanki.Note(
                model=model,
                fields=[c["front"], c["back"]],
                tags=tags,
                guid=guid,
            ))

    if dry_run:
        return {"dry_run": True, "deck": deck_name, "decks": list(deck_objs),
                "cards": len(cards), "type_counts": counts, "cards_by_deck": per_deck,
                "fields": fields, "style": style_meta.get("key"),
                "model_id": model.model_id, "media_files": sorted(sources.values()),
                "missing_media": missing, "generated_at": stamp_at}

    tmpdir = tempfile.mkdtemp(prefix="anki-build-")
    try:
        media_paths = media_util.stage_media(sources, os.path.join(tmpdir, "media")) if sources else []
        raw = os.path.join(tmpdir, "raw.apkg")
        genanki.Package(list(deck_objs.values()), media_files=media_paths).write_to_file(raw)

        # 去掉 genanki 固定写入的 Default 牌组
        unpack = os.path.join(tmpdir, "unpack")
        os.makedirs(unpack)
        with zipfile.ZipFile(raw) as z:
            z.extractall(unpack)
        db = os.path.join(unpack, "collection.anki2")
        conn = sqlite3.connect(db)
        conn.create_collation("unicase",
                              lambda a, b: (a.casefold() > b.casefold()) - (a.casefold() < b.casefold()))
        cur = conn.cursor()
        try:
            row = cur.execute("select decks from col").fetchone()
        except sqlite3.OperationalError:
            row = None
        parent_decks = []
        if row and row[0]:
            decks = json.loads(row[0])
            # 只剔除 genanki 固定写入的 Default（id=1）；父+全部子牌组都要保留，
            # 旧逻辑「只留主 deck_id」会把多子牌组包里的子级误删。
            for k in list(decks):
                if k == "1" or (decks[k] or {}).get("name") == "Default":
                    decks.pop(k)
            existing_names = {d.get("name") for d in decks.values()}
            for name, did in deck_ids.items():
                for pname in ensure_parent_decks(decks, did, name, reserved):
                    if pname not in parent_decks and pname not in existing_names:
                        parent_decks.append(pname)
            cur.execute("update col set decks=?", (json.dumps(decks, ensure_ascii=False),))
            conn.commit()
        conn.close()

        package = Path(tmpdir, "ready.apkg")
        # 重新打包必须带上全部条目：媒体按数字序号独立存放，漏了就是「缺失媒体文件」
        with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as z:
            for root, _, files in os.walk(unpack):
                for fn in sorted(files):
                    full = os.path.join(root, fn)
                    z.write(full, os.path.relpath(full, unpack))
        checked = verify_apkg.verify(str(package), expect_cards=len(cards), deck=deck_name)
        if not checked["ok"] or checked.get("cards_by_deck") != per_deck:
            raise ValueError("包体检失败，保留旧包：" + str(checked["problems"] or "路由不一致"))
        result = validate(str(package), expected_decks=list(deck_objs))
        result["apkg"] = str(out_path)
        files = [(package, Path(out_path))]
        if tsv_path:
            table = Path(tmpdir, "ready.tsv")
            with table.open("w", encoding="utf-8") as f:
                for c in prepared:
                    front, back = card_render.field_pair(c)
                    if c["type"] == "cloze":
                        raw_answer = quality.CLOZE.search(front)[1].partition("::")[0]
                        front = quality.CLOZE.sub("[…]", front)
                        back = raw_answer + " " + back
                    values = [strip_to_text(front), strip_to_text(back), " ".join(c.get("tags") or [])]
                    f.write("\t".join(re.sub(r"[\t\r\n]+", " ", v) for v in values) + "\n")
            files.append((table, Path(tsv_path)))
        publish(files)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    result["media"]["missing"] = missing
    result["type_counts"] = counts
    result["cards_by_deck"] = per_deck
    result["style"] = style_meta.get("key")
    result["generated_at"] = stamp_at
    result["parent_decks_added"] = parent_decks
    if missing:
        result["warning"] = "有 %d 个媒体引用没找到本地文件，导入后会缺图：%s" % (
            len(missing), ", ".join(missing[:5]))
    return result


def validate(apkg_path, expected_decks=None):
    tmpdir = tempfile.mkdtemp(prefix="anki-check-")
    try:
        with zipfile.ZipFile(apkg_path) as z:
            names = set(z.namelist())
            z.extractall(tmpdir)
        conn = sqlite3.connect(os.path.join(tmpdir, "collection.anki2"))
        cur = conn.cursor()
        models = json.loads(cur.execute("select models from col").fetchone()[0])
        decks = json.loads(cur.execute("select decks from col").fetchone()[0])
        notes = cur.execute("select count(*) from notes").fetchone()[0]
        cards = cur.execute("select count(*) from cards").fetchone()[0]
        bad, abs_refs = 0, 0
        model_info = {}
        for mid, m in models.items():
            model_info[str(mid)] = {"name": m["name"], "fields": [f["name"] for f in m["flds"]],
                                    "css_has_img": bool(__import__("re").search(r"img\s*\{", m.get("css") or ""))}
        by_model = {k: 0 for k in model_info}
        for flds, mid in cur.execute("select flds, mid from notes"):
            mi = model_info.get(str(mid))
            if not mi or len(flds.split("\x1f")) != len(mi["fields"]):
                bad += 1
            else:
                by_model[str(mid)] += 1
            if media_util.find_absolute_refs(flds):
                abs_refs += 1
        used_dids = {r[0] for r in cur.execute("select distinct did from cards")}
        conn.close()

        media_json = {}
        media_path = os.path.join(tmpdir, "media")
        if os.path.exists(media_path):
            try:
                media_json = json.loads(Path(media_path).read_text(encoding="utf-8") or "{}")
            except ValueError:
                media_json = {}
        files_ok = all(str(idx) in names for idx in media_json)

        deck_names = [d["name"] for d in decks.values()]
        missing_parents = find_missing_parents(deck_names)
        result = {
            "apkg": apkg_path,
            "bytes": os.path.getsize(apkg_path),
            "deck": deck_names,
            "missing_parent_decks": missing_parents,
            "models": model_info,
            "notes_by_model": by_model,
            "notes": notes,
            "cards": cards,
            "field_mismatch": bad,
            "absent_local_path": abs_refs,
            "media": {"count": len(media_json), "files": sorted(media_json.values()),
                      "in_package": files_ok},
        }
        non_default = [n for n in deck_names if n != "Default"]
        carrying = [decks[str(did)]["name"] for did in used_dids if str(did) in decks]
        result["decks_with_cards"] = carrying
        expected_set = set(expected_decks or [])
        unexpected = [n for n in carrying if expected_set and n not in expected_set]
        if bad or "Default" in deck_names or not carrying or unexpected:
            result["warning"] = (
                "包结构异常：存在 Default 残留/字段错位/没有承载卡片的牌组"
                + ("；出现未声明牌组：%s" % ", ".join(unexpected) if unexpected else ""))
        elif missing_parents:
            result["warning"] = "牌组层级不完整，缺少父牌组：%s（Anki 主界面将不显示）" % ", ".join(missing_parents)
        elif media_json and not files_ok:
            result["warning"] = "media 清单与包内文件不一致，导入会缺图"
        elif media_json and abs_refs:
            result["warning"] = "字段里仍有本地绝对路径，导入后会缺图"
        return result
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", required=True, help="cards.json 路径")
    ap.add_argument("--out", default=None, help="输出 .apkg（默认与 cards 同目录、用 deck 名）")
    ap.add_argument("--tsv", default=None, help="同时导出 .tsv")
    ap.add_argument("--style", default=None,
                    help="显示样式：classic/paper/cornell/code/dark；"
                         "不传则取 cards.json 的 style 或本机全局 config.json（默认 paper）")
    ap.add_argument("--no-stamp-time", action="store_true", help="不写入生成时间")
    ap.add_argument("--no-source", action="store_true", help="不追加出处行")
    ap.add_argument("--no-media", action="store_true", help="不打包图片/音频（只出纯文本卡）")
    ap.add_argument("--allow-missing-media", action="store_true",
                    help="配图缺失也照常出包（默认中止，避免静默丢图）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = json.loads(Path(args.cards).read_text(encoding="utf-8"))
    deck = cfg["deck"]
    safe_deck = deck.replace("::", "-").replace("/", "-")
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.cards)), f"{safe_deck}.apkg")
    tsv = args.tsv
    if tsv is None and not args.dry_run:
        tsv = os.path.splitext(out)[0] + ".tsv"

    result = build(args.cards, out, tsv, not args.no_source, not args.no_media, args.dry_run,
                   args.style, not args.no_stamp_time,
                   require_media=not args.allow_missing_media)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
