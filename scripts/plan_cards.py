#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拆点与卡片计划：split 出分批任务包，merge 合并成卡片与笔记。

split:
  python3 plan_cards.py split --chunks OUT/ingest/chunks.json --out OUT/plan \
    --topic "F10 技术架构" --per-1k 3-6 --max-cards 60 --budget-chars 4000 \
    --type-mix "qa:90,cloze:6,judge:2,mcq:2"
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
import hashlib
import card_quality as quality
from pathlib import Path
import html
import json
import os
import re
from datetime import datetime

TYPES = {"qa", "cloze", "judge", "mcq", "code", "img"}
TYPE_LABEL = {"qa": "问答", "cloze": "填空", "judge": "判断", "mcq": "选择", "code": "代码", "img": "看图"}
# 默认题型配比：问答为主（90%），其余题型合计 10%（填空 6 / 判断 2 / 选择 2）
DEFAULT_TYPE_MIX = "qa:90,cloze:6,judge:2,mcq:2"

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
  {{"point_id":"build-memory", "chunk_id": "F10-FAQ-0001", "type": "qa", "category": "部署流水线", "level": "L2",
    "front": "构建 vue 提示内存溢出时，先调哪个环境变量？",
    "back": "<ul><li>先调 <code>NODE_OPTIONS=--max-old-space-size=4096</code></li><li>不够再调 JAVA_OPTS</li></ul>",
    "summary": "先 Node 后 Java", "concept": "构建内存溢出", "links": ["Jenkins 流水线"]}},
  {{"point_id":"repo-user", "chunk_id": "F10-FAQ-0009", "type": "cloze", "category": "构建环境",
    "text": "获取凭据标识需要在 Jenkins 的 {{{{c1::仓库账号设置}}}} 中复制", "extra": "在凭据列表里按 IP 找对应仓库"}}
]}}
```
- 为每个知识点分配稳定 point_id，改写题干时保留；每条必须有 `chunk_id`（只能用下面列出的）、`category`、`type`；qa/judge/mcq/code 用 front/back，cloze 用 text/extra。
- `concept` 可选：填了才会生成 Obsidian 概念页；`links` 里的目标必须真实存在或本次新建。
- `image`：专题总结图每次必做，**默认本地非 AI 绘制**（0 积分）：全部批次 atoms 写完后跑一条命令 `card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json`，即自动 draw.io 优先、Pillow 兜底出图并写回 `image_origin=self`、`image_scope=topic`、图注「专题图：…（自绘）——…」；加 `--provider ai` 时**本机离线模型可用就直接调本机**（Qwen-Image-2.1 Turbo，内置 参考风格库，写回 `image_origin=ai_local`、0 公网积分），本机不可用才退回公网三步（出 `topic-prompt.md` → 公网 AI 绘图 → `attach --spec`，`image_origin=ai`，每专题配额 1 张）；用户明确要求公网 AI 时才加 `--ai-backend online`。由 `check_cards.py` 的 `topic_illustration_required` 与 AI 配额规则把关。**公网 AI 绘图禁止用于单卡配图**（本机模型可用时单卡也可用 `render --provider ai-local`，`image_origin=ai_local`、图注「AI图：」开头）。其余配图按需：只在图片能帮助解释主题（结构、流程、对比、空间关系、原文有解释力的图等）时配；简单定义、单条命令或数值卡可不配。优先从「本批可用配图」挑原文图（写路径 + `image_caption` + `image_origin`）；需补单卡图时可用本地非 AI 绘制：结构图/流程图用 `card_illustration.py diagram`（archify），纸感主题图用 `render --provider drawio`，兜底 `render`（Pillow），或本机离线模型 `render --provider ai-local`。画面只表现主题，不写答案要点，避免正面剧透。
- 图注写「看这张图先看什么」；同一张原文图最多挂 3 张卡且问法不同。`check_cards.py` 默认按需校验：给出配图就查文件、来源和图注，并按 `--profile` 给比例建议告警；只有专题明确要求每张卡都有图时才加 `--require-all-images`。

## 原文（带 chunk_id、章节、行号）

"""

SHARED_RULES_TEMPLATE = """# 拆点写卡规则（全专题只读一次）

只使用各批 `part-XX.md` 给出的原文，不引入外部知识；未列入当次 `brief.md` 的旧批次忽略。

## 硬规则
- 原子化：一张卡只考一个命题（20 秒内可答）；正面是可回答问句（最多 1 个问号、≤60 字），不写话题名。
- 判据化：背面用 `<ul><li>…</li></ul>` 列 2–4 条可勾选判据；数字、单位、命令、版本、限制条件必须回查原文，禁止「注意规范 / 详见原文」。
- 密度：每千字 {per1k} 张（各批另给预算上限）；纯背景、客套话、目录导航不出卡，跳过项在 `plan/points.json` 写 `skip_reason`；同命题只出一张，绝不凑题。
- 题型（目标配比 `{mix}`，上限指引而非硬凑）：
  - `qa`：用 `front` / `back`。
  - `cloze`：原句只挖 1 个 `{{{{c1::答案}}}}` 写进 `text`（题面不露答案），`extra` 写判断依据（不能为空，至少 1 条判据），不重复抄原文。
  - `judge`：陈述须有原文依据，`back` 写 `答案：正确/错误` + 错在哪条 + 正确表述。
  - `mcq`：`front` 题干下分行写 A–D 四项，`back` 写 `答案：X` + 各干扰项错因；凑不出 3 个真实干扰项就改 `qa`。
- 代码卡：真实片段、`code_ref`（`file:start-end`）与简短 `code_notes`（2–5 条解释为什么），核实过才填 `code_result`；保留 5–15 行关键代码、单行 ≤72 字符。
- 分类：每条 atom 的 `category` 必填（细粒度**知识主题分类**，如「构建」「状态管理」「缓存」），与 SKILL.md「先定笔记分类」确定的**一级牌组归属**（`10-牌组` 目录归属）分开，不要求等于一级归属；用户明确给了知识分类口径按用户，未给时按卡片内容写具体知识主题，`--category` 仅作默认兜底；不得留空、不得写「未分类」。
{profile_rules}
## 原子 JSON（写回各批指定的 `atoms/part-XX.json`）
- 外层 `{{"atoms":[...]}}`；每条必填 `point_id`（稳定短横线 ID，改写题干时保留）、`chunk_id`（只能用本批列出的 ID；综合多节时另加 `chunks` 数组）、`category`、`type`。
- `point_id` 跨批次不可重复；`summary` 仅填原文支持的 ≤30 字结论（有明确结论就写，没有就不写）；`concept` / `links` 按需填写，没有就不写（不要用空串、空数组占位），`links` 目标必须真实存在或本次新建；`image` / `image_caption` 仅配图时填写。
- 最小示例：
```json
{{"atoms":[{{"point_id":"build-mem","chunk_id":"DOC-0001","type":"qa","category":"构建","front":"构建内存溢出先调哪个参数？","back":"<ul><li>先调 NODE_OPTIONS</li><li>不够再调 JAVA_OPTS</li></ul>"}}]}}
```
- 专题总结图与按需配图在全部批次 atoms 写完后统一做一次（默认本地非 AI 一条命令直出，见 SKILL.md），写单批 atoms 时不必为每张卡找图。单卡配图可用原文图或本地绘制（`diagram`/`render`，`image_origin=self`），或本机离线模型可用时 `render --provider ai-local`（`image_origin=ai_local`，0 公网积分）；**单卡禁止公网 AI 绘图**，公网 AI 仅允许显式 `topic --provider ai --ai-backend online` 生成每专题最多 1 张专题总结图。原文图确能解释主题时可直接在 atom 写 `image` / `image_caption` / `image_origin`（`book` / `web` / `code`）；正面图与图注不得剧透答案，一图最多挂 3 张不同问法的卡。
- 前端页面卡（代码解读）：只要解读的代码涉及前端页面，笔记中就应尽量包含前端页面截图；讲具体页面时必须给页面图，不能只给结构图/流程图。无真机截图时用静态网页代码模拟界面，尽量与真机效果一致并截图保存到笔记中。页面在本机能真实运行 → `page_shots.py` 实拍（`image_origin=page_live`，图注必须以「页面实拍：」开头）；缺私服依赖/后端/设备宿主跑不起来 → `page_replica.py` 按源码证据做静态网页模拟（`image_origin=page_mock`，图注必须以「页面复刻（静态）：」开头，图注和正文都不得写成「实拍/真机截图/运行截图」）。页面清单在 `plan/pages.json`（先用 `page_replica.py plan --root <工程> --out plan/pages.json` 侦察，纯 HTML 业务页也是候选），画面写法可用声明式 `blocks`，也可用 `source_html` 块直接指向 `.vue`/`.wxml`/`.html`/`.jsx` 源码并给 `data`（自动渲染 Element/Vant/AntD 等 UI 组件、展开本地 Vue 子组件与同文件 JSX 函数组件、编译 SCSS/Less 子集并内联本地背景图；字符串值须同时进 `sample_texts`）；静态模拟后检查 `_report.json` 的 `fidelity.unresolved_components` 并打开 `_contact-sheet.jpg` 逐张核对保真度；静态模拟必须填源码文件+行号，画面文案要能在源码里找到，示例数据只能走 `sample_texts` 并在报告单列。前端工程 `code-map` 有页面候选时必须有非空清单（缺 `plan/pages.json` 报 `page_plan_missing`，空清单报 `page_plan_empty_despite_frontend`），只有确实无前端页面才写空清单加 `reason`。截图之外还要做页面解剖：先 `page_analysis.py scan` 产出 `plan/page-analysis.json`，每张页面卡在 atom 带 `page`（页面 name）、`page_aspect`（appearance/component/data/interaction/lifecycle/gap/contract 之一）、`page_analysis_ref`（`page-analysis.json#<page>`）；overview 页原有外观卡回填 appearance，deep 页按 `analysis_required_aspects` 补齐解剖卡。
"""

PROFILE_RULES = {
    "tech": "- 技术文档：命令、配置、参数、版本和阈值保留准确单位、默认值与前置条件。",
    "book": "- 书籍轨道：溯源以章名 + 小节为主，页码仅作辅助；书中原图用 `image_origin=book`。",
    "article": "- 文章解读（`--profile article`）：每条 atom 必须写 `layer`（`source` 原文 / `read` 转述 / `mine` 我的判断）与 `kpoint`（`claim/chain/concept/case/premise/bound/def/mech/cmp/flow/num/pit/code`）；卡背数字对应 `plan/claims.json` 的 `claim` id（无 id 的原始数字不写）；原文图 `image_origin=web`。",
}


def render_writing_rules(args):
    return SHARED_RULES_TEMPLATE.format(
        mix=args.type_mix, per1k=args.per_1k,
        profile_rules=PROFILE_RULES.get(args.profile, PROFILE_RULES["tech"]))


def short_image_note(note):
    for key in ("疑似图标/表情，通常不挂", "超宽条幅", "竖长图", "体积很小"):
        if key in (note or ""):
            return key.split("，")[0]
    return ""


def build_brief_md(chunks, data, args, total_chars, est, index, media_total):
    manifest_path = Path(args.chunks).parent / "manifest.json"
    manifest = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}
    files = manifest.get("files") or data.get("files") or []
    stats = manifest.get("stats") or {}
    ok_n = stats.get("files_ok", sum(1 for f in files if f.get("status") == "ok"))
    fail_n = stats.get("files_failed", sum(1 for f in files if f.get("status") == "failed"))
    skip_n = stats.get("files_skipped", sum(1 for f in files if f.get("status") == "skipped"))
    dup = stats.get("duplicates", []) or []
    bad_files = [f for f in files if f.get("status") in ("failed", "skipped")]
    chap = analyze_chapters(chunks)

    lines = [
        "# 制卡计划简报", "",
        "> 默认只需读本简报 + `writing-rules.md`（一次）+ 下方当次批次的 `part-XX.md`。",
        "> 不要整读 `chunks.json`、`manifest.json`、`part-XX.json` 或旧批次文件；只有排查失败/冲突时再定点查对应字段。", "",
        "## 摄取与规模",
        "- 切块：%d 块 / %d 字符；预估总卡量参考 ~%d 张；可配图媒体共 %d 张" % (len(chunks), total_chars, est, media_total),
        "- 文件：成功 %d / 跳过 %d / 失败 %d；重复跳过 %d" % (ok_n, skip_n, fail_n, len(dup)), "",
    ]
    if bad_files or dup:
        lines += ["## 未成功与重复来源（先处置或记录理由）"]
        for f in bad_files:
            lines.append("- `%s`：%s — %s" % (f.get("rel", "?"), f.get("status"), f.get("reason") or "未给原因"))
        for d in dup[:20]:
            lines.append("- 重复：`%s` = `%s`" % (d.get("file"), d.get("same_as")))
        lines.append("")

    lines += ["## 分类规则",
              "- 一级牌组归属（仓库 `10-牌组` 归属）按 SKILL.md「先定笔记分类」定：用户明确给出的优先；未说明时自己定并告知用户，或让用户定，不得静默套用、不得写「未分类」。",
              "- atom 的 `category` 是细粒度知识主题分类（如「构建」「状态管理」），写各卡真实主题，不必等于一级牌组归属；`--category` 仅作默认兜底。", "",
              "## 章节与子牌组建议",
              "- 建议按章拆子牌组：**%s**（一级章节 %d 个，实质章节 %d 个）" % (
                  "是" if chap["recommend_subdeck"] else "否",
                  chap["chapter_count"], chap["substantive_count"])]
    if chap["reasons"]:
        lines.append("- 理由：" + chap["reasons"][0])
    deeper = chap.get("deeper")
    if deeper:
        lines.append("- 长文提示：当前第 1 级基本是文档总标题；如需按节拆子牌组，先看 `--heading-level %d`（可识别 %d 节，建议=%s）。" % (
            deeper["level"], deeper["chapter_count"], "是" if deeper["recommend_subdeck"] else "否"))
    lines += ["- 用户确认拆子牌组后，`prepare` / `publish` 同时加 `--subdeck chapter`（拆法未确认前不擅自拆）。", "",
              "## 本次有效批次（共 %d 批）" % len(index),
              "| 批次 | 任务包（均在 plan/ 下） | 块数 | 字数 | 预算卡量 |",
              "|---|---|---:|---:|---:|"]
    for row in index:
        lines.append("| %s | `part-%s.md` | %d | %d | %d |" % (
            row["part"], row["part"], row["chunks"], row["chars"], row["budget_cards"]))
    lines += ["", "写完各批 `atoms/part-XX.json` 与 `plan/points.json` 后，按 SKILL.md 做一次专题总结图，再跑 `delivery.py prepare`。"]
    return "\n".join(lines) + "\n"



def norm(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    s = re.sub(r"\s+", "", s).lower()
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
        out = parse_mix(DEFAULT_TYPE_MIX)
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
    data = json.loads(Path(args.chunks).read_text(encoding="utf-8"))
    chunks = list(quality.index_chunks(data).values())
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
    data = json.loads(Path(args.chunks).read_text(encoding="utf-8"))
    chunks = list(quality.index_chunks(data).values())
    if not chunks:
        raise SystemExit("chunks.json 为空，先跑 ingest_source.py")

    if args.media_list_limit < 0:
        raise SystemExit("--media-list-limit 不能为负数")
    total_chars = sum(c["chars"] for c in chunks)
    if not re.fullmatch(r"\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?", args.per_1k):
        raise SystemExit("--per-1k 应为正数或区间")
    rates = list(map(float, args.per_1k.split("-")))
    if min(rates) <= 0 or rates != sorted(rates) or args.max_cards < 0 or args.budget_chars < 1:
        raise SystemExit("密度或预算无效")
    est = max(1, round(total_chars * sum(rates) / len(rates) / 1000))
    if args.max_cards:
        est = min(est, args.max_cards)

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
    shares = [sum(c["chars"] for c in part) * est / max(1, total_chars) for part in parts]
    budgets = list(map(int, shares))
    for i in sorted(range(len(parts)), key=lambda i: budgets[i] - shares[i])[:est - sum(budgets)]:
        budgets[i] += 1
    Path(args.out, "writing-rules.md").write_text(
        render_writing_rules(args), encoding="utf-8")

    for i, part in enumerate(parts, 1):
        pid = "%02d" % i
        budget_cards = budgets[i-1]
        if args.inline_rules:
            md = [PROMPT_RULES.format(part=pid, mix=args.type_mix, per1k=args.per_1k,
                                      budget_cards=budget_cards,
                                      atoms_out="atoms/part-%s.json" % pid)]
        else:
            md = ["# part-%s（%s）" % (pid, topic), "",
                  "规则读 `writing-rules.md`（一次）；配比 `%s`，≤%d 张；写回 `atoms/part-%s.json`。" % (
                      args.type_mix, budget_cards, pid), ""]
        for c in part:
            loc = c.get("loc") or {}
            where = ""
            if loc.get("line_start"):
                where = "行%s–%s" % (loc["line_start"], loc.get("line_end", "?"))
            elif loc.get("page"):
                where = "p%s" % loc["page"]
            if args.inline_rules:
                head = " > ".join(c["heading"]) or "（无标题）"
                md.append("### %s ｜ %s ｜ %s" % (c["id"], head, where or c["rel"]))
                md.append("")
                md.append("候选锚点：%s" % ("、".join(anchors_of(c["text"])) or "无"))
                md.append("")
                md.append("```text")
            else:
                leaf = (c.get("heading") or ["无标题"])[-1]
                md.append("### %s%s%s" % (c["id"], "（" + leaf + "）" if leaf else "", " " + where if where else ""))
                md.append("")
                md.append("```")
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
        if part_media and args.inline_rules:
            md += ["## 本批可用配图（按需选用；不要求每卡有图，但专题必须 1 条专题总结图）", "",
                   "共 %d 张，全部来自本批原文；只挑真正解释主题的挂卡。" % len(part_media),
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
        elif part_media and args.media_list_limit:
            referenced = [m for m in part_media if media_chunks.get(m)]
            shown = referenced[:args.media_list_limit]
            if shown:
                md += ["## 图片（目录 ingest/media/，按需选用；共 %d 张，完整见 part-%s.json）" % (len(part_media), pid), ""]
                for m in shown:
                    meta = image_meta(m)
                    dims = "%d×%d" % (meta[0], meta[1]) if meta and meta[0] else "?"
                    refs = media_chunks.get(m, [])
                    cids = refs[0] + (" 等%d块" % len(refs) if len(refs) > 1 else "") if refs else "?"
                    note = short_image_note(image_note(*meta)) if meta else ""
                    extra = ("；" + note) if note else ""
                    md.append("- `%s`（%s，%s%s）" % (os.path.basename(m), dims, cids, extra))
                md.append("")
        json_media = [{"path": m,
                       "dims": ("%d×%d" % (image_meta(m)[0], image_meta(m)[1])
                                if image_meta(m) and image_meta(m)[0] else ""),
                       "chunks": media_chunks.get(m, [])} for m in part_media] if part_media else []
        Path(args.out, "part-%s.md" % pid).write_text("\n".join(md), encoding="utf-8")
        tmpl = {"part": pid, "topic": topic, "type_mix": args.type_mix,
                "chunk_ids": [c["id"] for c in part], "budget_cards": budget_cards,
                "media": part_media, "atoms": []}
        if part_media:
            tmpl["media_meta"] = json_media
        Path(args.out, "part-%s.json" % pid).write_text(
            json.dumps(tmpl, ensure_ascii=False, indent=2), encoding="utf-8")
        index.append({"part": pid, "chunks": len(part), "chars": sum(c["chars"] for c in part),
                      "budget_cards": budget_cards})

    # 每次重切更新来源清单，手工维护的 points.json 和 atoms 始终保留。
    inventory = [{"chunk_id": c["id"], "source": c["rel"], "heading": c["heading"],
                  "anchors": anchors_of(c["text"]), "chars": c["chars"]} for c in chunks]
    Path(args.out, "source-inventory.json").write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(os.path.join(args.out, "split-index.json"), "w", encoding="utf-8") as stream:
        json.dump({"topic": topic, "chunks": len(chunks), "chars": total_chars,
                   "est_cards": est, "parts": index, "per_1k": args.per_1k,
                   "type_mix": args.type_mix, "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M")},
                  stream, ensure_ascii=False, indent=2)
    media_total = sum(len(f.get("media") or []) for f in data.get("files", []))
    brief_path = Path(args.out, "brief.md")
    brief_path.write_text(
        build_brief_md(chunks, data, args, total_chars, est, index, media_total),
        encoding="utf-8")
    print(json.dumps({"parts": index, "est_cards": est, "chars": total_chars,
                      "out": args.out, "brief": str(brief_path),
                      "rules": str(Path(args.out, "writing-rules.md"))},
                     ensure_ascii=False, separators=(",", ":")))


# ---------------------------------------------------------------- merge

def load_atoms(patterns, chunks=None, pending=None, merged=None):
    pending = [] if pending is None else pending
    merged = [] if merged is None else merged
    groups = {}
    files = []
    for pattern in patterns:
        matches = [pattern] if os.path.isfile(pattern) else glob.glob(pattern)
        if not matches:
            pending.append({"ref": str(pattern), "reason": "未找到指定批次"})
        files.extend(matches)
    files = sorted(set(files))
    for f in files:
        data = json.loads(Path(f).read_text(encoding="utf-8"))
        rows = data.get("atoms") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise ValueError(f + " 需要 atoms 数组")
        if not rows and isinstance(data, dict) and data.get("budget_cards", 1) and not data.get("skip_reason"):
            pending.append({"ref": f, "reason": "空批次，请补充卡片或 skip_reason"})
        for index, a in enumerate(rows, 1):
            ref = "%s#%d" % (f, index)
            reason = quality.shape(a)
            if not reason:
                ids = quality.references(a)
                if a.get("type", "qa") not in TYPES:
                    reason = "未知题型"
                elif not quality.question(a):
                    reason = "正面为空"
                elif chunks is not None and (not ids or set(ids) - chunks.keys()):
                    reason = "缺少或未知来源块 " + ", ".join(x for x in ids if x not in chunks)
            if reason:
                pending.append({"ref": ref, "reason": reason, "atom": a})
                continue
            if ids:
                a.update(chunk_id=ids[0], chunks=ids)
            key = quality.question(a)
            groups.setdefault(key, []).append((ref, a))
    atoms = []
    for group in groups.values():
        first_ref, first = group[0]
        # 仅折叠内容完全相同的副本，保留所有证据。含不同身份、图片、代码的题也需复核。
        def payload(a):
            return {k: v for k, v in a.items() if k not in ("chunk_id", "chunks")}
        if any(payload(a) != payload(first) for _, a in group[1:]):
            pending.extend({"ref": ref, "reason": "同题内容冲突，请核对答案和限定条件", "atom": a}
                           for ref, a in group)
            continue
        for ref, a in group[1:]:
            merged.append({"ref": ref, "into": first_ref})
            first["chunks"] = list(dict.fromkeys(quality.references(first) + quality.references(a)))
        first["_src_file"] = first_ref
        atoms.append(first)
    return atoms


def doc_name(rel, rels):
    stem = Path(rel).stem
    if sum(Path(r).stem.casefold() == stem.casefold() for r in rels) > 1:
        return stem + "-" + hashlib.sha256(rel.encode()).hexdigest()[:10]
    return stem


def build_card(a, chunk, gen_at, deck_default_cat, doc_titles=(), files_meta=None):
    typ = a.get("type") or "qa"
    if typ not in TYPES:
        typ = "qa"
    cat = (a.get("category") or deck_default_cat or "").strip()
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
            "level": a.get("level") or "L2", "chunk_id": a.get("chunk_id"),
            "chunks": a.get("chunks") or ([a.get("chunk_id")] if a.get("chunk_id") else []),
            # 子牌组覆盖：deck=完整牌组名（最高优先），chapter=按章节标题匹配
            "deck": (a.get("deck") or "").strip(),
            "chapter": (a.get("chapter") or "").strip()}
    # 可选字段只在有值时落盘：空串/空数组不写，避免交付数据里满是“假缺口”空字段。
    for key in ("summary", "concept"):
        val = a.get(key)
        val = val.strip() if isinstance(val, str) else val
        if val:
            card[key] = val
    for key in ("tags", "links"):
        val = a.get(key)
        if isinstance(val, list) and val:
            card[key] = val
    # 代码解读轨道：原子可自带代码出处（file:line）与结构化 refs，覆盖 chunk 来源
    if a.get("source"):
        card["source"] = a["source"]
    if a.get("refs"):
        card["refs"] = a["refs"]
    # 解读层字段：原文/转述/我的判断分层、知识点类型、事实条目 id、图片来源。
    # 代码示例卡：code=真实片段、code_ref=file:start-end、code_notes=逐行注释、code_lang=语言。
    # 有才写——不带这些字段的旧 atoms 产出的 cards.json 与改动前逐字段一致。
    for key in ("layer", "kpoint", "claim", "image_origin", "image_scope", "image_slot", "image_fit",
                "code", "code_lang", "code_ref", "code_notes", "guid", "point_id", "code_result"):
        val = a.get(key)
        if val or (key == "code_result" and val is not None):
            card[key] = val
    # 页面解剖卡：page=页面名、page_aspect=解读方面（见 page_analysis.ASPECTS）、
    # page_analysis_ref=plan/page-analysis.json 中的页面记录引用。同样有值才落盘。
    for key in ("page", "page_aspect", "page_analysis_ref"):
        val = a.get(key)
        if isinstance(val, str):
            val = val.strip()
        if val:
            card[key] = val
    # 七维代码解读：dim=function|architecture|code|syntax|data|api|logic；
    # 语法卡 lang/syntax_concept/syntax_category(language|framework|build)；
    # 证据分层 evidence_tag 与置信度 confidence；图类型 figure_type（供 code_audit 统计）。有才写。
    for key in ("dim", "lang", "syntax_concept", "syntax_category", "evidence_tag",
                "figure_type"):
        val = a.get(key)
        if isinstance(val, str):
            val = val.strip()
        if val:
            card[key] = val
    if a.get("confidence") is not None:
        card["confidence"] = a.get("confidence")
    if typ == "cloze":
        card["text"] = a.get("text", "")
        card["extra"] = a.get("extra", "")
        card["front"] = plain(card["text"])
        card["back"] = plain(card["extra"])
        # 填空卡也支持配图（build_apkg 渲染到 Extra 答案面），需透传
        img = (a.get("image") or "").strip()
        if img:
            card["image"] = img
            cap = (a.get("image_caption") or "").strip()
            if cap:
                card["image_caption"] = cap
    else:
        card["front"] = a.get("front", "")
        card["back"] = a.get("back", "")
        img = (a.get("image") or "").strip()
        if img:
            card["image"] = img
            cap = (a.get("image_caption") or "").strip()
            if cap:
                card["image_caption"] = cap
    return card


def write_cornell(path, cards, chunks_by_id, title):
    lines = ["# %s · 康奈尔笔记" % title, "",
             "> 线索栏＝卡正面，笔记区＝判据，总结栏＝一句话。每行对应一张 Anki 卡（行尾 K 编号）。", ""]
    cur_head = None
    for c in cards:
        head = " > ".join(chunks_by_id.get(c["chunk_id"], {}).get("heading") or []) or "未分章"
        if head != cur_head:
            cur_head = head
            lines += ["", "**%s**" % head, ""]
            lines += ["| 线索（正面） | 笔记（判据） | 总结 | K |", "|---|---|---|---|"]
        q = plain(c["front"]).replace("|", "\\|").replace("\n", "<br>")
        a = plain(c["back"]).replace("|", "\\|").replace("\n", "<br>")
        s = (c.get("summary") or "").replace("|", "\\|")
        lines.append("| %s | %s | %s | %s |" % (q, a, s, c.get("kid", "")))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def write_obsidian(out_dir, topic, cards, chunks_by_id, files_meta, gen_at, vault=None):
    """source-<doc>.md + <概念>.md + index/log 片段。"""
    base = os.path.join(vault, topic) if vault else os.path.join(out_dir, "obsidian")
    os.makedirs(base, exist_ok=True)
    written = []
    by_file = {}
    for c in cards:
        by_file.setdefault(chunks_by_id[c["chunk_id"]]["rel"], []).append(c)

    for rel, cs in by_file.items():
        doc = doc_name(rel, by_file)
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
        Path(p).write_text("\n".join(lines), encoding="utf-8")
        written.append(p)

    concepts = [c for c in cards if c.get("concept")]
    pages = {}
    for c in concepts:
        nm = re.sub(r'[\\/:*?"<>|]', "", c["concept"]).strip()
        if not nm:
            continue
        lines = ["---", "tags: [concept, %s]" % topic, "type: concept",
                 'source: "[[source-%s]]"' % doc_name(chunks_by_id[c["chunk_id"]]["rel"], by_file),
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
        lines += ["", "## 出处", "", "- [[source-%s]]" % doc_name(chunks_by_id[c["chunk_id"]]["rel"], by_file), ""]
        if nm in pages:
            pages[nm].extend(lines[8:])
        else:
            pages[nm] = lines
    for nm, lines in pages.items():
        Path(base, nm + ".md").write_text("\n".join(lines), encoding="utf-8")
        written.append(os.path.join(base, nm + ".md"))

    idx = ["# %s · 索引片段" % topic, "", "## 📄 资料摘要 (Sources)", ""]
    for rel in by_file:
        doc = doc_name(rel, by_file)
        idx.append("- [[source-%s]] — %s，%d 张卡" % (doc, rel, len(by_file[rel])))
    if concepts:
        idx += ["", "## 💡 概念 (Concepts)", ""]
        for c in concepts:
            nm = re.sub(r'[\\/:*?"<>|]', "", c["concept"]).strip()
            if nm:
                idx.append("- [[%s]] — %s" % (nm, c.get("summary") or plain(c["front"])))
    p = os.path.join(base, "index.snippet.md")
    Path(p).write_text("\n".join(idx), encoding="utf-8")
    log = ["# 导入日志片段", "",
           "- %s 导入「%s」：%d 份资料、%d 张卡、%d 条概念笔记" % (
               gen_at, topic, len(by_file), len(cards), len(concepts))]
    p2 = os.path.join(base, "log.snippet.md")
    Path(p2).write_text("\n".join(log), encoding="utf-8")
    return base, written


def cmd_merge(args):
    import card_format  # 同目录脚本；提供本机全局默认样式
    style = args.style or card_format.default_style()
    data = json.loads(Path(args.chunks).read_text(encoding="utf-8"))
    chunks = quality.index_chunks(data)
    files_meta = {r["rel"]: r.get("meta") or {} for r in data.get("files", []) if r.get("status") == "ok"}

    if Path(args.out, "gen", "identity.json").exists():
        raise SystemExit("已启用身份台账，请经 delivery.py 累计交付")
    pending, merged = [], []
    atoms = load_atoms(args.atoms, chunks, pending, merged)
    review = Path(args.out, "review")
    review.mkdir(parents=True, exist_ok=True)
    (review / "merge.json").write_text(json.dumps({"pending": pending, "merged": merged},
                                                ensure_ascii=False, indent=2), encoding="utf-8")
    if not atoms:
        raise SystemExit("没有可合并的 atoms，见 review/merge.json")

    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    cards = []
    order = {cid: i for i, cid in enumerate(chunks)}
    # 只有一个层级的标题＝文档标题（H1），不作为出处前缀
    doc_titles = {c["heading"][0] for c in chunks.values() if len(c.get("heading") or []) == 1}
    for a in atoms:
        cid = a.get("chunk_id")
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
    covered = {k for c in cards for k in quality.references(c) if k in chunks}
    uncovered = [{"id": cid, "heading": " > ".join(c["heading"]), "chars": c["chars"]}
                 for cid, c in chunks.items() if cid not in covered]
    cov = {"chunks": len(chunks), "chunks_with_cards": len(covered),
           "coverage_rate": round(len(covered) / max(1, len(chunks)), 3),
           "uncovered": uncovered, "pending": len(pending), "merged": len(merged),
           "unknown_chunk_ids": sorted({x for p in pending if "未知来源" in p["reason"]
                                        for x in quality.references(p["atom"]) if x not in chunks})}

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
            old_deck_json = json.loads(Path(deck_json_path).read_text(encoding="utf-8"))
            for d in old_deck_json.get("subdecks") or []:
                if isinstance(d, dict) and d.get("name") and d.get("id") is not None:
                    prior_ids[d["name"]] = int(d["id"])
        except (ValueError, OSError) as exc:
            raise ValueError("无法读取历史牌组 ID，停止重分配") from exc
    # ID 口径统一走 id_policy：显式参数 > 本专题台账 gen/deck.json > 只读避让分配；
    # 不再硬编码父 deck_id 1800000000201，模型默认仍为全库共用 200/202（兼容红线③）。
    # 注意：本函数成功路径不写 stderr，保持 delivery 单行错误 JSON 契约。
    import id_policy
    subs_hint = 1
    if args.subdeck == "chapter":
        subs_hint = max(1, sum(1 for c in cards if (c.get("chapter") or "").strip()))
    resolved = id_policy.resolve_merge_ids(
        explicit_deck_id=args.deck_id,
        explicit_model_id=args.model_id,
        explicit_cloze_model_id=args.cloze_model_id,
        out_dir=out, id_scan_root=getattr(args, "id_scan_root", None),
        subs_hint=subs_hint,
        include_anki=not getattr(args, "no_anki_id_probe", False),
    )
    args.deck_id = resolved["deck_id"]
    args.model_id = resolved["model_id"]
    args.cloze_model_id = resolved["cloze_model_id"]
    next_subdeck_id = int(args.subdeck_id_start or (args.deck_id + 100))
    used_deck_ids = ({int(args.deck_id), args.model_id, args.cloze_model_id}
                     | set(prior_ids.values())
                     | set(resolved.get("used_ids") or ()))
    chap_index, chap_title = {}, {}
    if args.subdeck == "chapter" and args.deck_template == "{parent}::{idx:02d} {title}":
        for prior in prior_ids:
            m = re.fullmatch(re.escape(args.deck) + r"::(\d+) (.+)", prior)
            if m:
                key = norm(m[2])
                chap_index[key], chap_title[key] = int(m[1]), m[2]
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
                m = re.match(r"^(\d{1,2})[.、)）\s]+(.+)", title)
                if m and chap_index.get(norm(m[2])) == int(m[1]):
                    key = norm(m[2])
                if key not in chap_index:
                    chap_index[key] = max(chap_index.values(), default=0) + 1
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

    # 顶层分类未指定时用出现最多的卡片分类回填，避免写出空串误导下游
    top_cat = (args.category or "").strip()
    if not top_cat and cards:
        counts = {}
        for _c in cards:
            _cat = (_c.get("category") or "").strip()
            if _cat:
                counts[_cat] = counts.get(_cat, 0) + 1
        if counts:
            top_cat = max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
    cfg = {
        "title": "%s · 卡片总表" % args.deck,
        "deck": args.deck,
        "deck_id": args.deck_id,
        "style": style,
        "type_mix": args.type_mix,
        "category": top_cat,
        "model": {"name": "%s·问答" % args.deck, "id": args.model_id, "fields": ["正面", "背面"]},
        "cloze_model": {"name": "%s·填空" % args.deck, "id": args.cloze_model_id, "fields": ["Text", "Extra"]},
        "stamp_time": True,
        "generated_at": gen_at,
        "cards": cards,
    }
    if (getattr(args, "deck_category", None) or "").strip():
        cfg["deck_category"] = args.deck_category.strip()
    if sub_decks:
        cfg["decks"] = sub_decks
    quality.validate_config(cfg)
    Path(gen_dir, "cards.json").write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    deck_meta = {"deck": args.deck, "deck_id": args.deck_id, "model_id": args.model_id,
                 "cloze_model_id": args.cloze_model_id, "style": style,
                 "type_mix": args.type_mix, "category": top_cat, "generated_at": gen_at}
    if (getattr(args, "deck_category", None) or "").strip():
        deck_meta["deck_category"] = args.deck_category.strip()
    if sub_decks:
        deck_meta["subdecks"] = sub_decks
        deck_meta["cards_by_deck"] = deck_counts
    Path(gen_dir, "deck.json").write_text(
            json.dumps(deck_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(plan_dir, "type-mix-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    cov["cards_by_deck"] = deck_counts
    Path(plan_dir, "coverage.json").write_text(
            json.dumps(cov, ensure_ascii=False, indent=2), encoding="utf-8")

    notes = []
    if args.notes in ("both", "cornell"):
        for rel in sorted({chunks[c["chunk_id"]]["rel"] for c in cards}):
            doc = doc_name(rel, {ch["rel"] for ch in chunks.values()})
            path = os.path.join(out, "notes", "康奈尔", doc + ".md")
            write_cornell(path, [c for c in cards if chunks[c["chunk_id"]]["rel"] == rel],
                          chunks, doc)
            notes.append(path)
    obs = None
    if args.notes in ("both", "obsidian"):
        obs, written = write_obsidian(out, args.deck, cards, chunks, files_meta, gen_at, args.vault)
        notes += written

    print(json.dumps({"pending": len(pending), "merged": len(merged), "cards": total, "actual": actual, "deviation_pp": report["deviation_pp"],
                      "deck_id": args.deck_id, "deck_id_source": resolved["deck_id_source"],
                      "coverage": cov["coverage_rate"], "notes": len(notes),
                      "subdecks": sub_decks, "cards_by_deck": deck_counts,
                      "cards_json": os.path.join(gen_dir, "cards.json"),
                      "obsidian": obs}, ensure_ascii=False, indent=2))


def main(argv=None):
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
    sp.add_argument("--type-mix", dest="type_mix", default=DEFAULT_TYPE_MIX)
    sp.add_argument("--profile", choices=("tech", "book", "article"), default="tech",
                    help="writing-rules.md 的场景补充规则；默认 tech")
    sp.add_argument("--inline-rules", dest="inline_rules", action="store_true",
                    help="旧式自包含模式：每个 part-XX.md 内嵌完整规则、锚点与最多 60 条图片说明")
    sp.add_argument("--media-list-limit", dest="media_list_limit", type=int, default=20,
                    help="紧凑模式下每个 part-XX.md 最多列出的正文引用图片数（0=不列，默认 20）")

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
    mg.add_argument("--deck-id", dest="deck_id", type=int, default=None,
                    help="父牌组 ID：不传时先复用本专题 gen/deck.json，再不行由 id_policy 只读扫描本地与 AnkiConnect 分配不冲突 ID（不再默认 1800000000201）")
    mg.add_argument("--model-id", dest="model_id", type=int, default=None,
                    help="问答模型 ID：默认沿用台账或全库共用 1800000000200")
    mg.add_argument("--cloze-model-id", dest="cloze_model_id", type=int, default=None,
                    help="填空模型 ID：默认沿用台账或全库共用 1800000000202")
    mg.add_argument("--id-scan-root", dest="id_scan_root", default=None,
                    help="额外扫描已用 ID 的根目录（如各专题共同上级目录）")
    mg.add_argument("--no-anki-id-probe", dest="no_anki_id_probe", action="store_true",
                    help="分配 ID 时不连 AnkiConnect，只扫本地 JSON（离线/CI 用）")
    mg.add_argument("--category", default="",
                    help="默认知识主题分类兜底（细粒度主题标签，非一级牌组目录名）；atom 自带 category 优先")
    mg.add_argument("--deck-category", dest="deck_category", default=None,
                    help="可选：一级牌组归属（如 05-全栈与后端），只记入台账顶层 deck_category，不改卡片 category")
    mg.add_argument("--style", default=None,
                    help="显示样式：classic/paper/cornell/code/dark；不传取本机全局 config.json（默认 paper）")
    mg.add_argument("--type-mix", dest="type_mix", default=DEFAULT_TYPE_MIX)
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

    args = ap.parse_args(argv)
    if args.cmd == "split":
        cmd_split(args)
    elif args.cmd == "chapters":
        cmd_chapters(args)
    else:
        cmd_merge(args)


if __name__ == "__main__":
    main()
