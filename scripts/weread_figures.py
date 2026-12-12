#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信读书章节配图：从 pages/ 双页截图里裁出图 / 表 / 代码块，挂到 Anki 卡片。

轨道 C 的 C3 步骤用。三种工作方式：

1) 自动找候选图区（新版，推荐先跑）
   python3 weread_figures.py --detect --workdir ./微信读书-第3章
   # 用 OCR 文本框做「文字掩膜」，剩下的非文字连通区就是候选图；
   # 产出 figures.candidates.json + figs/_review/candidates.png（带框缩略图）
   # 人工看一遍，把要用的条目拷进 figures.json 再 --preview/--apply

2) 声明式裁图（精确控制）
   python3 weread_figures.py --spec figures.json --preview   # 裁图 + 复核拼图
   python3 weread_figures.py --spec figures.json --apply     # 写回 cards.json

3) 曾经的行为仍可用，但默认更安全
   --apply 默认保留卡片已有的 image（自绘图 / 结构图不会被抹掉），
           先写 cards.pre-figures.json 备份；要整批替换必须显式 --replace。

figures.json 结构：
{
  "chapter": "第3章 …",
  "pages_dir": "pages", "figs_dir": "figs", "cards": "cards.json",
  "figures": [
    {"name": "fig3-1-flow.png",
     "page": "page_056-057.png",
     "half": "R",                        // L 左半页 / R 右半页 / LR 跨中缝 / full 整屏
     "box": [0.03, 0.11, 0.98, 0.62],     // 相对该 half 的 x0,y0,x1,y1
     "caption": "图3-1 六段流程：先看箭头顺序",
     "scale": 1.6, "cards": [4, 5, 6],    // 1-based 卡号；同一图建议 ≤3 张
     "kind": "figure"}                   // figure | table | code（table/code 建议重建成文本）
  ]
}

坐标用相对比例：不同章节 Retina 尺寸不同也能复用；half=LR 时 box 相对整屏。
half: L = 文件名里的前一页，R = 后一页。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

try:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps
except ImportError:
    raise SystemExit("需要 Pillow：python3 -m pip install --target ~/Library/Caches/anki-card-generator/pydeps Pillow")

HERE = os.path.dirname(os.path.abspath(__file__))
OCR_PY = os.path.join(HERE, "weread_ocr.py")

MIN_WIDTH = 800          # 裁后宽度门槛：手机放大后仍要能看清
MAX_UPSCALE = 2.5


# ---------------------------------------------------------------- 裁图
def crop_region(src, half, box, scale, gutter=0.0, min_width=MIN_WIDTH,
                enhance=True, upscale=True):
    """按相对比例裁图。half=LR 时把左右半页同一 y 区间拼接（跨中缝图不断裂）。"""
    im = Image.open(src).convert("RGB")
    W, H = im.size
    x0, y0, x1, y1 = [float(v) for v in box]
    low_res = False
    up = 1.0

    if half == "full":
        region = im.crop((int(W * x0), int(H * y0), int(W * x1), int(H * y1)))
    elif half == "LR":
        g = int(W * max(0.0, min(gutter, 0.04)) / 2)
        mid = W // 2
        left = im.crop((int(W * x0), int(H * y0), mid - g, int(H * y1)))
        right = im.crop((mid + g, int(H * y0), int(W * x1), int(H * y1)))
        region = Image.new("RGB", (left.width + right.width, max(left.height, right.height)), "white")
        region.paste(left, (0, 0))
        region.paste(right, (left.width, 0))
    else:
        mid = W // 2
        page = im.crop((0, 0, mid, H) if half == "L" else (mid, 0, W, H))
        pw, ph = page.size
        region = page.crop((int(pw * x0), int(ph * y0), int(pw * x1), int(ph * y1)))

    if scale and scale != 1:
        if upscale and region.width * scale < min_width:
            scale = min(MAX_UPSCALE, max(scale, min_width / max(1, region.width)))
        region = region.resize((max(1, int(region.width * scale)), max(1, int(region.height * scale))),
                               Image.LANCZOS)

    if upscale and region.width < min_width:
        up = min(MAX_UPSCALE, min_width / max(1, region.width))
        region = region.resize((int(region.width * up), int(region.height * up)), Image.LANCZOS)
        low_res = True

    if enhance:
        region = ImageOps.autocontrast(region, cutoff=1)
        region = ImageEnhance.Sharpness(region).enhance(1.25)
    return region, low_res


def make_preview(figs, out, names):
    if not figs:
        return None
    TW = 520
    resized = []
    for im in figs:
        r = im.copy()
        r.thumbnail((TW, 900))
        resized.append(r)
    cols = 2
    rowh = max(r.height for r in resized) + 30
    rows = (len(resized) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * (TW + 12) + 12, rows * rowh + 12), "#dfe6ef")
    dr = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    for fp in ("/System/Library/Fonts/Hiragino Sans GB.ttc",
               "/System/Library/Fonts/Supplemental/Songti.ttc",
               "/System/Library/Fonts/STHeiti Light.ttc"):
        if os.path.exists(fp):
            try:
                font = ImageFont.truetype(fp, 15)
                break
            except Exception:
                pass
    for i, r in enumerate(resized):
        x = 12 + (i % cols) * (TW + 12)
        y = 12 + (i // cols) * rowh
        canvas.paste(r, (x, y))
        dr.text((x + 3, y + r.height + 4), names[i], fill="#1b2a41", font=font)
    canvas.save(out)
    return out


# ---------------------------------------------------------------- 候选图检测
def ocr_boxes(image, ocr_bin=None, scale=2):
    """调 weread_ocr.py --json 拿文本框（归一化坐标，左下有原点）。"""
    cmd = [sys.executable, OCR_PY, "--image", image, "--json", "--scale", str(scale)]
    if ocr_bin:
        cmd += ["--bin", ocr_bin]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("OCR 失败：%s" % (proc.stderr or "").strip()[:300])
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        raise RuntimeError("OCR 没有返回 JSON：%s" % proc.stdout[:200])
    return data.get("boxes") or []


def detect_regions(src, boxes, grid=8, ink_delta=18, min_cells=40,
                   min_w=0.10, min_h=0.04, min_area=0.015, max_regions=6):
    """找候选图区：背景色之外、又不在 OCR 文本框里的成片墨迹。

    为什么不用「非文字行带」：书页文字稀疏时行间空白会连成整页。
    这里先估背景色（灰度众数），把「偏离背景」的格子当墨迹，再挖掉文字框，
    剩下的连通块才是图（线条图/色块/表格框线都算）。结果仍须人工看拼图复核。
    """
    im = Image.open(src).convert("L")
    W, H = im.size
    gw, gh = max(1, W // grid), max(1, H // grid)
    small = im.resize((gw, gh), Image.BOX)
    vals = list(small.tobytes())  # L 模式：一像素一字节
    hist = {}
    for v in vals:
        hist[v] = hist.get(v, 0) + 1
    bg = max(hist.items(), key=lambda kv: kv[1])[0] if hist else 255

    ink = bytearray(gw * gh)
    for i, v in enumerate(vals):
        if abs(v - bg) > ink_delta:
            ink[i] = 1

    # 挖掉文字框（Vision 坐标原点在左下，转成左上）
    for b in boxes:
        x, y, w, h = b.get("x", 0), b.get("y", 0), b.get("w", 0), b.get("h", 0)
        top = 1.0 - (y + h)
        gx0, gx1 = int(x * gw), int((x + w) * gw) + 1
        gy0, gy1 = int(top * gh), int((top + h) * gh) + 1
        for gy in range(max(0, gy0), min(gh, gy1)):
            base = gy * gw
            for gx in range(max(0, gx0), min(gw, gx1)):
                ink[base + gx] = 0

    seen = bytearray(gw * gh)
    comps = []
    for start in range(gw * gh):
        if not ink[start] or seen[start]:
            continue
        stack = [start]
        seen[start] = 1
        cells, xs, ys = 0, [], []
        while stack:
            p = stack.pop()
            cells += 1
            gx, gy = p % gw, p // gw
            xs.append(gx)
            ys.append(gy)
            for d in (-1, 1, -gw, gw):
                q = p + d
                if q < 0 or q >= gw * gh or seen[q] or not ink[q]:
                    continue
                if d == -1 and gx == 0:
                    continue
                if d == 1 and gx == gw - 1:
                    continue
                seen[q] = 1
                stack.append(q)
        if cells >= min_cells:
            comps.append({"cells": cells,
                          "x0": min(xs), "x1": max(xs) + 1,
                          "y0": min(ys), "y1": max(ys) + 1})

    # 把彼此靠近的块并起来（一张图常被图内文字切成几块）
    comps.sort(key=lambda c: -c["cells"])
    boxes_out = []
    for c in comps:
        merged = False
        for b in boxes_out:
            if (c["x0"] <= b["x1"] + 2 and c["x1"] >= b["x0"] - 2
                    and c["y0"] <= b["y1"] + 2 and c["y1"] >= b["y0"] - 2):
                b["x0"], b["x1"] = min(b["x0"], c["x0"]), max(b["x1"], c["x1"])
                b["y0"], b["y1"] = min(b["y0"], c["y0"]), max(b["y1"], c["y1"])
                b["cells"] += c["cells"]
                merged = True
                break
        if not merged:
            boxes_out.append(dict(c))

    regions = []
    for b in boxes_out:
        bw = (b["x1"] - b["x0"]) / float(gw)
        bh = (b["y1"] - b["y0"]) / float(gh)
        if bw < min_w or bh < min_h or bw * bh < min_area:
            continue
        # 墨迹密度：太低往往是页面噪点/分隔线，不是图
        density = b["cells"] / float(max(1, (b["x1"] - b["x0"]) * (b["y1"] - b["y0"])))
        if density < 0.03:
            continue
        pad = 0.006
        x0 = max(0.0, b["x0"] / float(gw) - pad)
        y0 = max(0.0, b["y0"] / float(gh) - pad)
        x1 = min(1.0, b["x1"] / float(gw) + pad)
        y1 = min(1.0, b["y1"] / float(gh) + pad)
        regions.append({"box": [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)],
                        "area": round((x1 - x0) * (y1 - y0), 4),
                        "density": round(density, 3)})

    # 剔除「整页/整屏」伪候选：带纸纹的书页常被当成一大块墨迹，
    # 面积接近整屏的框不是插图（实书回归：两页整屏噪声都进过候选）。
    keep = []
    for r in regions:
        x0, y0, x1, y1 = r["box"]
        if (x1 - x0) * (y1 - y0) > 0.62:
            continue
        if x0 <= 0.01 and x1 >= 0.99 and y0 <= 0.01 and y1 >= 0.99:
            continue
        if (y1 - y0) < 0.05 or (x1 - x0) < 0.08:
            continue
        keep.append(r)
    regions = keep

    def iou(a, b):
        ax0, ay0, ax1, ay1 = a["box"]
        bx0, by0, bx1, by1 = b["box"]
        ix = max(0.0, min(ax1, bx1) - max(ax0, bx0))
        iy = max(0.0, min(ay1, by1) - max(ay0, by0))
        inter = ix * iy
        union = (ax1 - ax0) * (ay1 - ay0) + (bx1 - bx0) * (by1 - by0) - inter
        return inter / union if union > 0 else 0.0

    # 同一张图常被切成两块重叠区：IoU 高就保留面积大的那个
    deduped = []
    for r in sorted(regions, key=lambda r: -r["area"]):
        if all(iou(r, k) < 0.55 for k in deduped):
            deduped.append(r)
    deduped.sort(key=lambda r: -r["area"])
    return deduped[:max_regions]



def classify_half(box):
    x0, _, x1, _ = box
    if x1 <= 0.5 + 1e-6:
        return "L"
    if x0 >= 0.5 - 1e-6:
        return "R"
    if x0 <= 0.03 and x1 >= 0.97:
        return "full"
    return "LR"


def to_half_box(box, half):
    """检测出的 box 是整屏相对坐标；L/R 裁切要的是半页相对坐标。"""
    x0, y0, x1, y1 = box
    if half == "L":
        return [round(max(0.0, x0 * 2), 4), y0, round(min(1.0, x1 * 2), 4), y1]
    if half == "R":
        return [round(max(0.0, (x0 - 0.5) * 2), 4), y0,
                round(min(1.0, (x1 - 0.5) * 2), 4), y1]
    return list(box)


def cmd_detect(args):
    workdir = os.path.abspath(args.workdir)
    pages_dir = os.path.join(workdir, args.pages_dir)
    figs_dir = os.path.join(workdir, args.figs_dir)
    review = os.path.join(figs_dir, "_review")
    os.makedirs(review, exist_ok=True)
    pages = sorted(f for f in os.listdir(pages_dir)
                   if f.startswith("page_") and f.lower().endswith(".png"))
    if args.pages:
        pages = [p for p in pages if p in args.pages]
    if not pages:
        raise SystemExit("没有 pages/page_*.png：%s" % pages_dir)

    candidates, thumbs = [], []
    for pf in pages:
        src = os.path.join(pages_dir, pf)
        im = Image.open(src)
        W, H = im.size
        boxes = ocr_boxes(src, args.ocr_bin, args.scale)
        regions = detect_regions(src, boxes, min_area=args.min_area)
        for i, r in enumerate(regions, 1):
            half = classify_half(r["box"])
            box = to_half_box(r["box"], half)
            name = "fig-%s-%02d.png" % (os.path.splitext(pf)[0].replace("page_", ""), i)
            slug = os.path.join(figs_dir, name)
            region, low_res = crop_region(src, half, box, 1.0,
                                          gutter=args.gutter, min_width=args.min_width)
            region.save(slug)
            candidates.append({
                "name": name, "page": pf, "half": half, "box": [round(v, 4) for v in box],
                "caption": "", "scale": 1.0, "cards": [], "kind": "figure",
                "size": [region.width, region.height], "low_res": low_res,
            })
            thumbs.append((name, region))

    if thumbs:
        sheet = Image.new("RGB", (len(thumbs) * 240 + 20, 340), "#dfe6ef")
        dr = ImageDraw.Draw(sheet)
        for i, (name, region) in enumerate(thumbs):
            t = region.copy()
            t.thumbnail((220, 300))
            sheet.paste(t, (10 + i * 240, 30))
            dr.text((10 + i * 240, 8), name, fill="#1b2a41")
        sheet.save(os.path.join(review, "candidates.png"))

    out_json = os.path.join(workdir, args.out)
    import time
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({"pages_dir": args.pages_dir, "figs_dir": args.figs_dir,
                   "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "figures": candidates}, f, ensure_ascii=False, indent=2)
    print(json.dumps({
        "ok": True, "pages": len(pages), "candidates": len(candidates),
        "contact": os.path.join(review, "candidates.png"),
        "spec": out_json,
        "hint": "人工看 candidates.png；删掉不要的条目、补 caption 与 cards，另存为 figures.json 再 --preview/--apply",
    }, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- 写回
def backup_cards(cards_path):
    """备份：首次写 cards.pre-figures.json（原样），每次写带时间戳的副本。"""
    import time
    base = os.path.splitext(cards_path)[0]
    plain = base + ".pre-figures.json"
    if not os.path.exists(plain):
        shutil.copy2(cards_path, plain)
    stamped = "%s.pre-figures-%s.json" % (base, time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(cards_path, stamped)
    return stamped


def cmd_spec(args):
    spec_path = os.path.abspath(args.spec)
    workdir = os.path.dirname(spec_path)
    spec = json.load(open(spec_path, encoding="utf-8"))
    pages_dir = os.path.join(workdir, spec.get("pages_dir", "pages"))
    fig_rel = spec.get("figs_dir", "figs")
    figs_dir = os.path.join(workdir, fig_rel)
    review = os.path.join(figs_dir, "_review")
    os.makedirs(review, exist_ok=True)

    cards_path = os.path.join(workdir, spec.get("cards", "cards.json"))
    cards = None
    if args.apply:
        if not os.path.isfile(cards_path):
            raise SystemExit("找不到 cards.json：%s" % cards_path)
        cards = json.load(open(cards_path, encoding="utf-8")).get("cards") or []

    figs, names, manifest, errors = [], [], [], []
    for f in spec.get("figures", []):
        src = os.path.join(pages_dir, f["page"])
        if not os.path.isfile(src):
            errors.append("缺页面截图：%s" % f["page"])
            continue
        try:
            region, low_res = crop_region(src, f.get("half", "R"), f["box"],
                                          float(f.get("scale", 1.6)),
                                          gutter=args.gutter, min_width=args.min_width)
        except (KeyError, ValueError) as exc:
            errors.append("%s 的 box/half 不合法：%s" % (f.get("name"), exc))
            continue
        rel = os.path.join(fig_rel, f["name"])
        region.save(os.path.join(workdir, rel))
        figs.append(region)
        names.append("%s  %s" % (f["name"], f.get("caption", "")[:28]))
        manifest.append({
            "name": f["name"], "path": rel.replace(os.sep, "/"),
            "page": f["page"], "half": f.get("half", "R"), "box": f["box"],
            "caption": f.get("caption", ""), "size": [region.width, region.height],
            "low_res": low_res, "cards": f.get("cards", []),
            "kind": f.get("kind", "figure"),
        })
        if low_res:
            print("WARN %s 裁后仅 %dpx 宽（<%d），已放大；建议加大窗口字号后重截该屏"
                  % (f["name"], region.width, args.min_width), file=sys.stderr)

    if errors:
        print(json.dumps({"ok": False, "errors": errors, "applied": False},
                         ensure_ascii=False, indent=2))
        sys.exit(1)

    preview = None
    if args.preview:
        preview = make_preview(figs, os.path.join(review, "contact.png"), names)

    # 先校验全部卡号，再决定是否落盘（越界不写半成品）
    ratio_info = None
    if args.apply:
        bad = []
        for m in manifest:
            for n in m["cards"]:
                if not isinstance(n, int) or n < 1 or n > len(cards):
                    bad.append("%s 的卡号越界：%r（共 %d 张）" % (m["name"], n, len(cards)))
        if bad:
            print(json.dumps({"ok": False, "errors": bad, "applied": False},
                             ensure_ascii=False, indent=2))
            sys.exit(1)

        cfg = json.load(open(cards_path, encoding="utf-8"))
        cards = cfg["cards"]
        backup = backup_cards(cards_path)
        if args.replace:
            for c in cards:
                c.pop("image", None)
                c.pop("image_caption", None)
                c.pop("image_origin", None)
                c.pop("image_page", None)
        for m in manifest:
            for n in m["cards"]:
                c = cards[n - 1]
                c["image"] = m["path"]
                c["image_caption"] = m["caption"]
                c["image_origin"] = "book"
                c["image_page"] = m["page"]
        img_cards = sum(1 for c in cards if c.get("image"))
        ratio_info = {
            "cards": len(cards), "image_cards": img_cards,
            "ratio": round(img_cards / max(1, len(cards)), 3),
            "unique_figures": len(manifest),
            "cards_per_figure": max([len(m["cards"]) for m in manifest] or [0]),
        }
        with open(cards_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        with open(os.path.join(figs_dir, "figure-map.json"), "w", encoding="utf-8") as f:
            json.dump({"chapter": spec.get("chapter", ""), "figures": manifest,
                       "ratio": ratio_info, "backup": backup}, f, ensure_ascii=False, indent=2)

    print(json.dumps({
        "ok": True, "figures": len(manifest), "figs_dir": figs_dir,
        "preview": preview, "ratio": ratio_info,
        "low_res": [m["name"] for m in manifest if m["low_res"]],
        "sizes": [(m["name"], m["size"]) for m in manifest],
    }, ensure_ascii=False, indent=2))
    sys.exit(1 if errors else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", help="figures.json 路径")
    ap.add_argument("--detect", action="store_true", help="自动检测候选图区（需要 OCR）")
    ap.add_argument("--workdir", help="--detect 时的任务目录（含 pages/）")
    ap.add_argument("--pages-dir", default="pages")
    ap.add_argument("--figs-dir", default="figs")
    ap.add_argument("--out", default="figures.candidates.json", help="--detect 输出文件名")
    ap.add_argument("--pages", nargs="*", default=None, help="--detect 只处理这些截图")
    ap.add_argument("--min-area", dest="min_area", type=float, default=0.02,
                    help="候选区最小面积占比，默认 0.02")
    ap.add_argument("--apply", action="store_true", help="把 image/image_caption 写回 cards.json")
    ap.add_argument("--replace", action="store_true",
                    help="整批替换（清空所有已有 image）；默认保留自绘图/结构图")
    ap.add_argument("--preview", action="store_true", help="生成裁剪结果复核拼图")
    ap.add_argument("--gutter", type=float, default=0.012, help="跨页拼接时中缝裁掉的宽度比例")
    ap.add_argument("--min-width", dest="min_width", type=int, default=MIN_WIDTH,
                    help="裁后最小宽度（px），不足自动放大并标 low_res")
    ap.add_argument("--scale", type=int, default=2, help="--detect 时 OCR 的放大倍数")
    ap.add_argument("--ocr-bin", default=None, help="已编译的 Vision OCR 二进制")
    ap.add_argument("--keep-existing", action="store_true",
                    help="兼容旧参数（现在默认就保留已有配图）")
    args = ap.parse_args()

    if args.detect:
        if not args.workdir:
            ap.error("--detect 需要 --workdir")
        cmd_detect(args)
    elif args.spec:
        cmd_spec(args)
    else:
        ap.error("需要 --spec 或 --detect")


if __name__ == "__main__":
    main()
