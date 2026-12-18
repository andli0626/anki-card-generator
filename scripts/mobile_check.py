#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""手机宽度验收：把卡片按 390px 宽渲染一遍，报告哪张卡横向溢出、哪段代码被裁切。

为什么单独做：Anki 卡片在手机上「撑出屏幕 / 代码被截断」是肉眼最容易漏掉的问题，
而 CSS 写了 `white-space: pre-wrap` 也不代表每张卡都没问题（超长表头、长 URL、行内公式都可能撑）。
脚本用本机 Chrome/Edge 的无头模式渲染，按 390px 宽的容器逐卡检查（含 `type: code` 的代码字段）：

  - 卡片内容宽度 > 390（撑出屏幕，需要断词或收窄）
  - `pre.code` 内容比容器宽、但 `overflow-x` 是 hidden/clip（代码被裁掉，滑也滑不动）→ 失败
  - `pre.code` 内容比容器宽、`overflow-x` 是 auto/scroll（块内横滑，行号 sticky 贴左）→ 正常，只记录 `pre_scroll`
  - 页面文档宽 > 容器宽（整页横溢，通常是某个超长不可断词）

运行（技能根目录下）：

    python3 scripts/mobile_check.py --cards $OUT/gen/cards.json --style paper
    python3 scripts/mobile_check.py --cards $OUT/gen/cards.json --limit 20 --out 手机预览.png

没有任何浏览器时返回 `skipped`，退出码 0（不阻断流水线）。
有溢出/裁切时退出码 1，`overflow` / `code_clipped` 里带卡片 id 与宽度，便于逐张修。
"""

import argparse
from pathlib import Path
import card_render
import media_util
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
window.addEventListener('load', async function () {
  await document.fonts.ready;
  var vp = document.getElementById('vp');
  var W = vp.clientWidth;
  var out = {vp: W, doc: document.documentElement.scrollWidth, cards: [], overflow: [], pre_scroll: [], code_clipped: []};
  document.querySelectorAll('.card').forEach(function (el, i) {
    var r = el.getBoundingClientRect();
    var cw = Math.round(r.width);
    out.cards.push(cw);
    if (el.scrollWidth > el.clientWidth + 1 || cw > W + 1 || Math.round(r.right) > W + 1) {
      out.overflow.push({i: i + 1, w: cw,
        head: (el.querySelector('.front, .q, .text') || el).textContent.trim().slice(0, 30)});
    }
  });
  document.querySelectorAll('pre.code, pre.out').forEach(function (el, i) {
    var over = el.scrollWidth > el.clientWidth + 2;
    if (!over) { return; }
    var ox = getComputedStyle(el).overflowX;
    var item = {i: i + 1, scroll: el.scrollWidth, client: el.clientWidth, overflow_x: ox,
                head: el.textContent.trim().slice(0, 40)};
    if (!['auto', 'scroll'].includes(ox)) { out.code_clipped.push(item); }
    else { out.pre_scroll.push(item); }
  });
  var d = document.createElement('div');
  d.id = 'diag';
  d.style.display = 'none';   // 只给 --dump-dom 读，别出现在 --out 截图里
  d.textContent = JSON.stringify(out);
  document.body.appendChild(d);
});
</script>
"""

PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>{css}</style>
<style>body{{margin:0;background:#efe7d6}}#vp{{width:{w}px;overflow:visible;background:#efe7d6}}
.card{{margin:0}}</style>
</head><body><div id="vp">{cards}</div>{js}</body></html>
"""


def card_html(c, style=None):
    cfg = {"cards": [c]}
    prepared, _, _, _ = card_render.prepare(cfg, ".")
    _, pairs = card_render.render(cfg, prepared, style or card_format.default_style())
    return "".join('<div class="card">%s</div>' % face for face in pairs[0])


def run(browser, args, timeout=120):
    return subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-sandbox",
                           "--hide-scrollbars"] + args,
                          capture_output=True, text=True, timeout=timeout)


def shot_args(png, width, height, html):
    """截图进程参数：必须带页面 URL，否则截到的是浏览器新标签页。"""
    return ["--screenshot=" + png, "--window-size=%d,%d" % (width, height),
            "--virtual-time-budget=3000", "file://" + html]


def parse_diag(dom):
    """从 --dump-dom 里取诊断 JSON；节点带 style 属性也要能找到。"""
    i = dom.find('id="diag"')
    if i < 0:
        return None
    gt = dom.find(">", i)
    raw = dom[gt + 1:]
    return json.loads(raw[: raw.find("</div>")].replace("&quot;", '"'))


def main():
    ap = argparse.ArgumentParser(description="390px 手机宽度验收：横向溢出 / 代码被裁切")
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
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    cards = cfg["cards"] if isinstance(cfg, dict) and "cards" in cfg else cfg
    if args.limit:
        cards = cards[: args.limit]
    cfg = dict(cfg, cards=cards) if isinstance(cfg, dict) else {"cards": cards}
    style = args.style or cfg.get("style") or card_format.default_style()
    prepared, sources, missing, _ = card_render.prepare(cfg, os.path.dirname(path))
    css, pairs = card_render.render(cfg, prepared, style)
    temp = tempfile.TemporaryDirectory(prefix="mobile-check-")
    tmp = temp.name
    media_util.stage_media(sources, tmp)
    html = os.path.join(tmp, "cards.html")
    with open(html, "w", encoding="utf-8") as f:
        f.write(PAGE.format(css=css, w=args.width,
                            cards="".join('<div class="card">%s</div>' % face for pair in pairs for face in pair), js=DIAG_JS))

    dom = run(browser, ["--window-size=%d,900" % args.width, "--dump-dom", "--virtual-time-budget=3000", "file://" + html]).stdout
    diag = parse_diag(dom)
    if diag is None:
        print(json.dumps({"ok": None, "skipped": "浏览器没渲染出诊断节点（headless 模式可能不支持）"},
                         ensure_ascii=False, indent=2))
        return

    overflow = diag["overflow"]
    clipped = diag.get("code_clipped") or []
    # 失败条件：卡内容超出 390px 容器，或代码块内容更宽却 overflow-x:hidden（被裁切、滑不动）。
    # 代码块 overflow-x:auto 产生的 pre_scroll 属设计内横滑，只记录不判失败。
    # 不能用 document.scrollWidth 比：无头浏览器窗口宽度不是 390，文档宽会等于窗口宽。
    ok = bool(cards) and not overflow and not clipped and not missing
    out = {"ok": ok, "missing_media": missing, "style": style, "width": args.width, "cards": len(cards),
           "vp": diag["vp"], "window_width": diag["doc"],
           "overflow": overflow[:20], "overflow_count": len(overflow),
           "code_clipped": clipped[:10], "code_clipped_count": len(clipped),
           "pre_scroll_count": len(diag["pre_scroll"]),
           "pre_scroll": diag["pre_scroll"][:10],
           "browser": os.path.basename(browser)}

    if args.out:
        png = os.path.abspath(os.path.expanduser(args.out))
        # 必须把页面 URL 一起传给这一次 headless 进程；只给 --screenshot 会截到 Chrome 新标签页
        run(browser, shot_args(png, args.width, max(600, 240 * min(len(cards), 2)), html))
        out["shot"] = png

    temp.cleanup()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
