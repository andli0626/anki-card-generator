# anki-card-generator

<!-- STYLE-SYNC:START -->
> 样式同步：v1.35.0 · `paper-sheet-v2` v2.2.0＋40 项微调 · md5 `756b9eb2`（PAPER_SHA） · sync_from_ankihub.py 自动维护勿手改，详见 style_sync_state.json
<!-- STYLE-SYNC:END -->

> 把文档、文件夹、网页文章、**代码工程**或**微信读书书籍**拆成知识点，产出「笔记文档 + Anki 卡片」的完整技能。

**目录**

- [能力概览](#能力概览)
- [核心口径](#核心口径)
- [安装与入口](#安装与入口)
- [专题主流程](#专题主流程)
- [配图规则](#配图规则)
- [卡片样式与验收](#卡片样式与验收)
- [单步脚本参考](#单步脚本参考)
- [各轨道详解](#各轨道详解)
- [导入本机 Anki](#导入本机-anki)
- [仓库结构](#仓库结构)
- [近期版本](#近期版本v1260--v1301)
- [依赖](#依赖)

## 能力概览

| 轨道 | 场景 | 说明 |
| --- | --- | --- |
| **A** | 文档 / 网页拆点 | 文档、文件夹、网页文章 → 拆知识点 → 两字段卡片 |
| **B** | 本机牌组续写 | 在已有牌组上补章 / 续写 |
| **C** | 微信读书解读 | 笔记导出 / 截图包 / PDF / GUI 四入口 → 章节地图 → 解读稿 → 书中图与自绘图 → 自动出卡（仅 macOS 需要截图入口） |
| **D** | 代码工程解读 | 业务承接 / 技术精讲 / 资产盘点 → 解读笔记 + 模块拆套（七维产出：功能 / 架构 / 代码 / 语法 / 库表 / 接口 / 逻辑） |
| **E** | 技能工程解读 | skills 仓库 / 技能平台 → 包清单 / 安装链 / 技能质量 → 分层与生命周期笔记 |

每张卡默认带**分类、生成时间与来源**；技术类精读默认给**示例代码卡**（判据 + 5–9 行代码 + 行内注释 + `// 输出：`，手机端块内横滑）；卡片支持**图片点击放大**。

## 核心口径

### 题型与配比

- 默认配比：**问答 90% / 填空 6% / 判断 2% / 选择 2%**（其他题型合计 10%），统一由 `plan_cards.DEFAULT_TYPE_MIX` 控制，`--type-mix` 可覆盖。
- 代码卡 / 看图卡不参与四类配比。

### 笔记分类

- **必须显式确定分类**：用户说明了就直接采用；未说明时须按内容自定并在开工前告知用户（可改），或先询问用户。
- 禁止静默默认、留空或写「未分类」；`check_cards` 以 `no_category` / `uncategorized_category` 把关。

### 配图

- **每次新专题至少 1 条笔记带专题总结图**：默认排字合成 `poster`（本机有 Chrome 时 HTML/CSS/SVG + 无头 Chrome 精确排字，**按专题主题动态选风格包皮肤与版式**：`gov` 政务红金 / `tech` 科技冷蓝 / `humanities` 人文纸墨 / `safety` 安全警示深色 / `minimal` 极简黑白，或 `cankao` 马卡龙 / `paper` 纸感，无匹配时自动设计专属风格；0 积分约 1 秒、文字不乱码）；无 Chrome 才降级本机离线模型 `ai_local` → draw.io/Pillow 自绘。
- **其余按需配图**：原文图优先，draw.io/archify/Pillow 自绘按需，正面不剧透答案。

各路线细节见 [配图规则](#配图规则)。

### 结构图与工程图

| 场景 | 脚本 | 说明 |
| --- | --- | --- |
| 目录树 / 模块分层 / 包结构 | `scripts/tree_diagram.py` | 自动扫描或声明式 spec，画完可 `--attach` 挂卡 |
| 代码工程架构图 / 设计图 / 流程图 / 时序图 / 状态机 / ER / 类图 | `scripts/code_figure.py` | 统一入口，按需路由：drawio-skill（可编辑 `.drawio` + 校验）/ archify（泳道紧凑图）/ graphviz（`code_diagram.py` 六类，paper 配色，手机优先）；`--tool auto` 按 spec 方言判定，失败即退出不降级 |
| 书籍解读的知识点结构图 | `scripts/concept_diagram.py` | 现画流程 / 层级 / 对比 / 论证链 / 时间线（graphviz，paper 配色，手机优先） |

## 安装与入口

```bash
ln -s "$PWD" ~/.agents/skills/anki-card-generator
```

- 技能入口：[SKILL.md](SKILL.md)
- 两字段专题从 [审核和累计交付](references/delivery.md) 开始。

## 专题主流程

使用 `delivery.py` 的 **plan → prepare → publish** 三步；问题卡单列待处理，修好后保留旧 GUID 和配图重发完整包。

| 步骤 | 产物 / 作用 |
| --- | --- |
| `plan` | 一次写出 `plan/brief.md`、`writing-rules.md` 与紧凑 `part-XX.md` |
| `prepare` | 生成去重审核包 `review/review-packet.json` 与 `review/brief.md`（支持 16 位短指纹复核，无需重复读大 JSON） |
| `publish` | 发布交付包（身份台账专题请走本条累计流程，不要直接改写 gen 或覆盖交付包） |

## 配图规则

### 专题总结图

默认命令 `topic`（不传 `--provider`，即 auto）：

| 顺序 | 路线 | 触发条件 | `image_origin` | 说明 |
| --- | --- | --- | --- | --- |
| 1 | 排字合成 `poster` | 本机有 Chrome | `poster` | `image_scope=topic`、图注「专题图：…」不带自绘、0 公网积分、约 1 秒、文字逐字准确；**皮肤+版式随主题动态匹配**（`gov`/`tech`/`humanities`/`safety`/`minimal`/`cankao`/`paper` 风格包，与 AI 路线同一套 `resolve_style`；版式 row/grid/steps/layers/columns/checklist/alert/hub 按结构信号选）；支持 `--style`、`--theme light\|dark`（覆盖风格包深浅）、`--bg css\|ai`（AI 只按命中风格出无文字底图再叠字）、`--outline` |
| 2 | 本机离线模型 `ai_local` | 本机无 Chrome | `ai_local` | 写入 `image_origin=ai_local`，图注「专题图：…」 |
| 3 | draw.io / Pillow 本地非 AI | 以上都不可用 | `self` | 图注「专题图：…（自绘）」 |

显式参数：

- `--provider poster`：严格要求 Chrome（不可用报 `poster_unavailable` 退出 1）。
- `--provider ai`：纯模型路线。`--ai-backend auto` 本机优先，本机 ComfyUI · Qwen-Image-2.1 Turbo 可用就直出 `ai_local`（0 公网积分）；不可用或 `--ai-backend online` 才退回公网三步（`image_origin=ai`，每专题 1 张）。默认 `--style auto` 按内容匹配内置风格包与 `cankao` 多版式（无匹配时自动设计专属风格）。
- `--provider drawio|pillow`：强制非 AI。
- 缺图报 `topic_illustration_required`；本机离线模型可用但专题图仍是 `self`/`ai` 报 `topic_illustration_local_required`。

### 单卡按需图

- 默认只用原文图与 archify/draw.io/Pillow 本地绘制（0 积分）。
- 本机模型可用时可 `render --provider ai-local`：`image_origin=ai_local`，图注「AI图：」开头，提示词限字 ≤3 个 ≤4 字短词。
- **公网 AI 禁止单卡**：`check_cards.py` / `delivery.py` 对非专题公网 AI 图报 `ai_image_non_topic`，超配额报 `ai_image_over_budget`，`ai_policy=off` 同时禁 `ai`/`ai_local`；并统计 `typeset_images`（排字合成）、`local_ai_images`。

### 其他开关

- `python3 scripts/local_image_backend.py doctor`：只读自检本机 ComfyUI + Qwen-Image-2.1 Turbo 是否可用（同时只读检查运行副本差异）。
- 只有专题明确要求每张卡都有图时才加 `--require-all-images`；`--allow-no-topic-image`（`--allow-no-self-image` 同义别名）、`--allow-missing-image`、`--allow-legacy-ai` 仅旧专题兼容。
- 规则与命令详见 [专题总结图与按需配图](references/topic-illustrations.md)。

## 卡片样式与验收

### 默认样式：paper

v1.20.0 起默认 `paper` = **paper-sheet 全端阅读优化 v2 + AnkiHub 微调覆盖层**：

- 暖纸底 + 题答双卡，**PC 宽屏与手机同款版式**：题卡暖黄底 + 左侧金棕识别条，答卡白底 + 「答案」胶囊。
- 字号与行距：题干宋体 19px／1.25、答案 17px／1.54、代码块 13px／1.4 并保留横滑。
- 题干内原始换行逐行显示、选项一行一条。
- 卡片零圆角、题答卡零间距、卡内边距上下 6 / 左右 12、页面留白 0，文字块上下间距 0.6×。
- 分类 / 生成时间 / 来源等辅助信息为 10px 浅灰斜体小字；夜间同步适配。

直接生成新包即可，升级技能不会自动修改 Anki 现有笔记。历史发布说明：[v1.20.0](docs/技能升级说明-2026-12-27-v1.20.0-同步AnkiHub微调默认样式.md) · [v1.19.0](docs/技能升级说明-2026-12-27-v1.19.0-paper样式全端阅读优化v2.md) · [v1.17.0 书卷阅读](docs/技能升级说明-2026-12-26-v1.17.0-书卷阅读.md)。

### 查看与验收

```bash
python3 scripts/style_gallery.py --open             # 生成 docs/样式总览.html：默认样式徽标 / 每套 4 题型真实模板示例 / 与 AnkiHub 当前默认样式是否同步到位
python3 scripts/style_matrix.py --themes paper      # 正式样式验收
```

- 五套样式的 [历史独立补丁](references/anki-themes.patch) 与 [C 方案补丁](references/paper-reading-c.patch) 保留用于对应旧基线，**不要在 v1.17.0 重复应用**。
- 开发新补丁可用 `--patch-file <路径> --themes paper` 在临时副本验收。
- 样式总览见 [v1.22.0 发布说明](docs/技能升级说明-2026-12-27-v1.22.0-样式总览.md)。

## 单步脚本参考

> 下列命令用于独立调试及旧专题；已启用身份台账的专题请走[专题主流程](#专题主流程)，不要直接改写 gen 或覆盖交付包。

### 基础流水线（A 文档 / 网页拆点）

```bash
OUT=./tmp/run
python3 scripts/fetch_web.py --url "<文章链接>" --out $OUT/source      # 网页/公众号（含图片）
python3 scripts/ingest_source.py --in $OUT/source --out $OUT/ingest    # 或直接 --in <文档/文件夹>
# 有目录/章节时先检测：是否建议按章拆子牌组（保守阈值，建议+确认，不自动拆）
python3 scripts/plan_cards.py chapters --chunks $OUT/ingest/chunks.json --out $OUT/plan
python3 scripts/plan_cards.py split --chunks $OUT/ingest/chunks.json --out $OUT/plan --topic "<主题>"
# 按 part-01.md 写 $OUT/plan/atoms/part-01.json
# 确认按章拆时追加 --subdeck chapter（生成「父::01 章名」，id 稳定；不加=单牌组，旧行为不变）
python3 scripts/plan_cards.py merge --chunks $OUT/ingest/chunks.json --atoms $OUT/plan/atoms/part-*.json \
  --out $OUT --deck "<父牌组名>" --deck-id <稳定id> [--subdeck chapter]
# 不传 --style：默认取本机全局 config.json（当前 paper 纸张），也可 --style classic 临时覆盖

# 专题总结图（每次必做）：默认有 Chrome 即排字合成 poster（0 积分约 1 秒、文字精确）；无 Chrome 才降级本机模型 ai_local → draw.io/Pillow 本地非 AI
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json
# （旧式独立 merge 已有 cards.json 时用 --cards $OUT/gen/cards.json）
# 默认 `topic`：有 Chrome → poster（按主题动态选风格包皮肤+版式；--style gov|tech|... 显式锁定；--theme dark 覆盖深浅；--bg ai 用本机模型只画无文字底图）；
# 显式 --provider poster 要求 Chrome；显式 --provider ai 保留纯模型（默认 --ai-backend auto 本机可用直出 ai_local）；
# 用户明确要求公网 AI 才加 --ai-backend online（跳过本机，image_origin=ai，每专题 1 张）；强制非 AI 加 --provider drawio|pillow
python3 scripts/local_image_backend.py doctor     # 只读自检本机 ComfyUI + Qwen-Image-2.1 Turbo 是否可用
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json [--style auto|gov|tech|humanities|safety|minimal|cankao|paper|cankao:pitfalls] [--style-file <json>] [--seed N] # poster 与显式 --provider ai 共用同一套动态风格库

# 其余按需配图（默认 0 积分；公网 AI 禁止单卡）：原文图优先；结构图 diagram=archify；纸感主题图 render drawio；
#   本机模型可用时单卡也可 render --provider ai-local（image_origin=ai_local、图注「AI图：」开头；提示词已限字 ≤3 短词）
python3 scripts/card_illustration.py diagram --cards $OUT/gen/cards.json --point-id <point_id> \
  --type workflow --spec wf.json                                            # 流程/时序/树/架构/生命周期（archify）
python3 scripts/card_illustration.py render --cards $OUT/gen/cards.json --point-id <point_id> --provider drawio  # 纸感单卡主题图
python3 scripts/card_illustration.py render --cards $OUT/gen/cards.json --point-id <point_id> --provider ai-local  # 本机模型单卡图
# 单卡公网 AI 绘图已停用（spec 子命令报错退出；attach --origin ai 写回单卡会被拒绝；attach --origin ai_local 允许）

python3 scripts/check_cards.py --cards $OUT/gen/cards.json --chunks $OUT/ingest/chunks.json   # 默认要求专题总结图（poster/self/ai_local/ai）+ 公网 AI 配额（1 张/专题）+ 其余按需
# 技术类：盘点示例代码覆盖/注释/输出，长行、缺注释、旧结果框都会报警
python3 scripts/inline_code.py --cards $OUT/gen/cards.json --stats
python3 scripts/build_apkg.py --cards $OUT/gen/cards.json --out $OUT/<牌组>.apkg
# 多子牌组：--deck 传父名按前缀匹配，可加 --expect-deck-count <父+子数>
python3 scripts/verify_apkg.py --apkg $OUT/<牌组>.apkg --expect-cards <张数> --deck "<父牌组名>"  # 出包体检
python3 scripts/build_preview.py --cards $OUT/gen/cards.json --out $OUT/卡片总表 --style all
python3 scripts/mobile_check.py --cards $OUT/gen/cards.json --out $OUT/手机预览.png  # 390px 逐卡查横向溢出

# 已导入过的牌组补一章：只 merge 本章、正面查重、kid 续号、写盘前备份（别重跑 merge）
python3 scripts/append_chapter.py --cards $OUT/gen/cards.json --chunks $OUT/ingest/chunks.json \
  --atoms $OUT/plan/atoms/08-pages.json --subdeck-name "<父牌组>::08 章名" --dry-run

# 导入前对账：声明的牌组是否存在、父名是否漂移、同一正面是否重复（漂移会让 guid 翻倍）
python3 scripts/deck_align.py --cards $OUT/gen/cards.json --deck "<父牌组名>"
```

### 结构图与工程图

```bash
# 工程结构图（目录树/模块/包结构），可自动扫描，也可 --spec 声明式，画完 --attach 挂卡
python3 scripts/tree_diagram.py --from-dir <工程根> --depth 2 --out $OUT/img/tree.png
python3 scripts/tree_diagram.py --attach $OUT/cards.json --image img/tree.png --cards 3,7 --caption "看模块分组"

# 代码工程图：统一入口（drawio 设计图 / archify 泳道图 / graphviz 六类图，按 spec 方言自动路由；先 doctor 看本机后端）
python3 scripts/code_figure.py doctor --json
python3 scripts/code_figure.py render --type architecture --spec figs/arch.design.json --out $OUT/figs/架构.png   # drawio：可编辑 .drawio + validate.py 校验
python3 scripts/code_figure.py render --type workflow --spec figs/flow.archify.json --out $OUT/figs/流程.png --attach $OUT/gen/cards.json --cards 3,7 --caption "看下单主流程"  # archify 泳道图并挂卡
python3 scripts/code_figure.py render --type architecture --tool drawio --from python path/to/pkg --out $OUT/figs/模块依赖.png  # 从源码直接建模块依赖图
# graphviz 六类（type: architecture|class|sequence|flow|er|state，从 tests/code_diagram/specs 改写）
python3 scripts/code_diagram.py --spec figs/arch.json --out $OUT/figs/架构.png
python3 scripts/code_diagram.py --spec figs/seq.json --out $OUT/figs/时序.png \
  --attach $OUT/cards.json --cards 4,8 --caption "看同步调用与事务边界"
```

### 页面效果实证

```bash
# 有可运行界面：spec 逐页设角色/前置状态，走页面自己的 go() 后截图，压 JPEG 并出对照缩略图
python3 scripts/page_shots.py --html <入口.html> --spec $OUT/plan/pages.json \
  --out $OUT/figs/pages --attach $OUT/gen/cards.json
# 挂哪些卡由 spec 的 shots[].cards（1-based 卡号数组）决定；page_shots.py 没有 --cards 命令行参数
```

## 各轨道详解

### C：微信读书解读

```bash
OUT=./微信读书-思考快与慢

# 入口 A（默认）：用微信读书导出的笔记/划线/想法，不必开客户端
python3 scripts/weread_notes.py --in ~/Downloads/笔记.txt --book "《思考，快与慢》" --out $OUT
python3 scripts/weread_map.py --notes $OUT/source/*.book.json --out $OUT   # 章 → 屏/页/预估卡/状态

# 书籍整体介绍（封面/评分/主要章节/阅读建议 → notes/书籍介绍.md + book-intro.json）
python3 scripts/weread_cover.py --image cover.png --json > $OUT/book-cover.json   # 有封面/详情页截图时认书
python3 scripts/weread_intro.py --out $OUT --book "《思考，快与慢》" --notes-json $OUT/source/*.book.json
python3 scripts/weread_intro.py --check $OUT/notes/书籍介绍.md   # 补全语义块后校验，退出码 1 不通过

# 入口 D（兜底）：GUI 逐屏截图（macOS）
python3 scripts/weread_capture.py --start 54 --screens 16 --out $OUT/pages --dry-run
python3 scripts/weread_capture.py --start 54 --screens 16 --out $OUT/pages [--mode single] [--resume]
python3 scripts/weread_pipeline.py all --workdir $OUT [--clean] [--strict]  # 拆分/OCR/页码复核/汇总

# 配图：书中图先检测再裁，自绘图用 concept_diagram
python3 scripts/weread_figures.py --detect --workdir $OUT              # 候选图区 + figs/_review/
python3 scripts/weread_figures.py --spec $OUT/figures.json --preview   # 裁图复核
python3 scripts/weread_figures.py --spec $OUT/figures.json --apply      # 挂图（默认保留已有自绘图）
python3 scripts/concept_diagram.py --spec $OUT/figs/rag-flow.json --out $OUT/figs/自绘-rag四段.png \
  --attach $OUT/gen/cards.json --cards 3,7 --caption "自绘：四段流程"

# 出卡校验（默认要求至少 1 条专题总结图（本地 self 或 AI ai）、其余按需；书籍解读加 --profile book；明确要每卡有图才加 --require-all-images）
python3 scripts/check_cards.py --cards $OUT/gen/cards.json --profile book --quote-source $OUT/source
```

**关键口径**

- 先选入口，别默认去操作客户端。
- 页码复核以 `page-map.json` 为准（左右分条 + 成对 `N/N+1`），章节边界禁止用拼图缩略图肉眼判断。
- 章节地图按「章名」对齐，页码只作辅助。
- 解读一本书先出书籍整体介绍（封面、微信读书推荐值原值、主要章节、落到章号的阅读建议，缺的写「未获取」不编造，`weread_intro.py --check` 把关）。
- 书中图走 `--detect` 后人工勾选，表格/代码优先重建成文本。
- 知识点结构图自绘并适配手机（竖排、宽 ≤1080px、节点 ≤12）。
- 详见 `references/weread-workflow.md` 与 `references/weread-interpretation.md`。

### D：代码工程解读

详见 `references/code-interpretation.md`。

```bash
# 侦察模块/接口/表/任务/页面线索 + 目录骨架 + 构建/测试/部署/端口线索（正则启发，需回源码复核）
python3 scripts/code_scan.py --root /path/to/repo --theme "<主题>"
# 工作空间里套着示例工程：--only "模块A,模块B,scripts,docs" 只扫交付范围

# 生成解读笔记骨架（business 默认；tech 技术精讲 / inventory 资产盘点）
# 含：目录结构与职责、环境搭建、开发与调试、构建部署测试、工程生命周期管理
python3 scripts/interpret_init.py --root /path/to/repo --theme "<主题>" \
  --mode business --code-map <root>/anki/<主题>/gen/code-map.json

# 目录结构图：重点模块展开两层，节点 ≤12
python3 scripts/tree_diagram.py --from-dir /path/to/repo --depth 2 \
  --expand "模块A,模块B" --out <主题目录>/figs/目录结构.png --mermaid

# 补完「解读笔记/」后：ingest 笔记 → 写 atoms（source/refs 指代码）→ merge/check
python3 scripts/check_cards.py --cards <主题目录>/gen/cards.json \
  --chunks <主题目录>/ingest/chunks.json \
  --code-root /path/to/repo --code-map <主题目录>/gen/code-map.json
python3 scripts/id_alloc.py --root <牌组根> --subs 5     # 只读分配不冲突的 deck_id 段
```

**拆套与生命周期**

- 按模块建议拆套 / `父::模块` 子牌组（单模块预估 ≥10 卡或 ≥3000 行或 ≥12 接口；整套 45–80 张、>80 或多业务域拆多套），结论需用户确认。
- `check_cards` 校验代码文件真实存在、行号不越界、建议模块是否有卡覆盖。
- 解读范围固定覆盖六段生命周期（目录 / 环境 / 开发调试 / 构建部署 / 测试验收 / 变更维护），每段 3–8 张卡，避免「只会读业务、装不起来也发不出去」。

**七维产出标准 + 三命令最短链路（v1.28.0 起）**

解读内容默认覆盖 **功能（前端页面截图必含）/ 架构（架构图）/ 代码（代码卡 + 代码截图 + 详细解读）/ 语法（编码基础）/ 库表 / 接口 / 逻辑** 七维；某一维不适用须写依据或在 `plan/content-coverage.json` 标 `not_applicable`。写卡前先读质量清单 `references/code-reading-checklist.md`，语法卡见 `references/code-syntax-cards.md`，提示词模板见 `references/code-prompts.md`。

```bash
# 1) 侦察 + 工程画像（类型/子应用边界/路由/开关/凭据位置/语法候选，凭据只出位置不出原值）
python3 scripts/code_scan.py --root /path/to/repo --out <主题目录>/gen
# 2) 脱敏 Context Pack（给 AI 的只带入参包）
python3 scripts/code_pack.py --root /path/to/repo --out <主题目录>/plan/context-pack --theme "<主题>"
# 3) 七维审计（覆盖/证据抽样/反幻觉/分类型验收/六维评分；delivery prepare/publish 带 --code-root 自动调用）
python3 scripts/code_audit.py --out <主题目录> --code-root /path/to/repo [--strict]
```

**前端页面截图与静态解剖**

- **截图尽量包含**：涉及前端页面（含全栈工程里的前端页面）时，有真机/运行条件优先 `page_shots.py` 实拍（`page_live`）；跑不起来用 `page_replica.py` 静态网页代码模拟界面、尽量贴近真机效果并截图入卡（`page_mock`）。
- **静态模拟保真（v1.30.0）**：`page_ui_kit.py` 支持 Element/Vant/AntD/uView 组件真实外观；本地 Vue 子组件与同文件 JSX 函数组件展开；SCSS/Less 子集编译；`.src-page` 作用域隔离；本地背景图内联；报告带 `fidelity` 统计。
- **选页与门禁**：默认「每端最佳页保底 + 跨端/跨模块轮询」至多 20 页；候选 ≥10 页而选中 <5 页记 `page_coverage_low` 告警；`plan/pages.json` 缺失或 `selected` 为空会被 `page_plan_missing` / `page_plan_empty_despite_frontend` 拦下。
- **页面静态解剖**：`page_analysis.py scan` → `plan/page-analysis.json` 与 `解读笔记/页面解剖总览.md`（组件树/数据/交互→副作用/生命周期/路由/契约缺口，带 `file:line` + `sha256` 证据）。页面卡写 `page` / `page_aspect` / `page_analysis_ref`；`check_cards`/`delivery` 校验 `page_analysis_missing/stale/uncovered/page_aspect_invalid`（默认告警，`--require-page-analysis` 升硬错误）。详见 `references/page-analysis.md`。

**工程图**

`code-map.json` 的 `symbols/relations` 给类图候选，读码后按维度用 `code_figure.py`（drawio / archify / graphviz 按需路由，见 `references/code-diagrams.md` 第 2 节）画 2–3 张正式图：

```bash
python3 scripts/code_figure.py render --type architecture --spec figs/arch.design.json --out figs/架构.png   # 分层架构（drawio 设计图，groups=分层容器）
python3 scripts/code_diagram.py --spec figs/arch.json --out figs/架构.png        # 分层架构（graphviz 后备）
python3 scripts/code_diagram.py --spec figs/class.json --out figs/类图.png       # UML 类图
python3 scripts/code_diagram.py --spec figs/seq.json --out figs/下单时序.png     # UML 时序图
python3 scripts/code_diagram.py --spec figs/flow.json --out figs/扣减逻辑.png    # 逻辑流程图
python3 scripts/code_diagram.py --spec figs/er.json --out figs/ER.png            # ER 图
python3 scripts/code_diagram.py --spec figs/state.json --out figs/状态机.png     # 状态机
# 六类 spec 字段与选型见 references/code-diagrams.md，可改样例 tests/code_diagram/specs/
```

### E：技能工程解读

详见 `references/skill-interpretation.md`。

```bash
# 侦察技能数/frontmatter/包清单漂移/CLI 双实现/IDE 目标/供应链风险
python3 scripts/skill_scan.py --root /path/to/skill-repo --theme "<主题>" --out <主题目录>/gen
# 产物：gen/skill-map.json（机器可读）+ skill-map.md（人读总表）
# 图：分层架构用 architecture，安装/路由用 sequence 或 flow
python3 scripts/code_diagram.py --spec figs/skill-arch.json --out figs/架构分层.png
# 后续同轨道 D：ingest 笔记 → atoms → merge → check
```

技能超过 40 个时不要逐技能出卡：按「定位分层 / 资产结构 / 包与安装 / 生命周期 / 技能规范 / 治理与供应链」六维出 45–60 张，技能明细放附录。数量一律以本次 `skill-map.json` 为准，写卡前回读 `config/products.yaml`、`scripts/bin/eai-zwbg`、`skills/*/SKILL.md` 确认。

## 导入本机 Anki

AnkiConnect 导入（需用户同意装插件）：

```bash
python3 scripts/anki_import.py --ping
python3 scripts/anki_import.py --import $OUT/<牌组>.apkg --deck "<牌组名>" --expect <张数>
# 导入默认跑内容级校验：逐条比字段、查模型 CSS、查图片是否落到 collection.media
# 校验全部通过后默认自动同步到 AnkiWeb（含媒体），并核对未同步笔记 usn=-1 归零
python3 scripts/anki_import.py --apkg $OUT/<牌组>.apkg --check-only --deck "<牌组名>" --expect <张数>
# 共享排版规范落后（仍居中 / 代码块深底不折行）时整段替换成当前版本
python3 scripts/anki_import.py --import $OUT/<牌组>.apkg --deck "<牌组名>" --expect <张数> --sync-styling
# 已导入但没同步的存量笔记：只同步并核对；--dry-run 只看未同步数量
python3 scripts/anki_import.py --sync-only --deck "<牌组名>"
# 离线导入不同步
python3 scripts/anki_import.py --import $OUT/<牌组>.apkg --deck "<牌组名>" --expect <张数> --no-sync
```

**退出码**

| 退出码 | 含义 |
| --- | --- |
| `4` | 张数 / 层级不符 |
| `5` | 内容不符（字段没更新、CSS 缺规范、破图、绝对路径） |
| `6` | 同步失败（未登录、超过 300 MB、需检查数据库、全量同步或超时，JSON 里带 `hint`） |

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `SKILL.md` | 工作流、排版口径、故障处置（含轨道 C/D/E 入口） |
| `config.json` | **本机全局默认**，当前 `default_style=paper`；优先级：命令行 `--style` > cards.json 的 style > config.json |
| `styles/` | classic / paper / cornell / code / dark 五套卡片样式 + `_align.css`（全局左对齐／编号逐行／配图靠左／手机宽表横滑·断词·安全区·大图放大，出包与预览自动加载） |
| `templates/` | 书籍介绍（全书第 0 块：封面/评分/主要章节/阅读建议）、解读笔记（全书层）、章节精读（章层）三套书籍解读模板 |
| `docs/` | 历次升级说明；**新手从 0 到 1 搭建与迭代的完整顺序见 `docs/新手从0到1开发指南.md`**（最小闭环、接线六处、三条兼容红线、回归三层） |

- **章节子牌组**：`plan_cards.py chapters` 检测目录与章节并给拆分建议，`merge --subdeck chapter` 按章建 `父::序号 章名`；build/verify/check/import/preview 全链路支持，子 deck id 稳定。**已导入的旧单牌组不要直接改名拆 `::`（guid 会变、被当新卡），先在 Anki 内迁移**。
- **`scripts/`**：
  - 基础流水线：抓取、摄取、分批、合并、校验、出包、**出包体检（verify_apkg.py）**、预览、**导入 + 导入后内容级校验（anki_import.py）**、**统一排版（card_format.py）**。
  - 代码与技能工程：**代码侦察与工程画像（code_scan.py / code_profile.py）**、**脱敏输入包（code_pack.py）**、**七维审计（code_audit.py）**、**技能工程侦察（skill_scan.py）**、**解读骨架（interpret_init.py）**、**ID 分配（id_alloc.py）**、**工程图统一入口（code_figure.py）**、**代码图六类（code_diagram.py）**、**工程结构图（tree_diagram.py）**。
  - 前端页面：**页面静态解剖（page_analysis.py）**、**静态复刻与保真（page_replica.py / page_source_html.py / page_ui_kit.py）**、**页面实拍（page_shots.py）**、**代码截图（code_shots.py）**、**专题排字合成（topic_poster.py）**。
  - 微信读书与书籍：笔记解析（weread_notes.py）、封面认书（weread_cover.py）、章节地图（weread_map.py）、书籍整体介绍（weread_intro.py）、截图/OCR/流水线/裁图（weread_figures.py）、自绘结构图（concept_diagram.py）。
- **`references/`**：卡片笔记法、格式矩阵、**按需主题配图（topic-illustrations.md）**、**代码工程解读方法论（code-interpretation.md）**、**前端页面静态解剖（page-analysis.md）**、**代码截图规范（code-shots.md）**、**代码解读提示词库（code-prompts.md）**、**代码解读质量清单（code-reading-checklist.md）**、**语法卡规范（code-syntax-cards.md）**、**技能工程解读方法论（skill-interpretation.md）**、**代码架构/UML/逻辑图选型与字段（code-diagrams.md）**、微信读书工作流与踩坑、**书籍解读方法论（weread-interpretation.md）**。
- **`tests/`**：`tests/weread/`（合成书页回归：gutter 拆分、页码成对判定、图区检测、LR 拼接、自绘图渲染、封面认书与书籍整体介绍校验）；`tests/code_diagram/specs/`（六类代码图合成 spec，可直接改写复用）；`tests/code-figure/specs/`（`code_figure.py` 四方言样例：drawio 设计图 / drawio IR / archify 泳道 / graphviz flow，测试 `tests/code-figure/test_code_figure.py`）。

## 近期版本（v1.26.0 → v1.35.0）

| 版本 | 主题 | 要点 |
| --- | --- | --- |
| [v1.26.0](docs/技能实测记录-2026-12-28-宁企通多端架构图与工程图健壮性修复.md) | 静态复刻失真修复与工程图健壮性 | 修复静态复刻丢属性 / 样式污染 / fixed 越界等失真并支持页面重渲染、重出包媒体刷新、工程图超宽缩放与超时进程组清理 |
| [v1.27.0](docs/技能升级说明-2026-12-28-v1.27.0-前端页面静态解剖.md) | 前端页面静态解剖 | 新增 `page_analysis.py`（组件/数据/交互/生命周期/缺口/契约六视图静态解析，`plan/page-analysis.json`）；页面卡支持 `page`/`page_aspect`/`page_analysis_ref`；`check_cards`/`delivery` 接入解剖门禁（阶段 1 默认告警，`--require-page-analysis` 升硬错误） |
| [v1.28.0](docs/技能升级说明-2026-12-28-v1.28.0-代码解读方案七维能力增强.md) | 代码解读七维能力增强 | 七维产出标准 + D11 语法卡规范 + 提示词库/质量清单；新增 `code_profile.py`（工程画像）、`code_pack.py`（脱敏 Context Pack）、`code_audit.py`（七维覆盖/证据抽样/反幻觉/六维评分，`delivery --code-root` 自动接入） |
| [v1.29.0](docs/技能升级说明-2026-12-29-v1.29.0-分类规则与默认题型配比.md) | 分类规则与默认题型配比 | 未说明分类时须自定并告知或先询问，禁止静默默认/留空/「未分类」；默认题型配比调整为 问答 80% / 填空 12% / 判断 4% / 选择 4%（`plan_cards.DEFAULT_TYPE_MIX`） |
| [v1.30.0](docs/技能升级说明-2026-12-29-v1.30.0-前端页面截图与静态模拟保真.md) | 前端页面截图与静态模拟保真 | 默认选页改为每端保底 + 跨端/跨模块轮询至 20 页并新增 `page_coverage_low` 告警；`page_ui_kit.py` 提供 Element/Vant/AntD/uView 真实外观映射；`source_html` 支持本地 Vue 子组件与同文件 JSX 函数组件展开、SCSS/Less 子集编译与 `.src-page` 作用域隔离、本地 CSS 背景图内联；报告新增 `fidelity` 统计 |
| [v1.30.1](docs/技能升级说明-2026-12-29-v1.30.1-回归问题修复.md) | 真实工程回归问题修复 | `delivery.review()` 按 kid/整数下标/页面名映射 problem 并 fail-closed 阻断；`code_audit` code 维张数范围随总量缩放、`extract_refs` 兼容 `path`+`line_start/line_end`；修复 `.json` 被截成 `.js` 的 `code_source_missing` 误报；新增 `html_unescaped_lt` 告警 |
| [v1.31.0](docs/技能升级说明-2026-12-29-v1.31.0-默认题型配比90-10.md) | 默认题型配比调整为 90/10 | 默认配比由 问答 80% / 填空 12% / 判断 4% / 选择 4% 调整为 **问答 90% / 填空 6% / 判断 2% / 选择 2%**（`plan_cards.DEFAULT_TYPE_MIX` 统一引用） |
| [v1.32.0](docs/技能升级说明-2026-12-29-v1.32.0-专题排字动态风格.md) | 专题排字合成按主题动态选风格 | 风格包新增 `poster` 渲染契约（皮肤/版式/装饰/底图 prompt）；新增 `gov`/`tech`/`humanities`/`safety`/`minimal` 5 个异质领域风格包；`topic_poster.py` 升级为 11 装饰 × 8 版式渲染器并按结构信号选版式；`card_illustration.py` 的 `topic` 命令 poster 与 ai 共用 `resolve_style`（不再固定 cankao/ga-chengdu），词表加权修正 |
| [v1.33.0](docs/技能升级说明-2026-12-30-v1.33.0-同步AnkiHub默认样式.md) | 同步 AnkiHub 默认样式 | 默认 `paper` 样式同步 AnkiHub 资产 `paper-sheet-v2`（全端阅读优化 v2）与已保存微调覆盖层（39 项），`styles/paper/style.css` 与 `PAPER_SHA` 由样式同步命令统一更新 |
| [v1.33.1](docs/技能升级说明-2026-12-30-v1.33.1-同步AnkiHub默认样式.md) | AnkiHub 微调更新（40 项） | `paper-sheet-v2` v2.2.0 基础样式 + 微调覆盖层更新至 40 项；同步状态块与 `scripts/style_sync_state.json` 记录最新 md5/PAPER_SHA |
| [v1.33.2](docs/技能升级说明-2026-12-31-v1.33.2-Linux图像尺寸读取修复.md) | 跨平台图像尺寸读取修复（热修 CI） | `tree_diagram.image_size` 改为 PNG IHDR / Pillow / sips 多级回退，修复 Linux 下返回 `None` 导致图宽缩放失效与 v1.33.1 发版门禁失败的问题；v1.33.1 未生成 Release，直接升级本版 |
| [v1.33.3](docs/技能升级说明-2026-12-31-v1.33.3-发版门禁诊断与发布.md) | 发版门禁诊断与正式发布 | 继承 v1.33.2 跨平台尺寸修复；CI/release 单测门禁在失败时输出 `::error` 注解便于定位间歇性失败；样式与 `PAPER_SHA` 保持 v1.33.1 状态（`90e2a16d`） |
| [v1.34.0](docs/技能升级说明-2026-12-31-v1.34.0-专题图视觉优化与动态皮肤.md) | 专题图视觉优化与内容驱动动态皮肤 | `topic_poster.py` 渲染层 7 项视觉修复（卡片封顶 0.44H/主色条/徽章光环收敛/装饰避让/箭头加粗/胶囊统一/grid 色条）；新增 7 套视觉家族 `POSTER_SKIN_FAMILIES`，cankao 系 auto 命中与动态设计按内容指纹确定性换肤（同专题稳定、跨专题分散）；命名风格包与显式 `--style` 语义不变。该 tag 门禁失败未产生 Release（README 版本表未同步） |
| [v1.34.1](docs/技能升级说明-2026-12-31-v1.34.1-README版本表一致性发版修复.md) | README 版本表一致性发版修复 | 完整继承 v1.34.0 全部内容；补根 `README.md` 近期版本表 v1.34.0/v1.34.1 条目与表头范围，修复 `test_docs_consistency` 版本表一致性门禁 |
| [v1.35.0](docs/技能升级说明-2027-01-02-v1.35.0-AI配图内容驱动自由形式.md) | AI 配图内容驱动自由形式与样式同步 | AI 出图（`topic --provider ai` / `render --provider ai-local`）在 `--style auto` 下默认改为 `format_policy=ai`：不再硬编码「标题+卡片排+胶囊」骨架，由 AI 按内容自主决定图片形式、构图、风格与横/竖/方画幅；新增 `--format-policy auto\|ai\|template`、`--format-brief`、`--aspect`（联动尺寸），显式 `--style` 默认仍锁模板；同步 AnkiHub 默认 paper 样式（md5 `756b9eb2`，`PAPER_SHA` `b5b7c2fd`） |

## 依赖

**权威清单是根目录 `requirements.txt`**（与 `.github/workflows/ci.yml` 安装范围一致）：换机/新环境 `pip install -r requirements.txt` 后全量回归与冒烟应全绿。Python 3.8+；`genanki` 也可由 `ensure_genanki.py` 自动装到缓存目录；playwright 需另跑 `python -m playwright install chromium`。

外部二进制：`graphviz dot`（工程图）、`cwebp`（图转 WebP）、Google Chrome（专题 poster 与页面截图）、macOS `textutil`（doc/docx 解析）；可选 `draw.io`、`node`、`swiftc`（weread OCR 编译）。macOS 截图/OCR 需 `pyobjc`（可选包）。

一键体检：`python3 scripts/dep_doctor.py`（只读探测，报告缺项与安装命令；`--json` 机读）。