#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki_repair_v1_templates.py — 修复一期（anki_slim_notes）写坏的模板/类型配置（维护工具，默认 dry-run）。

历史背景：一期旧版 pb_replace 有字节省拼接 bug，导致部分模板 config 和类型 CSS 被包进多余的
protobuf envelope。本工具从一期前的备份库取原始 config，重放一期计划并用修复版 pb_replace
计算目标模板/CSS，再写入目标库。

安全口径（2026-12-30 起）：
  - 默认 dry-run：不关 Anki、不 fold_wal、不改原库，只把目标库快照复制到临时目录，在副本上
    完整执行改写、逐字节校验与 integrity_check，退出即清理副本。
  - 只有显式传 --yes 才写目标库；真写前强制全量备份目标库（可用 --backup-root 指定位置）。
  - 只有目标库等于本机默认 Anki 库 DB_PATH 时才在 --yes 下执行 close_anki()，避免修副本时误关用户 Anki。

用法：
  anki_repair_v1_templates.py                                  # dry-run 演练（零副作用）
  anki_repair_v1_templates.py --collection /path/copy.anki2    # 指定目标库演练
  anki_repair_v1_templates.py --yes --backup-root /path/baks   # 真实写库（先备份）
"""

import argparse
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anki_optimize import (  # noqa: E402
    DB_PATH, backup_collection, close_anki, fold_wal, human, kv, make_snapshot,
    ok, fail, open_conn, pick_backup_root, title, unicase, warn,
)
from anki_slim_notes import (  # noqa: E402
    apply_base_renames, apply_text_renames, build_plan, pb_get, pb_iter, pb_replace,
)

BACKUP_DB = ("/Volumes/SanDis1TB/anki笔记/90-备份/collection快照/"
             "anki-backup-20261213-192200/collection.anki2")
PB_TAGS = (0x0A, 0x12, 0x1A, 0x22, 0x2A, 0x32)   # wt=2 的常见 tag 首字节


def no_envelope(val):
    """值不应再以 protobuf tag 开头（原值是 {{…}} / <div…> / /*… 等文本）。"""
    return not val or val[0] not in PB_TAGS


def open_readonly(path):
    """只读方式打开 SQLite（含 unicase collation），绝不在备份库上写事务或折叠 WAL。"""
    uri = "file:%s?mode=ro" % urllib.parse.quote(os.path.abspath(path))
    conn = sqlite3.connect(uri, uri=True)
    conn.create_collation("unicase", unicase)
    return conn


def apply_plans(bak, target, plans):
    """在 target 连接上执行改写与复核（dry-run 时 target 指向临时快照），返回统计字典。"""
    now = int(time.time())
    fixed_tpl = fixed_nt = skipped = 0
    for p, _rows, _blobs, _cfg in plans:
        if not (p.prefix or p.renames or p.base_renames):
            continue
        row = bak.execute("select config from templates where ntid=?",
                          (p.mid,)).fetchone()
        if not row:
            skipped += 1
            continue
        oblob = row[0]
        ocfg = bak.execute("select config from notetypes where id=?",
                           (p.mid,)).fetchone()[0]

        # 重放一期模板变换（修复版 pb_replace）
        nb = oblob
        if p.prefix:
            q = pb_get(nb, 1).decode("utf-8", "ignore")
            nb = pb_replace(nb, 1, (p.prefix + q).encode("utf-8"))
        exp1 = pb_get(nb, 1)
        exp2 = pb_get(nb, 2)
        for fno in (1, 2):
            v = pb_get(nb, fno)
            if v:
                t = apply_base_renames(
                    apply_text_renames(v.decode("utf-8", "ignore"),
                                       p.renames), p.base_renames)
                nb = pb_replace(nb, fno, t.encode("utf-8"))
        exp1 = apply_base_renames(
            apply_text_renames(exp1.decode("utf-8", "ignore"), p.renames),
            p.base_renames).encode("utf-8") if exp1 else exp1
        exp2 = apply_base_renames(
            apply_text_renames(exp2.decode("utf-8", "ignore"), p.renames),
            p.base_renames).encode("utf-8") if exp2 else exp2

        # 类型 CSS
        ncfg = ocfg
        exp3 = None
        if p.renames or p.base_renames:
            css = (pb_get(ocfg, 3) or b"").decode("utf-8", "ignore")
            exp3 = apply_base_renames(
                apply_text_renames(css, p.renames), p.base_renames)
            ncfg = pb_replace(ocfg, 3, exp3.encode("utf-8"))

        # 严格校验：字段值逐字节等于期望文本
        r1 = pb_get(nb, 1)
        r2 = pb_get(nb, 2)
        if r1 != exp1 or (exp2 is not None and r2 != exp2):
            fail("类型 %s 模板校验不等，跳过" % p.name)
            skipped += 1
            continue
        if exp3 is not None and pb_get(ncfg, 3) != exp3.encode("utf-8"):
            fail("类型 %s CSS 校验不等，跳过" % p.name)
            skipped += 1
            continue
        target.execute("update templates set config=?, usn=-1, mtime_secs=? "
                       "where ntid=?", (nb, now, p.mid))
        target.execute("update notetypes set config=?, usn=-1, mtime_secs=? "
                       "where id=?", (ncfg, now, p.mid))
        fixed_tpl += 1
        fixed_nt += 1
    target.execute("update col set scm=?, mod=?",
                   (int(time.time() * 1000), now))
    target.commit()

    # 复核：从 target 重读并检查结构形态
    bad = 0
    for p, _rows, _blobs, _cfg in plans:
        if not (p.prefix or p.renames or p.base_renames):
            continue
        row = target.execute("select config from templates where ntid=?",
                             (p.mid,)).fetchone()
        if not row:
            continue
        fs = [(f, wt) for f, wt, _s, _a, _b in pb_iter(row[0])]
        if not fs or fs[0][0] != 1:
            bad += 1
    chk = target.execute("pragma integrity_check").fetchone()[0]
    return {"fixed_tpl": fixed_tpl, "fixed_nt": fixed_nt, "skipped": skipped,
            "bad": bad, "integrity": chk}


def build_arg_parser():
    ap = argparse.ArgumentParser(description="修复一期模板/类型配置（默认 dry-run，--yes 才写目标库）")
    ap.add_argument("--collection", default=DB_PATH, help="目标 collection.anki2（默认本机 Anki 库）")
    ap.add_argument("--backup-db", default=BACKUP_DB, help="一期前的备份库路径（只读）")
    ap.add_argument("--yes", action="store_true", help="真实写入目标库（默认 dry-run 不改原库）")
    ap.add_argument("--backup-root", default=None, help="--yes 时的目标库备份根目录")
    ap.add_argument("--no-reopen", action="store_true", help="保留参数兼容；本脚本写库后不自动重开 Anki")
    return ap


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    target_db = os.path.abspath(os.path.expanduser(args.collection))
    bak_db = os.path.abspath(os.path.expanduser(args.backup_db))
    real_target = target_db == os.path.abspath(DB_PATH)

    if not os.path.exists(bak_db):
        fail("找不到一期前备份库 %s" % bak_db)
        return 1
    if not os.path.exists(target_db):
        fail("找不到目标库 %s" % target_db)
        return 1

    title("修复一期模板/类型配置 · %s" % ("执行写入" if args.yes else "演练 dry-run（不改原库）"))
    kv("目标库", target_db, 26)
    kv("一期前备份", bak_db, 26)

    bak = open_readonly(bak_db)
    workdir = None
    real = None
    try:
        plans = build_plan(bak)
        if not args.yes:
            # dry-run：复制主库+WAL 到临时目录，在副本上跑完整改写与复核；绝不 close_anki / fold_wal
            workdir = tempfile.mkdtemp(prefix="anki-repair-dry-")
            snap = make_snapshot(target_db, workdir)
            real = open_conn(snap)
            res = apply_plans(bak, real, plans)
            real.close()
            real = None
            kv("修复模板", "%d 个（快照内）" % res["fixed_tpl"], 26)
            kv("修复类型 CSS", "%d 个（快照内）" % res["fixed_nt"], 26)
            kv("跳过", "%d 个" % res["skipped"], 26)
            kv("快照异常配置", "%d 个" % res["bad"], 26)
            kv("快照 integrity_check", res["integrity"], 26)
            if res["bad"] or res["integrity"] != "ok":
                fail("演练校验未通过（原库未被改动）")
                return 1
            warn("演练结束：原库未被修改，也未关闭 Anki。确认无误后加 --yes 真实写入。")
            return 0

        # --yes 真写：目标为默认真实库时先关 Anki；任何目标写前都必须全量备份
        if real_target:
            good, msg = close_anki()
            if not good:
                fail("无法关闭 Anki：%s" % msg)
                return 1
            ok("Anki 已退出（%s）" % msg)
        fold_wal(target_db)
        bak_root = args.backup_root or (pick_backup_root() if real_target
                                        else tempfile.mkdtemp(prefix="anki-repair-bak-"))
        dest, bsize = backup_collection(target_db, bak_root)
        ok("写前已全量备份目标库（%s）→ %s" % (human(bsize), dest))

        real = open_conn(target_db)
        res = apply_plans(bak, real, plans)
        real.close()
        real = None
        kv("修复模板", "%d 个" % res["fixed_tpl"], 26)
        kv("修复类型 CSS", "%d 个" % res["fixed_nt"], 26)
        kv("跳过", "%d 个" % res["skipped"], 26)
        ok("全库复核：异常配置 %d 个" % res["bad"])
        ok("integrity_check = %s" % res["integrity"]) if res["integrity"] == "ok" else fail(res["integrity"])
        if res["bad"] or res["integrity"] != "ok":
            return 1
        return 0
    finally:
        if real is not None:
            real.close()
        bak.close()
        if workdir:
            shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
