---
name: anki-card-generator
description: 从文档、网页、微信读书、代码或技能工程制作 Anki 问答、填空、判断、选择、代码与看图卡。用于生成或续写牌组、核对原文、审查待处理卡、输出累计 APKG 和康奈尔或 Obsidian 笔记、预览手机卡面及检查重导重复。
agent_created: true
---

<!-- STYLE-SYNC:START -->
> 样式同步：v1.33.1 · `paper-sheet-v2` v2.2.0＋40 项微调 · md5 `806fb699`（PAPER_SHA） · sync_from_ankihub.py 自动维护勿手改，详见 style_sync_state.json
<!-- STYLE-SYNC:END -->

# Anki 制卡

技能根 = 本文件所在目录（命令中 `scripts/...` 均相对技能根）；每专题独立一个 `$OUT`。保留原文、原卡与已交付包；优先交付有证据且审核过的卡，问题卡写明缺口，修好后重发累计完整包。默认只生成文件。

**省 Token**：每场景只读命中的主参考；大文件先 Grep `^#` 定位小节再按段 Read。参数查 `--help` 不通读源码；出包/审核只读简报与审核包，不并开多份大 JSON。

## 选择输入（只读命中的主参考）

| 场景 | 主参考（`references/` 下） | 备注 |
|---|---|---|
| 本地文档/文件夹纯拆点 | 直接走主流程 | 抓网页/公众号读 `track-documents.md` A0，长图 OCR 读 A0.5 |
| 文章/公众号「解读」 | [文章解读](references/article-interpretation.md) | `plan`/`prepare`/`publish` 全程 `--profile article` |
| 微信读书或书籍 | 已导出正文走主流程；选入口/截图/OCR/页码查 `track-weread.md` C0–C3 | 解读稿按需查 `weread-interpretation.md` |
| 代码工程 | [代码解读](references/code-interpretation.md)（Grep `^## D` 只读当段，不读 `track-projects.md`） | 七维不适用写依据；按需读 `code-reading-checklist.md`/`code-syntax-cards.md`/`code-prompts.md` |
| 技能工程 | [技能解读](references/skill-interpretation.md) | 排除输出目录与第三方库，记路径行号 |
| 续写、累计交付、迁移、样式验收 | [交付说明](references/delivery.md) | 普通续写不读 `repo-mode.md` |
| 历史五字段代码精讲 | `track-legacy.md` + `repo-mode.md` | 仅限原有五字段工程 |
| 涉密词缩写 / 脱敏 | [涉密缩写规则](references/desensitization-abbreviations.md) | 仅用户明确要求时，见第 5 步 |
| 拆点/问法扩展 | [笔记方法](references/note-methods.md) | 七类问法、康奈尔 |
| 维护与故障 | [维护手册](references/track-maintenance.md) | 导入异常、重导、迁移 |

代码最短链路：`code_scan.py --root <repo> --out "$OUT/gen"` → `code_pack.py --root <repo> --out "$OUT/plan/context-pack" --theme <主题>` → `code_audit.py --out "$OUT" --code-root <repo>`（`delivery.py --code-root` 自动跑审计）。

## 0. 先定笔记分类（用户没说明时必须二选一）

- 用户明确说了分类（如「归到 05-全栈与后端」）→ 直接采用。
- **用户未说明分类** → 禁止静默套默认、留空或写「未分类」，必须二选一：① **自己定**（按 `references/repo-mode.md` 的 `10-牌组` 八个一级分类选一级牌组归属，一句话告知用户「本次一级归属分类：X（自定可改）」）；② **让用户定**（跨类或拿不准时给 2–3 个候选问用户）。
- 一级牌组归属只约束仓库落点 `10-牌组/<一级分类>/<牌组>/`、`--deck` 归属与可选台账 `deck_category`；atom/卡面的**知识主题分类** `category` 是细主题（如「构建」「状态管理」），不要求等于一级归属（除非用户明确要求）。

## 1. 核对环境并规划

离线只查依赖、缺则说明不擅装。已有专题沿用台账原 ID 与牌组全名；新专题用 `id_alloc.py`（只读）核对父 `deck_id`。ID 口径统一在 `scripts/id_policy.py`：父 `deck_id` 按显式参数 > 台账 > 自动避让本地与只读 AnkiConnect 占用分配（默认共用模型 `1800000000200`/`1800000000202` 不变）。

```bash
python3 scripts/ensure_genanki.py --check
python3 scripts/id_alloc.py --root "<存放各专题的上级目录>"
python3 scripts/delivery.py plan --in "$SOURCE" --out "$OUT" --deck "$DECK"
```

`plan` 后只读 `plan/brief.md`（失败/跳过先处置；未列批次忽略）和 `plan/writing-rules.md`、各有效 `plan/part-XX.md`；**正常写卡不读** `part-XX.json`/`chunks.json`/`manifest.json`/`source-inventory.json`/`split-index.json`。多页教程 `plan` 加 `--by-page`；外部自包含用 `plan_cards.py split --inline-rules`。

## 2. 拆点和写卡

只读一次 `writing-rules.md` 与各有效 `part-XX.md`。先在 `plan/points.json` 记 `point_id`/`chunk_id`/`goal`（跳过写 `skip_reason`），再写 `plan/atoms/part-XX.json`（`{"atoms":[...]}`），改写复用原 `point_id`。问答一卡一问、背面 2–4 判据并回查数字/命令；填空单空不抄原文；代码卡带真实片段、`code_ref`、`code_notes`。atom `category` 必填**知识主题分类**（细主题，`--category` 仅兜底），不得留空或写「未分类」。

### 配图硬门禁（做对应配图前读对应参考的指定小节，不必整读）

- **专题总结图（新专题必做，`prepare` 前完成）**：1 条已有笔记带 `image_scope=topic`、`image_origin=poster`（默认）/`ai_local`/`self`/`ai` 与「专题图：」开头图注（`self` 还须「（自绘）」），不新建总览卡；缺图报 `topic_illustration_required`。命令：`python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json`。
  - 默认 `auto`：有 Chrome 走 `poster`（0 积分），仅策略与 CLI 均 auto 时运行失败才降级本机 `ai_local` → draw.io → Pillow；显式 `--provider poster` 失败硬报错。卡检不实时探测服务：非 `poster`/`ai_local` 专题图须匹配标准命令 `manifest.json` 降级记录（或 `topic_provider` 显式设 `drawio`/`pillow`），否则报 `topic_illustration_local_required`；仅用户明确要非 AI 绘制才加 `--allow-local-ai-fallback`。用户禁用本地AI→全程加 `--no-local-ai`（细则读专题配图）。
  - 剧透词报 `illustration_spoiler_risk` 不绕过；公网 AI 每专题≤1 张且**仅限专题图**，单卡公网 AI 禁（`ai_image_non_topic`）。风格包/`--provider ai`/`--outline` 等读 [专题配图](references/topic-illustrations.md)。历史专题图自动沿用，旧多 AI 图续写加 `--allow-legacy-ai`。
- **其余配图按需**（详见 [专题配图](references/topic-illustrations.md) 第三节）：原文图写 atom `image`/`image_caption`/`image_origin`；结构/流程图 `card_illustration.py diagram --point-id <id>`；纸感图 `render --provider drawio`；本机模型可用可 `render --provider ai-local`。一图≤3 卡不剧透；仅用户要求每卡有图才加 `--require-all-images`。
- **前端页面图（代码涉前端必含，不能拿结构图代替；细节读 [代码解读](references/code-interpretation.md) D2.2）**：`page_replica.py plan` 出 `plan/pages.json` 并补 `sources`/`sample_texts` → 能运行 `page_shots.py` 实拍（`page_live`、图注「页面实拍：」），跑不起来 `page_replica.py render` 静态模拟（`page_mock`、图注「页面复刻（静态）：」，禁冒充「实拍/真机」）→ 开 `_contact-sheet.jpg` 核对。缺清单报 `page_plan_missing`、有候选但 `selected` 空报 `page_plan_empty_despite_frontend`；确无前端写空 `pages=[]` 加 `reason`。
  - 页面解剖 `page_analysis.py scan` 产 `plan/page-analysis.json`（[页面解剖](references/page-analysis.md)），页面卡 atom 带 `page`/`page_aspect`/`page_analysis_ref`；默认告警，`--require-page-analysis` 升硬门禁。
- **代码截图与工程图（按需）**：代码截图见 [代码截图](references/code-shots.md)（`code_shots.py` plan→render，`code_shot`「代码截图：」，0–5 张、≤25% 卡；≤18 行用文字代码块）。工程图 2–3 张用 `code_figure.py`（drawio/archify/graphviz，`--tool auto` 失败不静默降级，选型见 [代码图规范](references/code-diagrams.md)），挂卡后**必须打开 PNG 复核**。
- 默认样式 `paper`（另有 classic/cornell/code/dark），不影响 GUID；看样式总览跑 `python3 scripts/style_gallery.py --open`。

## 3. 审核与累计交付

```bash
python3 scripts/delivery.py prepare --out "$OUT" --deck "$DECK"
python3 scripts/delivery.py publish --out "$OUT" --deck "$DECK"
```

两次参数一致（续写自动沿用台账 ID，也可显式传 `--deck-id` 等）。复核只读 `review/review-packet.json`（共享原文在 `evidence`，含 16 位 `fingerprint`；不重复读 `review/tasks.json`），实际核对后写 `review/decisions.json`，禁止统一理由批量 pass：

```json
[{"point_id":"cache-period","fingerprint":"3f9a1c2e8b4d6071","decision":"pass","reason":"原文明确写入后30秒，挖空含单位。"}]
```

文章两次都带 `--profile article --claims ... --quote-source ...`，书籍 `--profile book`，代码 `--code-root ... --code-map ...`，拆子牌组两次都加 `--subdeck chapter`。仅 `published=true` 表示新包已写入；不要直接对台账目录 merge、append 或改 `gen/`。

## 4. 验收与交付

- 默认只读 `review/brief.md`；定点排查再查 `quality.json`/`pending.json`/`delivery/changes.json` 对应条目。
- 跑 `python3 scripts/mobile_check.py --cards "$OUT/gen/cards.json"`；交付 APKG、TSV、HTML、总表与笔记并说明新增/更新/保留/待处理；重导只用 APKG。
- 仅用户明确要求才操作 Anki：`anki_import.py` 默认导入后同步并查 `usn=-1`（同步失败退出码 6；离线 `--no-sync`、补同步 `--sync-only`），不直接改 collection。自更新见 `references/update.md`。

## 5. 涉密缩写（仅用户明确要求时）

默认不改原文用词。用户明确要求脱敏时读 [涉密缩写规则](references/desensitization-abbreviations.md)：只改 `notes.flds`（牌组/标签/类型/模板/媒体不动，项目名与地名不改），按参考全表长词优先替换，背面/Extra 加折叠 `<details>` 页脚只列本卡出现的缩写，先备份、默认不同步。
