#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki_restyle.py —— 把本机 Anki 全部「技能类」笔记类型统一成 paper-sheet 双卡片样式。

背景：2026-12-23 本机库已被手工换成 paper-sheet（暖纸底 + 题/答双白卡），但
  - 一部分填空类型只换了 CSS，模板仍是旧的（没有 .sheet 白卡包裹）；
  - MarginNote 导入类型（5 万+ 条）与 3 个默认小类型还是旧皮肤；
  - 技能源头 styles/paper 也还是旧版，重新 build_apkg --style paper 导入会把样式打回旧版。
本脚本把剩余类型一次补齐，并作为技能源头的一部分长期保留。

子命令（默认只读 / dry-run，任何写操作都要显式 --execute）：
  inventory           只读盘点 → 写 inventory.json / inventory.md 到 --out
  apply --execute     通过 AnkiConnect 改正在运行的库（先断点核对，不一致的模型跳过并报告）
  verify              改完后复核：所有有笔记类型 CSS/模板是否符合目标
  preview             用无头 Chrome 渲染每个「待改签名」的代表卡面（正/背），肉眼验收

用法：
  python3 anki_restyle.py inventory --out ../restyle-20261223
  python3 anki_restyle.py apply --dry-run
  python3 anki_restyle.py apply --execute
  python3 anki_restyle.py verify
  python3 anki_restyle.py preview --out ../restyle-20261223/preview
"""
import argparse
import collections
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import card_render  # noqa: E402

PAPER_CSS_PATH = os.path.join(SKILL, "styles", "paper", "style.css")
MN_CSS_PATH = os.path.join(SKILL, "styles", "margin-note", "style.css")
ZOOM_SCRIPT = card_render.ZOOM_SCRIPT
PAPER_MARK = "/* paper-sheet"
PAPER_SHA = "b5b7c2fd"  # paper-sheet · 全端阅读优化 v2 + AnkiHub 微调覆盖层（v1.35.0：fontQuestion=serif、qLineHeight=1.4、aLineHeight=1.5、codeLineHeight=1.4、metaFontPx=10、cardRadius=0）。
CHROME = os.path.expanduser(
    "~/Library/Caches/ms-playwright/chromium-1255/chrome-mac-arm64/"
    "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing")


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def paper_css():
    return _read(PAPER_CSS_PATH)


def mn_css():
    return _read(MN_CSS_PATH)


def sha8(s):
    return hashlib.sha1((s or "").encode("utf-8")).hexdigest()[:8]


# ---------------------------------------------------------------- 模板改写规则
def _strip_script(s):
    s = s or ""
    return re.sub(r"\s*<script>.*?</script>\s*", "", s, flags=re.S).strip()


def _with_script(body, script=True):
    body = body.strip()
    if not script:
        return body
    return body + "\n" + ZOOM_SCRIPT


_CLOZE_BADGE = '<div class="t type-cloze">填空题</div>'
# 注意：这一组（旧模板是裸 {{cloze:Text}}）的字段自带「填空题」标签，模板不能再补徽标，否则重复
_P1_Q = '<div class="sheet">{{cloze:Text}}</div>'
_P1_A = ('<div class="sheet">{{cloze:Text}}</div>\n'
         '<div class="sheet"><div class="divider"><span>答案</span></div>{{Extra}}</div>')
_DIV = '<div class="divider"><span>答案</span></div>'

# 精确匹配 (去脚本后的 q, a) → (新 q 正文, 新 a 正文)
# 这些签名来自 2026-12-23 对现库 27 个待处理类型的逐类比对；
# 不在表里的模板一律不动，交给「人工处理」清单。
REWRITES = {
    # 15 个旧填空：Q={{cloze:Text}}，A={{cloze:Text}}+divider+{{Extra}}
    ("{{cloze:Text}}", "{{cloze:Text}}%s{{Extra}}" % _DIV): (_P1_Q, _P1_A),
    # F10·填空：.q + hr#answer + .a + .src
    ('<div class="q">{{cloze:Text}}</div>',
     '<div class="q">{{cloze:Text}}</div>\n<hr id="answer">\n<div class="a">{{Extra}}</div>\n<div class="src">{{Source}}</div>'):
        ('<div class="sheet">%s{{cloze:Text}}</div>' % _CLOZE_BADGE,
         '<div class="sheet">{{cloze:Text}}</div>\n<div class="sheet">%s<div class="a">{{Extra}}</div><div class="src">{{Source}}</div></div>' % _DIV),
    # 全栈交付·填空题：kicker + back + foot
    ('<div class="kicker">✏️ 填空</div>{{cloze:Text}}',
     '<div class="kicker">✏️ 填空</div>{{cloze:Text}}<hr id="answer"><div class="back">{{Extra}}</div><div class="foot">📎 {{来源}}</div>'):
        ('<div class="sheet"><div class="kicker">✏️ 填空</div>{{cloze:Text}}</div>',
         '<div class="sheet"><div class="kicker">✏️ 填空</div>{{cloze:Text}}</div>\n<div class="sheet">%s<div class="back">{{Extra}}</div><div class="foot">📎 {{来源}}</div></div>' % _DIV),
    # 经营分析·完形填空：tagline + question + note/figure
    ('<div class="tagline">{{Tags}}</div><div class="question">{{cloze:Text}}</div>',
     '<div class="tagline">{{Tags}}</div><div class="question">{{cloze:Text}}</div><hr id="answer">{{#Extra}}<div class="note">{{Extra}}</div>{{/Extra}}{{#图示}}<div class="figure"><img src="{{图示}}"></div>{{/图示}}'):
        ('<div class="sheet"><div class="tagline">{{Tags}}</div><div class="question">{{cloze:Text}}</div></div>',
         '<div class="sheet"><div class="tagline">{{Tags}}</div><div class="question">{{cloze:Text}}</div></div>\n'
         '<div class="sheet">%s{{#Extra}}<div class="note">{{Extra}}</div>{{/Extra}}{{#图示}}<div class="figure"><img src="{{图示}}"></div>{{/图示}}</div>' % _DIV),
    # H5填空 / 前端PC-填空
    ("{{cloze:Text}}", "{{cloze:Text}}<hr id=answer>{{Extra}}"): (_P1_Q, _P1_A),
    # 管团队·填空卡：Deck + 填空文本 + 补充说明 + Tags
    ('<div class="deck-tag">{{Deck}}</div>\n<div class="q">{{cloze:填空文本}}</div>',
     '<div class="deck-tag">{{Deck}}</div>\n<div class="q">{{cloze:填空文本}}</div>\n<hr id="answer">\n<div class="a">{{补充说明}}</div>\n<div class="tags">{{Tags}}</div>'):
        ('<div class="sheet"><div class="deck-tag">{{Deck}}</div><div class="q">{{cloze:填空文本}}</div></div>',
         '<div class="sheet"><div class="deck-tag">{{Deck}}</div><div class="q">{{cloze:填空文本}}</div></div>\n'
         '<div class="sheet">%s<div class="a">{{补充说明}}</div><div class="tags">{{Tags}}</div></div>' % _DIV),
    # HTTP抓包实战·填空：typetag + q + meta(cat/date/src)
    ('<span class="typetag type-cloze">填空</span><div class="q">{{cloze:Text}}</div>',
     '<span class="typetag type-cloze">填空</span><div class="q">{{cloze:Text}}</div><hr id=answer><div class="a">{{Extra}}</div>'
     '<div class="meta"><span class="cat">分类：{{Category}}</span><span class="date">章节：{{Chapter}}</span><span class="src">来源：{{Source}}</span></div>'):
        ('<div class="sheet"><span class="typetag type-cloze">填空</span><div class="q">{{cloze:Text}}</div></div>',
         '<div class="sheet"><span class="typetag type-cloze">填空</span><div class="q">{{cloze:Text}}</div></div>\n'
         '<div class="sheet">%s<div class="a">{{Extra}}</div>'
         '<div class="meta"><span class="cat">分类：{{Category}}</span><span class="date">章节：{{Chapter}}</span><span class="src">来源：{{Source}}</span></div></div>' % _DIV),
    # 开发代表-填空题（默认小类型，q 带 meta）
    ('<div class="q">{{cloze:Text}}</div><div class="meta">分类：项目开发代表 ｜ 题型：填空题 ｜ 笔记生成时间：2026-12-04 16:03 ｜ 来源：工作区内部资料</div>',
     '{{FrontSide}}<hr id=answer><div class="exp">{{Extra}}</div>'):
        ('<div class="sheet">%s<div class="q">{{cloze:Text}}</div></div>' % _CLOZE_BADGE,
         '<div class="sheet">%s<div class="q">{{cloze:Text}}</div></div>\n'
         '<div class="sheet">%s<div class="a">{{Extra}}</div>'
         '<div class="meta">分类：项目开发代表 ｜ 题型：填空题 ｜ 笔记生成时间：2026-12-04 16:03 ｜ 来源：工作区内部资料</div></div>' % (_CLOZE_BADGE, _DIV)),
    # 前端AI-填空 / 默认·卡片·3（默认小类型）
    ('<div class="tag orange">填空题</div><div class="q">{{cloze:文本}}</div>',
     '{{FrontSide}}<hr id="answer">{{#补充}}<div class="note">💡 {{补充}}</div>{{/补充}}'):
        ('<div class="sheet">%s<div class="q">{{cloze:文本}}</div></div>' % _CLOZE_BADGE,
         '<div class="sheet">%s<div class="q">{{cloze:文本}}</div></div>\n'
         '<div class="sheet">%s{{#补充}}<div class="note">💡 {{补充}}</div>{{/补充}}</div>' % (_CLOZE_BADGE, _DIV)),
}



# 接口与流程·参考风格·问答 / 填空（零笔记，旧版带 Category/Chapter 的模板）
REWRITES.update({
    ('<div><span class="cat">{{Category}}</span><span class="chaptag">{{Chapter}}</span></div><div class="front">{{Front}}</div>',
     '<div><span class="cat">{{Category}}</span><span class="chaptag">{{Chapter}}</span></div><div class="front">{{Front}}</div><hr id="answer"><div class="back">{{Back}}</div><div class="src">{{Source}}</div>'):
        ('<div class="sheet"><div class="chaptag">{{Chapter}}</div><div class="front">{{Front}}</div></div>',
         '{{FrontSide}}\n<div class="sheet">%s<div class="back">{{Back}}</div>'
         '<div class="meta"><span class="cat">分类：{{Category}}</span><span class="src">来源：{{Source}}</span></div></div>' % _DIV),
    ('<div><span class="cat">{{Category}}</span><span class="chaptag">{{Chapter}}</span></div><div class="front">{{cloze:Text}}</div>',
     '<div><span class="cat">{{Category}}</span><span class="chaptag">{{Chapter}}</span></div>{{cloze:Text}}<hr id="answer"><div class="back">{{Extra}}</div><div class="src">{{Source}}</div>'):
        ('<div class="sheet"><div class="chaptag">{{Chapter}}</div>{{cloze:Text}}</div>',
         '<div class="sheet"><div class="chaptag">{{Chapter}}</div>{{cloze:Text}}</div>\n<div class="sheet">%s<div class="back">{{Extra}}</div>'
         '<div class="meta"><span class="cat">分类：{{Category}}</span><span class="src">来源：{{Source}}</span></div></div>' % _DIV),
    # 问答题（输入答案）：{{type:背面}} 必须同时留在正/背两面
    ('{{正面}}\n\n{{type:背面}}', '{{正面}}\n\n<hr id=answer>\n\n{{type:背面}}'):
        ('<div class="sheet">{{正面}}\n\n{{type:背面}}</div>',
         '<div class="sheet">{{正面}}\n\n<hr id=answer>\n\n{{type:背面}}</div>'),
})


def _fallback_rule(fields, q, a, name):
    """零笔记的技能类类型：模板太简单（只有 {{正面}}/{{Front}} 等），按字段名兜底。"""
    f = list(fields)
    q, a = q.strip(), a.strip()
    if "正面" in f and "背面" in f and re.fullmatch(r"\{\{正面\}\}", q):
        if "{{type:背面}}" in a:
            return ('<div class="sheet">{{正面}}</div>',
                    '{{FrontSide}}\n<div class="sheet">%s{{type:背面}}</div>' % _DIV)
        return ('<div class="sheet">{{正面}}</div>',
                "{{FrontSide}}\n<div class=\"sheet\">%s{{背面}}</div>" % _DIV)
    if "正面" in f and "背面" not in f and re.fullmatch(r"\{\{正面\}\}", q):
        return ('<div class="sheet">{{正面}}</div>', "{{FrontSide}}")
    if f == ["Front", "Back"] and re.fullmatch(r"(\{\{Front\}\}|<div class=\"front\">\{\{Front\}\}</div>)", q):
        return ('<div class="sheet">{{Front}}</div>',
                "{{FrontSide}}\n<div class=\"sheet\">%s{{Back}}</div>" % _DIV)
    if f == ["文本", "备注"] and "{{cloze:文本}}" in q:
        return ('<div class="sheet">%s{{cloze:文本}}</div>' % _CLOZE_BADGE,
                '<div class="sheet">{{cloze:文本}}</div>\n<div class="sheet">%s{{备注}}</div>' % _DIV)
    if f == ["文字", "背面额外"] and "{{cloze:文字}}" in q:
        return ('<div class="sheet">%s{{cloze:文字}}</div>' % _CLOZE_BADGE,
                '<div class="sheet">{{cloze:文字}}</div>\n<div class="sheet">%s{{背面额外}}</div>' % _DIV)
    if f == ["Text", "Extra"] and "{{cloze:Text}}" in q:
        return (_P1_Q, _P1_A)
    if f == ["Front", "Back", "MNLink"] or name.startswith("MarginNote"):
        return None  # 走 MN 皮肤
    return None


THIRD_PARTY = ("选择题", "Closet-r", "图片遮盖")


def _is_third_party(name, n_tpl):
    return (name.startswith("Kevin") or name.startswith("Anki·") or name in THIRD_PARTY
            or "同时生成翻转" in name or n_tpl > 1)


def classify(name, ntid, n_notes, fields, qfmt, afmt, css, n_templates=1):
    """返回 dict(action, style, new_q, new_a, reason)。
    action ∈ ok / css-only(mn) / css+tpl / skip-thirdparty / skip-manual / zero-ok
    """
    q_body, a_body = _strip_script(qfmt), _strip_script(afmt)
    is_paper_css = css.startswith(PAPER_MARK) and sha8(css) == PAPER_SHA
    is_mn = ("mbooks-highlight-txt" in qfmt) or ("MNLink" in fields) or name.startswith("MarginNote")
    has_sheet = ('class="sheet"' in qfmt) and ('class="sheet"' in afmt)
    if n_notes == 0:
        if is_mn:
            if css.strip() == mn_css().strip():
                return dict(action="zero-ok", reason="已达标（零笔记 MN 类型）")
            return dict(action="css-only", style="margin-note", reason="零笔记 MN 类型 → MN 皮肤")
        if _is_third_party(name, n_templates):
            return dict(action="skip-thirdparty", reason="第三方/多模板插件类型，不动")
        if is_paper_css and (has_sheet or ('class="sheet"' in qfmt and _strip_script(afmt) == "{{FrontSide}}")):
            return dict(action="zero-ok", reason="已达标（零笔记）")
        hit = REWRITES.get((q_body, a_body))
        if hit:
            return dict(action="css+tpl", style="paper", new_q=_with_script(hit[0]), new_a=_with_script(hit[1]),
                        reason="零笔记技能类型 → 规则改写")
        fb = _fallback_rule(fields, q_body, a_body, name)
        if fb:
            return dict(action="css+tpl", style="paper", new_q=_with_script(fb[0]), new_a=_with_script(fb[1]),
                        reason="零笔记技能类型 → 字段兜底改写")
        return dict(action="skip-manual", reason="零笔记且模板无法自动识别")
    # ------- 有笔记 -------
    if is_mn:
        if css.strip() == mn_css().strip() or (is_paper_css and has_sheet):
            return dict(action="ok")
        return dict(action="css-only", style="margin-note", reason="MarginNote 专用皮肤（.section 白卡），模板不动")
    if is_paper_css and (has_sheet or ('class="sheet"' in qfmt and _strip_script(afmt) == "{{FrontSide}}")):
        return dict(action="ok")
    if is_paper_css and not has_sheet:
        hit = REWRITES.get((q_body, a_body))
        if hit:
            return dict(action="tpl-only", style="paper", new_q=_with_script(hit[0]), new_a=_with_script(hit[1]),
                        reason="CSS 已是 paper-sheet，只补 .sheet 模板")
        return dict(action="skip-manual", reason="CSS 已达标但模板不在自动改写表")
    # CSS 不是 canonical paper-sheet
    hit = REWRITES.get((q_body, a_body))
    if hit:
        return dict(action="css+tpl", style="paper", new_q=_with_script(hit[0]), new_a=_with_script(hit[1]),
                    reason="CSS + 模板一起换")
    fb = _fallback_rule(fields, q_body, a_body, name)
    if fb:
        return dict(action="css+tpl", style="paper", new_q=_with_script(fb[0]), new_a=_with_script(fb[1]),
                    reason="字段兜底改写")
    if _is_third_party(name, 1):
        return dict(action="skip-thirdparty", reason="第三方插件类型，只换皮肤有风险，不动")
    return dict(action="skip-manual", reason="模板签名未知")


# ---------------------------------------------------------------- 读库（快照副本）
def snapshot_db(db_path):
    tmp = tempfile.mkdtemp(prefix="anki-restyle-")
    for suf in ("", "-wal", "-shm"):
        p = db_path + suf
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(tmp, "collection.anki2" + suf))
    return tmp, os.path.join(tmp, "collection.anki2")


def load_library(db_path):
    from anki_optimize import open_conn
    from anki_slim_notes import pb_get
    tmp, copy = snapshot_db(db_path)
    c = open_conn(copy)
    rows = c.execute("select id, name, config from notetypes order by name").fetchall()
    counts = dict(c.execute("select mid, count(*) from notes group by mid").fetchall())
    flds = collections.defaultdict(list)
    for ntid, o, name in c.execute("select ntid, ord, name from fields order by ntid, ord"):
        flds[ntid].append(name)
    tpls = collections.defaultdict(list)
    for ntid, o, cfg in c.execute("select ntid, ord, config from templates order by ntid, ord"):
        tpls[ntid].append(cfg)
    out = []
    for ntid, name, cfg in rows:
        css = (pb_get(cfg, 3) or b"").decode("utf-8", "ignore")
        t = tpls[ntid]
        q = (pb_get(t[0], 1) or b"").decode("utf-8", "ignore") if t else ""
        a = (pb_get(t[0], 2) or b"").decode("utf-8", "ignore") if t else ""
        out.append(dict(id=ntid, name=name, notes=counts.get(ntid, 0), fields=flds[ntid],
                        n_templates=len(t), qfmt=q, afmt=a, css=css))
    c.close()
    shutil.rmtree(tmp, ignore_errors=True)
    return out


def default_db():
    return os.path.expanduser("~/Library/Application Support/Anki2/账户 1/collection.anki2")


def build_inventory(lib):
    inv = []
    for t in lib:
        r = classify(t["name"], t["id"], t["notes"], t["fields"], t["qfmt"], t["afmt"], t["css"], t["n_templates"])
        item = dict(id=t["id"], name=t["name"], notes=t["notes"], fields=t["fields"],
                    templates=t["n_templates"], css_sha=sha8(t["css"]), css_len=len(t["css"]))
        item.update(r)
        inv.append(item)
    return inv


def cmd_inventory(args):
    lib = load_library(args.db)
    inv = build_inventory(lib)
    os.makedirs(args.out, exist_ok=True)
    groups = collections.Counter()
    notes = collections.Counter()
    for x in inv:
        key = x["action"] + ("/" + x["style"] if x.get("style") else "")
        groups[key] += 1
        notes[key] += x["notes"]
    with open(os.path.join(args.out, "inventory.json"), "w", encoding="utf-8") as f:
        json.dump({"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "total": len(inv),
                   "groups": dict(groups), "notes": dict(notes), "items": inv}, f, ensure_ascii=False, indent=1)
    lines = ["# Anki 笔记类型样式盘点（%s）" % time.strftime("%Y-%m-%d %H:%M"),
             "", "| 处置 | 类型数 | 笔记数 |", "|---|---|---|"]
    for k, v in groups.most_common():
        lines.append("| %s | %d | %d |" % (k, v, notes[k]))
    lines += ["", "## 待处理明细", "", "| 笔记 | 类型 | id | 处置 | 说明 |", "|---|---|---|---|---|"]
    for x in sorted(inv, key=lambda z: -z["notes"]):
        if x["action"] in ("ok", "zero-ok"):
            continue
        lines.append("| %d | %s | %s | %s | %s |" % (x["notes"], x["name"], x["id"], x["action"], x.get("reason", "")))
    with open(os.path.join(args.out, "inventory.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(json.dumps({"groups": groups, "notes": notes}, ensure_ascii=False, indent=1))
    return inv


# ---------------------------------------------------------------- AnkiConnect 执行
def _ac():
    import anki_import
    return anki_import


def cmd_apply(args):
    lib = load_library(args.db)
    inv = build_inventory(lib)
    todo = [x for x in inv if x["action"] in ("css-only", "tpl-only", "css+tpl")]
    ac = _ac()
    log = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "execute": bool(args.execute), "changes": [], "skipped": []}
    for x in todo:
        try:
            cur_css = ac.call("modelStyling", modelName=x["name"])["css"]
            cur_tpls = ac.call("modelTemplates", modelName=x["name"])
        except Exception as e:  # noqa: BLE001
            log["skipped"].append({"name": x["name"], "reason": "读不到：%s" % e})
            continue
        if len(cur_tpls) != 1:
            log["skipped"].append({"name": x["name"], "reason": "模板数=%d，仅支持单模板" % len(cur_tpls)})
            continue
        tname = next(iter(cur_tpls))
        cur_q, cur_a = cur_tpls[tname].get("Front", ""), cur_tpls[tname].get("Back", "")
        # 断点核对：活库必须还是盘点时的样子，否则跳过交给人工
        if sha8(cur_css) != x["css_sha"]:
            log["skipped"].append({"name": x["name"], "reason": "CSS 在盘点后已变化（%s ≠ %s）" % (sha8(cur_css), x["css_sha"])})
            continue
        # 防回写守护（2026-12-28）：当前 CSS 若带 AnkiHub 样式微调覆盖层（客户端保存的默认样式），
        # 本脚本不得用技能默认样式把它覆盖回旧参数；必须显式 --force 才放行。
        proposed_css = mn_css() if x.get("style") == "margin-note" else paper_css()
        if (
            "AnkiHub 样式微调层" in cur_css
            and sha8(cur_css) != sha8(proposed_css)
            and not getattr(args, "force", False)
        ):
            log["skipped"].append({
                "name": x["name"],
                "reason": "当前 CSS 含 AnkiHub 样式微调层（sha %s），技能默认样式（sha %s）会覆盖客户端默认样式；如确需覆盖请加 --force"
                          % (sha8(cur_css), sha8(proposed_css)),
            })
            continue
        item = {"name": x["name"], "id": x["id"], "notes": x["notes"], "action": x["action"]}
        try:
            # 先改模板再改 CSS：旧的填空模型背面是 {{FrontSide}} 不带 cloze，
            # Anki 在 updateModelStyling 时会校验模板合法性并拒绝，所以模板必须先换新
            if x["action"] in ("tpl-only", "css+tpl"):
                if not args.execute:
                    item["tpl"] = "→ %s / %s" % (x["new_q"].split("\n")[0][:60], x["new_a"].split("\n")[0][:60])
                else:
                    ac.call("updateModelTemplates", model={"name": x["name"], "templates": {
                        tname: {"Front": x["new_q"], "Back": x["new_a"]}}})
                    item["tpl"] = "updated"
            if x["action"] in ("css-only", "css+tpl"):
                new_css = mn_css() if x["style"] == "margin-note" else paper_css()
                if not args.execute:
                    item["css"] = "→ %s (%dB, sha %s)" % (x["style"], len(new_css), sha8(new_css))
                else:
                    ac.call("updateModelStyling", model={"name": x["name"], "css": new_css})
                    item["css"] = "updated sha %s" % sha8(new_css)
            log["changes"].append(item)
        except Exception as e:  # noqa: BLE001
            log["skipped"].append({"name": x["name"], "reason": "写入失败：%s" % e})
    os.makedirs(args.out, exist_ok=True)
    suffix = "apply" if args.execute else "dryrun"
    with open(os.path.join(args.out, "restyle-%s-%s.json" % (suffix, time.strftime("%Y%m%d-%H%M%S"))), "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    print(json.dumps({"changes": len(log["changes"]), "skipped": log["skipped"],
                      "notes": sum(c["notes"] for c in log["changes"]),
                      "execute": bool(args.execute)}, ensure_ascii=False, indent=1))


def cmd_verify(args):
    lib = load_library(args.db)
    inv = build_inventory(lib)
    bad = [x for x in inv if x["action"] in ("css-only", "tpl-only", "css+tpl", "skip-manual")]
    out = {"total": len(inv), "ok": sum(1 for x in inv if x["action"] in ("ok", "zero-ok")),
           "remaining": [{"name": x["name"], "notes": x["notes"], "action": x["action"], "reason": x.get("reason", "")}
                         for x in bad]}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return out


# ---------------------------------------------------------------- 渲染预览（无头 Chrome）
def _expand(tpl, fields, front_html=None, cloze=False, back=False):
    s = tpl
    s = re.sub(r"\s*<script>.*?</script>\s*", "", s, flags=re.S)
    if "{{FrontSide}}" in s:
        s = s.replace("{{FrontSide}}", front_html or "")
    # 条件块
    for _ in range(3):
        s = re.sub(r"\{\{#([^}]+)\}\}(.*?)\{\{/\1\}\}",
                   lambda m: _expand_inner(m.group(1), m.group(2), fields, cloze, back), s, flags=re.S)
    def sub_cloze(m):
        return _cloze_text(fields.get(m.group(1), ""), back)
    s = re.sub(r"\{\{cloze:([^}]+)\}\}", sub_cloze, s)
    s = re.sub(r"\{\{type:([^}]+)\}\}", lambda m: "[输入框] %s" % m.group(1), s)
    s = re.sub(r"\{\{([^#/}][^}]*)\}\}", lambda m: str(fields.get(m.group(1).strip(), "")), s)
    return s


def _expand_inner(key, body, fields, cloze, back):
    v = fields.get(key.strip(), "")
    if key.strip().startswith("cloze:"):
        v = fields.get(key.strip()[6:], "")
    return body if str(v).strip() else ""


def _cloze_text(txt, back):
    def rep(m):
        ans = m.group(2)
        if back:
            return '<span class="cloze">%s</span>' % ans
        return '<span class="cloze">[...]</span>'
    return re.sub(r"\{\{c(\d+)::(.*?)\}\}", rep, txt)


def _render_png(html, css, out_png, width=430, height=320):
    doc = ("<!doctype html><html><head><meta charset='utf-8'><style>%s\n"
           "body{margin:0;background:#f4f0e5}</style></head><body>%s</body></html>"
           % (css, html))
    tmp = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
    tmp.write(doc)
    tmp.close()
    try:
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=2", "--window-size=%d,%d" % (width, height),
                        "--screenshot=" + out_png, "file://" + tmp.name],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    finally:
        os.unlink(tmp.name)


def cmd_preview(args):
    """为每种「待改签名」取 1 条真实笔记渲染正/背（用目标 CSS + 目标模板）。"""
    from anki_slim_notes import pb_get
    lib = load_library(args.db)
    inv = build_inventory(lib)
    by_name = {t["name"]: t for t in lib}
    os.makedirs(args.out, exist_ok=True)
    # 去重按 (action, 旧q, 旧a)
    seen = {}
    for x in inv:
        if x["action"] not in ("css-only", "tpl-only", "css+tpl") or not x["notes"]:
            continue
        t = by_name[x["name"]]
        sig = (x["action"], _strip_script(t["qfmt"]), _strip_script(t["afmt"]))
        seen.setdefault(sig, x)
    # 取样本
    from anki_optimize import open_conn
    tmp, copy = snapshot_db(args.db)
    c = open_conn(copy)
    done = []
    for i, (sig, x) in enumerate(seen.items()):
        t = by_name[x["name"]]
        fnames = t["fields"]
        row = c.execute("select flds from notes where mid=? order by id desc limit 1", (t["id"],)).fetchone()
        if not row:
            # 选一条字段非空最多的
            best = None
            for (f,) in c.execute("select flds from notes where mid=? limit 60", (t["id"],)):
                parts = f.split("\x1f")
                if best is None or sum(len(p) for p in parts) > sum(len(p) for p in best):
                    best = parts
            parts = best
        else:
            parts = row[0].split("\x1f")
        fields = dict(zip(fnames, parts))
        old_q, old_a = t["qfmt"], t["afmt"]
        if x["action"] == "css-only":
            new_q, new_a = old_q, old_a
            css = mn_css()
        else:
            new_q, new_a = x["new_q"], x["new_a"]
            css = paper_css()
        try:
            fr = _expand(new_q, fields, cloze=("cloze:" in new_q), back=False)
            bk = _expand(new_a, fields, front_html=fr, cloze=("cloze:" in new_a), back=True)
        except Exception as e:  # noqa: BLE001
            print("expand fail", x["name"], e)
            continue
        tag = "mn" if x["action"] == "css-only" else "paper"
        fp = os.path.join(args.out, "%02d_%s_front.png" % (i, tag))
        bp = os.path.join(args.out, "%02d_%s_back.png" % (i, tag))
        _render_png('<div class="card">%s</div>' % fr, css, fp)
        _render_png('<div class="card">%s</div>' % bk, css, bp)
        done.append({"name": x["name"], "notes": x["notes"], "action": x["action"], "front": fp, "back": bp})
        print("rendered", i, x["name"], x["notes"])
    c.close()
    shutil.rmtree(tmp, ignore_errors=True)
    with open(os.path.join(args.out, "index.json"), "w", encoding="utf-8") as f:
        json.dump(done, f, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["inventory", "apply", "verify", "preview"])
    ap.add_argument("--db", default=default_db())
    ap.add_argument("--out", default=os.path.join(os.path.dirname(HERE), "..", "restyle-20261223"))
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--force", action="store_true", help="允许覆盖带 AnkiHub 样式微调层的类型 CSS（默认跳过并报告）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.cmd == "inventory":
        cmd_inventory(args)
    elif args.cmd == "apply":
        args.execute = bool(args.execute and not args.dry_run)
        cmd_apply(args)
    elif args.cmd == "verify":
        cmd_verify(args)
    elif args.cmd == "preview":
        cmd_preview(args)


if __name__ == "__main__":
    main()