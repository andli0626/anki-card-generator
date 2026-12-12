#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信读书章节配图：从 pages/ 双页截图里裁出图/表/代码块，挂到 Anki 卡片。

轨道 C 的 C3.5 步骤用。之所以要专门裁，而不是把整屏截图挂上：
整屏图在 Anki 里字太小、且大半是无关正文；裁出「图本身」才是必要配图。

用法：
  python3 weread_figures.py --spec <章节目录>/figures.json              # 裁图 + 出清单
  python3 weread_figures.py --spec <...>/figures.json --preview          # 额外出复核拼图
  python3 weread_figures.py --spec <...>/figures.json --apply            # 写回 cards.json
  python3 weread_figures.py --spec <...>/figures.json --apply --preview  # 一次做完

figures.json 结构：
{
  "chapter": "第3章 本体增强大模型中的关键技术",
  "pages_dir": "pages", "figs_dir": "figs", "cards": "cards.json",
  "figures": [
    {"name": "fig3-1-wsd-flow.png",
     "page": "page_056-057.png", "half": "R",
     "box": [0.03, 0.11, 0.98, 0.62],        // 相对该半页的 x0,y0,x1,y1
     "caption": "图3-1 多义词消歧六段流程",
     "scale": 1.6, "cards": [4, 5, 6]}        // 1-based 卡号；同一图建议 ≤3 张
  ]
}

坐标用相对比例而不是像素：不同章节的 Retina 截图尺寸略有差异，比例可跨章复用。
half: L=左半页（文件名里的前一页），R=右半页（后一页）。
"""

import argparse
import json
import os
import sys

try:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps
except ImportError:
    raise SystemExit("需要 Pillow：python3 -m pip install --target ~/Library/Caches/anki-card-generator/pydeps Pillow")


def crop_one(src, half, box, scale):
    im = Image.open(src).convert("RGB")
    W, H = im.size
    half_w = W // 2
    page = im.crop((0, 0, half_w, H) if half == "L" else (half_w, 0, W, H))
    pw, ph = page.size
    x0, y0, x1, y1 = box
    region = page.crop((int(pw * x0), int(ph * y0), int(pw * x1), int(ph * y1)))
    if scale and scale != 1:
        region = region.resize((int(region.width * scale), int(region.height * scale)), Image.LANCZOS)
    # 轻度增强：截图里的浅底图在 Anki 里容易发灰
    region = ImageOps.autocontrast(region, cutoff=1)
    region = ImageEnhance.Sharpness(region).enhance(1.25)
    return region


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
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 15)
    except Exception:
        font = ImageFont.load_default()
    for i, r in enumerate(resized):
        x = 12 + (i % cols) * (TW + 12)
        y = 12 + (i // cols) * rowh
        canvas.paste(r, (x, y))
        dr.text((x + 3, y + r.height + 4), names[i], fill="#1b2a41", font=font)
    canvas.save(out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, help="figures.json 路径")
    ap.add_argument("--apply", action="store_true", help="把 image/image_caption 写回 cards.json")
    ap.add_argument("--preview", action="store_true", help="生成裁剪结果复核拼图")
    ap.add_argument("--keep-existing", action="store_true", help="保留 cards.json 里已有的 image")
    args = ap.parse_args()

    spec_path = os.path.abspath(args.spec)
    workdir = os.path.dirname(spec_path)
    spec = json.load(open(spec_path, encoding="utf-8"))
    pages_dir = os.path.join(workdir, spec.get("pages_dir", "pages"))
    figs_dir = os.path.join(workdir, spec.get("figs_dir", "figs"))
    os.makedirs(figs_dir, exist_ok=True)

    figs, names, manifest = [], [], []
    errors = []
    for f in spec.get("figures", []):
        src = os.path.join(pages_dir, f["page"])
        if not os.path.isfile(src):
            errors.append("缺页面截图：%s" % f["page"])
            continue
        im = crop_one(src, f.get("half", "R"), f["box"], float(f.get("scale", 1.6)))
        rel = os.path.join(spec.get("figs_dir", "figs"), f["name"])
        im.save(os.path.join(workdir, rel))
        figs.append(im)
        names.append("%s  %s" % (f["name"], f.get("caption", "")[:28]))
        manifest.append({
            "name": f["name"], "path": rel.replace(os.sep, "/"),
            "page": f["page"], "half": f.get("half", "R"), "box": f["box"],
            "caption": f.get("caption", ""), "size": [im.width, im.height],
            "cards": f.get("cards", []),
        })

    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=2))
        sys.exit(1)

    preview = None
    if args.preview:
        preview = make_preview(figs, os.path.join(figs_dir, "_contact.png"), names)

    cards_path = os.path.join(workdir, spec.get("cards", "cards.json"))
    ratio_info = None
    if args.apply:
        cfg = json.load(open(cards_path, encoding="utf-8"))
        cards = cfg["cards"]
        if not args.keep_existing:
            for c in cards:
                c.pop("image", None)
                c.pop("image_caption", None)
        used = {}
        for m in manifest:
            for n in m["cards"]:
                if not isinstance(n, int) or n < 1 or n > len(cards):
                    errors.append("%s 的卡号越界：%r" % (m["name"], n))
                    continue
                c = cards[n - 1]
                c["image"] = m["path"]
                c["image_caption"] = m["caption"]
                used[n] = m["name"]
        img_cards = sum(1 for c in cards if c.get("image"))
        ratio_info = {
            "cards": len(cards), "image_cards": img_cards,
            "ratio": round(img_cards / max(1, len(cards)), 3),
            "unique_figures": len(manifest),
            "cards_per_figure": max([len(m["cards"]) for m in manifest] or [0]),
        }
        with open(cards_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        manifest_path = os.path.join(figs_dir, "figure-map.json")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump({"chapter": spec.get("chapter", ""), "figures": manifest,
                       "ratio": ratio_info}, f, ensure_ascii=False, indent=2)

    print(json.dumps({
        "ok": True, "figures": len(manifest), "figs_dir": figs_dir,
        "preview": preview, "ratio": ratio_info, "errors": errors,
        "sizes": [(m["name"], m["size"]) for m in manifest],
    }, ensure_ascii=False, indent=2))
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
