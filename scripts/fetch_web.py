#!/usr/bin/env python3
"""把网页/公众号文章抓成本地 markdown + 图片目录 + 元数据清单，交给 ingest_source.py 摄取。

为什么需要它：
- 公众号、知乎、多数 CMS 的图片是 `data-src` 懒加载，纯文本抓取（web_fetch）
  只拿到文字，图片全丢，后面「按需配图」自然无图可配；
- 图片还带 referer 防盗链，必须带 Referer 下载；
- 抓成「md + media/」后，ingest 会像处理本地文档一样抽取图片，
  并给出「本批可用配图」清单；
- 解读层需要溯源：作者 / 公众号 / 发布时间 / 原文链接 / 外链必须一起落地，
  否则卡片出处里没有原文地址，引用链也断了。

用法：
  python3 scripts/fetch_web.py --url "https://mp.weixin.qq.com/s/xxxx" --out ./00-源料/微信文章
  python3 scripts/fetch_web.py --url "https://example.com/post" --out ./tmp --name 某文章

产出：
  OUT/<标题>.md          正文（保留 01/（一）/一、/第X章 这类层级，转成 ## / ###）
                         文件头用 ingest_source.META_KEYS 的键写元信息：
                         原文地址 / 作者 / 所属平台 / 导出时间（抓不到的键不写空行）
  OUT/media/<n>.<ext>    文中图片，按出现顺序命名，正文里写成 ![图NN](media/NN.jpg)
                         扩展名按内容嗅探（公众号图常无后缀，GIF 会被存成 .jpg），
                         动画 GIF 取首帧、超大图缩到 1440px 再编码，避免 apkg 变几十 MB
  OUT/fetch.json         机器可读清单：url/标题/作者/公众号/发布时间/抓取时间/正文 sha1、
                         图片清单、外链清单、小节数、标题候选、推广信号、已写出的元信息键

退出码：
  0 正常；2 抓到的是验证页 / 错误页 / 空正文（不产出半截 md）
"""

import argparse
import hashlib
import html as html_lib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime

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

# 一整行只有链接 = 导航条 / 目录项，整行丢弃（与旧版 \x01 标记规则等价，
# 只是锚文本现在带上了 href）
LINK_ONLY_MD = re.compile(r"^(?:\[[^\]]*\]\([^)\s]+\)\s*)+$")

A_TAG = re.compile(r"(?is)<a\b([^>]*)>(.*?)</a>")
HREF_ATTR = re.compile(r"""(?is)href\s*=\s*("[^"]*"|'[^']*')""")

# 正文级推广话术：只标记、不自动删，解读时按「软文信号」降权
PROMO_PATTERNS = [
    ("限时", r"限时"),
    ("报名", r"报名"),
    ("课程", r"课程"),
    ("咨询", r"咨询"),
    ("加微信", r"加\s*微信|微信号"),
    ("扫码领", r"扫码(?:领|获取|关注)"),
    ("往期推荐", r"往期推荐|往期回顾|延伸阅读"),
    ("关注公众号", r"关注(?:我们的)?公众号|点击上方蓝字"),
    ("领取资料", r"领取(?:资料|干货|福利)"),
    ("私信", r"私信"),
]

# 错误页 / 验证页特征：命中且正文过短就判定抓取失败
ERROR_MARKERS = ["环境异常", "该内容已被发布者删除", "此内容因违规无法查看", "参数错误",
                 "该公众号已迁移", "链接已过期", "完成验证后即可继续访问"]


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


# ---------------------------------------------------------------- 元信息

def _meta_content(page, *keys):
    """读 <meta name|property="key" content="…">，两种属性顺序都认。"""
    for k in keys:
        for pat in (
            r'(?is)<meta[^>]+(?:name|property)\s*=\s*["\']%s["\'][^>]*content\s*=\s*["\']([^"\']*)["\']'
            % re.escape(k),
            r'(?is)<meta[^>]+content\s*=\s*["\']([^"\']*)["\'][^>]*(?:name|property)\s*=\s*["\']%s["\']'
            % re.escape(k),
        ):
            m = re.search(pat, page)
            if m and m.group(1).strip():
                return html_lib.unescape(m.group(1).strip())
    return ""


def _js_var(page, name):
    """读页面里的 `var name = "…";`（公众号把昵称/作者/发布时间都放在脚本变量里）。"""
    m = re.search(r'(?is)\b(?:var|let|const)?\s*%s\s*=\s*("([^"]*)"|\'([^\']*)\')' % re.escape(name), page)
    if not m:
        return ""
    return html_lib.unescape(m.group(2) if m.group(2) is not None else (m.group(3) or "")).strip()


def _tag_text(page, pattern):
    m = re.search(pattern, page)
    if not m:
        return ""
    return re.sub(r"\s+", " ", html_lib.unescape(TAG.sub("", m.group(1)))).strip()


def _fmt_time(raw):
    """unix 秒 / "YYYY-MM-DD HH:MM" / "YYYY-MM-DD" 统一成 "YYYY-MM-DD HH:MM"。"""
    s = (raw or "").strip().strip('"\'')
    if not s:
        return ""
    if re.fullmatch(r"\d{9,13}", s):
        ts = int(s)
        if ts > 10 ** 11:          # 毫秒
            ts //= 1000
        try:
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
        except (OverflowError, OSError, ValueError):
            return ""
    m = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})[日]?\s*(\d{1,2}):(\d{2})", s)
    if m:
        return "%s-%02d-%02d %02d:%02d" % (m.group(1), int(m.group(2)), int(m.group(3)),
                                            int(m.group(4)), int(m.group(5)))
    m = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", s)
    if m:
        return "%s-%02d-%02d 00:00" % (m.group(1), int(m.group(2)), int(m.group(3)))
    return ""


def pick_meta(page, url):
    """抽作者 / 公众号 / 发布时间 / 原创声明 / 平台。

    字段名按常见公众号页面形态多路兜底（js 变量 + meta + 固定 id/class）。
    抓不到就留空——**绝不编造**：解读稿里对应字段写「未获取」。
    """
    host = urllib.parse.urlparse(url).netloc.lower()
    is_wechat = "mp.weixin.qq.com" in host

    account = ""
    for raw in (_js_var(page, "nickname"),
                _tag_text(page, r'(?is)<a\b[^>]*id\s*=\s*["\']js_name["\'][^>]*>(.*?)</a>'),
                _tag_text(page, r'(?is)<span[^>]*class\s*=\s*["\'][^"\']*profile_nickname[^"\']*["\'][^>]*>(.*?)</span>'),
                _meta_content(page, "og:site_name")):
        if raw:
            account = raw
            break

    author = ""
    for raw in (_js_var(page, "author"),
                _meta_content(page, "author", "og:article:author", "article:author")):
        if raw:
            author = raw
            break

    publish_time = ""
    for raw in (_js_var(page, "ct"), _js_var(page, "create_time"), _js_var(page, "ori_create_time"),
                _tag_text(page, r'(?is)<em\b[^>]*id\s*=\s*["\']publish_time["\'][^>]*>(.*?)</em>'),
                _meta_content(page, "article:published_time", "og:release_date", "pubdate")):
        t = _fmt_time(raw)
        if t:
            publish_time = t
            break

    meta_text = _tag_text(page, r'(?is)<span[^>]*class\s*=\s*["\'][^"\']*rich_media_meta_text[^"\']*["\'][^>]*>(.*?)</span>')
    copyright_text = _tag_text(page, r'(?is)<[^>]*id\s*=\s*["\']js_copyright_statement["\'][^>]*>(.*?)</')
    declared = "%s %s" % (meta_text, copyright_text)
    if "原创" in declared:
        original = "原创"
    elif "转载" in declared or "来源" in declared:
        original = "转载"
    else:
        original = "未声明"

    if is_wechat:
        platform = "微信公众号·%s" % account if account else "微信公众号"
    else:
        platform = "网页·%s" % (host or "未知站点")

    return {"url": url, "host": host, "is_wechat": is_wechat, "account": account,
            "author": author, "publish_time": publish_time, "original": original,
            "platform": platform}


def header_lines(meta, fetched_at):
    """文件头元信息：只用 ingest_source.META_KEYS 里的键，抓不到的不写空行。"""
    lines = ["> 原文地址：%s" % meta["url"]]
    if meta.get("author"):
        lines.append("> 作者：%s" % meta["author"])
    lines.append("> 所属平台：%s" % meta["platform"])
    lines.append("> 导出时间：%s" % fetched_at)
    keys = ["原文地址"]
    if meta.get("author"):
        keys.append("作者")
    keys += ["所属平台", "导出时间"]
    return lines, keys


# ---------------------------------------------------------------- 正文

def body_slice(page):
    """公众号取 #js_content，其余站点取 <body>，都砍掉尾部推荐区。

    属性引号单双都认（部分 CMS / 转载页用单引号），避免整页回退把公众号名一起抓进正文。
    """
    m = re.search(r'(?is)id\s*=\s*["\']js_content["\']', page)
    if m:
        start = page.rfind("<", 0, m.start())
        e = re.search(r'(?is)id\s*=\s*["\']js_pc_qr_code["\']', page[m.end():])
        end = m.end() + e.start() if e else -1
        if end == -1:
            end = page.find('<script', m.end())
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
    r'|rich_media_content|main-content|detail-content|article-content'
    r'|vp-doc)'          # VitePress/VuePress 文档站正文容器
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


def image_info(path):
    """(宽, 高, 字节)；Pillow 缺失时宽高为 0。"""
    try:
        size = os.path.getsize(path)
    except OSError:
        return 0, 0, 0
    w = h = 0
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.width, im.height
    except Exception:
        pass
    return w, h, size


def save_image(url, media_dir, idx, images_log=None):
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
        if images_log is not None:
            w, h, size = image_info(path)
            images_log.append({"idx": idx, "file": os.path.basename(path), "url": url,
                               "bytes": size, "w": w, "h": h, "note": note})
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


def to_markdown(html, media_dir, promote=False, links_log=None, images_log=None):
    html = SCRIPT_BLOCK.sub("", html)

    # 代码块先抽走：后面的「短行=噪声」规则会把单独一行 `}` 当成残留标点删掉，
    # 抽成占位符再还原，缩进、空行、花括号都原样保留。
    pres = []

    def pre_sub(m):
        attrs, inner = m.group(1), TAG.sub("", m.group(2))
        inner = html_lib.unescape(inner).replace("\r\n", "\n").strip("\n")
        lang = ""
        # Shiki（VitePress）不在 pre/code 上放语言 class，语言在外层容器
        # <div class="language-xxx">——从 pre 往前回溯一小段找它；找不到就留空，
        # 别把 vp-code/tabindex 这类容器属性误当成语言。
        back = html[max(0, m.start() - 300):m.start()]
        lm = re.search(r'(?i)language-([\w+#-]+)"', back) or \
            re.search(r'(?i)language-([\w+#-]+)', inner[:200]) or \
            re.search(r'(?i)language-([\w+#-]+)', attrs)
        if lm:
            lang = lm.group(1).lower()
        pres.append((lang, inner))
        return "\n\x02P%d\x02\n" % (len(pres) - 1)

    html = PRE_BLOCK.sub(pre_sub, html)

    counter = [0]

    def img_sub(m):
        sa = SRC_ATTR.search(m.group(0))
        if not sa:
            return ""
        counter[0] += 1
        name = save_image(sa.group(1).strip("\"'"), media_dir, counter[0], images_log)
        if not name:
            return ""
        # alt 带序号：part-XX.md 里的原文和「本批可用配图」能按编号对上
        return "\n\n![图%02d](media/%s)\n\n" % (counter[0], name)

    html = IMG_TAG.sub(img_sub, html)

    # 锚点保留 href：正文里写成 [文本](url)，同时收进 links 清单（解读层要靠它判断作者依据）。
    # 无 href / 非 http / 文本里带 ] ) 的，退回纯文本，避免生成坏 markdown。
    def a_sub(m):
        attrs, inner = m.group(1), m.group(2)
        text = TAG.sub("", inner).strip()
        hm = HREF_ATTR.search(attrs)
        href = html_lib.unescape(hm.group(1).strip("\"'")).strip() if hm else ""
        if not href or not href.lower().startswith(("http://", "https://")) or not text:
            return text
        if text.startswith("!") or "]" in text or ")" in text:
            if links_log is not None:
                links_log.append({"url": href, "text": text, "order": len(links_log) + 1})
            return text
        if links_log is not None:
            links_log.append({"url": href, "text": text, "order": len(links_log) + 1})
        return "[%s](%s)" % (text, href)

    html = A_TAG.sub(a_sub, html)

    # 文档站/博客的 h1-h6 先转成 markdown 标题再拍平，否则小节层级全丢，
    # 拆出来的卡出处会全部一样。锚点链接（VitePress header-anchor）已被 a_sub
    # 还原成纯文本 #，尾部的残留一起清掉。
    def h_rep(lvl):
        def rep(m):
            inner = re.sub(r"^#+\s*|\s*#+\s*$", "", TAG.sub("", m.group(1)).strip())
            if not inner:
                return ""
            return "\n\n%s %s\n\n" % ("#" * lvl, inner)
        return rep

    for lvl in range(1, 7):
        html = re.sub(r"(?is)<h%d\b[^>]*>(.*?)</h%d>" % (lvl, lvl), h_rep(lvl), html)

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
        if LINK_ONLY_MD.match(ln):
            continue                     # 目录/导航项：一行只有链接
        if is_noise(ln):
            continue
        lines.append(ln)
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
    if links_log is not None:
        # 被整行丢弃的导航/目录链接不进清单，否则 fetch.json.links 会被目录项污染
        links_log[:] = [l for l in links_log
                        if l.get("url") in md or (l.get("text") and l["text"] in md)]
    return md, counter[0], cands


def detect_promo(md):
    """正文级推广信号：返回 [{pattern, line}]（只标记，不删）。"""
    hits = []
    for ln in md.split("\n"):
        s = ln.strip()
        if not s or s.startswith("!["):
            continue
        for name, rx in PROMO_PATTERNS:
            if re.search(rx, s):
                hits.append({"pattern": name, "line": s[:80]})
                break
    return hits


def body_chars(md):
    """正文有效字数：去掉标题、图片行、代码围栏与元信息行。"""
    n = 0
    for ln in md.split("\n"):
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith("![") or s.startswith(">"):
            continue
        if s.startswith("```"):
            continue
        n += len(re.sub(r"\s+", "", s))
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", help="文件名，默认用文章标题")
    ap.add_argument("--promote-candidates", action="store_true",
                    help="把「独立成段的短句」当小标题转成 ##（默认只报告候选，不改写）")
    args = ap.parse_args()

    try:
        page, enc = fetch(args.url)
    except Exception as e:
        print("抓取失败：%s" % e, file=sys.stderr)
        raise SystemExit(2)

    title = pick_title(page)
    meta = pick_meta(page, args.url)
    body = body_slice(page)
    media_dir = os.path.join(args.out, "media")
    os.makedirs(media_dir, exist_ok=True)
    links_log, images_log = [], []
    md, n_img, cands = to_markdown(body, media_dir, promote=args.promote_candidates,
                                   links_log=links_log, images_log=images_log)

    # 失败判定：错误页特征 + 正文过短；或既没正文也没配图
    plain_page = re.sub(r"\s+", "", TAG.sub("", page))
    n_chars = body_chars(md)
    hit = [m for m in ERROR_MARKERS if m in plain_page]
    if hit and n_chars < 500:
        print("抓取失败：页面命中错误页特征（%s），正文仅 %d 字" % ("、".join(hit), n_chars),
              file=sys.stderr)
        raise SystemExit(2)
    if n_chars < 200 and n_img == 0:
        print("抓取失败：正文仅 %d 字且没有配图，疑似验证页或空正文" % n_chars, file=sys.stderr)
        raise SystemExit(2)

    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    header, meta_keys = header_lines(meta, fetched_at)

    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", args.name or title).strip("._")[:60] or "网页文章"
    path = os.path.join(args.out, safe + ".md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# %s\n\n%s\n\n%s" % (title, "\n".join(header), md))

    promo = detect_promo(md)
    n_head = sum(1 for ln in md.split("\n") if ln.startswith("## "))
    fetch_info = {
        "url": args.url,
        "title": title,
        "author": meta["author"],
        "account": meta["account"],
        "platform": meta["platform"],
        "original": meta["original"],
        "publish_time": meta["publish_time"],
        "fetched_at": fetched_at,
        "content_sha1": hashlib.sha1(md.encode("utf-8")).hexdigest(),
        "chars": n_chars,
        "headings": n_head,
        "candidates": cands,
        "images": images_log,
        "links": links_log,
        "promo_signals": promo[:50],
        "meta_keys_written": meta_keys,
    }
    json.dump(fetch_info, open(os.path.join(args.out, "fetch.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    print("md: %s" % path)
    print("title: %s" % title)
    print("meta: %s" % ",".join(meta_keys))
    if not meta["author"] or not meta["publish_time"]:
        missing = [k for k, v in (("作者", meta["author"]), ("发布时间", meta["publish_time"])) if not v]
        print("meta_missing: %s（解读稿写「未获取」，不要编造）" % ",".join(missing))
    print("publish_time: %s" % (meta["publish_time"] or "未获取"))
    print("original: %s" % meta["original"])
    print("images: %d" % n_img)
    print("links: %d" % len(links_log))
    print("promo_signals: %d" % len(promo))
    for p in promo[:5]:
        print("  推广信号[%s]：%s" % (p["pattern"], p["line"]))
    print("headings: %d" % n_head)
    print("candidates: %d" % len(cands))
    for c in cands[:8]:
        print("  候选标题：%s" % c)
    if n_head == 0 and not cands:
        print("提示：正文没有可识别的小标题，拆点前先在 md 里手工补 ##，否则所有卡出处都一样")
    elif n_head == 0:
        print("提示：确认上面的候选确实是标题后，加 --promote-candidates 重抓，或手工补 ##")
    print("chars: %d" % n_chars)


if __name__ == "__main__":
    main()
