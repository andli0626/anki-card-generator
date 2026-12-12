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
                         扩展名按内容嗅探（公众号图常无后缀，GIF 会被存成 .jpg），
                         动画 GIF 取首帧、超大图缩到 1440px 再编码，避免 apkg 变几十 MB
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


LINK_ONLY = re.compile(r"^(?:\x01[^\x01]*\x01\s*)+$")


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
    body = m.group(1) if m else page
    return pick_main(body)


# 图片体积治理：一张 640×360 的动画 GIF 存成 .jpg 能有 9MB，26 张就 64MB，
# 出包后 Anki 又慢又占空间；扩展名错了 Anki 还可能渲染不出来。
MAX_IMAGE_KB = 900
MAX_IMAGE_W = 1440



# 非公众号页面（技术站、博客、文档站）常把正文包在固定容器里，直接取 <body>
# 会连着导航、目录树、推广条一起抓下来——抓公众号那套 #js_content 在这里不适用。
MAIN_ATTR = re.compile(
    r'(?is)<(div|article|section)\b[^>]*(?:id|class)\s*=\s*"[^"]*'
    r'(?:article|content-intro|doc-content|markdown|post-content|entry-content'
    r'|rich_media_content|main-content|detail-content|article-content)'
    r'[^"]*"[^>]*>')
TAGNAME = re.compile(r"(?is)</?(div|article|section)\b")


def _balanced(html, start, tag):
    """从 start 处的 <tag> 起按同名标签做深度配平，返回整块 HTML。"""
    depth, i = 0, start
    pat = re.compile(r"(?is)</?%s\b" % tag)
    while True:
        m = pat.search(html, i)
        if not m:
            return html[start:]
        if html[m.start():m.start() + 2] == "</":
            depth -= 1
        else:
            depth += 1
        i = m.end()
        if depth == 0:
            return html[start:html.find(">", m.start()) + 1]


def pick_main(html):
    """挑正文容器：候选里取纯文本最长的一块，太短就退回整页。"""
    best, best_len = None, 0
    for m in MAIN_ATTR.finditer(html):
        tag = m.group(1).lower()
        blk = _balanced(html, m.start(), tag)
        txt = re.sub(r"(?is)<[^>]+>", "", blk)
        n = len(re.sub(r"\s+", "", txt))
        if n > best_len:
            best, best_len = blk, n
    if best and best_len >= 600:
        return best
    m = re.search(r"(?is)<article[^>]*>(.*)</article>", html)
    if m and len(re.sub(r"(?is)<[^>]+>", "", m.group(1))) >= 600:
        return m.group(0)
    return html

def sniff_ext(data):
    """按文件头判断真实格式；URL 没后缀时别默认 .jpg。"""
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def shrink_image(path, max_kb=MAX_IMAGE_KB, max_w=MAX_IMAGE_W):
    """把过大/动图压到可接受体积；返回 (路径, 说明)。Pillow 缺失时原样返回。"""
    try:
        from PIL import Image
    except Exception:
        return path, ""
    kb = os.path.getsize(path) / 1024.0
    try:
        im = Image.open(path)
        frames = getattr(im, "n_frames", 1)
        note = ""
        if frames > 1:
            im.seek(0)                      # 知识卡里动图没意义，取首帧
            note = "动图转静态"
        im = im.convert("RGB") if im.mode not in ("RGB", "L") else im
        if im.width > max_w:
            h = round(im.height * max_w / im.width)
            im = im.resize((max_w, h), Image.LANCZOS)
            note = (note + "｜缩到 %dpx" % max_w) if note else "缩到 %dpx" % max_w
        if kb <= max_kb and not note:
            return path, ""
        out = os.path.splitext(path)[0] + ".jpg"
        quality = 82
        while quality >= 60:
            im.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
            if os.path.getsize(out) / 1024.0 <= max_kb:
                break
            quality -= 8
        if out != path and os.path.exists(path):
            os.remove(path)
        return out, note or "重编码"
    except Exception as e:
        print("  图片压缩失败 %s: %s" % (os.path.basename(path), e), file=sys.stderr)
        return path, ""


def save_image(url, media_dir, idx):
    url = html_lib.unescape(url).strip()
    if not url or url.startswith("data:"):
        return None
    if url.startswith("//"):
        url = "https:" + url
    if not url.startswith("http"):
        return None
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Referer": "https://mp.weixin.qq.com/",
        })
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        if len(data) < 1024:  # 防盗链占位图/错误页
            return None
        ext = sniff_ext(data) or os.path.splitext(
            urllib.parse.urlparse(url).path)[1].lower()
        if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
            ext = ".jpg"
        name = "%02d%s" % (idx, ext)
        path = os.path.join(media_dir, name)
        with open(path, "wb") as f:
            f.write(data)
        path, note = shrink_image(path)
        if note:
            print("  图%02d %s（%s）" % (idx, note, os.path.basename(path)))
        return os.path.basename(path)
    except Exception as e:
        print("  图片失败 %02d: %s" % (idx, e), file=sys.stderr)
        return None


def looks_like_heading(line):
    """独立成段的一行短句，像不像小标题。

    很多公众号长文的小节就是「OpenAI 开始认真卷 AI 的审美了」这种裸短句：
    没有编号、没有 markdown 标记，和正文段落一样都是一行。这里只做候选判断，
    默认不改写（--promote-candidates 才转 ##），避免把正文短句误当标题。
    """
    t = (line or "").strip()
    if not t or "\x02" in t:          # 代码块占位符，不是正文
        return False
    if t.startswith(("#", ">", "-", "*", "!", "|", "```")):
        return False
    if len(t) > 26 or len(t) < 4:
        return False
    if t[-1] in "。；，、：,;:":
        return False
    if "。" in t:                      # 句号=成句，不是标题
        return False
    if t.count("，") > 1 + (1 if t.endswith("？") else 0):
        return False
    if re.search(r"(?i)https?://|^[0-9.]+$", t):
        return False
    # 代码行 / 表格单元格 / 泛型声明：技术站正文里的 `public void start()`、
    # `类名 -> vehicle.Car`、`序号 方法描述` 形状与裸短句标题一致，靠形状分不开，
    # 只能按字符集拦掉——标题里几乎不会出现括号、尖括号、等号、分号与箭头。
    if re.search(r"[(){}\[\];=<>]|->|=>|::|\|", t):
        return False
    if re.match(r"^(序号|编号|名称|参数|返回|类型|描述|方法|字段|索引|属性)\s+\S", t):
        return False
    if re.match(r"^(public|private|protected|static|final|void|class|interface|enum|import|package|return|if|for|while|switch|try|catch)\b", t):
        return False
    return True


def detect_candidates(lines):
    """挑「短句 + 后面紧跟一整段正文」的行当标题候选。

    公众号排版里，小节标题和正文段落都是一行、彼此之间没有空行，
    所以不能靠「上下都空行」判断；改成看形状：
    自己短（≤26 字、没有句号）、后面那行是一整段（≥30 字、不是图片/引用）。
    """
    idx = []
    for i, ln in enumerate(lines):
        t = (ln or "").strip()
        if not t or t.startswith("#") or t.startswith("!["):
            continue
        if not looks_like_heading(t):
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j >= len(lines):
            continue
        nxt = lines[j].strip()
        if nxt.startswith(("#", "![", ">", "```")):
            continue
        if len(nxt) >= 30:            # 后面是一整段正文，才像标题
            idx.append(i)
    return idx


PRE_BLOCK = re.compile(r"(?is)<pre\b([^>]*)>(.*?)</pre>")


def to_markdown(html, media_dir, promote=False):
    html = SCRIPT_BLOCK.sub("", html)

    # 代码块先抽走：后面的「短行=噪声」规则会把单独一行 `}` 当成残留标点删掉，
    # 抽成占位符再还原，缩进、空行、花括号都原样保留。
    pres = []

    def pre_sub(m):
        attrs, inner = m.group(1), TAG.sub("", m.group(2))
        inner = html_lib.unescape(inner).replace("\r\n", "\n").strip("\n")
        lang = ""
        lm = re.search(r'(?i)(?:lang|class)\s*=\s*"([^"]*)"', attrs)
        if lm:
            words = re.findall(r"[A-Za-z+#]+", lm.group(1))
            if words:
                lang = words[-1].lower()
        pres.append((lang, inner))
        return "\n\x02P%d\x02\n" % (len(pres) - 1)

    html = PRE_BLOCK.sub(pre_sub, html)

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
    # 导航/目录靠「一行就是一个链接」识别：先给锚点打标记，纯链接行整行丢掉
    html = re.sub(r"(?is)<a\b[^>]*>(.*?)</a>",
                  lambda m: "\x01" + TAG.sub("", m.group(1)).strip() + "\x01", html)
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
        if LINK_ONLY.match(ln):
            continue                     # 目录/导航项
        if is_noise(ln):
            continue
        lines.append(ln.replace("\x01", ""))
    # 公众号常见标题：01XXX / （一）XXX / 一、XXX / 第X章 / 写在最后
    out = []
    for ln in lines:
        title = ln.strip()
        if "\x02" in title:             # 代码块占位符原样保留
            out.append(ln)
            continue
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
    # 裸短句小标题：默认只报告，加 --promote-candidates 才转成 ##
    cand_idx = detect_candidates(out)
    cands = [out[i].strip() for i in cand_idx]
    if promote:
        for i in cand_idx:
            out[i] = "## " + out[i].strip()
    # 还原代码块：统一成 ``` 围栏，语言按 <pre lang/class> 推断
    def restore(md_text):
        def rep(m):
            lang, code = pres[int(m.group(1))]
            return "```%s\n%s\n```" % (lang, code)
        return re.sub(r"\x02P(\d+)\x02", rep, md_text)

    md = restore("\n".join(out))
    md = re.sub(r"\n{3,}", "\n\n", md).strip() + "\n"
    return md, counter[0], cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", help="文件名，默认用文章标题")
    ap.add_argument("--promote-candidates", action="store_true",
                    help="把「独立成段的短句」当小标题转成 ##（默认只报告候选，不改写）")
    args = ap.parse_args()

    page, enc = fetch(args.url)
    title = pick_title(page)
    body = body_slice(page)
    media_dir = os.path.join(args.out, "media")
    os.makedirs(media_dir, exist_ok=True)
    md, n_img, cands = to_markdown(body, media_dir, promote=args.promote_candidates)

    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", args.name or title).strip("._")[:60] or "网页文章"
    path = os.path.join(args.out, safe + ".md")
    header = "# %s\n\n> 来源：%s\n\n" % (title, args.url)
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + md)
    print("md: %s" % path)
    print("title: %s" % title)
    print("images: %d" % n_img)
    n_head = sum(1 for ln in md.split("\n") if ln.startswith("## "))
    print("headings: %d" % n_head)
    print("candidates: %d" % len(cands))
    for c in cands[:8]:
        print("  候选标题：%s" % c)
    if n_head == 0 and not cands:
        print("提示：正文没有可识别的小标题，拆点前先在 md 里手工补 ##，否则所有卡出处都一样")
    elif n_head == 0:
        print("提示：确认上面的候选确实是标题后，加 --promote-candidates 重抓，或手工补 ##")
    print("chars: %d" % len(md))


if __name__ == "__main__":
    main()
