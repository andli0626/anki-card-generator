#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合成一张「微信读书双页截图」，用于回归测试，不依赖真实客户端与书籍。

版面（1600×2400，白底）：
  - 左右页各有若干行灰字（模拟正文）
  - 中央 x≈800 有一条深色中缝
  - 右页中部一块蓝色图区（模拟插图）
  - 底部左下 / 右下印页码 54 / 55

用法：
  python3 make_fixture.py --out /tmp/wr_fixture
产出：
  <out>/pages/page_054-055.png
  <out>/text_boxes.json   # 模拟 OCR 文本框（归一化，原点左下），用于测试 detect_regions
"""

import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

W, H = 1600, 2400
GUTTER_X = 800
TEXT_COLOR = (70, 70, 70)
BLUE = (70, 110, 180)


def _font(size):
    for p in ("/System/Library/Fonts/Hiragino Sans GB.ttc",
              "/System/Library/Fonts/Supplemental/Songti.ttc",
              "/System/Library/Fonts/STHeiti Light.ttc",
              # Linux CI（fonts-noto-cjk）：CJK 字形等宽全角，中缝定位跨平台一致
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
              "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def build(out_dir):
    pages = os.path.join(out_dir, "pages")
    os.makedirs(pages, exist_ok=True)
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)

    f = _font(34)
    boxes = []
    # 正文：左右各 8 行，避开中缝 60px
    for side, (x0, x1) in {"L": (110, 720), "R": (880, 1490)}.items():
        for i in range(8):
            y = 220 + i * 90
            d.text((x0, y), "这是用于回归测试的正文行 %s%d" % (side, i), font=f, fill=TEXT_COLOR)
            # 文本框按 Vision 口径：归一化、原点左下
            tw = (x1 - x0) / W
            th = 44 / H
            boxes.append({"x": x0 / W, "y": 1.0 - (y + 44) / H, "w": tw, "h": th})

    # 中缝
    d.rectangle([GUTTER_X - 6, 150, GUTTER_X + 6, H - 200], fill=(120, 120, 120))

    # 右页插图
    d.rectangle([950, 1150, 1450, 1650], fill=BLUE)
    d.text((970, 1170), "图 3-1 流程示意", font=f, fill="white")

    # 页码
    d.text((740, H - 90), "54", font=_font(40), fill=TEXT_COLOR)
    d.text((840, H - 90), "55", font=_font(40), fill=TEXT_COLOR)

    p = os.path.join(pages, "page_054-055.png")
    im.save(p)
    with open(os.path.join(out_dir, "text_boxes.json"), "w", encoding="utf-8") as fh:
        json.dump(boxes, fh, ensure_ascii=False, indent=2)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    p = build(args.out)
    print(p)


if __name__ == "__main__":
    main()
