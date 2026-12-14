#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文章配图 OCR（A0.5）：一图流 / 长图文章的文字补齐。

为什么需要：公众号「一图流」文章正文只有几行字，信息全在长图里，
抓完只有图片、没有可拆点的文字，解读与出卡都无从下手。

做法：复用 weread_ocr.py 的 macOS Vision 封装（不重复实现），
对触发条件的图片逐张识别，写成 `source/<标题>-OCR补充.md`（图片引用保留，
文字标「待人工校对」），再交给 ingest_source.py 一起摄取。

用法：
  python3 scripts/article_ocr.py --source OUT/source
  python3 scripts/article_ocr.py --source OUT/source --dry-run
  python3 scripts/article_ocr.py --source OUT/source --min-height 1600 --chars-threshold 600

触发条件（命中任一即跑，并打印原因）：
  1) 正文有效字数 < --chars-threshold 且图片 ≥ 3 张；
  2) 存在高 > --min-height 的竖长图；
  3) 存在「前后都没有正文」的孤立图片。

退出码：0 无需 OCR 或已完成；3 OCR 不可用（无 swiftc / 非 macOS），已打印降级提示。
"""

import argparse
import glob
import json
import os
import re
import shutil
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

IMG_MD = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)\)\s*$")
MIN_IMAGE_BYTES = 10 * 1024      # 头像 / 二维码 / 分隔条通常远小于此


def pick_main_md(source):
    """选正文 md：排除 OCR 补充文件，取有效文字最多的那个。"""
    best, best_n = None, -1
    for p in sorted(glob.glob(os.path.join(source, "*.md"))):
        if p.endswith("-OCR补充.md"):
            continue
        n = text_chars(read_lines(p))
        if n > best_n:
            best, best_n = p, n
    return best


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().split("\n")


def is_text_line(line):
    s = line.strip()
    if not s or s.startswith("#") or s.startswith("![") or s.startswith(">"):
        return False
    if s.startswith("```"):
        return False
    return True


def text_chars(lines):
    return sum(len(re.sub(r"\s+", "", ln)) for ln in lines if is_text_line(ln))


def image_entries(lines, source):
    """[(alt, 相对路径, 绝对路径, 行号, 前后是否有正文)]"""
    out = []
    for i, ln in enumerate(lines):
        m = IMG_MD.match(ln.strip())
        if not m:
            continue
        rel = m.group(2)
        if rel.startswith(("http://", "https://", "data:")):
            continue
        full = rel if os.path.isabs(rel) else os.path.join(source, rel)
        near = [lines[j] for j in range(max(0, i - 2), min(len(lines), i + 3)) if j != i]
        out.append({"alt": m.group(1), "rel": rel, "path": full, "line": i + 1,
                    "orphan": not any(is_text_line(x) for x in near)})
    return out


def image_dims(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.width, im.height
    except Exception:
        return 0, 0


def plan(source, min_height, chars_threshold):
    md = pick_main_md(source)
    if not md:
        return {"md": None, "reasons": ["source 下没有 .md 正文"], "images": [], "chars": 0}
    lines = read_lines(md)
    chars = text_chars(lines)
    imgs = image_entries(lines, source)
    for im in imgs:
        im["bytes"] = os.path.getsize(im["path"]) if os.path.isfile(im["path"]) else 0
        im["w"], im["h"] = image_dims(im["path"]) if im["bytes"] else (0, 0)

    reasons = []
    if chars < chars_threshold and len(imgs) >= 3:
        reasons.append("正文仅 %d 字（<%d）且有 %d 张图" % (chars, chars_threshold, len(imgs)))
    tall = [im for im in imgs if im["h"] > min_height and im["h"] > im["w"] * 1.5]
    if tall:
        reasons.append("有 %d 张竖长图（高 >%d）" % (len(tall), min_height))
    orphans = [im for im in imgs if im["orphan"]]
    if orphans:
        reasons.append("有 %d 张图前后都没有正文" % len(orphans))

    todo = []
    for im in imgs:
        if not im["bytes"]:
            continue
        if im["bytes"] < MIN_IMAGE_BYTES:
            continue                                   # 头像 / 二维码 / 分隔条
        if im["w"] and im["h"] and im["w"] < 400 and im["h"] < 400:
            continue                                   # 小方图，多半是图标
        if im["h"] and im["h"] < 120:
            continue                                   # 超宽条幅 / 表头分割
        todo.append(im)
    return {"md": md, "chars": chars, "reasons": reasons, "images": todo, "all_images": imgs}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="fetch_web.py 的输出目录")
    ap.add_argument("--min-height", dest="min_height", type=int, default=1600)
    ap.add_argument("--chars-threshold", dest="chars_threshold", type=int, default=600)
    ap.add_argument("--scale", type=int, default=2, help="OCR 前放大倍数")
    ap.add_argument("--bin", default=None, help="已编译的 OCR 二进制（缺省自动编译缓存）")
    ap.add_argument("--dry-run", action="store_true", help="只打印会处理哪些图")
    args = ap.parse_args()

    source = os.path.abspath(args.source)
    info = plan(source, args.min_height, args.chars_threshold)
    if not info["md"]:
        print(json.dumps({"ocr": False, "reason": "source 下没有 .md 正文"}, ensure_ascii=False))
        return 0
    if not info["reasons"]:
        print(json.dumps({"ocr": False, "chars": info["chars"], "images": len(info["all_images"]),
                          "reason": "未命中触发条件（正文够长、无竖长图、无孤立图）"},
                         ensure_ascii=False))
        return 0

    print("触发 OCR：%s" % "；".join(info["reasons"]))
    if args.dry_run or not info["images"]:
        print(json.dumps({"ocr": False, "dry_run": bool(args.dry_run),
                          "reasons": info["reasons"], "chars": info["chars"],
                          "would_ocr": [{"file": os.path.basename(i["path"]), "w": i["w"],
                                         "h": i["h"], "kb": round(i["bytes"] / 1024)}
                                        for i in info["images"]]}, ensure_ascii=False, indent=2))
        return 0

    if not shutil.which("swiftc"):
        print("OCR 不可用：找不到 swiftc（macOS Vision 封装需要它编译）。"
              "降级方案：用 Read 打开图片人工读图，或改走外部 OCR 技能；"
              "不要在没有文字依据的情况下硬拆点。", file=sys.stderr)
        return 3

    try:
        import weread_ocr
    except Exception as e:                                   # 缺依赖等同不可用
        print("OCR 不可用：%s（降级：人工读图或外部 OCR 技能）" % e, file=sys.stderr)
        return 3

    try:
        binary = weread_ocr.ensure_binary(args.bin or weread_ocr.DEFAULT_BIN)
    except SystemExit as e:
        print("OCR 不可用：%s（降级：人工读图或外部 OCR 技能）" % e, file=sys.stderr)
        return 3

    base = os.path.splitext(os.path.basename(info["md"]))[0]
    out_md = os.path.join(source, "%s-OCR补充.md" % base)
    report = {"source_md": info["md"], "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
              "reasons": info["reasons"], "images": []}

    blocks = ["# %s · OCR 补充" % base, "",
              "> 本文由 article_ocr.py 生成：图片里的文字识别结果，**待人工校对**。",
              "> 引用前必须对照原图；据此写的事实条目在 plan/claims.json 里标 status=ocr。",
              "> 识别工具：macOS Vision（zh-Hans），共 %d 张图。" % len(info["images"]), ""]

    for n, im in enumerate(info["images"], 1):
        tmp = os.path.join(os.path.dirname(im["path"]), ".ocr_enhanced_" + os.path.basename(im["path"]))
        src = im["path"]
        try:
            if args.scale > 1:
                weread_ocr.preprocess(im["path"], tmp, args.scale)
                src = tmp
        except Exception as exc:
            print("预处理失败，改用原图：%s" % exc, file=sys.stderr)
            src = im["path"]
        try:
            text = weread_ocr.run_ocr(binary, src)
        except Exception as exc:
            print("OCR 失败 %s：%s" % (os.path.basename(im["path"]), exc), file=sys.stderr)
            text = ""
        finally:
            if src != im["path"] and os.path.exists(src):
                os.remove(src)

        text = (text or "").strip()
        chars = len(re.sub(r"\s+", "", text))
        report["images"].append({"file": os.path.basename(im["path"]), "alt": im["alt"],
                                 "w": im["w"], "h": im["h"], "kb": round(im["bytes"] / 1024),
                                 "ocr_chars": chars, "decorative_suspect": chars < 20})
        blocks += ["## %s OCR" % (im["alt"] or ("图%02d" % n)), "",
                   "![%s](%s)" % (im["alt"] or ("图%02d" % n), im["rel"]), "",
                   "> OCR 文本（待人工校对，引用前必须对照原图）", ""]
        blocks += [text if text else "（未识别出文字，疑似装饰图）", ""]
        print("ocr: %s -> %d 字" % (os.path.basename(im["path"]), chars))

    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(blocks).rstrip() + "\n")
    json.dump(report, open(os.path.join(source, "ocr-report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(json.dumps({"ocr": True, "md": out_md,
                      "images": len(report["images"]),
                      "empty": [i["file"] for i in report["images"] if i["ocr_chars"] == 0]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
