#!/usr/bin/env python3
"""把网页/公众号文章抓成本地 markdown + 图片目录，交给 ingest_source.py 摄取。

为什么需要它：
- 公众号、知乎、多数 CMS 的图片是 `data-src` 懒加载，纯文本抓取（web_fetch）
  只拿到文字，图片全丢，后面「按需配图」自然无图可配；
- 图片还带 referer 防盗链，必须带 Referer 下载；
- 抓成「md + media/」后，ingest 会像处理本地文档一样抽取图片，
  并给出「本批可用配图」清单。

用法：
  python3 scripts/fetch_web.py --url "https://mp.weixin.qq.com/s/xxxx" --out ./00-源料/微信文章
  python3 scripts/fetch_web.py --url "https://example.com/post" --out ./tmp --name 某文章

产出：
  OUT/<标题>.md          正文（保留 01/（一）这类层级，转成 ## / ###）
  OUT/media/<n>.<ext>    文中图片，按出现顺序命名
"""

import argparse
import html as html_lib
import os
import re
import sys
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36")

IMG_TAG = re.compile(r"(?is)<img\b[^>]*>")
SRC_ATTR = re.compile(r"""(?is)(?:data-src|data-original|src)\s*=\s*("[^"]*"|'[^']*')""")
SCRIPT_BLOCK = re.compile(r"(?is)<(script|style|noscript)\b.*?</\1>")
TAG = re.compile(r"(?is)<[^>]+>")
SPACE = re.compile(r"[ \t\u00a0]+")


def fetch(url, referer=None):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Referer": referer or "https://mp.weixin.qq.com/",
        "Accept-Language": "zh-CN,zh;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
        ctype = r.headers.get("Content-Type", "")
    enc = "utf-8"
    m = re.search(r"charset=([\w-]+)", ctype, re.I)
    if m:
        enc = m.group(1)
    try:
        return raw.decode(enc, errors="replace"), enc
    except LookupError:
        return raw.decode("utf-8", errors="replace"), "utf-8"


def pick_title(page):
    for pat in (r'(?is)<h1[^>]*class="[^"]*rich_media_title[^"]*"[^>]*>(.*?)</h1>',
                r"(?is)<h1[^>]*>(.*?)</h1>",
                r"(?is)<title[^>]*>(.*?)</title>"):
        m = re.search(pat, page)
        if m:
            t = html_lib.unescape(TAG.sub("", m.group(1))).strip()
            t = re.sub(r"\s+", " ", t)
            if t:
                return t
    return "网页文章"


def body_slice(page):
    """公众号取 #js_content，其余站点取 <body>，都砍掉尾部推荐区。"""
    start = page.find('id="js_content"')
    if start != -1:
        start = page.rfind("<", 0, start)
        end = page.find('id="js_pc_qr_code"', start)
        if end == -1:
            end = page.find('<script', start)
        if end == -1:
            end = len(page)
        return page[start:end]
    m = re.search(r"(?is)<body[^>]*>(.*)</body>", page)
    return m.group(1) if m else page


def save_image(url, media_dir, idx):
    url = html_lib.unescape(url).strip()
    if not url or url.startswith("data:"):
        return None
    if url.startswith("//"):
        url = "https:" + url
    if not url.startswith("http"):
        return None
    ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
        ext = ".jpg"
    name = "%02d%s" % (idx, ext)
    path = os.path.join(media_dir, name)
    if os.path.exists(path):
        return name
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Referer": "https://mp.weixin.qq.com/",
        })
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        if len(data) < 1024:  # 防盗链占位图/错误页
            return None
        with open(path, "wb") as f:
            f.write(data)
        return name
    except Exception as e:
        print("  图片失败 %s: %s" % (name, e), file=sys.stderr)
        return None


def to_markdown(html, media_dir):
    html = SCRIPT_BLOCK.sub("", html)

    counter = [0]

    def img_sub(m):
        sa = SRC_ATTR.search(m.group(0))
        if not sa:
            return ""
        counter[0] += 1
        name = save_image(sa.group(1).strip("\"'"), media_dir, counter[0])
        if not name:
            return ""
        return "\n\n![图片](media/%s)\n\n" % name

    html = IMG_TAG.sub(img_sub, html)
    # 块级标签 → 换行
    html = re.sub(r"(?is)<br\s*/?>", "\n", html)
    html = re.sub(r"(?is)</(p|section|div|li|h[1-6]|blockquote|tr)>", "\n", html)
    text = TAG.sub("", html)
    text = html_lib.unescape(text)
    text = SPACE.sub(" ", text)
    lines = []
    for ln in text.split("\n"):
        ln = ln.strip()
        if not ln:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        lines.append(ln)
    # 公众号常见标题：01XXX / （一）XXX
    out = []
    for ln in lines:
        if re.match(r"^0\d\s*[^\d]", ln) and len(ln) <= 30:
            ln = re.sub(r"^(0\d)\s*", r"\1 ", ln)
            out.extend(["", "## " + ln, ""])
        elif re.match(r"^（[一二三四五六七八九十]+）", ln) and len(ln) <= 30:
            out.extend(["", "### " + ln, ""])
        else:
            out.append(ln)
    md = "\n".join(out)
    md = re.sub(r"\n{3,}", "\n\n", md).strip() + "\n"
    return md, counter[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", help="文件名，默认用文章标题")
    args = ap.parse_args()

    page, enc = fetch(args.url)
    title = pick_title(page)
    body = body_slice(page)
    media_dir = os.path.join(args.out, "media")
    os.makedirs(media_dir, exist_ok=True)
    md, n_img = to_markdown(body, media_dir)

    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", args.name or title).strip("._")[:60] or "网页文章"
    path = os.path.join(args.out, safe + ".md")
    header = "# %s\n\n> 来源：%s\n\n" % (title, args.url)
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + md)
    print("md: %s" % path)
    print("title: %s" % title)
    print("images: %d" % n_img)
    print("chars: %d" % len(md))


if __name__ == "__main__":
    main()
