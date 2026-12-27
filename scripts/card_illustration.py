#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""card_illustration.py —— 专题总结图（必做，默认本地非 AI）+ 按需单卡配图：topic / render / diagram / attach

目标：每次生成 Anki 笔记，至少有一条笔记带一张「专题总结图」，让学习者一眼看懂当前专题是什么；
其余配图仍按需，不要求每张卡都有图。**AI 绘图配额：每专题最多 1 张，且只允许用于专题总结图**
（显式 `topic --provider ai` 才消耗 1 次积分；config.json illustration.ai_policy=topic-only）；
单卡配图一律 0 积分本地/原文图：draw.io 纸感图、archify 结构图、Pillow 兜底，禁止单卡 AI 绘图。

1. 专题总结图（每次必做，默认本地非 AI：一条命令出图并写回）：
   python3 scripts/card_illustration.py topic --atoms OUT/plan/atoms/part-*.json
   # 或 --cards OUT/gen/cards.json；draw.io 优先（留 .drawio 源文件）、失败降级 Pillow；
   # 写回 image_origin=self、image_scope=topic、图注以「专题图：」开头且含「（自绘）」
   # 手工定板块：--outline outline.json；显式走 AI（唯一出口，1 张/专题）：
   #   --provider ai → 出 topic-prompt.md/topic-spec.json → AI 出图到 items[0].out →
   #   attach --spec OUT/figs/illustrations/topic-spec.json（写回 image_origin=ai）

2. 按需单卡图（0 积分，禁止 AI）：
   python3 scripts/card_illustration.py diagram --atoms OUT/plan/atoms/part-01.json \
       --point-id <id> --type workflow --spec wf.json
   # archify 结构图（workflow/sequence/architecture/tree/lifecycle 紧凑 spec；erd/class/dataflow/timeline 透传 candidate）
   python3 scripts/card_illustration.py render --cards OUT/gen/cards.json --point-id <id> --provider drawio
   # 纸感单卡主题图（drawio/auto/pillow），写回 image_origin=self

3. 已停用：`spec`（单卡 AI 文生图清单）直接报错退出；`attach --origin ai` 写回单卡会被拒绝。

口径：
- 专题总结图（必做）：每次生成一个专题至少 1 条笔记带专题总结图（image_scope=topic，
  image_origin=self 本地绘制（默认）或 ai（AI 专题总结图，每专题最多 1 张），图注「专题图：」开头；self 还须含「自绘」），
  挂在一条已有笔记上，不新建总览卡；
- 按需配图：只给结构、流程、对比、空间关系等真正需要图解的卡配图；简单定义/命令/数值卡可不配；
- 每张卡一张主题图，画面围绕卡片主题（正面问题/陈述，或 concept），不写答案要点，避免正面剧透；
- 填空卡配图显示在答案面，可适度强化答案；
- 已有且文件存在的配图默认保留（加 --force 才重画）；
- 写回前自动备份 <目标>.before-illustration.json；图默认存 figs/illustrations/；
- 生成后在 manifest.json 留档，供复盘与重生成。
"""

import argparse
import glob
import hashlib
import html
import json
import math
import os
import re
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import card_format as cf  # noqa: E402  config.json 配图 AI 策略
import diagram_render as dr  # noqa: E402  非 AI 确定性绘图后端（draw.io / archify / Pillow 兜底）

TYPE_LABEL = {"qa": "问答", "cloze": "填空", "judge": "判断",
              "mcq": "选择", "code": "代码", "img": "看图"}
KPOINT_LABEL = {
    "claim": "主张", "chain": "论证链", "concept": "概念", "case": "案例",
    "premise": "前提假设", "bound": "边界", "def": "定义", "mech": "机制",
    "cmp": "对比", "flow": "流程", "num": "数值", "pit": "易错", "code": "代码",
}
STOP_IDENT = {"the", "and", "for", "with", "this", "that", "www", "http", "https",
              "html", "css", "json", "src", "div", "span", "class", "true", "false"}
STOP_CLAUSES = {"是什么", "为什么", "怎么做", "会怎样", "有哪些", "指的是什么", "哪一项",
                "这段", "这个", "图中", "关于", "下面", "下列"}

THEMES = {
    "paper": {
        "bg": "#FBF8F1", "ink": "#1B2A41", "muted": "#7A6A50", "line": "#B9A88C",
        "node": "#FFFDF7", "root": "#E8E2D2", "accent": "#EFE7D6",
        "center": "#DCE6F5", "center_line": "#9DB2CE", "bulb": "#F4D98B",
        "dot": "#EFE9DC", "border": "#E3DAC8",
    },
    "classic": {
        "bg": "#FFFFFF", "ink": "#16233A", "muted": "#5B7392", "line": "#9DB2CE",
        "node": "#F7FAFF", "root": "#DCE6F5", "accent": "#E8F0FB",
        "center": "#DCE6F5", "center_line": "#7E99BC", "bulb": "#F4D98B",
        "dot": "#EDF2F9", "border": "#D8E2EF",
    },
}

FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    # Windows 中文字体候选（不存在则自动跳过）
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simkai.ttf",
    r"C:\Windows\Fonts\Deng.ttf",
]

CLOZE_RE = re.compile(r"\{\{c\d+::(.*?)\}\}", re.S)


# ---------------------------------------------------------------- 文本与卡片主题

def plain(s):
    """HTML → 纯文本（保留 <pre> 内容，去标签）。"""
    s = s or ""
    s = re.sub(r"(?is)<pre[^>]*>(.*?)</pre>",
               lambda m: "\n" + re.sub(r"<[^>]+>", "", m.group(1)) + "\n", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</li>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def trim(s, limit):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if len(s) <= limit:
        return s
    return s[:max(1, limit - 1)].rstrip() + "…"


def first_line(s):
    for ln in str(s or "").splitlines():
        if ln.strip():
            return ln.strip()
    return str(s or "").strip()


def split_mcq(text):
    """返回 (题干, 选项行)。选项行形如 A. / B、/ C："""
    text = text or ""
    m = re.search(r"(?m)^\s*[A-DＡ-Ｄ]\s*[.、．:：)）]", text)
    if not m:
        return text.strip(), []
    opt_text = text[m.start():]
    opts = [ln.strip() for ln in opt_text.splitlines() if ln.strip()]
    return text[:m.start()].strip(), opts


def cloze_filled(text):
    return CLOZE_RE.sub(lambda m: m.group(1), text or "")


def card_view(rec):
    """把 cards.json 的卡或 atoms 里的原子统一成主题视图。"""
    typ = rec.get("type") or "qa"
    category = re.sub(r"\s+", " ", str(rec.get("category") or "")).strip()
    concept = re.sub(r"\s+", " ", str(rec.get("concept") or "")).strip()
    answer = ""
    if typ == "cloze":
        raw_text = rec.get("text") or ""
        m = CLOZE_RE.search(raw_text)
        if m:
            answer = plain(m.group(1))
        topic_text = plain(cloze_filled(raw_text))
        question = first_line(topic_text) or topic_text
    else:
        raw_text = rec.get("front") or ""
        front = plain(raw_text)
        if typ == "mcq":
            stem, _ = split_mcq(front)
            question = stem or front
        else:
            question = front
        topic_text = question
    if concept:
        title = trim(concept, 24)
    else:
        base = first_line(topic_text).rstrip("？?。；;，,")
        title = trim(base, 26)
    if not title:
        title = category or "知识主题"
    return {
        "type": typ,
        "type_label": TYPE_LABEL.get(typ, "知识"),
        "category": category,
        "concept": concept,
        "title": title,
        "question": trim(re.sub(r"\s+", " ", question), 110),
        "answer": answer,
        "raw": raw_text,
    }


def extract_terms(raw, question):
    """只从正面/问题里取主题词，绝不从 back/extra 取，避免正面配图剧透答案。"""
    out = []

    def add(s):
        s = re.sub(r"\s+", " ", str(s or "")).strip(" 。；;，,")
        if 2 <= len(s) <= 14 and s not in out:
            out.append(s)

    for m in re.finditer(r"[「“《\"]([^」”》\"\n]{2,14})[」”》\"]", raw or ""):
        add(m.group(1))
    for m in re.finditer(r"(?is)<code[^>]*>(.*?)</code>", raw or ""):
        add(plain(m.group(1)))
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9_.+/\-]{2,}", plain(raw)):
        tok = m.group(0)
        if tok.lower() not in STOP_IDENT:
            add(tok)
    for part in re.split(r"[，。？?！!；;：:、（）()\s]+", question or ""):
        p = part.strip()
        if not p or p in STOP_CLAUSES:
            continue
        p = re.sub(r"^(为什么|为何|怎么|怎样|如何|什么|哪些|哪一项|这段|这个|图中|关于|下列)", "", p)
        p = re.sub(r"(是什么|指的是什么|有哪些|怎么做|为什么|会怎样|的含义|的作用)$", "", p)
        p = p.strip(" 的")
        if 2 <= len(p) <= 12 and p not in STOP_CLAUSES:
            add(p)
    return out


def branch_items(rec, view):
    """主题图的分支（2–4 个短标签），只取主题信息，不取答案。"""
    items = []

    def add(tag, value):
        value = re.sub(r"\s+", " ", str(value or "")).strip()
        if not value:
            return
        value = trim(value, 14)
        key = value.lower()
        if any(x["value"].lower() == key for x in items):
            return
        items.append({"tag": tag, "value": value})

    if view["category"]:
        add("分类", view["category"])
    if view["concept"] and view["concept"] != view["title"]:
        add("概念", view["concept"])
    for link in rec.get("links") or []:
        add("关联", link)
        if len(items) >= 4:
            break
    for tag in rec.get("tags") or []:
        add("标签", tag)
        if len(items) >= 4:
            break
    for term in extract_terms(view["raw"], view["question"]):
        add("术语", term)
        if len(items) >= 4:
            break
    kp = rec.get("kpoint")
    if kp in KPOINT_LABEL and len(items) < 4:
        add("考点", KPOINT_LABEL[kp])
    if len(items) < 3:
        add("题型", view["type_label"])
    if len(items) < 2:
        add("提示", "回忆核心判据")
    return items[:4]


def fingerprint(rec):
    keys = ("type", "front", "back", "text", "extra", "category", "concept",
            "links", "tags", "code", "kpoint")
    payload = {k: rec.get(k) for k in keys if rec.get(k) not in (None, "", [], {})}
    return hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True)
                        .encode("utf-8")).hexdigest()[:8]


def build_caption(title, origin="ai"):
    if origin == "self":
        return "自绘：主题图「%s」，先看中心概念与分支关系" % title
    return "主题图：%s——先看中心概念与分支关系" % title


def build_prompt(view, branches, width, height):
    labels = "、".join("「%s」" % b["value"] for b in branches[:4])
    if view["type"] == "cloze":
        side = ("这张填空题的配图显示在答案面（Extra），可适度强化答案「%s」的记忆，"
                "但主体仍是主题结构，不要变成文字抄写。" % (view["answer"] or view["title"]))
    else:
        side = ("这张卡的配图显示在正面：只表现主题与概念关系，"
                "绝对不要写出题目答案、结论或判据要点，避免剧透。")
    lines = [
        "请为一张 Anki 学习卡生成「主题说明配图」：它是解释当前主题的知识示意图，不是装饰插画，也不是书页/截图翻拍。",
        "",
        "【主题】%s" % view["title"],
        "【题型与分类】%s%s" % (view["type_label"],
                             (" · " + view["category"]) if view["category"] else ""),
        "【卡面问题/陈述】%s" % (view["question"] or view["title"]),
        "【画面结构】围绕主题画 2–4 个简洁的概念分支/示意图标，用箭头或连线表达关系；优先出现的短标签：%s。"
        % (labels or "主题"),
        "【视觉风格】扁平化知识信息图，浅米色纸张背景（#FBF8F1），深蓝灰主线条（#1B2A41），"
        "低饱和棕金点缀（#B9A88C），圆角卡片、清晰留白、现代教材插图感，手机缩小后仍清楚。",
        "【构图】%d:%d（建议 %d×%d），横向 4:3；中心突出主题，分支均匀分布在四周，不要拥挤。" % (
            width, height, width, height),
        "【文字】画面只允许出现极少量中文短标签（每处 ≤8 字），用词与上面给出的标签一致；"
        "不要英文长句、不要乱码错字、不要水印、签名或边框文字。",
        "【显示位置】" + side,
        "【禁止】不要添加与主题无关的装饰、真实人物肖像、品牌 logo、真实照片或伪造的文献/书页截图。",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- 目标文件与路径

def safe_name(text, limit=24):
    s = str(text or "").strip()
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f\s]+', "-", s)
    s = re.sub(r"-{2,}", "-", s).strip(".-_")
    return s[:limit] or "topic"


def resolve_glob_args(patterns):
    files = []
    for pat in patterns or []:
        matches = sorted(glob.glob(pat))
        if not matches and os.path.isfile(pat):
            matches = [pat]
        if not matches:
            raise SystemExit("找不到 atoms 文件：%s" % pat)
        for m in matches:
            p = str(Path(m).resolve())
            if p not in files:
                files.append(p)
    return files


def infer_atoms_root(files, explicit=None):
    if explicit:
        return Path(explicit).resolve(), True
    standard = all(Path(f).parent.name == "atoms" and Path(f).parent.parent.name == "plan"
                   for f in files)
    if standard:
        roots = {str(Path(f).parent.parent.parent) for f in files}
        if len(roots) == 1:
            return Path(next(iter(roots))), True
    dirs = {str(Path(f).parent) for f in files}
    root = Path(next(iter(dirs))) if len(dirs) == 1 else Path(os.getcwd())
    return root, False


def select_entries(entries, args):
    pids = set(getattr(args, "point_ids", None) or [])
    kids = set(getattr(args, "kids", None) or [])
    if not pids and not kids:
        return entries
    picked = [e for e in entries
              if (e.get("point_id") in pids) or (e.get("kid") in kids)]
    if not picked:
        raise SystemExit("没有匹配的卡片：point_id=%s kid=%s" % (
            ",".join(sorted(pids)) or "-", ",".join(sorted(kids)) or "-"))
    return picked


def build_context(args):
    """读目标文件，返回 {kind, files, root, standard, entries, containers}。"""
    if getattr(args, "cards", None):
        path = Path(args.cards).resolve()
        if not path.is_file():
            raise SystemExit("找不到 cards.json：%s" % path)
        cfg = json.loads(path.read_text(encoding="utf-8"))
        cards = cfg.get("cards") if isinstance(cfg, dict) else cfg
        if not isinstance(cards, list) or not cards:
            raise SystemExit("cards.json 为空或缺少 cards 数组：%s" % path)
        parent = path.parent
        root = parent.parent if parent.name == "gen" else parent
        entries = []
        for pos, card in enumerate(cards):
            if not isinstance(card, dict):
                continue
            kid = card.get("kid") or "K-%04d" % (pos + 1)
            entries.append({
                "pos": pos, "index": pos + 1, "record": card, "file": str(path),
                "kid": kid, "point_id": str(card.get("point_id") or ""),
                "id": "card:%s" % kid,
            })
        return {"kind": "cards", "files": [str(path)], "root": str(root),
                "standard": True, "all_entries": entries,
                "entries": select_entries(entries, args),
                "containers": {str(path): cfg}}
    files = resolve_glob_args(args.atoms)
    root, standard = infer_atoms_root(files, getattr(args, "root", None))
    entries, containers = [], {}
    for file in files:
        data = json.loads(Path(file).read_text(encoding="utf-8"))
        rows = data.get("atoms") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise SystemExit("%s 需要 atoms 数组或 {\"atoms\": [...]}" % file)
        containers[file] = data
        for pos, atom in enumerate(rows):
            if not isinstance(atom, dict):
                continue
            try:
                rel = Path(file).resolve().relative_to(root.resolve()).as_posix()
            except ValueError:
                rel = os.path.basename(file)
            pid = str(atom.get("point_id") or "")
            aid = "atom:%s#%d" % (rel, pos + 1)
            entries.append({
                "pos": pos, "index": pos + 1, "record": atom, "file": file,
                "kid": str(atom.get("kid") or "K-%04d" % (pos + 1)),
                "point_id": pid, "id": aid, "rel_file": rel,
            })
    return {"kind": "atoms", "files": files, "root": str(root),
            "standard": standard, "all_entries": entries,
            "entries": select_entries(entries, args),
            "containers": containers}


def resolve_out_dir(args, ctx):
    if getattr(args, "out_dir", None):
        return Path(args.out_dir).resolve()
    return Path(ctx["root"]) / "figs" / "illustrations"


def make_image_ref(abs_img, ctx):
    abs_img = os.path.abspath(abs_img)
    if ctx["kind"] == "cards" or ctx.get("standard"):
        rel = os.path.relpath(abs_img, ctx["root"])
        return Path(rel).as_posix()
    return abs_img


def resolve_image_ref(ref, ctx, entry=None):
    ref = str(ref or "").strip()
    if not ref:
        return None
    if os.path.isabs(ref) or re.match(r"^(?:[A-Za-z]:[\\/]|~)", ref):
        p = os.path.abspath(os.path.expanduser(ref))
        return p if os.path.isfile(p) else None
    cands = []
    roots = [ctx.get("root")]
    if entry and entry.get("file"):
        roots.append(os.path.dirname(entry["file"]))
    for root in roots:
        if root:
            cands.append(os.path.join(root, ref))
            # cards.json 在 gen/ 时，媒体常见两种写法：相对 gen 或相对专题根
            cands.append(os.path.join(root, "gen", ref))
    cands.append(os.path.abspath(ref))
    for c in cands:
        if os.path.isfile(c):
            return os.path.abspath(c)
    return None


# ---------------------------------------------------------------- 图片校验与压缩

def image_info(path):
    size = os.path.getsize(path)
    if size < 16:
        raise ValueError("文件为空或过小")
    with open(path, "rb") as fh:
        head = fh.read(16)
    fmt = ""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        fmt = "png"
    elif head.startswith(b"\xff\xd8\xff"):
        fmt = "jpeg"
    elif head[:6] in (b"GIF87a", b"GIF89a"):
        fmt = "gif"
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        fmt = "webp"
    elif head.lstrip().lower().startswith(b"<svg"):
        fmt = "svg"
    else:
        raise ValueError("不是可识别的图片文件（PNG/JPEG/GIF/WebP/SVG）")
    info = {"path": path, "bytes": size, "format": fmt}
    if fmt != "svg":
        try:
            from PIL import Image
            with Image.open(path) as im:
                im.verify()
            with Image.open(path) as im:
                info["width"], info["height"] = im.size
        except ImportError:
            pass
        except Exception as e:
            raise ValueError("图片无法解码：%s" % e)
    return info


def shrink_to_width(path, info, max_width):
    """超宽图片等比缩到 max_width，返回 (new_info, action)。"""
    if not info.get("width") or info["width"] <= max_width:
        return info, ""
    if info.get("format") not in ("png", "jpeg", "webp"):
        return info, ""
    try:
        from PIL import Image
    except ImportError:
        return info, "缺少 Pillow，跳过缩放（当前宽 %spx）" % info["width"]
    with Image.open(path) as im:
        new_h = max(1, int(round(im.height * max_width / float(im.width))))
        if info["format"] == "jpeg" and im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        out = im.resize((max_width, new_h), Image.LANCZOS)
        if info["format"] == "png":
            out.save(path, "PNG", optimize=True)
        elif info["format"] == "webp":
            out.save(path, "WEBP", quality=86, method=6)
        else:
            out.save(path, "JPEG", quality=86, optimize=True)
    return image_info(path), "缩放到宽 %dpx" % max_width


# ---------------------------------------------------------------- Pillow 离线主题图

def _pil():
    try:
        from PIL import Image, ImageDraw, ImageFont
        return Image, ImageDraw, ImageFont
    except ImportError:
        return None


def _load_font(size, bold=False):
    mod = _pil()
    if not mod:
        return None, False
    _, _, ImageFont = mod
    for path in FONT_CANDIDATES:
        if not os.path.exists(path):
            continue
        indexes = [1, 0] if (bold and path.endswith(".ttc")) else [0]
        for idx in indexes:
            try:
                return ImageFont.truetype(path, size, index=idx), True
            except Exception:
                continue
        try:
            return ImageFont.truetype(path, size), True
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size), False
    except Exception:
        return ImageFont.load_default(), False


def _text_w(draw, text, font):
    try:
        return draw.textlength(text, font=font)
    except Exception:
        return font.getlength(text)


def _wrap(draw, text, font, max_width, max_lines=2):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not text:
        return []
    tokens = re.findall(r"[A-Za-z0-9_.+/\-]+|\s+|.", text)
    lines, line = [], ""
    for tk in tokens:
        if tk.isspace():
            if line:
                line += " "
            continue
        cand = line + tk
        if not line or _text_w(draw, cand, font) <= max_width:
            line = cand
        else:
            lines.append(line.rstrip())
            line = tk
            if len(lines) >= max_lines:
                break
    if line and len(lines) < max_lines:
        lines.append(line.rstrip())
    elif line and len(lines) == max_lines:
        # 还有剩余内容：给最后一行加省略号
        last = lines[-1]
        while last and _text_w(draw, last + "…", font) > max_width:
            last = last[:-1]
        if last != lines[-1]:
            lines[-1] = last.rstrip() + "…"
    return lines[:max_lines]


def _fit_title(draw, text, max_width, bold=True):
    for size in (44, 40, 36, 32, 28):
        font, ok = _load_font(size, bold=bold)
        lines = _wrap(draw, text, font, max_width, max_lines=2)
        if lines and (len(lines) < 2 or not lines[-1].endswith("…")):
            return font, lines, ok
    font, ok = _load_font(28, bold=bold)
    return font, _wrap(draw, text, font, max_width, max_lines=2), ok


def _arrow(draw, p0, p1, color, width):
    draw.line([p0, p1], fill=color, width=width)
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    size = 12
    p2 = (p1[0] - size * math.cos(ang - 0.45), p1[1] - size * math.sin(ang - 0.45))
    p3 = (p1[0] - size * math.cos(ang + 0.45), p1[1] - size * math.sin(ang + 0.45))
    draw.polygon([p1, p2, p3], fill=color)


def render_topic_png(view, branches, out_path, width=1200, height=900, theme="paper"):
    """用 Pillow 画一张 paper 风格的主题概念图（离线兜底）。"""
    mod = _pil()
    if not mod:
        raise SystemExit("缺少 Pillow，无法离线渲染主题图；请安装 Pillow（pip install pillow）"
                         "或用 --provider drawio；AI 文生图只允许用于专题总结图（topic --provider ai，每专题最多 1 张）。")
    Image, ImageDraw, _ = mod
    pal = THEMES.get(theme) or THEMES["paper"]
    W, H = int(width), int(height)
    sx, sy = W / 1200.0, H / 900.0
    k = min(sx, sy)

    def X(v):
        return int(round(v * sx))

    def Y(v):
        return int(round(v * sy))

    def S(v):
        return max(1, int(round(v * k)))

    im = Image.new("RGB", (W, H), pal["bg"])
    draw = ImageDraw.Draw(im)
    warnings = []

    # 底纹小点 + 外框
    step = max(24, S(46))
    dot_r = max(1, S(2))
    for gx in range(step // 2, W, step):
        for gy in range(step // 2, H, step):
            draw.ellipse((gx - dot_r, gy - dot_r, gx + dot_r, gy + dot_r), fill=pal["dot"])
    draw.rounded_rectangle((X(18), Y(18), W - X(18), H - Y(18)),
                           radius=S(24), outline=pal["border"], width=max(1, S(2)))

    # 顶部标签
    chip_font, _ = _load_font(S(20), bold=False)
    chip_text = view["type_label"] + (" · " + view["category"] if view["category"] else "")
    chip_text = trim(chip_text, 24)
    chip_w = int(_text_w(draw, chip_text, chip_font)) + S(34)
    draw.rounded_rectangle((X(64), Y(52), X(64) + chip_w, Y(52) + S(40)),
                           radius=S(20), fill=pal["accent"])
    draw.text((X(64) + S(17), Y(52) + S(9)), chip_text, font=chip_font, fill=pal["muted"])
    # 右上角装饰三点
    for i in range(3):
        cx = W - X(80) - i * S(22)
        draw.ellipse((cx - S(5), Y(62), cx + S(5), Y(72)), fill=pal["line"])

    # 标题
    title_font, title_lines, font_ok = _fit_title(draw, view["title"], X(1040), bold=True)
    if not font_ok:
        warnings.append("未找到中文字体，离线主题图可能显示方框；请改用文生图路线或安装中文字体")
    title_y = Y(122)
    line_h = int(getattr(title_font, "size", S(40)) * 1.28)
    for ln in title_lines:
        draw.text((X(64), title_y), ln, font=title_font, fill=pal["ink"])
        title_y += line_h
    draw.rounded_rectangle((X(64), title_y + Y(8), X(64) + S(92), title_y + Y(8) + S(7)),
                           radius=S(3), fill=pal["line"])

    # 题干/陈述（与标题不同才显示）
    sub_y = title_y + Y(28)
    question = view["question"]
    if question and question.rstrip("？?") != view["title"].rstrip("？?…"):
        sub_font, _ = _load_font(S(21), bold=False)
        sub_lines = _wrap(draw, question, sub_font, X(1040), max_lines=2)
        for ln in sub_lines:
            draw.text((X(64), sub_y), ln, font=sub_font, fill=pal["muted"])
            sub_y += int(S(30))
    sub_y += Y(6)

    # 中部主题图：中心灯泡 + 2–4 个分支卡片
    cx, cy = X(600), Y(520)
    r_center = S(58)
    nodes = (branches or [{"tag": "主题", "value": view["title"]}])[:4]
    n = len(nodes)
    bw, bh = S(300), S(108)
    if n >= 4:
        positions = [(X(80), Y(336)), (X(820), Y(336)),
                     (X(80), Y(632)), (X(820), Y(632))]
    elif n == 3:
        positions = [(X(80), Y(346)), (X(820), Y(346)), (X(450), Y(652))]
    elif n == 2:
        positions = [(X(120), Y(430)), (X(780), Y(430))]
    else:
        positions = [(X(450), Y(650))]

    # 连线先画，压在卡片/中心圆下面
    for ix, (nx, ny) in enumerate(positions):
        # 目标锚点：卡片朝向中心的一侧
        bx_mid, by_mid = nx + bw / 2.0, ny + bh / 2.0
        if abs(bx_mid - cx) < bw / 2:  # 正下方卡片
            target = (bx_mid, ny if by_mid > cy else ny + bh)
        else:
            target = (nx + bw if bx_mid < cx else nx, by_mid)
        ang = math.atan2(target[1] - cy, target[0] - cx)
        start = (cx + r_center * math.cos(ang), cy + r_center * math.sin(ang))
        _arrow(draw, start, target, pal["line"], max(2, S(4)))

    # 中心圆与灯泡图标
    draw.ellipse((cx - r_center, cy - r_center, cx + r_center, cy + r_center),
                 fill=pal["center"], outline=pal["center_line"], width=max(2, S(3)))
    bulb_y = cy - S(10)
    bulb_r = S(22)
    draw.ellipse((cx - bulb_r, bulb_y - bulb_r, cx + bulb_r, bulb_y + bulb_r),
                 fill=pal["bulb"], outline=pal["muted"], width=max(1, S(2)))
    draw.rounded_rectangle((cx - S(10), bulb_y + bulb_r - S(2), cx + S(10), bulb_y + bulb_r + S(14)),
                           radius=S(4), fill=pal["root"], outline=pal["muted"], width=max(1, S(2)))
    for deg in (-150, -120, -90, -60, -30):
        rad = math.radians(deg)
        p0 = (cx + (bulb_r + S(6)) * math.cos(rad), bulb_y + (bulb_r + S(6)) * math.sin(rad))
        p1 = (cx + (bulb_r + S(15)) * math.cos(rad), bulb_y + (bulb_r + S(15)) * math.sin(rad))
        draw.line([p0, p1], fill=pal["line"], width=max(2, S(3)))

    # 分支卡片
    tag_font, _ = _load_font(S(18), bold=False)
    val_font, _ = _load_font(S(24), bold=False)
    marks = ["1", "2", "3", "4"]
    for ix, ((nx, ny), node) in enumerate(zip(positions, nodes)):
        draw.rounded_rectangle((nx, ny, nx + bw, ny + bh), radius=S(18),
                               fill=pal["node"], outline=pal["line"], width=max(2, S(2)))
        # 序号圆点
        mr = S(14)
        mx, my = nx + S(24), ny + S(24)
        draw.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=pal["accent"])
        mark_f = _load_font(S(17), bold=True)[0]
        mtxt = marks[ix % 4]
        mw = _text_w(draw, mtxt, mark_f)
        draw.text((mx - mw / 2.0, my - S(11)), mtxt, font=mark_f, fill=pal["muted"])
        draw.text((mx + mr + S(8), ny + S(11)), node.get("tag", ""), font=tag_font, fill=pal["muted"])
        val_lines = _wrap(draw, node.get("value", ""), val_font, bw - S(36), max_lines=2)
        vy = ny + S(46)
        for ln in val_lines:
            draw.text((nx + S(18), vy), ln, font=val_font, fill=pal["ink"])
            vy += int(S(30))

    # 底部细线装饰
    draw.line([(X(64), H - Y(44)), (W - X(64), H - Y(44))],
              fill=pal["border"], width=max(1, S(2)))

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    im.save(out_path, "PNG", optimize=True)
    return {"png": out_path, "width": W, "height": H, "warnings": warnings}


# ---------------------------------------------------------------- 写回与 manifest

def backup_file(path):
    path = Path(path)
    if path.is_file():
        shutil.copy2(str(path), str(path) + ".before-illustration.json")


def write_json_atomic(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def records_of_container(container):
    if isinstance(container, dict):
        return container.get("atoms") if "atoms" in container else container.get("cards")
    return container


def update_manifest(out_dir, entries):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "manifest.json"
    data = {"version": 1, "images": []}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data.get("images"), list):
                data = {"version": 1, "images": []}
        except ValueError:
            data = {"version": 1, "images": []}
    by_id = {x.get("id"): x for x in data["images"] if isinstance(x, dict)}
    for e in entries:
        by_id[e["id"]] = e
    data["version"] = 1
    data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    data["images"] = list(by_id.values())
    write_json_atomic(path, data)
    return str(path)


def overall_ratio(entries):
    total = len(entries)
    have = 0
    for e in entries:
        if e["record"].get("image"):
            have += 1
    return round(have / max(1, total), 3)


# ---------------------------------------------------------------- 专题总结图（必做）

def build_topic_caption(title, origin="ai"):
    """专题总览图图注：AI 版「专题图：…——…」；自绘版标「（自绘）」不冒充 AI。"""
    if origin == "self":
        return "专题图：%s（自绘）——一图看懂本专题的板块与核心概念" % title
    return "专题图：%s——一图看懂本专题的板块与核心概念" % title


def topic_card_label(rec):
    """专题总结图用的单卡短标签：只取正面/概念，填空题保留挖空，绝不读 back/extra。"""
    typ = rec.get("type") or "qa"
    concept = re.sub(r"\s+", " ", str(rec.get("concept") or "")).strip()
    if concept:
        return trim(concept, 18)
    if typ == "cloze":
        raw = rec.get("text") or ""
        base = first_line(plain(CLOZE_RE.sub("【…】", raw)))
    else:
        base = plain(rec.get("front") or "")
        if typ == "mcq":
            base = split_mcq(base)[0] or base
        base = first_line(base)
    base = re.sub(r"\s+", " ", base).strip().rstrip("？?。；;，,")
    return trim(base, 22) or "知识要点"


def topic_profile(title, entries):
    """汇总整个专题的卡片级主题信息（不含 back/extra/summary 等答案面字段）。"""
    recs = [e["record"] for e in entries if isinstance(e.get("record"), dict)]
    total = len(recs)
    types = Counter((r.get("type") or "qa") for r in recs)
    type_mix = "、".join("%s %d" % (TYPE_LABEL.get(k, k), v) for k, v in types.most_common())
    categories, concepts, labels = [], [], []
    for r in recs:
        cat = re.sub(r"\s+", " ", str(r.get("category") or "")).strip()
        if cat and cat not in categories:
            categories.append(cat)
        con = re.sub(r"\s+", " ", str(r.get("concept") or "")).strip()
        if con and con not in concepts and con not in categories:
            concepts.append(con)
        lb = topic_card_label(r)
        if lb and lb not in labels:
            labels.append(lb)
    branches = []
    for src in (categories, concepts, labels):
        for x in src:
            if x not in branches:
                branches.append(x)
            if len(branches) >= 6:
                break
        if len(branches) >= 6:
            break
    if not branches:
        branches = [title]
    sections = categories[:5] if len(categories) >= 2 else []
    if len(sections) < 3:
        for x in concepts + labels:
            if x not in sections:
                sections.append(x)
            if len(sections) >= 5:
                break
    if not sections:
        sections = branches[:5]
    return {
        "topic": title,
        "total": total,
        "type_mix": type_mix or "知识卡",
        "type_counts": dict(types),
        "categories": categories[:8],
        "concepts": concepts[:8],
        "sections": sections[:6],
        "branches": branches[:6],
        "card_labels": labels[:12],
    }


def topic_fingerprint(profile):
    payload = {
        "topic": profile["topic"],
        "type_counts": profile["type_counts"],
        "sections": profile["sections"],
        "branches": profile["branches"],
        "card_labels": profile["card_labels"],
    }
    return hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True)
                        .encode("utf-8")).hexdigest()[:8]


def build_topic_prompt(profile, width, height):
    title = profile["topic"]
    ratio_gcd = math.gcd(int(width), int(height)) or 1
    ratio = "%d:%d" % (int(width) // ratio_gcd, int(height) // ratio_gcd)
    sections = profile.get("sections") or profile.get("branches") or [title]
    branches = profile.get("branches") or sections
    labels = profile.get("card_labels") or []
    lines = [
        "请为整套 Anki 学习笔记生成一张「专题总结图」：它是整个专题的全局知识地图，"
        "让学习者第一眼就看懂这个专题讲什么、由哪些板块构成。不是单张卡配图，不是装饰插画，也不是书页/截图翻拍。",
        "",
        "【专题名（主标题）】%s" % title,
        "【规模】共 %d 张笔记（%s）" % (profile.get("total", 0), profile.get("type_mix", "知识卡")),
        "【核心板块（主分支，%d 个）】%s" % (
            len(sections), "、".join("「%s」" % trim(x, 12) for x in sections)),
        "【可用于节点的关键词】%s" % "、".join("「%s」" % trim(x, 12) for x in branches),
    ]
    if labels:
        lines.append("【各卡主题短句（只作关键词参考，不要照抄整句）】%s"
                     % "；".join(trim(x, 14) for x in labels[:10]))
    lines += [
        "【画面结构】画面中央放大突出专题名「%s」；四周放射出 %d 个板块节点（与上面核心板块一一对应），"
        "每个节点用 1 个简短中文标签 + 2–4 个关键词；用箭头或连线表达板块之间的递进/对比/支撑关系；"
        "整体像一张清晰的知识地图或教材章节总览。" % (title, len(sections)),
        "【视觉风格】扁平化知识信息图，浅米色纸张背景（#FBF8F1），深蓝灰主线条（#1B2A41），"
        "低饱和棕金点缀（#B9A88C），圆角卡片、清晰留白、现代教材插图感，手机缩小后仍清楚。",
        "【构图】%s（建议 %d×%d），横向 %d:%d；中心是专题名，分支均匀分布、不要拥挤，四周留出安全边距。" % (
            ratio, width, height, width, height),
        "【文字】主标题必须准确写「%s」；其余只允许极少量中文短标签（每处 ≤8 字），用词与上面给出的板块/关键词一致；"
        "不要英文长句、不要乱码错字、不要水印、签名或边框文字。" % title,
        "【禁止】不要写任何一道题的具体答案、结论或判据；不要出现真实人物肖像、品牌 logo、真实照片、伪造的文献/书页截图；"
        "不要添加与专题无关的装饰。",
        "【用途】这张图会挂在专题里一条笔记上，作为整套笔记的总览图；它会被反复看到，要一眼就能理解这个专题是什么。",
    ]
    return "\n".join(lines)


def resolve_topic_title(args, ctx):
    if getattr(args, "topic", None):
        return str(args.topic).strip()
    root = Path(ctx["root"])
    if ctx["kind"] == "cards":
        for cfg in ctx["containers"].values():
            if isinstance(cfg, dict):
                deck = str(cfg.get("deck") or cfg.get("title") or "").strip()
                if deck:
                    return deck.split("::")[-1].strip() or deck
    else:
        plan_dir = root / "plan"
        if plan_dir.is_dir():
            for part in sorted(plan_dir.glob("part-*.json")):
                try:
                    data = json.loads(part.read_text(encoding="utf-8"))
                except ValueError:
                    continue
                topic = str((data or {}).get("topic") or "").strip()
                if topic:
                    return topic
        for cand in (root / "gen" / "deck.json", root / "gen" / "cards.json"):
            if cand.is_file():
                try:
                    data = json.loads(cand.read_text(encoding="utf-8"))
                except ValueError:
                    continue
                deck = str((data or {}).get("deck") or (data or {}).get("title") or "").strip()
                if deck:
                    return deck.split("::")[-1].strip() or deck
    return "知识专题"


def pick_topic_anchor(entries, args):
    """专题总结图的载体卡：默认第一条尚无配图的笔记；都有图时第一条（会替换其配图）。"""
    pids = set(getattr(args, "point_ids", None) or [])
    kids = set(getattr(args, "kids", None) or [])
    if pids or kids:
        for e in entries:
            if e.get("point_id") in pids or e.get("kid") in kids:
                return e, "specified"
        raise SystemExit("没有匹配的载体卡：point_id=%s kid=%s" % (
            ",".join(sorted(pids)) or "-", ",".join(sorted(kids)) or "-"))
    for e in entries:
        if not str(e["record"].get("image") or "").strip():
            return e, "first_without_image"
    return entries[0], "replace_first" if entries else ("", "none")


def build_topic_overview(profile, outline=None, spoiler_terms=None):
    """专题总览图内容：3–6 个板块 + 每板块 1–2 个短关键词（只取专题/正面信息，过滤疑似答案短语）。"""
    def clean(x):
        s = re.sub(r"\s+", " ", str(x or "")).strip()
        if not s:
            return ""
        if spoiler_terms and any(t in s for t in spoiler_terms):
            return ""
        return s

    title = str(profile.get("topic") or "知识专题").strip()
    sections = []
    if isinstance(outline, dict):
        if str(outline.get("title") or "").strip():
            title = str(outline["title"]).strip()
        for sec in outline.get("sections") or []:
            if not isinstance(sec, dict):
                continue
            label = clean(sec.get("label"))
            if not label:
                continue
            items = []
            for x in sec.get("items") or []:
                it = clean(x)
                if it and it not in items and it != label:
                    items.append(trim(it, 10))
                if len(items) >= 2:
                    break
            sections.append({"label": trim(label, 12), "items": items})
    if not sections:
        labels = []
        for x in profile.get("sections") or profile.get("branches") or []:
            s = clean(x)
            if s and s not in labels:
                labels.append(s)
        if not labels:
            labels = [title]
        pool = []
        for x in (list(profile.get("concepts") or []) + list(profile.get("branches") or [])
                  + list(profile.get("card_labels") or [])):
            s = clean(x)
            if s and s not in pool and s not in labels:
                pool.append(s)
        used = set()
        for lb in labels[:6]:
            items = []
            for cand in pool:
                if len(items) >= 2 or len(used) >= 10:
                    break
                if cand in used or cand == lb or cand in labels:
                    continue
                items.append(trim(cand, 10))
                used.add(cand)
            sections.append({"label": trim(lb, 12), "items": items})
    if not sections:
        sections = [{"label": trim(title, 12), "items": []}]
    mix = str(profile.get("type_mix") or "知识卡").strip()
    subtitle = "共 %d 张 · %s" % (int(profile.get("total") or 0), mix)
    if len(subtitle) > 20:
        subtitle = "共 %d 张卡片" % int(profile.get("total") or 0)
    return {"title": title, "subtitle": subtitle, "sections": sections[:6]}


def overview_texts(overview):
    texts = [overview.get("title") or "", overview.get("subtitle") or ""]
    for sec in overview.get("sections") or []:
        texts.append(sec.get("label") or "")
        texts.extend(sec.get("items") or [])
    return [t for t in texts if t]


def _print_error_and_exit(message):
    print(json.dumps({"ok": False, "error": message}, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)


def _render_topic_overview(overview, title, out_png, source_drawio, width, height, provider):
    """按 provider（auto/drawio/pillow）渲染专题总览图；auto 先 draw.io，失败再 Pillow 兜底。"""
    if provider in ("auto", "drawio"):
        try:
            meta = dr.render_topic_drawio(overview, out_png, source_path=source_drawio, width=width)
            meta["fallback"] = None
            return meta
        except Exception as e:  # 无 draw.io / 导出失败：仅 auto 降级
            if provider == "drawio":
                raise
            fallback = str(e)
    else:
        fallback = None
    view = {"title": title, "question": overview.get("subtitle") or "",
            "type_label": "专题总览", "category": ""}
    branches = []
    for i, sec in enumerate(overview.get("sections") or []):
        val = sec.get("label") or ""
        if sec.get("items"):
            val += "：" + " · ".join(sec["items"])
        branches.append({"tag": "板块 %d" % (i + 1), "value": val})
    meta = render_topic_png(view, branches, out_png, width=width, height=height, theme="paper")
    meta["provider"] = "pillow"
    meta["source"] = ""
    meta["fallback"] = fallback
    return meta


def cmd_topic(args):
    ctx = build_context(args)
    all_entries = ctx.get("all_entries") or ctx["entries"]
    if not all_entries:
        raise SystemExit("没有可汇总的卡片")
    policy = cf.illustration_policy()
    provider = getattr(args, "provider", None) or policy["topic_provider"] or "auto"
    ai_allowed = policy["ai_policy"] != "off" and policy["ai_max_per_topic"] >= 1
    if provider == "ai" and not ai_allowed:
        raise SystemExit("当前 config.json 的 illustration 策略不允许 AI 绘图"
                         "（ai_policy=%s, ai_max_per_topic=%s）：专题总结图请用本地 auto/drawio/pillow。"
                         % (policy["ai_policy"], policy["ai_max_per_topic"]))
    title = resolve_topic_title(args, ctx)
    profile = topic_profile(title, all_entries)
    fp = topic_fingerprint(profile)
    out_dir = resolve_out_dir(args, ctx)
    out_dir.mkdir(parents=True, exist_ok=True)
    anchor, how = pick_topic_anchor(all_entries, args)
    rec = anchor["record"]
    existing = str(rec.get("image") or "").strip()
    existing_ok = bool(existing) and resolve_image_ref(existing, ctx, anchor) is not None
    existing_is_topic = (existing_ok and rec.get("image_scope") == "topic"
                         and rec.get("image_origin") in ("ai", "self"))
    status = "need"
    if existing_is_topic and not args.force:
        status = "keep"
    slug = safe_name(title, 24)
    filename = "topic-%s-%s.png" % (slug, fp)
    abs_out = str((out_dir / filename).resolve())
    origin = "ai" if provider == "ai" else "self"
    caption = build_topic_caption(title, origin)
    item = {
        "id": anchor["id"], "index": anchor["index"],
        "kid": anchor["kid"], "point_id": anchor.get("point_id") or "",
        "type": rec.get("type") or "qa", "category": rec.get("category") or "",
        "title": title, "topic": title, "scope": "topic", "origin": origin,
        "caption": caption,
        "out": abs_out,
        "image_ref": make_image_ref(abs_out, ctx),
        "fingerprint": fp, "status": status,
        "existing_image": existing,
        "replaces_image": existing if (existing and not existing_is_topic) else "",
        "width": args.width, "height": args.height,
    }
    if provider == "ai":
        item["prompt"] = build_topic_prompt(profile, args.width, args.height)
    spec = {
        "version": 1,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "scope": "topic",
        "topic": title,
        "profile": profile,
        "target": {"kind": ctx["kind"], "files": ctx["files"], "root": ctx["root"],
                   "standard": ctx["standard"]},
        "out_dir": str(out_dir),
        "size": {"width": args.width, "height": args.height},
        "total": 1, "need": 1 if status == "need" else 0,
        "keep": 1 if status == "keep" else 0,
        "instructions": ("本专题 AI 配额 1 张，且只允许用于专题总结图：按 items[0].prompt 用文生图工具生成图片，"
                         "保存到 items[0].out；再运行 attach --spec 本文件写回 image/image_caption/image_origin=ai/"
                         "image_scope=topic。普通卡配图不得使用 AI 绘图（用原文图/diagram/render 本地绘制）。") if provider == "ai" else (
                         "非 AI 本地绘图：topic 已直接渲染并写回（image_origin=self、image_scope=topic）；"
                         "如需重画加 --force。"),
        "items": [item],
    }
    spec_path = out_dir / "topic-spec.json"

    if provider != "ai":
        if status == "keep":
            print(json.dumps({
                "status": "keep", "provider": rec.get("image_origin") or "self",
                "topic": title, "anchor": {"id": item["id"], "kid": item["kid"],
                                           "point_id": item["point_id"], "selection": how,
                                           "replaces_image": item["replaces_image"]},
                "out": existing, "image_ref": existing, "origin": rec.get("image_origin") or "self",
                "scope": "topic", "caption": rec.get("image_caption") or caption,
                "fingerprint": fp, "spec": str(spec_path),
                "ai_used": rec.get("image_origin") == "ai",
                "ai_quota": ("1/%d" if rec.get("image_origin") == "ai" else "0/%d") % policy["ai_max_per_topic"],
            }, ensure_ascii=False, separators=(",", ":")))
            return
        try:
            outline = None
            if getattr(args, "outline", None):
                outline = json.loads(Path(args.outline).read_text(encoding="utf-8"))
            spoiler_terms = dr.spoiler_fragments([e["record"] for e in all_entries])
            overview = build_topic_overview(profile, outline=outline, spoiler_terms=spoiler_terms)
            hits = dr.find_spoiler_hits(overview_texts(overview), spoiler_terms)
            if hits:
                raise ValueError("illustration_spoiler_risk: 总览图文字包含疑似答案片段：%s；"
                                 "请改用概念/分类词，或用 --outline 指定板块关键词"
                                 % "、".join(hits[:3]))
            source_path = os.path.splitext(abs_out)[0] + ".drawio"
            meta = _render_topic_overview(overview, title, abs_out, source_path,
                                          args.width, args.height, provider)
            info = image_info(abs_out)
            if info.get("width") and info["width"] > 1440:
                info, _ = shrink_to_width(abs_out, info, 1440)
        except Exception as e:
            _print_error_and_exit(str(e))
        rec["image"] = make_image_ref(abs_out, ctx)
        rec["image_caption"] = caption
        rec["image_origin"] = origin
        rec["image_scope"] = "topic"
        backup_file(anchor["file"])
        write_json_atomic(anchor["file"], ctx["containers"][anchor["file"]])
        manifest = update_manifest(out_dir, [{
            "id": anchor["id"], "kid": anchor["kid"], "point_id": item["point_id"],
            "image": abs_out, "image_ref": rec["image"], "origin": origin, "scope": "topic",
            "caption": caption, "topic": title, "fingerprint": fp,
            "provider": meta.get("provider"), "source": meta.get("source") or "",
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "width": info.get("width"), "height": info.get("height"),
        }])
        item.update({"status": "rendered", "provider": meta.get("provider") or "pillow",
                     "out": abs_out, "image_ref": rec["image"]})
        spec["status"] = "rendered"
        spec["overview"] = overview
        write_json_atomic(spec_path, spec)
        print(json.dumps({
            "status": "rendered", "provider": meta.get("provider"), "fallback": meta.get("fallback"),
            "topic": title, "anchor": {"id": item["id"], "kid": item["kid"],
                                       "point_id": item["point_id"], "selection": how,
                                       "replaces_image": item["replaces_image"]},
            "out": abs_out, "image_ref": rec["image"], "origin": origin, "scope": "topic",
            "caption": caption, "fingerprint": fp, "source": meta.get("source") or "",
            "width": info.get("width"), "height": info.get("height"),
            "spec": str(spec_path), "manifest": manifest,
            "ai_used": False, "ai_quota": "0/%d" % policy["ai_max_per_topic"],
        }, ensure_ascii=False, separators=(",", ":")))
        return

    # provider == "ai"：唯一允许的 AI 出口（每专题最多 1 张专题总结图）
    write_json_atomic(spec_path, spec)
    md = ["# AI 专题总结图任务（每专题配额 1 张）", "",
          "- 专题：%s（共 %d 张笔记：%s）" % (title, profile["total"], profile["type_mix"]),
          "- 载体笔记：%s%s（%s）" % (item["kid"],
                              (" / " + item["point_id"]) if item["point_id"] else "",
                              "复用该笔记" + ("，将替换原配图" if item["replaces_image"] else "")
                              if how != "first_without_image" else "默认选第一条尚无配图的笔记"),
          "- 输出：`%s`" % abs_out,
          "- 图注：%s" % caption,
          "- 尺寸：%d×%d（4:3，PNG/JPG）" % (args.width, args.height),
          "- 状态：%s" % status, ""]
    if status == "keep":
        md += ["（该笔记已有 AI 专题总结图，保留：`%s`；需要重画请 topic 加 --force）" % existing, ""]
    else:
        md += ["## 文生图 prompt", "", "```text", item["prompt"], "```", "",
               "## 生成后写回", "",
               "```bash",
               "python3 scripts/card_illustration.py attach --%s ... \\" % ctx["kind"],
               "  --spec %s" % spec_path,
               "```", ""]
    prompt_path = out_dir / "topic-prompt.md"
    prompt_path.write_text("\n".join(md), encoding="utf-8")
    print(json.dumps({
        "topic": title, "total_cards": profile["total"], "type_mix": profile["type_mix"],
        "anchor": {"id": item["id"], "kid": item["kid"], "point_id": item["point_id"],
                   "selection": how, "replaces_image": item["replaces_image"]},
        "status": status, "spec": str(spec_path), "prompt_md": str(prompt_path),
        "out": abs_out, "image_ref": item["image_ref"], "caption": caption,
        "fingerprint": fp, "profile": profile,
        "ai_used": provider == "ai" and status != "keep",
        "ai_quota": ("1/%d" if (provider == "ai" and status != "keep")
                     or (status == "keep" and rec.get("image_origin") == "ai")
                     else "0/%d") % policy["ai_max_per_topic"],
    }, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- 子命令

def cmd_spec(args):
    raise SystemExit("单卡 AI 文生图已停用：AI 绘图只允许用于专题总结图"
                     "（每专题最多 1 张，card_illustration.py topic --provider ai）。"
                     "单卡配图请用原文图、diagram（archify）或 render --provider drawio/Pillow（0 积分）。")
    ctx = build_context(args)
    out_dir = resolve_out_dir(args, ctx)
    out_dir.mkdir(parents=True, exist_ok=True)
    items, need, keep = [], 0, 0
    for entry in ctx["entries"]:
        rec = entry["record"]
        fp = fingerprint(rec)
        view = card_view(rec)
        branches = branch_items(rec, view)
        existing = str(rec.get("image") or "").strip()
        existing_ok = bool(existing) and resolve_image_ref(existing, ctx, entry) is not None
        status = "need" if (args.force or not existing_ok) else "keep"
        if status == "need":
            need += 1
        else:
            keep += 1
        base = safe_name(entry.get("point_id") or entry.get("kid") or
                         ("card-%04d" % entry["index"]), 28)
        slug = safe_name(view["title"], 10) or "topic"
        filename = "%s-%s-%s.png" % (base, slug, fp)
        abs_out = str((out_dir / filename).resolve())
        item = {
            "id": entry["id"], "index": entry["index"],
            "kid": entry["kid"], "point_id": entry["point_id"] or "",
            "type": view["type"], "category": view["category"],
            "title": view["title"], "topic": view["question"],
            "branches": branches,
            "caption": build_caption(view["title"], "ai"),
            "prompt": build_prompt(view, branches, args.width, args.height),
            "out": abs_out,
            "image_ref": make_image_ref(abs_out, ctx),
            "fingerprint": fp, "status": status,
            "existing_image": existing,
            "origin": "ai",
            "width": args.width, "height": args.height,
        }
        items.append(item)
    spec = {
        "version": 1,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "target": {"kind": ctx["kind"], "files": ctx["files"], "root": ctx["root"],
                   "standard": ctx["standard"]},
        "out_dir": str(out_dir),
        "size": {"width": args.width, "height": args.height},
        "total": len(items), "need": need, "keep": keep,
        "instructions": "按需从 items 中挑选真正需要图解的卡，用文生图工具生成图片并保存到 items[].out；"
                        "完成后运行 attach --spec 本文件（默认只写回已生成的图；"
                        "专题明确要求每卡有图时再加 --require-all）。",
        "items": items,
    }
    spec_path = out_dir / "spec.json"
    write_json_atomic(spec_path, spec)

    md = ["# 按需主题配图任务清单", "",
          "- 目标：%s（%d 条，按需挑选需要图解的卡）" % (ctx["kind"], len(items)),
          "- 需要生成：%d 条；已有配图保留：%d 条" % (need, keep),
          "- 图片尺寸：%d×%d（4:3，PNG/JPG）" % (args.width, args.height),
          "- 操作：按需挑选下面真正需要图解的 prompt，保存到对应 out 路径；完成后运行：",
          "",
          "```bash",
          "python3 scripts/card_illustration.py attach --%s ... \\" % ctx["kind"],
          "  --spec %s" % spec_path,
          "```", "",
          "（只有专题明确要求每张卡都有图时，才在 attach 时追加 --require-all。）", ""]
    for i, it in enumerate(items, 1):
        md += ["## %d. %s%s ｜ %s" % (
            i, it["kid"], (" / " + it["point_id"]) if it["point_id"] else "", it["status"]),
            "", "- 主题：%s" % it["title"],
            "- 分类：%s ｜ 题型：%s" % (it["category"] or "未分类", it["type"]),
            "- 输出：`%s`" % it["out"],
            "- 图注：%s" % it["caption"], ""]
        if it["status"] == "keep":
            md += ["（已有配图，保留：`%s`；需要重画请 spec 加 --force）" % it["existing_image"], ""]
        else:
            md += ["```text", it["prompt"], "```", ""]
    (out_dir / "prompts.md").write_text("\n".join(md), encoding="utf-8")

    print(json.dumps({
        "total": len(items), "need": need, "keep": keep,
        "spec": str(spec_path), "prompts": str(out_dir / "prompts.md"),
        "out_dir": str(out_dir), "image_ratio": overall_ratio(ctx["entries"]),
    }, ensure_ascii=False, indent=2))


def cmd_render(args):
    provider = getattr(args, "provider", "pillow") or "pillow"
    if provider == "pillow" and not _pil():
        raise SystemExit("缺少 Pillow，无法离线渲染主题图；请安装 Pillow（pip install pillow）"
                         "或 --provider drawio（本地绘制，0 AI 积分）。")
    ctx = build_context(args)
    out_dir = resolve_out_dir(args, ctx)
    out_dir.mkdir(parents=True, exist_ok=True)
    generated, kept, manifest_rows = 0, 0, []
    warnings = []
    changed_files = set()
    rendered_providers = []
    for entry in ctx["entries"]:
        rec = entry["record"]
        existing = str(rec.get("image") or "").strip()
        if existing and resolve_image_ref(existing, ctx, entry) and not args.force:
            kept += 1
            continue
        fp = fingerprint(rec)
        view = card_view(rec)
        branches = branch_items(rec, view)
        base = safe_name(entry.get("point_id") or entry.get("kid") or
                         ("card-%04d" % entry["index"]), 28)
        slug = safe_name(view["title"], 10) or "topic"
        filename = "%s-%s-%s.png" % (base, slug, fp)
        abs_out = str((out_dir / filename).resolve())
        meta = None
        if provider in ("drawio", "auto"):
            spoiler_terms = dr.spoiler_fragments([rec])
            sections = []
            for b in branches:
                val = str(b.get("value") or "").strip()
                tag = str(b.get("tag") or "").strip()
                if not val or (spoiler_terms and any(t in val for t in spoiler_terms)):
                    continue
                sections.append({"label": val, "items": [tag] if tag else []})
            overview = {"title": view["title"], "subtitle": view["category"] or view["type_label"],
                        "sections": sections or [{"label": view["title"], "items": []}]}
            try:
                meta = dr.render_topic_drawio(overview, abs_out,
                                              source_path=os.path.splitext(abs_out)[0] + ".drawio",
                                              width=args.width)
            except Exception as e:
                if provider == "drawio":
                    _print_error_and_exit(str(e))
                warnings.append("drawio 不可用，已降级 Pillow：%s" % e)
                meta = None
        if meta is None:
            meta = render_topic_png(view, branches, abs_out,
                                    width=args.width, height=args.height, theme=args.theme)
            meta["provider"] = "pillow"
        warnings.extend(w for w in meta.get("warnings") or [] if w not in warnings)
        if meta.get("provider") and meta["provider"] not in rendered_providers:
            rendered_providers.append(meta["provider"])
        rec["image"] = make_image_ref(abs_out, ctx)
        rec["image_caption"] = build_caption(view["title"], "self")
        rec["image_origin"] = "self"
        changed_files.add(entry["file"])
        generated += 1
        manifest_rows.append({
            "id": entry["id"], "kid": entry["kid"], "point_id": entry["point_id"],
            "image": abs_out, "image_ref": rec["image"], "origin": "self",
            "caption": rec["image_caption"], "topic": view["title"],
            "fingerprint": fp, "provider": meta.get("provider"),
            "source": meta.get("source") or "",
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "prompt": build_prompt(view, branches, args.width, args.height),
        })
    for file in sorted(changed_files):
        backup_file(file)
        write_json_atomic(file, ctx["containers"][file])
    manifest = None
    if manifest_rows:
        manifest = update_manifest(out_dir, manifest_rows)
    result = {
        "total": len(ctx["entries"]), "generated": generated, "kept": kept,
        "provider": (rendered_providers[0] if len(rendered_providers) == 1 else
                     ("mixed" if rendered_providers else "none")),
        "out_dir": str(out_dir), "image_ratio": overall_ratio(ctx["entries"]),
        "manifest": manifest, "warnings": warnings,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if len(ctx["entries"]) and overall_ratio(ctx["entries"]) < 1.0 and not args.force:
        # 已有配图但文件丢失的情况：render 已按缺失重画，这里只是提示复检
        pass


def infer_attach_target(args):
    """attach 未显式传 --cards/--atoms 时，从 spec.target 恢复写回目标。"""
    if args.cards or args.atoms:
        return
    if not args.spec:
        raise SystemExit("attach 未传 --cards/--atoms 时必须同时传 --spec（从 spec.target 推断写回目标）")
    spec_file = Path(args.spec)
    if not spec_file.is_file():
        raise SystemExit("找不到 spec：%s" % spec_file)
    try:
        target = (json.loads(spec_file.read_text(encoding="utf-8")).get("target") or {})
    except ValueError:
        raise SystemExit("spec JSON 无法解析：%s" % spec_file)
    kind, files = target.get("kind"), target.get("files") or []
    if kind == "cards" and files:
        args.cards = files[0]
    elif kind == "atoms" and files:
        args.atoms = list(files)
    else:
        raise SystemExit("spec.target 缺少有效的 kind/files，请显式传 --cards 或 --atoms")


def cmd_attach(args):
    infer_attach_target(args)
    ctx = build_context(args)
    spec_path = args.spec or str(resolve_out_dir(args, ctx) / "spec.json")
    if not Path(spec_path).is_file():
        raise SystemExit("找不到 spec：%s（专题总结图 AI 请先跑 card_illustration.py topic --provider ai）" % spec_path)
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    items = spec.get("items") or []
    by_id = {it.get("id"): it for it in items if it.get("id")}
    by_pid = {it.get("point_id"): it for it in items if it.get("point_id")}
    by_kid = {it.get("kid"): it for it in items if it.get("kid")}
    spec_root = (spec.get("target") or {}).get("root") or ctx.get("root")

    attached, kept, missing, invalid, unspecified, shrink_notes = 0, 0, [], [], [], []
    manifest_rows = []
    changed_files = set()
    for entry in ctx["entries"]:
        rec = entry["record"]
        item = by_id.get(entry["id"])
        if not item and entry.get("point_id"):
            item = by_pid.get(entry["point_id"])
        if not item:
            item = by_kid.get(entry["kid"])
        if not item:
            if not rec.get("image"):
                unspecified.append(entry["id"])
            continue
        if item.get("status") == "keep" and rec.get("image") and \
                resolve_image_ref(rec.get("image"), ctx, entry):
            kept += 1
            continue
        out = item.get("out") or ""
        if out and not os.path.isabs(out) and spec_root:
            cand = os.path.join(spec_root, out)
            if os.path.isfile(cand):
                out = cand
        if not out or not os.path.isfile(out):
            # 也允许 worker 把文件放到了 image_ref 指向的位置
            ref_path = resolve_image_ref(item.get("image_ref"), ctx, entry)
            if ref_path:
                out = ref_path
            else:
                missing.append({"id": entry["id"], "kid": entry["kid"], "out": out})
                continue
        try:
            info = image_info(out)
        except ValueError as e:
            invalid.append({"id": entry["id"], "out": out, "reason": str(e)})
            continue
        if args.max_width:
            info2, action = shrink_to_width(out, info, args.max_width)
            if action:
                shrink_notes.append({"id": entry["id"], "action": action})
                info = info2
        scope = str(item.get("scope") or "card").strip() or "card"
        if scope == "topic":
            # 专题总览图：尊重 item.origin（ai=文生图 / self=本地自绘），不再强行标成 ai
            origin = str(item.get("origin") or "ai").strip()
            if origin not in ("ai", "self"):
                origin = "ai"
            title = item.get("title") or item.get("topic") or ""
            caption = item.get("caption") or build_topic_caption(title, origin)
            if caption.startswith("主题图："):
                caption = "专题图：" + caption[len("主题图："):]
            if not caption.startswith("专题图："):
                caption = "专题图：" + caption
            if origin == "self" and "自绘" not in caption:
                caption = caption.rstrip("。") + "（自绘）"
        else:
            origin = args.origin
            if origin == "ai" or str(item.get("origin") or "") == "ai":
                raise SystemExit("拒绝写回单卡 AI 图：AI 绘图只允许用于专题总结图（scope=topic，每专题最多 1 张）。"
                                 "单卡配图请用原文图、diagram（archify）或 render --provider drawio/Pillow（0 积分）。")
            caption = item.get("caption") or build_caption(item.get("title", ""), origin)
            if origin == "self" and not caption.startswith("自绘"):
                caption = "自绘：" + caption
        rec["image"] = make_image_ref(out, ctx)
        rec["image_caption"] = caption
        rec["image_origin"] = origin
        rec["image_scope"] = scope
        changed_files.add(entry["file"])
        attached += 1
        manifest_rows.append({
            "id": entry["id"], "kid": entry["kid"], "point_id": entry["point_id"],
            "image": out, "image_ref": rec["image"], "origin": origin, "scope": scope,
            "caption": caption, "topic": item.get("title", ""),
            "fingerprint": item.get("fingerprint", ""),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "prompt": item.get("prompt", ""),
            "width": info.get("width"), "height": info.get("height"),
        })
    for file in sorted(changed_files):
        backup_file(file)
        write_json_atomic(file, ctx["containers"][file])
    manifest = None
    if manifest_rows:
        out_dir = spec.get("out_dir") or str(resolve_out_dir(args, ctx))
        manifest = update_manifest(out_dir, manifest_rows)
    ratio = overall_ratio(ctx["entries"])
    result = {
        "total": len(ctx["entries"]), "attached": attached, "kept": kept,
        "missing": missing, "invalid": invalid, "unspecified": unspecified,
        "image_ratio": ratio, "manifest": manifest, "resized": shrink_notes,
        "spec": str(spec_path),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.require_all and (missing or invalid or unspecified or ratio < 1.0):
        sys.exit(1)


def cmd_diagram(args):
    """用 archify 把一张按需卡片的紧凑 JSON spec 渲染成结构图并写回（image_origin=self）。"""
    provider = getattr(args, "provider", "archify") or "archify"
    ctx = build_context(args)
    if len(ctx["entries"]) != 1:
        raise SystemExit("diagram 需用 --point-id 或 --kid 指定恰好一张卡（当前命中 %d 张）" % len(ctx["entries"]))
    entry = ctx["entries"][0]
    rec = entry["record"]
    existing = str(rec.get("image") or "").strip()
    if existing and resolve_image_ref(existing, ctx, entry) and not args.force:
        print(json.dumps({"status": "keep", "out": existing, "image_ref": existing,
                          "origin": rec.get("image_origin") or "self"},
                         ensure_ascii=False, separators=(",", ":")))
        return
    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _print_error_and_exit("diagram spec 读取失败：%s" % e)
    if not isinstance(spec, dict):
        _print_error_and_exit("diagram spec 需要 JSON 对象")
    view = card_view(rec)
    if not spec.get("title") and not spec.get("diagram_type"):
        spec["title"] = view["title"]
    out_dir = resolve_out_dir(args, ctx)
    out_dir.mkdir(parents=True, exist_ok=True)
    fp = fingerprint(rec)
    base = safe_name(entry.get("point_id") or entry.get("kid") or ("card-%04d" % entry["index"]), 28)
    slug = safe_name(view["title"], 10) or "topic"
    abs_out = str((out_dir / ("%s-%s-%s.png" % (base, slug, fp))).resolve())
    work = str(out_dir / "archify" / ("%s-%s" % (base, fp)))
    fallback = None
    try:
        meta = dr.render_archify(args.type, spec, abs_out, work)
    except Exception as e:
        if provider == "archify":
            _print_error_and_exit(str(e))
        fallback = str(e)
        meta = render_topic_png(view, branch_items(rec, view), abs_out,
                                width=args.width, height=args.height)
        meta["provider"] = "pillow"
        meta["source"] = ""
    info = image_info(abs_out)
    if info.get("width") and info["width"] > 1440:
        info, _ = shrink_to_width(abs_out, info, 1440)
    caption = str(spec.get("caption") or "").strip() or build_caption(view["title"], "self")
    if not caption.startswith("自绘"):
        caption = "自绘：" + caption
    rec["image"] = make_image_ref(abs_out, ctx)
    rec["image_caption"] = caption
    rec["image_origin"] = "self"
    backup_file(entry["file"])
    write_json_atomic(entry["file"], ctx["containers"][entry["file"]])
    manifest = update_manifest(out_dir, [{
        "id": entry["id"], "kid": entry["kid"], "point_id": entry["point_id"],
        "image": abs_out, "image_ref": rec["image"], "origin": "self", "caption": caption,
        "topic": view["title"], "fingerprint": fp, "provider": meta.get("provider"),
        "source": meta.get("source") or "",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "width": info.get("width"), "height": info.get("height"),
    }])
    print(json.dumps({"status": "rendered", "provider": meta.get("provider"), "fallback": fallback,
                      "type": args.type, "kid": entry["kid"], "point_id": entry["point_id"],
                      "out": abs_out, "image_ref": rec["image"], "origin": "self",
                      "caption": caption, "source": meta.get("source") or "",
                      "width": info.get("width"), "height": info.get("height"),
                      "manifest": manifest}, ensure_ascii=False, separators=(",", ":")))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_target(p, required=True):
        g = p.add_mutually_exclusive_group(required=required)
        g.add_argument("--cards", help="cards.json 路径")
        g.add_argument("--atoms", nargs="+", help="atoms JSON 文件或 glob（可多个）")
        p.add_argument("--root", default=None,
                       help="专题根目录（atoms 在 plan/atoms 下可自动推断；不推断时图片写绝对路径）")
        p.add_argument("--out-dir", dest="out_dir", default=None,
                       help="配图输出目录，默认 <root>/figs/illustrations")
        p.add_argument("--point-id", dest="point_ids", nargs="+", default=None, metavar="ID",
                       help="只处理指定 point_id 的卡片（按需配图时可只选需要图解的卡）")
        p.add_argument("--kid", dest="kids", nargs="+", default=None, metavar="KID",
                       help="只处理指定 kid 的卡片（可多个）")

    tp = sub.add_parser("topic", help="生成专题总结图（整套笔记的总览图；默认本地非 AI 绘制直出，--provider ai 才消耗 AI 积分，每专题最多 1 张）")
    add_target(tp)
    tp.add_argument("--topic", default=None, help="专题名（默认取 cards 的 deck 或 plan/part 的 topic）")
    tp.add_argument("--provider", choices=["auto", "drawio", "pillow", "ai"], default=None,
                    help="绘图后端：不传取 config.json illustration.topic_provider（默认 auto）；"
                         "auto=draw.io 优先、失败降级 Pillow；drawio；pillow；"
                         "ai=主题总结图唯一 AI 出口（出 prompt → 外部 AI 出图 → attach，消耗 1 次积分，每专题最多 1 张）；"
                         "已有专题图且未 --force 时保留不重复消耗")
    tp.add_argument("--outline", default=None,
                    help="可选：总览图板块 JSON {title?, sections:[{label, items}]}，覆盖自动聚合的板块")
    tp.add_argument("--force", action="store_true", help="载体卡已有专题总结图时也重新生成")
    tp.add_argument("--width", type=int, default=1200)
    tp.add_argument("--height", type=int, default=900)
    tp.set_defaults(func=cmd_topic)

    sp = sub.add_parser("spec", help="【已停用】单卡 AI 文生图任务清单；AI 只允许 topic --provider ai 的专题总结图")
    add_target(sp)
    sp.add_argument("--force", action="store_true", help="已有配图的卡也重新生成任务")
    sp.add_argument("--width", type=int, default=1200)
    sp.add_argument("--height", type=int, default=900)
    sp.set_defaults(func=cmd_spec)

    rp = sub.add_parser("render", help="本地非 AI 渲染单卡主题图并写回（Pillow 或 draw.io）")
    add_target(rp)
    rp.add_argument("--provider", choices=["pillow", "drawio", "auto"], default="pillow",
                    help="单卡绘图后端：pillow(默认，最快) / drawio(纸感卡片图，保留 .drawio 源文件) / "
                         "auto(drawio 优先，失败降级 pillow)")
    rp.add_argument("--force", action="store_true", help="已有配图也重画")
    rp.add_argument("--theme", choices=sorted(THEMES), default="paper")
    rp.add_argument("--width", type=int, default=1200)
    rp.add_argument("--height", type=int, default=900)
    rp.set_defaults(func=cmd_render)

    dg = sub.add_parser("diagram", help="用 archify 按紧凑 JSON spec 给单卡渲染结构图并写回（默认非 AI）")
    add_target(dg)
    dg.add_argument("--type", required=True, choices=list(dr.ARCHIFY_TYPES),
                    help="结构图类型：workflow / sequence / architecture / tree / lifecycle 支持紧凑 spec；"
                         "erd / class / dataflow / timeline 需直接给 archify candidate JSON")
    dg.add_argument("--spec", required=True, help="紧凑 spec 或 archify candidate JSON 路径")
    dg.add_argument("--provider", choices=["archify", "auto"], default="archify",
                    help="archify(默认，严格) / auto(archify 不可用时降级 Pillow 主题图)")
    dg.add_argument("--force", action="store_true", help="已有配图也重画")
    dg.add_argument("--width", type=int, default=1200)
    dg.add_argument("--height", type=int, default=900)
    dg.set_defaults(func=cmd_diagram)

    at = sub.add_parser("attach", help="把已生成的专题总结图（scope=topic，AI 或自绘）写回 cards.json / atoms；单卡 AI 图会被拒绝")
    add_target(at, required=False)
    at.add_argument("--spec", default=None,
                    help="spec.json 路径；未传 --cards/--atoms 时必填，用于推断写回目标")
    at.add_argument("--origin", choices=["ai", "self"], default="self",
                    help="写回的 image_origin，默认 self（本地/自绘，0 AI 积分）；"
                         "单卡（scope=card）传 ai 会被拒绝，AI 只允许写回专题总结图"
                         "（spec item 的 scope=topic，按 item.origin 写回 ai 或 self）")
    at.add_argument("--max-width", dest="max_width", type=int, default=1440,
                    help="超过该宽度的图自动等比缩小（0=不缩）")
    at.add_argument("--require-all", dest="require_all", action="store_true",
                    help="仅当专题明确要求每张卡都有图时启用：有缺图/坏图/未覆盖卡时退出码 1；"
                         "默认按需配图，只写回已生成的图")
    at.set_defaults(func=cmd_attach)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()