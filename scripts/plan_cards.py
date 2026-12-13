#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拆点与卡片计划：split 出分批任务包，merge 合并成卡片与笔记。

split:
  python3 plan_cards.py split --chunks OUT/ingest/chunks.json --out OUT/plan \
    --topic "F10 技术架构" --per-1k 3-6 --max-cards 60 --budget-chars 4000 \
    --type-mix "qa:65,cloze:25,judge:5,mcq:5"
  → OUT/plan/part-01.md（方法论 + 原文 + 候选锚点 + 输出 schema）
  → OUT/plan/part-01.json（待填模板）

merge:
  python3 plan_cards.py merge --chunks ... --atoms OUT/plan/atoms/*.json \
    --out OUT --deck "F10 技术架构" --deck-id ... --model-id ... \
    --notes both [--vault <obsidian vault>] [--stamp-time]
  → OUT/gen/cards.json（喂 build_apkg.py）
  → OUT/notes/康奈尔/<文档>.md
  → OUT/notes/obsidian/ source-*.md  <概念>.md  index.snippet.md  log.snippet.md
  → OUT/plan/type-mix-report.json  OUT/plan/coverage.json

设计：脚本做确定性（编号、去重、出处、排序、统计），语义由 Agent 按 part-XX.md 写。
"""

import argparse
import glob
import html
import json
import os
import re
import sys
from datetime import datetime
from difflib import SequenceMatcher

TYPES = {"qa", "cloze", "judge", "mcq", "code", "img"}
TYPE_LABEL = {"qa": "问答", "cloze": "填空", "judge": "判断", "mcq": "选择", "code": "代码", "img": "看图"}

ANCHORS = [
    ("定义", re.compile(r"(是指|定义为|称为|叫做|即为|指的是)")),
    ("枚举", re.compile(r"(包括|分为|有以下|如下|包含|共有)")),
    ("对比", re.compile(r"(相比|区别|不同|区别在于|而|反而|相比之)")),
    ("流程", re.compile(r"(首先|然后|最后|步骤|第一步|第二步|接着|之后)")),
    ("数值", re.compile(r"(\d+(?:\.\d+)?\s*(?:%|ms|秒|分钟|小时|天|GB|MB|KB|条|次|个|张))")),
    ("代码", re.compile(r"(^|\s)(`[^`]+`|[\w./-]+\.(?:java|js|ts|vue|xml|yml|yaml|json|sql|sh))")),
    ("表格", re.compile(r"^\|.*\|$")),
]

PROMPT_RULES = """# 拆点任务（第 {part} 批）

你正在把原文拆成 Anki 知识点。只允许使用下面给出的原文，不得引入外部知识。

## 三条支柱
- 原子化：一张卡一个命题，20 秒能答完；禁止一卡三问、禁止把一节压成一张。
- 线索化（康奈尔）：正面是一个可回答的问句（不是话题名）；背面 2–4 条可勾选的判据。
- 可判据化：数字、术语、命令必须能在原文找到；禁止「注意规范」「整体良好」「详见原文」。

## 七类知识点 → 问法
定义 / 机制因果 / 对比区别 / 流程步骤 / 数值阈值 / 易错坑 / 示例代码。
例：机制类「为什么必须先做 A 再做 B？跳过会怎样？」；对比类「A 和 B 差在哪，选错会怎样？」；
易错类「这段配置最容易错在哪？错的表现是什么？」

## 题型（本批目标配比：{mix}）
- qa 问答：一卡一问，背面 2–4 条判据。
- cloze 填空：一句原文挖 1 空，格式 `……{{{{c1::被挖掉的词}}}}……`，extra 写判断依据。
- judge 判断：正面一句陈述，背面 `答案：正确/错误` + 错在哪条 + 正确表述。
- mcq 选择：正面题干 + A/B/C/D 四项，背面 `答案：X` + 每个干扰项为何错；凑不出 3 个真实干扰项就别用。
比例是上限指引，内容不支持就少出，绝不造题。

## 密度
每千字 {per1k} 张；本批建议不超过 {budget_cards} 张。只留可考、可用、可判的内容。

## 输出（写回 {atoms_out}）
```json
{{"atoms": [
  {{"chunk_id": "F10-FAQ-0001", "type": "qa", "category": "部署流水线", "level": "L2",
    "front": "构建 vue 提示内存溢出时，先调哪个环境变量？",
    "back": "<ul><li>先调 <code>NODE_OPTIONS=--max-old-space-size=4096</code></li><li>不够再调 JAVA_OPTS</li></ul>",
    "summary": "先 Node 后 Java", "concept": "构建内存溢出", "links": ["Jenkins 流水线"]}},
  {{"chunk_id": "F10-FAQ-0009", "type": "cloze", "category": "构建环境",
    "text": "获取凭据标识需要在 Jenkins 的 {{{{c1::仓库账号设置}}}} 中复制", "extra": "在凭据列表里按 IP 找对应仓库"}}
]}}
```
- 每条必须有 `chunk_id`（只能用下面列出的）、`category`、`type`；qa/judge/mcq/code 用 front/back，cloze 用 text/extra。
- `concept` 可选：填了才会生成 Obsidian 概念页；`links` 里的目标必须真实存在或本次新建。
- `image` 可选：**只有不看图就说不清**的卡才加（界面/布局、流程图、架构图、对比图、报错截图）。从下面的「本批可用配图」挑一张，写绝对路径；`image_caption` 给一句图注，如「列表页未刷新时的渲染路径」。
- 纯文字能讲清的定义、命令、阈值不配图；配图卡不超过本批的 20%，别把牌组做成图册。

## 原文（带 chunk_id、章节、行号）

"""


def norm(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    s = re.sub(r"[\s\W_]+", "", s).lower()
    return s


CLOZE_RE = re.compile(r"{{c(\d+)::(.*?)}}", re.S)
# 挖空内容里允许保留的排版标签；其余尖括号内容视为「要原样显示的文本」
FMT_TAG_RE = re.compile(r"(?i)</?(?:code|b|i|em|strong|span|br|sub|sup|u|mark)(?:\s[^>]*)?>")


def plain(s):
    """把富文本字段拍平成纯文本（正面/背面、填空题干都过这里）。

    挖空里的内容必须先抽走再处理：`{{c1::<applet>}}` 这种「挖空就是一个标签名」的写法，
    如果先跑 `<[^>]+>` 去标签，会把挖空内容整段吃掉，最后只剩一个空的【】。
    """
    s = s or ""
    blanks = []

    def _stash(m):
        blanks.append(m.group(2))
        return "\x01%d\x01" % (len(blanks) - 1)

    s = CLOZE_RE.sub(_stash, s)
    s = re.sub(r"(?is)<pre[^>]*>(.*?)</pre>", lambda m: "\n```\n" + re.sub(r"<[^>]+>", "", m.group(1)) + "\n```\n", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</li>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s).strip()

    def _restore(m):
        inner = FMT_TAG_RE.sub("", blanks[int(m.group(1))])
        # 去掉排版标签后仍带尖括号的，按字面显示（&lt;applet&gt;），不能再被当标签吃掉
        inner = html.escape(html.unescape(inner), quote=False).strip()
        return "【%s】" % inner

    return re.sub("\x01(\\d+)\x01", _restore, s)


def parse_mix(mix):
    out = {}
    for part in (mix or "").split(","):
        if ":" in part:
            k, v = part.split(":", 1)
            k = k.strip()
            if k in TYPES:
                try:
                    out[k] = float(v)
                except ValueError:
                    pass
    if not out:
        out = {"qa": 65, "cloze": 25, "judge": 5, "mcq": 5}
    return out


# ---------------------------------------------------------------- split

# ---------------------------------------------------------------- chapters

# 中文章节/英文 Chapter/Part 标题；目录页常见「第X章 …… 12」
CHAPTER_TITLE_RE = re.compile(
    r"^\s*(?:第\s*[0-9０-９一二三四五六七八九十百千]+\s*[章部篇节回讲]"
    r"|chapter\s+\d+|part\s+[0-9一二三四五六七八九十]+)\b", re.I)
TOC_HEAD_RE = re.compile(r"^\s*(?:目\s*录|目\s*次|contents|table\s+of\s+contents)\s*$", re.I)
TOC_LINE_RE = re.compile(
    r"(?:第\s*[0-9０-９一二三四五六七八九十百千]+\s*[章部篇节回讲]|chapter\s+\d+"
    r"|^\d+(?:\.\d+)*[\s、.．]\s*\S).*(?:\.{3,}\s*\d+|\s\d{1,4})$", re.I | re.M)


def chapter_of(chunk, level=1):
    """取标题栈第 level 级（1-based）；层级不足时取最末一级；无标题返回空串。"""
    heads = chunk.get("heading") or []
    if not heads:
        return ""
    i = min(max(int(level) - 1, 0), len(heads) - 1)
    return (heads[i] or "").strip()


def detect_toc(chunks, scan_chunks=12, max_chars=4000):
    """目录页判定：前若干块出现「目录/目次」标题，或密集的「章节名+页码/点引导线」行。"""
    head_text = "\n".join(c.get("text", "") for c in chunks[:scan_chunks])[:max_chars]
    if TOC_HEAD_RE.search(head_text):
        return True
    lines = [ln.strip() for ln in head_text.splitlines() if ln.strip()]
    hits = 0
    for ln in lines:
        if CHAPTER_TITLE_RE.match(ln) and (re.search(r"\d{1,4}\s*$", ln) or "..." in ln or "…" in ln):
            hits += 1
        elif TOC_LINE_RE.search(ln):
            hits += 1
    return hits >= 5


def analyze_chapters(chunks, level=1, min_chapters=3, min_cards=6, min_chars=500):
    """按标题层级聚合章节，估算每章卡量并给出是否建议拆子牌组。

    建议口径（保守，避免碎片牌组）：
    - 实质章节（≥min_chars 字）≥min_chapters 个；
    - 其中 ≥60% 预估卡量 ≥min_cards 张；
    - 检测到目录会在理由中说明，但不单独作为拆分依据（短文目录也常见）。
    """
    order, info = [], {}
    for c in chunks:
        title = chapter_of(c, level)
        key = title or "__front__"
        if key not in info:
            info[key] = {"title": title, "chunks": 0, "chars": 0,
                         "first_chunk_id": c.get("id", "")}
            order.append(key)
        info[key]["chunks"] += 1
        info[key]["chars"] += int(c.get("chars") or len(c.get("text", "")))

    chapters = []
    idx = 0
    for key in order:
        ch = info[key]
        if not ch["title"]:
            continue  # 无标题的前言/附录块不单独成章，出卡时留父牌组
        idx += 1
        est = max(0, round(ch["chars"] / 1000.0 * 3.5))
        chapters.append({"idx": idx, "title": ch["title"], "chunks": ch["chunks"],
                         "chars": ch["chars"], "est_cards": est,
                         "substantive": ch["chars"] >= min_chars,
                         "first_chunk_id": ch["first_chunk_id"]})

    substantive = [c for c in chapters if c["substantive"]]
    rich = [c for c in substantive if c["est_cards"] >= min_cards]
    toc = detect_toc(chunks)
    reasons = []
    if len(substantive) < min_chapters:
        recommend = False
        reasons.append("实质章节仅 %d 个（阈值 %d），单牌组更合适" % (len(substantive), min_chapters))
    elif len(rich) < max(1, round(len(substantive) * 0.6)):
        recommend = False
        reasons.append("多数章节预估不足 %d 张卡，拆子牌组容易碎片化" % min_cards)
    else:
        recommend = True
        reasons.append("共 %d 个实质章节，其中 %d 个预估 ≥%d 张卡，适合按章建子牌组"
                       % (len(substantive), len(rich), min_cards))
    if toc:
        reasons.append("原文检测到目录/章节列表，章节边界明确")
    result = {"level": level, "toc_detected": toc,
              "chapter_count": len(chapters), "substantive_count": len(substantive),
              "thresholds": {"min_chapters": min_chapters, "min_cards_per_chapter": min_cards,
                             "min_chars": min_chars, "rich_ratio": 0.6},
              "recommend_subdeck": recommend, "reasons": reasons, "chapters": chapters}
    # 单篇长文（网页/公众号最常见的形态）：第 1 级只有文章标题，章节在第 2 级
    # 不自动改默认值（旧流程不变），只把「下一层能看到几节」告诉人
    if level == 1 and len(chapters) <= 1:
        deeper = analyze_chapters(chunks, level + 1, min_chapters, min_cards, min_chars)
        if deeper["chapter_count"] > 1:
            reasons.append("第 1 级只有文档标题；用 --heading-level %d 能看到 %d 个小节"
                           "（实质 %d 个），长文按节拆子牌组请先看这一级"
                           % (level + 1, deeper["chapter_count"], deeper["substantive_count"]))
            result["deeper"] = {"level": level + 1,
                                "chapter_count": deeper["chapter_count"],
                                "substantive_count": deeper["substantive_count"],
                                "recommend_subdeck": deeper["recommend_subdeck"]}
    return result


def sanitize_deck_title(title):
    """清洗章节标题里会破坏 Anki 牌组层级/文件名的字符（不动父牌组名）。"""
    t = (title or "").strip()
    t = t.replace("::", "：").replace("/", "／").replace("\\", "＼")
    t = t.replace(":", "：")
    t = re.sub(r'[*?"<>|]', "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:40]


def render_deck_name(template, parent, idx, title):
    """渲染子牌组全名；占位符 {parent} {idx} {title}，idx 按两位序号。

    章节标题本身已带序号（如「01 需求落地」「2. 数据模型」）时先剥掉，
    否则会渲染成「01 01 需求落地」这种重复序号。
    """
    title = sanitize_deck_title(title)
    m = re.match(r"^(\d{1,2})\s*(?:[.、)）]\s*|\s+)", title)
    if m and int(m.group(1)) == idx:
        title = title[m.end():].strip() or title
    name = (template or "{parent}::{idx:02d} {title}")
    name = name.replace("{parent}", parent).replace("{title}", title)
    name = name.replace("{idx:02d}", "%02d" % idx).replace("{idx}", str(idx))
    name = re.sub(r"\s+", " ", name).strip()
    return name[:80]


def cmd_chapters(args):
    data = json.load(open(args.chunks, encoding="utf-8"))
    chunks = data.get("chunks") or []
    if not chunks:
        raise SystemExit("chunks.json 为空，先跑 ingest_source.py")
    report = analyze_chapters(chunks, level=args.heading_level,
                              min_chapters=args.min_chapters,
                              min_cards=args.min_cards)
    report["source"] = args.chunks
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "chapters.json"), "w", encoding="utf-8") as f:
            f.write(text)
        lines = ["# 章节结构与子牌组建议", "",
                 "- 检测到目录：%s" % ("是" if report["toc_detected"] else "否"),
                 "- 章节数：%d（实质章节 %d）" % (report["chapter_count"], report["substantive_count"]),
                 "- 建议拆子牌组：**%s**" % ("是" if report["recommend_subdeck"] else "否"), ""]
        lines += ["理由：" + r for r in report["reasons"]]
        lines += ["", "| # | 章节 | 块数 | 字数 | 预估卡量 |", "|---|---|---|---|---|"]
        for ch in report["chapters"]:
            lines.append("| %d | %s | %d | %d | ~%d |" % (
                ch["idx"], ch["title"].replace("|", "\\|"), ch["chunks"], ch["chars"], ch["est_cards"]))
        lines += ["", "确认拆分后在 `plan_cards.py merge` 加：`--subdeck chapter`（可配 "
                      "`--subdeck-level` / `--deck-template`）。"]
        with open(os.path.join(args.out, "chapters.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    print(text)


def anchors_of(text):
    hits = []
    for name, rx in ANCHORS:
        if rx.search(text):
            hits.append(name)
    return hits


def image_meta(path):
    """(宽, 高, 体积KB)；Pillow 缺失时只给体积。"""
    try:
        size_kb = os.path.getsize(path) / 1024.0
    except OSError:
        return None
    w = h = 0
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
    except Exception:
        pass
    return w, h, size_kb


def image_note(w, h, kb):
    """一句话提示：这张图值不值得挂卡。"""
    if w and h:
        if w < 200 or h < 120:
            return "疑似图标/表情，通常不挂"
        if max(w, h) / max(1, min(w, h)) > 6:
            return "超宽条幅（多为截图里的表头/分割），挂卡前先裁"
        if h / w > 2.2:
            return "竖长图，手机端要缩放，建议裁到重点区"
        if min(w, h) >= 400:
            return "大图，适合挂卡"
        return "小图（贴边截图/局部），确认字够大再挂"
    if kb < 20:
        return "体积很小，可能是图标，确认后再挂"
    return ""


def media_matches(path, text):
    """ingest 会把图改名成「文档KEY-原名」，正文里引用的还是原名。"""
    base = os.path.basename(path)
    cands = {base}
    if "-" in base:
        cands.add(base.split("-", 1)[1])
    return any(("media/" + c) in text or c in text for c in cands if c)


def cmd_split(args):
    data = json.load(open(args.chunks, encoding="utf-8"))
    chunks = data["chunks"]
    if not chunks:
        raise SystemExit("chunks.json 为空，先跑 ingest_source.py")

    total_chars = sum(c["chars"] for c in chunks)
    per1k = args.per_1k
    est = max(1, int(total_chars / 1000 * 3.5))
    if args.max_cards and args.max_cards < est:
        est = args.max_cards
    cards_budget = max(3, int(est * min(1.0, args.budget_chars / max(1, total_chars)) * len(chunks) / len(chunks)))

    parts, cur, cur_chars = [], [], 0
    if getattr(args, "by_page", False):
        # 一页一批：抓站点/教程多页合抓时，每页就是一个写作单元，
        # 避免按字数切后「循环结构」的各种块被摊到不同 part 里
        for c in chunks:
            if cur and c.get("rel") != cur[-1].get("rel"):
                parts.append(cur)
                cur = []
            cur.append(c)
        if cur:
            parts.append(cur)
    else:
        for c in chunks:
            if cur and cur_chars + c["chars"] > args.budget_chars:
                parts.append(cur)
                cur, cur_chars = [], 0
            cur.append(c)
            cur_chars += c["chars"]
        if cur:
            parts.append(cur)

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(os.path.join(args.out, "atoms"), exist_ok=True)
    topic = args.topic or os.path.splitext(os.path.basename(args.chunks))[0]
    media_by_rel = {}
    for f in data.get("files", []):
        media_by_rel.setdefault(f.get("rel", ""), []).extend(f.get("media") or [])
    index = []
    for i, part in enumerate(parts, 1):
        pid = "%02d" % i
        share = sum(c["chars"] for c in part) / max(1, total_chars)
        budget_cards = max(1, round(est * share))
        md = [PROMPT_RULES.format(part=pid, mix=args.type_mix, per1k=args.per_1k,
                                  budget_cards=budget_cards,
                                  atoms_out="atoms/part-%s.json" % pid)]
        for c in part:
            head = " > ".join(c["heading"]) or "（无标题）"
            loc = c["loc"]
            where = ""
            if loc.get("line_start"):
                where = "行 %s–%s" % (loc["line_start"], loc.get("line_end", "?"))
            elif loc.get("page"):
                where = "第 %s 页" % loc["page"]
            md.append("### %s ｜ %s ｜ %s" % (c["id"], head, where or c["rel"]))
            md.append("")
            md.append("候选锚点：%s" % ("、".join(anchors_of(c["text"])) or "无"))
            md.append("")
            md.append("```text")
            md.append(c["text"])
            md.append("```")
            md.append("")
        part_media = []
        for c in part:
            for m in media_by_rel.get(c["rel"], []):
                if m not in part_media:
                    part_media.append(m)
        # 哪张图出现在哪些块：同一张图可能跨块复用，挂卡前先看上下文
        media_chunks = {}
        for c in part:
            for m in media_by_rel.get(c["rel"], []):
                if media_matches(m, c["text"]):
                    media_chunks.setdefault(m, [])
                    if c["id"] not in media_chunks[m]:
                        media_chunks[m].append(c["id"])
        if part_media:
            md += ["## 本批可用配图（按需选用，非必配）", "",
                   "共 %d 张，全部来自本批原文；不用就忽略。" % len(part_media),
                   "格式：`路径` ｜ 像素 ｜ 体积 ｜ 出现在哪些块 ｜ 提示", ""]
            for m in part_media[:60]:
                meta = image_meta(m)
                dims = "%d×%d" % (meta[0], meta[1]) if meta and meta[0] else "尺寸未知"
                kb = "%.0fKB" % meta[2] if meta else "?"
                where = ",".join(media_chunks.get(m, [])) or "未在正文定位"
                tail = image_note(*meta) if meta else ""
                md.append("- `%s` ｜ %s ｜ %s ｜ %s ｜ %s" % (m, dims, kb, where, tail or "—"))
            if len(part_media) > 60:
                md.append("- …其余 %d 张见 `ingest/media/`" % (len(part_media) - 60))
            md.append("")
            json_media = [{"path": m,
                           "dims": ("%d×%d" % (image_meta(m)[0], image_meta(m)[1])
                                    if image_meta(m) and image_meta(m)[0] else ""),
                           "chunks": media_chunks.get(m, [])} for m in part_media]
        open(os.path.join(args.out, "part-%s.md" % pid), "w", encoding="utf-8").write("\n".join(md))
        tmpl = {"part": pid, "topic": topic, "type_mix": args.type_mix,
                "chunk_ids": [c["id"] for c in part], "budget_cards": budget_cards,
                "media": part_media, "atoms": []}
        if part_media:
            tmpl["media_meta"] = json_media
        json.dump(tmpl, open(os.path.join(args.out, "part-%s.json" % pid), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        index.append({"part": pid, "chunks": len(part), "chars": sum(c["chars"] for c in part),
                      "budget_cards": budget_cards})

    json.dump({"topic": topic, "chunks": len(chunks), "chars": total_chars,
               "est_cards": est, "parts": index, "per_1k": args.per_1k,
               "type_mix": args.type_mix, "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M")},
              open(os.path.join(args.out, "split-index.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(json.dumps({"parts": index, "est_cards": est, "chars": total_chars,
                      "out": args.out}, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- merge

def load_atoms(patterns):
    files = []
    for p in patterns:
        files += glob.glob(p)
    atoms, seen = [], []
    for f in sorted(set(files)):
        try:
            data = json.load(open(f, encoding="utf-8"))
        except Exception as e:
            raise SystemExit("atoms 解析失败 %s：%s" % (f, e))
        for a in data.get("atoms", []):
            a["_src_file"] = os.path.basename(f)
            key = norm(a.get("front") or a.get("text"))
            if not key:
                continue
            dup = None
            for prev_key, prev in seen:
                if prev_key == key or SequenceMatcher(None, prev_key, key).ratio() >= 0.86:
                    dup = prev
                    break
            if dup:
                dup.setdefault("_dups", []).append(a)
                continue
            seen.append((key, a))
            atoms.append(a)
    return atoms


def build_card(a, chunk, gen_at, deck_default_cat, doc_titles=(), files_meta=None):
    typ = a.get("type") or "qa"
    if typ not in TYPES:
        typ = "qa"
    cat = a.get("category") or deck_default_cat or "未分类"
    heads = chunk.get("heading") or []
    # 文档级标题（只有一个层级的那种 H1）不进出处：单篇长文档的第一级就是文章标题，
    # 带上它信息条会被撑爆，而且对「回查原文哪一节」没有增量信息
    if len(heads) > 1 and heads[0] in doc_titles:
        heads = heads[1:]
    # 取最后两级，但从最深一级往上拼、总长压到 42 字内
    head = ""
    for h in reversed(heads):
        cand = h if not head else h + " > " + head
        if head and len(cand) > 42:
            break
        head = cand
    src = "%s §%s" % (chunk["rel"], head) if head else chunk["rel"]
    # 元信息在 ingest 里写在文件级记录上（chunks.json 的 files[].meta），
    # 旧代码只读 chunk["meta"]，导致「原文地址」永远拼不进出处。
    meta = (files_meta or {}).get(chunk["rel"]) or (chunk.get("meta") or {})
    if meta.get("原文地址"):
        src += "（原文：%s）" % meta["原文地址"]
    card = {"type": typ, "category": cat, "source": src, "generated_at": gen_at,
            "tags": a.get("tags") or [],
            "level": a.get("level") or "L2", "chunk_id": a.get("chunk_id"),
            "chunks": a.get("chunks") or ([a.get("chunk_id")] if a.get("chunk_id") else []),
            "summary": a.get("summary") or "", "concept": a.get("concept") or "",
            "links": a.get("links") or [],
            # 子牌组覆盖：deck=完整牌组名（最高优先），chapter=按章节标题匹配
            "deck": (a.get("deck") or "").strip(),
            "chapter": (a.get("chapter") or "").strip()}
    # 代码解读轨道：原子可自带代码出处（file:line）与结构化 refs，覆盖 chunk 来源
    if a.get("source"):
        card["source"] = a["source"]
    if a.get("refs"):
        card["refs"] = a["refs"]
    # 解读层字段：原文/转述/我的判断分层、知识点类型、事实条目 id、图片来源。
    # 代码示例卡：code=真实片段、code_ref=file:start-end、code_notes=逐行注释、code_lang=语言。
    # 有才写——不带这些字段的旧 atoms 产出的 cards.json 与改动前逐字段一致。
    for key in ("layer", "kpoint", "claim", "image_origin",
                "code", "code_lang", "code_ref", "code_notes"):
        val = a.get(key)
        if val:
            card[key] = val
    if typ == "cloze":
        card["text"] = a.get("text", "")
        card["extra"] = a.get("extra", "")
        card["front"] = plain(card["text"])
        card["back"] = plain(card["extra"])
        # 填空卡也支持配图（build_apkg 渲染到 Extra 答案面），需透传
        card["image"] = a.get("image", "")
        card["image_caption"] = a.get("image_caption", "")
    else:
        card["front"] = a.get("front", "")
        card["back"] = a.get("back", "")
        card["image"] = a.get("image", "")
        card["image_caption"] = a.get("image_caption", "")
    return card


def write_cornell(path, cards, chunks_by_id, title):
    lines = ["# %s · 康奈尔笔记" % title, "",
             "> 线索栏＝卡正面，笔记区＝判据，总结栏＝一句话。每行对应一张 Anki 卡（行尾 K 编号）。", ""]
    cur_head = None
    lines += ["| 线索（正面） | 笔记（判据） | 总结 | K |", "|---|---|---|---|"]
    for c in cards:
        head = " > ".join(chunks_by_id.get(c["chunk_id"], {}).get("heading") or []) or "未分章"
        if head != cur_head:
            cur_head = head
            lines += ["", "**%s**" % head, ""]
        q = plain(c["front"]).replace("|", "\\|").replace("\n", "<br>")
        a = plain(c["back"]).replace("|", "\\|").replace("\n", "<br>")
        s = (c.get("summary") or "").replace("|", "\\|")
        lines.append("| %s | %s | %s | %s |" % (q, a, s, c.get("kid", "")))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write("\n".join(lines))


def write_obsidian(out_dir, topic, cards, chunks_by_id, files_meta, gen_at, vault=None):
    """source-<doc>.md + <概念>.md + index/log 片段。"""
    base = os.path.join(vault, topic) if vault else os.path.join(out_dir, "obsidian")
    os.makedirs(base, exist_ok=True)
    written = []
    by_file = {}
    for c in cards:
        by_file.setdefault(chunks_by_id[c["chunk_id"]]["rel"], []).append(c)

    for rel, cs in by_file.items():
        doc = os.path.splitext(os.path.basename(rel))[0]
        name = "source-%s" % doc
        meta = files_meta.get(rel, {})
        lines = ["---", "tags: [source, %s]" % topic, "type: source", 'source: "%s"' % doc,
                 "created: %s" % gen_at]
        # 文章类资料页带上作者与平台，解读稿与卡片出处才能回溯到「谁在什么时候说的」
        if meta.get("作者"):
            lines.append('author: "%s"' % meta["作者"])
        if meta.get("所属平台"):
            lines.append('platform: "%s"' % meta["所属平台"])
        lines += ["---", "", "# %s" % doc, ""]
        if meta.get("原文地址"):
            lines += ["> 原文：%s" % meta["原文地址"], ""]
        for c in cs:
            head = " > ".join(chunks_by_id[c["chunk_id"]].get("heading") or []) or "未分章"
            lines += ["## %s" % head, "",
                      "- %s —— %s" % (plain(c["front"]), plain(c["back"]).replace("\n", "；")),
                      "  来源：[[%s]]" % name, ""]
        p = os.path.join(base, name + ".md")
        open(p, "w", encoding="utf-8").write("\n".join(lines))
        written.append(p)

    concepts = [c for c in cards if c.get("concept")]
    for c in concepts:
        nm = re.sub(r'[\\/:*?"<>|]', "", c["concept"]).strip()
        if not nm:
            continue
        lines = ["---", "tags: [concept, %s]" % topic, "type: concept",
                 'source: "[[source-%s]]"' % os.path.splitext(os.path.basename(
                     chunks_by_id[c["chunk_id"]]["rel"]))[0],
                 "created: %s" % gen_at, "category: %s" % c["category"], "---",
                 "", "# %s" % nm, "",
                 "> [!summary] %s" % (c.get("summary") or plain(c["front"])), "",
                 "## 判据", ""]
        for ln in plain(c["back"]).split("\n"):
            if ln.strip():
                lines.append("- " + ln.strip())
        lines += ["", "## 关联", ""]
        for l in c.get("links") or []:
            lines.append("- [[%s]]" % l)
        lines += ["", "## 出处", "", "- [[source-%s]]" % os.path.splitext(
            os.path.basename(chunks_by_id[c["chunk_id"]]["rel"]))[0], ""]
        open(os.path.join(base, nm + ".md"), "w", encoding="utf-8").write("\n".join(lines))
        written.append(os.path.join(base, nm + ".md"))

    idx = ["# %s · 索引片段" % topic, "", "## 📄 资料摘要 (Sources)", ""]
    for rel in by_file:
        doc = os.path.splitext(os.path.basename(rel))[0]
        idx.append("- [[source-%s]] — %s，%d 张卡" % (doc, rel, len(by_file[rel])))
    if concepts:
        idx += ["", "## 💡 概念 (Concepts)", ""]
        for c in concepts:
            nm = re.sub(r'[\\/:*?"<>|]', "", c["concept"]).strip()
            if nm:
                idx.append("- [[%s]] — %s" % (nm, c.get("summary") or plain(c["front"])))
    p = os.path.join(base, "index.snippet.md")
    open(p, "w", encoding="utf-8").write("\n".join(idx))
    log = ["# 导入日志片段", "",
           "- %s 导入「%s」：%d 份资料、%d 张卡、%d 条概念笔记" % (
               gen_at, topic, len(by_file), len(cards), len(concepts))]
    p2 = os.path.join(base, "log.snippet.md")
    open(p2, "w", encoding="utf-8").write("\n".join(log))
    return base, written


def cmd_merge(args):
    import card_format  # 同目录脚本；提供本机全局默认样式
    import model_shared  # 共享笔记类型：一个样式只用一个问答/填空类型
    style = args.style or card_format.default_style()
    # 笔记类型按「样式」复用，不再按书名/章节新建；显式 --model-id 才覆盖
    qa_model_id, qa_model_name = model_shared.shared_model(style, "qa")
    cloze_model_id, cloze_model_name = model_shared.shared_model(style, "cloze")
    if args.model_id:
        if int(args.model_id) != qa_model_id:
            print("提示：--model-id=%s 覆盖了共享类型 id %s，导入会新建类型" % (args.model_id, qa_model_id),
                  file=sys.stderr)
        qa_model_id = int(args.model_id)
    if args.cloze_model_id:
        if int(args.cloze_model_id) != cloze_model_id:
            print("提示：--cloze-model-id=%s 覆盖了共享类型 id %s，导入会新建类型" % (args.cloze_model_id, cloze_model_id),
                  file=sys.stderr)
        cloze_model_id = int(args.cloze_model_id)
    data = json.load(open(args.chunks, encoding="utf-8"))
    chunks = {c["id"]: c for c in data["chunks"]}
    files_meta = {r["rel"]: r.get("meta") or {} for r in data.get("files", []) if r.get("status") == "ok"}

    atoms = load_atoms(args.atoms)
    if not atoms:
        raise SystemExit("没有可合并的 atoms：%s" % ", ".join(args.atoms))

    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    cards, unknown = [], []
    order = {cid: i for i, cid in enumerate(chunks)}
    # 只有一个层级的标题＝文档标题（H1），不作为出处前缀
    doc_titles = {c["heading"][0] for c in chunks.values() if len(c.get("heading") or []) == 1}
    for a in atoms:
        cid = a.get("chunk_id")
        if cid not in chunks:
            unknown.append(cid)
            continue
        cards.append(build_card(a, chunks[cid], gen_at, args.category, doc_titles, files_meta))
    cards.sort(key=lambda c: order.get(c["chunk_id"], 10 ** 6))
    for i, c in enumerate(cards, 1):
        c["kid"] = "K-%04d" % i

    # 题型分布
    mix = parse_mix(args.type_mix)
    total = len(cards)
    actual = {}
    for c in cards:
        actual[c["type"]] = actual.get(c["type"], 0) + 1
    report = {"generated_at": gen_at, "total": total, "target": mix, "actual": actual,
              "deviation_pp": {k: round(actual.get(k, 0) / total * 100 - mix.get(k, 0), 1) for k in mix},
              "cards_by_type": {t: [c["kid"] for c in cards if c["type"] == t] for t in actual}}

    # coverage
    covered = {c["chunk_id"] for c in cards}
    uncovered = [{"id": cid, "heading": " > ".join(c["heading"]), "chars": c["chars"]}
                 for cid, c in chunks.items() if cid not in covered]
    cov = {"chunks": len(chunks), "chunks_with_cards": len(covered),
           "coverage_rate": round(len(covered) / max(1, len(chunks)), 3),
           "uncovered": uncovered[:40], "unknown_chunk_ids": unknown}

    out = os.path.abspath(args.out)
    gen_dir = os.path.join(out, "gen")
    os.makedirs(gen_dir, exist_ok=True)
    plan_dir = os.path.join(out, "plan")
    os.makedirs(plan_dir, exist_ok=True)

    # ---- 子牌组分配：atoms 显式 deck/chapter 优先；否则按章节层级自动派生 ----
    # 仅在产生子牌组时给卡写 deck；全部留父牌组时不写该字段，
    # 使旧 cards.json 的 guid 计算路径完全不变（重导=更新而非新增）。
    prior_ids = {}
    deck_json_path = os.path.join(gen_dir, "deck.json")
    if os.path.exists(deck_json_path):
        try:
            old_deck_json = json.load(open(deck_json_path, encoding="utf-8"))
            for d in old_deck_json.get("subdecks") or []:
                if isinstance(d, dict) and d.get("name") and d.get("id") is not None:
                    prior_ids[d["name"]] = int(d["id"])
        except (ValueError, OSError):
            pass
    next_subdeck_id = int(args.subdeck_id_start or (args.deck_id + 100))
    used_deck_ids = {int(args.deck_id)} | set(prior_ids.values())
    chap_index, chap_title = {}, {}
    sub_decks, deck_id_by_name, deck_counts = [], {}, {}

    for c in cards:
        explicit_deck = (c.get("deck") or "").strip()
        chapter_hint = (c.get("chapter") or "").strip()
        name = ""
        if explicit_deck:
            if explicit_deck == args.deck or "::" in explicit_deck:
                name = explicit_deck
            else:
                # atoms 里写了短名（如「第3章」），统一挂到父牌组下
                name = "%s::%s" % (args.deck, sanitize_deck_title(explicit_deck))
        elif args.subdeck == "chapter":
            title = chapter_hint or chapter_of(chunks[c["chunk_id"]], args.subdeck_level)
            if title:
                key = norm(title)
                if key not in chap_index:
                    chap_index[key] = len(chap_index) + 1
                    chap_title[key] = title
                name = render_deck_name(args.deck_template, args.deck,
                                       chap_index[key], chap_title[key])
        if not name or name == args.deck:
            c.pop("deck", None)
            c.pop("chapter", None)
            deck_counts[args.deck] = deck_counts.get(args.deck, 0) + 1
            continue

        if name not in deck_id_by_name:
            did = prior_ids.get(name)
            if did is None:
                while next_subdeck_id in used_deck_ids:
                    next_subdeck_id += 1
                did = next_subdeck_id
                next_subdeck_id += 1
            used_deck_ids.add(did)
            deck_id_by_name[name] = did
            sub_decks.append({"id": did, "name": name})
        c["deck"] = name
        c.pop("chapter", None)
        deck_counts[name] = deck_counts.get(name, 0) + 1

    qa_cards = [{k: v for k, v in c.items() if k not in ("kid", "concept", "links", "level")}
                for c in cards if c["type"] != "cloze"]
    cloze_cards = [{k: v for k, v in c.items() if k not in ("kid", "concept", "links", "level")}
                   for c in cards if c["type"] == "cloze"]
    cfg = {
        "title": "%s · 卡片总表" % args.deck,
        "deck": args.deck,
        "deck_id": args.deck_id,
        "style": style,
        "type_mix": args.type_mix,
        "category": args.category,
        "model": {"name": qa_model_name, "id": qa_model_id, "fields": ["正面", "背面"]},
        "cloze_model": {"name": cloze_model_name, "id": cloze_model_id, "fields": ["Text", "Extra"]},
        "stamp_time": True,
        "generated_at": gen_at,
        "cards": qa_cards + cloze_cards,
    }
    if sub_decks:
        cfg["decks"] = sub_decks
    json.dump(cfg, open(os.path.join(gen_dir, "cards.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    deck_meta = {"deck": args.deck, "deck_id": args.deck_id, "model_id": qa_model_id,
                 "cloze_model_id": cloze_model_id, "model_name": qa_model_name,
                 "cloze_model_name": cloze_model_name, "style": style,
                 "type_mix": args.type_mix, "category": args.category, "generated_at": gen_at}
    if sub_decks:
        deck_meta["subdecks"] = sub_decks
        deck_meta["cards_by_deck"] = deck_counts
    json.dump(deck_meta, open(os.path.join(gen_dir, "deck.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    json.dump(report, open(os.path.join(plan_dir, "type-mix-report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    cov["cards_by_deck"] = deck_counts
    json.dump(cov, open(os.path.join(plan_dir, "coverage.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    notes = []
    if args.notes in ("both", "cornell"):
        for rel in sorted({chunks[c["chunk_id"]]["rel"] for c in cards}):
            doc = os.path.splitext(os.path.basename(rel))[0]
            path = os.path.join(out, "notes", "康奈尔", doc + ".md")
            write_cornell(path, [c for c in cards if chunks[c["chunk_id"]]["rel"] == rel],
                          chunks, doc)
            notes.append(path)
    obs = None
    if args.notes in ("both", "obsidian"):
        obs, written = write_obsidian(out, args.deck, cards, chunks, files_meta, gen_at, args.vault)
        notes += written

    print(json.dumps({"cards": total, "actual": actual, "deviation_pp": report["deviation_pp"],
                      "coverage": cov["coverage_rate"], "notes": len(notes),
                      "subdecks": sub_decks, "cards_by_deck": deck_counts,
                      "cards_json": os.path.join(gen_dir, "cards.json"),
                      "obsidian": obs}, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("split")
    sp.add_argument("--chunks", required=True)
    sp.add_argument("--out", required=True)
    sp.add_argument("--topic", default=None)
    sp.add_argument("--per-1k", dest="per_1k", default="3-6")
    sp.add_argument("--max-cards", dest="max_cards", type=int, default=0)
    sp.add_argument("--budget-chars", dest="budget_chars", type=int, default=4000)
    sp.add_argument("--by-page", dest="by_page", action="store_true",
                    help="按原文件（网页/章节）分 part，一页一批；多页合抓时优先用")
    sp.add_argument("--type-mix", dest="type_mix", default="qa:65,cloze:25,judge:5,mcq:5")

    cp = sub.add_parser("chapters", help="检测目录/章节结构，给出是否拆子牌组的建议")
    cp.add_argument("--chunks", required=True)
    cp.add_argument("--out", default=None, help="给了就写 chapters.json/chapters.md 到该目录（通常是 plan/）")
    cp.add_argument("--heading-level", dest="heading_level", type=int, default=1,
                    help="用标题栈第几级作为章（默认 1）")
    cp.add_argument("--min-chapters", dest="min_chapters", type=int, default=3)
    cp.add_argument("--min-cards", dest="min_cards", type=int, default=6,
                    help="单章预估卡量达到该值视为适合独立子牌组")

    mg = sub.add_parser("merge")
    mg.add_argument("--chunks", required=True)
    mg.add_argument("--atoms", nargs="+", required=True)
    mg.add_argument("--out", required=True)
    mg.add_argument("--deck", required=True)
    mg.add_argument("--deck-id", dest="deck_id", type=int, default=1800000000201)
    mg.add_argument("--model-id", dest="model_id", type=int, default=None,
                    help="通常不用传：默认按样式复用共享类型（scripts/model_shared.py）；"
                         "传了会覆盖共享 id 并在导入时新建类型")
    mg.add_argument("--cloze-model-id", dest="cloze_model_id", type=int, default=None,
                    help="同上，填空题的共享类型 id，一般不用传")
    mg.add_argument("--category", default="")
    mg.add_argument("--style", default=None,
                    help="显示样式：classic/paper/cornell/code/dark；不传取本机全局 config.json（默认 paper）")
    mg.add_argument("--type-mix", dest="type_mix", default="qa:65,cloze:25,judge:5,mcq:5")
    mg.add_argument("--notes", choices=["both", "cornell", "obsidian", "none"], default="both")
    mg.add_argument("--vault", default=None)
    mg.add_argument("--stamp-time", dest="stamp_time", action="store_true", default=True)
    mg.add_argument("--subdeck", choices=["none", "chapter"], default="none",
                    help="chapter=按章节标题自动建 `父牌组::序号 章名` 子牌组；none=单牌组（默认）")
    mg.add_argument("--subdeck-level", dest="subdeck_level", type=int, default=1,
                    help="用标题栈第几级作为子牌组名（默认 1）")
    mg.add_argument("--deck-template", dest="deck_template",
                    default="{parent}::{idx:02d} {title}",
                    help="子牌组全名模板，占位符 {parent} {idx} {title}")
    mg.add_argument("--subdeck-id-start", dest="subdeck_id_start", type=int, default=0,
                    help="子牌组起始 deck id；默认 deck_id+100，已分配 id 以 gen/deck.json 为准")

    args = ap.parse_args()
    if args.cmd == "split":
        cmd_split(args)
    elif args.cmd == "chapters":
        cmd_chapters(args)
    else:
        cmd_merge(args)


if __name__ == "__main__":
    main()
