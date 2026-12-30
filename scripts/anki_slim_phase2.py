#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki_slim_phase2.py — notes 表瘦身二期：把笔记字段里的结构包装整体搬进模板 + 拆独立字段。

在一期（anki_slim_notes.py：typetag 上移 / 类名缩写 / alt 去重）基础上继续，四个独立变换：

  ① 题型徽标拆字段   字段开头的 <div class="t type-qa">问答题</div> →
                     新字段 题型码=qa / 题型名=问答题，模板改渲染
                     {{#题型名}}<div class="t type-{{题型码}}">{{题型名}}</div>{{/题型名}}。
                     徽标全类型统一时直接进模板（不加字段）。
  ② q 包裹上移       首字段 = <div class="q">正文</div>（整字段被包裹）→
                     模板 {{#正面}}<div class="q">{{正面}}</div>{{/正面}}。
  ③ a 包裹上移       末字段开头的答案包裹 → 模板 {{#背面}}<div class="?">{{背面}}</div>{{/背面}}。
  ④ meta 块拆字段    末字段结尾的信息条 <div class="?"><span…>…</span>…</div> →
                     新字段（值去掉"分类："等常量前缀），模板改渲染。

变换后渲染 DOM 与原来完全一致；校验器对每条笔记做"改写前后整卡渲染字符串相等"检查，
任何一条不等即放弃该类型。只动首字段和末字段，中间字段不碰。

安全设计：
  - 默认演练；--yes 改库（自动关 Anki、折叠 WAL、全量备份、抬 scm；VACUUM 另跑）。
  - 四个变换独立门控：任何一条笔记解析不过 → 该变换整类型放弃。
  - 模板里出现未知 Anki 标签 → 整类型放弃。
  - 新字段 config 复用该类型现有字段的 config blob。

用法：
  anki_slim_phase2.py                              # 演练
  anki_slim_phase2.py --yes                        # 执行（VACUUM 之后单独跑）
  anki_slim_phase2.py --report-json /tmp/p2.json   # 演练同时导出样例供对比报告
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anki_optimize import (  # noqa: E402
    DB_PATH, backup_collection, close_anki, fold_wal, human, open_conn,
    pick_backup_root, reopen_anki, make_snapshot, fail, ok, warn, bold, kv,
    rule, title,
)
from anki_slim_notes import pb_get, pb_replace, strip_tags  # noqa: E402

BADGE_RE = re.compile(r'^<div class="([\w-]+) type-([\w-]+)">([^<]{1,40})</div>')
SPAN_RE = re.compile(r'<span class="([\w-]+)">([^<]*)</span>')
META_TAIL_RE = re.compile(
    r'<div class="([\w-]+)">((?:<span class="[\w-]+">[^<]*</span>)+)</div>\s*$')
DIV_OPEN_RE = re.compile(r'<div(?=[\s>])[^>]*>')
DIV_TOKEN_RE = re.compile(r'<div(?=[\s>])[^>]*>|</div\s*>')
TOKEN_RE = re.compile(r"\{\{([^{}]+)\}\}")
SECTION_RE = re.compile(r"\{\{#(\w+)\}\}(.*?)\{\{/\1\}\}", re.S)
BADGE_FIELD_NAMES = ["题型码", "题型名"]


# ---------------------------------------------------------------- 结构解析

def div_block(s, start=0):
    """s[start:] 以 <div…> 开头时，返回 (inner, 关闭标签后的位置) 或 None。"""
    m = DIV_OPEN_RE.match(s, start)
    if not m:
        return None
    i = m.end()
    depth = 1
    pos = i
    n = len(s)
    while pos <= n:
        mo = DIV_TOKEN_RE.search(s, pos)
        if not mo:
            return None
        if mo.group(0).startswith("</"):
            depth -= 1
            if depth == 0:
                return s[i:mo.start()], mo.end()
        else:
            depth += 1
        pos = mo.end()
    return None


def parse_field0(f0):
    """返回 (badge, body, qbody)。badge=(cls, code, label) 或 None；
    body=徽标后的内容；qbody=整字段包裹的内文（None=无包裹）。"""
    badge = None
    body = f0
    m = BADGE_RE.match(body)
    if m:
        badge = m.groups()
        body = body[m.end():]
    qbody = None
    if body:
        blk = div_block(body)
        if blk and blk[1] == len(body):
            qbody = blk[0]
    return badge, body, qbody


def parse_field1(f1):
    """返回 (abody, main, meta)。abody=末字段开头包裹的内文（None=无包裹）；
    main=去掉结尾 meta 后的内容；meta=(div_cls, [(span_cls, value), …]) 或 None。"""
    meta = None
    main = f1
    m = META_TAIL_RE.search(f1)
    if m:
        meta = (m.group(1), SPAN_RE.findall(m.group(2)))
        main = f1[:m.start()]
    abody = None
    if main:
        blk = div_block(main)
        if blk and blk[1] == len(main):
            abody = blk[0]
    return abody, main, meta


def lcp(strings):
    if not strings:
        return ""
    p = strings[0]
    for s in strings[1:]:
        while p and not s.startswith(p):
            p = p[:-1]
        if not p:
            break
    return p


# ---------------------------------------------------------------- 渲染器（仅校验用）

def render(tpl, fmap, front=None):
    # 条件段可能嵌套（外层 {{#分类}} 内含 {{#分层}}），循环处理到不再有段为止
    for _depth in range(8):
        new = SECTION_RE.sub(lambda m: m.group(2) if fmap.get(m.group(1)) else "", tpl)
        if new == tpl:
            break
        tpl = new

    def ref(m):
        name = m.group(1)
        if name == "FrontSide":
            return front or ""
        if name.startswith("cloze:"):
            name = name[6:]
        return fmap.get(name, "")

    return TOKEN_RE.sub(ref, tpl)


# ---------------------------------------------------------------- 类型计划

class Plan2:
    def __init__(self, mid, name):
        self.mid = mid
        self.name = name
        self.notes = 0
        self.skip = None
        self.badge_mode = None        # None | "static" | "fields"
        self.badge_static = None      # (cls, code, label)
        self.badge_cls = None
        self.q_hoist = False
        self.q_cls = None
        self.a_hoist = False
        self.a_cls = None
        self.meta_split = False
        self.meta_div = None
        self.meta_spans = []          # [(span_cls, prefix)]
        self.meta_base = 0            # 前 meta_base 个槽无条件渲染
        self.meta_cond = None         # 条件渲染用的首个新字段名
        self.new_fields = []          # [(ord, name)]
        self.qfmt_old = None
        self.afmt_old = None
        self.qfmt_new = None
        self.afmt_new = None
        self.bytes_saved = 0
        self.changed = 0
        self.samples = []             # [(old_flds, new_flds)]


def build_plan2(conn):
    plans = []
    nts = conn.execute("select id, name, config from notetypes").fetchall()
    fld_rows = {}
    for ntid, ord_, name, cfg in conn.execute(
            "select ntid, ord, name, config from fields order by ntid, ord"):
        fld_rows.setdefault(ntid, []).append((ord_, name, cfg))
    tpl_map = {}
    for ntid, blob in conn.execute(
            "select ntid, config from templates order by ntid, ord"):
        tpl_map.setdefault(ntid, []).append(blob)
    counts = dict(conn.execute("select mid, count(*) from notes group by mid"))

    for mid, name, _cfg in nts:
        p = Plan2(mid, name)
        p.notes = counts.get(mid, 0)
        rows = conn.execute("select id, flds from notes where mid=?",
                            (mid,)).fetchall()
        if p.notes != len(rows):
            plans.append(p)
            continue
        fr = fld_rows.get(mid) or []
        blobs = tpl_map.get(mid) or []
        if not fr or len(fr) < 2 or len(blobs) != 1 or p.notes < 8:
            if p.notes >= 8:
                p.skip = "字段/模板结构不适用"
            plans.append(p)
            continue
        field_names = [r[1] for r in fr]
        f0name, f1name = field_names[0], field_names[-1]
        qfmt = (pb_get(blobs[0], 1) or b"").decode("utf-8", "ignore")
        afmt = (pb_get(blobs[0], 2) or b"").decode("utf-8", "ignore")
        p.qfmt_old = qfmt
        p.afmt_old = afmt

        # ---- 模板标签白名单 ----
        known = {"FrontSide"} | set(field_names) | {"cloze:" + n for n in field_names}
        bad = {t for t in TOKEN_RE.findall(qfmt + "\x00" + afmt) if t not in known}
        if bad:
            p.skip = "模板含未知标签: %s" % ",".join(sorted(bad))[:50]
            plans.append(p)
            continue

        # ---- 逐条解析 ----
        parsed = []
        for _nid, flds in rows:
            parts = flds.split("\x1f")
            f0 = parts[0] if parts else ""
            f1 = parts[-1] if len(parts) >= 2 else ""
            parsed.append((parse_field0(f0), parse_field1(f1), parts))

        # ① 徽标
        badges = [pr[0][0] for pr in parsed]
        present = [b for b in badges if b]
        if present and len(set(present)) == 1:
            p.badge_mode = "static"
            p.badge_static = present[0]
        elif present:
            p.badge_mode = "fields"
            p.badge_cls = {b[0] for b in present}
            if len(p.badge_cls) != 1:
                p.badge_mode = None

        # ② q 包裹
        qcls = set()
        q_ok = True
        q_wrapped = 0
        for (b, body, qb), _p1, _parts in parsed:
            if body and qb is None:
                q_ok = False          # 有裸内容但没有整段包裹
            if qb is not None:
                q_wrapped += 1
                mm = re.match(r'<div class="([\w-]+)"', "<div" + body.split(">", 1)[0].split("<div", 1)[-1] + ">") if False else None
        # q 类名统一性：重新从 body 提取
        qcls = set()
        for (b, body, qb), _p1, _parts in parsed:
            if qb is None:
                continue
            m = DIV_OPEN_RE.match(body)
            cm = re.search(r'class="([\w-]+)"', m.group(0)) if m else None
            qcls.add(cm.group(1) if cm else "?")
        p.q_hoist = q_ok and q_wrapped > 0 and len(qcls) == 1
        if p.q_hoist:
            p.q_cls = qcls.pop()

        # ③ a 包裹 / ④ meta
        acls = set()
        a_ok = True
        a_wrapped = 0
        metas = []
        for _p0, (ab, main, meta), _parts in parsed:
            if meta:
                metas.append(meta)
            if main and ab is None:
                a_ok = False
            if ab is not None:
                a_wrapped += 1
                m = DIV_OPEN_RE.match(main)
                cm = re.search(r'class="([\w-]+)"', m.group(0)) if m else None
                acls.add(cm.group(1) if cm else "?")
        p.a_hoist = a_ok and a_wrapped > 0 and len(acls) == 1
        if p.a_hoist:
            p.a_cls = acls.pop()

        if metas:
            divs = {m[0] for m in metas}
            max_len = max(len(m[1]) for m in metas)
            slot_classes = []
            classes_ok = len(divs) == 1
            for i in range(max_len):
                cs = {m[1][i][0] for m in metas if len(m[1]) > i}
                if len(cs) != 1:
                    classes_ok = False
                    break
                slot_classes.append(cs.pop())
            if classes_ok:
                base_len = min(len(m[1]) for m in metas)
                prefixes = []
                okm = True
                for i in range(max_len):
                    vals = [m[1][i][1] for m in metas if len(m[1]) > i]
                    if i >= base_len:
                        # 可选槽：存整值、不剥前缀（前缀可能就是全部内容，
                        # 剥掉后为空会导致条件段整段消失）
                        prefixes.append("")
                        continue
                    pre = lcp(vals)
                    # 常量前缀必须短且不含 ASCII 字母数字（防止把"生成：2026-12-"
                    # 这类带日期的 LCP 误剥进模板）
                    if pre and (len(pre) > 6
                                or any(ch.isascii() and ch.isalnum()
                                       for ch in pre)):
                        pre = ""
                    if i == 0 and any(v[len(pre):] == "" for v in vals):
                        okm = False
                    prefixes.append(pre)
                if okm:
                    p.meta_split = True
                    p.meta_div = divs.pop()
                    p.meta_spans = list(zip(slot_classes, prefixes))
                    p.meta_base = base_len

        # ---- 新字段命名与冲突 ----
        add = []
        if p.badge_mode == "fields":
            add += BADGE_FIELD_NAMES
        meta_names = []
        if p.meta_split:
            pre3 = len(p.meta_spans) >= 3 and all(pre for _c, pre in p.meta_spans[:3])
            if len(p.meta_spans) == 3 and pre3:
                meta_names = ["分类", "时间", "来源"]
            elif len(p.meta_spans) == 4 and pre3 and p.meta_spans[3][0] == "layer":
                meta_names = ["分类", "时间", "来源", "分层"]
            else:
                meta_names = ["元信息%d" % (i + 1) for i in range(len(p.meta_spans))]
            add += meta_names
        collide = [n for n in add if n in field_names]
        if collide:
            if any(n in BADGE_FIELD_NAMES for n in collide):
                p.badge_mode = None
            if any(n in meta_names for n in collide):
                p.meta_split = False
            add = [n for n in add if n not in collide]
            meta_names = [n for n in meta_names if n not in collide]
        p.new_fields = [(len(field_names) + i, n) for i, n in enumerate(add)]
        if p.meta_split and meta_names:
            p.meta_cond = meta_names[0]

        # ---- 新模板 ----
        mtok = TOKEN_RE.search(qfmt)
        ref0 = mtok.group(1) if mtok else None
        if not mtok or ref0 not in (f0name, "cloze:" + f0name) \
                or qfmt.count("{{" + ref0 + "}}") != 1:
            p.skip = p.skip or "qfmt 首引用不是首字段"
            plans.append(p)
            continue
        parts = [qfmt[:mtok.start()]]
        if p.badge_mode == "fields":
            L = p.badge_cls.copy().pop() if p.badge_cls else "t"
            parts.append('{{#题型名}}<div class="%s type-{{题型码}}">'
                         '{{题型名}}</div>{{/题型名}}' % L)
        elif p.badge_mode == "static":
            c, code, label = p.badge_static
            parts.append('<div class="%s type-%s">%s</div>' % (c, code, label))
        if p.q_hoist:
            parts.append('{{#%s}}<div class="%s">{{%s}}</div>{{/%s}}'
                         % (f0name, p.q_cls, ref0, f0name))
        if not p.q_hoist:
            parts.append("{{%s}}" % ref0)    # q_hoist 时包裹段内已渲染 ref
        parts.append(qfmt[mtok.end():])          # REST（script 等）不能丢
        p.qfmt_new = "".join(parts)

        refs1 = [m for m in TOKEN_RE.finditer(afmt)
                 if m.group(1) in (f1name, "cloze:" + f1name)]
        if len(refs1) != 1:
            p.skip = p.skip or "afmt 末字段引用不唯一"
            plans.append(p)
            continue
        am = refs1[0]
        aparts = [afmt[:am.start()]]
        if p.q_hoist:
            # afmt 里对首字段的其他引用（如答案面复述问题 {{cloze:Text}}）
            # 也要套上与 qfmt 相同的 q 包裹段
            aparts[0] = TOKEN_RE.sub(
                lambda m: ('{{#%s}}<div class="%s">{{%s}}</div>{{/%s}}'
                           % (f0name, p.q_cls, m.group(1), f0name))
                if m.group(1) in (f0name, "cloze:" + f0name) else m.group(0),
                aparts[0])
        if p.a_hoist:
            aparts.append('{{#%s}}<div class="%s">{{%s}}</div>{{/%s}}'
                          % (f1name, p.a_cls, am.group(1), f1name))
        else:
            aparts.append(am.group(0))
        if p.meta_split:
            spans_html = ""
            for i, ((c, pre), fname) in enumerate(zip(p.meta_spans, meta_names)):
                if i >= p.meta_base:
                    span = '<span class="%s">{{%s}}</span>' % (c, fname)
                    spans_html += '{{#%s}}%s{{/%s}}' % (fname, span, fname)
                else:
                    spans_html += '<span class="%s">%s{{%s}}</span>' % (c, pre, fname)
            aparts.append('{{#%s}}<div class="%s">%s</div>{{/%s}}'
                          % (p.meta_cond, p.meta_div, spans_html, p.meta_cond))
        aparts.append(afmt[am.end():])
        p.afmt_new = "".join(aparts)

        if not (p.badge_mode or p.q_hoist or p.a_hoist or p.meta_split):
            p.skip = p.skip or "无可应用变换"
        plans.append(p)
    return plans


# ---------------------------------------------------------------- 笔记改写

def transform_note(p, flds):
    """返回 (new_flds, saved_bytes) 或 None（结构不匹配，理论上门控后不会出现）。"""
    parts = flds.split("\x1f")
    f0 = parts[0] if parts else ""
    f1 = parts[-1] if len(parts) >= 2 else ""
    badge, body, qbody = parse_field0(f0)
    abody, main, meta = parse_field1(f1)
    if (body and qbody is None) or (main and abody is None):
        return None                     # q/a 门控内不该出现

    # ① 徽标：static / fields 都从字段里剥掉
    new_f0 = body
    # ② q 包裹
    if p.q_hoist and qbody is not None:
        new_f0 = qbody

    # ③④ 末字段
    new_f1 = main
    if p.a_hoist and abody is not None:
        new_f1 = abody

    append = []
    if p.badge_mode == "fields":
        if badge:
            append += [badge[1], badge[2]]
        else:
            append += ["", ""]
    if p.meta_split:
        for i, (c, pre) in enumerate(p.meta_spans):
            if meta and i < len(meta[1]):
                v = meta[1][i][1]
                append.append(v[len(pre):] if v.startswith(pre) else v)
            else:
                append.append("")
    parts[0] = new_f0
    parts[-1] = new_f1
    new_flds = "\x1f".join(parts + append)
    return new_flds, len(flds.encode("utf-8", "ignore")) - \
        len(new_flds.encode("utf-8", "ignore"))


def verify_type(p, items, field_names):
    """逐条校验整卡渲染等价。items = [(old_flds, new_flds, old_parts)]。
    返回 (checked, mismatch, sample)。"""
    new_names = list(field_names) + [n for _o, n in p.new_fields]
    checked = mismatch = 0
    sample = None
    for old_flds, new_flds, old_parts in items:
        old_f = dict(zip(field_names, old_parts))
        new_f = dict(zip(new_names, new_flds.split("\x1f")))
        rq_old = render(p.qfmt_old, old_f)
        rq_new = render(p.qfmt_new, new_f)
        ra_old = render(p.afmt_old, old_f, front=rq_old)
        ra_new = render(p.afmt_new, new_f, front=rq_new)
        if rq_old != rq_new or ra_old != ra_new:
            mismatch += 1
            if sample is None:
                sample = (rq_old[:300], rq_new[:300], ra_old[:300], ra_new[:300])
        checked += 1
    return checked, mismatch, sample


# ---------------------------------------------------------------- 汇总 / 执行

def collect(plans):
    """对每个计划做改写 + 校验，返回 (items_by_mid, 汇总)。"""
    summary = {"types": 0, "notes": 0, "saved": 0, "mismatch": 0, "checked": 0}
    items_by_mid = {}
    for p in plans:
        if p.skip or not (p.badge_mode or p.q_hoist or p.a_hoist or p.meta_split):
            continue
        rows = [(nid, flds) for nid, flds in
                p._conn.execute("select id, flds from notes where mid=?", (p.mid,))]
        items = []
        for nid, flds in rows:
            r = transform_note(p, flds)
            if r is None:
                continue
            new_flds, saved = r
            if saved > 0:
                items.append((nid, flds, new_flds, saved,
                              flds.split("\x1f")))
        field_names = p._field_names
        if p.badge_mode == "static" or p.badge_mode is None:
            pass
        checked, mism, _sample = verify_type(
            p, [(o, n, op) for _nid, o, n, _s, op in items], field_names)
        if mism:
            p.skip = "渲染校验 %d 条不等" % mism
            summary["mismatch"] += mism
            continue
        summary["types"] += 1
        summary["notes"] += len(items)
        summary["checked"] += checked
        p.changed = len(items)
        p.bytes_saved = sum(it[3] for it in items)
        summary["saved"] += p.bytes_saved
        items_by_mid[p.mid] = items
    return items_by_mid, summary


def print_plans(plans, summary):
    good = [p for p in plans if p.changed > 0]
    print()
    print(bold("可压缩类型 Top 20"))
    marks_desc = []
    for p in sorted(good, key=lambda x: -x.bytes_saved)[:20]:
        marks = []
        if p.badge_mode == "fields":
            marks.append("徽标拆字段")
        elif p.badge_mode == "static":
            marks.append("徽标进模板")
        if p.q_hoist:
            marks.append("q上移")
        if p.a_hoist:
            marks.append("a上移")
        if p.meta_split:
            marks.append("meta拆字段")
        print("  %-26s %7s 笔记  省 %7s  [%s]"
              % (p.name[:26], format(p.changed, ","), human(p.bytes_saved),
                 " ".join(marks)))
    skipped = [p for p in plans if p.skip]
    print()
    kv("改写类型", "%d 个" % summary["types"], 26)
    kv("改写笔记", format(summary["notes"], ","), 26)
    kv("渲染等价校验", "%s 条通过 / %d 条不等" % (format(summary["checked"], ","), summary["mismatch"]), 26)
    kv("预计可省", human(summary["saved"]), 26)
    if skipped:
        print()
        print(bold("跳过的类型（笔记数 Top 8）"))
        for p in sorted(skipped, key=lambda x: -x.notes)[:8]:
            if p.notes >= 8:
                print("  %-26s %7s 笔记  原因：%s"
                      % (p.name[:26], format(p.notes, ","), p.skip))


def run_apply(conn, plans, items_by_mid, now):
    fld_cfg_cache = {}
    t0 = time.time()
    changed_notes = changed_tpl = changed_nt = 0
    saved_total = 0
    for p in plans:
        items = items_by_mid.get(p.mid)
        if not items:
            continue
        # 新字段：复用该类型首字段的 config blob
        if p.new_fields:
            fcfg = conn.execute(
                "select config from fields where ntid=? order by ord limit 1",
                (p.mid,)).fetchone()[0]
            for ord_, fname in p.new_fields:
                conn.execute("insert into fields (ntid, ord, name, config) "
                             "values (?,?,?,?)", (p.mid, ord_, fname, fcfg))
        # 笔记
        updates = []
        for nid, old_flds, new_flds, saved, old_parts in items:
            newsfld = strip_tags(new_flds.split("\x1f")[0])
            newcsum = int(hashlib.sha1(newsfld.encode("utf-8")).hexdigest()[:8], 16)
            updates.append((new_flds, newsfld, newcsum, now, nid))
            saved_total += saved
        conn.executemany(
            "update notes set flds=?, sfld=?, csum=?, mod=?, usn=-1 where id=?",
            updates)
        changed_notes += len(updates)
        # 模板
        blob = conn.execute("select config from templates where ntid=?",
                            (p.mid,)).fetchone()[0]
        nb = pb_replace(blob, 1, p.qfmt_new.encode("utf-8"))
        nb = pb_replace(nb, 2, p.afmt_new.encode("utf-8"))
        if nb != blob:
            conn.execute("update templates set config=?, usn=-1, mtime_secs=? "
                         "where ntid=?", (nb, now, p.mid))
            changed_tpl += 1
        # notetypes usn/mtime
        conn.execute("update notetypes set usn=-1, mtime_secs=? where id=?",
                     (now, p.mid))
        changed_nt += 1
    return {"notes": changed_notes, "templates": changed_tpl,
            "notetypes": changed_nt, "saved": saved_total,
            "secs": time.time() - t0}


# ---------------------------------------------------------------- 入口

def main(argv=None):
    ap = argparse.ArgumentParser(description="notes 表瘦身二期（结构搬模板+拆字段）")
    ap.add_argument("--collection", default=DB_PATH)
    ap.add_argument("--yes", action="store_true", help="真实执行（默认演练）")
    ap.add_argument("--no-reopen", action="store_true")
    ap.add_argument("--report-json", help="导出样例与统计（JSON）")
    args = ap.parse_args(argv)
    db = args.collection
    real_db = os.path.abspath(db) == os.path.abspath(DB_PATH)

    title("Anki notes 表瘦身二期 %s" % ("· 执行" if args.yes else "· 演练"))
    kv("集合", db, 26)

    if args.yes and real_db:
        good, msg = close_anki()
        if not good:
            fail(msg); sys.exit(1)
        ok("Anki 已退出（%s）" % msg)

    workdir = None
    if not args.yes:
        workdir = tempfile.mkdtemp(prefix="ankip2_")
        db = make_snapshot(db if not real_db else DB_PATH, workdir)

    before = os.path.getsize(db)
    conn = open_conn(db)
    try:
        chk = conn.execute("pragma integrity_check").fetchone()[0]
        if chk != "ok":
            fail("完整性检查未通过：%s" % chk); sys.exit(1)
        plans = build_plan2(conn)
        for p in plans:
            p._conn = conn
            p._field_names = [r[0] for r in conn.execute(
                "select name from fields where ntid=? order by ord", (p.mid,))]
        items_by_mid, summary = collect(plans)
        print_plans(plans, summary)
        print()
        rule()

        if args.report_json:
            dump = {"summary": {k: v for k, v in summary.items()},
                    "types": [], "samples": []}
            for p in sorted((p for p in plans if p.changed > 0),
                            key=lambda x: -x.bytes_saved):
                dump["types"].append({
                    "name": p.name, "mid": p.mid, "changed": p.changed,
                    "saved": p.bytes_saved, "notes": p.notes,
                    "badge_mode": p.badge_mode, "q_hoist": p.q_hoist,
                    "a_hoist": p.a_hoist, "meta_split": p.meta_split,
                    "new_fields": [n for _o, n in p.new_fields]})
            for p in [x for x in plans if x.changed > 0][:3]:
                its = items_by_mid.get(p.mid) or []
                if its:
                    nid, o, n, _s, _op = its[0]
                    dump["samples"].append({
                        "type": p.name, "nid": nid,
                        "qfmt_old": p.qfmt_old, "qfmt_new": p.qfmt_new,
                        "afmt_old": p.afmt_old, "afmt_new": p.afmt_new,
                        "flds_old": o, "flds_new": n})
            with open(args.report_json, "w", encoding="utf-8") as f:
                json.dump(dump, f, ensure_ascii=False, indent=1)
            ok("样例已导出 → %s" % args.report_json)

        if not args.yes:
            print("演练结束（未改动任何数据）。确认无误后加 --yes 执行。")
            conn.close()
            return 0

        if real_db:
            dest, bsize = backup_collection(db, pick_backup_root())
        else:
            dest, bsize = backup_collection(db, tempfile.mkdtemp(prefix="ankip2-bak_"))
        ok("已备份 %s → %s" % (human(bsize), dest))
        now = int(time.time())
        res = run_apply(conn, plans, items_by_mid, now)
        conn.execute("update col set scm=?, mod=?", (int(time.time() * 1000), now))
        conn.commit()
        ok("改写 %s 条笔记 / %d 个模板 / 新增字段已插入，省 %s"
           % (format(res["notes"], ","), res["templates"], human(res["saved"])))
        ok("已抬 scm —— 下次同步走全量上传")
        chk = conn.execute("pragma integrity_check").fetchone()[0]
        ok("integrity_check = %s" % chk) if chk == "ok" else \
            fail("改写后完整性检查未通过（备份在 %s）：%s" % (dest, chk))
        if chk != "ok":
            sys.exit(1)
        conn.close()
        after = os.path.getsize(db)
        print()
        kv("主库", "%s → %s（VACUUM 前省 %s）"
           % (human(before), human(after), human(max(0, before - after))), 26)
        kv("备份", dest, 26)
        print()
        warn("VACUUM 未在本步执行 —— 请随后运行折叠+VACUUM 脚本，")
        warn("再在 Anki 里 工具→检查数据库、同步（全量上传）。")
        if real_db and not args.no_reopen:
            reopen_anki()
    finally:
        try:
            conn.close()
        except Exception:
            pass
        if workdir:
            shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main() or 0)
