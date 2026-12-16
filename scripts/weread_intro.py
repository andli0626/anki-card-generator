#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""weread_intro.py —— 书籍整体介绍（轨道 C 全书层第 0 块）

解读一本书，第一屏就该回答「这本书是什么」：封面、作者/出版社/字数、
微信读书推荐值（评分）、主要章节，以及基于本书的阅读建议。

脚本只做**确定性部分**（元信息汇总、封面落盘、章节表、字段来源、`--check`）：
  1. 元信息优先级：命令行显式值 > 详情页/封面截图 OCR（weread_cover.py --json）> 笔记导出 meta；
     每个字段记来源，缺失一律写「未获取」，不猜、不补造；评分只记微信读书「推荐值」原值；
  2. 封面：--cover 给封面图，或 --cover-from-pages 从 pages/ 第一屏挑有墨迹的一半裁封面；
     都没有就明示「封面：未获取」（不 AI 造封面、不拿网图冒充）；
  3. 主要章节：读 book-map.json（回退 .book.json），输出章节表、章节统计与重点章候选；
  4. 「这本书讲什么」「阅读建议」是语义判断，脚本留「待补充」占位，由解读人补全；
  5. --check 校验必填小节、占位符、阅读建议是否落到具体章号、封面路径是否存在。

用法：
  python3 scripts/weread_intro.py --out "$OUT" --book "《书名》" \
      [--cover cover.png] [--cover-from-pages "$OUT/pages"] \
      [--detail "$OUT/book-cover.json"] [--notes-json "$OUT/source/书名.book.json"] \
      [--book-map "$OUT/book-map.json"] [--force]
  python3 scripts/weread_intro.py --check "$OUT/notes/书籍介绍.md"

产出：
  $OUT/book-intro.json        结构化书籍名片（字段值+来源、封面、章节、重点章候选）
  $OUT/notes/书籍介绍.md       书籍介绍页（由 templates/书籍介绍.md 填充）
  $OUT/figs/书籍封面.png       封面（如果有来源）
"""

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
TPL_DIR = os.path.join(os.path.dirname(HERE), "templates")


def _add_deps_cache():
    """和其它脚本共用 ~/Library/Caches/anki-card-generator/pydeps 里的 Pillow。"""
    home = os.path.expanduser("~")
    if os.environ.get("ANKI_SKILL_DEPS"):
        p = os.environ["ANKI_SKILL_DEPS"]
    elif sys.platform == "darwin":
        p = os.path.join(home, "Library", "Caches", "anki-card-generator", "pydeps")
    else:
        p = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.join(home, ".cache")),
                         "anki-card-generator", "pydeps")
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)


_add_deps_cache()

FIELD_ORDER = [
    ("title", "书名"), ("author", "作者"), ("translator", "译者"), ("publisher", "出版社"),
    ("words", "字数"), ("rating", "评分"), ("rating_count", "点评人数"),
    ("progress", "阅读进度"), ("pubdate", "出版时间"), ("isbn", "ISBN"),
]
CLI_FIELDS = ["title", "author", "translator", "publisher", "words", "rating",
              "rating_count", "progress", "pubdate", "isbn"]
DETAIL_FIELDS = ["title", "author", "translator", "publisher", "words",
                 "rating", "rating_count", "progress"]
NOTES_FIELDS = ["title", "author", "translator", "publisher", "words",
                "rating", "pubdate", "isbn"]

REQUIRED_SECTIONS = ["基本信息", "这本书讲什么", "主要章节", "阅读建议"]
WHAT_KEYS = ["一句话定位", "它回答的问题", "适合谁读", "不建议谁读", "前置知识"]
ADVICE_KEYS = ["先读", "精读", "可略读", "配速", "怎么配合卡片复习", "读前先问"]
CHAPTER_REF_KEYS = ["先读", "精读", "可略读"]
PLACEHOLDER_WORDS = ("待补充", "待确认")

MAX_COVER_W = 600
MAX_COVER_H = 900

FALLBACK_TPL = """# 《{书名}》· 书籍介绍

{封面}

> 解读日期：{生成时间}　｜　素材入口：{素材入口}　｜　完整解读：`notes/解读-{书名}.md`

## 基本信息

| 项 | 内容 |
|---|---|
| 书名 | {书名} |
| 作者 | {作者} |
| 译者 | {译者} |
| 出版社 | {出版社} |
| 字数 | {字数} |
| 评分 | {评分} |
| 阅读进度 | {阅读进度} |
| 出版时间 | {出版时间} |
| ISBN | {ISBN} |

## 这本书讲什么

- **一句话定位**：待补充
- **它回答的问题**：待补充
- **适合谁读**：待补充
- **不建议谁读**：待补充
- **前置知识**：待补充

## 主要章节

{章节表}

**章节统计**：{章节统计}

**重点章候选**：{重点章候选}

## 阅读建议

- **先读**：待补充
- **精读**：待补充
- **可略读**：待补充
- **配速**：待补充
- **怎么配合卡片复习**：待补充
- **读前先问**：待补充

## 数据来源

{字段来源表}
"""


def load_template():
    path = os.path.join(TPL_DIR, "书籍介绍.md")
    if os.path.isfile(path):
        try:
            return open(path, encoding="utf-8").read()
        except OSError:
            pass
    return FALLBACK_TPL


def fill(tpl, mapping):
    out = tpl
    for k, v in mapping.items():
        out = out.replace("{%s}" % k, str(v))
    return out


def slug(title):
    t = (title or "").strip().strip("《》")
    return re.sub(r'[\\/:*?"<>|]', "_", t)[:60] or "未命名书籍"


# ---------------------------------------------------------------- 元信息

def normalize_fields(cli=None, detail=None, notes_meta=None):
    """元信息优先级：CLI > 详情页 OCR > 笔记导出 meta；缺失写「未获取」并记来源。"""
    cli = cli or {}
    detail = detail or {}
    notes_meta = notes_meta or {}
    out = {}
    for key, label in FIELD_ORDER:
        val, src = "", ""
        cv = cli.get(key)
        dv = detail.get(key)
        nv = notes_meta.get(key)
        if isinstance(cv, str) and cv.strip():
            val, src = cv.strip(), "手动指定"
        elif isinstance(dv, str) and dv.strip():
            val, src = dv.strip(), "封面/详情页截图 OCR"
        elif isinstance(nv, str) and nv.strip():
            val, src = nv.strip(), "笔记导出元信息"
        out[key] = {"label": label, "value": val or "未获取", "source": src or "未获取"}
    return out


def rating_text(fields):
    r = fields["rating"]["value"]
    c = fields["rating_count"]["value"]
    if r == "未获取":
        return "未获取"
    if "推荐值" in r:
        base = r
    elif "%" in r:
        base = "微信读书推荐值 " + r
    else:
        base = "评分 " + r
    if c != "未获取" and "点评" not in base:
        base += "（%s点评）" % c
    return base


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def load_detail(path):
    data = load_json(path) if path else None
    if not isinstance(data, dict):
        return {}
    book = data.get("book")
    return book if isinstance(book, dict) else data


def load_notes_meta(path):
    data = load_json(path) if path else None
    if not isinstance(data, dict):
        return {}, None
    meta = data.get("meta")
    return (meta if isinstance(meta, dict) else {}), data


# ---------------------------------------------------------------- 章节

def collect_chapters(book_map=None, notes_data=None):
    src = (book_map or {}).get("chapters") or (notes_data or {}).get("chapters") or []
    chapters = []
    for c in src:
        if not isinstance(c, dict):
            continue
        pages = c.get("pages") or []
        if not isinstance(pages, list):
            pages = []
        chapters.append({
            "idx": c.get("idx"),
            "title": c.get("title") or "",
            "pages": [int(p) for p in pages if isinstance(p, (int, float))],
            "screens": c.get("screens"),
            "chars": int(c.get("chars") or 0),
            "est_cards": int(c.get("est_cards") or 0),
            "quotes": int(c.get("quotes") or 0),
            "thoughts": int(c.get("thoughts") or 0),
        })
    chapters.sort(key=lambda c: (c.get("idx") or 0))
    return chapters


def key_candidates(chapters, top=3):
    ranked = [c for c in chapters if (c.get("est_cards") or 0) > 0]
    ranked.sort(key=lambda c: (-(c.get("est_cards") or 0), -(c.get("chars") or 0), c.get("idx") or 0))
    return ranked[:top]


def chapter_table(chapters):
    lines = ["| # | 章节 | 页码 | 预估卡 |", "|---|---|---|---|"]
    if not chapters:
        lines.append("| — | 未获取（先跑 weread_map.py 生成章节地图） | — | — |")
        return "\n".join(lines)
    for c in chapters:
        if c.get("pages"):
            lo, hi = min(c["pages"]), max(c["pages"])
            pages = "%d" % lo if lo == hi else "%d–%d" % (lo, hi)
        elif c.get("screens"):
            pages = "%s 屏" % c["screens"]
        else:
            pages = "—"
        lines.append("| %s | %s | %s | %s |" % (
            ("%02d" % c["idx"]) if isinstance(c.get("idx"), int) else (c.get("idx") or "—"),
            c.get("title") or "—", pages, c.get("est_cards") or 0))
    return "\n".join(lines)


def chapter_stats(chapters):
    if not chapters:
        return "未获取"
    est = sum(c.get("est_cards") or 0 for c in chapters)
    quotes = sum(c.get("quotes") or 0 for c in chapters)
    thoughts = sum(c.get("thoughts") or 0 for c in chapters)
    chars = sum(c.get("chars") or 0 for c in chapters)
    parts = ["共 %d 章" % len(chapters), "预估 %d 张卡" % est]
    if quotes or thoughts:
        parts.append("%d 条划线 / %d 条想法" % (quotes, thoughts))
    if chars:
        parts.append("摘录 %d 字" % chars)
    return " / ".join(parts)


def candidates_text(cands):
    if not cands:
        return "—（缺少章节卡量估计）"
    parts = []
    for c in cands:
        title = c.get("title") or "未命名"
        label = title if re.match(r"^第\s*\d+\s*章", title) else "第%s章 %s" % (c.get("idx"), title)
        parts.append("%s（预估 %d 卡）" % (label, c.get("est_cards") or 0))
    return "、".join(parts)


# ---------------------------------------------------------------- 封面

def _trim_margins(im, pad=8, delta=25):
    g = im.convert("L")
    px = list(g.tobytes())
    if not px:
        return im
    bg = sorted(px)[len(px) // 2]
    mask = g.point(lambda v: 255 if abs(v - bg) > delta else 0)
    bbox = mask.getbbox()
    if not bbox:
        return im
    x0, y0, x1, y1 = bbox
    return im.crop((max(0, x0 - pad), max(0, y0 - pad),
                    min(im.width, x1 + pad), min(im.height, y1 + pad)))


def _ink_score(half):
    g = half.convert("L")
    w = 160
    h = max(1, int(w * half.size[1] / float(max(1, half.size[0]))))
    g = g.resize((w, h))
    px = list(g.tobytes())
    if not px:
        return 0.0
    bg = sorted(px)[len(px) // 2]
    dark = sum(1 for v in px if abs(v - bg) > 40)
    return dark / float(len(px))


def page_indices(pages_dir):
    names = []
    if not pages_dir or not os.path.isdir(pages_dir):
        return names
    for name in sorted(os.listdir(pages_dir)):
        if not re.match(r"(?i)^page_.*\.(png|jpe?g|webp|bmp)$", name):
            continue
        m = re.search(r"page_(\d+)", name, re.I)
        names.append((int(m.group(1)) if m else 10 ** 6, name))
    names.sort()
    return [n for _, n in names]


def cover_from_first_page(pages_dir):
    """从 pages/ 第一屏（封面或扉页屏）挑有墨迹的一半，裁掉空白边。返回 PIL Image 或 None。"""
    names = page_indices(pages_dir)
    if not names:
        return None
    try:
        from PIL import Image
    except ImportError:
        return None
    src = os.path.join(pages_dir, names[0])
    try:
        im = Image.open(src).convert("RGB")
    except Exception:  # noqa: BLE001
        return None
    W, H = im.size
    try:
        import weread_pipeline
        gx = int(weread_pipeline.gutter_x(im))
    except Exception:  # noqa: BLE001
        gx = W // 2
    if not (0 < gx < W):
        gx = W // 2
    halves = [im.crop((0, 0, gx, H)), im.crop((gx, 0, W, H))]
    best = max(halves, key=_ink_score)
    return _trim_margins(best)


def save_cover(im, dst, max_w=MAX_COVER_W, max_h=MAX_COVER_H):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGB")
    w, h = im.size
    scale = min(1.0, max_w / float(max(1, w)), max_h / float(max(1, h)))
    if scale < 1.0:
        im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))))
    im.save(dst, "PNG", optimize=True)
    return dst


def cover_from_file(src, dst):
    try:
        from PIL import Image
        im = Image.open(src).convert("RGB")
    except ImportError:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        import shutil
        shutil.copyfile(src, dst)
        return dst
    except Exception:  # noqa: BLE001
        return None
    return save_cover(im, dst)


# ---------------------------------------------------------------- 渲染

def render_intro(intro, out_dir):
    tpl = load_template()
    fields = intro["fields"]
    book = fields["title"]["value"]
    if book == "未获取":
        book = intro.get("book") or "未命名书籍"
    cover = intro["cover"]
    if cover.get("path"):
        md_rel = os.path.join("..", cover["path"]).replace(os.sep, "/")
        cover_md = "![《%s》封面](%s)\n\n*封面来源：%s*" % (book, md_rel, cover.get("source") or "未获取")
    else:
        cover_md = ("**封面**：未获取（当前素材入口没有书籍封面）。补一张微信读书封面/详情页截图，"
                    "运行 `weread_cover.py --image 截图.png --json > \"$OUT/book-cover.json\"`，"
                    "再重跑 `weread_intro.py` 即可入册；不要用网图或 AI 生成图冒充封面。")
    src_rows = []
    for key, label in FIELD_ORDER:
        f = fields[key]
        src_rows.append("- %s：%s" % (label, ("%s（%s）" % (f["value"], f["source"]))
                                       if f["source"] != "未获取" else "未获取"))
    src_rows.append("- 封面：%s" % (cover.get("source") if cover.get("path") else "未获取"))
    src_rows.append("- 主要章节：%s" % (intro["chapter_source"] or "未获取"))
    return fill(tpl, {
        "书名": book,
        "封面": cover_md,
        "生成时间": intro["generated_at"].replace("T", " ")[:16],
        "素材入口": intro.get("entry") or "未获取",
        "作者": fields["author"]["value"],
        "译者": fields["translator"]["value"],
        "出版社": fields["publisher"]["value"],
        "字数": fields["words"]["value"],
        "评分": rating_text(fields),
        "阅读进度": fields["progress"]["value"],
        "出版时间": fields["pubdate"]["value"],
        "ISBN": fields["isbn"]["value"],
        "章节表": chapter_table(intro["chapters"]),
        "章节统计": chapter_stats(intro["chapters"]),
        "重点章候选": candidates_text(intro["key_chapter_candidates"]),
        "字段来源表": "\n".join(src_rows),
    })


# ---------------------------------------------------------------- 校验

def _section(text, name):
    m = re.search(r"^##\s+%s\s*$" % re.escape(name), text, re.M)
    if not m:
        return None
    start = m.end()
    nxt = re.search(r"^##\s+", text[start:], re.M)
    return text[start:start + nxt.start()] if nxt else text[start:]


def _bullets(section_text):
    out = {}
    for line in (section_text or "").splitlines():
        m = re.match(r"^\s*[-*]\s*\*\*(.+?)\*\*\s*[:：]\s*(.*)$", line)
        if m:
            out[m.group(1).strip()] = m.group(2).strip()
    return out


def _table_cell(section_text, key):
    for line in (section_text or "").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] == key:
            return cells[1]
    return ""


def check_intro(md_path):
    """校验书籍介绍页：必需小节、占位符、阅读建议落到具体章号、封面文件存在。"""
    problems, warnings = [], []
    if not os.path.isfile(md_path):
        return {"ok": False, "path": md_path, "problems": ["file_missing"], "warnings": []}
    with open(md_path, encoding="utf-8") as f:
        text = f.read()
    base = os.path.dirname(os.path.abspath(md_path))

    for name in REQUIRED_SECTIONS:
        if _section(text, name) is None:
            problems.append("section_missing:%s" % name)

    for i, line in enumerate(text.splitlines(), 1):
        for w in PLACEHOLDER_WORDS:
            if w in line:
                problems.append("placeholder_left:L%d:%s" % (i, w))
                break

    basic = _section(text, "基本信息") or ""
    rating = _table_cell(basic, "评分")
    if rating and rating != "未获取":
        if re.search(r"/(10|5)\b|\d(\.\d+)?\s*星", rating):
            problems.append("rating_scale_invalid:%s（微信读书只有推荐值百分比，不换算成 10 分制/星级）" % rating)
    title = _table_cell(basic, "书名")
    if not title or title == "未获取":
        problems.append("book_title_missing")

    m = re.search(r"!\[[^\]]*\]\(([^)\s]+)\)", text)
    if m:
        img = os.path.normpath(os.path.join(base, m.group(1)))
        if not os.path.isfile(img):
            problems.append("cover_missing_file:%s" % m.group(1))
    elif "封面" not in text or "未获取" not in text:
        problems.append("cover_not_stated（既没有封面图，也没写明「封面：未获取」）")

    what = _bullets(_section(text, "这本书讲什么") or "")
    for k in WHAT_KEYS:
        v = what.get(k, "")
        if not v:
            problems.append("what_missing:%s" % k)
        elif len(v) < (1 if k in ("不建议谁读", "前置知识") else 4):
            problems.append("what_too_short:%s" % k)
    if len(what.get("一句话定位", "")) > 48:
        warnings.append("oneliner_too_long（建议 ≤40 字）")

    chapters_sec = _section(text, "主要章节") or ""
    rows = [ln for ln in chapters_sec.splitlines() if re.match(r"^\|\s*\d+\s*\|", ln)]
    if not rows:
        problems.append("chapters_empty")

    advice = _bullets(_section(text, "阅读建议") or "")
    for k in ADVICE_KEYS:
        v = advice.get(k, "")
        if not v:
            problems.append("advice_missing:%s" % k)
        elif len(v) < 8:
            problems.append("advice_too_short:%s" % k)
    refs = sum(1 for k in CHAPTER_REF_KEYS if re.search(r"(第\s*\d+\s*章|\d+\s*章|Ch(?:apter)?\s*\d+)",
                                                        advice.get(k, ""), re.I))
    if refs < 2:
        problems.append("advice_no_chapter_ref（先读/精读/可略读 至少两项要点名具体章号）")

    return {"ok": not problems, "path": md_path, "problems": problems, "warnings": warnings}


# ---------------------------------------------------------------- 主流程

def write_if_absent(path, content, force=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path) and not force:
        return "kept"
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return "written"


def detect_notes_json(out_dir, given):
    if given:
        return given if os.path.isfile(given) else None
    hits = sorted(glob.glob(os.path.join(out_dir, "source", "*.book.json")))
    return hits[0] if hits else None


def detect_entry(args, notes_meta, chapters):
    if args.entry:
        return args.entry
    if notes_meta:
        return "微信读书笔记导出"
    if args.cover_from_pages or (not args.cover and page_indices(os.path.join(args.out, "pages"))):
        return "微信读书截图包"
    return "用户提供"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", help="任务目录（--check 不带路径时用其 notes/书籍介绍.md）")
    ap.add_argument("--book", default="", help="书名（默认取元信息里的书名）")
    ap.add_argument("--cover", help="封面图片路径")
    ap.add_argument("--cover-from-pages", dest="cover_from_pages",
                    help="截图包 pages/ 目录：取第一屏有墨迹的一半裁成封面")
    ap.add_argument("--detail", help="weread_cover.py --json 的输出（默认读 <out>/book-cover.json）")
    ap.add_argument("--notes-json", dest="notes_json", help="weread_notes.py 产出的 .book.json")
    ap.add_argument("--book-map", dest="book_map", help="weread_map.py 产出的 book-map.json")
    ap.add_argument("--entry", default="", help="素材入口（默认自动判断）")
    for key, label in FIELD_ORDER:
        if key == "title":
            continue
        ap.add_argument("--" + key.replace("_", "-"), dest=key, default="",
                        help="手动指定" + label)
    ap.add_argument("--force", action="store_true", help="覆盖已存在的书籍介绍页与封面")
    ap.add_argument("--check", nargs="?", const="__OUT__", default=None,
                    help="校验书籍介绍页（可带路径；不带则用 --out/notes/书籍介绍.md）")
    args = ap.parse_args()

    if args.check is not None:
        target = args.check
        if target == "__OUT__":
            if not args.out:
                ap.error("--check 不带路径时必须给 --out")
            notes = sorted(glob.glob(os.path.join(args.out, "notes", "*书籍介绍*.md")))
            target = notes[0] if notes else os.path.join(args.out, "notes", "书籍介绍.md")
        res = check_intro(target)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    if not args.out:
        ap.error("需要 --out（任务目录）")

    out_dir = os.path.abspath(args.out)
    os.makedirs(os.path.join(out_dir, "notes"), exist_ok=True)
    os.makedirs(os.path.join(out_dir, "figs"), exist_ok=True)

    detail_path = args.detail or os.path.join(out_dir, "book-cover.json")
    detail = load_detail(detail_path)
    notes_path = args.notes_json or detect_notes_json(out_dir, None)
    notes_meta, notes_data = load_notes_meta(notes_path)
    book_map_path = args.book_map or os.path.join(out_dir, "book-map.json")
    book_map = load_json(book_map_path) if os.path.isfile(book_map_path) else None

    cli = {k: getattr(args, k) for k in CLI_FIELDS if k != "title"}
    if args.book:
        cli["title"] = args.book
    fields = normalize_fields(cli, detail, notes_meta)

    chapters = collect_chapters(book_map, notes_data)
    chapter_source = ""
    if chapters:
        chapter_source = ("book-map.json（%d 章）" % len(chapters)) if book_map else \
                         ("笔记导出 chapters（%d 章）" % len(chapters))

    # 封面：显式封面图 > pages 首页裁切 > 未获取
    cover = {"path": "", "source": "未获取"}
    cover_dst = os.path.join(out_dir, "figs", "书籍封面.png")
    cover_rel = os.path.join("figs", "书籍封面.png").replace(os.sep, "/")
    warnings = []
    pages_dir = args.cover_from_pages or os.path.join(out_dir, "pages")
    if args.cover:
        if not os.path.isfile(args.cover):
            raise SystemExit("封面图片不存在：%s" % args.cover)
        if os.path.exists(cover_dst) and not args.force:
            cover = {"path": cover_rel, "source": "封面截图"}
        else:
            ok = cover_from_file(args.cover, cover_dst)
            if ok:
                cover = {"path": cover_rel, "source": "封面截图"}
            else:
                warnings.append("封面图片无法读取：%s" % args.cover)
    elif os.path.isdir(pages_dir) and page_indices(pages_dir):
        if os.path.exists(cover_dst) and not args.force:
            cover = {"path": cover_rel, "source": "pages 首页裁切"}
        else:
            im = cover_from_first_page(pages_dir)
            if im is not None:
                save_cover(im, cover_dst)
                cover = {"path": cover_rel, "source": "pages 首页裁切（%s）" % page_indices(pages_dir)[0]}
            else:
                warnings.append("pages 第一屏无法裁出封面（缺 Pillow 或图片不可读）")
    if not cover["path"]:
        warnings.append("封面未获取：可补一张微信读书封面/详情页截图后重跑（不 AI 造封面、不用网图）")
    if not chapters:
        warnings.append("没有章节地图：主要章节为空（先跑 weread_map.py）")

    book = args.book or (fields["title"]["value"] if fields["title"]["value"] != "未获取" else "")
    if not book:
        book = (book_map or {}).get("book") or (notes_data or {}).get("book") or "未命名书籍"
    if fields["title"]["value"] == "未获取":
        fields["title"] = {"label": "书名", "value": book, "source": "任务参数"}

    entry = detect_entry(args, notes_meta, chapters)
    intro = {
        "book": book,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "entry": entry,
        "fields": fields,
        "cover": cover,
        "chapter_source": chapter_source,
        "chapters": chapters,
        "totals": {
            "chapters": len(chapters),
            "est_cards": sum(c.get("est_cards") or 0 for c in chapters),
            "chars": sum(c.get("chars") or 0 for c in chapters),
        },
        "key_chapter_candidates": key_candidates(chapters),
        "missing": [f["label"] for f in fields.values() if f["value"] == "未获取"],
        "warnings": warnings,
    }
    with open(os.path.join(out_dir, "book-intro.json"), "w", encoding="utf-8") as f:
        json.dump(intro, f, ensure_ascii=False, indent=2)

    md = render_intro(intro, out_dir)
    md_path = os.path.join(out_dir, "notes", "书籍介绍.md")
    st = write_if_absent(md_path, md, args.force)

    print(json.dumps({
        "ok": True, "book": book, "intro_md": md_path, "status": st,
        "intro_json": os.path.join(out_dir, "book-intro.json"),
        "cover": cover, "chapters": len(chapters),
        "missing": intro["missing"], "warnings": warnings,
        "next": "补全「这本书讲什么」与「阅读建议」后跑 --check %s" % md_path,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())