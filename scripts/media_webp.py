#!/usr/bin/env python3
"""Anki 媒体转 WebP（并行版，含引用改写）。

- 按文件内容识别真实格式（不信扩展名），动图（GIF/APNG）跳过。
- PNG → WebP 无损；JPEG → WebP q80 + sharp_yuv。
- 新文件不小于原文件则放弃，绝不做负优化。
- 目标名冲突时自动加 -w1/-w2 后缀，不会覆盖已有媒体。
- 先编码到临时目录，成功才落到 collection.media。
- 自动备份集合到 90-备份/collection快照/webp-<tag>-<时间>/，并写 undo-webp.json。
- 默认保留原文件；确认后可用 --delete-originals 清理（先移到备份目录）。

用法：
  media_webp.py --check
  media_webp.py --limit-notes 10 --by-size --yes
  media_webp.py --jobs 8 --yes
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

HOME = os.path.expanduser("~")
DEFAULT_BASE = os.path.join(HOME, "Library", "Application Support", "Anki2", "账户 1")
DEFAULT_BACKUP_ROOTS = [
    "/Volumes/SanDis1TB/anki笔记/90-备份/collection快照",
    os.path.join(HOME, "anki-备份"),
]
# 换机覆盖：环境变量（os.pathsep 分隔）优先，其次 CLI --backup-root；见 main()。
BACKUP_ROOTS = ([x for x in os.environ.get("ANKI_WEBP_BACKUP_ROOTS", "").split(os.pathsep) if x]
                or list(DEFAULT_BACKUP_ROOTS))
SRC_RE = re.compile(r'(?:src|data)="([^"]+?\.(?:jpe?g|png))"', re.I)
CWEBP = "/opt/homebrew/bin/cwebp" if os.path.exists("/opt/homebrew/bin/cwebp") else shutil.which("cwebp")


def human(n):
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024 or unit == "GiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def connect(path):
    con = sqlite3.connect(path, timeout=60)
    con.create_collation("unicase", lambda a, b: (a.lower() > b.lower()) - (a.lower() < b.lower()))
    return con


def anki_running(base):
    try:
        out = subprocess.run(["lsof", "-t", os.path.join(base, "collection.anki2")],
                             capture_output=True, text=True).stdout.split()
        me = str(os.getpid())
        return any(pid != me for pid in out)
    except Exception:
        return False


def file_format(path):
    try:
        with open(path, "rb") as f:
            head = f.read(64 * 1024)
    except OSError:
        return "unreadable", False
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png", b"acTL" in head
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg", False
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif", True
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp", False
    return "other", False


def png_bit_depth(path):
    try:
        with open(path, "rb") as f:
            return f.read(26)[24]
    except Exception:
        return 8


def encode_one(job):
    name, src, fmt, quality, tmp = job
    try:
        if fmt == "png":
            cmd = [CWEBP, "-quiet", "-metadata", "none", "-m", "6", "-lossless", "-z", "6"]
        else:
            cmd = [CWEBP, "-quiet", "-metadata", "none", "-m", "6", "-q", str(quality), "-sharp_yuv"]
        r = subprocess.run(cmd + [src, "-o", tmp])
        ok = r.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 0
        if not ok:
            from PIL import Image
            im = Image.open(src)
            im.load()
            keep_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            im = im.convert("RGBA" if keep_alpha else "RGB")
            im.save(tmp, "WEBP", quality=100 if fmt == "png" else quality,
                    method=6, lossless=(fmt == "png"))
            ok = os.path.getsize(tmp) > 0
        return {"name": name, "ok": ok, "tmp": tmp, "size": os.path.getsize(tmp) if ok else 0}
    except Exception as e:  # noqa: BLE001
        return {"name": name, "ok": False, "tmp": tmp, "size": 0, "err": str(e)[:120]}


def verify_pixels(src, dst):
    try:
        from PIL import Image
        import numpy as np
        a = Image.open(src)
        a.load()
        mode = "RGBA" if a.mode in ("RGBA", "LA") else "RGB"
        b = Image.open(dst).convert(mode)
        if a.size != b.size:
            return False
        return bool(np.array_equal(np.asarray(a.convert(mode)), np.asarray(b)))
    except Exception:
        return None


def psnr(src, dst):
    try:
        from PIL import Image
        import numpy as np
        a = np.asarray(Image.open(src).convert("RGB"), dtype=np.float64)
        b = np.asarray(Image.open(dst).convert("RGB"), dtype=np.float64)
        if a.shape != b.shape:
            return None
        mse = ((a - b) ** 2).mean()
        return 99.0 if mse == 0 else float(10 * math.log10(255 * 255 / mse))
    except Exception:
        return None


def backup_dir(tag):
    for root in BACKUP_ROOTS:
        try:
            os.makedirs(root, exist_ok=True)
            d = os.path.join(root, f"webp-{tag}-{time.strftime('%Y%m%d-%H%M%S')}")
            os.makedirs(d, exist_ok=True)
            return d
        except Exception:
            continue
    print("WARNING: 备份根均不可写（--backup-root / ANKI_WEBP_BACKUP_ROOTS 可覆盖），回退主目录",
          file=sys.stderr)
    d = os.path.join(HOME, f"anki-webp-{tag}-{time.strftime('%Y%m%d-%H%M%S')}")
    os.makedirs(d, exist_ok=True)
    return d
    return d


def main():
    ap = argparse.ArgumentParser(description="Anki 媒体转 WebP（并行）")
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--register-media", action="store_true", help="把 media 目录里未登记的文件补进媒体库")
    ap.add_argument("--limit-notes", type=int, default=0)
    ap.add_argument("--by-size", action="store_true")
    ap.add_argument("--jpg-quality", type=int, default=80)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--limit-files", type=int, default=0, help="每轮最多处理多少个文件（分批续跑用）")
    ap.add_argument("--only", choices=["jpeg", "png"], help="只处理某一种格式")
    ap.add_argument("--no-backup", action="store_true", help="分批续跑时跳过集合备份（首轮已备份）")
    ap.add_argument("--backup-root", action="append", default=None,
                    help="集合备份根目录（可多次传；覆盖 ANKI_WEBP_BACKUP_ROOTS 环境变量与内置默认）")
    ap.add_argument("--verify", choices=["all", "sample", "none"], default="sample")
    ap.add_argument("--delete-originals", action="store_true")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.backup_root:
        BACKUP_ROOTS[:] = args.backup_root
    missing_roots = [r for r in BACKUP_ROOTS if not os.path.isdir(r)]
    if missing_roots and not args.no_backup:
        print("WARNING: 备份根不存在（将尝试创建，持续失败请用 --backup-root 覆盖）: %s"
              % ", ".join(missing_roots), file=sys.stderr)

    base = args.base
    db = os.path.join(base, "collection.anki2")
    media = os.path.join(base, "collection.media")
    if not os.path.exists(db):
        sys.exit(f"找不到集合：{db}")

    con = connect(db)
    if args.register_media:
        mdb = os.path.join(base, "collection.media.db2")
        m = sqlite3.connect(mdb, timeout=60)
        known = {r[0] for r in m.execute("select fname from media")}
        ins = []
        for f in os.listdir(media):
            if f.startswith(".") or f in known: continue
            fp = os.path.join(media, f)
            if not os.path.isfile(fp): continue
            h = hashlib.sha1()
            with open(fp, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            ins.append((f, h.hexdigest(), int(os.path.getmtime(fp)), 1))
        m.executemany("insert or replace into media(fname,csum,mtime,dirty) values(?,?,?,?)", ins)
        m.commit(); m.close()
        print(f"补登记 {len(ins)} 个文件")
        con.close()
        return 0
    rows = con.execute(
        "select id, flds from notes where flds like '%.jpg%' or flds like '%.jpeg%' "
        "or flds like '%.png%' or flds like '%.JPG%' or flds like '%.PNG%'"
    ).fetchall()

    plan = []
    files = {}
    skip = {"动图": 0, "非图片": 0, "缺失": 0}
    for nid, flds in rows:
        hits = []
        for m in SRC_RE.finditer(flds):
            name = m.group(1)
            p = os.path.join(media, name)
            if not os.path.exists(p):
                skip["缺失"] += 1
                continue
            if name not in files:
                fmt, anim = file_format(p)
                info = {"size": os.path.getsize(p), "fmt": fmt, "anim": anim, "skip": None}
                if anim:
                    info["skip"] = "动图"
                elif fmt not in ("jpeg", "png"):
                    info["skip"] = "非图片"
                files[name] = info
            if files[name]["skip"]:
                skip[files[name]["skip"]] += 1
                continue
            hits.append(name)
        if hits:
            plan.append({"nid": nid, "flds": flds, "files": hits})
            if args.limit_notes and not args.by_size and len(plan) >= args.limit_notes:
                break

    if args.limit_notes and args.by_size:
        plan.sort(key=lambda p: -max(files[f]["size"] for f in p["files"]))
        plan = plan[: args.limit_notes]

    uniq = sorted({f for p in plan for f in p["files"]}, key=lambda f: -files[f]["size"])
    if args.only:
        uniq = [f for f in uniq if files[f]["fmt"] == args.only]
    if args.limit_files:
        uniq = uniq[: args.limit_files]
    total = sum(files[f]["size"] for f in uniq)
    n_jpeg = sum(1 for f in uniq if files[f]["fmt"] == "jpeg")
    n_png = len(uniq) - n_jpeg
    print(f"计划：笔记 {len(plan)} 张、文件 {len(uniq)} 个（JPEG {n_jpeg} / PNG {n_png}，{human(total)}）")
    print(f"跳过：动图 {skip['动图']}、非图片 {skip['非图片']}、缺失 {skip['缺失']}")
    if args.check:
        con.close()
        return 0
    if anki_running(base):
        sys.exit("Anki 正在运行：先退出 Anki 再执行（本工具要写集合数据库）。")
    if not args.yes:
        sys.exit("预演模式：确认无误后加 --yes 执行。")

    if args.no_backup:
        bdir = os.environ.get("ANKI_WEBP_BACKUP", os.path.join(HOME, "anki-备份"))
        os.makedirs(bdir, exist_ok=True)
    else:
        bdir = backup_dir("trial" if args.limit_notes else "all")
        shutil.copy2(db, os.path.join(bdir, "collection.anki2"))
        print(f"集合已备份 → {bdir}")

    used = set(os.listdir(media))
    targets = {}
    for name in uniq:
        stem = os.path.splitext(name)[0]
        cand = stem + ".webp"
        i = 1
        while cand in used:
            cand = f"{stem}-w{i}.webp"
            i += 1
        used.add(cand)
        targets[name] = cand

    tmpdir = tempfile.mkdtemp(prefix="ankiwebp-")
    jobs = [(name, os.path.join(media, name), files[name]["fmt"], args.jpg_quality,
             os.path.join(tmpdir, f"{i:06d}.webp")) for i, name in enumerate(uniq)]

    results = {}
    t0 = time.time()
    done = 0
    with ProcessPoolExecutor(max_workers=args.jobs) as ex:
        futs = {ex.submit(encode_one, j): j[0] for j in jobs}
        for f in as_completed(futs):
            r = f.result()
            results[r["name"]] = r
            done += 1
            if done % 2000 == 0 or done == len(jobs):
                el = time.time() - t0
                print(f"  编码 {done}/{len(jobs)}  {el/60:.1f} 分钟  预计剩余 "
                      f"{el/max(done,1)*(len(jobs)-done)/60:.0f} 分钟", flush=True)

    mapping, failed = {}, []
    verified = {"ok": 0, "bad": 0}
    for idx, name in enumerate(uniq):
        r = results.get(name)
        if not r or not r["ok"] or r["size"] >= files[name]["size"]:
            failed.append(name)
            continue
        fmt = files[name]["fmt"]
        dst = os.path.join(media, targets[name])
        os.replace(r["tmp"], dst)
        m = {"dst": targets[name], "before": files[name]["size"], "after": r["size"], "fmt": fmt}
        need_check = 1 if (args.verify == "all") else 0
        if fmt == "png" and args.verify == "sample":
            if idx % 20 == 0 or png_bit_depth(os.path.join(media, name)) == 16:
                need_check = 1
        if need_check:
            ok = verify_pixels(os.path.join(media, name), dst)
            if ok is False:
                os.remove(dst)
                verified["bad"] += 1
                failed.append(name)
                continue
            if ok:
                verified["ok"] += 1
        elif fmt == "jpeg" and args.verify == "sample" and idx % 50 == 0:
            m["psnr"] = psnr(os.path.join(media, name), dst)
        mapping[name] = m

    print(f"编码完成：成功 {len(mapping)}，放弃/失败 {len(failed)}，"
          f"无损校验通过 {verified['ok']} / 失败 {verified['bad']}，"
          f"用时 {(time.time()-t0)/60:.1f} 分钟")

    changed = 0
    upd = []
    for p in plan:
        newf = p["flds"]
        for name in p["files"]:
            if name in mapping:
                newf = newf.replace(name, mapping[name]["dst"])
        if newf != p["flds"]:
            upd.append((newf, p["nid"]))
            changed += 1
    con.executemany("update notes set flds=?, usn=-1 where id=?", upd)
    con.execute("update col set mod=?", (int(time.time()),))
    con.commit()

    mdb = os.path.join(base, "collection.media.db2")
    if os.path.exists(mdb) and mapping:
        m = sqlite3.connect(mdb, timeout=60)
        ins = []
        for name, info in mapping.items():
            p = os.path.join(media, info["dst"])
            h = hashlib.sha1()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            ins.append((info["dst"], h.hexdigest(), int(os.path.getmtime(p)), 1))
        m.executemany("insert or replace into media(fname,csum,mtime,dirty) values(?,?,?,?)", ins)
        m.commit()
        m.close()

    tot_b = sum(v["before"] for v in mapping.values())
    tot_a = sum(v["after"] for v in mapping.values())
    undo = {"backup": bdir, "converted": mapping, "notes": changed, "failed": failed[:300]}
    undo_path = os.path.join(bdir, "undo-webp.json")
    json.dump(undo, open(undo_path, "w"), ensure_ascii=False, indent=1)

    if args.delete_originals and mapping:
        ddir = os.path.join(bdir, "originals")
        os.makedirs(ddir, exist_ok=True)
        moved = 0
        for name in mapping:
            src = os.path.join(media, name)
            if os.path.exists(src):
                shutil.move(src, os.path.join(ddir, name))
                moved += 1
        print(f"原文件已移入备份：{ddir}（{moved} 个）")

    print(f"\n结果：转换 {len(mapping)} 个，改写 {changed} 张笔记")
    if mapping:
        print(f"体积 {human(tot_b)} → {human(tot_a)}（{tot_a/tot_b*100:.1f}%），省 {human(tot_b-tot_a)}")
    print(f"回滚信息：{undo_path}")
    if args.json:
        print(json.dumps({"converted": len(mapping), "notes": changed, "before": tot_b,
                          "after": tot_a, "failed": len(failed), "undo": undo_path},
                         ensure_ascii=False))
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
