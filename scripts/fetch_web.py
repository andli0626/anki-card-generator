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
  OUT/<标题>.md          正文（保留 01/（一）/一、/第X章 这类层级，转成 ## / ###）
  OUT/media/<n>.<ext>    文中图片，按出现顺序命名，正文里写成 ![图NN](media/NN.jpg)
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
SPACE = re.compile(r"[ \t\u00a0\u200b\u200c\u200d\ufeff]+")

# 公众号尾部固定模块：不是正文，留着会把「点赞三连」写进知识块
NOISE_LINES = {
    "预览时标签不可点", "不喜欢", "赞", "在看", "分享", "收藏", "听过", "阅读原文",
    "更多", "写下你的留言", "分享到朋友圈", "朋友圈", "发送", "取消", "确定",
    "点击上方蓝字关注我们", "点个在看", "点赞", "推荐", "已关注", "关注",
    "长按识别二维码关注", "微信扫一扫关注该公众号",
}
NOISE_PREFIX = ("预览时", "微信扫一扫", "长按识别", "关注该公众号", "点击上方", "点击下方",
                "点击“", "点击蓝字", "点个", "喜欢此内容", "内容质量", "写下你的", "分享到")
# 纯标点/emoji/分隔符行（公众号里用来断句的「...」「——」「·」）
PUNCT_ONLY = re.compile(r"^[\W_]+$", re.U)
# 中文数字章节号：一、 / 二. / 三．/ 第十一章
CN_NUM = "一二三四五六七八九十百零〇两"
CN_HEADING = re.compile(r"^(?:[%s]{1,3}[、.．]\s*\S|第[0-9%s]{1,3}[章节部篇讲]\s*\S)" % (CN_NUM, CN_NUM))
# 常见小节标题（整行就是标题，没有标点）
PLAIN_HEADINGS = {"写在最后", "写在前面", "写在开头", "前言", "序言", "序", "引子", "结语",
                  "后记", "尾声", "总结", "小结", "附录", "致谢", "参考", "参考文献"}


def is_noise(line):
    """这一行是不是公众号尾部/模板噪声或残留标签。"""
    s = line.strip()
    if not s:
        return False
    if s in NOISE_LINES:
        return True
    if any(s.startswith(p) for p in NOISE_PREFIX):
        return True
    if s.startswith("<") and (len(s) <= 3 or not TAG.search(s)):
        return True          # 断掉的开标签，如行尾孤立的 `<div`
    if len(s) <= 12 and PUNCT_ONLY.match(s):
        return True
    return False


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
        # alt 带序号：part-XX.md 里的原文和「本批可用配图」能按编号对上
        return "\n\n![图%02d](media/%s)\n\n" % (counter[0], name)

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
        if is_noise(ln):
            continue
        lines.append(ln)
    # 公众号常见标题：01XXX / （一）XXX / 一、XXX / 第X章 / 写在最后
    out = []
    for ln in lines:
        title = ln.strip()
        if re.match(r"^0\d\s*[^\d]", title) and len(title) <= 30:
            title = re.sub(r"^(0\d)\s*", r"\1 ", title)
            out.extend(["", "## " + title, ""])
        elif re.match(r"^（[一二三四五六七八九十]+）", title) and len(title) <= 30:
            out.extend(["", "### " + title, ""])
        elif (CN_HEADING.match(title) and len(title) <= 40
              and not title.endswith(("。", "！", "？", "…", ".", "!", "?"))):
            out.extend(["", "## " + title, ""])
        elif title in PLAIN_HEADINGS:
            out.extend(["", "## " + title, ""])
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
    print("headings: %d" % sum(1 for ln in md.split("\n") if ln.startswith("## ")))
    print("chars: %d" % len(md))


if __name__ == "__main__":
    main()
