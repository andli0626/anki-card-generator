#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多牌组 / 多笔记类型「代码精讲」出包器。

一个 deck.json 可以同时产出：
  - 多个子牌组（decks 数组，各自 deck_id）
  - 问答卡（Category/Front/Back/Source/Chapter）
  - 填空卡（Category/Text/Extra/Source/Chapter，cloze）
  - 看图卡（问答模型 + 图片）
并自动在 Source 末尾追加「笔记生成：YYYY-MM-DD HH:MM」，剔除 Default 牌组，
可选导出 卡片总表.md / .html。

用法：
  python3 build_codewalk.py --spec deck.json
  python3 build_codewalk.py --spec deck.json --out /tmp/x.apkg --no-tables
  python3 build_codewalk.py --spec deck.json --check

deck.json 最小结构见 references/repo-mode.md。
"""
import argparse
import hashlib
import html
import json
import os
import re
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_apkg import ensure_genanki  # noqa: E402

ensure_genanki()
import genanki  # noqa: E402

CSS = """
.card { font-family: -apple-system, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  font-size: 16px; text-align: left; color: #1f2937; background: #fff; line-height: 1.7; padding: 12px; }
.cat { display:inline-block; font-size:12px; font-weight:600; color:#9a3412; border:1px solid #fdba74;
  background:#fff7ed; border-radius:10px; padding:1px 10px; margin:0 6px 10px 0; }
.chaptag { display:inline-block; font-size:12px; color:#0f5fd7; border:1px solid #93c5fd;
  background:#eff6ff; border-radius:10px; padding:1px 10px; margin-bottom:10px; }
.front { font-size: 18.5px; font-weight: 600; line-height: 1.55; color:#0f2f5c; }
.back { margin-top: 6px; }
.back ul, .back ol { margin: 6px 0; padding-left: 24px; }
.back li { margin: 3px 0; }
b, strong { color:#0f3d80; }
code { background:#f1f5f9; padding:1px 5px; border-radius:4px;
  font-family: Menlo, Consolas, monospace; font-size:13px; color:#be185d; }
pre.code { background:#0f172a; color:#e2e8f0; padding:11px 13px; border-radius:8px;
  font-family: Menlo, Consolas, monospace; font-size:12.5px; line-height:1.55;
  overflow-x:auto; white-space:pre; margin:8px 0; }
pre.code code { background:none; color:inherit; padding:0; font-size:inherit; }
img { max-width:100%; border-radius:8px; margin-top:8px; border:1px solid #e5e7eb; }
.cloze { font-weight:bold; color:#0f5fd7; }
.src { margin-top:12px; padding-top:7px; border-top:1px dashed #d1d5db;
  font-size:12px; color:#6b7280; }
.warn { color:#b91c1c; font-weight:600; }
.tip { color:#0369a1; }
hr#answer { border:none; border-top:1px dashed #d1d5db; margin:14px 0; }
.ask { margin:10px 0 2px; font-weight:600; color:#0f2f5c; line-height:1.6; }
"""


CODEWALK_QA_ID = 1800000094501
CODEWALK_CLOZE_ID = 1800000094503


def make_models(qa_id, cloze_id, prefix):
    qa = genanki.Model(
        int(qa_id), prefix + "·问答",
        fields=[{"name": "Category"}, {"name": "Front"}, {"name": "Back"}, {"name": "Source"}, {"name": "Chapter"}],
        templates=[{"name": "问答",
                    "qfmt": '<div><span class="cat">{{Category}}</span><span class="chaptag">{{Chapter}}</span></div><div class="front">{{Front}}</div>',
                    "afmt": '<div><span class="cat">{{Category}}</span><span class="chaptag">{{Chapter}}</span></div><div class="front">{{Front}}</div>'
                            '<hr id="answer"><div class="back">{{Back}}</div><div class="src">{{Source}}</div>'}],
        css=CSS)
    cz = genanki.Model(
        int(cloze_id), prefix + "·填空", model_type=genanki.Model.CLOZE,
        fields=[{"name": "Category"}, {"name": "Text"}, {"name": "Extra"}, {"name": "Source"}, {"name": "Chapter"}],
        templates=[{"name": "填空",
                    "qfmt": '<div><span class="cat">{{Category}}</span><span class="chaptag">{{Chapter}}</span></div><div class="front">{{cloze:Text}}</div>',
                    "afmt": '<div><span class="cat">{{Category}}</span><span class="chaptag">{{Chapter}}</span></div>{{cloze:Text}}<hr id="answer">'
                            '<div class="back">{{Extra}}</div><div class="src">{{Source}}</div>'}],
        css=CSS)
    return qa, cz


def media_name(path):
    digest = hashlib.sha1(open(path, "rb").read()).hexdigest()[:8]
    base = re.sub(r"[^0-9A-Za-z._\u4e00-\u9fff-]+", "_", os.path.basename(path))
    return digest + "-" + base


def tag_list(*vals):
    out = []
    for v in vals:
        for t in (v if isinstance(v, list) else [v]):
            out += str(t).split()
    return out


def strip_default(path):
    tmp = tempfile.mkdtemp()
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        z.extractall(tmp)
    db = os.path.join(tmp, "collection.anki2")
    conn = sqlite3.connect(db)
    conn.create_collation("unicase", lambda a, b: (a.casefold() > b.casefold()) - (a.casefold() < b.casefold()))
    decks = json.loads(conn.execute("select decks from col").fetchone()[0])
    for k in list(decks):
        if int(k) == 1 or decks[k].get("name") == "Default":
            decks.pop(k)
    conn.execute("update col set decks=?", (json.dumps(decks, ensure_ascii=False),))
    conn.commit()
    conn.close()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.write(os.path.join(tmp, n), n)
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)


def text_of(s):
    s = re.sub(r"<pre[^>]*>(.*?)</pre>", lambda m: "\n```\n" + html.unescape(re.sub(r"<[^>]+>", "", m.group(1))) + "\n```\n", s, flags=re.S)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</li>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def write_tables(spec, cards, out_base, gen_now):
    chapters = spec.get("chapters") or {k: v.get("chapter", v["name"].split("::")[-1])
                                        for k, v in spec["decks"].items()}

    def src_of(c):
        cat = c.get("category") or spec.get("category", "")
        return ("分类：" + cat + "　｜　章节：" + chapters[c["deck"]] + "　｜　" +
                c.get("source", "") + "　｜　笔记生成：" + gen_now)

    L = ["# " + spec["subject"] + " 卡片清单", "",
         "牌组：**" + spec["parent"] + "**（" + "；".join(chapters[k] for k in spec["decks"].keys()) + "）",
         "共 %d 条笔记。代码来源：%s" % (len(cards), spec.get("sources", "")),
         "知识分类：" + "、".join(sorted({c.get("category") or spec.get("category", "") for c in cards})),
         "笔记生成时间：" + gen_now, ""]
    current = None
    for c in cards:
        if c["deck"] != current:
            current = c["deck"]
            L += ["## " + chapters[current], ""]
        if c["type"] == "cloze":
            L += ["**填空：** " + text_of(c["text"]).replace("<", "\\<"), "", text_of(c.get("extra", "")), ""]
        elif c["type"] == "img":
            L += [text_of(c["front"]), "", "![](%s)" % c["image"], "", text_of(c.get("back", "")), ""]
        else:
            L += [text_of(c["front"]), "", text_of(c.get("back", "")), ""]
        L += ["<sub>出处：" + src_of(c) + "</sub>", ""]
    open(out_base + ".md", "w", encoding="utf-8").write("\n".join(L))

    parts = ["""<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>%s · 卡片总表</title>
<style>body{font-family:-apple-system,"PingFang SC",sans-serif;max-width:1000px;margin:24px auto;padding:0 16px;color:#1f2937;line-height:1.7}
h1{color:#0f2f5c} h2{margin-top:28px;border-left:4px solid #3B82F6;padding-left:10px}
details{border:1px solid #dbe3ef;border-radius:10px;padding:10px 16px;margin:10px 0;background:#fff}
summary{cursor:pointer;color:#0f2f5c} img{max-width:100%%;border:1px solid #e5e7eb;border-radius:8px}
pre{background:#0f172a;color:#e2e8f0;padding:10px;border-radius:8px;overflow:auto;font-size:13px}
code{font-family:Menlo,monospace;background:#eef2ff;padding:0 3px;border-radius:3px}
pre code{background:none;color:inherit} .src{color:#6b7280;font-size:12px;border-top:1px dashed #ddd;margin-top:8px;padding-top:6px}</style></head><body>
<h1>%s</h1><p>%s｜共 %d 条；点击展开答案。知识分类：%s。笔记生成：%s。</p>""" %
             (spec["subject"], spec["subject"], spec.get("sources", ""), len(cards),
              "、".join(sorted({c.get("category") or spec.get("category", "") for c in cards})), gen_now)]
    for c in cards:
        q = c.get("front", "看图题") + ('<br><img src="%s">' % c["image"] if c["type"] == "img" else "")
        a = c.get("back") or c.get("extra", "")
        sum_txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", q)).strip()[:48]
        parts.append("<details><summary>" + html.escape(sum_txt) + "…</summary><div>" + q + "<hr>" + a +
                     "</div><div class='src'>" + src_of(c) + "</div></details>")
    parts.append("</body></html>")
    open(out_base + ".html", "w", encoding="utf-8").write("\n".join(parts))


def build(spec_path, out_override=None, tables=True):
    spec = json.load(open(spec_path, encoding="utf-8"))
    base = os.path.dirname(os.path.abspath(spec_path))
    media_dir = os.path.join(base, spec.get("media_dir", "."))
    gen_now = datetime.now().strftime("%Y-%m-%d %H:%M")

    decks = {}
    chapters = {}
    for key, d in spec["decks"].items():
        decks[key] = genanki.Deck(int(d["id"]), d["name"])
        chapters[key] = d.get("chapter", d["name"].split("::")[-1])

    # 代码精讲的 5 字段模型同样共用一套：所有主题落到两个固定类型上，
    # 不再每个主题新建一个（spec 显式给了 id 时才覆盖）
    qa, cz = make_models(spec.get("qa_model_id") or CODEWALK_QA_ID,
                         spec.get("cloze_model_id") or CODEWALK_CLOZE_ID,
                         spec.get("model_prefix") or "代码精讲")
    media, counts = [], {"qa": 0, "cloze": 0, "img": 0}
    stage = tempfile.mkdtemp(prefix="anki-media-")
    for c in spec["cards"]:
        key, typ = c["deck"], c["type"]
        category = c.get("category") or spec.get("category")
        if not category:
            raise SystemExit("缺少 category：在 deck.json 顶层或单卡上补知识分类")
        tags = tag_list(spec.get("tag"), "代码精讲", key, category, c.get("tags", []))
        src = (c.get("source", "") + "　｜　笔记生成：" + gen_now,
               chapters[key])
        if typ == "cloze":
            note = genanki.Note(model=cz, fields=[category, c["text"], c.get("extra", ""), src[0], src[1]],
                                tags=tags + ["填空题"])
        elif typ == "img":
            image_path = os.path.join(media_dir, c["image"])
            image_name = media_name(image_path)
            staged = os.path.join(stage, image_name)
            if not os.path.exists(staged):
                import shutil
                shutil.copyfile(image_path, staged)
            media.append(staged)
            note = genanki.Note(model=qa, fields=[category, c["front"] + '<br><img src="' + image_name + '">',
                                                  c.get("back", ""), src[0], src[1]], tags=tags + ["看图题"])
        elif typ == "qa":
            note = genanki.Note(model=qa, fields=[category, c["front"], c.get("back", ""), src[0], src[1]], tags=tags)
        else:
            raise SystemExit("未知卡片类型：%s" % typ)
        decks[key].add_note(note)
        counts[typ] = counts.get(typ, 0) + 1

    out = out_override or os.path.join(base, spec.get("out", spec["subject"] + ".apkg"))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    genanki.Package(list(decks.values()), media_files=sorted(set(media))).write_to_file(out)
    strip_default(out)
    import shutil
    shutil.rmtree(stage, ignore_errors=True)
    print(json.dumps({"apkg": out, "notes": len(spec["cards"]), "counts": counts,
                      "categories": sorted({c.get("category") or spec.get("category", "")
                                            for c in spec["cards"]}),
                      "generated_at": gen_now,
                      "decks": [d.name for d in decks.values()]}, ensure_ascii=False))
    if tables:
        write_tables(spec, spec["cards"],
                     os.path.join(os.path.dirname(os.path.abspath(out)), "卡片总表"), gen_now)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-tables", action="store_true")
    ap.add_argument("--check", action="store_true", help="出包后调用 validate_codewalk.py")
    args = ap.parse_args()
    out = build(args.spec, args.out, tables=not args.no_tables)
    if args.check:
        import subprocess
        sys.exit(subprocess.call([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                               "validate_codewalk.py"), out]))


if __name__ == "__main__":
    main()
