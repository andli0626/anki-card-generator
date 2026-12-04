#!/usr/bin/env python3
"""从 cards.json 生成「卡片总表」：HTML（可搜索/筛选/翻面）+ Markdown。

用法：
  python3 build_preview.py --cards cards.json --out 卡片总表
    → 卡片总表.html + 卡片总表.md

分组依据：卡片自带 "group" 字段；没有则取第一个标签。
图片：与 build_apkg.py 用同一套改名规则，并把图片拷贝到 HTML 同级目录，
      这样预览里也能看到图，且文件名与 apkg 内一致，便于核对。
"""

import argparse
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media_util  # noqa: E402

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f5f7fa;font-family:"PingFang SC","Microsoft YaHei",sans-serif;color:#1b2a41}
header{position:sticky;top:0;z-index:9;background:#fff;border-bottom:1px solid #e3e9f2;padding:16px 24px}
h1{margin:0 0 10px;font-size:20px}
.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
input{flex:1;min-width:220px;padding:9px 12px;border:1px solid #d6dfec;border-radius:8px;font-size:14px}
.chip{padding:5px 12px;border:1px solid #d6dfec;border-radius:16px;background:#fff;font-size:13px;cursor:pointer;color:#5b6b82}
.chip.on{background:#1f4e8c;color:#fff;border-color:#1f4e8c}
main{max-width:960px;margin:0 auto;padding:20px 24px 60px}
.card{background:#fff;border:1px solid #e3e9f2;border-radius:12px;padding:16px 18px;margin-bottom:14px}
.q{font-size:17px;font-weight:600;display:flex;gap:8px}
.idx{color:#9aa8bb;font-weight:400;min-width:28px}
.tag{display:inline-block;font-size:12px;color:#5b6b82;background:#eef3fa;border-radius:4px;padding:1px 6px;margin-left:6px;vertical-align:2px}
.a{display:none;margin-top:10px;padding-top:10px;border-top:1px dashed #dbe4f0;font-size:15px;line-height:1.8}
.a b{color:#1f4e8c}
.a img,.q img{max-width:100%;height:auto;display:block;margin:8px 0;border-radius:8px}
.a .src{display:block;margin-top:8px;color:#8a97a8;font-size:12px}
.card.open .a{display:block}
.toggle{margin-top:8px;font-size:13px;color:#1f4e8c;cursor:pointer;user-select:none}
"""

HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>__TITLE__</title><style>__CSS__</style></head><body>
<header><h1>__TITLE__<span class="tag" id="cnt"></span></h1>
<div class="bar"><input id="kw" placeholder="搜索问题或答案关键词…"><span class="chip on" data-g="">全部</span>__CHIPS__</div></header>
<main id="list"></main>
<script>
const DATA=__DATA__;
let g="",kw="";
const list=document.getElementById("list");
function esc(s){return s;}
function render(){
  const f=DATA.filter(d=>(!g||d.g===g)&&(!kw||(d.q+d.a+d.s).toLowerCase().includes(kw.toLowerCase())));
  document.getElementById("cnt").textContent=f.length+" / "+DATA.length+" 张";
  list.innerHTML=f.map((d,i)=>`<div class="card"><div class="q"><span class="idx">${i+1}</span><span>${d.q}<span class="tag">${d.g}</span></span></div>
   <div class="toggle">显示答案 ▾</div><div class="a">${d.a}<span class="src">分类：${d.c}　生成：${d.t}　来源：${d.s}</span></div></div>`).join("")
   ||'<div class="card">没有匹配的卡片</div>';
  list.querySelectorAll(".card").forEach(c=>{
    c.querySelector(".toggle").onclick=()=>{c.classList.toggle("open");
      c.querySelector(".toggle").textContent=c.classList.contains("open")?"收起 ▴":"显示答案 ▾";};
  });
}
document.getElementById("kw").oninput=e=>{kw=e.target.value;render()};
document.querySelectorAll(".chip").forEach(ch=>ch.onclick=()=>{
  document.querySelectorAll(".chip").forEach(x=>x.classList.remove("on"));
  ch.classList.add("on"); g=ch.dataset.g; render();
});
render();
</script></body></html>"""


def plain(h):
    h = media_util.MD_IMG.sub("[图]", h)
    h = media_util.IMG_TAG.sub("[图]", h)
    return re.sub(r"<[^>]+>", "", h.replace("<br>", "\n"))


STYLE_HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>__TITLE__ · 样式预览（__KEY__）</title><style>
body{margin:0;background:#eef1f6;font-family:"PingFang SC",sans-serif}
.wrap{max-width:720px;margin:20px auto;padding:0 16px}
h1{font-size:16px;color:#5b6b82;font-weight:500;margin:12px 0 16px}
.cardbox{border-radius:10px;overflow:hidden;margin-bottom:16px;box-shadow:0 2px 8px rgba(15,23,42,.08)}
.__CSS__
</style></head><body><div class="wrap"><h1>__TITLE__ · __KEY__ 样式预览（前 12 张）</h1>__BODY__</div></body></html>"""


def write_style_preview(base, cfg, cards, mapping, keys):
    import datetime as _dt
    gen_at = cfg.get("generated_at") or _dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    def meta_html(c):
        return ('<div class="meta"><span class="cat">分类：%s</span>'
                '<span class="date">生成：%s</span><span class="src">来源：%s</span></div>'
                % (c.get("category", ""), gen_at, c.get("source", "")))

    skill_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    outs = []
    for key in keys:
        css_path = os.path.join(skill_dir, "styles", key, "style.css")
        if not os.path.exists(css_path):
            continue
        css = open(css_path, encoding="utf-8").read()
        body = []
        for c in cards[:12]:
            front = media_util.rewrite(c.get("front") or c.get("text", "").replace("{{c1::", "[").replace("}}", "]"), mapping)
            back = media_util.rewrite(c.get("back") or c.get("extra", ""), mapping)
            body.append('<div class="cardbox"><div class="card">' + front +
                        '<hr id="answer">' + back + meta_html(c) + "</div></div>")
        title = cfg.get("title") or cfg["deck"]
        doc = (STYLE_HTML.replace("__TITLE__", title).replace("__KEY__", key)
               .replace("__CSS__", css).replace("__BODY__", "".join(body)))
        path = "%s-style-%s.html" % (base, key)
        with open(path, "w", encoding="utf-8") as f:
            f.write(doc)
        outs.append(path)
    return outs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", required=True)
    ap.add_argument("--out", default=None, help="输出基名（不带扩展），默认卡片总表")
    ap.add_argument("--no-media", action="store_true", help="不拷贝图片，仅保留原始引用")
    ap.add_argument("--style", default=None,
                    help="额外出样式预览：单值 classic/paper/cornell/code/dark，或 all（逗号分隔）")
    args = ap.parse_args()

    cards_path = os.path.abspath(args.cards)
    base_dir = os.path.dirname(cards_path)
    cfg = json.load(open(cards_path, encoding="utf-8"))
    title = cfg.get("title") or f"{cfg['deck']} · 卡片总表"
    cards = cfg["cards"]

    mapping, sources, missing = ({}, {}, [])
    if not args.no_media:
        imgs = [c.get("image") for c in cards if c.get("image")]
        mapping, sources, missing = media_util.collect(cards, base_dir, list(cfg.get("media") or []) + imgs)

    base = args.out or os.path.join(base_dir, "卡片总表")
    out_dir = os.path.dirname(os.path.abspath(base))
    if sources:
        os.makedirs(out_dir, exist_ok=True)
        for name, src in sources.items():
            shutil.copy2(src, os.path.join(out_dir, name))

    gen_at = cfg.get("generated_at") or __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M")
    rows, groups = [], []
    for c in cards:
        g = c.get("group") or (c.get("tags") or [c.get("category") or "未分组"])[0]
        if g not in groups:
            groups.append(g)
        q_html = c["front"]
        if c.get("image"):
            q_html += ('<div class="figure"><img src="%s" alt="%s">'
                       '<span class="hint">%s</span></div>') % (
                           c["image"], c.get("image_caption", ""), c.get("image_caption", ""))
        rows.append({"g": g,
                     "q": media_util.rewrite(q_html, mapping),
                     "a": media_util.rewrite(c["back"], mapping),
                     "c": c.get("category", ""), "t": gen_at,
                     "s": c.get("source", "")})

    html_doc = (HTML.replace("__TITLE__", title)
                .replace("__CSS__", CSS)
                .replace("__CHIPS__", "".join(
                    f'<span class="chip" data-g="{g}">{g}</span>' for g in groups))
                .replace("__DATA__", json.dumps(rows, ensure_ascii=False)))
    with open(base + ".html", "w", encoding="utf-8") as f:
        f.write(html_doc)

    md = [f"# {title}", "", f"> 共 **{len(cards)}** 张，牌组 `{cfg['deck']}`。", ""]
    for g in groups:
        items = [c for c in cards if (c.get("group") or (c.get("tags") or [c.get("category") or "未分组"])[0]) == g]
        md += [f"## {g}（{len(items)} 张）", ""]
        for i, c in enumerate(items, 1):
            md += [f"**{i}. {c['front']}**", "", plain(c["back"]).replace("\n", "  \n"), ""]
            md += [f"*分类：{c.get('category','')}　｜　生成：{gen_at}　｜　出处：{c.get('source','')}*", ""]
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    style_files = []
    if args.style:
        keys = (["classic", "paper", "cornell", "code", "dark"]
                if args.style.strip() == "all" else
                [k.strip() for k in args.style.split(",") if k.strip()])
        style_files = write_style_preview(base, cfg, cards, mapping, keys)

    print(json.dumps({"html": base + ".html", "md": base + ".md",
                      "cards": len(cards), "groups": groups,
                      "media": len(sources), "missing_media": missing,
                      "style_previews": style_files}, ensure_ascii=False))


if __name__ == "__main__":
    main()
