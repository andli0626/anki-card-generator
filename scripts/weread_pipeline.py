#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信读书截图 → 可整理文本的确定性流水线（拆分 / OCR / 页码复核 / 汇总 / 拼图）。

语义部分（章节结构还原、表格与代码重建、人工校对）必须由模型完成；
本脚本只负责不值得反复手写的确定性步骤，避免每次任务重写临时脚本。

目录约定：<workdir>/pages/page_054-055.png …
  split          → <workdir>/text/{name}_L.png、_R.png
  ocr            → <workdir>/text2/*.png（增强）与 text/*.txt
  page-numbers   → <workdir>/page-map.json（用 OCR 复核实际页码，禁止靠拼图缩略图肉眼判断）
  merge          → <workdir>/all_raw.txt（按页汇总，带 PAGE 分隔）
  contact        → <workdir>/contact_sheet.png（给人快速浏览）
  all            → 依次跑完以上五步

用法：
  python3 weread_pipeline.py all --workdir ./微信读书-第三章
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OCR_PY = os.path.join(HERE, "weread_ocr.py")

PAGE_RE = re.compile(r"(\d{1,4})\s*[/／]\s*(\d{1,4})")
NUM_RE = re.compile(r"\d{1,4}")


def page_files(workdir):
    return sorted(glob.glob(os.path.join(workdir, "pages", "page_*.png")))


def basename(f):
    return os.path.splitext(os.path.basename(f))[0]


def cmd_split(args):
    from PIL import Image

    text_dir = os.path.join(args.workdir, "text")
    os.makedirs(text_dir, exist_ok=True)
    files = page_files(args.workdir)
    if not files:
        raise SystemExit("没有找到 pages/page_*.png")
    for f in files:
        im = Image.open(f)
        w, h = im.size
        name = basename(f)
        if args.split_mode == "single":
            im.save(os.path.join(text_dir, name + "_L.png"))
            continue
        cut = gutter_x(im) if args.split_mode == "gutter" else w // 2
        cut = max(1, min(w - 1, cut))
        im.crop((0, 0, cut, h)).save(os.path.join(text_dir, name + "_L.png"))
        im.crop((cut, 0, w, h)).save(os.path.join(text_dir, name + "_R.png"))
    print("split(%s): %d 屏 → %s" % (
        args.split_mode, len(files),
        "%d 单页" % (len(files) * 2) if args.split_mode != "single" else "%d 单页（单页模式）" % len(files)))


def gutter_x(im, search=0.30, min_gap=0.004, ink_delta=45):
    """找中缝：页面中央附近「最干净」的一列。

    旧版找最暗列，遇到带底纹/插图的页面会把正文列当暗线（实测把 2584 宽的
    双页切在 1059/1485，正文被切掉半行）。真实中缝是**没有字**的窄带：
    这里按「该列墨迹像素数」找连续空带，居中者优先，找不到才回退中点。
    """
    from PIL import Image

    W, H = im.size
    gw = 800
    gh = max(1, int(H * gw / float(max(1, W))))
    g = im.convert("L").resize((gw, gh), Image.BOX)
    px = list(g.getdata())
    hist = [0] * 256
    for v in px:
        hist[v] += 1
    total = float(len(px))
    acc, bg = 0, 255
    for v in range(256):
        acc += hist[v]
        if acc >= total * 0.5:
            bg = v
            break
    thresh = bg - ink_delta

    cols = []
    for x in range(gw):
        c = 0
        for y in range(gh):
            if px[y * gw + x] < thresh:
                c += 1
        cols.append(c)

    lo, hi = int(gw * (0.5 - search / 2)), int(gw * (0.5 + search / 2))
    limit = max(1, int(gh * 0.004))
    runs, start = [], None
    for x in range(lo, hi):
        if cols[x] <= limit:
            start = x if start is None else start
        else:
            if start is not None:
                runs.append((start, x - 1))
                start = None
    if start is not None:
        runs.append((start, hi - 1))

    need = max(2, int(gw * min_gap))
    runs = [r for r in runs if r[1] - r[0] + 1 >= need]
    if runs:
        best = min(runs, key=lambda r: abs((r[0] + r[1]) / 2.0 - gw / 2.0))
        return int((best[0] + best[1] + 1) / 2.0 * W / float(gw))
    return W // 2


def cmd_ocr(args):
    text_dir = os.path.join(args.workdir, "text")
    if not os.path.isdir(text_dir) or not glob.glob(os.path.join(text_dir, "*.png")):
        raise SystemExit("请先运行 split：%s 下没有 png" % text_dir)
    cmd = [sys.executable, OCR_PY, "--batch", text_dir,
           "--enhanced", os.path.join(args.workdir, "text2"),
           "--scale", str(args.scale)]
    if args.ocr_bin:
        cmd += ["--bin", args.ocr_bin]
    subprocess.run(cmd, check=True)


def make_page_strip(f, side, out, scale=3):
    """裁底部页码带并做「中值背景差分」二值化。

    直接 OCR 页码带在实书（浅灰小字 + 纸纹底）上经常整条读空；
    取中值滤波当背景、与原图相减，只留下笔画的暗部，再二值化放大，
    Vision 才能稳定识别（实书回归：5/228、6/228 可读）。
    """
    from PIL import Image, ImageChops, ImageFilter, ImageOps

    im = Image.open(f).convert("L")
    w, h = im.size
    band = max(60, int(h * 0.07))
    boxes = {
        "full": (0, h - band, w, h),
        "L": (0, h - band, w // 2, h),
        "R": (w // 2, h - band, w, h),
    }
    strip = im.crop(boxes[side])
    bg = strip.filter(ImageFilter.MedianFilter(9))
    diff = ImageChops.subtract(bg, strip)
    strip = ImageOps.invert(diff.point(lambda p: 0 if p > 22 else 255))
    strip = strip.resize((strip.width * scale, strip.height * scale), Image.LANCZOS)
    canvas = Image.new("L", (strip.width, strip.height + 16), "white")
    canvas.paste(strip, (0, 8))
    canvas.save(out)


def make_right_header_strip(f, out):
    """裁右页上半部（扉页大标题所在区域）并增强，用于识别章节扉页。"""
    from PIL import Image, ImageOps

    im = Image.open(f).convert("L")
    w, h = im.size
    strip = im.crop((w // 2, 0, w, int(h * 0.45)))
    strip = strip.resize((strip.width * 2, strip.height * 2), Image.LANCZOS)
    strip = ImageOps.autocontrast(strip, cutoff=1)
    strip.save(out)


def ocr_text(binary, image):
    proc = subprocess.run([binary, image], capture_output=True, text=True)
    return proc.stdout if proc.returncode == 0 else ""


def expected_pages(name):
    m = re.match(r"page_(\d+)-(\d+)$", name)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.match(r"page_(\d+)$", name)
    if m:
        return int(m.group(1)), None
    return None, None


def judge_page(exp_l, exp_r, nums, pairs, chapter_marker=None):
    """纯判定：给定左右半页 OCR 数字、成对页码、扉页标记，返回该屏结论。

    nums: {"L": set(int), "R": set(int)}
    pairs: [(a,b), …] 只放**相邻页对**（如 54/55）；「页码/总页数」不进 pairs。
    """
    pair_hit = bool(pairs) and any(p == (exp_l, exp_r) for p in pairs)
    left_ok = (exp_l in nums.get("L", set())) or pair_hit
    right_ok = (exp_r is None) or (exp_r in nums.get("R", set())) or pair_hit
    right_absent = (not right_ok) and bool(chapter_marker)
    mismatch = []
    if pairs:
        mismatch = ["%d/%d" % p for p in pairs if p != (exp_l, exp_r)]
    ok = exp_l is not None and left_ok and (right_ok or right_absent) and not mismatch
    confidence = "high" if pair_hit or (left_ok and right_ok) else (
        "medium" if right_absent else "low")
    return {
        "left_ok": left_ok,
        "right_ok": right_ok,
        "right_absent_chapter_title": right_absent,
        "mismatch_pairs": mismatch,
        "confidence": confidence,
        "ok": ok,
    }


PAGE_SEP_RE = re.compile(r"(\d{1,4})\s*[/／:：|]\s*(\d{1,4})")


def ocr_strip_boxes(binary, image, scale):
    """页码带 OCR（带坐标）。失败返回空列表，不抛异常。"""
    proc = subprocess.run([sys.executable, OCR_PY, "--image", image, "--json",
                           "--scale", str(scale)], capture_output=True, text=True)
    if proc.returncode != 0:
        return []
    try:
        return json.loads(proc.stdout).get("boxes") or []
    except ValueError:
        return []


def parse_page_text(text, total=None, expected=None):
    """解析一页页码带 OCR 文本，返回 (页码集合, 相邻页对, 总页数集合)。

    微信读书页脚印「页码 / 全书总页数」（如 3/228），不是 54/55 那种相邻页对。
    旧版把 228 当右页码，整章必然 mismatch。规则：
      - 差值 1–2 → 相邻页对；否则视为「页码 / 总页数」；
      - OCR 偶尔吞掉斜杠（"121228"），用已估出的总页数做后缀切分；
      - 切出来的数若以预期页码开头却更长（"31228" → 31），视为歧义丢弃，
        宁可报 warning，也不要假通过。
    """
    nums, pairs, totals = set(), [], set()
    tail = str(total) if total else None
    for tok in re.findall(r"[0-9][0-9/／:：| ]*", text or ""):
        tok = tok.strip().replace(" ", "")
        if not tok:
            continue
        m = PAGE_SEP_RE.search(tok)
        if m:
            a, bb = int(m.group(1)), int(m.group(2))
            if 0 < bb - a <= 2:
                pairs.append((a, bb))
            else:
                totals.add(bb)
                nums.add(a)
            continue
        if tok.isdigit():
            val = int(tok)
            if tail and tok.endswith(tail) and len(tok) > len(tail):
                core = tok[:-len(tail)]
                # OCR 把「7 / 228」读成「71228」时，斜杠被识别成 1；
                # 允许「预期页码 + 分隔符误识」后再接总页数。
                if expected is not None and core == str(expected):
                    val = int(expected)
                elif (expected is not None and core.startswith(str(expected))
                      and all(ch in "1lI|/" for ch in core[len(str(expected)):])):
                    val = int(expected)
                else:
                    val = int(core)
                    if (expected and len(core) > len(str(expected))
                            and core.startswith(str(expected))):
                        continue  # 歧义（"171228" → 171），宁缺勿错
            nums.add(val)
    return nums, pairs, totals


def cmd_page_numbers(args):
    """用 OCR 复核每张截图的实际页码——这一步不能用拼图缩略图肉眼判断。

    口径（2026-12 用真书《驾驭 Gemini 3 与 Nano Banana》回归后定稿）：
      - 左右半页各自 OCR 页码带（整条太宽时 Vision 会整条读空）；
      - 「N / 总页数」是页脚格式，不当页对；只有差 1–2 的 N/N+1 才算页对；
      - 出现与预期不符的相邻页对 → mismatch；
      - 右页读不到但读到章标题 → 扉页合理缺页；
      - --strict 时有异常直接退出码 2（阻断后续出卡）。
    """
    from weread_ocr import ensure_binary  # type: ignore

    binary = ensure_binary(args.ocr_bin) if args.ocr_bin else ensure_binary()
    files = page_files(args.workdir)
    if not files:
        raise SystemExit("没有找到 pages/page_*.png")

    import tempfile

    scale = args.scale if args.scale and args.scale > 1 else 4
    raw = []
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            texts = {}
            for side in ("L", "R"):
                strip = os.path.join(tmp, "%s_%s.png" % (basename(f), side))
                make_page_strip(f, side, strip, scale=scale)
                texts[side] = ocr_text(binary, strip)
            raw.append((f, texts))

    seen = {}
    for _, texts in raw:
        for side in ("L", "R"):
            _, _, totals = parse_page_text(texts[side])
            for t in totals:
                seen[t] = seen.get(t, 0) + 1
    book_total = max(seen.items(), key=lambda kv: kv[1])[0] if seen else None

    entries, warnings = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for f, texts in raw:
            name = basename(f)
            exp_l, exp_r = expected_pages(name)
            nl, pl, _ = parse_page_text(texts["L"], book_total, exp_l)
            nr, pr, _ = parse_page_text(texts["R"], book_total, exp_r)
            nums = {"L": nl, "R": nr}
            pairs = pl + pr
            pair_hit = bool(pairs) and any(p == (exp_l, exp_r) for p in pairs)

            chapter_marker = None
            if not ((exp_r is None) or (exp_r in nr) or pair_hit):
                header = os.path.join(tmp, name + "_hdr.png")
                make_right_header_strip(f, header)
                chapter_marker = re.search(
                    r"Chapter\s*\d|第\s*\d+\s*章|本章小结", ocr_text(binary, header))
            verdict = judge_page(exp_l, exp_r, nums, pairs, chapter_marker)
            cover = (exp_l == 1 and not nl and not nr and not pairs)
            if cover:
                verdict["ok"] = True
                verdict["confidence"] = "medium"

            entry = {
                "file": os.path.basename(f),
                "expected": [exp_l, exp_r],
                "detected_left": sorted(nl),
                "detected_right": sorted(nr),
                "pairs": ["%d/%d" % p for p in pairs],
                "book_total": book_total,
                "raw_left": texts["L"].strip()[:40],
                "raw_right": texts["R"].strip()[:40],
                "left_ok": verdict["left_ok"],
                "right_ok": verdict["right_ok"],
                "right_absent_chapter_title": verdict["right_absent_chapter_title"],
                "mismatch_pairs": verdict["mismatch_pairs"],
                "cover": cover,
                "confidence": verdict["confidence"],
                "ok": verdict["ok"],
            }
            entries.append(entry)
            if not verdict["ok"]:
                warnings.append("%s: 预期 %s/%s，左=%s 右=%s 页对=%s 不符=%s" % (
                    os.path.basename(f), exp_l, exp_r,
                    sorted(nl)[:6], sorted(nr)[:6],
                    entry["pairs"][:4], verdict["mismatch_pairs"][:3]))

    result = {
        "checked": len(entries),
        "ok": not warnings,
        "book_total": book_total,
        "entries": entries,
        "warnings": warnings,
        "hint": "页码 OCR 可能漏读（目录页常不印页码，属正常）；ok=false 时看 raw_left/raw_right 与增强截图复核，不要据此直接删页",
    }
    out = os.path.join(args.workdir, "page-map.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("page-numbers: %d 张，异常 %d 张 → %s" % (len(entries), len(warnings), out))
    for w in warnings:
        print("  WARN " + w)
    if args.strict and warnings:
        print("strict: 页码异常，阻断后续步骤（修好或去掉 --strict）", file=sys.stderr)
        sys.exit(2)


def cmd_align(args):
    """把「微信读书屏序」对齐到「书里印的页码」。

    起因（真书回归）：客户端翻页计数把整页插图、无页码的插页也算一页，
    所以文件名 page_227-228.png 里印的其实是 219/220，一章接一章越差越多。
    做法：用 page-map.json 里 OCR 到的印刷页码，按屏拟合分段偏移（每遇到
    插图页偏移就 +2），把每屏映射回印刷页码；可选 --rename 直接改文件名。
    """
    import glob as _glob
    import re as _re

    pm_path = os.path.join(args.workdir, "page-map.json")
    if not os.path.isfile(pm_path):
        raise SystemExit("缺少 page-map.json，先跑 page-numbers")
    with open(pm_path, encoding="utf-8") as fh:
        pm = json.load(fh)
    entries = pm.get("entries") or []
    if not entries:
        raise SystemExit("page-map.json 里没有 entries")

    # 1) 每屏算偏移；读不到页码的屏沿用上一屏（首屏则沿用下一屏）
    rows, prev = [], None
    for e in entries:
        exp = e.get("expected") or []
        left = (e.get("detected_left") or [None])[0]
        delta = left - exp[0] if (left is not None and exp) else None
        # 页码 OCR 偶尔把「15」读成「1572」之类，偏移量离谱的直接当没读到
        if delta is not None and abs(delta) > 15:
            delta = None
        if delta is not None:
            prev = delta
        rows.append({"file": e["file"], "expected": exp, "delta": delta,
                     "left": (e.get("detected_left") or [None])[0],
                     "right": (e.get("detected_right") or [None])[0],
                     "cover": bool(e.get("cover"))})
    # 反向补齐开头没读到页码的屏
    nxt = None
    for r in reversed(rows):
        if r["delta"] is not None:
            nxt = r["delta"]
        elif nxt is not None:
            r["delta"] = nxt
    for r in rows:
        if r["delta"] is None:
            r["delta"] = 0

    # 2) 印刷页码 = 预期 + 偏移；重复屏（批间重叠）标记为 duplicate
    last, problems, seen = None, [], {}
    for r in rows:
        if not r["expected"]:
            r["printed"] = []
            continue
        r["printed"] = [p + r["delta"] for p in r["expected"]]
        key = tuple(r["printed"])
        if key in seen:
            r["duplicate"] = seen[key]
            problems.append("%s: 与 %s 是同一屏（印刷页码 %s），已标 duplicate"
                            % (r["file"], seen[key], key))
            continue
        seen[key] = r["file"]
        if last is not None and r["printed"][0] <= last:
            problems.append("%s: 印刷页码 %s 未递增（上一屏到 %s）"
                            % (r["file"], r["printed"], last))
        if r["printed"]:
            last = r["printed"][-1]

    result = {
        "screens": len(rows),
        "offsets": sorted({r["delta"] for r in rows}),
        "rows": [{"file": r["file"], "printed": r["printed"], "delta": r["delta"],
                  "duplicate": r.get("duplicate")} for r in rows],
        "duplicates": [r["file"] for r in rows if r.get("duplicate")],
        "problems": problems,
    }
    out = os.path.join(args.workdir, "page-align.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    if getattr(args, "rename", False):
        pages = os.path.join(args.workdir, "pages")
        taken = set()
        plan = []
        for r in rows:
            if len(r["printed"]) < 2:
                continue
            new = "page_%03d-%03d.png" % (r["printed"][0], r["printed"][1])
            if r.get("duplicate"):
                new = new[:-4] + "-dup.png"
            base, k = new, 2
            while new in taken:
                new = base[:-4] + "-%d.png" % k
                k += 1
            taken.add(new)
            plan.append((r["file"], new))
        for old, new in plan:
            if old == new:
                continue
            src = os.path.join(pages, old)
            if os.path.isfile(src):
                os.rename(src, os.path.join(pages, new))
        result["renamed"] = len(plan)
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)

    print("align: %d 屏，偏移 %s%s → %s" % (
        len(rows), result["offsets"],
        "，已重命名 %d 张" % result.get("renamed", 0) if result.get("renamed") else "",
        out))
    for pr in problems[:5]:
        print("  WARN " + pr)


def cmd_merge(args):
    text_dir = os.path.join(args.workdir, "text")
    files = sorted(glob.glob(os.path.join(text_dir, "page_*_L.txt")))
    if not files:
        raise SystemExit("请先运行 ocr：%s 下没有 page_*_L.txt" % text_dir)
    out = os.path.join(args.workdir, "all_raw.txt")
    total = 0
    missing = 0
    with open(out, "w", encoding="utf-8") as fh:
        for left_txt in files:
            name = os.path.basename(left_txt)[:-6]  # 去掉 _L.txt
            pair = expected_pages(name)
            right_txt = os.path.join(text_dir, name + "_R.txt")
            sides = [("L", left_txt, pair[0])]
            if pair[1] is not None:
                sides.append(("R", right_txt, pair[1]))
            for tag, path, page in sides:
                fh.write("\n===== PAGE %s =====\n" % page)
                if os.path.exists(path):
                    with open(path, encoding="utf-8") as src:
                        fh.write(src.read().rstrip() + "\n")
                    total += 1
                else:
                    fh.write("[MISSING %s]\n" % os.path.basename(path))
                    missing += 1
    if missing:
        print("WARN merge: %d 页缺 OCR 文本（该页可能没截到/没识别）" % missing, file=sys.stderr)
    print("merge: %d 页文本 → %s" % (total, out))


def cmd_contact(args):
    from PIL import Image, ImageDraw

    files = page_files(args.workdir)
    if not files:
        raise SystemExit("没有找到 pages/page_*.png")
    thumbs = []
    for f in files:
        im = Image.open(f).convert("RGB")
        im.thumbnail((args.thumb_w, args.thumb_h))
        thumbs.append((basename(f).replace("page_", ""), im.copy()))
    cols = args.cols
    rows = (len(thumbs) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * (args.thumb_w + 10),
                               rows * (args.thumb_h + 26)), "white")
    draw = ImageDraw.Draw(canvas)
    for i, (label, im) in enumerate(thumbs):
        x = (i % cols) * (args.thumb_w + 10)
        y = (i // cols) * (args.thumb_h + 26)
        draw.text((x + 4, y + 2), label, fill="black")
        canvas.paste(im, (x, y + 18))
    out = os.path.join(args.workdir, "contact_sheet.png")
    canvas.save(out)
    print("contact: %d 张 → %s" % (len(thumbs), out))


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["split", "ocr", "page-numbers", "align",
                                        "merge", "contact", "all"])
    ap.add_argument("--workdir", required=True, help="含 pages/ 的任务目录")
    ap.add_argument("--ocr-bin", default=None, help="已编译的 Vision OCR 二进制")
    ap.add_argument("--scale", type=int, default=2, help="OCR 前放大倍数，默认 2")
    ap.add_argument("--split-mode", dest="split_mode", choices=["gutter", "midpoint", "single"],
                    default="gutter", help="双页拆分方式：gutter=找中缝（默认）/ midpoint=几何中点 / single=单页模式")
    ap.add_argument("--strict", action="store_true",
                    help="页码复核有异常时退出码 2，阻断后续步骤")
    ap.add_argument("--clean", action="store_true",
                    help="all 模式先清掉旧的 text/ text2/ all_raw.txt，避免残留页混入")
    ap.add_argument("--cols", type=int, default=5, help="拼图列数，默认 5")
    ap.add_argument("--thumb-w", type=int, default=300)
    ap.add_argument("--thumb-h", type=int, default=215)
    ap.add_argument("--rename", action="store_true",
                    help="align 时按印刷页码重命名 pages/ 里的截图")
    args = ap.parse_args()

    steps = {
        "split": cmd_split,
        "ocr": cmd_ocr,
        "page-numbers": cmd_page_numbers,
        "align": cmd_align,
        "merge": cmd_merge,
        "contact": cmd_contact,
    }
    if args.command == "all":
        if args.clean:
            import shutil
            for rel in ("text", "text2"):
                shutil.rmtree(os.path.join(args.workdir, rel), ignore_errors=True)
            raw = os.path.join(args.workdir, "all_raw.txt")
            if os.path.exists(raw):
                os.remove(raw)
        for name in ("split", "ocr", "page-numbers", "align", "merge", "contact"):
            steps[name](args)
    else:
        steps[args.command](args)


if __name__ == "__main__":
    main()
