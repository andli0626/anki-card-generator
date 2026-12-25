---
name: anki-card-generator
description: 从文档、网页、微信读书、代码或技能工程制作 Anki 问答、填空、判断、选择、代码与看图卡。用于生成或续写牌组、核对原文、审查待处理卡、输出累计 APKG 和康奈尔或 Obsidian 笔记、预览手机卡面及检查重导重复。
---

# Anki 制卡

以当前 `SKILL.md` 所在目录为技能根，每个专题独立使用一个 `OUT`。原文、原卡与已交付包都要保留。优先交付有证据且已审核的卡，问题卡说明缺口，修好后重发累计完整包。默认只生成文件。

## 选择输入

| 场景 | 按需读取 | 进入主流程前的工作 |
|---|---|---|
| 文档、网页、公众号 | [文档轨道](references/track-documents.md)、[文章解读](references/article-interpretation.md) | 获取正文和图片，区分原话、转述和个人判断 |
| 微信读书或书籍 | [书籍轨道](references/track-weread.md)、[书籍解读](references/weread-interpretation.md) | 先用导出文件，按需要做页码校准、章节地图、介绍和插图 |
| AI 专题总结图（必做）+ 按需补主题配图 | [专题总结图与按需配图](references/topic-illustrations.md) | 每次生成 Anki 笔记至少 1 条笔记带 AI 专题总结图；其余配图按需，原文图优先 |
| 代码或技能工程 | [项目轨道](references/track-projects.md)、[代码](references/code-interpretation.md)、[技能](references/skill-interpretation.md) | 先扫描源码并记录模块、路径、行号。排除输出目录和第三方库 |
| 续写与维护 | [交付和迁移](references/delivery.md)、[仓库规范](references/repo-mode.md) | 先核对旧包、牌组全名、ID 和身份台账 |
| 历史五字段代码精讲 | [旧格式](references/track-legacy.md)、[维护](references/track-maintenance.md) | 只在原有五字段工程使用 build_codewalk 和 validate_codewalk，独立维护 |

分轨说明用于取材和专项校验。两字段卡的出包、补交、审核始终按下列步骤。不要将示例中的个人路径或示例 ID 用作新专题默认值。

## 1. 核对环境并规划

从技能根执行。离线工作时只检查依赖。若缺少依赖，说明受影响的步骤，不擅自安装。新建专题先按 [ID 分配](references/repo-mode.md) 核对可用号段。已有专题直接读取本专题台账，沿用原模型、牌组和字段。

```bash
python3 scripts/ensure_genanki.py --check
python3 scripts/delivery.py plan --in "$SOURCE" --out "$OUT" --deck "$DECK"
```

检查 `ingest/manifest.json` 的失败、跳过和重复文件。对照 `plan/chapters.md`、`source-inventory.json` 和 `split-index.json` 检查章节完整性。多页教程可加 `--by-page`。按批次预算安排制卡，零预算块也记录处置理由。

## 2. 拆点和写卡

读 [笔记写法](references/note-methods.md) 与各批 `plan/part-XX.md`。先在 `plan/points.json` 记每个知识点的稳定 `point_id`、来源块和考点，跳过项填写 `skip_reason`。再写 `plan/atoms/part-XX.json`，格式为 `{"atoms":[...]}`。一条原子对应一个独立可考的知识点。补交或改写复用原 point_id，避免按临时序号认卡。

- 问答卡只问一个问题，背面列 2–4 条能核对的判据。数字、单位、命令、版本和限制条件均回查来源。多个依据用 `chunks` 列出，保留主 `chunk_id`。
- 填空从原句挖一个 `{{c1::答案}}`，可带提示。题面不露答案，Extra 解释原因。判断题给结论和理由，错误命题写出正确表述。单选题 A–D 各一项并分行，背面写唯一答案和干扰项错因。
- 代码卡附真实片段、`code_ref` 和逐行注释，只有已核对结果时才填 `code_result`。看图题使用本地图片和图注。`summary` 只填有原文依据的结论。保留分类、来源和解读分层。
- **AI 专题总结图（每次必做）**：每次生成 Anki 笔记至少要有 **1 条笔记带一张由 AI 绘制的专题总结图**，让学习者一眼看懂整个专题是什么。它汇总全部卡片（专题名、板块/分类、概念、标题短句，不读 `back`/`extra` 答案），挂在一条已有笔记上，不新建总览卡；写回 `image_origin=ai`、`image_scope=topic`、图注以「专题图：」开头（缺专题图报 `topic_illustration_required`）。三条命令：
  1. `python3 scripts/card_illustration.py topic --cards "$OUT/gen/cards.json"`（或 `--atoms "$OUT"/plan/atoms/part-*.json`）生成 `figs/illustrations/topic-prompt.md` + `topic-spec.json`；默认选第一条尚无配图的笔记作载体，可用 `--point-id`/`--kid` 指定。
  2. 用 AI 绘图工具按 `topic-prompt.md` 生成专题总结图，保存到 `topic-spec.json` 里该任务的 `out` 路径。
  3. `python3 scripts/card_illustration.py attach --cards "$OUT/gen/cards.json" --spec "$OUT/figs/illustrations/topic-spec.json"` 写回 4 个字段。
- **按需主题配图（其余按需，不强制每卡有图）**：只给结构、流程、对比、空间关系、原文有解释力的图等真正需要图解的卡配图；简单定义、单条命令/数值卡可不配。优先挂原文图（`book`/`web`/`code`）；需要补单卡主题图的卡用 `card_illustration.py spec --point-id` → 文生图 → `attach`（`ai`，图注「主题图：」开头），自绘/离线兜底用 `render --point-id`（`self`，图注「自绘：」开头，不计入专题必做项）或 `concept_diagram.py`，详见 [专题总结图与按需配图](references/topic-illustrations.md)。正面图不得剧透背面答案。
- 新专题优先抽看三张不同题型。默认 paper（纸感双卡 paper-sheet：暖米底 + 题/答双白圆角卡，自带章节标签与答案分隔线；自包含，不追加 `_align.css`），另有 classic、cornell、code、dark。选择主题不会改变 GUID。题型配比服从材料，禁止为凑数造题。

## 3. 审核与累计交付

```bash
python3 scripts/delivery.py prepare --out "$OUT" --deck "$DECK" --deck-id "$DECK_ID" --model-id "$QA_ID" --cloze-model-id "$CLOZE_ID"
```

逐条阅读 `review/tasks.json` 的原文、候选、警告和历史卡。核对答案、范围、单位、反例、图文对应、选项唯一性及近似题差异。改写时须确认考点未变。由 Agent 实际完成语义复核，按 [审核格式](references/delivery.md) 写 `review/decisions.json`。不得批量填 pass。冲突或依据不全的条目写明缺口。

```bash
python3 scripts/delivery.py publish --out "$OUT" --deck "$DECK" --deck-id "$DECK_ID" --model-id "$QA_ID" --cloze-model-id "$CLOZE_ID"
```

两次命令用相同的参数。文章加 `--profile article --claims ... --quote-source ...`，书籍加 `--profile book`，源码加 `--code-root ... --code-map ...`。按章节拆套时加 `--subdeck chapter`。默认要求至少 1 条笔记带 AI 专题总结图（缺专题图报 `topic_illustration_required`），其余配图按需并按 `--profile` 给比例告警；只有专题明确要求每张卡都有图时才加 `--require-all-images`，旧专题兼容可加 `--allow-no-topic-image`（`--allow-no-self-image` 为同义别名）。只有 `published=true` 才表示新包已写入。旧包迁移先读 [迁移说明](references/delivery.md)。不要对台账目录直接执行 merge、append 或手改 gen。

## 4. 验收与交付

- 对照 `plan/knowledge-points.json` 检查漏点、未覆盖块和跳过项。检查 `review/quality.json`、`review/待处理.md` 和 `delivery/changes.json`。整体结构错误时停止替换，保留上次合格成果。
- 对本批卡运行 `python3 scripts/mobile_check.py --cards "$OUT/gen/cards.json"`。手机模拟与真实客户端验证分开记录。首次使用新样式或改模板时跑 [样式矩阵](references/delivery.md)。
- 交付 `delivery/cards.apkg`、TSV、可搜索翻面的 HTML、Markdown 总表、康奈尔和 Obsidian 笔记。列明新增、更新、保留、待处理及各项缺口。只用 APKG 重导。没有合格新增时明确说明旧包未变。
- 仅在用户明确要求且工作区允许时操作客户端。`anki_import.py --dry-run` 不导入，`--check-only` 只复核；导入校验全部通过后默认自动同步到 AnkiWeb/同步服务（AnkiConnect `sync`，含媒体），并只读核对未同步笔记（`usn=-1`）归零，失败退出码 6；离线导入可加 `--no-sync`，已导入未同步的存量用 `--sync-only [--deck "牌组"]` 补同步（`--dry-run` 只读查看）。不要直接编辑 collection。用户询问技能更新时参阅 [更新说明](references/update.md)，运行副本差异用 `delivery.py doctor` 只读检查。
