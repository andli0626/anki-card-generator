#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki_slim_notes.py — 压缩 notes 表：把字段里的固定结构搬进卡片模板、缩短 class 名。

背景：build_apkg.py 生成的笔记每条都自带同样的结构 HTML——
  <div class="typetag type-qa">问答题</div><div class="q">…</div><div class="a">…</div>
  <div class="meta"><span class="cat">分类：X</span><span class="date">生成：Y</span><span class="src">来源：Z</span></div>
这些"包装字节"在 17 万条笔记里每条重复一遍，占 notes 表约 10+ MiB。

三个变换（渲染等价，正文一字不动）：
  T1 typetag 上移   类型徽标行（<div class="typetag type-qa">问答题</div>）在同一类型内
                    100% 相同 → 搬进模板 qfmt 开头，从每条笔记字段里删掉。
  T3 alt 去重       <img alt="X"> 紧跟 <span class="hint">X</span> 且文案完全相同 → 删 alt。
  T2 class 缩写     cat/date/src/meta/figure/hint/mbooks-* 等长类名 → 1~2 字符，
                    同步改写类型 CSS 与模板里的选择器。

安全设计：
  - 默认 dry-run 只报数字，--yes 才改库；改库前折叠 WAL + 全量备份。
  - T1 要求整类型所有笔记同前缀、模板 qfmt 以 {{字段}} 开头且该字段只引用一次，
    否则整类型跳过（宁可不省，也不错位）。
  - T2 候选短名不得与该类型 flds / CSS / 模板文本中的任何 token 冲突；
    类名若出现在模板 JS 里（querySelector 等）则跳过；CSS 有属性选择器则跳过。
  - 只动 flds 的固定包装、模板 qfmt 开头、CSS 选择器；sfld/csum 按新首字段重算。
  - 改完 integrity_check + 抬 scm 走全量上传。

用法：
  anki_slim_notes.py                          # 演练（默认，只报数字）
  anki_slim_notes.py --yes                    # 真实执行（自动关 Anki、备份、VACUUM）
  anki_slim_notes.py --collection /tmp/x.anki2 --no-reopen   # 拿副本演练
"""

import argparse
import hashlib
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anki_optimize import (  # noqa: E402
    ANKI_APP, DB_PATH, anki_pids, backup_collection, close_anki, fold_wal,
    human, open_conn, pick_backup_root, reopen_anki, make_snapshot, fail, ok,
    warn, bold, kv, rule, title, confirm,
)

# ---------------------------------------------------------------- protobuf

def _pb_varint(buf, i):
    v = 0; shift = 0
    while True:
        b = buf[i]; i += 1
        v |= (b & 0x7F) << shift; shift += 7
        if not b & 0x80:
            return v, i


def pb_iter(buf):
    """yield (field_no, wiretype, entry_start, value_start, value_end)"""
    i = 0; n = len(buf)
    while i < n:
        start = i
        key, i = _pb_varint(buf, i)
        f, wt = key >> 3, key & 7
        if wt == 2:
            ln, i = _pb_varint(buf, i)
            yield f, wt, start, i, i + ln
            i += ln
        elif wt == 0:
            _, j = _pb_varint(buf, i)
            yield f, wt, start, i, j
            i = j
        elif wt == 5:
            yield f, wt, start, i, i + 4
            i += 4
        elif wt == 1:
            yield f, wt, start, i, i + 8
            i += 8
        else:
            return


def _pb_len_entry(field_no, val):
    out = bytearray()
    key = (field_no << 3) | 2
    while True:
        b = key & 0x7F
        key >>= 7
        if key:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    ln = len(val)
    while True:
        b = ln & 0x7F
        ln >>= 7
        if ln:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    out += val
    return bytes(out)


def pb_replace(buf, field_no, new_val):
    """把 field_no（length-delimited）替换为 new_val；其余字段逐字节保留。"""
    out = []
    pos = 0
    replaced = False
    for f, wt, start, a, b in pb_iter(buf):
        if f == field_no and wt == 2:
            if not replaced:
                out.append(buf[pos:start])   # 前面的完整字段（不含本条 tag+len）
                out.append(_pb_len_entry(field_no, new_val))
                replaced = True
            pos = b                          # 跳过旧值，旧 tag+len 一并丢弃
    out.append(buf[pos:])
    if not replaced:
        out.append(_pb_len_entry(field_no, new_val))
    return b"".join(out)


def pb_get(buf, field_no):
    for f, wt, _s, a, b in pb_iter(buf):
        if f == field_no and wt == 2:
            return buf[a:b]
    return None


# ---------------------------------------------------------------- 变换定义

TYPETAG_RE = re.compile(r'^(<div class="typetag type-[a-z]+">[^<]{1,60}</div>)')
QFMT_REF_RE = re.compile(r'^\{\{(?:cloze:)?([^}]+)\}\}')
CLASS_ATTR_RE = re.compile(r'class="([^"]*)"')
CSS_TOKEN_RE = re.compile(r'\.([A-Za-z][\w-]*)')
TAG_RE = re.compile(r'<img\s[^>]*>|<[^>]+>')
LETTERS = "abcdefghijklmnopqrstuvwxyz"


def strip_tags(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip()


def slim_alt(flds):
    """T3：删除与紧随 hint span 文案完全相同的 img alt。"""
    saved = 0
    def repl(m):
        nonlocal saved
        tag, after = m.group(0), m.end()
        m2 = re.match(r'<span class="hint">([^<]*)</span>', flds[after:])
        m_alt = re.search(r'\s+alt="([^"<>]*)"', tag)
        if not (m2 and m_alt and m_alt.group(1) == m2.group(1)):
            return tag
        new_tag = tag[:m_alt.start()] + tag[m_alt.end():]
        saved += len(tag) - len(new_tag)
        return new_tag
    out = re.sub(r'<img\s[^>]*>', repl, flds)
    return out, saved


class TypePlan:
    def __init__(self, mid, name):
        self.mid = mid; self.name = name
        self.skip = None          # 跳过原因
        self.t2_skip = None       # T2 放弃原因（T1 可继续）
        self.prefix = None        # T1 hoisted html
        self.qfmt = None; self.afmt = None; self.css = None
        self.renames = {}         # T2 old class value -> new
        self.base_renames = {}    # T2 基础类名缩写（typetag→t），保留变体
        self.notes = 0
        self.alt_notes = 0        # T3 生效的笔记数
        self.t1_notes = 0
        self.bytes_saved = 0

    @property
    def eligible(self):
        return self.skip is None


def plan_type(conn, mid, name, field_names, tpl_qfmt, tpl_afmt, css, n_tpl):
    p = TypePlan(mid, name)
    rows = conn.execute("select id, flds, sfld, csum from notes where mid=?",
                        (mid,)).fetchall()
    p.notes = len(rows)
    if p.notes < 8:                     # 样本太少不折腾
        p.skip = "笔记数 < 8"
        return p, rows

    fld_tokens = set()
    for _nid, flds, _s, _c in rows:
        for v in CLASS_ATTR_RE.findall(flds):
            fld_tokens.update(v.split())
    tpl_text = tpl_qfmt + "\x00" + tpl_afmt
    tpl_tokens = set(t for v in CLASS_ATTR_RE.findall(tpl_text) for t in v.split())
    css_tokens = set(CSS_TOKEN_RE.findall(css))
    tpl_css_tokens = set(CSS_TOKEN_RE.findall(tpl_text))
    taken = fld_tokens | tpl_tokens | css_tokens | tpl_css_tokens

    # ---- T1: typetag 上移 ----
    prefix = None
    mref = QFMT_REF_RE.match(tpl_qfmt)
    if n_tpl != 1:
        p.skip = "多模板类型暂不处理"
    elif not mref:
        p.skip = "模板 qfmt 不以 {{字段}} 开头"
    else:
        token = mref.group(0)
        ref_field = mref.group(1)
        if ref_field != field_names[0]:
            p.skip = "qfmt 首引用不是第一个字段"
        elif tpl_qfmt.count(token) != 1:
            p.skip = "首字段在 qfmt 中被引用多次"
        else:
            for _nid, flds, _s, _c in rows:
                m = TYPETAG_RE.match(flds.split("\x1f")[0])
                if not m:
                    prefix = None; p.skip = "存在无 typetag 前缀的笔记"; break
                if prefix is None:
                    prefix = m.group(1)
                elif m.group(1) != prefix:
                    prefix = None; p.skip = "typetag 前缀不统一"; break
            if prefix:
                p.prefix = prefix

    # ---- T2: class 缩写 ----
    used = {}
    for _nid, flds, _s, _c in rows:
        for v in CLASS_ATTR_RE.findall(flds):
            used[v] = used.get(v, 0) + 1
    renames = {}
    base_renames = {}
    if re.search(r'\[\s*class[^\]]*\]', css + tpl_text):
        p.t2_skip = "CSS 含属性选择器"      # 放弃 T2，T1 照常
    else:
        # typetag 特例优先：只缩基础类名（.typetag → .t），保留 type-X 变体，
        # 这样同一类型里混搭多种题型徽标也能改写。
        if "typetag" in fld_tokens and "t" not in taken:
            tmp = CLASS_ATTR_RE.sub('""', tpl_text)
            tmp = re.sub(r'\.typetag(?![\w-])', '', tmp)
            if not re.search(r'\btypetag\b', tmp):
                base_renames["typetag"] = "t"
                taken.add("t")
        for val, cnt in sorted(used.items(), key=lambda x: -len(x[0]) * x[1]):
            toks = val.split()
            # 低频类（多为网页剪藏内容，可能被字段内嵌 JS 引用）一律不动
            if len(val) < 3 or val in renames or len(toks) != 1 or cnt < 50:
                continue
            # 类名不得出现在模板的 JS/其他上下文中
            tmp = CLASS_ATTR_RE.sub('""', tpl_text)
            tmp = re.sub(r'\.' + re.escape(val) + r'(?![\w-])', '', tmp)
            if re.search(r'\b%s\b' % re.escape(val), tmp):
                continue
            cand = next((c for c in LETTERS if c not in taken), None)
            if cand:
                renames[val] = cand; taken.add(cand)
        # 排除零收益项
        for val in list(renames):
            if len(val) - len(renames[val]) < 2:
                del renames[val]
    p.renames = renames
    p.base_renames = base_renames

    # 模板文本中的复合/单类选择器重写映射（css、qfmt、afmt 都要用）
    p.qfmt, p.afmt, p.css = tpl_qfmt, tpl_afmt, css
    return p, rows


def apply_text_renames(text, renames):
    """对文本做 class 属性值替换与 CSS 选择器替换。"""
    if not renames:
        return text
    # 先替换复合值（class="typetag type-qa" -> class="t"，选择器 .typetag.type-qa -> .t）
    for old, new in sorted(renames.items(), key=lambda x: -len(x[0])):
        text = text.replace('class="%s"' % old, 'class="%s"' % new)
        toks = old.split()
        if len(toks) == 2:
            sel = r'\.' + re.escape(toks[0]) + r'\.' + re.escape(toks[1]) + r'(?![\w-])'
            text = re.sub(sel, '.' + new, text)
    # 单 token 类的 CSS 选择器
    for old, new in renames.items():
        if " " not in old:
            text = re.sub(r'\.' + re.escape(old) + r'(?![\w-])',
                          '.' + new, text)
    return text


def apply_base_renames(text, base_renames):
    """基础类名缩写：class="typetag …" → class="t …"，选择器 .typetag → .t。"""
    for old, new in base_renames.items():
        text = text.replace('class="%s ' % old, 'class="%s ' % new)
        text = text.replace('class="%s"' % old, 'class="%s"' % new)
        text = re.sub(r'\.' + re.escape(old) + r'(?![\w-])', '.' + new, text)
    return text


def transform_flds(p, flds):
    """返回 (new_flds, sfld_changed, alt_saved, saved_bytes)。"""
    orig = flds
    if p.prefix:
        parts = flds.split("\x1f")
        f0 = parts[0]
        if f0.startswith(p.prefix):
            parts[0] = f0[len(p.prefix):]
            flds = "\x1f".join(parts)
    flds, alt_saved = slim_alt(flds)
    if p.renames:
        flds = apply_text_renames(flds, p.renames)
    if p.base_renames:
        flds = apply_base_renames(flds, p.base_renames)
    sfld_changed = strip_tags(flds.split("\x1f")[0]) != strip_tags(orig.split("\x1f")[0])
    saved = len(orig.encode("utf-8", "ignore")) - len(flds.encode("utf-8", "ignore"))
    return flds, sfld_changed, alt_saved, saved


# ---------------------------------------------------------------- 计划与执行

def build_plan(conn):
    plans = []
    nts = conn.execute("select id, name, config from notetypes").fetchall()
    flds_map = {}
    for ntid, _ord, name in conn.execute(
            "select ntid, ord, name from fields order by ntid, ord"):
        flds_map.setdefault(ntid, []).append(name)
    tpl_map = {}
    for ntid, _ord, blob in conn.execute(
            "select ntid, ord, config from templates order by ntid, ord"):
        tpl_map.setdefault(ntid, []).append(blob)
    for mid, name, cfg in nts:
        blobs = tpl_map.get(mid) or []
        qfmt = pb_get(blobs[0], 1).decode("utf-8", "ignore") if blobs else ""
        afmt = pb_get(blobs[0], 2).decode("utf-8", "ignore") if blobs else ""
        css = (pb_get(cfg, 3) or b"").decode("utf-8", "ignore")
        p, rows = plan_type(conn, mid, name, flds_map.get(mid, []),
                            qfmt, afmt, css, len(blobs))
        total_saved = 0; alt_notes = 0; t1_notes = 0
        for nid, flds, sfld, csum in rows:
            nflds, sfld_changed, alt_saved, saved = transform_flds(p, flds)
            if saved > 0:
                total_saved += saved
                if p.prefix and flds.split("\x1f")[0].startswith(p.prefix):
                    t1_notes += 1
                if alt_saved:
                    alt_notes += 1
        p.bytes_saved = total_saved
        p.alt_notes = alt_notes
        p.t1_notes = t1_notes
        plans.append((p, rows, blobs, cfg))
    return plans


def print_plan(plans, total_notes):
    good = [p for p, _r, _b, _c in plans if p.bytes_saved > 0]
    skipped = [p for p, _r, _b, _c in plans if p.skip and p.notes >= 8]
    print()
    print(bold("可压缩类型 Top 20"))
    for p in sorted(good, key=lambda x: -x.bytes_saved)[:20]:
        marks = []
        if p.prefix: marks.append("T1")
        if p.base_renames: marks.append("T2(typetag→t)")
        if p.renames: marks.append("T2(%s)" % ",".join(
            "%s→%s" % (k, v) for k, v in list(p.renames.items())[:6]))
        if p.alt_notes: marks.append("T3×%d" % p.alt_notes)
        print("  %-24s %7s 笔记  省 %7s  [%s]"
              % (p.name[:24], format(p.notes, ","), human(p.bytes_saved),
                 " ".join(marks)))
    total = sum(p.bytes_saved for p, _r, _b, _c in plans)
    t1 = sum(1 for p, _r, _b, _c in plans if p.prefix)
    print()
    kv("可压缩类型", "%d 个（typetag 上移 %d 个）" % (len(good), t1), 26)
    kv("预计可省", human(total), 26)
    if skipped:
        print()
        print(bold("跳过的类型（有笔记但不符合条件）Top 8"))
        for p in sorted(skipped, key=lambda x: -x.notes)[:8]:
            print("  %-24s %7s 笔记  原因：%s"
                  % (p.name[:24], format(p.notes, ","), p.skip))


def run_apply(conn, plans, now):
    t0 = time.time()
    changed_notes = 0; changed_tpl = 0; changed_nt = 0
    saved_total = 0
    for p, rows, blobs, cfg in plans:
        if p.bytes_saved <= 0 and not p.prefix and not p.renames:
            continue
        # 笔记
        updates = []
        for nid, flds, sfld, csum in rows:
            nflds, sfld_changed, alt_saved, saved = transform_flds(p, flds)
            if saved <= 0:
                continue
            if sfld_changed:
                newsfld = strip_tags(nflds.split("\x1f")[0])
                newcsum = int(hashlib.sha1(newsfld.encode("utf-8")).hexdigest()[:8], 16)
                updates.append((nflds, newsfld, newcsum, now, nid))
            else:
                updates.append((nflds, sfld, csum, now, nid))
            saved_total += saved
        if updates:
            conn.executemany(
                "update notes set flds=?, sfld=?, csum=?, mod=?, usn=-1 where id=?",
                updates)
            changed_notes += len(updates)
        # 模板：qfmt 上移 typetag + 类名改写
        for blob in blobs:
            nb = blob
            if p.prefix:
                q = pb_get(nb, 1).decode("utf-8", "ignore")
                nb = pb_replace(nb, 1, (p.prefix + q).encode("utf-8"))
            if p.renames or p.base_renames:
                for fno in (1, 2):
                    v = pb_get(nb, fno)
                    if v:
                        t = v.decode("utf-8", "ignore")
                        t = apply_text_renames(t, p.renames)
                        t = apply_base_renames(t, p.base_renames)
                        nb = pb_replace(nb, fno, t.encode("utf-8"))
            if nb != blob:
                conn.execute("update templates set config=?, usn=-1, mtime_secs=? "
                             "where ntid=? and config=?",
                             (nb, now, p.mid, blob))
                changed_tpl += 1
        # 类型 CSS
        if (p.renames or p.base_renames) and p.css:
            ncss = apply_text_renames(p.css, p.renames)
            ncss = apply_base_renames(ncss, p.base_renames)
            if ncss != p.css:
                conn.execute("update notetypes set config=?, usn=-1, mtime_secs=? "
                             "where id=?",
                             (pb_replace(cfg, 3, ncss.encode("utf-8")), now, p.mid))
                changed_nt += 1
    return {"notes": changed_notes, "templates": changed_tpl,
            "notetypes": changed_nt, "saved": saved_total,
            "secs": time.time() - t0}


# ---------------------------------------------------------------- 入口

def main(argv=None):
    ap = argparse.ArgumentParser(description="压缩 notes 表（结构上移/类名缩写）")
    ap.add_argument("--collection", default=DB_PATH)
    ap.add_argument("--yes", action="store_true", help="真实执行（默认演练）")
    ap.add_argument("--no-reopen", action="store_true")
    ap.add_argument("--no-vacuum", action="store_true")
    args = ap.parse_args(argv)
    db = args.collection
    real_db = os.path.abspath(db) == os.path.abspath(DB_PATH)

    title("Anki notes 表瘦身 %s" % ("· 演练" if not args.yes else "· 执行"))
    kv("集合", db, 26)

    if args.yes and real_db:
        good, msg = close_anki()
        if not good:
            fail(msg); sys.exit(1)
        ok("Anki 已退出（%s）" % msg)

    workdir = None
    if not args.yes:
        workdir = tempfile.mkdtemp(prefix="ankislim_")
        db = make_snapshot(db if not real_db else DB_PATH, workdir)

    before = os.path.getsize(db)
    conn = open_conn(db)
    try:
        chk = conn.execute("pragma integrity_check").fetchone()[0]
        if chk != "ok":
            fail("完整性检查未通过：%s" % chk); sys.exit(1)
        plans = build_plan(conn)
        print_plan(plans, None)
        total = sum(p.bytes_saved for p, _r, _b, _c in plans)
        print()
        rule()
        if not args.yes:
            print("演练结束（未改动任何数据）。确认无误后加 --yes 执行。")
            conn.close()
            return 0

        if real_db:
            dest, bsize = backup_collection(db, pick_backup_root())
        else:
            dest, bsize = backup_collection(db, tempfile.mkdtemp(prefix="ankislim-bak_"))
        ok("已备份 %s → %s" % (human(bsize), dest))
        now = int(time.time())
        res = run_apply(conn, plans, now)
        conn.execute("update col set scm=?, mod=?", (int(time.time() * 1000), now))
        conn.commit()
        ok("改写 %s 条笔记 / %d 个模板 / %d 个类型 CSS，省 %s"
           % (format(res["notes"], ","), res["templates"], res["notetypes"],
              human(res["saved"])))
        ok("已抬 scm —— 下次同步走全量上传")
        if not args.no_vacuum:
            conn.execute("pragma journal_mode=delete")
            conn.execute("VACUUM")
            conn.commit()
            conn.execute("pragma journal_mode=wal")
            conn.commit()
        chk = conn.execute("pragma integrity_check").fetchone()[0]
        if chk != "ok":
            fail("改写后完整性检查未通过（备份在 %s）：%s" % (dest, chk))
            sys.exit(1)
        ok("integrity_check = ok")
        conn.close()
        after = os.path.getsize(db)
        print()
        kv("主库", "%s → %s（省 %s）"
           % (human(before), human(after), human(max(0, before - after))), 26)
        kv("备份", dest, 26)
        print()
        warn("接下来：Anki 里 工具→检查数据库，然后同步（会全量上传）。")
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
