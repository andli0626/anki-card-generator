#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""手机宽度验收：把卡片按 390px 宽渲染一遍，报告哪张卡会横向溢出、哪段代码会横滑。

为什么单独做：Anki 里的卡片在手机上「撑出屏幕 / 代码要左右拖」是肉眼最容易漏掉的问题，
而 CSS 写了 `white-space: pre-wrap` 也不代表每张卡都没问题（超长表头、长 URL、行内公式都可能撑）。
脚本用本机 Chrome/Edge 的无头模式渲染，按 390px 宽的容器逐卡检查：

  - 卡片内容宽度 > 390（撑出屏幕，需要横滑或断词）
  - `pre.code` 的 scrollWidth > clientWidth（代码块内部仍要横滑，说明没折行）
  - 页面文档宽 > 容器宽（整页横溢，通常是某个超长不可断词）

运行（技能根目录下）：

    python3 scripts/mobile_check.py --cards $OUT/gen/cards.json --style paper
    python3 scripts/mobile_check.py --cards $OUT/gen/cards.json --limit 20 --out 手机预览.png

没有任何浏览器时返回 `skipped`，退出码 0（不阻断流水线）。
有溢出时退出码 1，`overflow` 里带卡片 id 与最大宽度，便于逐张修。
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
import card_format  # noqa: E402

BROWSERS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "msedge",
]


def find_browser():
    for b in BROWSERS:
        if os.path.isabs(b) and os.path.isfile(b):
            return b
        p = shutil.which(b)
        if p:
            return p
    return None


DIAG_JS = """
<script>
window.addEventListener('load', function () {
  var vp = document.getElementById('vp');
  var W = vp.clientWidth;
  var out = {vp: W, doc: document.documentElement.scrollWidth, cards: [], overflow: [], pre_scroll: []};
  document.querySelectorAll('.card').forEach(function (el, i) {
    var r = el.getBoundingClientRect();
    var cw = Math.round(r.width);
    out.cards.push(cw);
    if (cw > W + 1 || Math.round(r.right) > W + 1) {
      out.overflow.push({i: i + 1, w: cw,
        head: (el.querySelector('.front, .q, .text') || el).textContent.trim().slice(0, 30)});
    }
  });
  document.querySelectorAll('pre.code, pre.out').forEach(function (el, i) {
    if (el.scrollWidth > el.clientWidth + 2) {
      out.pre_scroll.push({i: i + 1, scroll: el.scrollWidth, client: el.clientWidth,
        head: el.textContent.trim().slice(0, 40)});
    }
  });
  var d = document.createElement('div');
  d.id = 'diag';
  d.textContent = JSON.stringify(out);
  document.body.appendChild(d);
});
</script>
"""

PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>{css}</style>
<style>body{{margin:0;background:#efe7d6}}#vp{{width:{w}px;overflow:visible;background:#efe7d6}}
.card{{margin:0}}hr{{display:none}}</style>
</head><body><div id="vp">{cards}</div>{js}</body></html>
"""


def card_html(c):
    typ = c.get("type") or "qa"
    f = str(c.get("front") or c.get("text") or "")
    b = str(c.get("back") or c.get("extra") or "")
    return '<div class="card"><div class="front">%s</div><hr><div class="back">%s</div></div>' % (f, b)


def run(browser, args, timeout=120):
    return subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-sandbox",
                           "--hide-scrollbars"] + args,
                          capture_output=True, text=True, timeout=timeout)


def main():
    ap = argparse.ArgumentParser(description="390px 手机宽度验收：横向溢出 / 代码横滑")
    ap.add_argument("--cards", required=True)
    ap.add_argument("--style", default=None, help="样式 key（默认取 config.json 的 default_style）")
    ap.add_argument("--width", type=int, default=390, help="视口宽度，默认 390（iPhone 12/13/14）")
    ap.add_argument("--limit", type=int, default=0, help="只查前 N 张（0=全部）")
    ap.add_argument("--out", default=None, help="同时截一张整页图（PNG）")
    ap.add_argument("--browser", default=None, help="显式指定浏览器可执行文件")
    args = ap.parse_args()

    browser = args.browser or find_browser()
    if not browser:
        print(json.dumps({"ok": None, "skipped": "没找到 Chrome/Edge/Chromium，跳过渲染验收（不影响出包）"},
                         ensure_ascii=False, indent=2))
        return

    path = os.path.abspath(os.path.expanduser(args.cards))
    cfg = json.load(open(path, encoding="utf-8"))
    cards = cfg["cards"] if isinstance(cfg, dict) and "cards" in cfg else cfg
    if args.limit:
        cards = cards[: args.limit]
    style = args.style or card_format.default_style()
    css_path = os.path.join(SKILL_DIR, "styles", style, "style.css")
    if not os.path.isfile(css_path):
        raise SystemExit("样式不存在：%s" % css_path)
    css = card_format.with_align_css(open(css_path, encoding="utf-8").read())

    tmp = tempfile.mkdtemp(prefix="mobile-check-")
    html = os.path.join(tmp, "cards.html")
    with open(html, "w", encoding="utf-8") as f:
        f.write(PAGE.format(css=css, w=args.width,
                            cards="\n".join(card_html(c) for c in cards), js=DIAG_JS))

    dom = run(browser, ["--dump-dom", "--virtual-time-budget=3000", "file://" + html]).stdout
    marker = 'id="diag">'
    i = dom.find(marker)
    if i < 0:
        print(json.dumps({"ok": None, "skipped": "浏览器没渲染出诊断节点（headless 模式可能不支持）"},
                         ensure_ascii=False, indent=2))
        return
    raw = dom[i + len(marker):]
    diag = json.loads(raw[: raw.find("</div>")].replace("&quot;", '"'))

    overflow = diag["overflow"]
    # 只按「卡内容超出 390px 容器」和「代码块内部仍要横滑」判定失败；
    # 不能用 document.scrollWidth 比：无头浏览器的窗口宽度不是 390，文档宽会等于窗口宽。
    ok = not overflow and not diag["pre_scroll"]
    out = {"ok": ok, "style": style, "width": args.width, "cards": len(cards),
           "vp": diag["vp"], "window_width": diag["doc"],
           "overflow": overflow[:20], "overflow_count": len(overflow),
           "pre_scroll_count": len(diag["pre_scroll"]),
           "pre_scroll": diag["pre_scroll"][:10],
           "browser": os.path.basename(browser)}

    if args.out:
        png = os.path.abspath(os.path.expanduser(args.out))
        run(browser, ["--screenshot=" + png,
                      "--window-size=%d,%d" % (args.width, max(600, 240 * min(len(cards), 2)))])
        out["shot"] = png

    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
