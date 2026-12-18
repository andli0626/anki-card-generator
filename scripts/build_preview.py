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
from pathlib import Path
import html
import card_render
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media_util  # noqa: E402
import card_format  # noqa: E402

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f5f7fa;font-family:"PingFang SC","Microsoft YaHei",sans-serif;color:#1b2a41}
header{position:sticky;top:0;z-index:9;background:#fff;border-bottom:1px solid #e3e9f2;padding:16px 24px}
h1{margin:0 0 10px;font-size:20px}
.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
input{flex:1;min-width:220px;padding:9px 12px;border:1px solid #d6dfec;border-radius:8px;font-size:14px}
.chip{padding:5px 12px;border:1px solid #d6dfec;border-radius:16px;background:#fff;font-size:13px;cursor:pointer;color:#5b6b82}
.chip.on{background:#1f4e8c;color:#fff;border-color:#1f4e8c}
main{max-width:800px;margin:0 auto;padding:12px 0 60px}
h1,.dk,.chip{overflow-wrap:anywhere} #cnt,.dk{font-size:13px;font-weight:400;color:#4b5c70;padding:0 10px}
header{padding:12px 16px}input{min-width:120px}.dk{margin:10px 0}
article{margin-bottom:16px;background:white;border:1px solid #d8e1ea}
.toggle{display:block;width:100%;padding:12px;background:#ecf2fa;color:#154575;font-size:15px;border:0;cursor:pointer}
"""

HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>__TITLE__</title><style>__CSS__</style></head><body>
<header><h1>__TITLE__<span class="tag" id="cnt"></span></h1>
<div class="bar"><input id="kw" placeholder="搜索问题或答案关键词…"><span class="chip on" data-g="">全部</span>__CHIPS__</div></header>
<main id="list"></main>
<script>
const DATA=__DATA__;
let g="",kw="";
const list=document.getElementById("list");
function render(){
  const rows=DATA.filter(d=>(!g||d.g===g)&&(!kw||(d.q+d.a).toLowerCase().includes(kw.toLowerCase())));
  document.getElementById("cnt").textContent=rows.length+" / "+DATA.length+" 张";
  list.textContent=rows.length?"":"没有匹配的卡片";
  rows.forEach(d=>{
    const row=document.createElement("article");
    if(d.dk){const label=document.createElement("div");label.className="dk";label.textContent=d.dk;row.append(label)}
    const face=document.createElement("div"),button=document.createElement("button");
    face.className="card"; button.className="toggle";row.append(face,button);list.append(row);
    function flip(open){
      face.innerHTML=open?d.a:d.q;
      button.textContent=open?"收起答案":"显示答案";
      button.setAttribute("aria-expanded",String(open));button.onclick=()=>flip(!open);
      if(window.__ankiImgZoom)window.__ankiImgZoom(face);
    }
    flip(false);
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


def md_body(h):
    """归档 md 用：把 <ul><li> 还原成「- 」列表，别让判据粘成一行。"""
    s = re.sub(r"(?is)<li[^>]*>", "\n- ", h or "")
    s = re.sub(r"(?is)<br\s*/?>", "\n", s)
    s = re.sub(r"(?is)</(p|div|li|ul|ol|h[1-6])>", "\n", s)
    s = plain(s)
    lines = [ln.rstrip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln.strip())


def document(cfg, cards, groups, title, style, prepared):
    css, pairs = card_render.render(cfg, cards, style)
    rows = [{"q": q, "a": a, "g": g, "dk": deck if deck != cfg.get("deck") else ""}
            for (_, g, deck), (q, a) in zip(prepared, pairs)]
    chips = ''.join('<button class="chip" data-g="%s">%s</button>' %
                    (html.escape(g), html.escape(g)) for g in groups)
    return (HTML.replace("__TITLE__", html.escape(title)).replace("__CSS__", CSS + css)
            .replace("__CHIPS__", chips).replace("</body>", card_render.ZOOM_SCRIPT + "</body>")
            .replace("__DATA__", json.dumps(rows, ensure_ascii=False).replace("<", r"\u003c")))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", required=True)
    ap.add_argument("--out", default=None, help="输出基名（不带扩展），默认卡片总表")
    ap.add_argument("--no-media", action="store_true", help="输出纯文本预览，不拷贝媒体")
    ap.add_argument("--style", default=None,
                    help="额外出样式预览：单值 classic/paper/cornell/code/dark，或 all（逗号分隔）")
    args = ap.parse_args(argv)

    cards_path = os.path.abspath(args.cards)
    base_dir = os.path.dirname(cards_path)
    cfg = json.loads(Path(cards_path).read_text(encoding="utf-8"))
    title = cfg.get("title") or f"{cfg['deck']} · 卡片总表"
    cards = cfg["cards"]

    rendered, sources, missing, gen_at = card_render.prepare(cfg, base_dir, with_media=not args.no_media)
    base = args.out or os.path.join(base_dir, "卡片总表")
    out_dir = os.path.dirname(os.path.abspath(base))
    os.makedirs(out_dir, exist_ok=True)
    if sources:
        for name, src in sources.items():
            if os.path.abspath(src) != os.path.join(out_dir, name):
                shutil.copy2(src, os.path.join(out_dir, name))

    parent_deck = (cfg.get("deck") or "").strip()

    def card_deck(c):
        return (str(c.get("deck") or parent_deck or "")).strip()

    # 多子牌组（章节拆分）时：筛选 chips 按子牌组叶子名聚合，卡片上显示完整 :: 路径；
    # 单牌组保持原 group（章节/分类）逻辑不变。
    deck_order = []
    for c in cards:
        d = card_deck(c)
        if d and d not in deck_order:
            deck_order.append(d)
    multi_deck = len(deck_order) > 1

    prepared, groups = [], []
    for c in cards:
        raw_g = c.get("group") or (c.get("tags") or [c.get("category") or "未分组"])[0]
        dname = card_deck(c)
        if multi_deck and dname:
            g = dname.split("::")[-1]
        else:
            g = raw_g
        if g not in groups:
            groups.append(g)
        prepared.append((c, g, dname))

    style = cfg.get("style") or card_format.default_style()
    html_doc = document(cfg, rendered, groups, title, style, prepared)
    with open(base + ".html", "w", encoding="utf-8") as f:
        f.write(html_doc)

    md = [f"# {title}", "", f"> 共 **{len(cards)}** 张，牌组 `{cfg['deck']}`。", ""]
    if multi_deck:
        md += ["> 子牌组：" + "；".join(f"`{d}`" for d in deck_order), ""]
    for g in groups:
        items = [(c, dname) for (c, gg, dname) in prepared if gg == g]
        md += [f"## {g}（{len(items)} 张）", ""]
        for i, (c, dname) in enumerate(items, 1):
            _, cn = card_format.normalize_card(c)
            if cn["type"] == "cloze":
                cn["front"] = card_render.quality.CLOZE.sub("[…]", cn["text"])
                cn["back"] = card_render.quality.CLOZE.sub(lambda m: m[1].partition("::")[0], cn["text"]) + "<br>" + cn.get("extra", "")
            md += [f"**{i}. {cn.get('front') or cn.get('text','')}**", "",
                   md_body(cn.get("back") or cn.get("extra", "")).replace("\n", "  \n"), ""]
            deck_note = ("牌组：`%s`　｜　" % dname) if (
                multi_deck and dname and dname != parent_deck) else ""
            md += [f"*{deck_note}分类：{cn.get('category','')}　｜　生成：{cn.get('generated_at') or gen_at}　｜　出处：{cn.get('source','')}*", ""]
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    style_files = []
    if args.style:
        keys = (["classic", "paper", "cornell", "code", "dark"]
                if args.style.strip() == "all" else
                [k.strip() for k in args.style.split(",") if k.strip()])
        for key in keys:
            path = "%s-style-%s.html" % (base, key)
            with open(path, "w", encoding="utf-8") as f:
                f.write(document(cfg, rendered[:12], groups, title, key, prepared[:12]))
            style_files.append(path)

    print(json.dumps({"html": base + ".html", "md": base + ".md",
                      "cards": len(cards), "groups": groups,
                      "multi_deck": multi_deck, "decks": deck_order if multi_deck else [],
                      "media": len(sources), "missing_media": missing,
                      "style_previews": style_files}, ensure_ascii=False))


if __name__ == "__main__":
    main()
