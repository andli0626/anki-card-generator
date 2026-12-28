---
name: anki-card-generator
description: 从文档、网页、微信读书、代码或技能工程制作 Anki 问答、填空、判断、选择、代码与看图卡。用于生成或续写牌组、核对原文、审查待处理卡、输出累计 APKG 和康奈尔或 Obsidian 笔记、预览手机卡面及检查重导重复。
agent_created: true
---

<!-- STYLE-SYNC:START -->
> 样式同步状态（`scripts/sync_from_ankihub.py` 自动维护，请勿手改）：v1.23.1 · `paper-sheet-v2`（paper-sheet · 全端阅读优化 v2，v2.1.0）＋21 项微调覆盖层 · 25,676 字符 / 26,707 字节 / 596 行 · md5 `2312f90e…`、sha1[:8] `f71238ec`（PAPER_SHA）· AnkiHub 微调更新于 2026-12-28 11:31:40
<!-- STYLE-SYNC:END -->

# Anki 制卡

以当前 `SKILL.md` 所在目录为技能根，每个专题独立使用一个 `OUT`。原文、原卡与已交付包都要保留。优先交付有证据且已审核的卡，问题卡说明缺口，修好后重发累计完整包。默认只生成文件。

**省 Token 原则**：每个场景只读一个主参考；大参考文件先用 Grep `^#` 定位小节行号、按段 Read，不整读。命令参数以 `--help` 或脚本末尾 `argparse` 段为准，不为查参数通读千行源码。出包/审核默认只读自动生成的简报与审核包，不并列打开多份大 JSON。

## 选择输入（只读命中的主参考）

| 场景 | 主参考（未说明则不读其它分轨文档） | 说明 |
|---|---|---|
| 本地文档/文件夹纯拆点 | 直接走下述主流程 | 只有抓取网页/公众号链接才读 `track-documents.md` 的 A0 节，长图 OCR 读 A0.5 节（Grep `^### A0` 定位行号） |
| 文章/公众号「解读」 | [文章解读](references/article-interpretation.md) | 仅解读而非纯拆点时读；`plan`/`prepare`/`publish` 全程带 `--profile article` |
| 微信读书或书籍 | 已导出正文直接主流程；需选入口/截图/OCR/页码/书籍介绍才读 `track-weread.md` 对应小节（C0/C0.5/C0.6/C1–C3） | 需要全书/章节解读稿时再按需读 `weread-interpretation.md` 对应小节 |
| 代码工程 | [代码解读](references/code-interpretation.md) | 文件较大，先 Grep `^## D` 定位，只读当前 D0–D4 所需小节；不再叠读 `track-projects.md` |
| 技能工程 | [技能解读](references/skill-interpretation.md) | 扫描排除输出目录与第三方库，记录路径与行号 |
| 续写、累计交付、迁移、样式验收 | [交付说明](references/delivery.md) | 普通续写不读 `repo-mode.md`；新专题 ID 直接跑 `id_alloc.py` |
| 历史五字段代码精讲 | [旧格式](references/track-legacy.md) + `references/repo-mode.md` | 仅限原有五字段工程，独立维护 |
| 涉密词缩写 / 笔记脱敏 | [涉密缩写规则](references/desensitization-abbreviations.md) | 仅用户明确要求脱敏时读；只改 `notes.flds`，项目与地名不改，非涉密内容不调整 |

专题配图标准命令已内嵌在第 2 步，无需先读配图参考；仅排查配图校验或定制细节时查 [专题配图](references/topic-illustrations.md) 对应小节。不要把示例中的个人路径或示例 ID 用作新专题默认值。

## 1. 核对环境并规划

离线工作只检查依赖，缺依赖说明影响，不擅自安装。新专题用 `id_alloc.py`（只读）核对可用父 `deck_id`（模型 ID 全库共用 `1800000000200` / `1800000000202`）；已有专题沿用台账原 ID 与牌组全名。

```bash
python3 scripts/ensure_genanki.py --check
python3 scripts/id_alloc.py --root "<存放各专题的上级目录>"
python3 scripts/delivery.py plan --in "$SOURCE" --out "$OUT" --deck "$DECK"
```

`plan` 一次生成精简计划包，默认只需读 `plan/brief.md`：
- `plan/brief.md`：失败/跳过/重复来源、章节与子牌组建议、本次有效批次清单及预算。未列入简报的旧 `part-XX.md` 不属于本次计划；处置完失败/跳过文件再继续。
- `plan/writing-rules.md`：本专题共享写卡规则与最小 JSON schema（按 `--profile` 生成）。
- `plan/part-XX.md`：紧凑原文批次（含按需的精简图片清单），完整图片清单仍在同名 `.json`，**正常写卡不读 `part-XX.json`、`chunks.json`、`manifest.json`、`source-inventory.json` 或 `split-index.json`**。多页教程可在 `plan` 加 `--by-page`；文章解读在 `plan` 就加 `--profile article`。
- 旧外部自包含流程需要每个 part 内嵌完整规则/锚点/60 图清单时，用 `plan_cards.py split --inline-rules`（该参数不影响写卡规则本身）。

## 2. 拆点和写卡（只读规则一次 + 当批 part）

只读一次 `plan/writing-rules.md` 和各有效批次 `plan/part-XX.md`（不再默认整读 `note-methods.md`；只有需要七类问法/康奈尔映射等扩展写法时才按标题查其小节）。先在 `plan/points.json` 记预期考点（`point_id`/`chunk_id`/`goal`，跳过项写 `skip_reason`），再写 `plan/atoms/part-XX.json`（`{"atoms":[...]}`），补交或改写复用原 `point_id`。

- 问答一卡一问、背面 2–4 条判据，数字/单位/命令回查原文；填空只挖 1 个 `{{c1::答案}}` 不重复抄原文；判断/选择给结论与错因；代码卡带真实片段、`code_ref` 与 `code_notes`。多来源加 `chunks` 数组并保留主 `chunk_id`。
- **专题总结图（每次新专题必做，`prepare` 前完成；默认本机离线模型可用就直出 ai_local（0 公网积分）、不可用降级本地非 AI 绘制）**：必须 1 条笔记带 `image_scope=topic` + `image_origin=ai_local`（本机离线模型，默认）/ `self`（本机不可用时降级本地绘制）/ `ai`（公网 AI 专题总结图，每专题最多 1 张）+ 图注「专题图：」开头（自绘还须含「（自绘）」；AI 类不能含「自绘」），挂在已有笔记上，不新建总览卡（缺图 `prepare` 报 `topic_illustration_required`）。**硬门禁：本机离线模型 probe 可用时，专题总结图必须是 `ai_local`；若仍是 `self`/`ai`，`check_cards.py`/`prepare` 直接报 `topic_illustration_local_required` 阻断，必须用下面的 `card_illustration.py topic ... --force` 重画。禁止用自写 HTML/Chrome/Pillow 脚本代替专题图出图。** 仅用户明确要求非 AI 绘制时才可加 `--allow-local-ai-fallback`（或 `illustration.ai_policy=off`）：
  1. `python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json` 一条命令直接出图并写回：先只读探测本机离线模型，可用就直出 `ai_local`（默认 `--style auto` 按内容动态匹配版式；无匹配时自动设计专题专属风格，约 3 分钟，留下 PNG、`topic-spec.json` 与 `style_selection` 留痕）；不可用才降级 draw.io 纸感总览图（失败自动降级 Pillow，同时留下 `.drawio` 可编辑源文件）。输出 `status=rendered` 即完成；若载体卡已有旧的非 AI 自绘专题图（`image_origin=self`）且本机模型可用，默认自动重画升级为 `ai_local`（`upgrade_from=self`、`status=rendered`），不会停在旧自绘图；已有 `ai`/`ai_local` 专题图默认 `status=keep`（换卡或 `--force` 才重画）。页面截图仍必须用 `page_replica.py`/`page_shots.py`，不得用 AI 专题图替代页面外观证据。**不要先手写 HTML/自绘脚本把 `image_origin=self` 塞进 atoms 再跳过本命令——本机可用时这会被 `topic_illustration_local_required` 拦截。**
  2. 想手工定板块：写 `{"title":"…","sections":[{"label":"…","items":["…"]}]}` 加 `--outline` 重跑；图内文字只用概念/分类词，撞上背面答案片段会被 `illustration_spoiler_risk` 拒绝（自动过滤仍残留才报）。
  3. **AI 绘图（本机离线模型优先，0 公网积分）**：不传 `--provider`（auto）或显式 `--provider ai` 都默认 `--ai-backend auto`——**本机离线模型（ComfyUI · Qwen-Image-2.1 Turbo）可用就直接调本机**直接出图并写回 `image_origin=ai_local`、`image_scope=topic`、图注「专题图：…」（默认 `--style auto`：按专题内容匹配 `references/illustration-styles/cankao` 的 steps/swimlane/layers/pitfalls/relations/topology/checklist/dark 版式；都不匹配时自动设计专题专属 `custom-xxxxxxxx` 风格并落 `style_custom.json`；`--style cankao|paper|cankao:pitfalls` 可显式锁定，`--style-file <json>` 用自定义风格文件；`--seed N` 固定随机种子，`--timeout` 超时跳过退出码 2），不消耗公网 AI 积分（`ai_quota=0/1`）；`manifest.json` 记录 `provider=local-ai`、`generator=qwen-image-2.1-turbo`、`style`、`seed`、`elapsed_s`。**默认 `auto` 本机不可用时降级 draw.io/Pillow 非 AI；只有显式 `--provider ai` 才在不可用时退回公网旧三步，显式 `--ai-backend online`（可单用）才表示用户明确要求公网 AI**：按 `topic-spec.json` 的 `items[0].prompt` 用公网文生图工具出图存到 `items[0].out`，再 `attach --spec "$OUT/figs/illustrations/topic-spec.json"`（写回 `image_origin=ai`，每专题配额 1 张）；本机不可用退回时输出 `fallback=local_unavailable`、`ai_backend=online_pending`。`--ai-backend local` 只走本机，不可用直接退出 1（stderr JSON `local_ai_unavailable`）；本机自检 `python3 scripts/local_image_backend.py doctor`（只读）。已有 `ai`/`ai_local` 专题总结图未 `--force` 时返回 `status=keep`，不重复出图/不重复扣积分；已有 `self` 旧自绘专题图且本机模型可用时默认自动升级重画为 `ai_local`（不需要 `--force`）；本机不可用时才 `keep` 旧自绘图。
  - 累计交付历史账本已有专题图（`self` / `ai` / `ai_local`）会自动沿用，`prepare` 不重报缺图；旧式独立 `merge` 已产出 `gen/cards.json` 时改用 `--cards "$OUT/gen/cards.json"`。旧专题若历史上有多张单卡公网 AI 图，续写时显式加 `--allow-legacy-ai`（或 `delivery.py` 同名参数）把 AI 规则降为告警。
- **其余配图按需（0 积分本地/原文图；公网 AI 禁止单卡，本机离线模型可用时可给单卡出图）**：原文图（`book`/`web`/`code`）直接在 atoms 写 `image`/`image_caption`/`image_origin`；结构/流程/层级/时序/架构图用 `card_illustration.py diagram --point-id <id> --type workflow|sequence|tree|architecture|lifecycle --spec <紧凑JSON>`（archify 渲染，写回 `image_origin=self`，图注「自绘：」）；纸感主题图用 `render --point-id <id> --provider drawio`（失败/缺工具降级 Pillow）；本机离线模型可用时单卡也可用 `render --point-id <id> --provider ai-local [--style auto|cankao|paper|cankao:pitfalls] [--style-file <json>] [--seed N] [--timeout N]`（约 3 分钟/张，写回 `image_origin=ai_local`、图注「AI图：…」，0 公网积分；本机不可用直接退出 1 不降级，超时退出码 2 且卡片不变）。`spec` 子命令与 `attach --origin ai` 写回单卡（公网）已停用/被拒绝；`attach --origin ai_local` 允许写回单卡。`check_cards.py` 对非专题公网 AI 图报 `ai_image_non_topic`、超配额报 `ai_image_over_budget`、`ai_policy=off` 同时禁 `ai` 与 `ai_local`（`ai_image_disabled`）；输出新增 `local_ai_images: {total, topic, card}`（不计公网配额）。正面不剧透答案，一图最多挂 3 张不同问法的卡；只有用户明确要求每卡有图才加 `--require-all-images`。
- **前端页面图（代码解读讲具体页面时必做，不能只给结构图）**：先侦察页面 → 填 `plan/pages.json` → 能真实运行用 `page_shots.py` 实拍（`image_origin=page_live`，图注必须以「页面实拍：」开头）；缺私服依赖/后端/设备宿主跑不起来时，用 `page_replica.py` 按源码证据做**静态复刻**（`image_origin=page_mock`，图注必须以「页面复刻（静态）：」开头，图注和正文都不得写成「实拍/真机截图/运行截图」，图顶部自带「页面静态复刻（非真机）· 依据源码绘制」标识条）：
  1. `python3 scripts/page_replica.py plan --root "<工程根>" --out "$OUT/plan/pages.json"`（多端候选：Web/H5 Vue·React、小程序 WXML、Android layout+Activity、iOS XIB/Storyboard+VC、SwiftUI；每端预选 1 页，其余 `selected=false` 写原因）。
  2. 按源码补齐选中页的 `sources`（文件+行号）、声明式 `blocks`、`sample_texts`、`caption`、`cards`；每端至少一页，有状态差异的页补一张状态图（如有数据 / 空态）。
  3. `python3 scripts/page_replica.py render --plan "$OUT/plan/pages.json" --out "$OUT/gen/figs/pages" --attach "$OUT/gen/cards.json" --image-prefix figs/pages/`；先打开 `_contact-sheet.jpg` 再逐张核对，画面文案必须能在源码行区间里找到，空白/文案对不上/截图失败都是硬错误，不产图不写回卡片。
  4. `check_cards.py` 存在 `plan/pages.json` 时自动校验选中页覆盖、图片哈希、来源一致与来源防混（静态复刻标成实拍必拦）；代码解读交付（带 `--code-root/--code-map`）缺 `plan/pages.json` 会被 `delivery.py` 拒绝，确实无前端页面就写空清单加 `reason`；旧专题放宽用 `--allow-missing-page-shots`。详见 [代码解读 D2.2](references/code-interpretation.md)。
- 默认样式 paper（paper-sheet 全端阅读优化 v2 + AnkiHub 微调覆盖层：暖纸底＋题答双卡，自包含；PC 宽屏与手机同款版式：题卡暖黄底＋左侧金棕识别条、答卡白底＋「答案」胶囊，题干宋体加粗 19px／1.25、答案 17px／1.54、代码块 13px／1.4 并保留横滑；题干内原始换行逐行显示、选项一行一条；卡片零圆角、题答卡零间距、卡内边距上下 6 / 左右 12、页面留白 0，文字块上下间距 0.6×；分类/生成时间/来源等辅助信息为 10px 浅灰斜体小字，不抢题与答案。字体用本机字体回退，不下载字体；另有 classic/cornell/code/dark。样式不影响 GUID，升级技能不会自动改 Anki 现有笔记。写完全部批次可抽看三张不同题型。
- **样式总览**：需要直观确认技能当前支持哪些样式、哪套是默认、示例效果如何、是否已与 AnkiHub 默认样式同步到位：运行 `python3 scripts/style_gallery.py --open`（生成 `docs/样式总览.html`，只读不改样式）。

## 3. 审核与累计交付

```bash
python3 scripts/delivery.py prepare --out "$OUT" --deck "$DECK" --deck-id "$DECK_ID" --model-id "$QA_ID" --cloze-model-id "$CLOZE_ID"
```

常规复核只读 `review/review-packet.json`（共享原文只在顶层 `evidence` 存一份，任务用 `evidence_ids` 引用，含精简 `candidate`/`previous`/`warnings` 和 16 位 `fingerprint`；`review/tasks.json` 供脚本兼容，不需与审核包重复读）。核对答案、范围、单位、反例、图文对应与选项唯一性，由 Agent 实际语义复核后写 `review/decisions.json`，禁止统一理由批量 pass。`fingerprint` 填审核包的 16 位短指纹（或原完整指纹）即可：

```json
[{"point_id":"cache-period","fingerprint":"3f9a1c2e8b4d6071","decision":"pass","reason":"原文明确写入后30秒，挖空含单位。"}]
```

```bash
python3 scripts/delivery.py publish --out "$OUT" --deck "$DECK" --deck-id "$DECK_ID" --model-id "$QA_ID" --cloze-model-id "$CLOZE_ID"
```

`prepare` 与 `publish` 使用完全相同的参数。文章解读全程加 `--profile article --claims ... --quote-source ...`（`plan` 阶段同样带 `--profile article`），书籍加 `--profile book`，源码加 `--code-root ... --code-map ...`；用户确认拆子牌组后两次都加 `--subdeck chapter`。只有 `published=true` 才表示新包已写入。旧包迁移或五字段排错再读 [delivery.md](references/delivery.md) 对应小节；不要对台账目录直接 merge、append 或手改 `gen/`。

## 4. 验收与交付

- 默认只读 `review/brief.md`：已汇总待处理明细（point_id + 原因）、problems/warnings 按 code 计数、变更数量与覆盖率/未覆盖块。只有定点排查具体错误码时才查 `quality.json` / `pending.json` 对应条目，或查 `delivery/changes.json`；不并列全读这 5 份文件。
- 对本批卡运行 `python3 scripts/mobile_check.py --cards "$OUT/gen/cards.json"`（模拟检查与真机验证分开记录；首次改样式/模板才按 delivery.md 跑样式矩阵）。
- 交付 `delivery/cards.apkg`、TSV、HTML 预览、Markdown 总表、康奈尔/Obsidian 笔记，列明新增、更新、保留、待处理与缺口；重导只用 APKG。
- 仅在用户明确要求时操作 Anki 客户端。`anki_import.py` 默认导入校验后自动同步 AnkiWeb 并核对 `usn=-1` 归零，同步失败退出码 6；离线加 `--no-sync`，存量补同步 `--sync-only`。不直接编辑 collection。用户问更新或运行副本差异时，再查 `references/update.md` 与 `delivery.py doctor`。

## 5. 涉密缩写（仅用户明确要求时）

默认制卡不改写原文用词。只有用户明确要求对现有笔记做“涉密缩写 / 脱敏 / 敏感关键词替换”时，才按 [涉密缩写规则](references/desensitization-abbreviations.md) 执行：

- 只改 `notes.flds`；牌组名、标签、笔记类型、模板、媒体均不动；项目名与地名不改；非涉密内容不调整。
- 公安条线：公安→GA、公安派出所→GA-PCS、警察→JC、民警→MJ、警务→JW、交警→JJ；密级：涉密→SM、保密→BM、密级→MJL、内部资料→NBZL。
- 军队条线：军队→JD、军人→JR、军事→JS、部队→BD、军工→JG、国防→GF、战区→ZQ；冲突词用全拼区分（军委→JWEI、军情→JQING、军官→JGUAN、军衔→JXIAN）。
- 长词优先替换；`军产`、`军粮`、`海军/陆军/空军`、`文职人员`、`装备/武器/导弹/舰艇/航母/战机` 等不自动替换，逐条人工判定。
- 页脚只加在被改笔记的背面/Extra 底部，用折叠 `<details>` 只列本卡实际出现的缩写与全拼音；写入前备份，默认不同步 AnkiWeb。

