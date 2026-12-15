#!/usr/bin/env python3
"""文档站批量抓取：解析左侧菜单（sidebar），逐页抓成 md，交给轨道 A 摄取。

为什么需要它：
- 技术文档站（VitePress / VuePress / Docusaurus 等）一个专题就是十几页，
  每页单独 fetch_web.py 太啰嗦；本脚本从入口页 HTML 里解析出侧边栏链接清单，
  按菜单顺序逐页抓取，页序即菜单序，文件名带两位序号保证 ingest 按序切块；
- 文档站每页正文容器是固定的（VitePress 为 `.vp-doc`），复用 fetch_web 的
  正文抽取 + 代码块保真 + 图片落盘，抓出来直接是「md + media/」结构；
- 每页写元信息头（原文地址 / 所属平台 / 导出时间），manifest 记录菜单结构，
  解读层可以按「页面」对齐专题，出卡片出处精确到页。

用法：
  # 抓整站一个板块（默认按入口页侧边栏里同前缀的链接）
  python3 scripts/fetch_docsite.py --url "https://form-create.com/v3/ant-design-vue/" \
      --out ./00-源料/form-create-docs --name "form-create"

  # 只抓前 N 页（先小样验证再全量）
  python3 scripts/fetch_docsite.py --url ... --out ... --limit 2

产出：
  OUT/NN-<slug>.md       每页一个 md（NN 为菜单序号），文件头元信息
  OUT/media/…            页内图片（fetch_web 同款规则）
  OUT/docsite.json       清单：菜单结构、每页 url/标题/字数/图片数/抓取状态

退出码：
  0 正常；2 入口页抓取失败或菜单解析不出链接
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_web  # noqa: E402  复用抓取/正文抽取/图片落盘


def parse_sidebar(page, base_url, prefix):
    """从入口页 HTML 解析侧边栏链接（按出现顺序），返回 [(href, text)]。

    只保留同前缀的站内链接（如 /v3/ant-design-vue/…），按 href 去重（菜单里
    当前页会以不同锚文本重复出现），去掉锚点。
    """
    from urllib.parse import urljoin, urlsplit
    root = urlsplit(base_url).path          # 如 /v3/ant-design-vue/
    seen, out = set(), []
    for m in fetch_web.A_TAG.finditer(page):
        attrs, inner = m.group(1), m.group(2)
        text = re.sub(r"[\u200b\u200c\u200d\ufeff\u00a0]", "",
                      re.sub(r"\s+", " ", fetch_web.TAG.sub("", inner))).strip()
        if not text or len(text) > 60:
            continue
        hm = fetch_web.HREF_ATTR.search(attrs)
        if not hm:
            continue
        href = fetch_web.html_lib.unescape(hm.group(1).strip("\"'")).split("#")[0]
        if not href or not href.startswith("/"):
            continue
        # 同板块前缀：默认当前路径前缀，或显式传入
        want = prefix or root
        if not href.startswith(want):
            continue
        if href in seen:
            continue
        seen.add(href)
        out.append((href, text, urljoin(base_url, href)))
    return out


def slugify(text, idx, href):
    """菜单项 → 文件名 slug：中文保留、去符号，序号前缀保证 ingest 排序。"""
    from urllib.parse import urlparse
    base = os.path.basename(urlparse(href).path).rstrip("/")
    s = base or re.sub(r"[^\w\u4e00-\u9fff]+", "-", text).strip("-").lower()
    s = re.sub(r"[\\/:*?\"<>|\x00-\x1f\s]", "_", s)[:50] or "page"
    return "%02d-%s" % (idx, s)


def fetch_page(url, media_dir, images_log):
    """抓单页正文并转 md（复用 fetch_web 管线），返回 (md, title, meta)。"""
    page, enc = fetch_web.fetch(url)
    title = fetch_web.pick_title(page)
    meta = fetch_web.pick_meta(page, url)
    body = fetch_web.body_slice(page)
    counter = [0]

    def img_sub(m):
        sa = fetch_web.SRC_ATTR.search(m.group(0))
        if not sa:
            return ""
        counter[0] += 1
        name = fetch_web.save_image(sa.group(1).strip("\"'"), media_dir,
                                    counter[0], images_log)
        if not name:
            return ""
        return "\n\n![图%02d](media/%s)\n\n" % (counter[0], name)

    html = fetch_web.IMG_TAG.sub(img_sub, body)
    md, _, _ = fetch_web.to_markdown(html, media_dir)
    # 标题先清干净再丢重复 h1，否则零宽字符残留会让去重失效
    title = re.split(r"\s+[|｜-]\s+", title)[0].strip()
    title = re.sub(r"[\u200b\u200c\u200d\ufeff\u00a0]", "", title).strip() or title
    # 正文里的 h1 与文件头标题重复，丢掉避免 ingest 出现两个同级标题
    md = "\n".join(ln for ln in md.split("\n") if ln.strip() != "# %s" % title)
    return md, title, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="板块入口页（其侧边栏即菜单）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", help="站点短名（默认取 host）")
    ap.add_argument("--prefix", help="只保留该路径前缀的菜单链接（默认入口页路径）")
    ap.add_argument("--limit", type=int, help="只抓前 N 页（小样验证）")
    args = ap.parse_args()

    try:
        page, _ = fetch_web.fetch(args.url)
    except Exception as e:
        print("入口页抓取失败：%s" % e, file=sys.stderr)
        raise SystemExit(2)

    menu = parse_sidebar(page, args.url, args.prefix)
    if len(menu) < 1:
        print("菜单解析失败：入口页侧边栏没有解析出同前缀链接，可用 --prefix 放宽",
              file=sys.stderr)
        raise SystemExit(2)
    if args.limit:
        menu = menu[: args.limit]

    os.makedirs(args.out, exist_ok=True)
    media_dir = os.path.join(args.out, "media")
    os.makedirs(media_dir, exist_ok=True)

    site = args.name or fetch_web.urllib.parse.urlsplit(args.url).netloc
    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    manifest = {"site": site, "entry": args.url, "fetched_at": fetched_at,
                "menu_total": len(fetch_web and parse_sidebar(page, args.url, args.prefix)),
                "fetched": []}

    print("菜单解析：%d 页（本次抓 %d 页）" % (manifest["menu_total"], len(menu)))
    for idx, (href, text, abs_url) in enumerate(menu, 1):
        images_log = []
        try:
            md, title, meta = fetch_page(abs_url, media_dir, images_log)
        except Exception as e:
            print("  [%02d] 失败 %s: %s" % (idx, abs_url, e), file=sys.stderr)
            manifest["fetched"].append({"idx": idx, "menu": text, "url": abs_url,
                                        "ok": False, "error": str(e)})
            continue
        n_chars = fetch_web.body_chars(md)
        if n_chars < 80:
            print("  [%02d] 正文仅 %d 字，疑似抓空，跳过（请人工检查）%s"
                  % (idx, n_chars, abs_url), file=sys.stderr)
            manifest["fetched"].append({"idx": idx, "menu": text, "url": abs_url,
                                        "ok": False, "error": "too-short:%d" % n_chars})
            continue
        header = ["# %s" % title,
                  "",
                  "> 原文地址：%s" % abs_url,
                  "> 所属平台：文档站·%s" % site,
                  "> 导出时间：%s" % fetched_at,
                  ""]
        path = os.path.join(args.out, slugify(text, idx, href) + ".md")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(header) + "\n" + md)
        manifest["fetched"].append({"idx": idx, "menu": text, "title": title,
                                    "url": abs_url, "file": os.path.basename(path),
                                    "ok": True, "chars": n_chars,
                                    "images": len(images_log)})
        print("  [%02d] %s（%d 字，%d 图）→ %s"
              % (idx, title, n_chars, len(images_log), os.path.basename(path)))

    json.dump(manifest, open(os.path.join(args.out, "docsite.json"), "w",
                             encoding="utf-8"), ensure_ascii=False, indent=2)
    ok = [f for f in manifest["fetched"] if f.get("ok")]
    print("完成：%d/%d 页成功 → %s" % (len(ok), len(menu), args.out))
    if not ok:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
