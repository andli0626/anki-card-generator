#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""card_illustration.py —— 专题总结图（必做，默认排字合成优先；无 Chrome 时本机离线模型 / 本地非 AI 兜底）+ 按需单卡配图：topic / render / diagram / attach

目标：每次生成 Anki 笔记，至少有一条笔记带一张「专题总结图」，让学习者一眼看懂当前专题是什么；
其余配图仍按需，不要求每张卡都有图。**公网 AI 绘图配额：每专题最多 1 张，且只允许用于专题总结图**
（仅显式 `topic --provider ai --ai-backend online` 或 `--ai-backend online` 才走公网 AI；config.json illustration.ai_policy=topic-only）；
单卡配图一律 0 积分本地/原文图：draw.io 纸感图、archify 结构图、Pillow 兜底、本机离线模型，禁止单卡公网 AI 绘图。

1. 专题总结图（每次必做，默认排字合成一条命令直出；0 积分）：
   python3 scripts/card_illustration.py topic --atoms OUT/plan/atoms/part-*.json
   # 或 --cards OUT/gen/cards.json；
   # 默认 auto：本机 Chrome 可用 → 排字合成（scripts/topic_poster.py，GA成都/参考风格版式，文字/卡片/图标 HTML+CSS 渲染，
   #   文字 100% 正确、约 1–2 秒，image_origin=poster；可选 --bg ai 让本机模型只画无文字底图，默认 --bg css 纯矢量）；
   #   无 Chrome → 本机 ComfyUI · Qwen-Image-2.1 Turbo 可用 → ai_local（0 公网积分）；
   #   都不可用 → draw.io 优先（留 .drawio 源文件）、失败降级 Pillow，写回 image_origin=self；
   # 显式 --provider poster 强制排字合成；--provider drawio/pillow 强制非 AI；--provider ai 走纯模型 AI 路线
   #   （本机优先，不可用退回公网三步；显式 --ai-backend online 才走公网 AI 三步，image_origin=ai，每专题 1 张）；
   # AI 图片形式默认不套固定模板：--style auto（默认）时由 AI 按内容自主决定图片形式/构图/风格与画幅，
   #   命中风格包仅作可选配色软参考；可用 --format-brief '{"form":...,"composition":...,"aspect":"3:4"}' 或 --aspect 给方向；
   #   想锁定固定海报版式：显式 --style cankao:steps / --style-file，或加 --format-policy template
   # 手工定板块：--outline outline.json

2. 按需单卡图（0 积分，禁止 AI）：
   python3 scripts/card_illustration.py diagram --atoms OUT/plan/atoms/part-01.json \
       --point-id <id> --type workflow --spec wf.json
   # archify 结构图（workflow/sequence/architecture/tree/lifecycle 紧凑 spec；erd/class/dataflow/timeline 透传 candidate）
   python3 scripts/card_illustration.py render --cards OUT/gen/cards.json --point-id <id> --provider drawio
   # 纸感单卡主题图（drawio/auto/pillow），写回 image_origin=self

3. 已停用：`spec`（单卡 AI 文生图清单）直接报错退出；`attach --origin ai` 写回单卡会被拒绝。

口径：
- 专题总结图（必做）：每次生成一个专题至少 1 条笔记带专题总结图（image_scope=topic，
  image_origin=poster 排字合成（默认）/ self 本地绘制 / ai_local 本机离线模型 / ai 公网 AI（每专题最多 1 张），
  图注「专题图：」开头；仅 self 须含「自绘」），挂在一条已有笔记上，不新建总览卡；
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
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import card_format as cf  # noqa: E402  config.json 配图 AI 策略
import diagram_render as dr  # noqa: E402  非 AI 确定性绘图后端（draw.io / archify / Pillow 兜底）
import local_image_backend as local_ai  # noqa: E402  本机离线绘图后端（ComfyUI · Qwen-Image-2.1 Turbo）
import topic_poster as tp  # noqa: E402  专题总结图排字合成（HTML/CSS 排字 + Chrome 无头截图，文字 100% 正确）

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

# 内置 AI 绘图风格库（references/illustration-styles/<id>/style.json + examples/）
STYLE_ROOT = os.path.join(os.path.dirname(HERE), "references", "illustration-styles")
DEFAULT_STYLE = "auto"
STYLE_CHOICES = ("auto", "cankao", "paper")
AUTO_STYLE_THRESHOLD = 3
TEXT_CONSTRAINTS = [
    "画面文字只允许：主标题、破折号副标题、每张卡片的 2–4 字短词、底部胶囊词；不要额外的灰色小字说明、不要英文长句、不要编号圆圈。",
    "卡片数量控制在 3–5 张；每张卡片只写一个短词，逐条用「」列出，不写句子。",
    "每张卡片只配一个具体母题图标（如：文件 / 节点 / 盾牌 / 里程碑），不要让多个卡片共用同一种图标。",
    "中文必须清晰准确，无乱码错字、无多余文字、无水印、无人物肖像、无品牌标志。",
]

# AI 出图格式策略：ai=由 AI 根据内容自主决定图片形式/构图/风格与画幅（默认于 style=auto 的 AI 路线）；
# template=沿用风格包固定模板；auto=有显式锁定（--style/--style-file/paper）用模板，否则交给 AI。
FORMAT_POLICIES = ("auto", "ai", "template")
ASPECT_SIZE_PRESETS = {
    "16:9": (1280, 720),
    "4:3": (1200, 900),
    "3:2": (1200, 800),
    "1:1": (1024, 1024),
    "3:4": (960, 1280),
    "2:3": (832, 1216),
    "9:16": (720, 1280),
    "21:9": (1456, 624),
}
FREE_TEXT_RULES = (
    "【文字规则】优先用图形、图标、色块、连线与空间关系表达，少写字：中文必须清晰准确、无乱码错字；"
    "标签用精简中文短词（每处 ≤8 字，全图文字标签控制在 8 处以内），主标题可写主题短名；"
    "不要英文长句、不要密集小字注释、不要水印/签名/边框文字。"
)
FREE_FORBID_RULES = (
    "【画面禁忌】无品牌 logo、无真实人物肖像、无伪造书页/文献截图；元素不要堆砌拥挤，四周留安全边距不裁切，"
    "手机端缩小后仍能一眼看清主干关系。"
)


def load_format_brief(raw):
    """读取 --format-brief（JSON 字符串或 JSON 文件路径），返回规范化 dict。"""
    if raw is None or raw == "" or isinstance(raw, dict):
        return dict(raw or {})
    s = str(raw).strip()
    if not s:
        return {}
    p = Path(s).expanduser()
    if not s.startswith("{") and p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise SystemExit("--format-brief 文件解析失败（%s）：%s" % (p, e))
    else:
        try:
            data = json.loads(s)
        except ValueError as e:
            raise SystemExit("--format-brief 不是合法 JSON（也不是已存在的 JSON 文件）：%s" % e)
    if not isinstance(data, dict):
        raise SystemExit("--format-brief 必须是 JSON 对象")
    out = {}
    for k in ("form", "composition", "style", "palette", "aspect", "extra"):
        v = data.get(k)
        if v is not None and str(v).strip():
            out[k] = str(v).strip()
    if isinstance(data.get("labels"), list):
        out["labels"] = [str(x).strip() for x in data["labels"] if str(x or "").strip()][:10]
    if isinstance(data.get("size"), (list, tuple)) and len(data["size"]) == 2:
        try:
            out["size"] = [max(64, int(data["size"][0])), max(64, int(data["size"][1]))]
        except (TypeError, ValueError):
            pass
    if out.get("aspect"):
        out["aspect"] = normalize_aspect(out["aspect"])
    return out


def normalize_aspect(aspect):
    """把 16:9 / 16x9 / 16×9 规范成 w:h 字符串。"""
    s = str(aspect or "").strip().lower().replace("×", ":").replace("x", ":").replace("：", ":")
    s = s.replace(" ", "")
    m = re.fullmatch(r"(\d{1,2}):(\d{1,2})", s)
    if not m or int(m.group(1)) <= 0 or int(m.group(2)) <= 0:
        raise SystemExit("无效画幅比例：%r（应为 16:9、4:3、1:1、3:4、9:16 等）" % aspect)
    rw, rh = int(m.group(1)), int(m.group(2))
    g = math.gcd(rw, rh) or 1
    return "%d:%d" % (rw // g, rh // g)


def size_for_aspect(aspect, default=(1200, 900)):
    """按画幅比例给出对齐 16 倍数、限制在 512–1536 的输出像素尺寸（兼容 ComfyUI）。"""
    ratio = normalize_aspect(aspect)
    if ratio in ASPECT_SIZE_PRESETS:
        return ASPECT_SIZE_PRESETS[ratio]
    rw, rh = (int(x) for x in ratio.split(":"))
    scale = 1280.0 / max(rw, rh)

    def align16(v):
        return max(512, min(1536, int(round(v / 16.0)) * 16))

    return align16(rw * scale), align16(rh * scale)


def resolve_args_size(args, format_brief=None, default=(1200, 900)):
    """综合显式 --width/--height、--aspect 与 format_brief.size/aspect 解析最终像素宽高。"""
    bw, bh = getattr(args, "width", None), getattr(args, "height", None)
    if bw is not None or bh is not None:
        return int(bw or default[0]), int(bh or default[1])
    brief = format_brief or {}
    if brief.get("size"):
        return int(brief["size"][0]), int(brief["size"][1])
    aspect = getattr(args, "aspect", None) or brief.get("aspect")
    if aspect:
        return size_for_aspect(aspect, default)
    return int(default[0]), int(default[1])


def resolve_format_policy(style_obj=None, explicit_policy=None):
    """决定本次 AI 出图用 ai（内容驱动自由形式）还是 template（固定模板）。"""
    ep = str(explicit_policy or "auto").strip().lower()
    if ep in ("ai", "template"):
        return ep
    locked = str((style_obj or {}).get("format_policy") or "").strip().lower()
    if locked in ("ai", "template"):
        return locked
    if (style_obj or {}).get("prompt_mode") == "builtin-paper":
        return "template"
    return "ai"


def _soft_style_hint(st):
    """从风格对象提取可选的配色/质感/母题软参考（不含任何版式结构约束）。"""
    if not st or st.get("id") == "none":
        return ""
    parts = []
    for key, label in (("palette", "配色"), ("background", "底色质感"), ("motifs", "母题元素"), ("tone", "气质")):
        v = st.get(key)
        if isinstance(v, list):
            v = "、".join(str(x) for x in v if x)
        if v and str(v).strip():
            parts.append("%s：%s" % (label, str(v).strip()))
    if not parts:
        return ""
    return ("【软风格参考（可选，不约束形式与构图）】以下是参考风格包的色彩与质感线索，你可以采纳、融合或按内容气质自行调整；"
            "不要照搬它的版式骨架：" + "；".join(parts) + "。")


def _brief_direction_lines(brief):
    brief = brief or {}
    lines = []
    mapping = (("form", "【指定图片形式】"), ("composition", "【指定构图】"),
               ("style", "【指定视觉风格】"), ("palette", "【指定配色】"))
    for k, prefix in mapping:
        if brief.get(k):
            lines.append(prefix + brief[k])
    if brief.get("labels"):
        lines.append("【建议图上短标签】" + "、".join("「%s」" % x for x in brief["labels"]))
    if brief.get("extra"):
        lines.append("【补充要求】" + brief["extra"])
    return lines


def list_styles():
    """返回内置风格 id 列表（目录下有 style.json 的即算）。"""
    out = []
    if os.path.isdir(STYLE_ROOT):
        for name in sorted(os.listdir(STYLE_ROOT)):
            if os.path.isfile(os.path.join(STYLE_ROOT, name, "style.json")):
                out.append(name)
    return out


def _variant_topic_template(v):
    if v.get("topic_template"):
        return v["topic_template"]
    return (
        "扁平化知识信息图海报，横版 {ratio}，{background}；{palette}。\n"
        "顶部居中是大号{title_style}标题「{topic}」，标题下方一行细体副标题「—— {subtitle} ——」。\n"
        "{structure}，画面中用深灰色粗体中文依次写着{labels}，相邻板块之间用清晰的小箭头或连线串联。\n"
        "底部居中并排 {k} 个彩色圆角胶囊标签，文字分别是{pills}。\n"
        "{constraints}\n"
        "画面构图均衡，细节精致，层次分明，留白充足；无人物肖像、无品牌标志、无水印。"
    )


def _variant_card_template(v):
    if v.get("card_template"):
        return v["card_template"]
    return (
        "扁平化知识信息图海报，横版 {ratio}，{background}；{palette}。\n"
        "顶部居中是大号{title_style}标题「{title}」，标题下方一行细体副标题「—— {subtitle} ——」。\n"
        "{structure}，画面中用深灰色粗体中文依次写着{labels}。\n"
        "{constraints}\n"
        "画面干净、留白充足，只表现主题与概念关系，不写题目答案或结论；无人物肖像、无品牌标志、无水印。"
    )


def _variant_fill(tpl, v):
    motifs = v.get("motifs") or ""
    if isinstance(motifs, list):
        motifs = "、".join(str(x) for x in motifs if x)
    return (tpl.replace("{background}", str(v.get("background") or ""))
               .replace("{palette}", str(v.get("palette") or ""))
               .replace("{motifs}", motifs)
               .replace("{title_style}", str(v.get("title_style") or "深藏青粗体衬线"))
               .replace("{structure}", str(v.get("structure") or "中部横向一排淡彩圆角卡片")))


def apply_style_variant(data, variant_id):
    """把 style.json 的 variant 合并进根风格，生成可直接用于提示词的风格对象。"""
    variants = data.get("variants") or {}
    if not isinstance(variants, dict) or variant_id not in variants:
        raise SystemExit("未知绘图风格变体：%s:%s（可选：%s）" % (
            data.get("id", "?"), variant_id, " / ".join(sorted(variants)) or "无"))
    v = variants[variant_id] if isinstance(variants[variant_id], dict) else {}
    out = dict(data)
    out["id"] = data.get("id") or ""
    out["variant"] = variant_id
    out["variant_name"] = v.get("name") or variant_id
    out["name"] = "%s · %s" % (data.get("name") or out["id"], out["variant_name"])
    out["summary"] = v.get("summary") or out.get("summary") or ""
    out["_variant"] = v
    out["_style_key"] = "%s:%s" % (out["id"], variant_id)
    if v.get("constraints"):
        out["constraints"] = v["constraints"]
    if isinstance(v.get("poster"), dict):
        out["poster"] = v["poster"]
    out["topic_template"] = _variant_fill(_variant_topic_template(v), v)
    out["card_template"] = _variant_fill(_variant_card_template(v), v)
    if v.get("examples"):
        out["examples"] = list(v["examples"])
    return out


def load_style(style=None):
    """读取内置风格定义（style.json），支持 <style>:<variant>；auto 请走 resolve_style。"""
    sid = str(style or DEFAULT_STYLE).strip() or DEFAULT_STYLE
    if sid == "none":
        return {"id": "none", "name": "无风格", "_dir": STYLE_ROOT, "constraints": [], "examples": []}
    if sid == "auto":
        raise SystemExit("auto 是自动风格选择模式，请使用 resolve_style() 或直接运行 topic/render")
    base_id, _, variant_id = sid.partition(":")
    path = os.path.join(STYLE_ROOT, base_id, "style.json")
    if not os.path.isfile(path):
        raise SystemExit("未知绘图风格：%s（可选：auto / %s）" % (sid, " / ".join(list_styles()) or "cankao"))
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError as e:
        raise SystemExit("风格定义无法解析（%s）：%s" % (path, e))
    data["_dir"] = os.path.dirname(path)
    data["_style_key"] = base_id
    if variant_id:
        data = apply_style_variant(data, variant_id)
    data["_examples_abs"] = [os.path.join(data["_dir"], e) for e in (data.get("examples") or [])]
    return data


def load_style_file(path):
    """读取 --style-file 指定的自定义风格 JSON（按内容临时使用，不写入公共风格库）。"""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise SystemExit("风格文件不存在：%s" % p)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise SystemExit("风格文件无法解析（%s）：%s" % (p, e))
    if not isinstance(data, dict):
        raise SystemExit("风格文件必须是 JSON 对象：%s" % p)
    data.setdefault("id", p.stem)
    data.setdefault("name", data["id"])
    data["_dir"] = str(p.parent)
    data["_style_file"] = str(p)
    data.setdefault("constraints", list(TEXT_CONSTRAINTS))
    data.setdefault("format_policy", "template")
    if data.get("variants") and data.get("variant"):
        data = apply_style_variant(data, data["variant"])
    if not data.get("topic_template"):
        raise SystemExit("风格文件缺少 topic_template：%s" % p)
    if not data.get("card_template"):
        data["card_template"] = data["topic_template"]
    data["_examples_abs"] = [os.path.join(str(p.parent), e) if not os.path.isabs(e) else e
                             for e in (data.get("examples") or [])]
    return data


def _clip_label(text, limit=6):
    """把标签压到短词长度；含英文术语时按词边界保留完整，避免 Ontology→Ontolo 这类拦腰截断。"""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= limit:
        return s
    if re.search(r"[A-Za-z]", s):
        kept = ""
        for tok in s.split(" "):
            cand = (kept + " " + tok).strip()
            if len(cand) <= max(limit, 16):
                kept = cand
            else:
                break
        if kept and len(kept) >= min(len(s), 4):
            return kept
    return s[:limit] if len(s) > limit else s


def apply_topic_outline(profile, outline):
    """把 --outline 的标题/板块/关键词写入 profile，确保提示词、指纹、图注与排版使用同一份大纲。"""
    if not isinstance(outline, dict):
        return profile
    out = dict(profile)
    title = re.sub(r"\s+", " ", str(outline.get("title") or "")).strip()
    if title:
        out["topic"] = title
    labels, items = [], []
    for sec in outline.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        label = re.sub(r"\s+", " ", str(sec.get("label") or "")).strip()
        if not label or label in labels:
            continue
        labels.append(label)
        for x in sec.get("items") or []:
            it = re.sub(r"\s+", " ", str(x or "")).strip()
            if it and it != label and it not in items:
                items.append(it)
    if labels:
        out["sections"] = labels[:6]
        out["branches"] = items[:12] or labels[:6]
        out["categories"] = []
        out["card_labels"] = []
    return out


def _style_constraints(st):
    items = st.get("constraints") or []
    return "【硬约束】" + " ".join("%d) %s" % (i + 1, c) for i, c in enumerate(items)) if items else ""


def _ratio_label(width, height):
    g = math.gcd(int(width), int(height)) or 1
    return "%d:%d" % (int(width) // g, int(height) // g)


def _fill_template(tpl, **kw):
    """只替换已知占位符，避免用户文案里的花括号导致 format 报错。"""
    out = tpl
    for k, v in kw.items():
        out = out.replace("{%s}" % k, str(v))
    return out


DOMAIN_KEYWORDS = {
    "institution": ["政务", "政务服务", "帮办", "代办", "窗口", "审批", "办件", "便民", "受理",
                    "一网通办", "申报", "许可", "备案", "接诉即办", "民生", "台账",
                    "规范", "制度", "管理", "流程", "职责", "考核", "标准", "办法", "细则", "指南",
                    "评审", "需求", "调研", "条款", "项目经理", "交付", "合规", "纪律", "检查"],
    "tech": ["代码", "架构", "接口", "服务", "模块", "系统", "部署", "开发", "研发", "前端", "后端",
             "框架", "源码", "调用", "函数", "类图", "工程", "技术", "数据流", "API", "微服务",
             "容器", "中间件", "网关", "编译", "调试", "运维", "组件", "脚本"],
    "data": ["数据模型", "实体", "表结构", "主键", "外键", "字段", "ER", "数据库", "关系", "数据表", "索引", "模型"],
    "humanities": ["历史", "文学", "哲学", "诗歌", "人物", "朝代", "文化", "地理", "艺术", "书", "理论",
                   "科举", "诗词", "古典", "文明", "思想", "史学", "人文", "典籍", "文物"],
    "safety": ["安全", "攻防", "漏洞", "应急", "告警", "隐患", "风险", "故障", "监控", "审计",
               "加密", "密钥", "权限", "越权", "隔离", "防护", "渗透", "入侵", "攻击", "鉴权"],
}
# 领域强特征词（权重 2）：出现一次即可确立领域归属，避免“制度/流程/管理”等通用词把人文/技术专题误判成制度规范
DOMAIN_STRONG_KEYWORDS = {
    "institution": {"政务", "政务服务", "帮办", "代办", "窗口", "审批", "办件", "便民", "受理",
                    "一网通办", "申报", "许可", "备案", "接诉即办", "台账", "职责", "考核", "细则",
                    "办法", "条款", "合规", "纪律", "项目经理"},
    "tech": {"代码", "架构", "接口", "服务", "模块", "系统", "部署", "开发", "研发", "前端", "后端",
             "框架", "源码", "调用", "函数", "类图", "工程", "数据流", "API", "微服务", "容器",
             "中间件", "网关", "编译", "调试", "运维"},
    "data": {"数据模型", "实体", "表结构", "主键", "外键", "字段", "ER", "数据库", "关系", "数据表", "索引"},
    "humanities": {"历史", "文学", "哲学", "诗歌", "朝代", "文化", "科举", "诗词", "古典", "文明",
                   "思想", "史学", "典籍", "文物", "人文"},
    "safety": {"安全", "攻防", "漏洞", "应急", "告警", "隐患", "风险", "故障", "审计", "加密",
               "密钥", "渗透", "入侵", "防护", "鉴权"},
}

SIGNAL_LAYOUTS = {
    "steps": ("流程脉络图", "中部横向一排 3–5 张圆角卡片，按第 1 步→第 5 步的顺序用箭头或连线串联，每张卡片配一个编号徽章与线性图标"),
    "swimlane": ("主题泳道图", "中部并排 3–5 条圆角泳道/能力列，每列顶部一个彩色标题胶囊，列内纵向排 2–3 张白色小卡片，卡片左侧配小图标"),
    "layers": ("分层结构图", "中部自左向右并排 3–5 个同色系渐变大色块表示层级，每块顶部有层级名称胶囊，块内配线性图标与短词，块间用粗箭头串联"),
    "pitfalls": ("风险警示图", "中部 2×2 或一排 4–5 张浅色警示卡片，每张卡片含警示三角、粗体风险名与一行短词，重点词用红橙色强调"),
    "relations": ("关系网络图", "中部 2–3 个核心实体大色块与 3–4 个关联实体小卡片分列左右，块间用曲线连接并标出关系词"),
    "topology": ("组件拓扑图", "中部中央一张核心入口卡片，左右各排 2–3 张组件卡片，细箭头从组件汇向中心，配彩色小图标"),
    "checklist": ("条款清单图", "中部横向一排 4–5 张淡彩圆角竖卡，每张卡片顶部是圆形徽章图标，卡片内写简短要点词，卡片间用细色条或勾选符号串联"),
    "dark": ("深色主题图", "中部一排 4–5 张深色玻璃卡片，卡片顶部是霓虹渐变方块图标，卡片内用白色粗体写短词，底部配发光胶囊标签"),
    "concept": ("核心概念图", "中部 3–5 张圆角概念卡片围绕一个中心主题排布，卡片间用细线连接，每张卡片配一个简洁线性图标"),
}

DOMAIN_STYLE_PRESETS = {
    "institution": {
        "label": "制度规范", "palette": "米白纸底 + 政务深蓝主色 + 朱红点题",
        "background": "米白到浅灰蓝纸感渐变底，淡金细边框与轻微纸张纹理",
        "motifs": "左上与右下淡墨回纹角饰、底部极淡的政务建筑线条剪影、文件/印章/对勾线性图标",
        "title_style": "深蓝粗宋体",
        "structure": "中部横向一排米白与浅蓝圆角卡片，卡片顶部有深蓝与朱红点缀的圆形编号徽章，卡片内用深灰粗体中文写短词，卡片之间用细红蓝箭头串联",
        "subject": "制度规范与业务流程",
    },
    "tech": {
        "label": "技术研发", "palette": "冷灰蓝底 + 青蓝与靛蓝模块 + 少量橙色强调",
        "background": "浅灰蓝到冷白渐变底，淡青细网格与轻量几何连线",
        "motifs": "终端窗口、齿轮、代码括号、节点与接口插头线性图标",
        "title_style": "深藏青粗黑体",
        "structure": "中部按左到右流程排列 3–5 个青蓝渐变圆角模块，模块顶部有编号胶囊，块内配线性图标与短词，块间用代码感箭头连接",
        "subject": "技术架构与实现流程",
    },
    "data": {
        "label": "数据模型", "palette": "暖灰白底 + 橙/青/靛蓝实体色块 + 细灰连线",
        "background": "暖灰到米白渐变底，淡灰网格与轻微点阵纹理",
        "motifs": "数据表、实体方块、主键钥匙、关系连线与字段标签图标",
        "title_style": "深灰粗黑体",
        "structure": "中部以左右分布展示 2–3 个核心实体色块与 3–4 个关联实体卡片，块间用曲线连接并标注关系词",
        "subject": "数据实体与关系",
    },
    "humanities": {
        "label": "人文教材", "palette": "暖米色纸底 + 墨绿与赭石点缀",
        "background": "暖米色到浅赭纸感渐变底，淡墨细线边框与书页纹理",
        "motifs": "书卷、竹简、印章、古典窗格与毛笔线条图标",
        "title_style": "深墨绿粗宋体",
        "structure": "中部横向一排暖米色与淡墨绿圆角卡片，卡片顶部是赭石圆形小徽章，卡片内写短词，卡片间用墨线箭头串联",
        "subject": "人文脉络与核心概念",
    },
    "safety": {
        "label": "风险安全", "palette": "深墨蓝暗底 + 琥珀/朱红警示 + 青色描边",
        "background": "深墨蓝到午夜蓝渐变暗底，微弱网格与青光描边",
        "motifs": "盾牌、锁、警示三角、警报灯与网络节点线性图标",
        "title_style": "白色粗体，关键词用琥珀色强调",
        "structure": "中部一排深色玻璃卡片，卡片顶部是琥珀或青色渐变警示图标，卡片内用白色粗体写短词，底部配发光胶囊标签",
        "subject": "风险防控与安全要点",
    },
    "general": {
        "label": "综合知识", "palette": "暖灰米白底 + 青绿与赭石几何色块",
        "background": "暖灰到米白柔和渐变底，淡色几何色块与细线分隔",
        "motifs": "抽象知识节点、圆点、连接线与简洁线性几何图标",
        "title_style": "深灰粗体无衬线",
        "structure": "中部 3–5 张圆角概念卡片围绕中心排布，卡片顶部配几何徽章与线性图标，卡片间用细线连接",
        "subject": "专题核心概念",
    },
}


DOMAIN_POSTER_PRESETS = {
    "institution": {
        "theme": "light", "title_font": "serif", "accent": "#B3261E",
        "bg": "linear-gradient(180deg,#FFFDF8 0%,#FBF5EA 52%,#F3E8D4 100%)",
        "ink": "#4A1C17", "sub": "#8A6A4F", "muted": "#8B7A66",
        "palette": ["#B3261E", "#C08A2E", "#2B4A6F", "#3F7A5A", "#A65E2E", "#3B5B8C"],
        "decor": ["paper", "meander", "seal"],
        "card": {"bg": "#FFFDF8", "border": "rgba(179,38,30,.20)", "radius": 12,
                 "shadow": "0 8px 18px -12px rgba(90,40,20,.28)"},
        "badge": {"radius": "12px", "bg": "linear-gradient(135deg,var(--l) 0%,var(--c) 100%)",
                  "shadow": "0 8px 16px -8px var(--sh)"},
        "pill": {"bg": "rgba(255,253,248,.92)", "border": "rgba(179,38,30,.38)", "color": "#8E1F1F",
                 "shadow": "0 4px 12px -8px rgba(90,40,20,.3)"},
        "mini_bg": "#FFFFFF",
        "bg_prompt": "扁平化政务公开海报纯背景，横版，米白到暖象牙色纸感柔和渐变；淡墨回纹角饰、底部极淡政务柱廊剪影、右上朱红印章纹样，中部大面积留白。留白充足，无水印，无品牌标志。",
    },
    "tech": {
        "theme": "light", "title_font": "sans", "accent": "#1F6FEB",
        "bg": "linear-gradient(180deg,#F7FAFF 0%,#EDF4FF 55%,#E1ECFB 100%)",
        "ink": "#10233D", "sub": "#4F6788", "muted": "#64748B",
        "palette": ["#2F6FEB", "#12A5B8", "#5B5FEF", "#0E9F6E", "#F08C2E", "#3D5A80"],
        "decor": ["grid", "circuit"],
        "card": {"bg": "rgba(255,255,255,.96)", "border": "#D3E2F6", "radius": 14,
                 "shadow": "0 10px 22px -14px rgba(19,60,120,.35)"},
        "badge": {"radius": "12px", "bg": "linear-gradient(135deg,var(--l) 0%,var(--c) 100%)",
                  "shadow": "0 8px 16px -8px var(--sh)"},
        "pill": {"bg": "#FFFFFF", "border": "#C6DAF5", "color": "#1F5FBF",
                 "shadow": "0 4px 12px -8px rgba(19,60,120,.3)"},
        "mini_bg": "#FFFFFF",
        "bg_prompt": "扁平化科技研发海报纯背景，横版，冷白到浅灰蓝的柔和渐变；淡蓝色细网格背景，左下与右上角青色电路走线与节点圆点，中部大面积留白。留白充足，无水印，无品牌标志。",
    },
    "data": {
        "theme": "light", "title_font": "sans", "accent": "#E07B2E",
        "bg": "linear-gradient(180deg,#FBFBF9 0%,#F4F3EE 55%,#EAECF4 100%)",
        "ink": "#1F2937", "sub": "#5B6472", "muted": "#6B7280",
        "palette": ["#E07B2E", "#12A5B8", "#5B5FEF", "#0E9F6E", "#3D5A80", "#C08A2E"],
        "decor": ["dots"],
        "card": {"bg": "#FFFFFF", "border": "rgba(70,80,100,.16)", "radius": 14,
                 "shadow": "0 10px 22px -14px rgba(40,50,70,.30)"},
        "badge": {"radius": "50%", "bg": "radial-gradient(circle at 34% 26%,var(--l) 0%,var(--c) 70%)",
                  "shadow": "0 8px 16px -8px var(--sh)"},
        "pill": {"bg": "#FFFFFF", "border": "rgba(70,80,100,.24)", "color": "#334155",
                 "shadow": "0 4px 12px -8px rgba(40,50,70,.28)"},
        "mini_bg": "#FFFFFF",
        "bg_prompt": "扁平化数据模型海报纯背景，横版，暖灰到米白柔和渐变；淡灰色点阵纹理与细线，左下与右上角几何节点连线，中部大面积留白。留白充足，无水印，无品牌标志。",
    },
    "humanities": {
        "theme": "light", "title_font": "serif", "accent": "#8C3B32",
        "bg": "linear-gradient(180deg,#FBF6EA 0%,#F5ECD9 55%,#EDE0C6 100%)",
        "ink": "#2E2A22", "sub": "#6B5B45", "muted": "#7C6B57",
        "palette": ["#2F5D50", "#A6693A", "#8C3B32", "#4A5A7A", "#6B7F4E", "#9A7B4F"],
        "decor": ["ink", "seal"],
        "card": {"bg": "#FFFBF0", "border": "rgba(90,70,45,.22)", "radius": 10,
                 "shadow": "0 8px 18px -14px rgba(70,50,30,.35)"},
        "badge": {"radius": "50%", "bg": "radial-gradient(circle at 34% 26%,var(--l) 0%,var(--c) 72%)",
                  "shadow": "0 6px 14px -8px var(--sh), 0 0 0 4px rgba(255,251,240,.9)"},
        "pill": {"bg": "rgba(255,251,240,.9)", "border": "rgba(140,59,50,.35)", "color": "#6E2E27",
                 "shadow": "0 4px 10px -8px rgba(70,50,30,.3)"},
        "mini_bg": "#FFFDF6",
        "bg_prompt": "扁平化人文教材海报纯背景，横版，暖米色到浅赭石色纸感柔和渐变；底部淡墨色水墨远山剪影与留白雾气，左上角飞白毛笔笔触，右上角一枚朱红小印章，中部大面积留白。留白充足，无水印，无品牌标志。",
    },
    "safety": {
        "theme": "dark", "title_font": "sans", "accent": "#F5A623",
        "bg": "linear-gradient(180deg,#0A1424 0%,#0D2036 55%,#0F2B46 100%)",
        "ink": "#EAF2FF", "sub": "#9DB7D9", "muted": "#9FB3CF",
        "palette": ["#F5A623", "#E5484D", "#20C2D6", "#3B82F6", "#F59E0B", "#8B5CF6"],
        "decor": ["hex", "radar"],
        "card": {"bg": "linear-gradient(180deg,rgba(255,255,255,.10) 0%,rgba(255,255,255,.04) 100%)",
                 "border": "rgba(255,255,255,.20)", "radius": 14,
                 "shadow": "0 14px 28px -16px rgba(0,0,0,.65)"},
        "badge": {"radius": "12px", "bg": "linear-gradient(135deg,var(--l) 0%,var(--c) 100%)",
                  "shadow": "0 8px 18px -6px var(--sh)"},
        "pill": {"bg": "rgba(255,255,255,.10)", "border": "rgba(255,255,255,.28)", "color": "#FFD98A",
                 "shadow": "0 4px 14px -8px rgba(0,0,0,.5)"},
        "mini_bg": "rgba(255,255,255,.10)",
        "bg_prompt": "扁平化安全警示海报纯背景，横版，深墨蓝到午夜蓝的柔和渐变；淡青色六边形网格与右上角雷达同心圆环，中部大面积留白。留白充足，无水印，无品牌标志。",
    },
    "general": {
        "theme": "light", "title_font": "sans", "accent": "#3E8E7E",
        "bg": "linear-gradient(180deg,#FAF8F3 0%,#F3EFE6 55%,#ECEFE8 100%)",
        "ink": "#2B2F2A", "sub": "#6B6A5E", "muted": "#78766A",
        "palette": ["#3E8E7E", "#C08A2E", "#4A5A7A", "#6B7F4E", "#A6693A", "#3B5B8C"],
        "decor": ["dots"],
        "card": {"bg": "#FFFDF8", "border": "rgba(90,95,80,.18)", "radius": 14,
                 "shadow": "0 10px 22px -14px rgba(60,60,40,.30)"},
        "badge": {"radius": "50%", "bg": "radial-gradient(circle at 34% 26%,var(--l) 0%,var(--c) 70%)",
                  "shadow": "0 8px 16px -8px var(--sh)"},
        "pill": {"bg": "#FFFDF8", "border": "rgba(90,95,80,.26)", "color": "#3F4A40",
                 "shadow": "0 4px 12px -8px rgba(60,60,40,.28)"},
        "mini_bg": "#FFFDF8",
        "bg_prompt": "扁平化知识概念海报纯背景，横版，暖灰米白柔和渐变；淡色几何圆点与细线分隔，中部大面积留白。留白充足，无水印，无品牌标志。",
    },
}


def _poster_family_contract(theme, title_font, accent, bg, ink, sub, muted, palette,
                            decor, bg_prompt, card_bg, card_border, card_shadow,
                            pill_bg, pill_border, pill_color, radius=14):
    """构造一套 poster 视觉家族契约（皮肤 + 卡片 + 徽章 + 胶囊 + 底图 prompt）。"""
    return {
        "theme": theme, "title_font": title_font, "accent": accent, "bg": bg,
        "ink": ink, "sub": sub, "muted": muted, "palette": list(palette),
        "decor": list(decor), "bg_prompt": bg_prompt,
        "card": {"bg": card_bg, "border": card_border, "radius": radius, "shadow": card_shadow},
        "badge": {"radius": "12px", "bg": "linear-gradient(135deg,var(--l) 0%,var(--c) 100%)",
                  "shadow": "0 8px 16px -8px var(--sh)"},
        "pill": {"bg": pill_bg, "border": pill_border, "color": pill_color,
                 "shadow": "0 4px 12px -8px rgba(20,40,80,.30)"},
        "mini_bg": "#FFFFFF" if theme == "light" else "rgba(255,255,255,.10)",
    }


# 视觉家族库：cankao 系通用命中与动态设计风格按内容指纹在其中轮换（确定性，同专题稳定、不同专题不同脸）。
# 只收录浅色家族：深色统一由 --theme dark / DARK_GENERIC 兜底，命名风格包（gov/tech/safety…）不走家族轮换。
POSTER_SKIN_FAMILIES = [
    {"id": "bay", "domains": ["tech", "data", "general"], "contract": _poster_family_contract(
        "light", "sans", "#1F7AE0", "linear-gradient(180deg,#F5FAFF 0%,#E4F0FC 55%,#D8E9FA 100%)",
        "#12263F", "#4F6788", "#64748B",
        ["#1F7AE0", "#12A5B8", "#3B82F6", "#0E9F6E", "#5B5FEF", "#F08C2E"],
        ["grid"],
        "扁平化知识海报纯背景，横版，冷白到浅海湾蓝的柔和渐变；淡蓝色细网格与右上角柔和光斑，左下角淡蓝波浪色带，中部大面积留白。留白充足，无水印，无品牌标志。",
        "#FFFFFF", "#C9DDF3", "0 10px 22px -14px rgba(19,60,120,.35)",
        "#FFFFFF", "#C9DDF3", "#1F5FBF")},
    {"id": "jade", "domains": ["general", "humanities", "data"], "contract": _poster_family_contract(
        "light", "sans", "#0E9F6E", "linear-gradient(180deg,#F4FBF7 0%,#E6F4EE 55%,#DDEFE7 100%)",
        "#14322A", "#4F6B60", "#6B7F74",
        ["#0E9F6E", "#12A5B8", "#3E8E7E", "#6B7F4E", "#C08A2E", "#3B5B8C"],
        ["dots"],
        "扁平化知识海报纯背景，横版，浅青白到青瓷绿的柔和渐变；淡绿色圆点阵与左上角淡青叶片色块，中部大面积留白。留白充足，无水印，无品牌标志。",
        "#FFFFFF", "#BFE3D2", "0 10px 22px -14px rgba(20,90,60,.32)",
        "#FFFFFF", "#BFE3D2", "#0B7A52")},
    {"id": "amber", "domains": ["institution", "humanities", "general"], "contract": _poster_family_contract(
        "light", "serif", "#B98125", "linear-gradient(180deg,#FFFBF2 0%,#F8EEDB 55%,#F2E4C8 100%)",
        "#3F2D14", "#8A6A4F", "#8B7A66",
        ["#B98125", "#B3261E", "#2B4A6F", "#3F7A5A", "#A65E2E", "#3B5B8C"],
        ["paper", "meander"],
        "扁平化知识海报纯背景，横版，米白到暖金的宣纸感柔和渐变；淡金细边框与左上右下淡墨回纹角饰，中部大面积留白。留白充足，无水印，无品牌标志。",
        "#FFFDF8", "rgba(185,129,37,.28)", "0 8px 18px -12px rgba(90,50,20,.28)",
        "#FFFDF8", "rgba(185,129,37,.38)", "#8A5A12", radius=12)},
    {"id": "violet", "domains": ["tech", "data", "general"], "contract": _poster_family_contract(
        "light", "sans", "#6D5BE0", "linear-gradient(180deg,#F8F7FF 0%,#ECE9FC 55%,#E2DEFA 100%)",
        "#241C4D", "#5E5488", "#6E6790",
        ["#6D5BE0", "#8B6CF6", "#3B82F6", "#0E9F6E", "#E8483F", "#12A5B8"],
        ["circuit"],
        "扁平化知识海报纯背景，横版，冷白到淡紫的柔和渐变；淡紫色电路走线与节点圆点分布在左下与右上角，中部大面积留白。留白充足，无水印，无品牌标志。",
        "#FFFFFF", "#D4CFF5", "0 10px 22px -14px rgba(80,60,160,.35)",
        "#FFFFFF", "#D4CFF5", "#4A3FBF")},
    {"id": "coral", "domains": ["humanities", "general", "institution"], "contract": _poster_family_contract(
        "light", "serif", "#C65560", "linear-gradient(180deg,#FFF6F4 0%,#FCE9E4 55%,#F8DCD4 100%)",
        "#46201E", "#8A5A54", "#8F7268",
        ["#C65560", "#E07B2E", "#8C3B32", "#4A5A7A", "#3E8E7E", "#C08A2E"],
        ["ink", "seal"],
        "扁平化知识海报纯背景，横版，暖白到珊瑚粉的柔和渐变；淡墨水墨笔触与右上角一枚朱红小印章，中部大面积留白。留白充足，无水印，无品牌标志。",
        "#FFFBF6", "rgba(198,85,96,.26)", "0 8px 18px -14px rgba(120,40,40,.30)",
        "#FFFBF6", "rgba(198,85,96,.35)", "#A03A44", radius=12)},
    {"id": "slate", "domains": ["data", "institution", "tech", "general"], "contract": _poster_family_contract(
        "light", "sans", "#2F6F8F", "linear-gradient(180deg,#F7FAFB 0%,#EAF1F4 55%,#E1EBF0 100%)",
        "#1C2A33", "#5B6B76", "#6B7B85",
        ["#2F6F8F", "#12A5B8", "#5B5FEF", "#0E9F6E", "#3D5A80", "#E07B2E"],
        ["minimal"],
        "扁平化知识海报纯背景，横版，冷白到浅石墨蓝灰的柔和渐变；极简细线分隔与少量淡灰几何色块，中部大面积留白。留白充足，无水印，无品牌标志。",
        "#FFFFFF", "#C3D4DD", "0 10px 22px -14px rgba(30,60,80,.30)",
        "#FFFFFF", "#C3D4DD", "#255871")},
    {"id": "moss", "domains": ["humanities", "general"], "contract": _poster_family_contract(
        "light", "serif", "#2F5D50", "linear-gradient(180deg,#F5F8F2 0%,#E9F0E2 55%,#DFEAD6 100%)",
        "#1F3328", "#5E6E56", "#6E7B64",
        ["#2F5D50", "#6B7F4E", "#C08A2E", "#8C3B32", "#4A5A7A", "#0E9F6E"],
        ["dots", "seal"],
        "扁平化知识海报纯背景，横版，浅灰绿到松林绿的柔和渐变；淡绿色圆点纹理与右上角一枚墨绿小印章，中部大面积留白。留白充足，无水印，无品牌标志。",
        "#FCFDF8", "rgba(47,93,80,.26)", "0 8px 18px -14px rgba(30,60,45,.32)",
        "#FCFDF8", "rgba(47,93,80,.35)", "#24473D", radius=12)},
]


def pick_skin_family(profile, evaluation=None):
    """按内容指纹 + 领域从视觉家族库确定性选族：同专题稳定复现，不同专题自然分散。"""
    ev = evaluation or collect_style_signals(profile or {})
    domain = ev.get("domain") or "general"
    cands = [f for f in POSTER_SKIN_FAMILIES if domain in f["domains"]] or list(POSTER_SKIN_FAMILIES)
    key = hashlib.sha1((_profile_text(profile or {}) + "|" + domain).encode("utf-8")).hexdigest()
    fam = cands[int(key[:8], 16) % len(cands)]
    return fam["id"], json.loads(json.dumps(fam["contract"]))


def adapt_poster_contract(style_sel, profile, contract):
    """皮肤动态化：通用 cankao 系命中（GA成都固定皮肤）按内容指纹换视觉家族；
    命名风格包（gov/tech/humanities/safety/minimal/paper）、显式 --style / style_file 保持原样。
    版式/深浅策略（layout、layout_policy、theme、alt）沿用原契约，只替换视觉层。"""
    sel = style_sel or {}
    sid = str(sel.get("style") or "")
    source = str(sel.get("source") or "")
    base_id = sid.split(":")[0]
    if source in ("builtin", "variant") and base_id == "cankao" and isinstance(contract, dict):
        fid, fam = pick_skin_family(profile)
        out = fam
        for k in ("layout", "layout_policy", "theme", "alt"):
            if contract.get(k) is not None:
                out[k] = contract[k]
        out["template"] = "skin-" + fid
        return out
    return contract


def _profile_text(profile):
    parts = []
    for key in ("topic", "type_mix"):
        v = profile.get(key)
        if v and str(v) not in parts:
            parts.append(str(v))
    for key in ("categories", "concepts", "sections", "branches", "card_labels"):
        vals = profile.get(key) or []
        if isinstance(vals, str):
            vals = [vals]
        for x in vals:
            s = re.sub(r"\s+", " ", str(x or "")).strip()
            if s and s not in parts:
                parts.append(s)
    return "\n".join(parts)


def _count_term(text, term):
    t = str(term or "").strip()
    if not t:
        return 0
    if re.fullmatch(r"[A-Za-z0-9_+#.\- ]+", t):
        return len(re.findall(r"(?<![A-Za-z0-9_])" + re.escape(t) + r"(?![A-Za-z0-9_])",
                              text or "", flags=re.I))
    return (text or "").count(t)


def collect_style_signals(profile):
    """从专题/单卡内容提取风格信号：领域、关键词命中与各版式候选打分。"""
    text = _profile_text(profile or {})
    domain_scores = {}
    for dom, kws in DOMAIN_KEYWORDS.items():
        strong = DOMAIN_STRONG_KEYWORDS.get(dom) or set()
        sc = 0
        for kw in kws:
            c = _count_term(text, kw)
            if c:
                sc += c * (2 if kw in strong else 1)
        if sc:
            domain_scores[dom] = sc
    domain = max(domain_scores, key=lambda k: (domain_scores[k], k)) if domain_scores else "general"
    if domain_scores.get(domain, 0) < 2:
        domain = "general"
    candidates = []
    for sid in list_styles():
        try:
            base = load_style(sid)
        except SystemExit:
            continue
        variants = base.get("variants")
        if isinstance(variants, dict) and variants:
            for vid in variants:
                v = variants.get(vid)
                if not isinstance(v, dict):
                    continue
                candidates.append({"style": "%s:%s" % (sid, vid), "style_id": sid, "variant": vid,
                                   "priority": int(v.get("priority") or 50),
                                   "keywords": v.get("keywords") or [],
                                   "anti_keywords": v.get("anti_keywords") or [],
                                   "domains": v.get("domains") or v.get("content_domains") or []})
        elif not base.get("auto_exclude"):
            candidates.append({"style": sid, "style_id": sid, "variant": "",
                               "priority": int(base.get("priority") or 50),
                               "keywords": base.get("keywords") or [],
                               "anti_keywords": base.get("anti_keywords") or [],
                               "domains": base.get("content_domains") or base.get("domains") or []})
    scored = []
    signals = {}
    for cand in candidates:
        score = 0
        matched = []
        for kw in cand["keywords"]:
            c = _count_term(text, kw)
            if c:
                score += c
                matched.append({"term": kw, "count": c})
        for kw in cand["anti_keywords"]:
            c = _count_term(text, kw)
            if c:
                score -= 2 * c
                matched.append({"term": "排除:" + kw, "count": -2 * c})
        if domain in cand["domains"] and domain_scores.get(domain, 0) >= 2:
            score += 2
            matched.append({"term": "领域:" + domain, "count": 2})
        matched.sort(key=lambda x: (-x["count"], x["term"]))
        key = cand["variant"] or cand["style_id"]
        signals[key] = max(signals.get(key, -999), score)
        scored.append({"style": cand["style"], "style_id": cand["style_id"],
                       "variant": cand["variant"], "score": score,
                       "priority": cand["priority"], "matched": matched})
    scored.sort(key=lambda x: (-x["score"], -x["priority"], x["style"]))
    return {"text": text, "domain": domain, "domain_scores": domain_scores,
            "signals": signals, "candidates": scored}


def score_styles(profile):
    """对外可读的候选风格打分（按得分降序）。"""
    return collect_style_signals(profile)


def design_custom_style(profile, evaluation=None, root_style=None):
    """内置风格都不匹配时，按领域/结构/语气为当前专题重新设计一套专属风格。"""
    ev = evaluation or collect_style_signals(profile)
    domain = ev.get("domain") or "general"
    preset = DOMAIN_STYLE_PRESETS.get(domain) or DOMAIN_STYLE_PRESETS["general"]
    sig_scores = ev.get("signals") or {}
    layout_keys = [k for k in sig_scores if k in SIGNAL_LAYOUTS]
    top_signal = max(layout_keys, key=lambda k: (sig_scores[k], k)) if layout_keys else "concept"
    if sig_scores.get(top_signal, 0) <= 0:
        top_signal = "concept"
    layout_name, layout_structure = SIGNAL_LAYOUTS[top_signal]
    topic = str((profile or {}).get("topic") or "知识专题")
    fp = hashlib.sha1((_profile_text(profile) + "|" + domain + "|" + top_signal).encode("utf-8")).hexdigest()[:8]
    style_id = "custom-" + fp
    constraints = list((root_style or {}).get("constraints") or TEXT_CONSTRAINTS)
    subject = preset["subject"]
    topic_template = (
        "扁平化知识信息图海报，横版 {ratio}，%s；%s。\n"
        "顶部居中是大号%s标题「{topic}」，标题下方一行细体副标题「—— {subtitle} ——」。\n"
        "%s，画面中用深灰色粗体中文依次写着{labels}，相邻板块之间用清晰的小箭头或连线串联。\n"
        "底部居中并排 {k} 个圆角胶囊标签，文字分别是{pills}。\n"
        "{constraints}\n"
        "整体配色与母题围绕「%s」重新设计，不套用其他专题的固定装饰；画面构图均衡，细节精致，层次分明，留白充足；无人物肖像、无品牌标志、无水印。"
    ) % (preset["background"], preset["palette"], preset["title_style"],
         layout_structure, subject)
    card_template = (
        "扁平化知识信息图海报，横版 {ratio}，%s；%s。\n"
        "顶部居中是大号%s标题「{title}」，标题下方一行细体副标题「—— {subtitle} ——」。\n"
        "%s，画面中用深灰色粗体中文依次写着{labels}。\n"
        "{constraints}\n"
        "整体配色与母题围绕「%s」重新设计；画面干净、留白充足，只表现主题与概念关系，不写题目答案或结论；无人物肖像、无品牌标志、无水印。"
    ) % (preset["background"], preset["palette"], preset["title_style"],
         layout_structure, subject)
    domain_label = preset["label"]
    name = "%s · %s" % (domain_label, layout_name)
    best = (ev.get("candidates") or [{}])[0]
    # 动态设计的 poster 皮肤改从视觉家族库按内容指纹选族（原来每领域只有一套固定预设，同领域反复出图雷同）
    fid, family = pick_skin_family(profile, ev)
    design_basis = {
        "domain": domain,
        "domain_label": domain_label,
        "layout": layout_name,
        "layout_signal": top_signal,
        "signals": [{"layout": k, "score": v} for k, v in sorted(sig_scores.items(), key=lambda kv: -kv[1])[:5]],
        "matched_terms": best.get("matched") or [],
        "best_builtin": best.get("style"),
        "best_builtin_score": best.get("score", 0),
        "threshold": AUTO_STYLE_THRESHOLD,
        "palette": preset["palette"],
        "background": preset["background"],
        "motifs": preset["motifs"],
        "poster_family": fid,
        "poster_palette": family.get("palette"),
        "subject": topic,
        "why": "内置参考风格最高得分 %s 低于阈值 %s，主题领域与版式信号不匹配固定模板，因此重新设计专题专属风格" % (
            best.get("score", 0), AUTO_STYLE_THRESHOLD),
    }
    # poster 皮肤：视觉家族库按内容指纹选族，版式随结构信号
    poster = json.loads(json.dumps(family))
    poster.update({
        "template": "custom",
        "layout_policy": "fixed",
        "layout": tp.LAYOUT_BY_SIGNAL.get(top_signal, "row"),
    })
    data = {
        "id": style_id,
        "name": name,
        "summary": "为专题「%s」动态设计的%s风格" % (topic, layout_name),
        "source": "designed",
        "auto_generated": True,
        "domain": domain,
        "layout_signal": top_signal,
        "layout_name": layout_name,
        "palette": preset["palette"],
        "background": preset["background"],
        "motifs": preset["motifs"],
        "title_style": preset["title_style"],
        "structure": layout_structure,
        "sizes": {"topic": [1216, 688], "card": [1216, 688]},
        "prompt_style": "dynamic-design",
        "constraints": constraints,
        "examples": [],
        "poster": poster,
        "topic_template": topic_template,
        "card_template": card_template,
        "design_basis": design_basis,
    }
    data["_dir"] = ""
    data["_style_key"] = style_id
    data["_examples_abs"] = []
    return data


def _clean_style_for_disk(st):
    return {k: v for k, v in st.items()
            if not str(k).startswith("_") and k not in ("variants",)
            and not (isinstance(v, (list, dict)) and k == "examples" and v == [])}


def _safe_name(s, limit=24):
    x = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "-", str(s or "")).strip("-")
    return (x[:limit].strip("-") or "topic")


def resolve_style(style=None, profile=None, out_dir=None, style_file=None,
                  filename_hint="", root_style=None):
    """解析本次出图风格。

    - style_file：显式自定义风格文件；
    - style=None/auto：按内容画像动态匹配内置 variants；无匹配则自动设计专题专属风格；
    - style=cankao/paper/cankao:pitfalls：显式锁定，不参与自动匹配。
    返回 (style_obj, style_selection)。
    """
    if style_file:
        st = load_style_file(style_file)
        sel = {
            "mode": "style_file", "style": st.get("id") or Path(style_file).stem,
            "variant": st.get("variant") or "", "source": "style_file",
            "score": None, "matched_signals": [],
            "reason": "显式指定风格文件 %s，不参与动态匹配" % style_file,
            "reference_examples": st.get("examples") or [],
            "style_file": st.get("_style_file") or str(style_file),
        }
        return st, sel
    sid = str(style or DEFAULT_STYLE).strip() or DEFAULT_STYLE
    if sid == "auto":
        ev = collect_style_signals(profile or {})
        best = (ev.get("candidates") or [{}])[0]
        if best and best.get("score", 0) >= AUTO_STYLE_THRESHOLD:
            st = load_style(best["style"])
            terms = ["%s×%d" % (x["term"], x["count"]) if x["count"] != 1 else x["term"]
                     for x in best.get("matched") or []]
            sel = {
                "mode": "auto", "style": best["style"], "variant": best.get("variant") or "",
                "source": "variant" if best.get("variant") else "builtin",
                "score": best.get("score", 0), "matched_signals": best.get("matched") or [],
                "reason": "命中内置版式 %s（得分 %s：%s）" % (
                    best["style"], best.get("score", 0), "、".join(terms[:8]) or "领域匹配"),
                "domain": ev.get("domain"),
                "reference_examples": st.get("examples") or [],
            }
            return st, sel
        st = design_custom_style(profile or {}, ev, root_style=root_style or load_style("cankao"))
        path = ""
        if out_dir:
            fn = "style_custom.json" if not filename_hint else "style_custom-%s.json" % _safe_name(filename_hint)
            try:
                from pathlib import Path as _P
                p = _P(out_dir)
                p.mkdir(parents=True, exist_ok=True)
                path = str(p / fn)
                write_json_atomic(path, _clean_style_for_disk(st))
                st["_style_file"] = path
                st["_dir"] = str(p)
            except OSError:
                path = ""
        sel = {
            "mode": "auto", "style": st["id"], "variant": "", "source": "designed",
            "score": best.get("score", 0), "matched_signals": best.get("matched") or [],
            "reason": st.get("design_basis", {}).get("why") or "内置风格均不匹配，已自动设计专题专属风格",
            "domain": ev.get("domain"), "reference_examples": [],
            "design_basis": st.get("design_basis"),
            "best_builtin": best.get("style"), "best_builtin_score": best.get("score", 0),
            "considered": [{"style": c["style"], "score": c["score"],
                            "matched": [x["term"] for x in c.get("matched") or []]}
                           for c in (ev.get("candidates") or [])[:5]],
        }
        if path:
            sel["style_file"] = path
        return st, sel
    st = dict(load_style(sid))
    st.setdefault("format_policy", "template")
    variant = st.get("variant") or ""
    sel = {
        "mode": "explicit", "style": sid if ":" in sid else (st.get("id") or sid),
        "variant": variant, "source": "variant" if variant else "explicit",
        "score": None, "matched_signals": [],
        "reason": "显式指定风格 %s，保持锁定，不参与动态匹配" % sid,
        "reference_examples": st.get("examples") or [],
    }
    return st, sel


POSTER_LAYOUT_THRESHOLD = 3


def layout_signal_scores(profile):
    """结构版式信号打分（复用 cankao 各版式的关键词）：steps/swimlane/layers/pitfalls/relations/topology/checklist/dark。"""
    try:
        base = load_style("cankao")
    except SystemExit:
        return {}
    variants = base.get("variants") if isinstance(base.get("variants"), dict) else {}
    text = _profile_text(profile or {})
    out = {}
    for vid, v in variants.items():
        if not isinstance(v, dict):
            continue
        sc = 0
        for kw in v.get("keywords") or []:
            sc += _count_term(text, kw)
        for kw in v.get("anti_keywords") or []:
            sc -= 2 * _count_term(text, kw)
        out[vid] = sc
    return out


def choose_poster_layout(style_obj, profile):
    """排字合成版式：变体自带的 layout 优先；主题包按结构信号选版式（低于阈值用包默认）；否则固定默认。"""
    poster = (style_obj or {}).get("poster")
    if not isinstance(poster, dict):
        return "row"
    vlay = ((style_obj or {}).get("_variant") or {}).get("layout")
    if vlay:
        return tp.LAYOUT_BY_SIGNAL.get(vlay, "row")
    default = poster.get("layout") or "row"
    if poster.get("layout_policy") != "signal":
        return default
    scores = layout_signal_scores(profile)
    cands = [(sc, k) for k, sc in scores.items()
             if k in tp.LAYOUT_BY_SIGNAL and sc >= POSTER_LAYOUT_THRESHOLD]
    if not cands:
        return default
    cands.sort(key=lambda x: (-x[0], x[1]))
    return tp.LAYOUT_BY_SIGNAL.get(cands[0][1], default)


def style_profile_from_view(view, branches):
    """把单卡视图整理成风格匹配用的内容画像（只含主题面，不读答案）。"""
    labels = []
    for b in branches or []:
        v = b.get("value") if isinstance(b, dict) else b
        if v:
            labels.append(str(v))
    return {
        "topic": view.get("title") or "",
        "type_mix": view.get("type_label") or "",
        "categories": [view.get("category")] if view.get("category") else [],
        "concepts": [view.get("concept")] if view.get("concept") else [],
        "sections": labels[:4],
        "branches": labels,
        "card_labels": [view.get("title") or "", trim(view.get("question") or "", 40)],
    }


def _resolve_style_for_prompt(style, profile):
    if isinstance(style, dict):
        return style
    if not style or str(style) == "auto":
        return resolve_style("auto", profile=profile or {})[0]
    return load_style(style)


def build_styled_topic_prompt(profile, width, height, st):
    """用内置风格模板生成专题总结图提示词（cankao 等）。"""
    title = profile["topic"]
    sections = [_clip_label(x, 6) for x in (profile.get("sections") or profile.get("branches") or [title])]
    sections = [x for x in sections if x][:5] or [_clip_label(title, 6)]
    branches = []
    for x in (profile.get("branches") or []) + (profile.get("categories") or []):
        c = _clip_label(x, 6)
        if c and c not in sections and c not in branches:
            branches.append(c)
    pills = branches[:4]
    if len(pills) < 2:
        pills = (pills + ["知识地图", "核心板块", "一图看懂"])[:3]
    return _fill_template(
        st["topic_template"],
        ratio=_ratio_label(width, height),
        topic=title,
        subtitle="一图看懂本专题的板块与核心概念",
        n=len(sections),
        labels="".join("「%s」" % s for s in sections),
        k=len(pills),
        pills="".join("「%s」" % p for p in pills),
        constraints=_style_constraints(st),
    ) + "\n【用途】挂在专题里一条笔记上作整套笔记的总览图，要一眼看懂这个专题是什么。"


def build_styled_card_prompt(view, branches, width, height, st):
    """用内置风格模板生成单卡主题图提示词（只读卡面主题，不含答案；本机模型对中文小字易乱码，限制文字量）。"""
    title = trim(view["title"], 16) or "知识主题"
    labels = []
    for b in branches or []:
        c = _clip_label(b.get("value") or b.get("tag") or "", 4)
        if c and c not in labels:
            labels.append(c)
    if len(labels) < 2:
        for extra in (view.get("category"), view.get("type_label"), "核心概念"):
            c = _clip_label(extra, 4)
            if c and c not in labels:
                labels.append(c)
    labels = labels[:3]
    if view["type"] == "cloze":
        side = "这张填空题的配图显示在答案面（Extra），可适度强化答案记忆，但主体仍是主题结构。"
    else:
        side = "这张卡配图显示在正面：只表现主题与概念关系，绝对不要写出题目答案、结论或判据要点。"
    body = _fill_template(
        st["card_template"],
        ratio=_ratio_label(width, height),
        title=title,
        subtitle=(view.get("category") or "核心概念图"),
        n=len(labels),
        labels="".join("「%s」" % s for s in labels),
        constraints=_style_constraints(st),
    )
    return "\n".join([body, "【本机模型文字限制】除主标题外，画面只允许 %d 个短词卡片（%s），每张卡片只写这一个短词；"
                            "不要额外的灰色小字说明、不要英文长句、不要编号圆圈——本机扩散模型画小字中文易乱码。"
                      % (len(labels), "、".join("「%s」" % s for s in labels)), "【显示位置】" + side])


def _freeform_ratio_lines(width, height, format_brief=None):
    brief = format_brief or {}
    if brief.get("aspect") or brief.get("size"):
        return ("【画幅比例】%s（建议尺寸 %d×%d）。请在这一画幅内根据所选图片形式自主安排构图与留白。"
                % (_ratio_label(width, height), width, height))
    return ("【画幅比例】由你根据所选图片形式与信息密度自行决定（横版 16:9 / 4:3、方图 1:1、竖版 3:4 / 9:16 均可；"
            "基准参考 %d×%d，比例 %s，若内容更适合竖版长图或方图可灵活调整），以手机端清晰可读、主干一眼看懂为准。"
            % (width, height, _ratio_label(width, height)))


def build_freeform_card_prompt(view, branches, width, height, st=None, format_brief=None):
    """单卡主题图自由形式提示词：只给主题内容与硬约束，图片形式/构图/画幅由 AI 按内容决定。"""
    brief = format_brief or {}
    title = trim(view["title"], 24) or "知识主题"
    labels = []
    for b in branches or []:
        val = b.get("value") if isinstance(b, dict) else b
        c = trim(str(val or "").strip(), 12)
        if c and c not in labels:
            labels.append(c)
    if view["type"] == "cloze":
        side = "这张填空题的配图显示在答案面（Extra），可适度用视觉线索强化答案「%s」的记忆，但主体仍是主题本身。" % (
            view.get("answer") or title)
    else:
        side = ("这张卡配图显示在正面：只表现主题概念与外部关系，绝对不要写出题目答案、结论、数值或判据要点，避免剧透。")
    lines = [
        "请为一张 Anki 学习卡生成「主题说明配图」。它是帮助学习者理解当前主题的知识示意图，不是装饰插画，也不是书页/截图翻拍。",
        "",
        "【主题】%s" % title,
        "【题型与分类】%s%s" % (view.get("type_label") or view.get("type") or "知识卡",
                            (" · " + view["category"]) if view.get("category") else ""),
    ]
    if view.get("concept") and view["concept"] != title:
        lines.append("【核心概念】%s" % trim(view["concept"], 20))
    lines.append("【卡面主题陈述】%s" % trim(view.get("question") or title, 80))
    if labels:
        lines.append("【可参考的主题线索词（只作理解内容用，不必逐个写成图上标签）】%s"
                     % "、".join("「%s」" % x for x in labels[:5]))
    lines.append("")
    if brief.get("form") or brief.get("composition"):
        lines.append("【按给定创意方向出图】请遵循下面的指定形式与构图要求完成设计，并自行补齐细节：")
        lines.extend(_brief_direction_lines(brief))
    else:
        lines.append("【图片形式由你判断】不要默认套用「顶部标题 + 一排圆角卡片 + 底部胶囊标签」的固定海报模板。"
                     "请根据这个主题的本质选择最贴切的视觉形式——例如因果/流程示意、左右对比、结构剖面、关系网络、"
                     "时间演变、场景图解、概念隐喻插画或轻量信息图等——由你决定用哪种形式最能解释清楚这个知识点。")
        lines.append("【构图与风格由你判断】视觉重心、布局结构、图形语言、配色与质感（扁平、手绘、纸感、杂志插画、立体轴测等）"
                     "均由你按内容气质自主设计，只需保证层次清晰、重点突出。")
    if _soft_style_hint(st):
        lines.append(_soft_style_hint(st))
    lines.append(_freeform_ratio_lines(width, height, brief))
    lines.append(FREE_TEXT_RULES)
    lines.append("【显示位置与防剧透】" + side)
    lines.append(FREE_FORBID_RULES)
    return "\n".join(lines)


def build_card_prompt(view, branches, width, height, style=None, format_policy="auto", format_brief=None):
    """单卡主题图提示词：AI 路线默认由 AI 按内容自主决定形式；显式 --style/--style-file 或 template 用固定模板。"""
    st = _resolve_style_for_prompt(style, style_profile_from_view(view, branches))
    fp_mode = resolve_format_policy(st, format_policy)
    if fp_mode == "ai":
        return build_freeform_card_prompt(view, branches, width, height, st=st, format_brief=format_brief)
    if st.get("prompt_mode") == "builtin-paper" or not st.get("card_template"):
        return build_prompt(view, branches, width, height)
    return build_styled_card_prompt(view, branches, width, height, st)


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
    if origin == "ai_local":
        return "AI图：主题图「%s」，先看中心概念与分支关系" % title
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
    """专题总览图图注：自绘版标「（自绘）」不冒充 AI；排字合成（poster）/ai_local/ai 均不带「自绘」。"""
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


def build_freeform_topic_prompt(profile, width, height, st=None, format_brief=None):
    """专题总结图自由形式提示词：提供完整主题面素材，由 AI 按内容自主决定图片形式、构图、风格与画幅。"""
    brief = format_brief or {}
    title = profile["topic"]
    sections = [trim(str(x).strip(), 18) for x in (profile.get("sections") or []) if str(x or "").strip()]
    if not sections:
        sections = [trim(str(x).strip(), 18) for x in (profile.get("branches") or []) if str(x or "").strip()] or [title]
    branches = []
    for x in (profile.get("branches") or []) + (profile.get("concepts") or []):
        c = trim(str(x or "").strip(), 18)
        if c and c not in sections and c not in branches:
            branches.append(c)
    cats = [trim(str(x).strip(), 18) for x in (profile.get("categories") or []) if str(x or "").strip()]
    labels = [trim(str(x).strip(), 20) for x in (profile.get("card_labels") or []) if str(x or "").strip()]
    lines = [
        "请为整套 Anki 学习笔记生成一张「专题总结图」。它是整个专题的全局总览，让学习者第一眼理解这个专题讲什么、"
        "各核心板块之间是什么关系；不是单卡配图，也不是书页/截图翻拍或纯装饰海报。",
        "",
        "【专题名】「%s」" % title,
        "【笔记规模】共 %d 张笔记（%s）" % (profile.get("total", 0), profile.get("type_mix", "知识卡")),
        "【核心板块/主干】%s" % "、".join("「%s」" % x for x in sections[:6]),
    ]
    if branches:
        lines.append("【分支与关键概念】%s" % "、".join("「%s」" % x for x in branches[:8]))
    if cats and cats != sections[:len(cats)]:
        lines.append("【主题分类】%s" % "、".join(cats[:6]))
    if labels:
        lines.append("【各卡主题短句（帮助理解内容范围，切勿逐句照抄到图上）】%s"
                     % "；".join(trim(x, 16) for x in labels[:8]))
    lines.append("")
    if brief.get("form") or brief.get("composition"):
        lines.append("【按给定创意方向出图】请遵循下面的指定形式与构图要求完成设计，并自行补齐视觉细节：")
        lines.extend(_brief_direction_lines(brief))
    else:
        lines.append("【图片形式由你判断】不要默认套用「顶部大标题 + 一排圆角卡片 + 底部胶囊标签」的固定海报格式，"
                     "也不要把内容机械塞进相同数量的卡片槽位。请先理解上述专题的知识结构，自主选择最契合的图片形式——"
                     "例如分层架构剖面、端到端流程图、时序图、多板块对比图、中心辐射/网络关系图、演进时间轴、矩阵象限图、"
                     "领域场景示意图、概念隐喻主视觉结合轻量导图等（可以混合，不必拘泥于某一种）。")
        lines.append("【构图与风格由你判断】画面重心、布局走向（横向/纵向/环形/纵深）、视觉层级、图形符号、"
                     "配色与质感（现代信息图、杂志插画、纸感手绘、深色科技、清新扁平或轴测剖面等）由你按内容气质自主设计；"
                     "板块篇幅不必平均，重点板块可以放大突出，次要的适当收敛。")
    if _soft_style_hint(st):
        lines.append(_soft_style_hint(st))
    lines.append(_freeform_ratio_lines(width, height, brief))
    lines.append(FREE_TEXT_RULES)
    lines.append("【内容边界】只表达专题主题与板块关系，绝不写任何一道题的具体答案、结论或判据要点；各板块标签用词尽量与上面给出的板块/概念一致。")
    lines.append(FREE_FORBID_RULES)
    lines.append("【用途】挂在专题里一条笔记上作整套笔记的总览图，会被反复看到，要一眼看懂这个专题是什么、骨架怎么搭。")
    return "\n".join(lines)


def build_topic_prompt(profile, width, height, style=None, format_policy="auto", format_brief=None):
    """专题总结图提示词：AI 路线默认由 AI 按内容自主决定形式；style="paper"/显式锁定/template 保留固定文案。"""
    st = _resolve_style_for_prompt(style, profile)
    fp_mode = resolve_format_policy(st, format_policy)
    if fp_mode == "ai":
        return build_freeform_topic_prompt(profile, width, height, st=st, format_brief=format_brief)
    if st.get("topic_template"):
        return build_styled_topic_prompt(profile, width, height, st)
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
    """专题总结图的载体卡：优先沿已有专题图那条笔记（keep/--force 都重画回原位）；否则第一条尚无配图的笔记。"""
    pids = set(getattr(args, "point_ids", None) or [])
    kids = set(getattr(args, "kids", None) or [])
    if pids or kids:
        for e in entries:
            if e.get("point_id") in pids or e.get("kid") in kids:
                return e, "specified"
        raise SystemExit("没有匹配的载体卡：point_id=%s kid=%s" % (
            ",".join(sorted(pids)) or "-", ",".join(sorted(kids)) or "-"))
    for e in entries:
        r = e["record"]
        if (str(r.get("image") or "").strip()
                and r.get("image_scope") == "topic"
                and r.get("image_origin") in ("ai", "ai_local", "self", "poster")):
            return e, "existing_topic"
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


def _print_error_and_exit(message, code=1):
    print(json.dumps({"ok": False, "error": message}, ensure_ascii=False), file=sys.stderr)
    sys.exit(code)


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


def _local_log(msg):
    print("[local-ai %s] %s" % (time.strftime("%H:%M:%S"), msg), file=sys.stderr, flush=True)


def _no_local_ai(args):
    """用户明确要求「不用本地 AI 生成图片」：本次全程禁用本机离线模型（image_origin=ai_local）。"""
    return bool(getattr(args, "no_local_ai", False))


def _local_ai_forbidden(what):
    """--no-local-ai 下撞到任何本机模型路径都硬失败，绝不静默降级或改走 ai_local。"""
    print(json.dumps({
        "ok": False, "error": "local_ai_forbidden",
        "message": "用户已明确不用本地 AI 生成图片（--no-local-ai），拒绝执行：%s" % what,
        "hint": "专题图用 --provider poster（排字合成）/ drawio / pillow；单卡用 render --provider pillow|drawio|auto；"
                "确需 AI 图请先取得用户同意，再显式加 --ai-backend online（公网，消耗积分）",
    }, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)


def cmd_topic(args):
    return _cmd_topic(args, poster_disabled=False)


def _cmd_topic(args, poster_disabled=False):
    ctx = build_context(args)
    all_entries = ctx.get("all_entries") or ctx["entries"]
    if not all_entries:
        raise SystemExit("没有可汇总的卡片")
    policy = cf.illustration_policy()
    cli_provider = getattr(args, "provider", None)
    provider = cli_provider or policy["topic_provider"] or "auto"
    ai_allowed = policy["ai_policy"] != "off" and policy["ai_max_per_topic"] >= 1
    # AI 后端路由：auto=本机可用就本机直出，否则退回旧三步（出 prompt 等公网 AI 出图）；
    # local=只走本机（不可用直接失败）；online=用户明确要求公网 AI，不探测本机、直接出 prompt/spec
    ai_backend = str(getattr(args, "ai_backend", None) or "auto").strip().lower()
    if ai_backend not in ("auto", "local", "online"):
        ai_backend = "auto"
    no_local_ai = _no_local_ai(args)
    if no_local_ai and provider == "ai" and ai_backend != "online":
        _local_ai_forbidden("topic --provider ai（--ai-backend %s）" % ai_backend)
    style = str(getattr(args, "style", None) or DEFAULT_STYLE).strip() or DEFAULT_STYLE
    format_brief = load_format_brief(getattr(args, "format_brief", None))
    if getattr(args, "aspect", None):
        format_brief["aspect"] = normalize_aspect(args.aspect)
    explicit_size = args.width is not None or args.height is not None
    args.width, args.height = resolve_args_size(args, format_brief, default=(1200, 900))
    local_info = None
    # 排字合成（poster）：本机 Chrome/Chromium 可用即可（秒出、文字 100% 正确、0 积分）；
    # ANKI_TOPIC_POSTER_DISABLE=1 可临时关闭（测试/强制走旧的纯模型或 draw.io 路线）
    poster_ok = (not poster_disabled and bool(tp.chrome_available())
                 and os.environ.get("ANKI_TOPIC_POSTER_DISABLE") != "1")
    # 默认/auto 路由：先排字合成 → 无 Chrome 再探本机离线模型（ai_local，0 公网积分）→ 都不行才降级 draw.io/Pillow 非 AI。
    # 显式 --provider poster 强制排字合成（无 Chrome 报错退出）；显式 --provider drawio/pillow 强制非 AI；
    # 显式 --provider ai 或 --ai-backend online 视为用户明确要走纯模型 AI 路线，不参与排字。
    if provider == "auto":
        if ai_backend == "online":
            if not ai_allowed:
                raise SystemExit("当前 config.json 的 illustration 策略不允许 AI 绘图"
                                 "（ai_policy=%s, ai_max_per_topic=%s）：专题总结图请用本地 auto/drawio/pillow。"
                                 % (policy["ai_policy"], policy["ai_max_per_topic"]))
            provider = "ai"
        elif poster_ok:
            provider = "poster"
        elif ai_allowed and not no_local_ai:
            local_info = local_ai.probe()
            if (local_info or {}).get("available"):
                provider = "ai"
                ai_backend = "local"
    # 仅当本次 poster 是 auto 路由自动选中（非用户/策略显式指定）时，运行期渲染失败才允许继续降级。
    auto_poster = (provider == "poster" and (cli_provider in (None, "auto"))
                   and (policy.get("topic_provider") or "auto") == "auto" and ai_backend != "online")
    if provider == "poster" and not poster_ok:
        print(json.dumps({"ok": False, "error": "poster_unavailable",
                          "message": "排字合成需要本机 Chrome/Chromium（未找到，或 ANKI_TOPIC_POSTER_DISABLE=1）",
                          "hint": "安装 Chrome/Chromium 或设置 CHROME_BIN；也可改用 --provider drawio/pillow（非 AI）"
                                  "或 --provider ai（本机模型优先 / --ai-backend online 公网 AI）"},
                         ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
    if provider == "ai" and not ai_allowed:
        raise SystemExit("当前 config.json 的 illustration 策略不允许 AI 绘图"
                         "（ai_policy=%s, ai_max_per_topic=%s）：专题总结图请用本地 auto/drawio/pillow。"
                         % (policy["ai_policy"], policy["ai_max_per_topic"]))
    style_obj = None
    style_sel = None
    style_id = "none"
    example_rels = []
    route_local = False
    poster_theme = "light"
    if provider == "ai":
        if ai_backend in ("auto", "local") and local_info is None:
            local_info = local_ai.probe()
        if ai_backend == "local" and not (local_info or {}).get("available"):
            reasons = (local_info or {}).get("reasons") or ["unknown"]
            print(json.dumps({"ok": False, "error": "local_ai_unavailable",
                              "reasons": reasons,
                              "hint": "本机离线模型不可用：可改用 --ai-backend online 走公网 AI 三步，"
                                      "或 --provider drawio/pillow 本地非 AI 绘制；"
                                      "排查：python3 scripts/local_image_backend.py doctor"},
                             ensure_ascii=False), file=sys.stderr)
            sys.exit(1)
        route_local = (ai_backend == "local") or (ai_backend == "auto" and bool((local_info or {}).get("available")))

    outline = None
    if getattr(args, "outline", None):
        try:
            outline = json.loads(Path(args.outline).read_text(encoding="utf-8"))
        except Exception as e:
            print(json.dumps({"ok": False, "error": "outline_unreadable",
                              "message": "读取 --outline 失败：%s" % e}, ensure_ascii=False),
                  file=sys.stderr)
            sys.exit(1)
        if not isinstance(outline, dict):
            print(json.dumps({"ok": False, "error": "outline_invalid",
                              "message": "--outline 必须是 JSON 对象（含 title/sections）"},
                             ensure_ascii=False), file=sys.stderr)
            sys.exit(1)
    title = resolve_topic_title(args, ctx)
    profile = topic_profile(title, all_entries)
    profile = apply_topic_outline(profile, outline)
    title = profile["topic"]
    fp = topic_fingerprint(profile)
    out_dir = resolve_out_dir(args, ctx)
    out_dir.mkdir(parents=True, exist_ok=True)
    if provider in ("ai", "poster"):
        root_style = None
        try:
            root_style = load_style("cankao")
        except SystemExit:
            pass
        style_obj, style_sel = resolve_style(
            style, profile, out_dir=out_dir,
            style_file=getattr(args, "style_file", None), root_style=root_style)
        style_id = style_sel.get("style") or style_obj.get("id") or "none"
        example_rels = list(style_sel.get("reference_examples") or style_obj.get("examples") or [])
    # 排字合成同样消费主题风格：皮肤取自命中的风格包（poster 契约），版式按结构信号/变体决定；
    # 显式 --theme 覆盖皮肤深浅；--style / --style-file 与 AI 路线同一套语义。
    poster_contract = None
    poster_layout = "row"
    if provider == "poster":
        poster_contract = style_obj.get("poster") if isinstance(style_obj.get("poster"), dict) else None
        poster_layout = choose_poster_layout(style_obj, profile)
        # 皮肤动态化：cankao 系通用命中不再固定 GA成都皮肤，按内容指纹轮换视觉家族
        poster_contract = adapt_poster_contract(style_sel, profile, poster_contract)
        th = str(getattr(args, "theme", None) or "").strip().lower()
        if th not in ("light", "dark"):
            th = str((poster_contract or {}).get("theme") or "light").strip().lower()
            if th not in ("light", "dark"):
                th = "light"
        poster_theme = "dark" if th == "dark" else "light"
    anchor, how = pick_topic_anchor(all_entries, args)
    rec = anchor["record"]
    existing = str(rec.get("image") or "").strip()
    existing_ok = bool(existing) and resolve_image_ref(existing, ctx, anchor) is not None
    existing_is_topic = (existing_ok and rec.get("image_scope") == "topic"
                         and rec.get("image_origin") in ("ai", "ai_local", "self", "poster"))
    # 旧专题的专题图若是非 AI 自绘（image_origin=self），只要本次默认/显式路由确定
    # 走排字合成或本机模型，就默认升级重画（poster / ai_local），而不是一直 keep 在旧自绘图上；
    # 已是 ai/ai_local/poster 的专题图仍默认保留，重画需 --force（避免重复出图/扣积分）。
    route_poster = (provider == "poster")
    upgrade_legacy_self = (existing_is_topic and rec.get("image_origin") == "self"
                           and (route_local or route_poster) and not args.force)
    status = "need"
    if existing_is_topic and not args.force and not upgrade_legacy_self:
        status = "keep"
    slug = safe_name(title, 24)
    filename = "topic-%s-%s.png" % (slug, fp)
    abs_out = str((out_dir / filename).resolve())
    origin = ("ai_local" if route_local else
              ("ai" if provider == "ai" else ("poster" if route_poster else "self")))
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
        "upgrade_from": "self" if upgrade_legacy_self else "",
        "replaces_image": existing if (existing and (not existing_is_topic or upgrade_legacy_self)) else "",
        "width": args.width, "height": args.height,
    }
    topic_format_policy = "template"
    if provider == "ai":
        topic_format_policy = resolve_format_policy(style_obj, getattr(args, "format_policy", None))
        item["prompt"] = build_topic_prompt(
            profile, args.width, args.height, style=style_obj,
            format_policy=topic_format_policy, format_brief=format_brief)
        item["style_selection"] = style_sel
        item["format_policy"] = topic_format_policy
        if format_brief:
            item["format_brief"] = format_brief
    if route_poster:
        instructions = ("排字合成（非 AI）：topic 已用 HTML/CSS 排字渲染并写回"
                        "（image_origin=poster、image_scope=topic，0 积分，文字 100% 正确）；"
                        "如需重画加 --force；深色版加 --theme dark；底图可加 --bg ai（本机模型只画无文字底图）。")
    elif route_local:
        instructions = ("本机离线模型直出：topic 已调用本机 ComfyUI（Qwen-Image-2.1 Turbo）生成并写回"
                        "（image_origin=ai_local、image_scope=topic，0 公网积分）；如需重画加 --force 或换 --seed。")
    elif provider == "ai":
        instructions = ("本专题公网 AI 配额 1 张，且只允许用于专题总结图：按 items[0].prompt（格式策略 %s，"
                        "配色/风格参考 %s，示例目录 references/illustration-styles/%s/examples/ 可选参考）"
                        "用公网文生图工具生成图片，画幅尺寸 size 按 prompt 中确定或 AI 判断的画幅比例选择，"
                        "保存到 items[0].out；再运行 attach --spec 本文件写回 image/image_caption/"
                        "image_origin=ai/image_scope=topic。普通卡公网 AI 绘图禁用（本机模型可用 render --provider ai-local）。"
                        % (topic_format_policy, style_id, style_id.split(":")[0]))
    else:
        instructions = ("非 AI 本地绘图：topic 已直接渲染并写回（image_origin=self、image_scope=topic）；"
                        "如需重画加 --force。")
    spec = {
        "version": 1,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "scope": "topic", "topic": title, "profile": profile,
        "target": {"kind": ctx["kind"], "files": ctx["files"], "root": ctx["root"],
                   "standard": ctx["standard"]},
        "out_dir": str(out_dir), "size": {"width": args.width, "height": args.height},
        "total": 1, "need": 1 if status == "need" else 0, "keep": 1 if status == "keep" else 0,
        "instructions": instructions, "items": [item],
    }
    if provider == "ai":
        spec["format_policy"] = topic_format_policy
        if format_brief:
            spec["format_brief"] = format_brief
        spec["style"] = style_id
        spec["style_variant"] = (style_sel or {}).get("variant") or ""
        spec["style_source"] = (style_sel or {}).get("source") or ""
        spec["style_reason"] = (style_sel or {}).get("reason") or ""
        spec["style_selection"] = style_sel
        spec["ai_backend"] = "local" if route_local else ("online" if ai_backend == "online" else "online_pending")
        if example_rels:
            spec["style_examples"] = example_rels
    if route_poster:
        spec["style"] = style_id
        spec["style_variant"] = (style_sel or {}).get("variant") or ""
        spec["style_source"] = (style_sel or {}).get("source") or ""
        spec["style_reason"] = (style_sel or {}).get("reason") or ""
        spec["style_selection"] = style_sel
        spec["poster"] = {"template": (poster_contract or {}).get("template") or "ga-chengdu",
                          "theme": poster_theme, "layout": poster_layout,
                          "bg": str(getattr(args, "bg", None) or "css")}
        if example_rels:
            spec["style_examples"] = example_rels
    spec_path = out_dir / "topic-spec.json"

    if route_poster:
        if status == "keep":
            print(json.dumps({
                "status": "keep", "provider": rec.get("image_origin") or "poster",
                "topic": title, "anchor": {"id": item["id"], "kid": item["kid"],
                                           "point_id": item["point_id"], "selection": how,
                                           "replaces_image": item["replaces_image"]},
                "out": existing, "image_ref": existing, "origin": rec.get("image_origin") or "self",
                "scope": "topic", "caption": rec.get("image_caption") or caption,
                "fingerprint": fp, "spec": str(spec_path), "style": style_id,
                "ai_backend": "none", "ai_used": rec.get("image_origin") in ("ai", "ai_local"),
                "ai_credit_used": False,
                "ai_quota": ("1/%d" if rec.get("image_origin") == "ai" else "0/%d") % policy["ai_max_per_topic"],
            }, ensure_ascii=False, separators=(",", ":")))
            return
        bg_mode = str(getattr(args, "bg", None) or "css").strip().lower()
        if bg_mode not in ("css", "ai"):
            bg_mode = "css"
        poster_warnings = []
        if bg_mode == "ai" and policy["ai_policy"] == "off":
            poster_warnings.append("ai_policy=off：--bg ai 已回退为纯 CSS 矢量背景")
            bg_mode = "css"
        if bg_mode == "ai" and no_local_ai:
            poster_warnings.append("--no-local-ai：--bg ai 已回退为纯 CSS 矢量背景")
            bg_mode = "css"
        try:
            spoiler_terms = dr.spoiler_fragments([e["record"] for e in all_entries])
            overview = build_topic_overview(profile, outline=outline, spoiler_terms=spoiler_terms)
            hits = dr.find_spoiler_hits(overview_texts(overview), spoiler_terms)
            if hits:
                raise ValueError("illustration_spoiler_risk: 总览图文字包含疑似答案片段：%s；"
                                 "请改用概念/分类词，或用 --outline 指定板块关键词"
                                 % "、".join(hits[:3]))
        except Exception as e:
            _print_error_and_exit(str(e))
        try:
            pres = tp.render_topic_poster(
                overview, abs_out, width=args.width, height=args.height, theme=poster_theme,
                bg=bg_mode, bg_seed=getattr(args, "seed", None),
                bg_timeout=getattr(args, "timeout", None), log_fn=_local_log,
                poster=poster_contract, layout=poster_layout)
        except Exception as e:
            if poster_disabled or not auto_poster:
                _print_error_and_exit(str(e))
            # auto 自动选中的 poster 若运行时渲染失败（如 Chrome GPU 沙箱不可用），
            # 按既定链路降级到本机离线模型（若可用）再降级 draw.io → Pillow；内容/剧透错误不在此列。
            _local_log("poster 渲染失败，auto 链继续降级：%s" % str(e).splitlines()[0][:200])
            if os.path.isfile(abs_out):
                try:
                    os.remove(abs_out)
                except OSError:
                    pass
            fb_args = argparse.Namespace(**dict(vars(args)))
            if ai_allowed and not no_local_ai:
                try:
                    fb_local = local_ai.probe()
                except Exception:
                    fb_local = None
                if (fb_local or {}).get("available"):
                    fb_args.provider = "ai"
                    fb_args.ai_backend = "local"
                    return _cmd_topic(fb_args, poster_disabled=True)
            fb_args.provider = "auto"
            return _cmd_topic(fb_args, poster_disabled=True)
        poster_warnings.extend(pres.get("warnings") or [])
        try:
            info = image_info(abs_out)
            if info.get("width") and info["width"] > 1440:
                info, _ = shrink_to_width(abs_out, info, 1440)
        except Exception as e:
            _print_error_and_exit(str(e))
        rec["image"] = make_image_ref(abs_out, ctx)
        rec["image_caption"] = caption
        rec["image_origin"] = "poster"
        rec["image_scope"] = "topic"
        backup_file(anchor["file"])
        write_json_atomic(anchor["file"], ctx["containers"][anchor["file"]])
        meta = {"provider": "topic-poster", "template": pres.get("template") or (poster_contract or {}).get("template") or "ga-chengdu",
                "theme": poster_theme, "layout": pres.get("layout") or poster_layout,
                "background": pres.get("background") or "css-vector",
                "html": pres.get("html") or "", "render_s": pres.get("render_s")}
        manifest = update_manifest(out_dir, [{
            "id": anchor["id"], "kid": anchor["kid"], "point_id": item["point_id"],
            "image": abs_out, "image_ref": rec["image"], "origin": "poster", "scope": "topic",
            "caption": caption, "topic": title, "fingerprint": fp,
            "provider": "topic-poster", "template": meta["template"], "style": style_id,
            "style_variant": (style_sel or {}).get("variant") or "",
            "style_source": (style_sel or {}).get("source") or "",
            "style_reason": (style_sel or {}).get("reason") or "",
            "style_selection": style_sel, "layout": meta["layout"],
            "theme": poster_theme, "background": meta["background"], "render_s": meta["render_s"],
            "source": meta["html"], "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "width": info.get("width"), "height": info.get("height"),
        }])
        item.update({"status": "rendered", "provider": "topic-poster", "out": abs_out,
                     "image_ref": rec["image"], "origin": "poster"})
        spec["status"] = "rendered"
        spec["overview"] = overview
        spec["poster"].update({"html": meta["html"], "render_s": meta["render_s"],
                               "background": meta["background"]})
        write_json_atomic(spec_path, spec)
        print(json.dumps({
            "status": "rendered", "provider": "topic-poster", "fallback": None,
            "upgrade_from": item.get("upgrade_from") or "",
            "existing_image": item.get("existing_image") or "",
            "topic": title, "anchor": {"id": item["id"], "kid": item["kid"],
                                       "point_id": item["point_id"], "selection": how,
                                       "replaces_image": item["replaces_image"]},
            "out": abs_out, "image_ref": rec["image"], "origin": "poster", "scope": "topic",
            "caption": caption, "fingerprint": fp, "source": meta["html"],
            "html": meta["html"], "template": meta["template"], "theme": poster_theme,
            "layout": meta["layout"], "background": meta["background"], "render_s": meta["render_s"],
            "width": info.get("width"), "height": info.get("height"),
            "spec": str(spec_path), "manifest": manifest, "warnings": poster_warnings,
            "style": style_id, "style_variant": (style_sel or {}).get("variant") or "",
            "style_source": (style_sel or {}).get("source") or "",
            "style_reason": (style_sel or {}).get("reason") or "",
            "style_selection": style_sel,
            "ai_backend": "none", "ai_used": False, "ai_credit_used": False,
            "ai_quota": "0/%d" % policy["ai_max_per_topic"],
        }, ensure_ascii=False, separators=(",", ":")))
        return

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
                "ai_used": rec.get("image_origin") in ("ai", "ai_local"),
                "ai_quota": ("1/%d" if rec.get("image_origin") == "ai" else "0/%d") % policy["ai_max_per_topic"],
            }, ensure_ascii=False, separators=(",", ":")))
            return
        try:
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

    # provider == "ai"：写 prompt 文档（本机直出或公网三步共用）
    write_json_atomic(spec_path, spec)
    md = ["# AI 专题总结图任务（本机模型可用时直出；公网 AI 每专题配额 1 张）", "",
          "- 专题：%s（共 %d 张笔记：%s）" % (title, profile["total"], profile["type_mix"]),
          "- 载体笔记：%s%s（%s）" % (item["kid"],
                              (" / " + item["point_id"]) if item["point_id"] else "",
                              "复用该笔记" + ("，将替换原配图" if item["replaces_image"] else "")
                              if how != "first_without_image" else "默认选第一条尚无配图的笔记"),
          "- 输出：`%s`" % abs_out,
          "- 图注：%s" % caption,
          "- 风格：%s（%s，来源 %s；%s）" % (
              style_obj.get("name") or style_id, style_id,
              (style_sel or {}).get("source") or "-",
              (style_sel or {}).get("reason") or "显式指定"),
          "- 内置示例：%s" % ("、".join("references/illustration-styles/%s/%s" % (style_id.split(":")[0], r)
                                       for r in example_rels[:3]) + (" 等 %d 张" % len(example_rels)) if example_rels else "无"),
          "- 格式策略：%s" % ("AI 按内容自主决定图片形式/构图/风格/画幅" if topic_format_policy == "ai"
                              else "固定模板版式（显式锁定）"),
          "- 尺寸参考：%d×%d（PNG/JPG；%s）" % (
              args.width, args.height,
              "未显式锁定画幅，公网出图可按 prompt 决定的横/竖/方比例选 size"
              if (topic_format_policy == "ai" and not format_brief.get("aspect")
                  and not format_brief.get("size") and not explicit_size)
              else "按该像素或同比例尺寸出图"),
          "- 状态：%s" % status, ""]
    if status == "keep":
        md += ["（该笔记已有专题总结图，保留：`%s`；需要重画请 topic 加 --force）" % existing, ""]
    else:
        md += ["## 文生图 prompt", "", "```text", item["prompt"], "```", ""]
        if route_local:
            md += ["（默认 topic 在本机模型可用时会直接调用本机并写回，无需手工 attach；只有显式 --ai-backend online 或 --provider ai 本机不可用退回公网三步时，才需按下文用公网 AI 出图后 attach。）", ""]
        else:
            md += ["## 生成后写回", "",
                   "```bash",
                   "python3 scripts/card_illustration.py attach --%s ... \\" % ctx["kind"],
                   "  --spec %s" % spec_path,
                   "```", ""]
    prompt_path = out_dir / "topic-prompt.md"
    prompt_path.write_text("\n".join(md), encoding="utf-8")

    if route_local:
        if status == "keep":
            print(json.dumps({
                "status": "keep", "provider": "local-ai", "topic": title,
                "anchor": {"id": item["id"], "kid": item["kid"], "point_id": item["point_id"],
                           "selection": how, "replaces_image": item["replaces_image"]},
                "out": existing, "image_ref": existing, "origin": rec.get("image_origin") or "self",
                "scope": "topic", "caption": rec.get("image_caption") or caption,
                "fingerprint": fp, "spec": str(spec_path), "style": style_id,
                "ai_backend": "local",
                "ai_used": rec.get("image_origin") in ("ai", "ai_local"),
                "ai_credit_used": False,
                "ai_quota": ("1/%d" if rec.get("image_origin") == "ai" else "0/%d") % policy["ai_max_per_topic"],
            }, ensure_ascii=False, separators=(",", ":")))
            return
        res = local_ai.generate(item["prompt"], abs_out, args.width, args.height,
                                seed=getattr(args, "seed", None),
                                timeout=getattr(args, "timeout", None), log=_local_log)
        if res.get("status") == "skipped_timeout":
            print(json.dumps({"ok": False, "error": "local_ai_timeout",
                              "detail": res.get("error"), "elapsed_s": res.get("elapsed_s"),
                              "seed": res.get("seed"), "out": abs_out, "spec": str(spec_path),
                              "prompt_md": str(prompt_path),
                              "hint": "本机生成超时已中断，卡片未改动；换 --seed 重试或放宽 --timeout"},
                             ensure_ascii=False), file=sys.stderr)
            sys.exit(2)
        if res.get("status") != "success":
            print(json.dumps({"ok": False, "error": "local_ai_failed", "detail": res.get("error"),
                              "elapsed_s": res.get("elapsed_s"), "out": abs_out, "spec": str(spec_path),
                              "prompt_md": str(prompt_path)},
                             ensure_ascii=False), file=sys.stderr)
            sys.exit(1)
        try:
            info = image_info(abs_out)
            if info.get("width") and info["width"] > 1440:
                info, _ = shrink_to_width(abs_out, info, 1440)
        except Exception as e:
            _print_error_and_exit(str(e))
        rec["image"] = make_image_ref(abs_out, ctx)
        rec["image_caption"] = caption
        rec["image_origin"] = "ai_local"
        rec["image_scope"] = "topic"
        backup_file(anchor["file"])
        write_json_atomic(anchor["file"], ctx["containers"][anchor["file"]])
        meta = {"provider": "local-ai", "generator": res.get("generator") or local_ai.GENERATOR,
                "style": style_id, "seed": res.get("seed"), "elapsed_s": res.get("elapsed_s"),
                "model": res.get("model")}
        manifest = update_manifest(out_dir, [{
            "id": anchor["id"], "kid": anchor["kid"], "point_id": item["point_id"],
            "image": abs_out, "image_ref": rec["image"], "origin": "ai_local", "scope": "topic",
            "caption": caption, "topic": title, "fingerprint": fp,
            "provider": "local-ai", "generator": meta["generator"], "style": style_id,
            "style_variant": (style_sel or {}).get("variant") or "",
            "style_source": (style_sel or {}).get("source") or "",
            "style_reason": (style_sel or {}).get("reason") or "",
            "style_selection": style_sel,
            "seed": meta["seed"], "elapsed_s": meta["elapsed_s"], "model": meta["model"],
            "source": "", "prompt": item["prompt"],
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "width": info.get("width"), "height": info.get("height"),
        }])
        item.update({"status": "rendered", "provider": "local-ai", "out": abs_out,
                     "image_ref": rec["image"], "origin": "ai_local"})
        spec["status"] = "rendered"
        spec["ai_backend"] = "local"
        spec["generator"] = meta
        write_json_atomic(spec_path, spec)
        print(json.dumps({
            "status": "rendered", "provider": "local-ai", "fallback": None,
            "upgrade_from": item.get("upgrade_from") or "",
            "existing_image": item.get("existing_image") or "",
            "topic": title, "anchor": {"id": item["id"], "kid": item["kid"],
                                       "point_id": item["point_id"], "selection": how,
                                       "replaces_image": item["replaces_image"]},
            "out": abs_out, "image_ref": rec["image"], "origin": "ai_local", "scope": "topic",
            "caption": caption, "fingerprint": fp, "source": "",
            "width": info.get("width"), "height": info.get("height"),
            "spec": str(spec_path), "prompt_md": str(prompt_path), "manifest": manifest,
            "style": style_id, "generator": meta["generator"], "model": meta["model"],
            "style_selection": style_sel,
            "seed": meta["seed"], "elapsed_s": meta["elapsed_s"],
            "ai_backend": "local", "ai_used": True, "ai_credit_used": False,
            "ai_quota": "0/%d" % policy["ai_max_per_topic"],
        }, ensure_ascii=False, separators=(",", ":")))
        return

    # 非本机直出：公网 AI 三步（显式 --ai-backend online）或本机不可用自动退回（auto）
    fallback = None
    fallback_reasons = []
    pending_backend = "online"
    if ai_backend == "auto":
        fallback = "local_unavailable"
        fallback_reasons = (local_info or {}).get("reasons") or []
        pending_backend = "online_pending"
    print(json.dumps({
        "topic": title, "total_cards": profile["total"], "type_mix": profile["type_mix"],
        "anchor": {"id": item["id"], "kid": item["kid"], "point_id": item["point_id"],
                   "selection": how, "replaces_image": item["replaces_image"]},
        "status": status, "spec": str(spec_path), "prompt_md": str(prompt_path),
        "out": abs_out, "image_ref": item["image_ref"], "caption": caption,
        "fingerprint": fp, "profile": profile,
        "style": style_id, "ai_backend": pending_backend,
        "fallback": fallback, "fallback_reasons": fallback_reasons,
        "ai_used": status != "keep",
        "ai_credit_used": status != "keep",
        "ai_quota": ("1/%d" if (status != "keep")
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
    if provider == "ai-local" and _no_local_ai(args):
        _local_ai_forbidden("render --provider ai-local")
    style = str(getattr(args, "style", None) or DEFAULT_STYLE).strip() or DEFAULT_STYLE
    format_brief = load_format_brief(getattr(args, "format_brief", None))
    if getattr(args, "aspect", None):
        format_brief["aspect"] = normalize_aspect(args.aspect)
    args.width, args.height = resolve_args_size(args, format_brief, default=(1200, 900))
    if provider == "ai-local":
        probe_info = local_ai.probe()
        if not probe_info.get("available"):
            reasons = probe_info.get("reasons") or ["unknown"]
            print(json.dumps({"ok": False, "error": "local_ai_unavailable", "reasons": reasons,
                              "hint": "本机离线模型不可用：改用 --provider pillow/drawio 本地非 AI 绘制，"
                                      "或排查 python3 scripts/local_image_backend.py doctor；"
                                      "公网 AI 只允许 topic --provider ai --ai-backend online（每专题 1 张）"},
                             ensure_ascii=False), file=sys.stderr)
            sys.exit(1)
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
        origin = "ai_local" if provider == "ai-local" else "self"
        card_style_obj, card_style_sel = None, None
        if provider == "ai-local":
            spoiler_terms = dr.spoiler_fragments([rec])
            safe_branches = [b for b in branches
                             if not (spoiler_terms and any(t in str(b.get("value") or "") for t in spoiler_terms))]
            root_style = None
            try:
                root_style = load_style("cankao")
            except SystemExit:
                pass
            card_style_obj, card_style_sel = resolve_style(
                style, style_profile_from_view(view, safe_branches),
                out_dir=out_dir, style_file=getattr(args, "style_file", None),
                filename_hint=base, root_style=root_style)
            card_fp_mode = resolve_format_policy(card_style_obj, getattr(args, "format_policy", None))
            prompt = build_card_prompt(
                view, safe_branches, args.width, args.height, style=card_style_obj,
                format_policy=card_fp_mode, format_brief=format_brief)
            res = local_ai.generate(prompt, abs_out, args.width, args.height,
                                    seed=getattr(args, "seed", None),
                                    timeout=getattr(args, "timeout", None), log=_local_log)
            if res.get("status") == "skipped_timeout":
                print(json.dumps({"ok": False, "error": "local_ai_timeout", "detail": res.get("error"),
                                  "elapsed_s": res.get("elapsed_s"), "seed": res.get("seed"),
                                  "kid": entry["kid"], "out": abs_out,
                                  "hint": "本机生成超时已中断，卡片未改动；换 --seed 重试或放宽 --timeout"},
                                 ensure_ascii=False), file=sys.stderr)
                sys.exit(2)
            if res.get("status") != "success":
                print(json.dumps({"ok": False, "error": "local_ai_failed", "detail": res.get("error"),
                                  "elapsed_s": res.get("elapsed_s"), "kid": entry["kid"], "out": abs_out},
                                 ensure_ascii=False), file=sys.stderr)
                sys.exit(1)
            meta = {"provider": "local-ai", "source": "", "fallback": None,
                    "generator": res.get("generator") or local_ai.GENERATOR,
                    "style": card_style_sel.get("style") or card_style_obj.get("id"),
                    "format_policy": card_fp_mode,
                    "format_brief": format_brief or None,
                    "style_selection": card_style_sel,
                    "seed": res.get("seed"),
                    "elapsed_s": res.get("elapsed_s"), "model": res.get("model"), "prompt": prompt}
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
        if meta is None and provider != "ai-local":
            meta = render_topic_png(view, branches, abs_out,
                                    width=args.width, height=args.height, theme=args.theme)
            meta["provider"] = "pillow"
        warnings.extend(w for w in meta.get("warnings") or [] if w not in warnings)
        if meta.get("provider") and meta["provider"] not in rendered_providers:
            rendered_providers.append(meta["provider"])
        rec["image"] = make_image_ref(abs_out, ctx)
        rec["image_caption"] = build_caption(view["title"], origin)
        rec["image_origin"] = origin
        changed_files.add(entry["file"])
        generated += 1
        row = {
            "id": entry["id"], "kid": entry["kid"], "point_id": entry["point_id"],
            "image": abs_out, "image_ref": rec["image"], "origin": origin,
            "caption": rec["image_caption"], "topic": view["title"],
            "fingerprint": fp, "provider": meta.get("provider"),
            "source": meta.get("source") or "",
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "prompt": meta.get("prompt") or build_prompt(view, branches, args.width, args.height),
        }
        if provider == "ai-local":
            sel = meta.get("style_selection") or {}
            row.update({"generator": meta.get("generator"), "style": meta.get("style"),
                        "format_policy": meta.get("format_policy") or "ai",
                        "format_brief": meta.get("format_brief"),
                        "style_variant": sel.get("variant") or "",
                        "style_source": sel.get("source") or "",
                        "style_reason": sel.get("reason") or "",
                        "style_selection": sel,
                        "seed": meta.get("seed"), "elapsed_s": meta.get("elapsed_s"), "model": meta.get("model")})
        manifest_rows.append(row)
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
        "origin": "ai_local" if provider == "ai-local" else "self",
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
    no_local_ai = _no_local_ai(args)
    if no_local_ai and str(getattr(args, "origin", "self") or "self") == "ai_local":
        _local_ai_forbidden("attach --origin ai_local")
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
            # 专题总览图：尊重 item.origin（ai=公网文生图 / ai_local=本机模型 / poster=排字合成 / self=本地自绘）
            origin = str(item.get("origin") or "ai").strip()
            if origin not in ("ai", "self", "ai_local", "poster"):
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
            if str(item.get("origin") or "") == "ai_local" and origin == "self":
                origin = "ai_local"
            if origin == "ai" or str(item.get("origin") or "") == "ai":
                raise SystemExit("拒绝写回单卡 AI 图：公网 AI 只允许用于专题总结图（scope=topic，每专题最多 1 张）。"
                                 "单卡配图请用本机模型（render --provider ai-local，image_origin=ai_local）、"
                                 "原文图、diagram（archify）或 render --provider drawio/Pillow。")
            caption = item.get("caption") or build_caption(item.get("title", ""), origin)
            if origin == "self" and not caption.startswith("自绘"):
                caption = "自绘：" + caption
            if origin == "ai_local" and not caption.startswith("AI图"):
                caption = "AI图：" + caption
        if no_local_ai and origin == "ai_local":
            _local_ai_forbidden("attach 写回 image_origin=ai_local（scope=%s）" % scope)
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

    def add_no_local_ai(p):
        p.add_argument("--no-local-ai", dest="no_local_ai", action="store_true",
                       help="用户明确要求「不用本地 AI 生成图片」时加：本机离线模型（image_origin=ai_local）本次全程禁用——"
                            "topic 只走 poster→draw.io→Pillow 且 --bg ai 回退纯 CSS；render 拒绝 --provider ai-local；"
                            "attach 拒绝写回 ai_local；与 --provider ai --ai-backend local/auto 冲突时直接报错，不静默改走公网")

    tp = sub.add_parser("topic", help="生成专题总结图（整套笔记的总览图；默认 auto：本机 Chrome 可用就排字合成 poster（文字 100%% 正确、秒出、0 积分）；无 Chrome 才本机模型 ai_local；都不可用降级 draw.io/Pillow；显式 --provider poster 强制排字合成，--provider ai 走纯模型 AI 路线，--ai-backend online 走公网 AI）")
    add_target(tp)
    add_no_local_ai(tp)
    tp.add_argument("--topic", default=None, help="专题名（默认取 cards 的 deck 或 plan/part 的 topic）")
    tp.add_argument("--provider", choices=["auto", "poster", "drawio", "pillow", "ai"], default=None,
                    help="绘图后端：不传取 config.json illustration.topic_provider（默认 auto）；"
                         "auto=本机 Chrome 可用先用排字合成 poster（按专题主题动态选风格包与版式，文字由 HTML+CSS 渲染、约 1–2 秒、"
                         "image_origin=poster、0 积分）；无 Chrome 再本机离线模型直出 ai_local；都不行降级 draw.io→Pillow；"
                         "poster=强制排字合成（无 Chrome 报错退出）；drawio/pillow=强制非 AI 纸感图（self）；"
                         "ai=纯模型 AI 专题总结图（每专题最多 1 张）：默认 --ai-backend auto，本机可用就调本机"
                         "（image_origin=ai_local，0 公网积分），本机不可用才退回旧三步出 prompt 等公网 AI 出图；"
                         "已有 ai/ai_local/poster 专题总结图且未 --force 时保留；旧 self 自绘专题图在排字/本机可用时自动升级")
    tp.add_argument("--bg", choices=["css", "ai"], default="css",
                    help="排字合成（poster）底图：css=纯 CSS+SVG 矢量装饰（默认，秒出，0 积分）；"
                         "ai=本机离线模型只生成无文字底图（prompt 跟随命中风格，约 3–4 分钟，缓存到 _bg/，失败自动回退 css）")
    tp.add_argument("--theme", choices=["light", "dark"], default=None,
                    help="排字合成（poster）主题：不传时跟随命中风格包的深浅（如 safety 默认深色、gov 默认浅色）；"
                         "显式 light/dark 会覆盖风格包默认，用于单独出深色/浅色变体")
    tp.add_argument("--ai-backend", dest="ai_backend", choices=["auto", "local", "online"], default="auto",
                    help="AI 绘图后端：auto=本机可用就本机直出、否则退回公网三步（默认）；"
                         "local=只走本机（不可用报错退出）；online=用户明确要求公网 AI，不探测本机直接出 prompt/spec"
                         "（provider=auto 时单独传 --ai-backend online 也可跳过本机直走公网）")
    tp.add_argument("--style", default=None,
                    help="绘图风格（AI 与 poster 共用同一套动态风格）：默认 auto（按专题内容动态匹配 references/illustration-styles 下各风格包；"
                         "都不匹配时自动设计专题专属风格）；也可显式指定 cankao / gov / tech / humanities / safety / minimal / paper / cankao:dark 等锁定风格")
    tp.add_argument("--style-file", dest="style_file", default=None,
                    help="显式指定自定义风格 JSON 文件（不参与动态匹配，也不写回公共风格库）")
    tp.add_argument("--seed", type=int, default=None, help="本机模型随机种子（固定可复现；不传随机并记录）")
    tp.add_argument("--timeout", type=int, default=None, help="本机单张生成超时秒数（默认 900；到点中断跳过，退出码 2）")
    tp.add_argument("--outline", default=None,
                    help="可选：总览图板块 JSON {title?, sections:[{label, items}]}，覆盖自动聚合的板块")
    tp.add_argument("--force", action="store_true", help="载体卡已有专题总结图时也重新生成")
    def add_ai_format_args(p):
        p.add_argument("--format-policy", choices=FORMAT_POLICIES, default="auto",
                       help="AI 出图形式策略：auto（默认）在 style=auto/未指定风格时由 AI 按内容自主决定图片形式/构图/风格，"
                            "显式 --style/--style-file 时沿用锁定模板；ai=强制由 AI 自主决定形式与构图（风格包仅作可选配色参考）；"
                            "template=强制使用固定模板版式")
        p.add_argument("--format-brief", default=None,
                       help="可选：AI/用户根据内容给出的创意方向 JSON（字符串或文件路径），支持 form/composition/style/palette/"
                            "aspect/size/labels/extra 字段；给出后按该创意方向出图")
        p.add_argument("--aspect", default=None,
                       help="可选画幅比例（如 16:9、4:3、1:1、3:4、9:16）：未显式传 --width/--height 时自动换算像素宽高")
        p.add_argument("--width", type=int, default=None, help="输出像素宽（不传则由 --aspect/format-brief 推算，否则默认 1200）")
        p.add_argument("--height", type=int, default=None, help="输出像素高（不传则由 --aspect/format-brief 推算，否则默认 900）")

    add_ai_format_args(tp)
    tp.set_defaults(func=cmd_topic)

    sp = sub.add_parser("spec", help="【已停用】单卡 AI 文生图任务清单；AI 只允许 topic --provider ai 的专题总结图")
    add_target(sp)
    sp.add_argument("--force", action="store_true", help="已有配图的卡也重新生成任务")
    sp.add_argument("--width", type=int, default=1200)
    sp.add_argument("--height", type=int, default=900)
    sp.set_defaults(func=cmd_spec)

    rp = sub.add_parser("render", help="单卡主题图并写回：本地非 AI（Pillow/draw.io）或本机离线模型（--provider ai-local）")
    add_target(rp)
    add_no_local_ai(rp)
    rp.add_argument("--provider", choices=["pillow", "drawio", "auto", "ai-local"], default="pillow",
                    help="单卡绘图后端：pillow(默认，最快) / drawio(纸感卡片图，保留 .drawio 源文件) / "
                         "auto(drawio 优先，失败降级 pillow) / ai-local(本机离线模型 Qwen-Image-2.1 Turbo，"
                         "约 3 分钟一张，image_origin=ai_local，0 公网积分；不可用直接报错不降级)")
    rp.add_argument("--style", default=None,
                    help="ai-local 绘图风格：默认 auto（按单卡主题内容动态匹配版式；都不匹配时自动设计专属风格）；"
                         "也可显式指定 cankao / paper / cankao:steps 等锁定风格")
    rp.add_argument("--style-file", dest="style_file", default=None,
                    help="显式指定自定义风格 JSON 文件（不参与动态匹配）")
    rp.add_argument("--seed", type=int, default=None, help="ai-local 随机种子")
    rp.add_argument("--timeout", type=int, default=None, help="ai-local 单张生成超时秒数（默认 900，超时退出码 2）")
    rp.add_argument("--force", action="store_true", help="已有配图也重画")
    rp.add_argument("--theme", choices=sorted(THEMES), default="paper")
    add_ai_format_args(rp)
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
    add_no_local_ai(at)
    at.add_argument("--spec", default=None,
                    help="spec.json 路径；未传 --cards/--atoms 时必填，用于推断写回目标")
    at.add_argument("--origin", choices=["ai", "self", "ai_local"], default="self",
                    help="写回的 image_origin，默认 self（本地/自绘，0 AI 积分）；ai_local=本机模型出图；"
                         "单卡（scope=card）传 ai（公网）会被拒绝，公网 AI 只允许写回专题总结图；"
                         "spec item 的 scope=topic 时按 item.origin 写回 ai / ai_local / self")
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