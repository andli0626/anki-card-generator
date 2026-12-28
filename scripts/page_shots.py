#!/usr/bin/env python3
"""页面效果截图：把「跑起来的界面」变成卡片配图。

面向单文件前端原型 / 演示工程（index.html 自带路由、状态与渲染函数）：
按 spec 逐页设置角色与前置状态，调用页面自己的 go() 切路由，等稳定后截图，
可选直接挂回 cards.json 的 image/image_caption。

三条踩过的硬事实（写进代码注释，别问为什么这么绕）：
  1. 同一页面内改 location.hash 不会重跑 DOMContentLoaded，直接 goto(url#/route)
     拿到的是首页；必须先让页面完成首次启动，再用页面自己的 go() 切路由。
  2. 多数演示工程在 render() 里做权限回落（!can(route) → homeRoute()），
     所以要先把 S.role 设成有权限的角色，再 go(base)，再 go(目标)。
  3. 只展示「完成态」的页面（AI 初筛、3D 建模等）要先在 setup 里改状态再重新 go()，
     否则截到的是空态骨架。

用法：
  python3 page_shots.py --html /path/index.html --spec shots.json --out figs/pages

spec（list 或 {"base": ..., "shots": [...]}）：
{
  "base": "#/dashboard",
  "base_route": "dashboard",
  "shots": [
    {"name": "01-login", "route": "", "role": "", "wait": 600,
     "caption": "登录页：伪 VS Code 编译动画"},
    {"name": "02-dashboard", "route": "dashboard", "role": "platform"},
    {"name": "03-init", "route": "init", "param": "setup", "role": "platform",
     "setup": "S.init.step = 2"},
    {"name": "15-repairmind", "route": "ai-repair", "role": "ai",
     "actions": [{"click_text": "填入示例", "wait": 600},
                 {"click_text": "提交案例", "wait": 1800}]}
  ]
}
"""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import sys
import time

BROWSER_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]


def find_browser(hint=None):
    if hint and os.path.exists(hint):
        return hint
    for p in BROWSER_CANDIDATES:
        if os.path.exists(p):
            return p
    for name in ("google-chrome", "chromium", "chromium-browser", "msedge"):
        p = shutil.which(name)
        if p:
            return p
    return None


def load_spec(path):
    data = json.load(open(path, encoding="utf-8"))
    if isinstance(data, list):
        data = {"shots": data}
    shots = data.get("shots") or data.get("pages") or []
    if not shots:
        raise SystemExit("spec 里没有 shots/pages：%s" % path)
    names = [s.get("name") for s in shots]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise SystemExit("截图 name 重复：%s" % ", ".join(sorted(dup)))
    return data


def js_str(s):
    return json.dumps(s, ensure_ascii=False)


def compress(src, dst, fmt, quality, max_width):
    from PIL import Image
    im = Image.open(src).convert("RGB")
    w, h = im.size
    if max_width and w > max_width:
        im = im.resize((max_width, int(h * max_width / w)), Image.LANCZOS)
    if fmt == "jpeg":
        im.save(dst, quality=quality, optimize=True)
    else:
        im.save(dst, optimize=True)
    return im.size, os.path.getsize(dst)


def live_caption(shot):
    """实拍图注统一以「页面实拍：」开头（page_live 只认这个前缀，避免和静态复刻混淆）。"""
    cap = str(shot.get("caption") or "").strip()
    if cap and not cap.startswith("页面实拍："):
        return "页面实拍：" + cap
    return cap


def capture(page, name, role, shot, out_dir, ext, raw_dir, fmt, quality, max_width):
    """截一张并落盘压缩，返回报告条目。"""
    raw = os.path.join(raw_dir, name + ".png")
    page.screenshot(path=raw)
    final = os.path.join(out_dir, name + ext)
    size, kb = compress(raw, final, fmt, quality, max_width)
    route = page.evaluate("() => (typeof S !== 'undefined' ? S.route : '')")
    item = {"name": name, "route": route, "role": role, "file": os.path.relpath(final, out_dir),
            "size": list(size), "kb": round(kb / 1024, 1), "caption": live_caption(shot), "raw": raw,
            "capture_kind": "page_live", "status": "ok",
            "png_sha256": hashlib.sha256(open(final, "rb").read()).hexdigest()}
    print("  %-18s route=%-16s %sx%s  %sKB" % (name, route, size[0], size[1], item["kb"]))
    if shot.get("expect_route") is not None and route != shot["expect_route"]:
        print("  ! %s 期望停在 %s，实际 %s（多半被权限回落或 go 未生效）"
              % (name, shot["expect_route"], route), file=sys.stderr)
    return item


def contact_sheet(items, out_path, thumb_w=420, cols=3):
    """把截图拼成一张复核缩略图：人工一眼能看出谁空、谁糊、谁截错页。"""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    if not items:
        return None
    tiles = []
    for it in items:
        im = Image.open(it["raw"])
        im = im.convert("RGB")
        w, h = im.size
        im = im.resize((thumb_w, int(h * thumb_w / w)), Image.LANCZOS)
        tiles.append((it["name"], im))
    th = max(t.size[1] for _, t in tiles) + 22
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (thumb_w * cols, th * rows), "#111318")
    draw = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(tiles):
        x = (i % cols) * thumb_w
        y = (i // cols) * th
        sheet.paste(im, (x, y + 22))
        draw.text((x + 6, y + 5), name, fill="#e6e8ee")
    sheet.save(out_path, optimize=True)
    return out_path


def run(args):
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        print("缺 playwright：python3 -m pip install --target <Caches>/playwright playwright", file=sys.stderr)
        print("并执行：python3 -m playwright install chromium", file=sys.stderr)
        return 2
    exe = find_browser(args.browser)
    if not exe:
        print("没找到可用的 Chrome/Chromium/Edge，用 --browser 指定可执行文件", file=sys.stderr)
        return 2

    spec = load_spec(args.spec)
    base = spec.get("base", "#/")
    base_route = spec.get("base_route", args.base_route)
    html = pathlib.Path(args.html).resolve().as_uri()
    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)
    fmt = args.format
    ext = ".jpg" if fmt == "jpeg" else ".png"

    html_sha = ""
    try:
        html_sha = hashlib.sha256(open(args.html, "rb").read()).hexdigest()
    except OSError:
        pass
    report = {"schema": "page_report/v2", "generator": "page_shots.py", "capture_kind": "page_live",
              "html": args.html, "spec": args.spec, "viewport": [args.width, args.height],
              "browser": exe, "generated_at": time.strftime("%Y-%m-%d %H:%M"),
              "html_sha256": html_sha,
              "sources": [{"file": args.html, "sha256": html_sha}] if html_sha else [],
              "status": "ok", "shots": []}
    raw_dir = os.path.join(out_dir, "_raw")
    os.makedirs(raw_dir, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=exe, headless=True, args=["--allow-file-access-from-files"])
        ctx = browser.new_context(viewport={"width": args.width, "height": args.height},
                                  device_scale_factor=args.dpr)
        page = ctx.new_page()
        page.goto(html + base, wait_until="load")
        spec_boot = spec.get("boot_wait", args.boot_wait)
        page.wait_for_timeout(300 if (spec["shots"][0].get("phase") == "boot") else spec_boot)
        boot_until = spec.get("boot_until") or ""
        bootstrap = spec.get("bootstrap") or ""
        boot_done = False
        pending_boot = []   # 加载态截图放最后：重新加载一次再拍，不受主线 rAF 冻结影响
        by_name = {}

        for shot in spec["shots"]:
            name = shot["name"]
            if shot.get("phase") == "boot":
                pending_boot.append(shot)
                continue
            if not boot_done:
                if boot_until:
                    try:
                        page.wait_for_function(boot_until, timeout=args.boot_timeout * 1000)
                    except Exception:
                        print("  ! 启动条件 %s 未满足，按当前状态继续（可用 bootstrap 显式推进）"
                              % boot_until, file=sys.stderr)
                else:
                    page.wait_for_timeout(spec_boot)
                if bootstrap:
                    page.evaluate("(code) => { eval(code); }", bootstrap)
                    page.wait_for_timeout(200)
                boot_done = True
            role = shot.get("role") or args.role_default
            br = shot.get("base_route", base_route)   # 单张可覆盖：登录页不 go 基线
            # ① 先回到基线路由并设角色，避免被 render() 的权限回落弹走
            if role:
                page.evaluate("(r) => { if (typeof S !== 'undefined') S.role = r; }", role)
            if br:
                page.evaluate("(r) => { if (typeof go === 'function') go(r); }", br)
                page.wait_for_timeout(400)
            # ② 前置状态：空态/完成态都在这里显式改
            setup = shot.get("setup")
            if setup:
                page.evaluate("(code) => { eval(code); }", setup)
                page.wait_for_timeout(200)
                if br:
                    page.evaluate("(r) => { if (typeof go === 'function') go(r); }", br)
                    page.wait_for_timeout(300)
            # ③ 经页面自己的 go() 切到目标路由（route 为空表示停在首页/登录态）
            route = shot.get("route")
            if route:
                param = shot.get("param")
                if param:
                    page.evaluate("([r, p]) => { if (typeof go === 'function') go(r, p); }", [route, param])
                else:
                    page.evaluate("(r) => { if (typeof go === 'function') go(r); }", route)
            # ④ 交互：点按钮、等待、再执行表达式
            for act in shot.get("actions") or []:
                if act.get("eval"):
                    page.evaluate("(code) => { eval(code); }", act["eval"])
                if act.get("click_text"):
                    page.get_by_text(act["click_text"], exact=act.get("exact", False)).first.click()
                if act.get("click_selector"):
                    page.click(act["click_selector"])
                page.wait_for_timeout(act.get("wait", 500))
            page.wait_for_timeout(shot.get("wait", args.wait))

            by_name[name] = capture(page, name, role, shot, out_dir, ext, raw_dir,
                                    fmt, args.jpeg_quality, args.max_width)

        for shot in pending_boot:
            page.goto(html + shot.get("base", base), wait_until="load")
            page.wait_for_timeout(shot.get("wait", 500))
            by_name[shot["name"]] = capture(page, shot["name"], "", shot, out_dir, ext, raw_dir,
                                           fmt, args.jpeg_quality, args.max_width)

        report["shots"] = [by_name[s["name"]] for s in spec["shots"] if s["name"] in by_name]
        browser.close()

    sheet = None
    if not args.no_contact_sheet:
        sheet = contact_sheet(report["shots"], os.path.join(out_dir, "_contact-sheet.jpg"),
                              cols=args.sheet_cols)
        if sheet:
            report["contact_sheet"] = os.path.relpath(sheet, out_dir)

    # 挂卡：spec 项写 "cards": [3,7] 即按卡号（1-based）写回 image/image_caption
    attached = []
    if args.attach:
        cards_path = args.attach
        data = json.load(open(cards_path, encoding="utf-8"))
        for shot in spec["shots"]:
            idxs = shot.get("cards") or []
            if not idxs:
                continue
            fname = shot["name"] + ext
            rel = (args.image_prefix or "figs/pages/") + fname
            for n in idxs:
                if n < 1 or n > len(data["cards"]):
                    print("  ! 卡号越界：%s（共 %d 张）" % (n, len(data["cards"])))
                    continue
                c = data["cards"][n - 1]
                c["image"] = rel
                c["image_caption"] = live_caption(shot) or c.get("image_caption") or shot["name"]
                c["image_origin"] = "page_live"
                c["image_scope"] = "card"
                attached.append((n, c.get("front", "")[:20], rel))
        tmp_cards = cards_path + ".tmp"
        with open(tmp_cards, "w", encoding="utf-8") as f:
            # 与 delivery.py 写 gen/cards.json 的规范格式一致（indent=2 + 结尾换行），避免累计台账 cards_hash 失效
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp_cards, cards_path)

    json.dump(report, open(os.path.join(out_dir, "_report.json"), "w"), ensure_ascii=False, indent=1)
    lines = ["# 页面截图报告（page_live 实拍）", "",
             "- 类型：**page_live 运行实拍**（真实运行页面截图；图注以「页面实拍：」开头）",
             "- html：`%s`" % args.html, "- 视口：%dx%d dpr=%s" % (args.width, args.height, args.dpr),
             "- 浏览器：`%s`" % exe, "- 生成：%s" % report["generated_at"], "",
             "| 截图 | 落点路由 | 角色 | 尺寸 | 体积 | 图注 |", "|---|---|---|---|---|---|"]
    for it in report["shots"]:
        lines.append("| %s | %s | %s | %sx%s | %sKB | %s |"
                     % (it["name"], it["route"] or "—", it["role"] or "—", it["size"][0], it["size"][1],
                        it["kb"], it["caption"] or "—"))
    if attached:
        lines += ["", "## 已挂卡", ""] + ["- 卡 %d（%s）：`%s`" % a for a in attached]
    lines += ["", "## 复核", "",
              "打开 `%s` 一眼看全量截图，再逐张 Read 原图确认：页面没停错、数字与结论对得上、没有空态骨架。"
              % (report.get("contact_sheet") or "_contact-sheet.jpg")]
    open(os.path.join(out_dir, "_report.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")

    print(json.dumps({"shots": len(report["shots"]), "out": out_dir,
                      "attached": len(attached), "contact_sheet": report.get("contact_sheet")},
                     ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser(description="按路由与角色批量截图，可挂回 cards.json")
    ap.add_argument("--html", required=True, help="本机 html 文件（index.html）")
    ap.add_argument("--spec", required=True, help="截图 spec（json）")
    ap.add_argument("--out", default="figs/pages", help="输出目录（默认 figs/pages）")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=980)
    ap.add_argument("--dpr", type=float, default=1)
    ap.add_argument("--format", choices=["jpeg", "png"], default="jpeg")
    ap.add_argument("--jpeg-quality", dest="jpeg_quality", type=int, default=84)
    ap.add_argument("--max-width", dest="max_width", type=int, default=1400,
                    help="压缩后的最大宽度，0 表示不缩放")
    ap.add_argument("--wait", type=int, default=1200, help="每页稳定等待毫秒")
    ap.add_argument("--boot-wait", dest="boot_wait", type=int, default=800, help="首屏加载后等待毫秒")
    ap.add_argument("--boot-timeout", dest="boot_timeout", type=int, default=20,
                    help="等待 boot_until 条件的超时秒数（默认 20）")
    ap.add_argument("--role-default", dest="role_default", default="platform")
    ap.add_argument("--base-route", dest="base_route", default="dashboard",
                    help="切场前先 go 到的基线路由；没有 go() 的工程传空串")
    ap.add_argument("--browser", default=None, help="浏览器可执行文件路径")
    ap.add_argument("--attach", default=None, help="写回配图的 cards.json 路径")
    ap.add_argument("--image-prefix", dest="image_prefix", default="figs/pages/",
                    help="写进 cards.json 的 image 前缀（相对 gen/）")
    ap.add_argument("--no-contact-sheet", dest="no_contact_sheet", action="store_true")
    ap.add_argument("--sheet-cols", dest="sheet_cols", type=int, default=3)
    sys.exit(run(ap.parse_args()))


if __name__ == "__main__":
    main()
