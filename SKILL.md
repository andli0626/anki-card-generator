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
| 代码工程 | [代码解读](references/code-interpretation.md) · [页面解剖](references/page-analysis.md) · [代码截图](references/code-shots.md) · [提示词库](references/code-prompts.md) · [质量清单](references/code-reading-checklist.md) · [语法卡](references/code-syntax-cards.md) | 文件较大，先 Grep `^## D` 定位，只读当前 D0–D4 所需小节；不再叠读 `track-projects.md`；解读内容默认覆盖**功能（含前端页面截图）/架构（架构图）/代码（代码卡/代码截图/详细解读）/语法（编码基础）/库表/接口/逻辑**七维，某维不适用必须写依据；前端页面除截图外加静态解剖（组件/数据/交互/生命周期/缺口，`page_analysis.py` + `page-analysis.json`）；代码呈现按需选文字代码块/代码截图/结构图 |
| 技能工程 | [技能解读](references/skill-interpretation.md) | 扫描排除输出目录与第三方库，记录路径与行号 |
| 续写、累计交付、迁移、样式验收 | [交付说明](references/delivery.md) | 普通续写不读 `repo-mode.md`；新专题 ID 直接跑 `id_alloc.py` |
| 历史五字段代码精讲 | [旧格式](references/track-legacy.md) + `references/repo-mode.md` | 仅限原有五字段工程，独立维护 |
| 涉密词缩写 / 笔记脱敏 | [涉密缩写规则](references/desensitization-abbreviations.md) | 仅用户明确要求脱敏时读；只改 `notes.flds`，项目与地名不改，非涉密内容不调整 |

专题配图标准命令已内嵌在第 2 步，无需先读配图参考；仅排查配图校验或定制细节时查 [专题配图](references/topic-illustrations.md) 对应小节。不要把示例中的个人路径或示例 ID 用作新专题默认值。

**代码工程解读最短链路（三命令）**：`code_scan.py --root <repo> --out "$OUT/gen"`（默认带工程画像：类型/子应用边界/路由/开关/凭据位置/语法候选）→ `code_pack.py --root <repo> --out "$OUT/plan/context-pack" --theme <主题>`（脱敏 Context Pack）→ `code_audit.py --out "$OUT" --code-root <repo> [--strict]`（七维覆盖 + 反幻觉 + 分类型验收；`delivery.py prepare/publish --code-root` 也会自动调用，可 `--no-code-audit` 关闭）。解读前先读 [质量清单](references/code-reading-checklist.md)，七维产出、语法卡与提示词分别见 [语法卡](references/code-syntax-cards.md) 与 [提示词库](references/code-prompts.md)。

## 0. 先定笔记分类（用户没说明时必须二选一）

- **用户明确说了分类**（如「归到 05-全栈与后端」「分类写 XX」）→ 直接采用，不改写。
- **用户未说明分类** → 禁止静默套用历史/默认分类，也禁止留空或写「未分类」；必须二选一：
  1. **自己定**：对照 [仓库模式](references/repo-mode.md) 的 `10-牌组` 八个一级分类，按内容选最贴切的一级牌组归属；开工前先向用户一句话说明「本次一级归属分类：<分类>（按内容自定，可改）」；
  2. **让用户定**：内容跨类、拿不准或有多个同等候选时，先给 2–3 个候选问用户笔记所属分类，得到答复再开工。
- 第 0 步定的是**一级牌组归属**（`10-牌组` 一级分类/归属口径），保持一致的是三处：① 仓库落点 `10-牌组/<一级分类>/<牌组>/`；② Anki 牌组归属（`--deck` 父牌组及归属）；③ 台账 `deck_category`（可选记录，不传也可）。**它与卡面知识主题分类 `category` 是两回事**：`category` 写知识点细主题（如「构建」「状态管理」「缓存」），不要求等于一级牌组归属（除非用户明确要求两者相同）。

## 1. 核对环境并规划

离线工作只检查依赖，缺依赖说明影响，不擅自安装。新专题的 `$OUT` 落点与 `$DECK` 归属先按第 0 步已确认的分类确定；新专题用 `id_alloc.py`（只读，含本地台账与 AnkiConnect 占用核对）核对可用父 `deck_id`；merge / delivery 未传 `--deck-id` 时会先复用台账、再按 `id_policy.py` 自动避让分配（模型 ID 默认全库共用 `1800000000200` / `1800000000202`）。已有专题一律沿用台账原 ID 与牌组全名。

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
- 分类口径：每条 atom 的 `category` 必须填**知识主题分类**（细粒度主题标签，如「构建」「状态管理」「缓存」），反映该卡知识点主题，**不与一级牌组归属混同或强求一致**；用户明确给了知识分类口径按用户，未给时按卡片内容填具体主题，`--category` 只作默认知识主题兜底；不得留空或写「未分类」。
- **专题总结图（每次新专题必做，`prepare` 前完成；默认排字合成 `poster`：由 HTML/CSS/SVG + 无头 Chrome 精确排字，0 积分、约 1 秒；本机没 Chrome 才降级本机离线模型 `ai_local`，再不可用降级 draw.io/Pillow 自绘）**：必须 1 条笔记带 `image_scope=topic` + `image_origin=poster`（排字合成，默认）/ `ai_local`（无 Chrome 时本机离线模型）/ `self`（都不可用时本地绘制）/ `ai`（公网 AI 专题总结图，每专题最多 1 张）+ 图注「专题图：」开头（`self` 自绘还须含「（自绘）」；`poster`/`ai`/`ai_local` 不能含「自绘」），挂在已有笔记上，不新建总览卡（缺图 `prepare` 报 `topic_illustration_required`）。**硬门禁：本机离线模型 probe 可用时，专题总结图可为 `poster` 或 `ai_local`；若仍是 `self`/`ai`，`check_cards.py`/`prepare` 直接报 `topic_illustration_local_required` 阻断，必须用下面的 `card_illustration.py topic ... --force` 重画。禁止自写 HTML/Pillow 脚本把 `self` 塞进 atoms 绕过本命令。** 仅用户明确要求非 AI 绘制时才可加 `--allow-local-ai-fallback`（或 `illustration.ai_policy=off`）：
  1. `python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json [--outline <json>] [--theme light|dark] [--bg css|ai] [--style auto|gov|tech|humanities|safety|minimal|cankao|paper]` 一条命令直接出图并写回。默认 `auto`：**本机有 Chrome → 排字合成 `poster`**（聚合成总览：标题 + 3–6 个板块 + 每块 1–2 个短关键词 → **与 AI 路线同一套 `resolve_style` 按主题动态选风格包**：`gov` 政务红金 `gov-paper` / `tech` 科技冷蓝 `tech-grid` / `humanities` 人文纸墨 `humanities-ink` / `safety` 安全警示深色 `safety-hex` / `minimal` 极简黑白 `minimal-mono` / `cankao` 马卡龙 `ga-chengdu` / `paper` 纸感 `paper-classic`，无匹配自动设计 `custom-*`；皮肤取风格包 `poster` 契约，版式按变体 `layout` 或结构信号选 row/grid/steps/layers/columns/checklist/alert/hub；1200×900、HTML/CSS/SVG 排字 + 无头 Chrome 2x 截图，超长自动缩字并检测溢出，实测约 1–2 秒；写回 `image_origin=poster`、图注「专题图：…——一图看懂本专题的板块与核心概念」，`manifest.json` 记 `provider=topic-poster`/`template`/`style`/`style_variant`/`style_source`/`style_selection`/`layout`/`theme`/`background`/`render_s`/`source`，`topic-spec.json` 记 `style*` 与 `poster` 块）；`--style gov|tech|...` 可显式锁定风格包，`--theme light|dark` 覆盖风格包深浅（不传跟随风格包，如 `safety` 默认深色）；`--bg ai` 先让本机模型只画一张**无文字底图**（prompt 取命中风格的 `bg_prompt`）再叠字（`ai_policy=off` 自动回退纯 CSS 并写 warnings，失败也回退）。**本机无 Chrome** 才降级：本机离线模型可用 → `ai_local`（原纯模型 auto 路线）；也不可用 → draw.io 纸感总览图（失败降级 Pillow，写回 `self`）。输出 `status=rendered` 即完成；已有旧 `self` 自绘专题图在可出 `poster` 或本机模型可用时默认自动升级（`upgrade_from=self`）；已有 `poster`/`ai`/`ai_local` 专题图默认 `status=keep`（换卡或 `--force` 才重画）。页面截图仍必须用 `page_replica.py`/`page_shots.py`，不得用专题图替代页面外观证据。
  2. 想手工定板块：写 `{"title":"…","sections":[{"label":"…","items":["…"]}]}` 加 `--outline` 重跑（排字合成与纯模型都生效）；图内文字只用概念/分类词，撞上背面答案片段（≥4 字）会被自动过滤，残留会以 `illustration_spoiler_risk` 拒绝。显式 `--provider poster` 严格要求本机 Chrome（不可用 stderr JSON `poster_unavailable` 退出 1）；显式 `--provider drawio|pillow` 强制本地非 AI；`ANKI_TOPIC_POSTER_DISABLE=1` 临时关闭排字合成（测试/回退旧路线用）。
  3. **纯模型 AI 路线（显式 `--provider ai`，保留原行为）**：`--provider ai` 默认 `--ai-backend auto`——本机离线模型（ComfyUI · Qwen-Image-2.1 Turbo）可用就直接调本机出图并写回 `image_origin=ai_local`、`image_scope=topic`、图注「专题图：…」（默认 `--style auto`：按专题内容加权匹配内置风格包（`gov`/`tech`/`humanities`/`safety`/`minimal`）与 `references/illustration-styles/cankao` 的 steps/swimlane/layers/pitfalls/relations/topology/checklist/dark 版式；都不匹配时自动设计专题专属 `custom-xxxxxxxx` 风格并落 `style_custom.json`；`--style gov|tech|humanities|safety|minimal|cankao|paper|cankao:pitfalls` 可显式锁定，`--style-file <json>` 自定义；`--seed N` 固定随机种子，`--timeout` 超时跳过退出码 2），0 公网积分（`ai_quota=0/1`）；`manifest.json` 记 `provider=local-ai`、`generator=qwen-image-2.1-turbo`、`style`、`seed`、`elapsed_s`。**显式 `--provider ai` 本机不可用时退回公网三步；显式 `--ai-backend online`（可单用）才表示用户明确要求公网 AI**：按 `topic-spec.json` 的 `items[0].prompt` 用公网文生图工具出图存到 `items[0].out`，再 `attach --spec "$OUT/figs/illustrations/topic-spec.json"`（写回 `image_origin=ai`，每专题配额 1 张）；本机不可用退回时输出 `fallback=local_unavailable`、`ai_backend=online_pending`。`--ai-backend local` 只走本机，不可用直接退出 1（stderr JSON `local_ai_unavailable`）；本机自检 `python3 scripts/local_image_backend.py doctor`（只读）。纯模型能力边界：主标题稳定，卡片小字中文易乱码——带多处文字的专题总览图优先用默认排字合成 `poster`。
  - 累计交付历史账本已有专题图（`poster` / `self` / `ai` / `ai_local`）会自动沿用，`prepare` 不重报缺图；旧式独立 `merge` 已产出 `gen/cards.json` 时改用 `--cards "$OUT/gen/cards.json"`。旧专题若历史上有多张单卡公网 AI 图，续写时显式加 `--allow-legacy-ai`（或 `delivery.py` 同名参数）把 AI 规则降为告警。
- **其余配图按需（0 积分本地/原文图；公网 AI 禁止单卡，本机离线模型可用时可给单卡出图，但单卡纯模型已限字）**：原文图（`book`/`web`/`code`）直接在 atoms 写 `image`/`image_caption`/`image_origin`；结构/流程/层级/时序/架构图用 `card_illustration.py diagram --point-id <id> --type workflow|sequence|tree|architecture|lifecycle --spec <紧凑JSON>`（archify 渲染，写回 `image_origin=self`，图注「自绘：」）；纸感主题图用 `render --point-id <id> --provider drawio`（失败/缺工具降级 Pillow）；本机离线模型可用时单卡也可用 `render --point-id <id> --provider ai-local [--style auto|cankao|paper|cankao:pitfalls] [--style-file <json>] [--seed N] [--timeout N]`（约 3 分钟/张，写回 `image_origin=ai_local`、图注「AI图：…」，0 公网积分；本机不可用直接退出 1 不降级，超时退出码 2 且卡片不变）。**单卡纯模型限字（防中文小字乱码）**：提示词除主标题外只列 ≤3 个 ≤4 字短词卡片、不写小字说明/英文长句/编号圆圈；文字多的单卡仍优先 `diagram` / `render --provider drawio`（精确排字）或原文图。`check_cards.py` 输出新增 `typeset_images: {total, topic}`（排字合成 `poster` 张数，不计公网配额）。`spec` 子命令与 `attach --origin ai` 写回单卡（公网）已停用/被拒绝；`attach --origin ai_local` 允许写回单卡。`check_cards.py` 对非专题公网 AI 图报 `ai_image_non_topic`、超配额报 `ai_image_over_budget`、`ai_policy=off` 同时禁 `ai` 与 `ai_local`（`ai_image_disabled`）；输出新增 `local_ai_images: {total, topic, card}`（不计公网配额）。正面不剧透答案，一图最多挂 3 张不同问法的卡；只有用户明确要求每卡有图才加 `--require-all-images`。
- **前端页面图（解读前端代码工程时必含，硬门禁；不能只给结构图/流程图）**：只要解读的代码涉及前端页面（含全栈工程里的前端模块；Web/H5 Vue·React、纯 HTML 业务页、小程序 WXML、Android layout、iOS XIB/Storyboard/SwiftUI），笔记里就应**尽量包含**前端页面截图：有真机/运行截图用实拍，**无真机截图时用静态网页代码模拟界面，尽量与真机效果一致并截图保存进笔记**（不是只画结构图代替）。先侦察 → 填 `plan/pages.json` → 能真实运行就实拍、跑不起来就按现有源码做**静态网页模拟** → 看总览图逐张核对 → 再挂卡写页面卡：
  1. `python3 scripts/page_replica.py plan --root "<工程根>" --out "$OUT/plan/pages.json"`：多端候选（Web/H5 Vue·React、小程序 WXML、Android layout+Activity、iOS XIB/Storyboard+VC、SwiftUI，以及 `.html/.htm` 业务页：排除挂载壳、打包产物、docs/文档站、第三方目录）；默认按「每端最佳页保底 + 跨端/跨模块轮询补足」预选最多 `--max-select` 页（默认 20；显式 `--per-platform N` 恢复每端固定 N 页），其余 `selected=false` 写非空原因，核心链路页可继续改 `selected=true`；`code_scan.py` 输出 `frontend_pages{has_pages,candidate_count,by_platform}`。
  2. 按源码补齐选中页的 `sources`（文件+行号）、`sample_texts`、`caption`、`cards`，画面用下面两种写法之一（可混用）：
     - `blocks` 声明式（navbar/tabs/search/filters/cards/list/grid/form/buttons/profile/empty/tabbar/html 片段等）；
     - `source_html` 源码直出：直接指向页面源码文件（`.vue`、`.wxml`＋同名 `.wxss`、`.html`＋内联/`<link>` CSS、`.jsx`/`.tsx`），工具解析模板与样式并静态展开 `v-for`/`v-if`/`v-show`/`{{}}` 与 JSX `map`/三元/`&&`，再做离线净化（去掉 `@click`/`onclick`/`<script>`、外链与 `@import`），不用 `npm install`、不用手写 HTML。示例：`{"type":"source_html","file":"src/views/order/list.vue","lines":"1-120","data":{"loading":false,"rows":[{"id":1,"name":"示例订单A","active":true}]}}`——`data` 给模板变量，字符串值须同时写进 `sample_texts` 且能在源码行区间找到；保真增强：Element/Vant/Ant Design/uView 常见 UI 组件标签直接渲染成按钮/输入框/表格/弹窗/标签栏等真实结构，同目录 import 的 Vue 本地子组件自动展开（props/默认值/本地 data/插槽，子组件文件自动并入 `sources`），同文件 React 函数组件自动展开；`<style lang="scss">`/Less 内置子集编译（变量/嵌套/`&`/`@mixin`/`@media` 等），普通 CSS 统一加 `.src-page` 作用域隔离，本地 `url()` 图片/背景图内联为 `data:`。复杂表达式报错或弹窗/子组件未展开时：改用 `data` 预计算（弹窗开关如 `:visible` 对应变量设 `true`）或补 `blocks` 重渲；不支持的样式片段只记 `style_warnings` 不整页失败。
  3. 能真实运行用 `page_shots.py` 实拍（`image_origin=page_live`，图注必须以「页面实拍：」开头）；缺私服依赖/后端/设备宿主跑不起来时用 `page_replica.py render` 静态模拟（`image_origin=page_mock`，图注必须以「页面复刻（静态）：」开头，图注和正文都不得写成「实拍/真机截图/运行截图」，图顶部自带「页面静态复刻（非真机）· 依据源码绘制」标识条）：`python3 scripts/page_replica.py render --plan "$OUT/plan/pages.json" --out "$OUT/gen/figs/pages" --attach "$OUT/gen/cards.json" --image-prefix figs/pages/`；报告 `_report.json` 记录 `render_mode=source_html|blocks`、`source_parts`、`sample_texts_used` 与 `fidelity`（`ui_components_rendered`/`child_components_expanded`/`unresolved_components`/`style_warnings`/`local_bg_images_inlined`），有 `unresolved_components` 时先补数据/补块重渲再入卡。先打开 `_contact-sheet.jpg` 再逐张核对，画面文案必须能在源码行区间里找到，空白/文案对不上/截图失败都是硬错误，不产图不写回卡片。
  4. **门禁**：`check_cards.py` 存在 `plan/pages.json` 时自动校验选中页覆盖、图片哈希、来源一致与来源防混（静态模拟标成实拍必拦）；带代码根/`code-map` 且 `code-map` 有页面候选（`page_candidates` 非空）时——缺 `plan/pages.json` 报 `page_plan_missing`，清单存在但 `selected` 为空（即使写了 `reason`）报 `page_plan_empty_despite_frontend`；`delivery.py prepare/publish` 同样拒绝。候选 ≥10 页但选中 <5 页时 `code_audit.py` 记 `page_coverage_low` 告警（提示多覆盖主要页面）；确实没有前端页面的工程（`code-map` 无候选）写空清单加 `reason` 即可通过；旧专题/用户明确确认无页面才用 `--allow-missing-page-shots` 降为告警。详见 [代码解读 D2.2](references/code-interpretation.md)。
  5. **页面解剖（六视图，截图之外必补）**：`python3 scripts/page_analysis.py scan --pages "$OUT/plan/pages.json" --out "$OUT/plan/page-analysis.json"` 纯静态提取每页的组件树/数据/事件→handler→副作用/生命周期/路由/接口与契约缺口（带 `file:line` 与 `sha256` 证据，解析不了写 `unresolved`），`report` 生成 `解读笔记/页面解剖总览.md`。`plan/pages.json` 每页标 `analysis_depth`（默认 `overview`，重点页 `deep` + `analysis_required_aspects`）。解剖卡在 atom 写 `page` / `page_aspect`（`appearance|component|data|interaction|lifecycle|gap|contract`） / `page_analysis_ref`（`page-analysis.json#<page>`）；overview 页至少 1 张带页面字段的卡（外观卡回填 appearance），deep 页每个要求 aspect 至少 1 张。`check_cards`/`delivery` 校验 `page_analysis_missing/stale/uncovered/page_aspect_invalid`，**阶段 1 默认告警**，加 `--require-page-analysis` 升硬错误，`--allow-missing-page-analysis` 兼容降级。详见 [页面解剖](references/page-analysis.md)。
- **代码截图（按需，不是每卡必做）**：需要 20–50 行上下文 / 版式缩进本身是信息（YAML/JSON/SQL/模板）/ 同屏标 2–4 个关注点 / 读码定位图时，用 `code_shots.py`（`image_origin=code_shot`，图注必须以「代码截图：」开头，每专题 0–5 张、涉及卡 ≤25%）：`plan --cards gen/cards.json --out plan/code-shots.json` → 勾选 `selected:true` → `render --manifest plan/code-shots.json --code-root <repo> --out gen/figs/code --cards gen/cards.json --attach gen/cards.json --image-prefix figs/code/`。`check_cards` 自动定位 `figs/code/_report.json` 校验图注/哈希/范围/源码过期，并告警同卡重复与过量；≤18 行短片段用文字代码块（`type: code`，已支持离线语法高亮、重点行序号与 `code_result` 运行结果块），架构/调用链/类关系用工程图统一入口 `code_figure.py`（见下条）。详见 [代码截图规范](references/code-shots.md) 与 [代码示例卡速查](references/code-cards.md)。
- **工程图（架构图 / 设计图 / 流程图 / 时序图 / 状态机 / ER / 类图，按需 2–3 张，不是每卡都画）**：统一入口 `scripts/code_figure.py render --type ... --spec ... --out ...`，按需路由三后端（`--tool auto` 按 spec 方言判定，不可用/校验失败就 stderr JSON + 退出码 1，**不静默降级**）：
  - `drawio`（drawio-skill，可编辑 `.drawio` + validate.py 校验 + draw.io 导出；也可 `--from python <pkg>` / `--from sql` 直接从源码建图）：紧凑「设计图 spec」`{"title","groups":[{"id","label"}],"nodes":[{"id","label","group","kind","note","source":"file:line"}],"edges":[{"from","to","label"}]}`；
  - `archify`（泳道流程/分层架构/时序/状态机/ERD/类/数据流/时间线，卡片首选好看；紧凑 spec 写 `"legend": false` 关掉英文图例）；
  - `graphviz`（`code_diagram.py` 六类 spec，快、paper 配色、缺工具兜底）。
  - 选型口径：单链 3–5 步 → `archify` 或 `graphviz`；多层多节点 → `drawio` 设计图（但自动布局按全局 rank 摆放、不按分区分块：**≤10–12 节点**最稳，19 节点 6 分组会出 1440×400 扁条且分组框重叠，`code_figure` 会告警——多分组大图/总体架构改 `graphviz architecture`（`layers` 分簇）或 `archify architecture`）；看源码模块依赖 → `drawio --from python`（按包/子目录出图；`--from javascript <Vue src>` 实测退化成扁条，不推荐）；要交可编辑文件 → `drawio`。`python3 scripts/code_figure.py doctor --json` 看本机后端；产出 `<name>.png` + 源文件 + `<name>.figure.json`（`tool/validation/warnings/fingerprint`，同 spec 再跑 `status:keep`）；archify 冷启动单图约 80s，默认超时 90s（`ANKI_ARCHIFY_TIMEOUT` 可调，超时杀整个进程组）；渲完 `--attach gen/cards.json --cards 3,7 --caption "看什么"`（`image_origin=code`，一图≤3 卡），**必须打开 PNG 复核**。字段、方言、坑表见 [代码图规范](references/code-diagrams.md)。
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

