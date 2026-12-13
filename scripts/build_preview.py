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
.dk{font-size:12px;color:#1f4e8c;margin:0 0 6px;overflow-wrap:anywhere}
@media(max-width:640px){
 header{padding:12px 14px}
 h1{font-size:17px}
 .bar input{flex:1 1 100%;min-width:0;font-size:16px}
 main{padding:14px 11px calc(40px + env(safe-area-inset-bottom))}
 .card{padding:14px;border-radius:10px}
 .q{font-size:16px}
}
"""
# 与出包共用同一套左对齐 / 编号逐行 / 配图规范，保证「预览即所得」
CSS = CSS + card_format.align_css()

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
function esc(s){return s;}
function render(){
  const f=DATA.filter(d=>(!g||d.g===g)&&(!kw||(d.q+d.a+d.s).toLowerCase().includes(kw.toLowerCase())));
  document.getElementById("cnt").textContent=f.length+" / "+DATA.length+" 张";
  list.innerHTML=f.map((d,i)=>`<div class="card">${d.dk?`<div class="dk">🗂 ${d.dk}</div>`:''}<div class="q"><span class="idx">${i+1}</span><span>${d.q}<span class="tag">${d.g}</span></span></div>
   ${d.f||''}<div class="toggle">显示答案 ▾</div><div class="a">${d.a}<span class="src">分类：${d.c}　生成：${d.t}　来源：${d.s}</span></div></div>`).join("")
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


def md_body(h):
    """归档 md 用：把 <ul><li> 还原成「- 」列表，别让判据粘成一行。"""
    s = re.sub(r"(?is)<li[^>]*>", "\n- ", h or "")
    s = re.sub(r"(?is)<br\s*/?>", "\n", s)
    s = re.sub(r"(?is)</(p|div|li|ul|ol|h[1-6])>", "\n", s)
    s = plain(s)
    lines = [ln.rstrip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln.strip())


STYLE_HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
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
        css = card_format.with_align_css(open(css_path, encoding="utf-8").read())
        body = []
        for c in cards[:12]:
            _, cn = card_format.normalize_card(c)
            front = card_format.normalize_front(cn.get("front") or cn.get("text", "").replace("{{c1::", "[").replace("}}", "]"))
            back = cn.get("back") or cn.get("extra", "")
            front, back = card_format.with_code_block(cn, front, back)
            front = media_util.rewrite(front, mapping)
            back = media_util.rewrite(card_format.normalize_answer(back), mapping)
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

    rows = []
    for c, g, dname in prepared:
        _, cn = card_format.normalize_card(c)
        q_html = card_format.normalize_front(cn.get("front") or cn.get("text", ""))
        back_html = cn.get("back") or cn.get("extra", "")
        q_html, back_html = card_format.with_code_block(cn, q_html, back_html)
        fig_html = ""
        if cn.get("image"):
            fig_html = ('<div class="figure"><img src="%s" alt="%s">'
                        '<span class="hint">%s</span></div>') % (
                            cn["image"], cn.get("image_caption", ""), cn.get("image_caption", ""))
        rows.append({"g": g,
                     "dk": dname if (multi_deck and dname and dname != parent_deck) else "",
                     "q": media_util.rewrite(q_html, mapping),
                     "f": media_util.rewrite(fig_html, mapping),
                     "a": media_util.rewrite(card_format.normalize_answer(back_html), mapping),
                     "c": cn.get("category", ""), "t": gen_at,
                     "s": cn.get("source", "")})

    html_doc = (HTML.replace("__TITLE__", title)
                .replace("__CSS__", CSS)
                .replace("__CHIPS__", "".join(
                    f'<span class="chip" data-g="{g}">{g}</span>' for g in groups))
                .replace("__DATA__", json.dumps(rows, ensure_ascii=False)))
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
            md += [f"**{i}. {cn.get('front') or cn.get('text','')}**", "",
                   md_body(cn.get("back") or cn.get("extra", "")).replace("\n", "  \n"), ""]
            deck_note = ("牌组：`%s`　｜　" % dname) if (
                multi_deck and dname and dname != parent_deck) else ""
            md += [f"*{deck_note}分类：{cn.get('category','')}　｜　生成：{gen_at}　｜　出处：{cn.get('source','')}*", ""]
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
                      "multi_deck": multi_deck, "decks": deck_order if multi_deck else [],
                      "media": len(sources), "missing_media": missing,
                      "style_previews": style_files}, ensure_ascii=False))


if __name__ == "__main__":
    main()
