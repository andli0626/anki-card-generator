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

    os.makedirs(os.path.join(args.workdir, "text"), exist_ok=True)
    files = page_files(args.workdir)
    if not files:
        raise SystemExit("没有找到 pages/page_*.png")
    for f in files:
        im = Image.open(f)
        w, h = im.size
        mid = w // 2
        name = basename(f)
        im.crop((0, 0, mid, h)).save(os.path.join(args.workdir, "text", name + "_L.png"))
        im.crop((mid, 0, w, h)).save(os.path.join(args.workdir, "text", name + "_R.png"))
    print("split: %d 屏 → %d 单页" % (len(files), len(files) * 2))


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
    """裁底部页码带并增强；side = full | L | R。"""
    from PIL import Image, ImageOps

    im = Image.open(f).convert("L")
    w, h = im.size
    boxes = {
        "full": (0, h - 110, w, h),
        "L": (0, h - 110, w // 2, h),
        "R": (w // 2, h - 110, w, h),
    }
    strip = im.crop(boxes[side])
    strip = strip.resize((strip.width * scale, strip.height * scale), Image.LANCZOS)
    strip = ImageOps.autocontrast(strip, cutoff=2)
    strip.save(out)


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
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def cmd_page_numbers(args):
    """用 OCR 复核每张截图的实际页码——这一步不能用拼图缩略图肉眼判断。"""
    from weread_ocr import ensure_binary  # type: ignore

    binary = ensure_binary(args.ocr_bin) if args.ocr_bin else ensure_binary()
    files = page_files(args.workdir)
    if not files:
        raise SystemExit("没有找到 pages/page_*.png")

    import tempfile

    entries, warnings = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            name = basename(f)
            exp_l, exp_r = expected_pages(name)
            texts = {}
            found = []
            for side in ("full", "L", "R"):
                strip = os.path.join(tmp, "%s_%s.png" % (name, side))
                make_page_strip(f, side, strip)
                texts[side] = ocr_text(binary, strip)
                found += [int(a) for a, _ in PAGE_RE.findall(texts[side])]
                found += [int(n) for n in NUM_RE.findall(texts[side])]
            found = sorted(set(found))

            left_ok = exp_l in found
            right_ok = exp_r in found
            # 章节扉页的右半是大标题，本来就没有页码；在读不到右页码时
            # 额外 OCR 右页上半部，读到章标题才视为「合理缺页」，避免漏读被误判为扉页
            chapter_marker = None
            if not right_ok:
                header = os.path.join(tmp, name + "_hdr.png")
                make_right_header_strip(f, header)
                chapter_marker = re.search(
                    r"Chapter\s*\d|第\s*\d\s*章|本章小结", ocr_text(binary, header))
            right_absent = (not right_ok) and bool(chapter_marker)
            ok = left_ok and (right_ok or right_absent)

            entry = {
                "file": os.path.basename(f),
                "expected": [exp_l, exp_r],
                "detected": found,
                "left_ok": left_ok,
                "right_ok": right_ok,
                "right_absent_chapter_title": right_absent,
                "ok": ok,
            }
            entries.append(entry)
            if not ok:
                warnings.append("%s: 预期 %d/%d，OCR 读到 %s" % (
                    os.path.basename(f), exp_l, exp_r, found))

    result = {
        "checked": len(entries),
        "ok": not warnings,
        "entries": entries,
        "warnings": warnings,
        "hint": "页码 OCR 可能漏读；ok=false 时用增强截图人工复核，不要据此直接删页",
    }
    out = os.path.join(args.workdir, "page-map.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("page-numbers: %d 张，异常 %d 张 → %s" % (len(entries), len(warnings), out))
    for w in warnings:
        print("  WARN " + w)


def cmd_merge(args):
    text_dir = os.path.join(args.workdir, "text")
    files = sorted(glob.glob(os.path.join(text_dir, "page_*_L.txt")))
    if not files:
        raise SystemExit("请先运行 ocr：%s 下没有 page_*_L.txt" % text_dir)
    out = os.path.join(args.workdir, "all_raw.txt")
    total = 0
    with open(out, "w", encoding="utf-8") as fh:
        for left_txt in files:
            name = os.path.basename(left_txt)[:-6]  # 去掉 _L.txt
            pair = expected_pages(name)
            right_txt = os.path.join(text_dir, name + "_R.txt")
            for tag, path in (("L", left_txt), ("R", right_txt)):
                page = pair[0] if tag == "L" else pair[1]
                fh.write("\n===== PAGE %s =====\n" % page)
                if os.path.exists(path):
                    with open(path, encoding="utf-8") as src:
                        fh.write(src.read().rstrip() + "\n")
                    total += 1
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
    ap.add_argument("command", choices=["split", "ocr", "page-numbers", "merge",
                                        "contact", "all"])
    ap.add_argument("--workdir", required=True, help="含 pages/ 的任务目录")
    ap.add_argument("--ocr-bin", default=None, help="已编译的 Vision OCR 二进制")
    ap.add_argument("--scale", type=int, default=2, help="OCR 前放大倍数，默认 2")
    ap.add_argument("--cols", type=int, default=5, help="拼图列数，默认 5")
    ap.add_argument("--thumb-w", type=int, default=300)
    ap.add_argument("--thumb-h", type=int, default=215)
    args = ap.parse_args()

    steps = {
        "split": cmd_split,
        "ocr": cmd_ocr,
        "page-numbers": cmd_page_numbers,
        "merge": cmd_merge,
        "contact": cmd_contact,
    }
    if args.command == "all":
        for name in ("split", "ocr", "page-numbers", "merge", "contact"):
            steps[name](args)
    else:
        steps[args.command](args)


if __name__ == "__main__":
    main()
