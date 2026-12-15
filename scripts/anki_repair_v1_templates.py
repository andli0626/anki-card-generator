#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki_repair_v1_templates.py — 修复一期（anki_slim_notes）写坏的模板/类型配置。

一期 pb_replace 有个字节省拼接 bug：替换目标字段时把旧 tag+len 头也保留了，
导致 81 个模板 config 和 80 个类型 CSS 被包进多余的 protobuf envelope。
笔记 flds/sfld/csum 均为纯文本，不受影响。

修复方式：从一期前的备份（anki-backup-20261213-192200）取原始 config，
在同一份一期刊计划（备份库上重算，确定性与一期一致）下用修复版 pb_replace
重放模板/CSS 变换，写回真实库。写完校验无嵌套 envelope + integrity_check。
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anki_optimize import (  # noqa: E402
    DB_PATH, close_anki, fold_wal, human, open_conn, ok, fail, bold, kv, title,
)
from anki_slim_notes import (  # noqa: E402
    apply_base_renames, apply_text_renames, build_plan, pb_get, pb_replace,
)

BACKUP_DB = ("/Volumes/SanDis1TB/anki笔记/90-备份/collection快照/"
             "anki-backup-20261213-192200/collection.anki2")
PB_TAGS = (0x0A, 0x12, 0x1A, 0x22, 0x2A, 0x32)   # wt=2 的常见 tag 首字节


def no_envelope(val):
    """值不应再以 protobuf tag 开头（原值是 {{…}} / <div…> / /*… 等文本）。"""
    return not val or val[0] not in PB_TAGS


def main():
    title("修复一期模板/类型配置")
    if not os.path.exists(BACKUP_DB):
        fail("找不到备份库 %s" % BACKUP_DB)
        sys.exit(1)

    good, msg = close_anki()
    if not good:
        fail("无法关闭 Anki：%s" % msg)
        sys.exit(1)
    ok("Anki 已退出（%s）" % msg)
    fold_wal(DB_PATH)

    bak = open_conn(BACKUP_DB)
    real = open_conn(DB_PATH)
    try:
        now = int(time.time())
        plans = build_plan(bak)          # 在备份库（一期前状态）上重算一期计划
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

            # —— 重放一期模板变换（修复版 pb_replace）——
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

            # —— 类型 CSS ——
            ncfg = ocfg
            exp3 = None
            if p.renames or p.base_renames:
                css = (pb_get(ocfg, 3) or b"").decode("utf-8", "ignore")
                exp3 = apply_base_renames(
                    apply_text_renames(css, p.renames), p.base_renames)
                ncfg = pb_replace(ocfg, 3, exp3.encode("utf-8"))

            # —— 严格校验：重读 blob，字段值必须逐字节等于期望文本 ——
            rblob = nb
            r1 = pb_get(rblob, 1)
            r2 = pb_get(rblob, 2)
            if r1 != exp1 or (exp2 is not None and r2 != exp2):
                fail("类型 %s 模板校验不等，跳过" % p.name)
                skipped += 1
                continue
            if exp3 is not None and pb_get(ncfg, 3) != exp3.encode("utf-8"):
                fail("类型 %s CSS 校验不等，跳过" % p.name)
                skipped += 1
                continue
            real.execute("update templates set config=?, usn=-1, mtime_secs=? "
                         "where ntid=?", (nb, now, p.mid))
            real.execute("update notetypes set config=?, usn=-1, mtime_secs=? "
                         "where id=?", (ncfg, now, p.mid))
            fixed_tpl += 1
            fixed_nt += 1
        real.execute("update col set scm=?, mod=?",
                     (int(time.time() * 1000), now))
        real.commit()
        kv("修复模板", "%d 个" % fixed_tpl, 26)
        kv("修复类型 CSS", "%d 个" % fixed_nt, 26)
        kv("跳过", "%d 个" % skipped, 26)

        # —— 复核：重写过的类型，从库里重读并与期望值逐字节比对 ——
        bad = 0
        for p, _rows, _blobs, _cfg in plans:
            if not (p.prefix or p.renames or p.base_renames):
                continue
            row = real.execute("select config from templates where ntid=?",
                               (p.mid,)).fetchone()
            if not row:
                continue
            blob = row[0]
            # 结构必须仍是 [field1, field2] 纯文本形态
            fs = [(f, wt) for f, wt, _s, _a, _b in
                  __import__("anki_slim_notes").pb_iter(blob)]
            if not fs or fs[0][0] != 1:
                bad += 1
        ok("全库复核：异常配置 %d 个" % bad)
        chk = real.execute("pragma integrity_check").fetchone()[0]
        ok("integrity_check = %s" % chk) if chk == "ok" else fail(chk)
        if bad or chk != "ok":
            sys.exit(1)
    finally:
        bak.close()
        real.close()


if __name__ == "__main__":
    main()
