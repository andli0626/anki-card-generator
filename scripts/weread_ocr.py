#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""macOS Vision 中文 OCR 封装：自动编译 Swift 工具 + 图像预处理 + 批量识别。

系统通常没有 tesseract；Vision 的 zh-Hans 识别质量更好，且无需额外安装。

用法：
  # 单图（输出到 stdout）
  python3 weread_ocr.py --image page_054-055_L.png

  # 批量：text/ 下所有 png → 同目录 txt，增强图放 text2/
  python3 weread_ocr.py --batch text --enhanced text2 --no-preprocess=false

  # 底部页码条专用（小图、高倍放大）
  python3 weread_ocr.py --image /tmp/pgstrip.png --scale 3

参数 --bin 可指定已编译好的二进制；缺省自动编译并缓存到
~/.cache/anki-card-generator/weread_ocr。
"""

import argparse
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SWIFT_SRC = os.path.join(HERE, "weread_ocr.swift")
DEFAULT_BIN = os.path.expanduser("~/.cache/anki-card-generator/weread_ocr")


def ensure_binary(bin_path=DEFAULT_BIN, src=SWIFT_SRC):
    """源码比二进制新（或二进制不存在）时自动 swiftc -O 编译。"""
    if os.path.exists(bin_path) and os.path.getmtime(bin_path) >= os.path.getmtime(src):
        return bin_path
    if not os.path.exists(src):
        raise SystemExit("找不到 Swift 源码：%s" % src)
    os.makedirs(os.path.dirname(bin_path), exist_ok=True)
    print("编译 Vision OCR 工具 → %s" % bin_path, file=sys.stderr)
    proc = subprocess.run(["swiftc", "-O", src, "-o", bin_path],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        raise SystemExit("Swift 编译失败；检查 swiftc 是否可用。")
    return bin_path


def preprocess(src, dst, scale=2):
    """放大 + 自动对比度 + 锐化，显著改善 OCR 行尾断字。"""
    from PIL import Image, ImageFilter, ImageOps

    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    im = Image.open(src).convert("L")
    im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
    im = ImageOps.autocontrast(im, cutoff=1)
    im = im.filter(ImageFilter.SHARPEN)
    im.save(dst)


def run_ocr(binary, image):
    proc = subprocess.run([binary, image], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("OCR 失败 %s: %s" % (image, proc.stderr.strip()))
    return proc.stdout.strip()


def run_ocr_json(binary, image):
    """返回文本框列表（归一化坐标，原点左下），供候选图检测使用。"""
    proc = subprocess.run([binary, image, "--json"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("OCR(JSON) 失败 %s: %s" % (image, proc.stderr.strip()))
    try:
        return json.loads(proc.stdout).get("boxes") or []
    except ValueError:
        raise RuntimeError("OCR(JSON) 输出无法解析：%s" % proc.stdout[:200])


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--image", help="单张图片，OCR 文本输出到 stdout")
    mode.add_argument("--batch", help="批量：目录下所有 png")
    ap.add_argument("--enhanced", default=None,
                    help="批量模式的增强图输出目录（缺省 <batch>_enhanced）")
    ap.add_argument("--scale", type=int, default=2, help="放大倍数，默认 2；页码条建议 3")
    ap.add_argument("--no-preprocess", action="store_true", help="跳过图像增强")
    ap.add_argument("--bin", default=DEFAULT_BIN, help="OCR 二进制路径")
    ap.add_argument("--pattern", default="*.png", help="批量模式文件通配，默认 *.png")
    ap.add_argument("--json", action="store_true",
                    help="单图模式输出文本框 JSON（含坐标），供候选图检测使用")
    args = ap.parse_args()

    binary = ensure_binary(args.bin)

    if args.image:
        if not args.no_preprocess and args.scale > 1:
            tmp = os.path.join(
                os.path.dirname(os.path.abspath(args.image)),
                ".ocr_enhanced_" + os.path.basename(args.image),
            )
            try:
                preprocess(args.image, tmp, args.scale)
                src = tmp
            except Exception as exc:
                print("预处理失败，改用原图：%s" % exc, file=sys.stderr)
                src = args.image
        else:
            src = args.image
        if args.json:
            boxes = run_ocr_json(binary, src)
            if args.image != src and os.path.exists(src):
                os.remove(src)
            print(json.dumps({"boxes": boxes}, ensure_ascii=False))
        else:
            text = run_ocr(binary, src)
            if args.image != src and os.path.exists(src):
                os.remove(src)
            print(text)
        return

    enhanced_dir = args.enhanced or (args.batch.rstrip("/") + "_enhanced")
    files = sorted(glob.glob(os.path.join(args.batch, args.pattern)))
    if not files:
        raise SystemExit("批量模式没有找到图片：%s/%s" % (args.batch, args.pattern))

    for f in files:
        if args.no_preprocess:
            src = f
        else:
            src = os.path.join(enhanced_dir, os.path.basename(f))
            preprocess(f, src, args.scale)
        text = run_ocr(binary, src)
        txt = os.path.splitext(f)[0] + ".txt"
        with open(txt, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("ocr: %s -> %s" % (os.path.basename(f), os.path.basename(txt)))


if __name__ == "__main__":
    main()
