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


def gutter_x(im, search=0.18, min_drop=4):
    """找中缝：页面中央附近最暗的一列；没有明显暗线就回退到中点。"""
    from PIL import Image

    W, H = im.size
    gw = 200
    gh = max(1, int(H * gw / max(1, W)))
    g = im.convert("L").resize((gw, gh), Image.BOX)
    px = g.load()
    lo, hi = int(gw * (0.5 - search / 2)), int(gw * (0.5 + search / 2))
    col_means = []
    for x in range(lo, max(lo + 1, hi)):
        col_means.append((sum(px[x, y] for y in range(gh)) / float(gh), x))
    if not col_means:
        return W // 2
    val, best = min(col_means)
    others = [v for v, _ in col_means if abs(_ - best) > 1]
    if not others or val > sum(others) / len(others) - min_drop:
        return W // 2
    return int(best * W / float(gw))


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
    """裁底部页码带并增强；side = full | L | R。高度按比例取，兼容竖屏/横屏截图。"""
    from PIL import Image, ImageOps

    im = Image.open(f).convert("L")
    w, h = im.size
    band = max(60, int(h * 0.055))
    boxes = {
        "full": (0, h - band, w, h),
        "L": (0, h - band, w // 2, h),
        "R": (w // 2, h - band, w, h),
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
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.match(r"page_(\d+)$", name)
    if m:
        return int(m.group(1)), None
    return None, None


def judge_page(exp_l, exp_r, nums, pairs, chapter_marker=None):
    """纯判定：给定左右半页 OCR 数字、成对页码、扉页标记，返回该屏结论。

    nums: {"full"/"L"/"R": set(int)}
    pairs: [(a,b), …] 形如 (54,55)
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


def cmd_page_numbers(args):
    """用 OCR 复核每张截图的实际页码——这一步不能用拼图缩略图肉眼判断。

    判定收紧（旧版「底部条里出现过这个数字就算 ok」会假通过）：
      - 左页码必须出现在左半页底部条，右页码必须出现在右半页底部条；
      - 或整屏底部条出现成对的「N/N+1」；
      - 右页读不到但读到章标题 → 扉页合理缺页；
      - 出现别的页码对 → 记 mismatch，交由人工复核；
      - --strict 时有异常直接退出码 2（阻断后续出卡）。
    """
    from weread_ocr import ensure_binary  # type: ignore

    binary = ensure_binary(args.ocr_bin) if args.ocr_bin else ensure_binary()
    files = page_files(args.workdir)
    if not files:
        raise SystemExit("没有找到 pages/page_*.png")

    import tempfile

    entries, warnings, totals = [], [], set()
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            name = basename(f)
            exp_l, exp_r = expected_pages(name)
            texts = {}
            nums = {}
            pairs = []
            for side in ("full", "L", "R"):
                strip = os.path.join(tmp, "%s_%s.png" % (name, side))
                make_page_strip(f, side, strip, scale=max(3, args.scale))
                texts[side] = ocr_text(binary, strip)
                nums[side] = {int(n) for n in NUM_RE.findall(texts[side])}
                pairs += [(int(a), int(b)) for a, b in PAGE_RE.findall(texts[side])]
            for t in re.findall(r"\d{1,4}\s*[/／]\s*(\d{1,4})", texts["full"]):
                totals.add(int(t))

            pair_hit = bool(pairs) and any(p == (exp_l, exp_r) for p in pairs)
            chapter_marker = None
            if not ((exp_r is None) or (exp_r in nums["R"]) or pair_hit):
                header = os.path.join(tmp, name + "_hdr.png")
                make_right_header_strip(f, header)
                chapter_marker = re.search(
                    r"Chapter\s*\d|第\s*\d+\s*章|本章小结", ocr_text(binary, header))
            verdict = judge_page(exp_l, exp_r, nums, pairs, chapter_marker)
            left_ok = verdict["left_ok"]
            right_ok = verdict["right_ok"]
            right_absent = verdict["right_absent_chapter_title"]
            mismatch = verdict["mismatch_pairs"]
            ok = verdict["ok"]
            confidence = verdict["confidence"]

            entry = {
                "file": os.path.basename(f),
                "expected": [exp_l, exp_r],
                "detected_left": sorted(nums["L"]),
                "detected_right": sorted(nums["R"]),
                "pairs": ["%d/%d" % p for p in pairs],
                "left_ok": left_ok,
                "right_ok": right_ok,
                "right_absent_chapter_title": right_absent,
                "mismatch_pairs": mismatch,
                "confidence": confidence,
                "ok": ok,
            }
            entries.append(entry)
            if not ok:
                warnings.append("%s: 预期 %s/%s，左=%s 右=%s 成对=%s 其他=%s" % (
                    os.path.basename(f), exp_l, exp_r,
                    sorted(nums["L"])[:6], sorted(nums["R"])[:6],
                    entry["pairs"][:4], mismatch[:3]))

    result = {
        "checked": len(entries),
        "ok": not warnings,
        "total_pages": sorted(totals),
        "entries": entries,
        "warnings": warnings,
        "hint": "页码 OCR 可能漏读；ok=false 时用增强截图人工复核，不要据此直接删页",
    }
    if len(totals) > 1:
        result["warnings"].append("全书总页数不一致：%s（可能是混入了别的书/版本）"
                                  % sorted(totals))
        result["ok"] = False
    out = os.path.join(args.workdir, "page-map.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("page-numbers: %d 张，异常 %d 张 → %s" % (len(entries), len(warnings), out))
    for w in warnings:
        print("  WARN " + w)
    if args.strict and warnings:
        print("strict: 页码异常，阻断后续步骤（修好或去掉 --strict）", file=sys.stderr)
        sys.exit(2)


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
    ap.add_argument("command", choices=["split", "ocr", "page-numbers", "merge",
                                        "contact", "all"])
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
    args = ap.parse_args()

    steps = {
        "split": cmd_split,
        "ocr": cmd_ocr,
        "page-numbers": cmd_page_numbers,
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
        for name in ("split", "ocr", "page-numbers", "merge", "contact"):
            steps[name](args)
    else:
        steps[args.command](args)


if __name__ == "__main__":
    main()
