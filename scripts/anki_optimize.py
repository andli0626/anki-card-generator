#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Anki 笔记体检 + 一键压缩（双击运行：一键体检压缩.command）

设计原则：
  1) 体检只读，不敢碰正在用的库 —— 先把 collection.anki2 和 -wal 复制到临时目录再读。
  2) 压缩必须先正常退出 Anki，改完自动备份、校验、抬 scm 强制全量上传，避免被 AnkiWeb 旧副本覆盖。
  3) 只做减法（折叠 WAL / 删旧复习记录 / 合并重复笔记类型 / VACUUM），不碰笔记正文。

安全默认（2026-12-30 起）：命令行写操作（--compress / --dedupe-styles / --dedupe-media）
不带 --yes 时一律只做 dry-run/预览，不关闭 Anki、不改库；显式 --yes 才执行真实写入。

用法（命令行也能用）：
  anki_optimize.py                       # 交互菜单
  anki_optimize.py --report              # 只体检
  anki_optimize.py --compress            # 默认 dry-run：只输出压缩计划，不改动
  anki_optimize.py --compress --yes      # 一键压缩（显式确认写入，先备份再改库）
  anki_optimize.py --compress --merge-models --purge-before 2025-01-01 --yes
  anki_optimize.py --compress --collection /tmp/test.anki2 --yes         # 对指定副本执行
"""

import argparse
import collections
import datetime
import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

# ---------------------------------------------------------------- 常量

ANKI_DIR = os.path.expanduser("~/Library/Application Support/Anki2/账户 1")
DB_PATH = os.path.join(ANKI_DIR, "collection.anki2")
MEDIA_DIR = os.path.join(ANKI_DIR, "collection.media")
BACKUP_DIR = os.path.join(ANKI_DIR, "backups")
ANKI_APP = "/Applications/Anki.app"
ANKIWEB_LIMIT = 314572800  # 300 MiB

EXT_BACKUP_ROOT = "/Volumes/SanDis1TB/anki笔记/90-备份/collection快照"
HOME_BACKUP_ROOT = os.path.expanduser("~/anki-备份")

W = 74


# ---------------------------------------------------------------- 小工具

class C:
    on = sys.stdout.isatty()

    @staticmethod
    def _w(s, code):
        return "\033[%sm%s\033[0m" % (code, s) if C.on else s


def bold(s):
    return C._w(s, "1")


def cyan(s):
    return C._w(s, "36")


def green(s):
    return C._w(s, "32")


def yellow(s):
    return C._w(s, "33")


def red(s):
    return C._w(s, "31")


def dim(s):
    return C._w(s, "2")


def human(n):
    n = float(n)
    if n < 1024:
        return "%d B" % n
    for unit in ("KiB", "MiB", "GiB", "TiB"):
        n /= 1024.0
        if n < 1024:
            return "%.1f %s" % (n, unit)
    return "%.1f PiB" % n


def rule(char="─"):
    print(dim(char * W))


def title(text):
    print()
    print(bold(cyan("▌" + text)))
    rule()


def kv(label, value, width=26):
    pad = " " * max(0, width - _display_len(label))
    print("  %s%s%s" % (label, pad, value))


def _display_len(s):
    n = 0
    for ch in s:
        n += 2 if ord(ch) > 0x2E7F else 1
    return n


def ok(msg):
    print("  %s %s" % (green("✓"), msg))


def warn(msg):
    print("  %s %s" % (yellow("!"), msg))


def fail(msg):
    print("  %s %s" % (red("✗"), msg))


def unicase(a, b):
    a = a.casefold() if a else ""
    b = b.casefold() if b else ""
    return (a > b) - (a < b)


def open_conn(path):
    conn = sqlite3.connect(path)
    conn.create_collation("unicase", unicase)
    return conn


# ---------------------------------------------------------------- Anki 进程

def anki_pids():
    try:
        out = subprocess.run(["ps", "-Ao", "pid=,args="],
                             capture_output=True, text=True).stdout
    except Exception:
        return []
    pids = []
    for line in out.splitlines():
        if "aqt.run" in line and "grep" not in line:
            head = line.strip().split(None, 1)[0]
            if head.isdigit():
                pids.append(int(head))
    return pids


def close_anki(quiet=False):
    pids = anki_pids()
    if not pids:
        return True, "Anki 本来就没在运行"
    if not quiet:
        print("  正在让 Anki 正常退出…")
    subprocess.run(["osascript", "-e", 'tell application "Anki" to quit'],
                   capture_output=True)
    for _ in range(30):
        if not anki_pids():
            return True, "已正常退出"
        time.sleep(0.5)
    warn("正常退出被弹窗卡住，改为发送退出信号")
    for pid in anki_pids():
        try:
            os.kill(pid, 15)
        except OSError:
            pass
    for _ in range(20):
        if not anki_pids():
            return True, "已退出（TERM）"
        time.sleep(0.5)
    for pid in anki_pids():
        try:
            os.kill(pid, 9)
        except OSError:
            pass
    time.sleep(1)
    if anki_pids():
        return False, "无法关闭 Anki，请手动退出后重试"
    return True, "已退出（KILL）"


def reopen_anki():
    if os.path.isdir(ANKI_APP):
        subprocess.run(["open", "-a", "Anki"], capture_output=True)
    else:
        subprocess.run(["open", "-a", ANKI_APP], capture_output=True)


# ---------------------------------------------------------------- 体积扫描

def dir_size(path):
    total = 0
    if not os.path.isdir(path):
        return 0, 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total, 0


def scan_media(path):
    info = {"count": 0, "bytes": 0, "ext_count": collections.Counter(),
            "ext_bytes": collections.Counter()}
    if not os.path.isdir(path):
        return info
    for name in os.listdir(path):
        if name.startswith("."):
            continue
        fp = os.path.join(path, name)
        try:
            if not os.path.isfile(fp):
                continue
            size = os.path.getsize(fp)
        except OSError:
            continue
        info["count"] += 1
        info["bytes"] += size
        ext = os.path.splitext(name)[1].lower() or "(无后缀)"
        info["ext_count"][ext] += 1
        info["ext_bytes"][ext] += size
    return info


# ---------------------------------------------------------------- 快照读取

def make_snapshot(db, workdir):
    """复制主库 + WAL 到临时目录，避免和正在运行的 Anki 抢锁。"""
    dst = os.path.join(workdir, "collection.anki2")
    shutil.copy2(db, dst)
    wal = db + "-wal"
    if os.path.exists(wal) and os.path.getsize(wal) > 0:
        shutil.copy2(wal, dst + "-wal")
        shm = db + "-shm"
        if os.path.exists(shm):
            shutil.copy2(shm, dst + "-shm")
    return dst


def snapshot_conn(db):
    workdir = tempfile.mkdtemp(prefix="anki-report-")
    snap = make_snapshot(db, workdir)
    conn = open_conn(snap)
    return conn, workdir


# ---------------------------------------------------------------- 统计

_TAG = re.compile(r"<[^>]{0,300}>")


def _pb_fields(buf):
    """极简 protobuf 解析：只取 length-delimited 字段。"""
    out = []
    i = 0
    n = len(buf)
    while i < n:
        key = 0
        shift = 0
        while True:
            b = buf[i]
            i += 1
            key |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        field, wt = key >> 3, key & 7
        if wt == 0:
            while i < n and buf[i] & 0x80:
                i += 1
            i += 1
        elif wt == 2:
            ln = 0
            shift = 0
            while True:
                b = buf[i]
                i += 1
                ln |= (b & 0x7F) << shift
                shift += 7
                if not b & 0x80:
                    break
            out.append((field, buf[i:i + ln]))
            i += ln
        elif wt == 5:
            i += 4
        elif wt == 1:
            i += 8
        else:
            break
    return out


def _css_of(cfg_blob):
    return b"".join(v for f, v in _pb_fields(cfg_blob) if f in (3, 5, 6))


def _style_of(cfg_blob):
    css = _css_of(cfg_blob).decode("utf-8", "ignore")
    m = re.match(r"/\*\s*([^：:*/]{1,20})", css)
    return m.group(1).strip() if m else "默认"


def collect_stats(conn, media, db_size, wal_size):
    q = conn.execute
    st = {}
    st["notes"] = q("select count(*) from notes").fetchone()[0]
    st["cards"] = q("select count(*) from cards").fetchone()[0]
    st["notetypes"] = q("select count(*) from notetypes").fetchone()[0]
    st["decks"] = q("select count(*) from decks").fetchone()[0]
    st["revlog"] = q("select count(*) from revlog").fetchone()[0]
    row = q("select id from revlog order by id limit 1").fetchone()
    st["rev_first"] = row[0] if row else None
    row = q("select id from revlog order by id desc limit 1").fetchone()
    st["rev_last"] = row[0] if row else None
    st["orphan_notes"] = q(
        "select count(*) from notes where mid not in (select id from notetypes)"
    ).fetchone()[0]
    st["orphan_cards"] = q(
        "select count(*) from cards where nid not in (select id from notes)"
    ).fetchone()[0]
    st["ls"], st["usn"] = q("select ls, usn from col").fetchone()
    st["schema"] = q("select ver from col").fetchone()[0]
    st["freelist"] = q("pragma freelist_count").fetchone()[0]
    st["page_size"] = q("pragma page_size").fetchone()[0]
    st["free_bytes"] = st["freelist"] * st["page_size"]

    st["db_size"] = db_size
    st["wal_size"] = wal_size

    # 正文容量（含/不含 HTML 标签）
    raw_bytes = 0
    raw_chars = 0
    plain_chars = 0
    plain_bytes = 0
    for (flds,) in q("select flds from notes"):
        raw_chars += len(flds)
        raw_bytes += len(flds.encode("utf-8", "ignore"))
        stripped = _TAG.sub("", flds)
        plain_chars += len(stripped)
        plain_bytes += len(stripped.encode("utf-8", "ignore"))
    st["text_raw"] = raw_bytes
    st["text_plain"] = plain_chars
    st["text_plain_bytes"] = plain_bytes
    st["text_chars"] = raw_chars
    st["text_html_bytes"] = max(0, raw_bytes - plain_bytes)

    # 牌组分布
    st["top_decks"] = q(
        "select d.name, count(c.id) from cards c join decks d on d.id = c.did "
        "group by d.id order by 2 desc limit 10").fetchall()

    # 表占用
    try:
        st["tables"] = q(
            "select name, sum(pgsize) from dbstat group by name "
            "order by sum(pgsize) desc").fetchall()
    except sqlite3.DatabaseError:
        st["tables"] = []

    # 笔记类型重复度
    flds = collections.defaultdict(list)
    for ntid, _ord, name in q(
            "select ntid, ord, name from fields order by ntid, ord"):
        flds[ntid].append(name)
    tpls = collections.defaultdict(list)
    for ntid, _ord, blob in q(
            "select ntid, ord, config from templates order by ntid, ord"):
        tpls[ntid].append(blob)
    nts = {}
    for nid, name, cfg in q("select id, name, config from notetypes"):
        sig = hashlib.sha1()
        sig.update(repr(flds[nid]).encode("utf-8", "ignore"))
        for blob in tpls[nid]:
            sig.update(blob)
        sig.update(_css_of(cfg))
        nts[nid] = (name, sig.hexdigest(), _style_of(cfg))
    groups = collections.defaultdict(list)
    for nid, (_name, sig, _style) in nts.items():
        groups[sig].append(nid)
    dups = [g for g in groups.values() if len(g) > 1]
    dups.sort(key=len, reverse=True)
    st["dup_groups"] = len(dups)
    st["dup_types"] = sum(len(g) for g in dups)
    st["dup_examples"] = [
        ([nts[i][0] for i in g[:3]], flds[g[0]])
        for g in dups[:3]
    ]
    st["media"] = media
    st["backup_bytes"] = dir_size(BACKUP_DIR)[0] if os.path.isdir(BACKUP_DIR) else 0
    st["backup_count"] = len([f for f in os.listdir(BACKUP_DIR)
                              if f.endswith(".colpkg") or f.endswith(".col_bak")]) \
        if os.path.isdir(BACKUP_DIR) else 0
    try:
        st["media_db"] = os.path.getsize(os.path.join(ANKI_DIR, "collection.media.db2"))
    except OSError:
        st["media_db"] = 0
    st["total_bytes"] = (st["db_size"] + st["wal_size"] + media["bytes"]
                         + st["media_db"] + st["backup_bytes"])
    return st


# ---------------------------------------------------------------- 报告

def print_report(st, db_path=DB_PATH):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    print()
    print(bold("=" * W))
    print(bold("  Anki 笔记体检  ") + dim(now))
    print(bold("=" * W))

    title("一、体积")
    used_pct = st["db_size"] * 100.0 / ANKIWEB_LIMIT
    kv("主库 collection.anki2", "%s（AnkiWeb 上限 300 MiB 的 %.0f%%）"
       % (human(st["db_size"]), used_pct),
       30)
    if st["wal_size"]:
        kv("未合并 WAL", "%s（Anki 关闭时并入主库，不会叠加）" % human(st["wal_size"]), 30)
    kv("附件 collection.media", "%s / %s 个文件"
       % (human(st["media"]["bytes"]), format(st["media"]["count"], ",")), 30)
    if st["media_db"]:
        kv("附件索引 media.db2", human(st["media_db"]), 30)
    kv("自动备份 backups/", "%s / %s 份" % (human(st["backup_bytes"]),
                                          st["backup_count"]), 30)
    kv(bold("目录合计"), bold(human(st["total_bytes"])), 30)
    if st["free_bytes"] > 1024 * 1024:
        kv("可回收碎片", "%s（VACUUM 可释放）" % human(st["free_bytes"]), 30)

    title("二、同步")
    ls = datetime.datetime.fromtimestamp(st["ls"] / 1000.0) if st["ls"] else None
    kv("上次同步", ls.strftime("%Y-%m-%d %H:%M:%S") if ls else "从未同步", 30)
    kv("本地 usn", str(st["usn"]), 30)
    kv("库结构版本", "schema v%s" % st["schema"], 30)
    if used_pct > 100:
        fail("主库已超过 AnkiWeb 300 MiB 上限，同步会失败")
    elif used_pct > 85:
        warn("已用 %.0f%%，建议压缩后再同步" % used_pct)
    else:
        ok("在上限内，剩余 %s" % human(ANKIWEB_LIMIT - st["db_size"]))

    title("三、笔记统计")
    kv("笔记 / 卡片", "%s / %s（平均 %.2f 张/笔记）"
       % (format(st["notes"], ","), format(st["cards"], ","),
          (st["cards"] / st["notes"]) if st["notes"] else 0), 30)
    kv("牌组 / 笔记类型", "%s / %s" % (format(st["decks"], ","),
                                    format(st["notetypes"], ",")), 30)
    kv("复习记录", "%s 条" % format(st["revlog"], ","), 30)
    if st["rev_first"]:
        kv("记录时间跨度", "%s → %s" % (
            datetime.datetime.fromtimestamp(st["rev_first"] / 1000.0).strftime("%Y-%m-%d"),
            datetime.datetime.fromtimestamp(st["rev_last"] / 1000.0).strftime("%Y-%m-%d")), 30)
    kv("正文存储", "%s（纯文本 %s，HTML 标签约 %s）"
       % (human(st["text_raw"]), "%.1f 万字" % (st["text_plain"] / 10000.0),
          human(st["text_html_bytes"])), 30)
    kv("孤立对象", "笔记 %d / 卡片 %d%s" % (
        st["orphan_notes"], st["orphan_cards"],
        "" if st["orphan_notes"] == 0 and st["orphan_cards"] == 0 else "（需修复）"), 30)

    if st["top_decks"]:
        title("四、牌组 Top 10（按卡片数）")
        for name, cnt in st["top_decks"]:
            print("  %-46s %8s" % (name[:46], format(cnt, ",")))

    title("五、笔记类型重复检查")
    if st["dup_types"]:
        kv("重复类型", "%d 组 / 共 %d 个类型" % (st["dup_groups"], st["dup_types"]), 30)
        for names, fields in st["dup_examples"]:
            print("  例：%s  ← 字段 %s" % ("、".join(names), "/".join(fields)))
        print(dim("  深度压缩会把同结构类型合并成一个，笔记数据不变。"))
    else:
        ok("没有同结构的重复类型")

    if st["tables"]:
        title("六、表占用 top 6")
        for name, size in st["tables"][:6]:
            print("  %-30s %10s" % (name, human(size)))

    if st["media"]["ext_count"]:
        title("七、附件类型 Top 5")
        for ext, cnt in st["media"]["ext_count"].most_common(5):
            print("  %-12s %8s 个   %10s"
                  % (ext, format(cnt, ","), human(st["media"]["ext_bytes"][ext])))
    print()


# ---------------------------------------------------------------- 备份

def pick_backup_root():
    if os.path.isdir(os.path.dirname(EXT_BACKUP_ROOT)) and os.access(
            os.path.dirname(EXT_BACKUP_ROOT), os.W_OK):
        return EXT_BACKUP_ROOT
    return HOME_BACKUP_ROOT


def backup_collection(db, dest_root):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(dest_root, "anki-backup-%s" % stamp)
    os.makedirs(dest, exist_ok=True)
    target = os.path.join(dest, "collection.anki2")
    shutil.copy2(db, target)
    for suffix in ("-wal", "-shm"):
        src = db + suffix
        if os.path.exists(src):
            shutil.copy2(src, target + suffix)
    if os.path.getsize(target) != os.path.getsize(db):
        raise RuntimeError("备份大小与源不一致，已中止")
    return dest, os.path.getsize(target)


# ---------------------------------------------------------------- 压缩动作

def fold_wal(db):
    conn = open_conn(db)
    try:
        conn.execute("pragma wal_checkpoint(TRUNCATE)")
        conn.commit()
    finally:
        conn.close()
    removed = []
    for suffix in ("-wal", "-shm"):
        p = db + suffix
        if os.path.exists(p) and os.path.getsize(p) == 0:
            try:
                os.remove(p)
                removed.append(suffix)
            except OSError:
                pass
    return removed


def _model_meta(conn):
    q = conn.execute
    flds = collections.defaultdict(list)
    for ntid, _ord, name in q(
            "select ntid, ord, name from fields order by ntid, ord"):
        flds[ntid].append(name)
    tpls = collections.defaultdict(list)
    for ntid, _ord, blob in q(
            "select ntid, ord, config from templates order by ntid, ord"):
        tpls[ntid].append(blob)
    nts = {i: (n, cfg) for i, n, cfg in q("select id, name, config from notetypes")}
    counts = dict(q("select mid, count(*) from notes group by mid"))
    return flds, tpls, nts, counts


_PCT = re.compile(rb"\d+(?:\.\d+)?%")


def _template_signature(blobs, ignore_percent=False):
    h = hashlib.sha1()
    for blob in blobs:
        data = b"\x00".join(v for _f, v in _pb_fields(blob))
        if ignore_percent:
            data = _PCT.sub(b"#%", data)
        h.update(data)
    return h.digest()


def plan_model_merge(conn, mode="strict"):
    """mode=strict: 字段+模板+CSS 完全一致；mode=style: 忽略模板里的百分比（缩放）差异"""
    flds, tpls, nts, counts = _model_meta(conn)
    groups = collections.defaultdict(list)
    for nid, (_name, cfg) in nts.items():
        h = hashlib.sha1()
        h.update(repr(flds[nid]).encode("utf-8", "ignore"))
        h.update(_css_of(cfg))
        h.update(_template_signature(tpls[nid], ignore_percent=(mode == "style")))
        groups[h.hexdigest()].append(nid)
    merges = [g for g in groups.values() if len(g) > 1]
    info = {"mode": mode, "before": len(nts), "groups": len(merges),
            "types": sum(len(g) for g in merges)}
    if not merges:
        info["after"] = len(nts)
        return [], info

    existing_names = {n for n, _ in nts.values()}
    plan = []
    for group in merges:
        canon = max(group, key=lambda x: (counts.get(x, 0), -x))
        rest = [x for x in group if x != canon]
        style = _style_of(nts[canon][1])
        fields = flds[canon]
        kind = "问答" if ("正面" in fields or "Front" in fields) else (
            "填空" if "Text" in fields else "卡片")
        base = "%s·%s" % (style, kind)
        name = base
        i = 2
        while name in existing_names and name != nts[canon][0]:
            name = "%s·%d" % (base, i)
            i += 1
        existing_names.discard(nts[canon][0])
        existing_names.add(name)
        zooms = set()
        for nid in group:
            for blob in tpls[nid]:
                for v in _pb_fields(blob):
                    zooms.update(m.group(0).decode("ascii", "ignore")
                                 for m in _PCT.finditer(v[1]))
        plan.append({
            "canon": canon,
            "rest": rest,
            "name": name,
            "fields": fields,
            "style": style,
            "zooms": sorted(zooms),
            "samples": [nts[nid][0] for nid in group[:3]],
            "notes": sum(counts.get(nid, 0) for nid in group),
        })
    info["after"] = len(nts) - sum(len(p["rest"]) for p in plan)
    return plan, info


def apply_model_merge(conn, plan, now=None):
    now = now or int(time.time())
    merged = removed = 0
    for item in plan:
        canon, rest = item["canon"], item["rest"]
        placeholders = ",".join("?" * len(rest))
        merged += conn.execute(
            "update notes set mid=?, usn=-1, mod=? where mid in (%s)" % placeholders,
            (canon, now, *rest)).rowcount
        for old in rest:
            conn.execute("delete from templates where ntid=?", (old,))
            conn.execute("delete from fields where ntid=?", (old,))
            conn.execute("delete from notetypes where id=?", (old,))
            removed += 1
        conn.execute(
            "update notetypes set name=?, usn=-1, mtime_secs=? where id=?",
            (item["name"], now, canon))
    return {"merged_notes": merged, "removed": removed, "groups": len(plan)}


def merge_duplicate_models(conn):
    plan, _info = plan_model_merge(conn, "strict")
    if not plan:
        return {"merged_notes": 0, "removed": 0, "pending": 0}
    res = apply_model_merge(conn, plan)
    res["pending"] = res["groups"]
    return res


# ---------------------------------------------------------------- 媒体体检

SRC_RE = re.compile(r'''(?:src|data-src)\s*=\s*["']([^"']+)["']''', re.I)
SND_RE = re.compile(r"\[sound:([^\]]+)\]")


def _media_name(raw):
    raw = raw.strip().split("?")[0].split("#")[0]
    try:
        import urllib.parse
        raw = urllib.parse.unquote(raw)
    except Exception:
        pass
    return os.path.basename(raw)


def list_media_files(media_dir):
    files = {}
    if not os.path.isdir(media_dir):
        return files
    for entry in os.scandir(media_dir):
        if entry.name.startswith("."):
            continue
        try:
            if entry.is_file():
                files[entry.name] = entry.stat().st_size
        except OSError:
            pass
    return files


def note_media_refs(conn):
    refs = set()
    for (flds,) in conn.execute("select flds from notes"):
        for m in SRC_RE.finditer(flds):
            name = _media_name(m.group(1))
            if name:
                refs.add(name)
        for m in SND_RE.finditer(flds):
            name = _media_name(m.group(1))
            if name:
                refs.add(name)
    return refs


def template_media_text(conn):
    chunks = []
    for (_ord, blob) in conn.execute("select ord, config from templates"):
        for _f, v in _pb_fields(blob):
            chunks.append(v.decode("utf-8", "ignore"))
    return "\x00".join(chunks)


def find_duplicate_files(files, media_dir, min_size=1024):
    bysize = collections.defaultdict(list)
    for name, size in files.items():
        bysize[size].append(name)
    groups = []
    for size, names in bysize.items():
        if size < min_size or len(names) < 2:
            continue
        by_hash = collections.defaultdict(list)
        for name in names:
            digest = hashlib.md5()
            try:
                with open(os.path.join(media_dir, name), "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        digest.update(chunk)
            except OSError:
                continue
            by_hash[digest.hexdigest()].append(name)
        for same in by_hash.values():
            if len(same) > 1:
                groups.append((size, sorted(same)))
    return groups


def analyze_media(conn, media_dir):
    info = {"dir": media_dir}
    info["files"] = list_media_files(media_dir)
    info["total_bytes"] = sum(info["files"].values())
    info["refs"] = note_media_refs(conn)
    info["template_text"] = template_media_text(conn)
    info["unused"] = sorted(
        n for n in info["files"]
        if n not in info["refs"] and n not in info["template_text"])
    info["unused_bytes"] = sum(info["files"][n] for n in info["unused"])
    info["missing"] = sorted(
        r for r in info["refs"]
        if r not in info["files"] and "." in r
        and not r.startswith(("#", "http", "mailto")))
    info["dup_groups"] = find_duplicate_files(info["files"], media_dir)
    info["dup_files"] = sum(len(g) - 1 for _s, g in info["dup_groups"])
    info["dup_bytes"] = sum(s * (len(g) - 1) for s, g in info["dup_groups"])
    return info


def print_media_report(info):
    title("附件体检")
    kv("媒体文件", "%s 个 / %s" % (format(len(info["files"]), ","),
                                human(info["total_bytes"])), 26)
    kv("未引用", "%s 个 / %s" % (len(info["unused"]), human(info["unused_bytes"])), 26)
    kv("精确重复", "%s 个可省 / %s"
       % (info["dup_files"], human(info["dup_bytes"])), 26)
    kv("引用缺失", "%s 个" % len(info["missing"]), 26)
    if info["dup_groups"]:
        biggest = sorted(info["dup_groups"],
                         key=lambda x: -x[0] * (len(x[1]) - 1))[:3]
        for size, names in biggest:
            print("  例：%d 份 %s 各 %s" % (len(names), names[0][:40], human(size)))
    if info["unused"]:
        print("  未引用示例：" + "、".join(info["unused"][:5]))
    if info["missing"]:
        print("  缺失示例：" + "、".join(info["missing"][:5]))


def export_media_csv(info, path):
    import csv
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["类型", "文件名", "字节"])
        for name in info["unused"]:
            w.writerow(["未引用", name, info["files"][name]])
        for size, names in info["dup_groups"]:
            for name in names:
                w.writerow(["重复", name, size])
        for name in info["missing"]:
            w.writerow(["引用缺失", name, 0])
    return path


def dedupe_media(conn, info):
    """把重复文件的引用改成同一份（内容完全相同，视觉无损）；文件本身留给 Anki 检查媒体删除。"""
    mapping = {}
    for _size, names in info["dup_groups"]:
        names = sorted(names, key=lambda n: (len(n), n))
        canon = names[0]
        for name in names[1:]:
            if name in info["template_text"]:
                continue
            mapping[name] = canon
    if not mapping:
        return {"files": 0, "notes": 0}

    # 先用一次引用扫描定位受影响的笔记，再逐条做精确替换，避免对全库跑大正则
    patterns = {}
    now = int(time.time())
    updates = []
    for nid, flds in conn.execute("select id, flds from notes"):
        hits = set()
        for m in SRC_RE.finditer(flds):
            name = _media_name(m.group(1))
            if name in mapping:
                hits.add(name)
        for m in SND_RE.finditer(flds):
            name = _media_name(m.group(1))
            if name in mapping:
                hits.add(name)
        if not hits:
            continue
        new_text = flds
        for old in hits:
            pat = patterns.get(old)
            if pat is None:
                pat = patterns[old] = re.compile(
                    r"(?<![\w.\-])" + re.escape(old) + r"(?![\w.\-])")
            new_text = pat.sub(mapping[old], new_text)
        if new_text != flds:
            updates.append((new_text, now, nid))
    for new_text, ts, nid in updates:
        conn.execute("update notes set flds=?, usn=-1, mod=? where id=?",
                     (new_text, ts, nid))
    return {"files": len(mapping), "notes": len(updates)}


def run_style_merge(db, backup_root=None):
    before = os.path.getsize(db)
    fold_wal(db)
    dest, _size = backup_collection(db, backup_root or pick_backup_root())
    conn = open_conn(db)
    try:
        check = conn.execute("pragma integrity_check").fetchone()[0]
        if check != "ok":
            raise RuntimeError("合并前完整性检查未通过：%s" % check)
        plan, info = plan_model_merge(conn, "style")
        if not plan:
            return {"before": before, "after": before, "groups": 0,
                    "merged_notes": 0, "removed": 0, "backup": dest}
        res = apply_model_merge(conn, plan)
        now_ms = int(time.time() * 1000)
        conn.execute("update col set scm=?, mod=?", (now_ms, now_ms // 1000))
        conn.commit()
        conn.execute("pragma journal_mode=delete")
        conn.execute("VACUUM")
        conn.commit()
        if conn.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("合并后完整性检查未通过，备份在 %s" % dest)
        conn.execute("pragma journal_mode=wal")
        conn.commit()
    finally:
        conn.close()
    res.update({"before": before, "after": os.path.getsize(db), "backup": dest,
                "before_types": info["before"], "after_types": info["after"]})
    return res


def run_media_dedupe(db, media_dir=None, backup_root=None):
    media_dir = media_dir or MEDIA_DIR
    before = os.path.getsize(db)
    fold_wal(db)
    dest, _size = backup_collection(db, backup_root or pick_backup_root())
    conn = open_conn(db)
    try:
        info = analyze_media(conn, media_dir)
        res = dedupe_media(conn, info)
        conn.commit()
        if conn.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("改写后完整性检查未通过，备份在 %s" % dest)
    finally:
        conn.close()
    res.update({"before": before, "after": os.path.getsize(db), "backup": dest,
                "dup_bytes": info["dup_bytes"], "dup_files": info["dup_files"]})
    return res


def compress(db, purge_before_ms=None, merge_models=False, dry_run=False,
             backup_root=None):
    result = {"before": os.path.getsize(db)}
    size_mb = result["before"] / 1048576.0
    print()
    print(bold("压缩计划"))
    kv("当前主库", human(result["before"]), 26)
    kv("删除复习记录", ("早于 " + datetime.datetime.fromtimestamp(
        purge_before_ms / 1000.0).strftime("%Y-%m-%d") + " 的记录") if purge_before_ms
        else "不删（保留全部历史）", 26)
    kv("合并重复笔记类型", "是" if merge_models else "否", 26)
    kv("备份位置", backup_root or pick_backup_root(), 26)
    if dry_run:
        # 在临时快照上估算可清理规模（不碰原库、不 fold_wal）
        try:
            conn, workdir = snapshot_conn(db)
            try:
                if purge_before_ms is not None:
                    result["purgeable_revlog"] = conn.execute(
                        "select count(*) from revlog where id < ?", (purge_before_ms,)).fetchone()[0]
                    kv("预计删除复习记录", "%s 条" % format(result["purgeable_revlog"], ","), 26)
                if merge_models:
                    result["duplicate_model_name_groups"] = conn.execute(
                        "select count(*) from (select name from notetypes "
                        "group by name having count(*) > 1)").fetchone()[0]
                    kv("同名笔记类型组", "%d 组" % result["duplicate_model_name_groups"], 26)
            finally:
                conn.close()
                shutil.rmtree(workdir, ignore_errors=True)
        except Exception as exc:
            warn("快照规模估算跳过（不影响 dry-run）：%s" % exc)
        warn("演练模式（dry-run）：不改动任何数据")
        return result

    free = shutil.disk_usage(os.path.dirname(db) if os.path.dirname(db) else ".").free
    if free < result["before"] * 2 + 512 * 1024 * 1024:
        raise RuntimeError("磁盘可用空间不足（需要约 %s）" % human(result["before"] * 2))

    print()
    print(bold("① 折叠 WAL"))
    removed = fold_wal(db)
    ok("WAL 已合并" + ("，清理 %s" % "".join(removed) if removed else ""))

    print()
    print(bold("② 备份"))
    dest, bsize = backup_collection(db, backup_root or pick_backup_root())
    ok("已备份 %s → %s" % (human(bsize), dest))

    print()
    print(bold("③ 改库（删记录 / 合并类型）"))
    conn = open_conn(db)
    try:
        check = conn.execute("pragma integrity_check").fetchone()[0]
        if check != "ok":
            raise RuntimeError("压缩前完整性检查未通过：%s" % check)
        ok("压缩前完整性检查通过")

        if purge_before_ms:
            n = conn.execute("delete from revlog where id < ?",
                             (purge_before_ms,)).rowcount
            result["purged"] = n
            ok("删除 %s 条旧复习记录" % format(n, ","))

        if merge_models:
            m = merge_duplicate_models(conn)
            result.update(m)
            if m["removed"]:
                ok("合并 %d 组类型，改写 %s 条笔记，删除 %d 个类型"
                   % (m["pending"], format(m["merged_notes"], ","), m["removed"]))
            else:
                ok("没有可合并的重复类型")

        now_ms = int(time.time() * 1000)
        conn.execute("update col set scm=?, mod=?", (now_ms, now_ms // 1000))
        conn.commit()
        ok("已抬 scm —— 下次同步走全量上传，不会被 AnkiWeb 旧副本覆盖")
    finally:
        conn.close()

    print()
    print(bold("④ VACUUM"))
    t0 = time.time()
    conn = open_conn(db)
    try:
        conn.execute("pragma journal_mode=delete")
        conn.execute("VACUUM")
        conn.commit()
        check = conn.execute("pragma integrity_check").fetchone()[0]
        conn.execute("pragma journal_mode=wal")
        conn.commit()
    finally:
        conn.close()
    ok("VACUUM 完成，用时 %.1fs" % (time.time() - t0))
    if check != "ok":
        raise RuntimeError("压缩后完整性检查未通过：%s（备份在 %s）" % (check, dest))

    result["after"] = os.path.getsize(db)
    result["backup"] = dest
    return result


# ---------------------------------------------------------------- Markdown 报告

def write_markdown(st, path):
    lines = []
    lines.append("# Anki 笔记体检报告")
    lines.append("")
    lines.append("生成时间：%s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    lines.append("")
    lines.append("| 项目 | 数值 |")
    lines.append("| --- | --- |")
    lines.append("| 主库 | %s |" % human(st["db_size"]))
    lines.append("| WAL | %s |" % human(st["wal_size"]))
    lines.append("| 附件 | %s / %s 个 |" % (human(st["media"]["bytes"]),
                                          format(st["media"]["count"], ",")))
    lines.append("| 自动备份 | %s |" % human(st["backup_bytes"]))
    lines.append("| 笔记 / 卡片 | %s / %s |" % (format(st["notes"], ","),
                                             format(st["cards"], ",")))
    lines.append("| 牌组 / 类型 | %d / %d |" % (st["decks"], st["notetypes"]))
    lines.append("| 复习记录 | %s |" % format(st["revlog"], ","))
    lines.append("| 正文存储 | %s（纯文本 %s） |" % (human(st["text_raw"]),
                                                 human(st["text_plain"])))
    lines.append("")
    lines.append("## 牌组 Top 10")
    lines.append("")
    for name, cnt in st["top_decks"]:
        lines.append("- %s：%s 张" % (name, format(cnt, ",")))
    lines.append("")
    lines.append("## 笔记类型重复")
    lines.append("")
    if st["dup_types"]:
        lines.append("共 %d 组 / %d 个类型" % (st["dup_groups"], st["dup_types"]))
    else:
        lines.append("无重复")
    lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


# ---------------------------------------------------------------- 交互

def build_report(db_path, refresh=True):
    media = scan_media(MEDIA_DIR)
    try:
        wal_size = os.path.getsize(db_path + "-wal")
    except OSError:
        wal_size = 0
    db_size = os.path.getsize(db_path)
    conn, workdir = snapshot_conn(db_path)
    try:
        st = collect_stats(conn, media, db_size, wal_size)
    finally:
        conn.close()
        shutil.rmtree(workdir, ignore_errors=True)
    return st


def ask(prompt, default=""):
    try:
        raw = input(prompt).strip()
    except EOFError:
        return default
    return raw or default


def confirm(prompt):
    return ask(prompt + " [y/N] ", "n").lower() in ("y", "yes", "是")


def preview_style_plan(db):
    conn, workdir = snapshot_conn(db)
    try:
        return plan_model_merge(conn, "style")
    finally:
        conn.close()
        shutil.rmtree(workdir, ignore_errors=True)


def preview_media(db, media_dir=None):
    conn, workdir = snapshot_conn(db)
    try:
        return analyze_media(conn, media_dir or MEDIA_DIR)
    finally:
        conn.close()
        shutil.rmtree(workdir, ignore_errors=True)


def menu_loop(db_path):
    st = build_report(db_path)
    print_report(st)
    was_running = bool(anki_pids())
    while True:
        print(bold("可用操作"))
        print("  1  重新体检")
        print("  2  一键压缩（备份 → 删旧复习记录 → VACUUM）")
        print("  3  深度压缩（额外合并重复笔记类型）")
        print("  4  只折叠 WAL（快速，不动笔记数据）")
        print("  5  样式去重合并（同字段同 CSS，忽略缩放差异）")
        print("  6  附件体检 / 无损去重（重复文件引用合并）")
        print("  7  打开集合目录 / 备份目录")
        print("  0  退出")
        choice = ask("请输入序号 [0]：", "0")
        if choice in ("0", "q", "Q"):
            return 0
        if choice == "1":
            st = build_report(db_path)
            print_report(st)
            continue
        if choice == "7":
            subprocess.run(["open", ANKI_DIR])
            root = pick_backup_root()
            if os.path.isdir(root):
                subprocess.run(["open", root])
            continue
        if choice == "5":
            plan, info = preview_style_plan(db_path)
            print()
            title("样式去重预览")
            if not plan:
                ok("没有可合并的样式（当前 %d 个类型）" % info["before"])
                continue
            kv("类型数", "%d → %d" % (info["before"], info["after"]), 22)
            kv("合并组", "%d 组，涉及 %d 个类型" % (info["groups"], info["types"]), 22)
            for item in sorted(plan, key=lambda x: -x["notes"])[:5]:
                print("  · %s（%d 个同类，%s 张笔记）缩放 %s"
                      % ("、".join(item["samples"]), len(item["rest"]) + 1,
                         format(item["notes"], ","),
                         "/".join(item["zooms"][:6]) or "-"))
            if len(plan) > 5:
                print(dim("  …其余 %d 组略" % (len(plan) - 5)))
            warn("合并只改类型归属，不动笔记内容；个别牌组字号会有几个百分点的差异")
            if not confirm("执行合并？会先备份，之后再检查数据库并全量上传"):
                continue
            closed_here = False
            if anki_pids():
                if not confirm("需要先关闭 Anki，继续？"):
                    continue
                okflag, msg = close_anki()
                if not okflag:
                    fail(msg)
                    continue
                ok(msg)
                closed_here = True
            try:
                res = run_style_merge(db_path)
                print()
                print(bold("样式去重结果"))
                kv("类型数", "%d → %d" % (res.get("before_types", 0),
                                       res.get("after_types", 0)), 20)
                kv("改写笔记", format(res.get("merged_notes", 0), ","), 20)
                kv("体积", "%s → %s" % (human(res["before"]), human(res["after"])), 20)
                kv("备份", res.get("backup", "-"), 20)
                warn("请到 Anki 里执行「工具 → 检查数据库」，再同步（会全量上传）")
            except Exception as exc:
                fail("合并失败：%s" % exc)
            finally:
                if closed_here:
                    reopen_anki()
                    ok("已重新打开 Anki")
            continue

        if choice == "6":
            info = preview_media(db_path)
            print_media_report(info)
            root = pick_backup_root()
            if confirm("把明细导出成 CSV 到备份目录？"):
                try:
                    os.makedirs(root, exist_ok=True)
                    path = os.path.join(root, "media-audit-%s.csv"
                                        % time.strftime("%Y%m%d-%H%M%S"))
                    export_media_csv(info, path)
                    ok("已导出：%s" % path)
                except Exception as exc:
                    fail("导出失败：%s" % exc)
            if not info["dup_groups"]:
                ok("没有精确重复的文件，未引用文件可在 Anki 的「检查媒体」里清理")
                continue
            warn("去重只改写引用，不删文件；删文件交给 Anki 的「工具 → 检查媒体」")
            if not confirm("合并重复引用？（内容完全相同，视觉无损）"):
                continue
            closed_here = False
            if anki_pids():
                if not confirm("需要先关闭 Anki，继续？"):
                    continue
                okflag, msg = close_anki()
                if not okflag:
                    fail(msg)
                    continue
                ok(msg)
                closed_here = True
            try:
                res = run_media_dedupe(db_path)
                print()
                print(bold("附件去重结果"))
                kv("改写引用", "%s 个文件" % format(res.get("files", 0), ","), 20)
                kv("涉及笔记", format(res.get("notes", 0), ","), 20)
                kv("可回收", human(res.get("dup_bytes", 0)), 20)
                kv("备份", res.get("backup", "-"), 20)
                print(yellow("接下来："))
                print("  1) 打开 Anki →「工具 → 检查数据库」")
                print("  2) 「工具 → 检查媒体」→ 删除未使用文件")
                print("  3) 同步（媒体会随之上传删除）")
            except Exception as exc:
                fail("去重失败：%s" % exc)
            finally:
                if closed_here:
                    reopen_anki()
                    ok("已重新打开 Anki")
            continue

        if choice not in ("2", "3", "4"):
            warn("没有这个选项")
            continue

        closed_here = False
        if anki_pids():
            warn("Anki 正在运行，压缩需要先退出它")
            if not confirm("现在关闭 Anki 并继续？"):
                continue
            okflag, msg = close_anki()
            if not okflag:
                fail(msg)
                continue
            ok(msg)
            closed_here = True

        try:
            if choice == "4":
                removed = fold_wal(db_path)
                ok("WAL 已折叠" + ("，清理 %s" % "".join(removed) if removed else ""))
            else:
                purge_days = 365
                purge_before = None
                if confirm("删除 %d 天前的复习记录？（不影响卡片和笔记，只丢历史曲线）"
                           % purge_days):
                    purge_before = int((time.time() - purge_days * 86400) * 1000)
                if choice == "3" and not confirm("合并同结构的重复笔记类型？（笔记数据不动，"
                                                 "类型名可能改为「样式·问答」）"):
                    continue
                if not confirm("确认开始？会先备份"):
                    continue
                res = compress(db_path, purge_before_ms=purge_before,
                               merge_models=(choice == "3"))
                print()
                print(bold("压缩结果"))
                kv("压缩前", human(res["before"]), 20)
                kv("压缩后", human(res["after"]), 20)
                kv("释放", human(max(0, res["before"] - res["after"])), 20)
                kv("备份", res.get("backup", "-"), 20)
                print()
                warn("首次同步前请在 Anki 里执行一次「工具 → 检查数据库」，再点同步")
                warn("本次会全量上传，网络慢时耐心等进度条走完")
        except Exception as exc:
            fail("操作失败：%s" % exc)
        finally:
            if closed_here:
                reopen_anki()
                ok("已重新打开 Anki")

        if not confirm("继续操作？"):
            return 0
        st = build_report(db_path)
        print_report(st)


# ---------------------------------------------------------------- 入口

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Anki 笔记体检 + 一键压缩",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="不带参数运行会进入交互菜单；双击「一键体检压缩.command」即可。")
    ap.add_argument("--report", action="store_true", help="只体检，不改动")
    ap.add_argument("--compress", action="store_true", help="执行压缩")
    ap.add_argument("--merge-models", action="store_true", help="同时合并重复笔记类型")
    ap.add_argument("--purge-before", metavar="YYYY-MM-DD",
                    help="删除该日期之前的复习记录")
    ap.add_argument("--purge-days", type=int, metavar="N",
                    help="删除 N 天前的复习记录")
    ap.add_argument("--collection", default=DB_PATH, help="指定 collection.anki2（演练用）")
    ap.add_argument("--backup-root", default=None, help="备份根目录")
    ap.add_argument("--no-reopen", action="store_true", help="结束后不自动打开 Anki")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划（不需要 --yes，绝不写库）")
    ap.add_argument("--md", metavar="PATH", help="把体检结果另存为 Markdown")
    ap.add_argument("--check", action="store_true",
                    help="体检并给出退出码：0 正常 / 10 接近上限 / 20 超过上限")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出体检摘要")
    ap.add_argument("--dedupe-styles", action="store_true",
                    help="按样式合并笔记类型（忽略缩放百分比差异；默认预览，--yes 才写入）")
    ap.add_argument("--media-report", action="store_true", help="只做附件体检")
    ap.add_argument("--dedupe-media", action="store_true", help="合并重复附件的引用（默认预览，--yes 才写入）")
    ap.add_argument("--csv", metavar="PATH", help="附件体检明细导出为 CSV")
    ap.add_argument("--yes", action="store_true", help="显式确认执行真实写库（不加则一律 dry-run/预览）")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args(argv)

    if args.no_color:
        C.on = False

    db = os.path.expanduser(args.collection)
    if not os.path.exists(db):
        fail("找不到数据库：%s" % db)
        return 2

    if args.check or args.json:
        st = build_report(db)
        payload = {
            "db_bytes": st["db_size"],
            "wal_bytes": st["wal_size"],
            "limit_bytes": ANKIWEB_LIMIT,
            "percent": round(st["db_size"] * 100.0 / ANKIWEB_LIMIT, 1),
            "notes": st["notes"],
            "cards": st["cards"],
            "notetypes": st["notetypes"],
            "decks": st["decks"],
            "revlog": st["revlog"],
            "media_files": st["media"]["count"],
            "media_bytes": st["media"]["bytes"],
            "duplicate_types": st["dup_types"],
            "last_sync": st["ls"],
        }
        if args.json:
            import json as _json
            print(_json.dumps(payload, ensure_ascii=False))
        else:
            print("db=%.1f MiB limit=%.1f MiB pct=%.1f%% notes=%d types=%d media=%d"
                  % (st["db_size"] / 1048576.0, ANKIWEB_LIMIT / 1048576.0,
                     payload["percent"], st["notes"], st["notetypes"],
                     st["media"]["count"]))
        if args.check:
            if st["db_size"] > ANKIWEB_LIMIT:
                print("超限：同步会失败，建议跑 --compress --merge-models")
                return 20
            if st["db_size"] > ANKIWEB_LIMIT * 0.85:
                print("接近上限（>85%），建议先压缩")
                return 10
            print("正常")
        return 0

    if args.media_report or args.csv:
        info = preview_media(db)
        print_media_report(info)
        if args.csv:
            path = export_media_csv(info, os.path.expanduser(args.csv))
            ok("明细已导出：%s" % path)
        return 0

    if args.dedupe_styles or args.dedupe_media:
        is_real = os.path.abspath(db) == os.path.abspath(DB_PATH)
        if args.dedupe_styles:
            plan, info = preview_style_plan(db)
            title("样式去重预览")
            if not plan:
                ok("没有可合并的样式（当前 %d 个类型）" % info["before"])
                return 0
            kv("类型数", "%d → %d" % (info["before"], info["after"]), 22)
            for item in sorted(plan, key=lambda x: -x["notes"])[:5]:
                print("  · %s（%d 个同类，%s 张笔记）缩放 %s"
                      % ("、".join(item["samples"]), len(item["rest"]) + 1,
                         format(item["notes"], ","),
                         "/".join(item["zooms"][:6]) or "-"))
        else:
            info = preview_media(db)
            print_media_report(info)
            if not info["dup_groups"]:
                ok("没有精确重复的附件")
                return 0
        if not args.yes:
            warn("默认演练模式：只预览不改动（也不关闭 Anki）；确认无误后加 --yes 真实执行。")
            return 0

        was_running = bool(anki_pids()) if is_real else False
        if was_running:
            okflag, msg = close_anki()
            if not okflag:
                fail(msg)
                return 3
            ok(msg)
        try:
            if args.dedupe_styles:
                res = run_style_merge(db, backup_root=args.backup_root)
                print()
                print(bold("样式去重结果"))
                kv("类型数", "%d → %d" % (res.get("before_types", 0),
                                       res.get("after_types", 0)), 20)
                kv("改写笔记", format(res.get("merged_notes", 0), ","), 20)
                kv("体积", "%s → %s" % (human(res["before"]), human(res["after"])), 20)
            else:
                res = run_media_dedupe(db, backup_root=args.backup_root)
                print()
                print(bold("附件去重结果"))
                kv("改写引用", "%s 个文件" % format(res.get("files", 0), ","), 20)
                kv("涉及笔记", format(res.get("notes", 0), ","), 20)
                kv("可回收", human(res.get("dup_bytes", 0)), 20)
            kv("备份", res.get("backup", "-"), 20)
        except Exception as exc:
            fail("执行失败：%s" % exc)
            if was_running and not args.no_reopen:
                reopen_anki()
            return 4
        if was_running and not args.no_reopen:
            reopen_anki()
            ok("已重新打开 Anki")
        print()
        print(yellow("下一步："))
        print("  1) Anki →「工具 → 检查数据库」")
        if args.dedupe_media:
            print("  2) 「工具 → 检查媒体」→ 删除未使用文件")
        print("  3) 同步")
        return 0

    if not args.compress:
        st = build_report(db)
        print_report(st, db)
        if args.md:
            path = write_markdown(st, os.path.expanduser(args.md))
            ok("报告已保存：%s" % path)
        if args.report or args.md:
            return 0
        if not sys.stdin.isatty():
            return 0
        return menu_loop(db)

    # 压缩分支
    purge_before = None
    if args.purge_before:
        purge_before = int(datetime.datetime.strptime(
            args.purge_before, "%Y-%m-%d").timestamp() * 1000)
    elif args.purge_days:
        purge_before = int((time.time() - args.purge_days * 86400) * 1000)

    st = build_report(db)
    print_report(st, db)
    if not args.yes or args.dry_run:
        compress(db, purge_before_ms=purge_before,
                 merge_models=args.merge_models, dry_run=True,
                 backup_root=args.backup_root)
        warn("当前为 dry-run 演练（未关 Anki、未改任何数据）；确认后加 --yes 真实执行。")
        return 0

    is_real = os.path.abspath(db) == os.path.abspath(DB_PATH)
    was_running = bool(anki_pids()) if is_real else False
    if was_running:
        okflag, msg = close_anki()
        if not okflag:
            fail(msg)
            return 3
        ok(msg)

    try:
        res = compress(db, purge_before_ms=purge_before,
                       merge_models=args.merge_models, dry_run=args.dry_run,
                       backup_root=args.backup_root)
    except Exception as exc:
        fail("压缩失败：%s" % exc)
        if was_running and not args.no_reopen:
            reopen_anki()
        return 4
    finally:
        pass

    if args.dry_run:
        return 0

    print()
    print(bold("压缩结果"))
    kv("压缩前", human(res["before"]), 20)
    kv("压缩后", human(res["after"]), 20)
    kv("释放", human(max(0, res["before"] - res["after"])), 20)
    kv("备份", res.get("backup", "-"), 20)
    print()
    print(yellow("下一步："))
    print("  1) 在 Anki 里执行「工具 → 检查数据库」")
    print("  2) 点同步，等待全量上传完成")
    print()

    if was_running and not args.no_reopen:
        reopen_anki()
        ok("已重新打开 Anki")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已取消")
        sys.exit(130)
