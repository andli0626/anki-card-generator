#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""UI 组件文档抽取：把组件文档站（VitePress + 在线示例）抽成「可出卡的 md + 结构化组件表 + 示例截图」。

适用场景：
  - form-create / Ant Design Vue / Element Plus / Vant 这类「一个组件一页、页内有 Props/Events/Methods 表 + 在线示例」的文档站；
  - 示例是客户端渲染（静态 HTML 里没有），必须用 Playwright 打开页面才能截到真实效果图。

用法：
  # 1) 准备清单（制表符分隔：序号 短名 路径 标题）
  #    01	install	/v3/ant-design-vue/	安装
  python3 ui_component_docs.py extract --list list.tsv \
      --base https://form-create.com --out <专题目录> [--only 10,15] [--no-shots]

产物：
  <out>/source/NN-slug.md          正文（标题/段落/表格/代码/示例图占位）
  <out>/source/media/NN-demo-KK.png 示例截图（真实渲染）
  <out>/ui-map.json                结构化：每页的 props/events/methods 表 + 示例清单 + 截图路径
  <out>/ui-report.md               人读清单：组件、表数量、示例数、截图数、缺图项

设计取舍：
  - 只认「文档正文容器」内的内容（默认 .vp-doc），导航/侧栏/页脚不进来；
  - 表格按表头识别 Props / Events / Methods / Slots，识别不了的保留为普通表；
  - 示例标题取「示例块之前最近的一个 h2/h3」，没有就用「示例 K」；
  - 截图只截示例渲染区（默认 .rule-demo-render），不截代码与操作按钮；
  - 任何一页失败不阻断整批，失败项写进 report，退出码 2。
"""
import argparse
import json
import os
import re
import sys


def read_list(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            nn, slug, href = parts[0].strip(), parts[1].strip(), parts[2].strip()
            title = parts[3].strip() if len(parts) > 3 else slug
            rows.append({"nn": nn, "slug": slug, "href": href, "title": title})
    return rows


WALK_JS = r"""
(sel) => {
  const root = document.querySelector(sel) || document.querySelector('.vp-doc') || document.querySelector('main');
  if (!root) return {error: 'no content root'};
  const clean = (s) => (s || '').replace(/\u200b/g, '').replace(/[ \t]+/g, ' ').replace(/\n{3,}/g, '\n\n').trim();
  const inline = (el) => {
    // 保留行内 code 的反引号，其余取纯文本
    let out = '';
    el.childNodes.forEach(n => {
      if (n.nodeType === 3) out += n.textContent;
      else if (n.nodeType === 1) {
        const tag = n.tagName.toLowerCase();
        if (tag === 'code') out += '`' + (n.textContent || '').trim() + '`';
        else if (tag === 'a') out += (n.textContent || '').trim();
        else if (tag === 'br') out += '\n';
        else out += inline(n);
      }
    });
    return out;
  };
  const blocks = [];
  let lastHeading = '';
  const pushHeading = (el) => {
    const level = parseInt(el.tagName.substring(1), 10);
    const text = clean(inline(el));
    if (!text) return;
    lastHeading = text;
    blocks.push({kind: 'heading', level: level, text: text});
  };
  const pushTable = (el) => {
    const rows = [...el.querySelectorAll('tr')].map(tr =>
      [...tr.querySelectorAll('th,td')].map(td => clean(inline(td)))
    ).filter(r => r.length);
    if (rows.length) blocks.push({kind: 'table', rows: rows});
  };
  const pushDemo = (el) => {
    const pre = el.querySelector('pre');
    const descEl = el.querySelector('.demo-title-desc');
    blocks.push({
      kind: 'demo',
      heading: lastHeading,
      code: pre ? pre.innerText.replace(/\u200b/g, '') : '',
      desc: descEl ? clean(descEl.innerText) : ''
    });
  };
  const walk = (parent, depth) => {
    [...parent.children].forEach(el => {
      const tag = el.tagName.toLowerCase();
      const cls = (el.className || '').toString();
      if (tag === 'h1' || tag === 'h2' || tag === 'h3' || tag === 'h4') return pushHeading(el);
      if (tag === 'table') return pushTable(el);
      if (el.classList && el.classList.contains('vitepress-demo')) return pushDemo(el);
      if (tag === 'p') {
        const t = clean(inline(el));
        if (t) blocks.push({kind: 'p', text: t});
        return;
      }
      if (tag === 'pre') {
        const t = clean(el.innerText);
        if (t) blocks.push({kind: 'code', text: t});
        return;
      }
      if (tag === 'ul' || tag === 'ol') {
        const items = [...el.querySelectorAll(':scope > li')].map(li => clean(inline(li))).filter(Boolean);
        if (items.length) blocks.push({kind: 'list', ordered: tag === 'ol', items: items});
        return;
      }
      if (tag === 'blockquote') {
        const t = clean(el.innerText);
        if (t) blocks.push({kind: 'quote', text: t});
        return;
      }
      // 包一层的容器：只在还没遇到正文块时下钻，避免重复采集
      if (depth < 2 && /^(div|section|article)$/.test(tag) && !el.querySelector('table, .vitepress-demo, h2, h3')) {
        return walk(el, depth + 1);
      }
      if (el.querySelector(':scope > h2, :scope > h3, :scope > table, :scope > .vitepress-demo')) {
        return walk(el, depth + 1);
      }
      const t = clean(el.innerText);
      if (t && t.length < 2000 && !el.querySelector('table, pre, .vitepress-demo')) {
        blocks.push({kind: 'p', text: t});
      }
    });
  };
  walk(root, 0);
  const titleEl = document.querySelector('.vp-doc h1') || document.querySelector('h1');
  return {title: titleEl ? clean(titleEl.innerText) : document.title, blocks: blocks};
}
"""


def table_kind(rows):
    head = " ".join(rows[0])
    if re.search(r"事件|Event", head, re.I):
        return "events"
    if re.search(r"方法|Method", head, re.I):
        return "methods"
    if re.search(r"插槽|Slot", head, re.I):
        return "slots"
    if re.search(r"参数|属性|Props|Property|字段|名称", head, re.I):
        return "props"
    return "table"


def md_table(rows):
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "|".join(["---"] * width) + "|"]
    for r in rows[1:]:
        out.append("| " + " | ".join(x.replace("|", "\\|") for x in r) + " |")
    return "\n".join(out)


def render_md(page, demos_meta):
    lines = []
    title = page.get("title") or page["title_fallback"]
    lines.append("# %s" % title)
    lines.append("")
    demo_k = 0
    blocks = page["blocks"]
    for idx, b in enumerate(blocks):
        k = b["kind"]
        if k == "heading":
            if b["level"] <= 1:
                continue
            # 示例块自带同名标题时，不再重复写一层标题
            nxt = next((x for x in blocks[idx + 1:] if x["kind"] != "heading"), None)
            if nxt is not None and nxt["kind"] == "demo" and (nxt.get("heading") or "").strip() == b["text"].strip():
                continue
            lines.append("%s %s" % ("#" * min(b["level"], 4), b["text"]))
            lines.append("")
        elif k == "p":
            # 代码块前的语言标签（js/ts/vue…）会单独成段，丢掉
            if b["text"].strip().lower() not in {"js", "ts", "jsx", "tsx", "vue", "html", "css", "bash", "shell", "json"}:
                lines.append(b["text"])
                lines.append("")
        elif k == "list":
            for i, it in enumerate(b["items"], 1):
                lines.append(("%d. " % i if b["ordered"] else "- ") + it)
            lines.append("")
        elif k == "quote":
            lines.append("> " + b["text"].replace("\n", "\n> "))
            lines.append("")
        elif k == "code":
            lines.append("```js")
            lines.append(b["text"])
            lines.append("```")
            lines.append("")
        elif k == "table":
            lines.append(md_table(b["rows"]))
            lines.append("")
        elif k == "demo":
            demo_k += 1
            meta = demos_meta[demo_k - 1] if demo_k - 1 < len(demos_meta) else {}
            cap = meta.get("heading") or b.get("heading") or ("示例 %d" % demo_k)
            lines.append("### 示例 %02d：%s" % (demo_k, cap))
            lines.append("")
            if meta.get("desc"):
                lines.append(meta["desc"])
                lines.append("")
            if meta.get("image"):
                lines.append("![%s](%s)" % (cap, meta["image"]))
                lines.append("")
            if b.get("code"):
                lines.append("```js")
                lines.append(b["code"].strip())
                lines.append("```")
                lines.append("")
    return "\n".join(lines).strip() + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["extract"])
    ap.add_argument("--list", required=True, help="TSV：序号 短名 路径 标题")
    ap.add_argument("--base", default="", help="站点根，如 https://form-create.com")
    ap.add_argument("--out", required=True)
    ap.add_argument("--content-selector", default=".vp-doc")
    ap.add_argument("--shot-selector", default=".rule-demo-render")
    ap.add_argument("--viewport-width", type=int, default=780)
    ap.add_argument("--scale", type=int, default=2)
    ap.add_argument("--only", default="", help="只处理这些序号，逗号分隔")
    ap.add_argument("--no-shots", action="store_true")
    ap.add_argument("--wait", type=int, default=1200, help="页面渲染等待毫秒")
    args = ap.parse_args()

    from playwright.sync_api import sync_playwright

    rows = read_list(args.list)
    if args.only:
        keep = {x.strip() for x in args.only.split(",") if x.strip()}
        rows = [r for r in rows if r["nn"] in keep]

    src = os.path.join(args.out, "source")
    media = os.path.join(src, "media")
    os.makedirs(media, exist_ok=True)

    ui_map = {"pages": [], "generated_by": "ui_component_docs.py"}
    report = []
    failed = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": args.viewport_width, "height": 900},
                                  device_scale_factor=args.scale)
        page = ctx.new_page()
        for r in rows:
            url = r["href"] if r["href"].startswith("http") else args.base.rstrip("/") + r["href"]
            item = {"nn": r["nn"], "slug": r["slug"], "url": url, "title_fallback": r["title"]}
            try:
                page.goto(url, wait_until="networkidle", timeout=60000)
                try:
                    page.wait_for_selector(args.shot_selector, timeout=15000)
                except Exception:
                    pass
                page.wait_for_timeout(args.wait)
                data = page.evaluate(WALK_JS, args.content_selector)
                if data.get("error"):
                    raise RuntimeError(data["error"])
                data.update(item)

                # 示例截图：按 DOM 顺序与 demo 块一一对应
                demos = [b for b in data["blocks"] if b["kind"] == "demo"]
                demos_meta = []
                if not args.no_shots:
                    loc = page.locator(args.shot_selector)
                    n = loc.count()
                    if n < len(demos):
                        failed.append("%s: 示例块 %d 个但只找到 %d 个渲染区" % (r["nn"], len(demos), n))
                    for i in range(min(n, len(demos))):
                        el = loc.nth(i)
                        try:
                            el.scroll_into_view_if_needed(timeout=5000)
                            page.wait_for_timeout(120)
                            name = "%s-demo-%02d.png" % (r["nn"], i + 1)
                            el.screenshot(path=os.path.join(media, name))
                            demos_meta.append({"index": i + 1,
                                               "heading": demos[i].get("heading") or ("示例 %d" % (i + 1)),
                                               "image": "media/" + name})
                        except Exception as e:
                            demos_meta.append({"index": i + 1, "heading": demos[i].get("heading") or "",
                                               "image": "", "error": str(e)[:160]})
                for i, d in enumerate(demos):
                    if i >= len(demos_meta):
                        demos_meta.append({"index": i + 1, "heading": d.get("heading") or ("示例 %d" % (i + 1)), "image": ""})
                    demos_meta[i].setdefault("code", (d.get("code") or "")[:4000])

                data["demos"] = demos_meta

                # 结构化表格
                tables = {"props": [], "events": [], "methods": [], "slots": [], "table": []}
                for b in data["blocks"]:
                    if b["kind"] == "table":
                        kind = table_kind(b["rows"])
                        tables[kind].append({"rows": b["rows"]})
                data["tables"] = {k: v for k, v in tables.items() if v}

                md = render_md(data, demos_meta)
                md_path = os.path.join(src, "%s-%s.md" % (r["nn"], r["slug"]))
                with open(md_path, "w", encoding="utf-8") as f:
                    f.write(md)

                data.pop("blocks", None)
                data["md"] = os.path.relpath(md_path, args.out)
                ui_map["pages"].append(data)
                report.append((r["nn"], r["title"], len(tables.get("props", [])), len(demos),
                               sum(1 for d in demos_meta if d.get("image"))))
                print("OK %s %s props表=%d 示例=%d 截图=%d" %
                      (r["nn"], r["title"], len(tables.get("props", [])), len(demos),
                       sum(1 for d in demos_meta if d.get("image"))))
            except Exception as e:
                failed.append("%s %s: %s" % (r["nn"], r["title"], str(e)[:200]))
                print("FAIL %s %s: %s" % (r["nn"], r["title"], str(e)[:200]))
        ctx.close()
        browser.close()

    with open(os.path.join(args.out, "ui-map.json"), "w", encoding="utf-8") as f:
        json.dump(ui_map, f, ensure_ascii=False, indent=1)

    lines = ["# UI 组件文档抽取报告", "",
             "| 序号 | 页面 | Props 表 | 示例 | 截图 |", "|---|---|---|---|---|"]
    for nn, title, np_, nd, ns in report:
        lines.append("| %s | %s | %d | %d | %d |" % (nn, title, np_, nd, ns))
    if failed:
        lines += ["", "## 失败", ""] + ["- " + x for x in failed]
    with open(os.path.join(args.out, "ui-report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print("\n页面 %d，失败 %d。产物：%s" % (len(report), len(failed), args.out))
    if failed:
        sys.exit(2)


if __name__ == "__main__":
    main()
