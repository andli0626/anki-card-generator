#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线浏览器截图共享后端（diagram_render / page_replica 共用，不引入第三套实现）。

两条驱动路径，优先级固定：
  1. 可选 Playwright 驱动本机 Chrome：可在浏览器层拦截并记录全部 http/https 请求；
  2. 无 Playwright 时退回临时 profile 的 Chrome CLI：用死端口代理 + 域名解析黑洞阻断外网。

无论哪条路径都不联网安装依赖；截图失败 / 产物缺失 / 空白图都抛 RuntimeError，由调用方决定退出码。
"""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

CHROME_TIMEOUT = 45
# 死端口代理：Chrome CLI 回落路径用它在浏览器层阻断 http/https（file:// 不走代理）
BLOCK_PROXY = "http://127.0.0.1:9"

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
]
CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                "microsoft-edge", "msedge")

# ---- 静态离线审计：页面 HTML 只允许内联 CSS / data: 资源 / 片段 ----
_EXT_REF_RE = re.compile(r"(?i)\b(?:src|href|action|poster|data-src)\s*=\s*[\"']?\s*(https?:)?//")
_CSS_URL_RE = re.compile(r"(?i)url\(\s*[\"']?\s*(https?:)?//")
_CSS_IMPORT_RE = re.compile(r"(?i)@import\b")
_TAG_SCRIPT_RE = re.compile(r"(?i)<script\b")
_TAG_EMBED_RE = re.compile(r"(?i)<(?:iframe|object|embed|base|meta\s+http-equiv=[\"']?refresh)\b")
_LINK_TAG_RE = re.compile(r"(?i)<link\b[^>]*\bhref\s*=\s*[\"']?(?!data:)[^>]*>")
_INLINE_HANDLER_RE = re.compile(r"(?i)\son[a-z]{3,12}\s*=\s*[\"'][^\"']*[\"']")
_JS_PROTO_RE = re.compile(r"(?i)javascript\s*:")


def which_chrome(hint=None):
    """返回可用于无头截图的 Chrome/Chromium 路径；找不到返回 None。"""
    env = os.environ.get("CHROME_BIN")
    if hint:
        return hint
    if env and os.path.isfile(env):
        return env
    for c in CHROME_CANDIDATES:
        if os.path.isfile(c):
            return c
    for name in CHROME_NAMES:
        p = shutil.which(name)
        if p:
            return p
    return None


def audit_offline_html(html_text):
    """静态审计页面 HTML 是否自包含离线；返回违规项列表（空列表 = 通过）。

    拦截：<script>、http(s)/协议相对外链、@import、外链 <link>、<iframe>/<object>/<embed>、
    内联事件处理器、javascript: 伪协议。
    """
    text = str(html_text or "")
    issues = []
    checks = [
        ("script_tag", _TAG_SCRIPT_RE, "禁止 <script> 标签"),
        ("external_ref", _EXT_REF_RE, "禁止外链 src/href/action"),
        ("css_external_url", _CSS_URL_RE, "禁止 CSS 外链 url()"),
        ("css_import", _CSS_IMPORT_RE, "禁止 @import"),
        ("embedded_frame", _TAG_EMBED_RE, "禁止 iframe/object/embed/base/meta refresh"),
        ("external_link_tag", _LINK_TAG_RE, "禁止外链 <link>"),
        ("inline_handler", _INLINE_HANDLER_RE, "禁止内联事件处理器"),
        ("javascript_proto", _JS_PROTO_RE, "禁止 javascript: 伪协议"),
    ]
    for code, rx, desc in checks:
        m = rx.search(text)
        if m:
            issues.append("%s: %s（命中 %r）" % (code, desc, text[m.start():m.start() + 40].replace("\n", " ")))
    return issues


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def is_blank_image(path, tol=8, min_ratio=0.004):
    """判断截图是不是空白页/纯色页。返回 (is_blank, detail)。

    detail：distinct_colors（采样到的颜色数）与 content_ratio（与主背景色差异明显的像素占比）。
    """
    try:
        from PIL import Image
    except ImportError:
        # 没有 Pillow 时退化为文件大小判断：极小文件几乎一定是空白
        size = os.path.getsize(path) if os.path.isfile(path) else 0
        return (size < 2048), {"distinct_colors": 0, "content_ratio": 0.0, "size": size}
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        small = rgb.copy()
        small.thumbnail((480, 480))
        colors = small.getcolors(maxcolors=1 << 24) or []
        total = sum(c for c, _ in colors) or 1
        colors.sort(reverse=True)
        bg = colors[0][1]
        diff = 0
        px = small.load()
        w, h = small.size
        step = 1
        n = 0
        for y in range(0, h, step):
            for x in range(0, w, step):
                r, g, b = px[x, y]
                n += 1
                if abs(r - bg[0]) > tol or abs(g - bg[1]) > tol or abs(b - bg[2]) > tol:
                    diff += 1
        ratio = diff / max(1, n)
        distinct = len(colors)
        blank = distinct <= 1 or ratio < min_ratio
        return blank, {"distinct_colors": distinct, "content_ratio": round(ratio, 5),
                       "top_color": "#%02x%02x%02x" % tuple(bg[:3])}


def _try_playwright(chrome_bin, html_path, out_png, width, height, scale, selector,
                    timeout, block_network, with_dom=False, wait_js=None):
    """Playwright 路径。未安装时返回 None；已安装但失败抛 RuntimeError。

    with_dom=True 时截图与 DOM 采集在同一浏览器会话完成（不二次启动浏览器）。
    """
    try:
        from playwright.sync_api import sync_playwright, Error as PlaywrightError
    except ImportError:
        return None
    blocked = []
    fit_timed_out = False
    dom = None
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome_bin, headless=True,
                                         timeout=timeout * 1000)
            try:
                page = browser.new_page(viewport={"width": int(width), "height": int(height)},
                                        device_scale_factor=scale)
                page.set_default_timeout(timeout * 1000)

                def _route(route):
                    try:
                        blocked.append(route.request.url)
                    except Exception:
                        pass
                    route.abort()

                if block_network:
                    page.route("http://**/*", _route)
                    page.route("https://**/*", _route)
                page.goto(Path(html_path).resolve().as_uri(), wait_until="load")
                page.evaluate("async () => { if (document.fonts && document.fonts.ready) await document.fonts.ready;"
                              " await Promise.all(Array.from(document.images, i => i.decode().catch(() => 0))); }")
                if wait_js:
                    try:
                        page.wait_for_function(wait_js, timeout=min(int(timeout * 1000), 10000))
                    except PlaywrightError:
                        fit_timed_out = True
                target = page.locator(selector) if selector else page
                target.screenshot(path=str(out_png), animations="disabled")
                if with_dom:
                    dom = page.content()
            finally:
                browser.close()
    except PlaywrightError as exc:
        raise RuntimeError("chrome_screenshot_failed: " + str(exc)) from exc
    out = {"driver": "playwright", "blocked_requests": blocked,
           "network_blocked": "playwright-route-abort" if block_network else "off"}
    if with_dom:
        out["dom"] = dom
        out["fit_timed_out"] = fit_timed_out
    return out


def _chrome_cli(chrome_bin, html_path, out_png, width, height, scale, timeout, block_network,
                with_dom=False):
    """Chrome CLI 兜底路径：临时 profile；可选死端口代理 + DNS 黑洞阻断外网。"""
    def base_cmd(profile):
        c = [chrome_bin, "--headless=new", "--disable-gpu", "--no-first-run",
             "--no-default-browser-check", "--disable-background-networking",
             "--disable-component-update", "--disable-sync", "--disable-default-apps",
             "--hide-scrollbars", "--disable-extensions", "--mute-audio",
             "--allow-file-access-from-files"]
        if block_network:
            c += ["--proxy-server=" + BLOCK_PROXY, "--proxy-bypass-list=<-loopback>",
                  "--host-resolver-rules=MAP * ~NOTFOUND"]
        c.append("--user-data-dir=" + profile)
        return c

    url = Path(html_path).resolve().as_uri()
    dom = None
    try:
        with tempfile.TemporaryDirectory(prefix="anki-browser-shot-") as profile:
            cmd = base_cmd(profile) + [
                "--force-device-scale-factor=%s" % scale,
                "--window-size=%d,%d" % (int(width), int(height)),
                "--virtual-time-budget=4000", "--screenshot=%s" % out_png, url]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if with_dom:
                dcmd = base_cmd(os.path.join(profile, "dom-profile")) + [
                    "--virtual-time-budget=4000", "--dump-dom", url]
                dproc = subprocess.run(dcmd, capture_output=True, text=True, timeout=timeout)
                dom = dproc.stdout or ""
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("chrome_timeout: 无头截图超过 %ss" % timeout) from exc
    except OSError as exc:
        raise RuntimeError("chrome_exec_failed: %s" % exc) from exc
    if not os.path.isfile(out_png) or os.path.getsize(out_png) < 100:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        raise RuntimeError("chrome_screenshot_failed: rc=%s %s" % (proc.returncode, " | ".join(detail)))
    out = {"driver": "chrome-cli", "blocked_requests": [],
           "network_blocked": "chrome-cli-dead-proxy+dns-blackhole" if block_network else "off"}
    if with_dom:
        out["dom"] = dom
        out["fit_timed_out"] = False
    return out


def capture_html(html_path, out_png, width, height, scale=1.0, selector=None,
                 timeout=CHROME_TIMEOUT, chrome_hint=None, block_network=True,
                 with_dom=False, wait_js=None, allow_cli_fallback=False):
    """把本地 HTML 截成 PNG。返回 {"png","driver","blocked_requests","network_blocked"}。

    - 自动删除目标位置的历史文件，避免把旧图当新图；失败必抛错。
    - block_network=True 时，两条驱动路径都在浏览器层阻断全部非 file/data 请求。
    - with_dom=True：同一会话返回页面 DOM（info["dom"]）。
    - allow_cli_fallback=True：Playwright 驱动失败时再尝试 Chrome CLI，并记录 playwright_error。
    """
    html_path = str(html_path)
    out_png = str(out_png)
    chrome_bin = which_chrome(chrome_hint)
    if not chrome_bin:
        raise RuntimeError("chrome_unavailable: 未找到 Chrome/Chromium/Edge（可用 --browser 或 CHROME_BIN 指定）")
    os.makedirs(os.path.dirname(os.path.abspath(out_png)) or ".", exist_ok=True)
    if os.path.exists(out_png):
        os.remove(out_png)
    pw_error = None
    try:
        info = _try_playwright(chrome_bin, html_path, out_png, width, height, scale, selector,
                               timeout, block_network, with_dom=with_dom, wait_js=wait_js)
    except RuntimeError as exc:
        if not allow_cli_fallback:
            raise
        pw_error = str(exc)
        info = None
    if info is None:
        info = _chrome_cli(chrome_bin, html_path, out_png, width, height, scale, timeout, block_network,
                           with_dom=with_dom)
    if not os.path.isfile(out_png) or os.path.getsize(out_png) < 100:
        raise RuntimeError("chrome_screenshot_failed: 截图文件缺失或为空：%s" % out_png)
    info.update({"png": out_png, "browser": chrome_bin})
    if pw_error:
        info["playwright_error"] = pw_error[:300]
    return info