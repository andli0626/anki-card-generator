---
name: anki-card-generator
description: 生成、批量生成、校验 Anki 记忆卡并导出可导入的 .apkg。主路径是「喂一篇文档或一个文件夹 → 按卡片笔记写作法（Zettelkasten）与康奈尔笔记法自动拆知识点 → 产出人类可读笔记（康奈尔表 + Obsidian 双链）→ 出 Anki 卡」，问答为主、混填空/判断/选择，内置 classic/paper/cornell/code/dark 五套显示样式，本机全局默认「纸张 paper」（config.json），每张卡带「分类 / 生成日期 / 来源」信息条，支持网页/公众号文章链接直接抓取（正文+图片一起落地）与按需配图（含代码工程目录/模块/包结构图，用 tree_diagram.py 自动扫描或声明式出图；代码工程的架构图/UML 类图/时序图/逻辑流程图/ER 图/状态机用 code_diagram.py 六类 spec 声明式出图，code_scan 的 symbols/relations 给类图候选）、图片点击放大（手机端优先排版：题型提示靠左、题干答案加重、辅助信息弱化、宽表横滑、长串断词、刘海安全区、大图近全屏）、技术类精读的**示例代码卡**（知识卡内嵌 `<pre class="code">`：5–9 行代码 + 行内注释 + `// 输出：`，`inline_code.py` 做覆盖率盘点 / `<pre class="out">` 并入代码 / 按 front 批量灌代码库，`check_cards` 查行宽≤76、行数≤14、有无注释与输出、花括号配对，`mobile_check.py` 按 390px 逐卡查横向溢出与代码裁切，`_align.css` 代码块浅纸底、长行块内横滑（行号贴左），`anki_import --sync-styling` 整段更新已导入模型的旧 CSS）；自动识别目录页与章节结构，对有清晰目录/章节且每章卡量充足的长文档**建议按章创建 `父牌组::序号 章名` 子牌组**（`chapters` 检测 + `merge --subdeck chapter`，deck id 稳定、前言留父级、单牌组旧流程完全不变）；解读真实代码工程（业务模块精讲/承接二开/技术实现精讲/工具资产盘点）时走代码解读轨道：`code_scan.py` 先侦察构建形态、模块规模、接口/表/任务/页面线索与目录骨架、构建/测试/部署/端口线索，`interpret_init.py` 生成解读笔记、模块详解、目录结构（含图位）、环境搭建、开发调试、构建部署测试、工程生命周期、拆套计划与 atoms 骨架，沿 Controller→Service→Mapper、前端路由→API 读码并记录 `file:line` 出处与文档差异，按模块建议拆套或 `父::模块` 子牌组，`check_cards.py --code-root/--code-map` 校验代码文件溯源与模块覆盖，有可运行界面时用 `page_shots.py` 逐页设角色与前置状态截图入卡（截图 + `file:line` 实现说明成对，另出「UI 声明 vs 代码执行」缺口卡）、已导入牌组补章用 `append_chapter.py` 增量追加（正面查重、kid 续号、写前备份）、导入前用 `deck_align.py` 对账牌组名防 guid 翻倍，方法论见 `references/code-interpretation.md`。技能仓库/技能平台/Agent 方法库（`skills/*/SKILL.md` + commands/rules/knowledge/安装器）走技能工程解读轨道：`skill_scan.py` 侦察技能清单、frontmatter 质量、包清单漂移、CLI 双实现、IDE 部署目标与供应链风险，按「定位分层/资产结构/包与安装/生命周期/技能规范/治理」六维写解读笔记，用 `code_diagram.py` 画分层架构与安装时序，方法论见 `references/skill-interpretation.md`。用于"生成 Anki 笔记/记忆卡/背诵卡/复习卡"、"把这个文档/这个文件夹转成 Anki"、"按卡片笔记法拆知识点"、"出康奈尔笔记再出卡"、"题型按问答+填空+判断+选择配比"、"换一套卡片样式"、"导到 Obsidian 再出卡"、"读取我本机 Anki 的笔记格式"、"先出 3 张验证再批量"、"导出 apkg / tsv / 卡片总表"、"做代码精讲卡/填空卡/看图卡"、"画工程目录结构图/模块分层图/包结构图"、"画代码架构图/UML 类图/时序图/逻辑流程图/ER 图/状态机"、"每张卡带知识分类与生成时间"、"整理 anki 牌组目录、分类、重命名、生成索引、体检"；也用于更新既有牌组内容、按域分批出卡、为认证/考试/培训做题库卡片、检查生成包是否能正常导入。也支持「直接导入本机 Anki（走 AnkiConnect，用户同意后可自动装插件）」，以及导入后按牌组核对张数。还支持 macOS 微信读书**书籍解读**场景：四入口取原文（笔记/划线导出 → `weread_notes.py`，截图包直接进流水线，自有 PDF/EPUB 走 ingest，GUI 逐屏截图仅作兜底），`weread_map.py` 建「章 → 屏/页 → 预估卡」章节地图（按章名对齐，不依赖会漂移的页码），`weread_intro.py` 汇总书籍整体介绍（封面 / 微信读书推荐值评分 / 主要章节 / 阅读建议 → `notes/书籍介绍.md` + `book-intro.json`，缺失写「未获取」不编造、`--check` 校验），产出全书解读稿 + 章节精读（主张/论证链/前提假设/边界反例六类解读知识点，`references/weread-interpretation.md`），配图分两层——书中图用 OCR 文本框掩膜自动检测、支持跨页 `LR` 与整页 `full` 裁切，知识点用 `concept_diagram.py` 自绘 flow/tree/compare/chain/timeline 五种解释性结构图（手机优先：竖排、宽 ≤1080px、节点 ≤12），再续接轨道 A 出卡；卡片校验含引用逐字核对、原文/解读分层 `layer`、`image_origin` 防自绘图冒充原图。还支持**公众号 / 微信文章 / 网页文章的解读层**（轨道 A 的 A2.5）：`fetch_web.py` 抓取时一并落元数据（作者 / 公众号 / 发布时间 / 原文地址 / 外链 / 推广信号 → `source/fetch.json`），`article_ocr.py` 补一图流长图文字，`article_init.py` 生成一页解读稿 + 分节精读骨架与事实/概念候选（`plan/claims.json`、`plan/concepts.json`），atoms 带 `layer`（原文/转述/我的判断）、`kpoint`（知识点类型）、`claim`（事实条目 id）、`image_origin=web`，`check_cards.py --profile article --claims --web-media-root` 校验解读结构与事实标注（**不联网核实**，只有「原文声称·未核实 / 内部矛盾 / 存疑 / OCR 待校对」四种状态），方法论见 `references/article-interpretation.md`。
---

# Anki 卡片生成

按用户本机 Anki 的真实格式出卡，先小样验证再批量，交付可直接双击导入的 `.apkg`。

## 目录约定

```bash
SKILL_DIR=~/.agents/skills/anki-card-generator      # 软链 → Doubao 运行副本 .user_skills/anki-card-generator
REPO=~/我的待办/Soft/anki笔记                         # 本机牌组仓库（权威源在 Soft/ 下）
OUT=<用户项目目录>/anki                              # 一次任务的产物落点

# 权威 git 仓库（含微信读书轨道 C 与全部最新脚本）：
#   ~/我的待办/Soft/anki笔记/20-脚本/skills/anki-card-generator
# 本机以仓库版为权威源；改完仓库版后同步到运行副本（~/.agents 软链穿透到同一目录）：
#   rsync -a --delete --exclude '.git' --exclude '__pycache__' --exclude '*.apkg' \
#     ~/我的待办/Soft/anki笔记/20-脚本/skills/anki-card-generator/ \
#     ~/Library/Application\ Support/DoubaoWork/Default/.doubaowork/agent_mode/workspace/.user_skills/anki-card-generator/
```

> 外置归档盘（如 `/Volumes/SanDis1TB/anki笔记`）是迁移快照，可能缺 `config.json` 与新脚本，**只能增量 `rsync` 本次改动文件，禁止 `--delete` 全量镜像**。

## 自更新（用户说「更新技能 / 有没有新版」）

版本源是仓库根的 `VERSION`，发布走 GitHub Release（推 `v<版本号>` tag 自动打包）。更新器就是本技能里的脚本：

```bash
python3 $SKILL_DIR/scripts/update_skill.py --check    # 只看：有新版退出码 10，已最新 11
python3 $SKILL_DIR/scripts/update_skill.py            # 有新版就装（自动备份，默认不删本地多出来的文件）
python3 $SKILL_DIR/scripts/update_skill.py --rollback # 装坏了退回上一份快照
```

- 先 `--check` 汇报「本地 x.y.z → 远端 a.b.c」，用户同意再执行更新；不要不问就改用户装好的目录。
- 国内网络下载卡住时加 `--mirror https://ghfast.top`；API 限流时加 `--token`（或 `GITHUB_TOKEN`）。
- 细节、参数表、发版流程见 `references/update.md`。**注意**：运行副本与仓库是两份，`update_skill.py` 更新的是它自己所在的那一份。

## 全局配置（本机默认）

技能根目录 `config.json` 是本机唯一的全局默认源，当前内容：

```json
{
  "default_style": "paper",
  "styles": ["classic", "paper", "cornell", "code", "dark"],
  "note": "优先级：命令行 --style > cards.json 的 style 字段 > 本文件的 default_style"
}
```

- **默认显示样式 = 纸张（paper）**：不传 `--style` 时，`plan_cards.py merge` 与
  `build_apkg.py` 都取 `config.json` 的 `default_style`（未配则回退 paper）。
- 改了 `default_style` 即改本机所有后续出卡的默认样式；单任务要临时换样式仍可用 `--style` 覆盖。
- `card_format.default_style()` 负责读取并校验取值，非法值一律回退 paper。

主要轨道与场景，先判断再动手：

| 轨道 | 何时用 | 产物 |
|---|---|---|
| **A. 文档拆点（默认）** | 给一篇文档/一个文件夹，要笔记 + 新卡 | 摄取报告 + 分批任务包 + cards.json + 康奈尔笔记 + Obsidian 双链 + apkg + 总表 |
| **A + 解读层（文章 / 公众号）** | 给公众号 / 微信文章 / 网页文章链接，要「解读这篇文章」而不是只拆点 | 元数据与溯源（`source/fetch.json`）+ 一页解读稿 + 分节精读 + 事实清单 / 概念表 + 带 `layer`/`kpoint`/`claim` 的卡 + apkg/总表（见 A0.5 / A2.5 与 `references/article-interpretation.md`） |
| **D. 代码工程解读** | 给一个真实项目/代码仓库目录，要业务模块精讲、承接二开、技术实现精讲或资产盘点 | code-map 侦察 + 解读笔记（含 file:line 证据）+ 模块拆套/子牌组 + 两字段卡 + apkg/总表（见下文「轨道 D」与 `references/code-interpretation.md`） |
| **E. 技能工程解读** | 给的是 skills 仓库、技能平台/方法库、命令+规则+知识库+安装器一体的仓库 | skill-map 侦察（frontmatter/包清单/安装链/风险）+ 分层与生命周期笔记 + 架构/时序图 + 45–60 张卡（见下文「轨道 E」与 `references/skill-interpretation.md`） |
| B. 仓库续写 | 框架/源码教学型代码走读、按技术栈成套出卡、并入 `10-牌组` 长期维护 | 固定 6 个子牌组、多笔记类型、分类目录、索引与体检（见第 6–12 节） |
| **C. 微信读书解读** | 用户说「读微信读书第 X 章 / 解读这本书 / 指定页，输出笔记和 Anki」 | 四入口取原文（笔记导出 / 截图包 / PDF / GUI 截图）+ 章节地图 + **书籍整体介绍（封面/评分/主要章节/阅读建议）** + 解读稿 + 书中图与自绘图 + **续接轨道 A 出卡** |

脚本一律用 `python3` 执行，依赖由脚本自行准备，不要手写 `PYTHONPATH` 或改系统 Python。

## 轨道 A：文档 → 笔记 → 卡片（六步，不可跳步）

用户给的是「文档」或「文件夹」时走这里。整套流程用几个脚本做确定性部分，语义拆点由你按分批任务包写。

### A0. 网页 / 公众号链接（脚本，可选但优先）

用户给的是 URL（公众号、知乎、博客、在线文档网页）时，**不要直接把 web_fetch 的文字存成 md**：公众号图片是 `data-src` 懒加载 + Referer 防盗链，纯文本抓取会丢掉全部配图，后面「按需配图」自然无图可配。

```bash
python3 $SKILL_DIR/scripts/fetch_web.py --url "<链接>" --out $OUT/source --name "<短名>"
```

产出 `<标题>.md` + `media/NN.jpg` + `fetch.json`：正文按 `01…` / `（一）…` / `一、…` / `第X章…` / `写在最后` 自动转成 `##` / `###`，图片按出现顺序落盘并写成 `![图NN](media/NN.jpg)`，外链保留成 `[文本](url)`。文件头用 `ingest_source.META_KEYS` 的键写元信息（`原文地址` / `作者` / `所属平台` / `导出时间`），`fetch.json` 另记作者、公众号、发布时间、平台判定（原创/转载/未声明）、正文 sha1、图片清单、外链清单与推广信号。随后把 `$OUT/source` 整个目录交给 A1，图片就会被正常抽取成「可配图」，元信息进 `manifest.json` 的 `files[].meta` 并拼进卡片出处。

- **抓取失败会显式报错（退出码 2）**：命中错误页特征（环境异常 / 内容已删除 / 参数错误等）且正文过短，或正文 <200 字且无配图时直接失败，不再产出半截 md。失败后再退回 `web_fetch` + 手工补图。
- **元数据抓不到就写「未获取」**：脚本打印 `meta:`（写出了哪些键）与 `meta_missing:`（缺作者 / 发布时间）。**不要凭语气猜作者或发布时间**，解读稿元信息条照实写「未获取」。
- **外链是作者依据**：正文里的 `[文本](url)` 与 `fetch.json.links` 要过一遍——指向论文 / 官方文档 / 仓库的是可追依据，指向课程 / 报名页的多半是推广。
- **推广信号只标记不删**：`promo_signals:` 打印命中条数（限时 / 报名 / 课程 / 咨询 / 加微信 / 扫码领 / 往期推荐），解读时按软文降权，推广段落不出卡。
- 同时打印 `headings: N`：**N=1 说明整篇只有一个大标题**，拆出来的卡 `source` 会全部一样、回查不到节；先看抓下来的 md，缺小节就在 md 里手工补 `##`，再走 A1（别让这个隐患留到出包）。
- **裸短句小标题**：很多公众号的小节标题没有编号、没有 markdown 标记，和正文一样都是一行（「OpenAI 开始认真卷 AI 的审美了」）。脚本会按形状找候选——自己 ≤26 字、无句号、后面紧跟一整段（≥30 字）正文——打印 `candidates: N` 与候选文本，**默认不改写**。核对确实是标题后，重跑加 `--promote-candidates` 自动转成 `##`，比手工补更快。候选里可能混进正文短句，转之前扫一眼。
- **非公众号站点（技术站/博客/文档站）**：页面没有 `#js_content`，直接取 `<body>` 会把导航条、目录树、推广位一起抓下来。脚本会按 `article|content-intro|doc-content|markdown|post-content` 等 class/id 找正文容器，取纯文本最长的一块（≥600 字才采用），并整行丢弃「一行就是一个链接」的导航/目录项。抓完看一眼 `images:` ——技术站的图常是 logo、二维码、广告封面，`images: 0` 反而说明正文干净。
- **代码块保真**：`<pre>` 会先抽成占位符，最后还原成 ``` 围栏（语言从 `lang`/`class` 推断）。旧版按行过滤会把单独一行 `}` 当残留标点删掉，导致抓下来的 Java/JS 代码缺花括号、直接不可用；现在缩进、空行、花括号都原样保留。
- **图片格式与体积**：公众号图 URL 常无后缀，脚本改为**先下载再按文件头嗅探**真实格式（GIF/PNG/JPEG/WebP），扩展名不再一律 `.jpg`；动图（GIF）只取首帧存静态图、宽 >1440 缩放、单张 >900KB 重编码 JPEG（q82→60 递减），每张处理都会打印一行说明。长图文常见 60MB+ 的动图包压到几 MB，Anki 渲染和 apkg 体积都正常。转换后的图**内容仍是首帧**，拆点时可正常 Read 复核。
- 公众号尾部固定模块（「预览时标签不可点」「不喜欢」「点赞三连」）与断掉的开标签会被丢弃，不必再手工清；文件头现在写的是 `> 原文地址：…` 这类 META_KEYS 键，会被 ingest 抽进元信息、**不再变成一个只有「来源」一行的碎块**。
- 装饰图（头像、二维码、公众号尾部 banner）也在 media 里，拆点时按 A3 的「不看图说不清」原则挑，不要全挂。

### A0.5. 一图流 / 长图文章补文字（脚本，命中才跑）

公众号「一图流」文章正文只有几行字、信息全在长图里，抓完没有可拆点的文字。先跑：

```bash
python3 $SKILL_DIR/scripts/article_ocr.py --source $OUT/source          # 加 --dry-run 只看会处理哪些图
```

- 触发条件（命中任一才跑，并打印原因）：正文有效字数 < `--chars-threshold`（默认 600）且图片 ≥3 张；存在高 > `--min-height`（默认 1600）的竖长图；存在「前后都没有正文」的孤立图片。不命中时直接退出，不生成文件。
- 复用 `weread_ocr.py` 的 macOS Vision 封装（不重复实现），跳过 <10KB 的小图（头像 / 二维码 / 分隔条）；产出 `source/<标题>-OCR补充.md`（保留图片引用，文字标「待人工校对」）与 `source/ocr-report.json`。
- **OCR 文本不是原文**：据此写的事实条目在 `plan/claims.json` 标 `status: "ocr"`，引用前必须对照原图；解读稿注明出处为 OCR。
- 没有 `swiftc` / 非 macOS 时打印降级提示并以退出码 3 结束（改用 Read 打开图人工读，或走外部 OCR 技能），**不静默失败**。

### A1. 摄取（脚本）

```bash
python3 $SKILL_DIR/scripts/ingest_source.py --in <文档或文件夹> --out $OUT/ingest
```

产出 `ingest/manifest.json`（每个文件的格式、字数、抽取方式、失败原因）、`ingest/chunks.json`（带 `id/heading/line_start/line_end` 的知识块）、`ingest/report.md`（人读清单）。

- 支持 `.md .txt .html .docx .doc .rtf .pdf .pptx .csv .xlsx`；docx/doc 走 `textutil`，PDF 需先装 `pypdf`（脚本会给命令）。
- 文件夹递归、按文件名自然排序、自动跳过 `.git/node_modules/figs` 之类噪声目录。
- 切块优先级：标题栈 → 代码块/表格独立成块 → 段落；短引导句自动并入其后的表格，纯元信息表（时间/作者/备注）直接丢弃。
- 报告里 `failed`/`skipped` 非空要当场处置，别把坏块带进拆点。
- 网页正文先走 A0 的 `fetch_web.py` 落成本地 md，再喂 A1；直接把网页文字粘成 md 会丢图。
- **图片会一起抽出来**：md/html 里引用的本地图、docx/pptx/pdf 的内嵌图，都落到 `ingest/media/`（命名 `文档key-原名`、按内容哈希去重），清单在 `manifest.json` 每个文件的 `media` 字段。

### A1.5 章节结构判定与子牌组建议（脚本，有目录/章节时必跑）

文档有目录、章节标题（`第X章`、`Chapter N`、多级 `heading`）时，先跑结构检测，再决定单牌组还是按章拆子牌组：

```bash
python3 $SKILL_DIR/scripts/plan_cards.py chapters \
  --chunks $OUT/ingest/chunks.json --out $OUT/plan
```

产出 `plan/chapters.json` / `chapters.md`，并在 stdout 给出 `recommend_subdeck` 与理由。判定口径（保守，防碎片）：

- 按标题栈第 N 级聚合（`--heading-level`，默认 1）；自动识别目录页（「目录/目次」标题，或 ≥5 行「章节名 + 页码/点引导线」），目录只作佐证。
- **建议拆**：实质章节（默认 ≥500 字）≥3 个，且其中 ≥60% 预估卡量（`字数/1000×3.5`）≥6 张。
- 不满足（短文、章节多但每章没几张卡）就保持单牌组；阈值可用 `--min-chapters` / `--min-cards` 调。
- **看 `deeper` 字段**：单篇长文（公众号/网页文章最常见）第 1 级往往只有文章标题，`chapter_count=1` 不代表没有章节。结果里会附「用 `--heading-level 2` 能看到 N 个小节」，长文要按节拆就先跑这一级再判断，别被 `chapter_count=1` 骗成单牌组。

**建议不等于自动拆**：把结论（几章、每章预估多少卡、是否建议）告诉用户并确认；用户同意后在 A4 的 merge 加 `--subdeck chapter`。用户明确说「按章节建子牌组」时可直接拆，但仍要在交付时说明牌组结构。

### A2. 分批（脚本）

```bash
python3 $SKILL_DIR/scripts/plan_cards.py split \
  --chunks $OUT/ingest/chunks.json --out $OUT/plan \
  --topic "<主题>" --per-1k 3-6 --max-cards 20 --budget-chars 12000

# 多页合抓（教程/站点、一次抓了十几页）：一页一批，别让一页的块被摊到两个 part
python3 $SKILL_DIR/scripts/plan_cards.py split \
  --chunks $OUT/ingest/chunks.json --out $OUT/plan --topic "<主题>" --by-page
```

**一页一批 vs 按字数切**：一次抓了多页教程，页面本身就是写作单元；按 `--budget-chars` 切会把「循环结构」这类页拆到不同 part，写卡时还得回去翻 `chunks.json`。页面数 ≤20、单页 ≤60 块时用 `--by-page`，part 编号与页序一一对应，`plan/part-XX.md` 直接当一页的写作包。

产出 `plan/part-01.md`（可直接照做的任务包：方法论摘要、本批题型配比、密度上限、输出 JSON 骨架、带 chunk_id 的原文、**本批可用配图清单**）、`part-01.json`（机器可读，含 `media` 列表）、`split-index.json`。

`part-XX.md` 就是你写卡的唯一依据：**只许用里面给出的原文**，不得引入外部知识。

### A2.5 解读层（文章 / 公众号要「解读」时必跑；纯拆点可跳过）

用户要的是「解读这篇文章」而不只是拆点时走这里。完整口径在 **`references/article-interpretation.md`**，执行前读一遍。

```bash
python3 $SKILL_DIR/scripts/article_init.py \
  --chunks $OUT/ingest/chunks.json --source $OUT/source --out $OUT [--title "<标题>"] [--heading-level 2]
```

产出（已存在的文件默认保留，`--force` 才重写；`使用说明.md` 永不覆盖）：

| 文件 | 内容 |
|---|---|
| `notes/解读-<标题>.md` | 一页解读稿骨架（十块）：元信息条 / 一句话主张 / 作者在反对什么 / 论证骨架 / 关键概念表 / 前提假设与边界 / 事实清单摘要 / 我的反驳与疑问 / 可行动清单 / 小节索引 |
| `notes/精读-<序号> <小节>.md` | 每小节一份（小节 >8 时按字数聚合成 ≤8 份，避免碎文件） |
| `plan/claims.candidates.json` | 事实候选：数字+单位 / 年份 / 「据…显示」/ 成对引号长句 / 外链，每条带 `chunk_id`，`status` 一律 `unverified` |
| `plan/concepts.candidates.json` | 术语候选（书名号 / 引号 / 英文大写词 / 「所谓 X」「X 是指」）+ `chunk_id` |
| `plan/claims.json` / `plan/concepts.json` | 空清单 + 字段说明；由你裁剪候选后填状态与定义 |

- **脚本只填事实线索**（元信息、小节名、字数、预估卡量、候选片段），判断一律留 `> 待确认`；写不出「一句话主张」就回读原文，不要用小节摘要凑。
- **事实核查不联网**：状态只有 `unverified`（原文声称·未核实）/ `self_contradict`（原文内部矛盾）/ `suspect`（存疑）/ `ocr`（OCR 待校对），**没有「已核实」这一档**；解读稿必须写明「未做外部核实」。
- `self_contradict` / `suspect` / `ocr` 的条目必须被处理：要么有卡引用它的 id，要么在 `addressed_in` 写清解读稿哪一节交代了它（否则 `check_cards` 报 `claim_unaddressed`）。
- 概念表做**单篇内对齐**（`obsidian_page` 填本次产出的概念页名）；不读用户既有 vault / Anki 库做跨篇查重。
- **解读不覆盖拆点**：拆点仍只许用 `part-XX.md` 的原文；你的判断落成 `layer=read/mine` 的独立卡或解读稿段落，**不得把作者原话改写成自己的判断**。
- 交付是**解读稿 + 卡片双交付**：解读稿与精读随 apkg / 卡片总表一起给用户，别只交卡。

### A3. 写 atoms（你来做，按批）

把 `atoms/part-01.json` 写回同目录，遵守 `references/note-methods.md` 的三条支柱：

- **原子化**：一张卡一个命题，20 秒能答完；禁止一卡三问。
- **线索化**：正面是能回答的问句（不是话题名）；背面 2–4 条可勾选判据。
- **可判据化**：数字、术语、命令必须能在原文找到；禁止「注意规范」「详见原文」。
- 一张卡综合了两个小节时，atoms 里写 `"chunks": ["…-0004","…-0005"]`，让 grounding 同时查这两块；只写 `chunk_id` 会把另一块的数字误判为「原文找不到」。
- **文章解读层的四个字段**（A2.5 跑过就写）：`"layer": "source|read|mine"`（原文 / 我的转述 / 我的判断）、`"kpoint"`（`claim` 主张 / `chain` 论证链 / `concept` 概念 / `case` 案例 / `premise` 前提假设 / `bound` 边界 / `def` 定义 / `mech` 机制 / `cmp` 对比 / `flow` 流程 / `num` 数值 / `pit` 易错 / `code` 代码）、`"claim": "C01"`（指向 `plan/claims.json`）、`"image_origin": "web|self"`。`merge` 会原样透传进 `cards.json`；不写这些字段的旧 atoms 产出与改动前逐字段一致。

七类知识点与对应问法、康奈尔三栏映射、正反例，全在 `references/note-methods.md`，写卡前读一遍。

**按需配图**（技术／教材类章节要主动提高比例，不是可省则省）：

- **配图比例目标 20–35%**：`check_cards.py` 默认下限 15%、上限 45%，低于下限报 `image_too_few`（说明原文里的图/表/代码块漏挂了），高于上限报 `image_too_many`（成图册）。章节笔记 0 配图通常就是漏挂，不要默认「纯文字就够」。
- 该配的：界面/布局、架构流程、状态变化、对比示意、报错截图、趋势图，**以及原文里的表格、公式块、关键代码段**（微信读书场景的图从 `pages/` 裁，见 C3.5；表格/代码优先重建成文本）。
- 纯定义、纯观点、纯阈值且原文确实无图的，不硬凑装饰图，也不找网图；**但「看图才懂」的机制/层级/对比/论证链可以自绘**（`concept_diagram.py`）。
- 图片只能来自 `part-XX.md` 的「本批可用配图」或原文已有图片；atoms 里写 `"image": "<路径>"` + `"image_caption": "这张图要看什么"`，图注要写清图里的步骤/维度/数值，别写「图片」「示意图」这类空话。
- 配图清单每行都带 **像素 / 体积 / 出现在哪些块 / 挂卡提示**（`800KB` 以上是大图、`1080×61` 这种超宽条幅多半是表头分割、`388×174` 多半是按钮截图），先按提示筛，再按「出现在哪个 chunk」对上原文上下文；清单上限 60 张，超过才折叠。
- 一图最多挂 **3 张卡** 且问法必须不同；超过会让 `check_cards.py` 报 `image_overused`（不做硬失败，但这就是图册化的信号）。
- 同一张图最多挂 **3 张卡**，且问法必须不同；一张图配五张卡就是图册，不是记忆卡。
- **章节配图用 `scripts/weread_figures.py`**（C3.5）：`--detect` 先找候选图区 → 人工复核 → `--apply` 按卡号写回 `image`/`image_caption`/`image_origin` → 输出 `figure-map.json` 与配图比例；知识点自绘图用 `concept_diagram.py`。
- **敏感图先筛**：儿童/学生正脸、身份证件、聊天记录里的手机号、家庭住址、成绩单，一律不挂卡；要用就裁到只剩界面/流程部分，或改用不含个人信息的架构图、示意图。
- 预览与出包同一套渲染：`build_preview.py` 会把 `image` 一起收进 HTML（`media` 字段会显示实际图片数），预览里看不到图就说明 `cards.json` 的 `image` 路径不对。

### A3.6 工程结构图（目录 / 模块 / 包结构，脚本）

代码工程、系统架构类笔记，原文往往没有图，但「目录怎么分、模块怎么层、包怎么组织」看图比读字快得多。用 `scripts/tree_diagram.py` 现画，默认 `paper` 配色与卡片同色系。

```bash
# ① 自动扫描目录树（src/main/java 这类外壳目录自动跳过，节点自动标 java N / N 项）
python3 scripts/tree_diagram.py --from-dir <工程根> --depth 2 \
  --out "$OUT/img/01-repo-tree.png" --title "code/ 13 个工程" --expand epoint-igs-web

# ② 声明式（模块分层、想把关键文件写进图里）
python3 scripts/tree_diagram.py --spec tree.json --out "$OUT/img/02-war-tree.png"

# ③ 画完挂卡（1-based 卡号，只改 image/image_caption，并回打印 image_ratio）
python3 scripts/tree_diagram.py --attach "$OUT/cards.json" --image img/02-war-tree.png \
  --cards 3,7 --caption "看三个分支与各自的职责"
```

- `tree.json` 结构：`{"title","theme","root":{"label","note","rows"},"nodes":[{"id","parent","label","note","rows"}]}`；`rows` 是「名称 + 弱化注释」两列，适合列关键文件。
- 参数：`--theme paper|classic|code`、`--rankdir LR|TB`、`--font`（中文方框时指定）、`--dpi`、`--mermaid`（另出 `.mmd` 贴文档）。
- **画完必须看图复核**：Read 打开 PNG（大图先 `sips -Z 900`），确认中文无方框、文字没被裁、父子关系一眼懂；节点数超 ~25 或高 > 3000 就拆图或降 `--depth`。
- 一张结构图最多挂 3 张卡，问法要不同（分几组 / 这层放什么 / 改动落在哪）；工程类笔记建议 2–3 张（总览 / 内部 / 包结构），正好把配图比例带到 20% 左右。
- 完整规则、schema、坑表见 `references/diagram-trees.md`。

### A3.7 示例代码卡（技术类精读必配）

语法、API、命令、正则这类文档，只写判据会退化成背诵条文：**每张卡尽量配一段 5–9 行的示例代码 + 行内注释 + `// 输出：`**。细则见 `references/example-code-cards.md`，硬要点：

- 代码写在 `back`（cloze 写 `extra`）里的 `<pre class="code">`，一卡只留一个代码框；不要再用 `<pre class="out">` 单独放结果（两个框手机上要来回滑）。
- 行数 ≤ **14**（目标 5–9）、单行 ≤ **76** 字符（手机 11.5px 下约 44 个 ASCII 字符一行）；行尾注释太长就换到上一行。
- 关键行带 `// 解释`；代码里有 `println/console.log/print` 就在末尾补 `// 输出：…`（多行用 `//      ` 续行，不写会变的「今天/当前时间」）。
- 代码必须**真跑**：单文件 demo 放 `demo/DNN_*.java`（或 `.py`），卡里的数值与真实输出一致；散在各卡的关键断言集中到一个 `demo/verify/` 程序里跑一遍。
- 纯文字卡批量补代码用脚本（幂等，可反复跑）：

```bash
python3 $SKILL_DIR/scripts/inline_code.py --cards $OUT/gen/cards.json --stats     # 盘点：覆盖率/注释率/输出率/最长行
python3 $SKILL_DIR/scripts/inline_code.py --cards $OUT/gen/cards.json --normalize # <pre class="out"> 并进代码块
python3 $SKILL_DIR/scripts/inline_code.py --cards $OUT/gen/cards.json --inject plan/codebank  # 外挂代码库按 front 灌入
```

- **420 字背面上限把代码文本也算进去了**：判据压到 2–3 条、代码 5–9 行，别靠删注释腾空间。
- 手机端渲染规则在 `styles/_align.css` 的「代码块：手机端可读」段（浅纸底、`white-space:pre` 长行块内横滑、行号 sticky 贴左、≤430px 降字号），
  改了这段 CSS 要 `anki_import.py --sync-styling` 推到已导入的模型（见 A7）。

### A4. 合并成笔记 + cards.json（脚本）

```bash
python3 $SKILL_DIR/scripts/plan_cards.py merge \
  --chunks $OUT/ingest/chunks.json --atoms $OUT/plan/atoms/part-*.json \
  --out $OUT --deck "<父牌组名>" --deck-id <稳定id> \
  --category "<默认分类>" --style paper \
  --type-mix "qa:65,cloze:25,judge:5,mcq:5" --notes both
# 章节检测建议拆、且用户确认后追加（默认 none=单牌组，旧行为不变）：
#   --subdeck chapter                 按标题栈第 1 级派生「父::01 章名」
#   --subdeck-level 2                 用第 2 级标题
#   --deck-template "{parent}::{idx:02d} {title}"
#   --subdeck-id-start 1800000000301  缺省 deck_id+100；已分配 id 以 gen/deck.json 为准
```

atoms 也可逐卡覆盖归属：`"deck": "父::指定子牌组全名"`（最高优先，短名自动挂父级），或 `"chapter": "第3章 xxx"`（按标题匹配）。前言、无标题块、匹配不到章节的卡**留父牌组且不写 `deck` 字段**。

产出：

| 文件 | 内容 |
|---|---|
| `gen/cards.json` | 出包用数据；`source` 已拼成「文件 §章节」，`category` 已归一 |
| `notes/康奈尔/<文档>.md` | 康奈尔三栏表（线索＝正面、笔记＝判据、总结＝一句话、行尾 K 编号） |
| `obsidian/source-<文档>.md` | 资料摘要页，卡按章节分组，`来源：[[…]]` 可回溯 |
| `obsidian/<概念>.md` | 概念页，frontmatter 带 `tags/type/source/created/category`，`> [!summary]` + 判据 + 关联 |
| `obsidian/index.snippet.md` / `log.snippet.md` | 贴进 vault 的索引与日志片段 |
| `plan/type-mix-report.json`、`plan/coverage.json` | 题型实际比例、章节覆盖率（哪些块没出卡）；拆子牌组时含 `cards_by_deck` |
| `gen/deck.json` | 拆子牌组时含 `subdecks`（稳定 id+全名）与 `cards_by_deck`，重跑 merge 复用旧 id |

- `--vault <vault路径/主题>` 时直接写进 Obsidian vault（先读该 vault 的 `index.md` 口径再落笔）。
- `concept` 填了才建概念页；`links` 里的目标必须真实存在或本次新建，别造空链。
- 覆盖率报告里 `uncovered` 是「这一节没出卡」，要么补卡要么在交付说明里写清为什么不值得出。
- **子牌组与 guid 红线（旧专题尤其注意）**：没有卡级 `deck` 字段时，guid 仍按顶层牌组名计算，旧包重导是更新；一旦把原来的单牌组专题改成 `父::章节` 子牌组，**牌组名变化会使 guid 变化、Anki 把它当新卡（旧卡仍留在原牌组，看起来像翻倍）**。新专题可直接按章拆；已导入过的旧专题要拆，先在 Anki 内用 `createDeck`+`changeDeck` 迁移卡片（或接受一次性重建并清理旧牌组），不要直接重导改名后的包。
- **A4.5 已导入牌组补一章，走 `append_chapter.py`，不要重跑 `merge`**：`merge` 按全部 atoms 重建 `gen/cards.json`（重写老卡、清空手挂配图、重排 kid）。补章用
  `append_chapter.py --cards gen/cards.json --chunks ingest/chunks.json --atoms plan/atoms/08-xxx.json --subdeck-name "<父牌组>::08 章名" --category "<父牌组>" --dry-run`：
  它只 merge 本章、**按正面归一化查重**（撞旧卡直接报出来并指向旧 `kid`，退出码 1）、kid 接着最大值续号、写盘前备份 `cards.before-append-<章>.json`。撞题就改正面，不要 `--allow-dup`（同一正面进 Anki 就是两张卡）。

### A5. 硬校验（脚本，不过不许出包）

```bash
python3 $SKILL_DIR/scripts/check_cards.py --cards $OUT/gen/cards.json --chunks $OUT/ingest/chunks.json
```

**文章解读层（A2.5 跑过）用 article 档**：

```bash
python3 $SKILL_DIR/scripts/check_cards.py --cards $OUT/gen/cards.json \
  --chunks $OUT/ingest/chunks.json --profile article \
  --quote-source $OUT/source --claims $OUT/plan/claims.json --web-media-root $OUT/source/media
```

article 档在十项之外另查：配图比例 20–45%、术语 grounding 放宽（同 book）、**缺 `layer` 是硬错误**、`kpoint_missing` / `kpoint_invalid`、`kpoint_structure`（全篇缺主张卡或缺前提假设 / 边界卡 → 摘抄式解读）、`layer_ratio_low`（转述 + 我的判断 <15%）、`claim_unknown`（硬错误，id 不在清单）、`claim_unmarked`（卡背有数字却没标 claim）、`claim_status_invalid`（状态不在四种之内——本流程没有「已核实」）、`claim_unaddressed`（矛盾 / 存疑 / OCR 条目没被处理）、`image_origin_web_missing`（`image_origin=web` 的图不在原文媒体目录）。结果 JSON 多 `kpoints` / `layers` / `claims` 三段。**新参数与 article 档不传时，行为与旧版完全一致**，历史包不受影响。

查十项：结构字段、原子性（正面多问/过长）、可答性（背面是否给了判据）、空话、近似重复、出处、grounding（数字/术语能在原文找到，支持 `chunks` 多块联合）、题型规则（cloze 恰好 1 空、judge 有「答案：」、mcq 有 `答案：` 且干扰项有错因）、信息条、覆盖率；另查 `type_mix_off`（实际题型偏离目标 >12pp）。生成时间由 merge 自动写入每张卡，不再逐卡报警。多子牌组时另查：卡级 `deck` 必须在顶层 `decks` 清单或等于父牌组（`deck_not_declared`，硬错误）、子牌组建议 `::` 分层；总量 ≥20 时某子牌组仅 1–3 张给 `subdeck_too_fragmented` 警告（建议并回上一级，不阻断）。结果里的 `decks.cards_by_deck` 是各牌组张数（父级无 `deck` 字段的卡计入父名）。代码解读轨道可加 `--code-root <工程根> --code-map gen/code-map.json`：校验卡 `source`/`refs` 里的代码文件真实存在（`code_source_missing`、行号越界 `code_line_out_of_range`，均为警告），并按模块统计溯源卡数，对建议覆盖却 0 卡的模块报 `module_no_cards`；结果在 `code` 字段。`problems` 非空即退出码 1，修完再跑。

**内嵌示例代码**（知识卡里的 `<pre class="code">`，不是 `type=code`）另有一套检查，全部落在 `warnings`、不阻断：`code_inline_wide`（单行 >76 字符，手机上折成两行）、`code_inline_too_long`（>14 行）、`code_no_annotation`（一句注释都没有）、`code_no_output`（有 `println/console.log` 但既没写 `// 输出：`、判据里也没提输出）、`code_out_legacy`（残留 `<pre class="out">`）、`code_multi_block`（一卡多个代码框）、`code_brace_unbalanced`（花括号不配对，多半是抄漏的残码）。结果 JSON 多 `inline_code` 段：`coverage / annotation_rate / output_rate / avg_lines / max_line`，技术类精读的 `coverage` 应该接近 100%。

### A6. 出包 + 预览 + 交付（脚本）

```bash
python3 $SKILL_DIR/scripts/build_apkg.py --cards $OUT/gen/cards.json --out $OUT/<牌组>.apkg --style paper
python3 $SKILL_DIR/scripts/verify_apkg.py --apkg $OUT/<牌组>.apkg --expect-cards <张数> --deck "<父牌组名>"   # 出包体检，不过不许交付
# 多子牌组包可加：--expect-deck-count <父+子总数>；--deck 传父名时按前缀匹配其全部 :: 子牌组
python3 $SKILL_DIR/scripts/build_preview.py --cards $OUT/gen/cards.json --out $OUT/卡片总表 --style all
```

`verify_apkg.py` 是出包后的硬闸门：查包结构、Default 残留、牌组层级完整（父牌组缺失会让 Anki 主界面整支不显示）、卡片数、模型字段、媒体清单与绝对路径。退出码 1 表示有问题，修完再交付。`--deck` 支持前缀：传父牌组名时，包内所有 `父::子` 都算匹配（结果 `deck_match=prefix`）；传完整子牌组名且包内仅一个承载牌组时为精确匹配。新版 `build_apkg.py` 按卡级 `deck` 路由到多个 deck（未声明的牌组用稳定 hash id 自动注册），自动为每个 `::` 牌组补建父级，返回 `cards_by_deck`、`parent_decks_added` 与 `missing_parent_decks`；只删除 genanki 的 id=1/Default，不会再误删多子牌组。

`build_preview.py` 在检测到多张不同卡级 `deck` 时，筛选 chips 自动改为按子牌组叶子名聚合、卡片顶部显示完整 `父::章` 路径，Markdown 总表也按章分组并标注每卡牌组；单牌组保持原 `group` 分组不变。预览 HTML 与五套样式页都带 `viewport-fit=cover`，手机浏览器直接打开即可滑动看宽表、点大图。

- `build_apkg.py` 按 `type` 路由模型：qa/judge/mcq/code/img 走两字段问答模型，cloze 走 CLOZE 模型；再把 `category/date/source` 渲成背面底部 `div.meta` 信息条。
- 任意题型都能带 `image`（**含 `cloze`**，其图渲染到 `Extra` 答案面，不干扰挖空题干）：渲染成 `.figure`（图 + 图注），自动进包、改名为包内哈希名；模板自带点击放大脚本（点图全屏、再点或 Esc 还原）。
- `build_apkg.py` 出包时自动把 `styles/_align.css` 拼到模型 CSS 末尾；`card_format.py` 负责 `basic/vocab` 题型归一、术语卡字段转换与编号答案逐行。历史包迁移可把旧 apkg 的 guid 写进 `cards.json` 的 `guid` 字段，重导即为更新而非新增。
- `--style` 选显示样式；`build_preview.py --style all` 额外产出 5 个 `卡片总表-style-<key>.html`，先让用户挑样式再定稿。预览会渲染 `image`（`.figure` + 图注），并把图片复制到 HTML 同目录，`media` 数应等于配图卡数。
- 交付四件：`<牌组>.apkg`（双击导入）、`<牌组>.tsv`（并进既有类型时用）、`卡片总表.html`（先看再导）、`卡片总表.md`（归档）；轨道 A 额外给康奈尔笔记与 Obsidian 目录。
- **手机宽度机检**（技术类、带代码/宽表/长链接的牌组建议每轮都跑）：

```bash
python3 $SKILL_DIR/scripts/mobile_check.py --cards $OUT/gen/cards.json --out $OUT/手机预览.png
```

  按 390px 宽的容器逐卡渲染（用本机 Chrome/Edge 无头模式），**连 `type: code` 的 `code` 字段一起渲染**。退出码 1 = 有卡撑出屏幕，或代码块内容更宽但 `overflow-x` 是 hidden/clip（被裁切、滑不动）；`overflow` / `code_clipped` 里带卡号与宽度。`pre_scroll` 是设计内的块内横滑（行号 sticky 贴左），只记录不判失败。没装浏览器时输出 `skipped`、不阻断。
- 首次合作先出 3–5 张让用户确认口径（题型配比、样式、文案风格），确认后再跑全量。

### A7. 直接导入本机 Anki（可选，需用户同意）

用户说「直接导进 Anki / 别让我手点」时走这里，脚本是 `scripts/anki_import.py`（走 AnkiConnect，127.0.0.1:8765）。

**导入前先对账牌组名**（尤其接手别人的牌组、或历史上改过名）：`python3 $SKILL_DIR/scripts/deck_align.py --cards $OUT/gen/cards.json --deck "<父牌组>"`，退出码 0 = 声明牌组都在、父名无漂移、正面无重复；1 = 有漂移/重复（会给出 Anki 里的真实父名）；2 = 连不上。**漂移要改 `cards.json` 去对齐 Anki，绝不在 Anki 里改名对齐 JSON**——父名一改，guid 全变，重导就翻倍。

```bash
python3 $SKILL_DIR/scripts/anki_import.py --ping          # 探测：Anki 是否在跑、插件是否就绪
python3 $SKILL_DIR/scripts/anki_import.py --import $OUT/<牌组>.apkg \
  --deck "<牌组名>" --expect <张数>                       # 导入 + 张数/层级校验 + 内容级校验
python3 $SKILL_DIR/scripts/anki_import.py --apkg $OUT/<牌组>.apkg \
  --check-only --deck "<牌组名>" --expect <张数>           # 不导入，只复核已导入牌组的内容
python3 $SKILL_DIR/scripts/anki_import.py --import $OUT/<牌组>.apkg \
  --deck "<牌组名>" --expect <张数> --sync-styling         # 把当前 _align.css 推到同名模型（旧版会被替换）
python3 $SKILL_DIR/scripts/anki_import.py --apkg $OUT/<牌组>.apkg \
  --sync-styling --dry-run                                # 只报告哪些模型的共享规范落后，不写 Anki
```

**张数对 ≠ 内容对**：`--import` 默认跑内容级校验（`--no-content-check` 可关），退出码 5 表示内容不符。校验项：包内每条笔记字段与本机逐条比对（防「包导进去了但界面还是旧内容」）、模型 CSS 是否含 `全局共享排版规范`、实际渲染卡片的 CSS、`.figure`/`.enum-item` 标记、图片引用是否落到 `collection.media`、字段里有无绝对路径。只用 `getDeckStats` 查张数会漏掉这些最隐蔽的故障。

三种探测结果对应三种动作：

| `--ping` 结果 | 动作 |
|---|---|
| `ok: true` | 直接 `--import` |
| `addon_installed: false` | **先问用户**要不要装 AnkiConnect（一次安装、长期可用）；同意后 `--install-addon --launch`，不同意就只交付 apkg |
| 插件已装但连不上 | Anki 没开或装了没重启：`open -a Anki`，等 5–10 秒再 ping；仍失败就让用户完整退出 Anki 再打开 |

硬规则：

- **牌组名必须用 `::` 分层**（`主题::子牌组`），不要用 `>`、`/`、`-`，否则 Anki 里不是层级而是普通字符。多子牌组包导入后，`--deck "<父牌组>" --expect <总数>` 即可：Anki 查询 `deck:"父"` 天然包含全部 `::` 子牌组（`findCards` 计数），内容级校验同样按父名覆盖子级；`getDeckStats` 只统计父牌组自身的直接卡，不能用它的 `total_in_deck` 当总数。
- 退出码：**2** 连不上 / **3** 导入失败 / **4** 张数或牌组层级不符 / **5** 内容级不符。`--expect` 不符时先查是不是牌组名不一致导致进错牌组，或重复导入了两套。
- 稳定 guid = 牌组名 + 正面文本：同一 `deck_id` 重复导入是**更新字段**，不会翻倍；改了牌组名会被当成新卡，改名要在 Anki 里改牌组（`createDeck` + `changeDeck` + `deleteDecks`），别重出包。重制包（补配图、改排版）后重导是安全的，但**重导完仍要跑一次 `--check-only`**，确认字段真的被更新（`fields_missing_in_anki` 必须为 0）。
- **本机同名的旧模型不会被 apkg 自动覆盖 CSS**：Anki 导入遇到同 id 模型时可能保留旧样式，导致「新包进去了，卡片还是居中、编号挤成一团、代码块还是深底或被裁切、不能横滑」。内容级校验会检查 `modelStyling` 与 `cardsInfo.css` 是否含 `全局共享排版规范`，并给出 `shared_version`（`current` / `stale` / `missing`）；`stale` 或 `missing` 就加 `--sync-styling`——它把 `styles/_align.css` **整段替换**到同名模型（样式自身的自定义 CSS 保持不动），所以 `_align.css` 升级（断词、代码块横滑、安全区）后已导入的模型也能拿到新规则，不再是「有标记就跳过」。先 `--dry-run` 看清单再真推。
- **图片是否落地要看 `collection.media`**：`verify_apkg.py` 只证明图在包里，导入后还要确认 `<img src>` 引用的文件在 `getMediaDirPath` 目录下，否则是破图。
- **新牌组用 `::` 分层时，出包前必须让父牌组也作为独立 deck 存在**。genanki 只写完整名 `本体论笔记::第3章 …`，Anki 导入后 decks 表里只有子级、没有父级，主界面牌组树因此**整支不显示**（AnkiConnect 却能查到全部卡片，极易误判为导入失败）。出包后调一次 `createDeck("父牌组名")` 补建即可；`check_cards`/`anki_import.py` 的 `--expect` 通过不代表界面可见，导入后要再确认父级在 `deckNames` 里。
- 装插件是对用户环境的**持久改动**，必须显式征得同意；未同意只交付 apkg + 一句「双击导入」。
- 导入不写用户的 `collection.anki2` 本体，也不用关 Anki；导完提醒一句「要上 AnkiWeb 就点同步」。

## 轨道 C：微信读书 → 解读 → Anki（GUI 截图入口仅 macOS）

用户给出微信读书截图，或说「读取微信读书第 X 章」「解读这本书」「从第 N 页到 M 页，输出笔记和 Anki」时走这里。**先选入口，再动手**——不要把 GUI 操作客户端当成唯一路径。

### C0. 选入口与合规口径

| 入口 | 素材 | 动作 |
|---|---|---|
| **A 笔记导出（默认）** | 微信读书「笔记 / 划线 / 想法」导出 txt / md | `weread_notes.py` → `source/<书名>.md` + `.book.json` → 直接 A1 |
| **B 截图包** | 已有 `pages/page_*.png`（用户自己截的也算） | 跳过 C1，从 C2 开始 |
| **C PDF / EPUB** | 用户自有文件 | 走 A1 `ingest_source.py`，不碰采集脚本 |
| **D GUI 逐屏截图（兜底）** | 客户端已打开、屏幕录制与辅助功能已授权 | C1 `weread_capture.py`；环境不支持时立刻改走 A/B/C，不要反复重试 |

合规红线（写进交付说明）：

- 解读以**转述 + 短引用**为主，每张卡最多 1 处直接引用、≤80 字；原文归档只在本机，不整章外发、不进公开文档；
- 卡片 `layer` 标 `source`（原文）/ `read`（我的转述）/ `mine`（我的判断），不得把解读写成作者原话。

入口 A 的命令：

```bash
python3 $SKILL_DIR/scripts/weread_notes.py \
  --in <导出的txt或目录> --book "<书名>" --out "$OUT"
# 产出 source/<书名>.md（划线用引用块、想法标「我的批注」、保留页码）
# 与 source/<书名>.book.json（章 → 划线/想法 → 预估卡量）
```

### C0.5. 章节地图（推荐，解决"盲截"）

```bash
# 从笔记导出建图
python3 $SKILL_DIR/scripts/weread_map.py --notes "$OUT/source/<书名>.book.json" --out "$OUT"
# 或从已有正文/OCR 的 chunks 建图
python3 $SKILL_DIR/scripts/weread_map.py --chunks "$OUT/ingest/chunks.json" --book "<书名>" --out "$OUT"
# 第二次读同一本书：按章名合并，保留进度状态
python3 $SKILL_DIR/scripts/weread_map.py --notes ... --out "$OUT" --merge "$OUT/book-map.json" --set-status 3=已出卡
```

产出 `book-map.json` / `book-map.md`：章 → 页范围 / 屏数 / 预估卡量 / 状态。

- **主键是「章序号 + 章名」，页码只作辅助**：微信读书页码会随字号/窗口整体漂移（同书第 3 章 54–84、第 4 章 79–98 就重叠过），换一次窗口页码全变。
- 合并时页码不同只告警、不覆盖；`source` 统一写 `书名 §03 章名 §3.2 小节（p.56）`，页码缺失可省略，不得编造。

### C0.6. 书籍整体介绍（全书层第 0 块，交付最前）

用户要「解读这本书」时，交付里先给这本书是什么：**封面、评分（微信读书推荐值）、主要章节、阅读建议**，再进一句话主张与论证骨架。方法论见 `references/weread-interpretation.md` 第九节，模板 `templates/书籍介绍.md`。

```bash
# 有封面/详情页截图时先认书（OCR 出书名/作者/字数/推荐值/点评人数）
python3 $SKILL_DIR/scripts/weread_cover.py --image cover.png --json > "$OUT/book-cover.json"
# 生成骨架：元信息优先级 CLI > 截图 OCR > 笔记导出 meta；封面取 --cover 或 pages/ 第一屏裁切；缺的写「未获取」
python3 $SKILL_DIR/scripts/weread_intro.py --out "$OUT" --book "<书名>" \
  [--cover cover.png] [--cover-from-pages "$OUT/pages"] [--notes-json "$OUT/source/<书名>.book.json"]
# 补全「这本书讲什么」「阅读建议」后校验（退出码 1 = 占位符没清 / 建议没落到章号 / 评分换算越界 / 封面文件缺失）
python3 $SKILL_DIR/scripts/weread_intro.py --check "$OUT/notes/书籍介绍.md"
```

- 产出：`book-intro.json`（字段值 + 来源、封面、章节、重点章候选）+ `notes/书籍介绍.md`（封面 / 基本信息表 / 这本书讲什么 / 主要章节 / 阅读建议 / 数据来源）。
- **不编造**：评分只写微信读书推荐值原值（如 `80.4%（42 人点评）`），不换算 10 分制、不抓豆瓣；没封面就明示「封面：未获取」，不用网图或 AI 图冒充；缺字段一律「未获取」。
- **阅读建议要落地**：先读 / 精读 / 可略读 / 配速 / 怎么配合卡片复习 / 读前先问六项，其中先读、精读、可略读至少两项点名具体章号；配速数字来自本次章节地图。
- `notes/解读-<书名>.md` 文首嵌一段「书籍整体介绍」摘要（封面图 + 名片表 + 2–3 句阅读建议 + 指向 `notes/书籍介绍.md`），见 `templates/解读笔记.md`；`--check` 不过不交付。

### C1. 逐屏截图（仅入口 D）

```bash
python3 -c "import Quartz, AppKit, PIL; print('gui deps ok')"   # 缺依赖按报错安装 pyobjc / Pillow
python3 $SKILL_DIR/scripts/weread_capture.py --start 54 --screens 16 \
  --out "$OUT/pages" --delay 0.55 [--mode single] [--resume]
```

- 从用户截图或桌面控制能力读取当前页码，确认起始**双页屏**（如 `54/55` 写作 `--start 54`）；单页/滚动模式加 `--mode single`。
- `--dry-run` 先确认页码换算；`--resume` 跳过已存在的截图（要求窗口仍停在 `--start` 那一屏），中途被打断不必整章重截。
- 一章 = 若干双页屏，方向键一次翻一屏；当前不在章节扉页时用 `--rewind N` 回翻。
- 缺省自动探测窗口 id；失败时传 `--window-id`。`--crop auto` 自动去黑边；深色主题或切错时显式 `--crop x,y,w,h`。
- `capture.json` 会记录每屏 `ahash`；相邻两屏画面完全相同会告警「翻页可能没生效」。
- 文件名中的页码是**预期值**，必须用 C2 复核，禁止只看拼图缩略图判定章节边界。

### C2. 拆分 / OCR / 页码复核 / 汇总

```bash
python3 $SKILL_DIR/scripts/weread_pipeline.py all --workdir "$OUT" [--clean] [--strict]
```

产出 `text/`（拆开的单页）、`text2/`（增强图）、`text/*.txt`（OCR 文本）、`page-map.json`（页码复核）、`all_raw.txt`（按页汇总）、`contact_sheet.png`（快速浏览）。

- 拆分默认 `--split-mode gutter`（找中缝，避免正文贴缝被切半字）；单页模式用 `--split-mode single`。
- **页码判定以 `page-map.json` 为准**，口径已收紧：左页码要在左半页底部条、右页码在右半页，或整屏出现成对的 `N/N+1`；出现别的页码对记 `mismatch_pairs`。`ok=false` 时用增强截图人工复核；`--strict` 直接退出码 2 阻断后续。
- 扉页右半无页码且 OCR 到章标题属正常（`right_absent_chapter_title=true`）；全书总页数不一致会额外告警（混入别的书/版本）。
- 重跑前加 `--clean`（或手工 `rm -rf text text2 all_raw.txt`），否则旧页文本会残留。
- 缩略图曾把 `82/83` 肉眼误读为 `92/93`，多截 11 张越界图——不要重复这个错误。

### C3. 整理原文 Markdown

- 阅读 `all_raw.txt`，按小节还原结构；表格、代码块对照原截图重建，不照抄错位 OCR。
- 逐节嵌入截图 `![第 X-Y 页 …](pages/page_XXX-YYY.png)`，并逐个校验引用文件存在。
- 人工校对行尾断字、形近字、专有名词；图片与代码以原截图为准。
- 清理 `text/`、`text2/`、`all_raw.txt` 与临时 png，保留 `pages/` 和 `page-map.json`。
- 立即把生成的 Markdown 作为 A1 输入，按 A1→A7 出卡并交付；牌组名沿用 `本体论笔记::第X章 <章节名>` 这类 `::` 分层格式。

### C3.5. 配图：书中图重排 + 知识点自绘图

章节里的图/表/代码块不挂到卡片，Anki 就只剩纯文字；整屏截图直接挂也不行（字太小、大半是无关正文）。

**① 书中图——先检测，再裁切**

```bash
# 自动找候选图区（OCR 文本框当掩膜，剩下的连通墨迹才是图）
python3 $SKILL_DIR/scripts/weread_figures.py --detect --workdir "$OUT"
# 看 figs/_review/candidates.png 后，把要用的条目整理成 figures.json
python3 $SKILL_DIR/scripts/weread_figures.py --spec "$OUT/figures.json" --preview
python3 $SKILL_DIR/scripts/weread_figures.py --spec "$OUT/figures.json" --apply
```

- `half` 支持 `L / R / LR / full`：跨中缝的流程图用 `LR`（左右半页同 y 区间拼接），整页图版用 `full`；`box` 用相对比例。
- 裁图只留「图本身 + 图注」；**表格 / 代码块不截图**，优先按 OCR + 原图重建成卡内 HTML 表格 / 代码块（手机可横滑、可搜索、可复制）。
- 裁后宽 <800px 会标 `low_res` 并自动放大：应放大窗口字号重截该屏，不要硬用糊图。
- `--apply` 默认**保留**卡片已有配图（自绘图/结构图不会被抹掉），先写 `cards.pre-figures.json` 备份；整批替换必须显式 `--replace`；卡号越界直接退出、不落盘。
- 图注写「看什么」，别写「示意图」；同一张图最多挂 3 张卡且问法不同。

**② 自绘图——书中没有、但看图才懂**

```bash
python3 $SKILL_DIR/scripts/concept_diagram.py --spec "$OUT/figs/rag-flow.json" \
  --out "$OUT/figs/自绘-rag四段.png"
python3 $SKILL_DIR/scripts/concept_diagram.py --spec "$OUT/figs/rag-flow.json" \
  --out "$OUT/figs/自绘-rag四段.png" --attach "$OUT/gen/cards.json" --cards 3,7 \
  --caption "自绘：四段流程，先看箭头再看第二步输入"
```

五种图型：`flow`（机制/步骤）、`tree`（分类/层级）、`compare`（首列「维度」+ 最多 3 列对照，否则 ≤3 列）、`chain`（论证链，反驳边红色虚线）、`timeline`（演化）。

- `--spec` 只在渲图时必填；只把已画好的图挂到卡上时，`--attach cards.json --image <路径> --cards 3,7` 即可，路径先按 cards.json 目录找、再按当前目录找，写回时统一存相对路径。
- `tree` 的节点不要写 `"parent": "root"`：脚本已把它并入隐式根，但直接省略 `parent` 更稳（写错成别的字符串会多画一个孤立节点）。

- 手机优先：竖排、宽 ≤1080px（不足 900px 自动提 dpi）、节点 ≤12、标题 ≤14 字、边标签 ≤10 字；脚本会自检告警。
- 折行只切中文，不切 ASCII 标识符：`RuntimeException`、`InputStreamReader` 这类长名字整体换行，宁可某行略超也不出现 `RuntimeExcepti on`。
- **生成后必须打开图复核**：中文无方框、文字没被裁、箭头关系一眼懂；超宽就拆图。
- 卡片写 `image_origin`：`book`（书中裁图）/ `self`（自绘）/ `code`（工程结构图）/ `web`（网页·公众号原文配图）；自绘图图注以「自绘：」开头，不得冒充原书插图。
- 口径与失败模式见 `references/weread-interpretation.md`。

### C4. 解读笔记（全书 + 章节）

用 `templates/解读笔记.md` 与 `templates/章节精读.md`：

- 全书第 0 块：书籍整体介绍（C0.6 产出的 `notes/书籍介绍.md`：封面、评分、主要章节、阅读建议），解读稿文首嵌摘要；
- 全书一页：一句话主张、作者在反对什么、三条主线、论证骨架（前提/结论/最脆一环）、我的反驳；
- 每章一篇：主线句、3–8 条关键命题、≤3 段原文摘录、图解、我的批注、本章判据表；
- 六类解读知识点（主张 / 论证链 / 概念 / 案例 / 前提假设 / 边界反例）与问法见 `references/weread-interpretation.md`；
- 每章至少 1 张图（书中裁图或自绘），配图比例 25–40%。

出卡时：

```bash
python3 $SKILL_DIR/scripts/check_cards.py --cards "$OUT/gen/cards.json" \
  --chunks "$OUT/ingest/chunks.json" --profile book \
  --quote-source "$OUT/source"
```

- `--profile book`：配图下限 20%、上限 50%；`--quote-source` 校验卡内引用逐字可查（`quote_not_verbatim` / `quote_too_long`）；`image_origin` 与 `figure-map.json` 交叉校验。
- A1–A7、guid 规则、子牌组策略完全不变。

## 题型配比与显示样式

### 题型

| 题型 | `type` | 模型 | 默认占比 | 什么时候用 |
|---|---|---|---|---|
| 问答 | `qa` | 两字段 | **65%** | 主力。定义、机制、因果、流程、对比、坑 |
| 填空 | `cloze` | CLOZE | 25% | 原文有精确术语/数字/命令，挖 1 空最省事 |
| 判断 | `judge` | 两字段 | 5% | 常见误解，正面一句陈述，背面「答案：正确/错误」+ 错在哪 |
| 选择 | `mcq` | 两字段 | 5% | 易混概念，需 3 个真实干扰项，背面逐项写错因 |

- 比例是**上限指引**，内容不支持就少出，绝不凑数；凑不出 3 个真实干扰项的选择题降级成问答。
- 首次合作可以问用户偏好（「问答为主 65/25/5/5，还是要更多填空？」），用户没表态就用默认。
- 实际比例写进 `type-mix-report.json`，交付时把偏差说清楚（样本小于 20 张时偏差属正常）。

### 显示样式（5 套内置）

| key | 风格 | 适合 |
|---|---|---|
| `classic` | 清爽学术，深蓝标题 + 浅灰判据块 | 通用 |
| `paper` | 暖纸底 + 左侧竖线 + 衬线 | **本机全局默认**（config.json），阅读型、人文类 |
| `cornell` | 康奈尔三区（线索/笔记/总结） | 教学、课堂笔记 |
| `code` | 深色 `#0d1117` + 荧光绿代码 | 技术、代码精讲 |
| `dark` | 深灰大字距 | 夜间、手机刷卡 |

手机端排版固定三条口径：题型提示缩小并**与题干左对齐单独一行**，不挤占题干；题干加粗放大、答案行距加大；分类/生成时间/来源压成浅灰虚线信息条，退到视觉末位。所有样式共用同一条信息条：

```html
<div class="meta"><span class="cat">分类：…</span><span class="date">生成：YYYY-MM-DD HH:MM</span><span class="src">来源：…</span></div>
```

三要素必填且顺序固定：**分类 → 生成日期（到分钟）→ 来源（文件 §章节）**。这是用户固定要求，`check_cards.py` 会拦缺失。

### 固定排版规范（用户要求，五套样式共用）

由 `styles/_align.css` + `scripts/card_format.py` 统一实现，`build_apkg.py` 出包与 `build_preview.py` 预览都自动加载，做到「预览即所得」：

- **问题与答案默认左对齐、靠左显示**。`.card/.q/.front/.a/.back` 全部 `text-align:left !important`，并用 `.card > *{margin-left:0;margin-right:auto}` 压住旧模板的 `margin:0 auto` 居中。旧包里写死的 `text-align:center` 导入后也不会再居中。
- **答案里的编号按序号一行一条**：`card_format.normalize_answer()` 把 `①…；②…；③…` 拆成 `.enum-item`（编号用 `.enum-mark` 着色），编号后的总结句落到 `.enum-tail`；已是 `<ul>/<li>` 的答案保持原样但统一左对齐。
- **配图靠左**：`.figure` 左对齐；`cloze` 卡的 `image` 渲染到 `Extra`（答案面），其他题型渲染到正面。
- **手机阅读不横向溢出**（`_align.css` 全局，五套样式共用）：长 URL/英文串 `overflow-wrap:anywhere` 自动断行；宽表格与代码块在卡内横向滑动（`display:block;overflow-x:auto`），不把整页撑宽、不把字号压成蚂蚁；图片/视频/ SVG 不超过卡宽，超宽截图可横滑查看；点图放大上限提到 `96vw/92vh`（密字截图尽量占满屏）；`≤480px` 时按刘海/手势条加 `env(safe-area-inset-*)` 安全区、表格字号与内边距收紧。预览 HTML 同样带 viewport 与手机头部（搜索框 16px 防 iOS 自动放大）。
- **代码示例卡**（`type: code` + `code`/`code_ref`/`code_notes`）：`card_format.render_code_block()` 统一渲染带行号的 `pre.code`（行号槽 sticky、长行横滑、`⋮` 标省略），注释渲染到答案面 `.codenotes`；一卡 ≤18 行、单行 ≤72 字符、`code_ref` 必须能在源码逐字命中（`check_cards` 拦 `code_snippet_mismatch`）。写法见 `references/code-cards.md`。
- 换样式只换 CSS 与模板，这套规范始终拼在末尾，不会被五套样式覆盖；不要在字段里再手写 `text-align` / `align="center"`。

## 轨道 D：代码工程解读 → 解读笔记 + Anki

给的是**真实业务工程/多模块仓库目录**、诉求是「解读这个项目、业务模块精讲、快速承接二开、技术实现盘点」时走这里。完整方法论（D0–D7、读码路径、拆套阈值、atoms 写法、维护更新）在 **`references/code-interpretation.md`**，执行前读一遍。与轨道 B 的分工：框架教学型、要固定六段式结构的代码走读用 B；业务工程的模块/链路/数据/接口/坑与可维护解读笔记用 D。

**解读范围不止业务链路**：固定覆盖六段生命周期——① 目录结构与职责（含图）② 环境搭建要求 ③ 开发与调试 ④ 构建与部署 ⑤ 测试与验收 ⑥ 变更维护；每段 3–8 张卡，见 `references/code-interpretation.md` 的 D1.2。

最小流程：

```bash
# 1) 侦察：构建形态、模块规模、接口/表/任务/页面线索 + 目录骨架 + 构建/测试/部署/端口线索
python3 $SKILL_DIR/scripts/code_scan.py --root /path/to/repo --theme "<主题>"
#    默认产物在 <root>/anki/<主题>/gen/code-map.{json,md}，可用 --out 改
#    工作空间根下套着示例工程时：--only "模块A,模块B,scripts,docs" 只扫本次交付范围

# 2) 生成解读笔记骨架（business 默认；另有 tech/inventory）
python3 $SKILL_DIR/scripts/interpret_init.py --root /path/to/repo --theme "<主题>" \
  --mode business --code-map <主题目录>/gen/code-map.json
#    已存在的笔记默认保留，--force 才重写；使用说明.md 永不覆盖
#    骨架含：目录结构与职责、环境搭建/构建/部署、开发与调试、工程生命周期管理

# 2.5) 目录结构图：重点模块展开两层，节点 ≤12
python3 $SKILL_DIR/scripts/tree_diagram.py --from-dir /path/to/repo --depth 2 \
  --expand "模块A,模块B" --out <主题目录>/figs/目录结构.png --mermaid

# 2.6) 代码架构 / UML / 逻辑图（读码后按维度选 2–3 张，spec 从 tests/code_diagram/specs 改写）
#     code-map.json 的 symbols/relations 给类图候选，apis/entities 给时序/ER 线索（正则启发，需复核）
python3 $SKILL_DIR/scripts/code_diagram.py --spec <主题目录>/figs/arch.json \
  --out <主题目录>/figs/架构.png
python3 $SKILL_DIR/scripts/code_diagram.py --spec <主题目录>/figs/seq.json \
  --out <主题目录>/figs/下单时序.png --attach <主题目录>/gen/cards.json \
  --cards 4,8 --caption "看同步调用、返回与事务边界"
#     六类：architecture/class/sequence/flow/er/state；选型与字段见 references/code-diagrams.md

# 3) 沿 Controller→Service→Mapper、前端路由→API 读码，补「解读笔记/」，结论带 file:line；
#    环境/调试/部署/测试四段要给可执行命令与成功标志，不能只写概念；
#    有目录/章节的笔记用 chapters 检测，模块大（est≥10/loc≥3000/接口≥12）建议子牌组，
#    总量 >80 或多业务域建议拆多套；拆法先与用户确认。

# 4) 解读笔记作为 chunks 来源（--out 传 <主题目录>/ingest；脚本直接把 chunks.json 写在 --out 下）；
#    在 plan/atoms/ 写原子（source/refs 指向真实代码），merge 的 --out 传主题目录（自动写 gen/cards.json）
python3 $SKILL_DIR/scripts/ingest_source.py --in <主题目录>/解读笔记 --out <主题目录>/ingest
python3 $SKILL_DIR/scripts/plan_cards.py merge \
  --chunks <主题目录>/ingest/chunks.json --atoms <主题目录>/plan/atoms/*.json \
  --out <主题目录> --deck "<父牌组>" --deck-id <id_alloc 分配> \
  --style paper --subdeck none   # 有清晰章节且用户同意时用 chapter

# 5) 校验（含代码溯源/模块覆盖）→ 出包/验证/预览，同 A5–A6
python3 $SKILL_DIR/scripts/check_cards.py --cards <主题目录>/gen/cards.json \
  --chunks <主题目录>/ingest/chunks.json \
  --code-root /path/to/repo --code-map <主题目录>/gen/code-map.json
```

注意：

- 自动扫描只填**事实线索**（路径、接口、表名、行数、目录职责）；业务规则、状态机、异常分支、端口用途必须读码/看配置确认，不确定写「待确认（file:line）」，禁止类名机翻。
- 目录职责标签是**目录名启发式**（如含 `vue/web` 归前端、含 `component/service/api` 归后端），跨命名约定的工程要人工纠正后再写「每个目录负责什么」。
- 生命周期四段（环境/调试/部署/测试）优先写**判断方法与可复现命令**；具体端口、版本要标出处，换环境会漂。
- 每个关键结论/卡背面标代码出处；`source` 可写 `相对路径:行号`，`refs` 可给 `{path,line_start,line_end,symbol}`，merge 会透传进 `cards.json`。
- **有界面就配截图，别只给文字**：页面 12–18 张（核心链路 + 有状态差异的页），每张都要「截图 + 成对 `file:line` 实现说明」，配图占卡总量 20–35%；截图统一用 `page_shots.py`（spec 记录 baseline 路由与各页前置状态，可复现）。用户说「效果截图 + 核心代码解读 + 实现方式」时，这三样必须在同一张卡的背面闭合，只贴图不给代码等价于没解读。
- **必写一类「UI 声明 vs 代码执行」卡**：原型里常见的「P2 不可签署」「四项校验全过才可执行」往往只是文案或静态 ✓，代码里并无拦截；每条缺口一张卡，写清 UI 声称 / 实际判据（`file:line`）/ 后果。这类卡比再补两个页面更能说明你读懂了。
- 大仓一期只做 3–6 个核心模块、45–80 张卡；每模块 12–20 张，过小模块并入总览。
- **代码图按维度选、不硬凑**：架构总览用 `architecture`、类族用 `class`、调用链用 `sequence`、分支校验用 `flow`、表关系用 `er`、状态迁移用 `state`；一份模块精讲配 2–3 张即可（架构 + 结构 + 行为），一图最多挂 3 卡。spec 字段与坑表见 `references/code-diagrams.md`，样例在 `tests/code_diagram/specs/`。`code_scan` 的 `symbols/relations` 只是类图候选，字段类型与业务含义必须读码确认。
- 产物默认落 `<代码根>/anki/<主题>/`；在 anki 笔记仓库内则落 `10-牌组/<分类>/`（业务承接默认 `06-业务与解决方案`），并写 `使用说明.md`（结构、口径、学习顺序、更新命令）。
- 新专题用 `python3 $SKILL_DIR/scripts/id_alloc.py --root <牌组根> [--subs N]` 分配/校验 deck_id 段，避免复制旧 `deck.json` 撞号；该脚本只读不改。

## 轨道 E：技能工程解读 → 解读笔记 + Anki

给的是 **skills 仓库 / 技能平台 / Agent 方法库**（根下有 `skills/*/SKILL.md`，可能还有 `commands/agents/rules/knowledge/scripts/bin/`），诉求是「解读这套技能工程、盘点技能包、讲清安装与路由、出 Anki」时走这里。完整方法论（E0–E7）在 **`references/skill-interpretation.md`**，执行前读一遍。与轨道 D 的分工：业务代码怎么跑用 D；AI 工作方法怎么被组织、安装、路由、约束、演进用 E。

最小流程：

```bash
# 1) 侦察：技能清单/frontmatter/包漂移/CLI 双实现/IDE 目标/供应链风险
python3 $SKILL_DIR/scripts/skill_scan.py --root /path/to/skill-repo \
  --theme "<主题>" --out <主题目录>/gen
#    产物：gen/skill-map.json（机器可读）+ skill-map.md（人读总表）

# 2) 按六维写解读笔记：定位分层 / 资产结构 / 包与安装 / 生命周期 /
#    技能规范 / 治理与供应链；数量一律引用 skill-map 的 summary，并写生成时间

# 3) 图：分层架构 + 生命周期/部署/路由（code_diagram 的 architecture/sequence/flow）
python3 $SKILL_DIR/scripts/code_diagram.py --spec <主题目录>/figs/arch.json \
  --out <主题目录>/figs/架构分层.png
python3 $SKILL_DIR/scripts/code_diagram.py --spec <主题目录>/figs/seq.json \
  --out <主题目录>/figs/安装时序.png --attach <主题目录>/gen/cards.json \
  --cards 12,15 --caption "看安装脚本删旧目录、复制技能、写状态文件的顺序"

# 4) 笔记 → chunks → atoms → merge，同轨道 D
python3 $SKILL_DIR/scripts/ingest_source.py --in <主题目录>/解读笔记 --out <主题目录>/ingest
python3 $SKILL_DIR/scripts/plan_cards.py merge \
  --chunks <主题目录>/ingest/chunks.json --atoms <主题目录>/plan/atoms/*.json \
  --out <主题目录> --deck "<父牌组>" --deck-id <id_alloc 分配> \
  --style paper --subdeck chapter
```

注意：

- **不要逐技能出卡**。技能超过 40 个时，正文按平台维度出 45–60 张，技能明细放附录表；只给「入口技能 / 生成型技能 / 只读子技能」各一个代表做深卡。
- `skill_scan` 是正则/启发式：`description_len`、`unlisted_skills`、`risks` 都是线索；写卡前回读 `config/products.yaml`、`scripts/bin/eai-zwbg`、`skills/*/SKILL.md` 确认，禁止把扫描结论直接当事实。
- 数字卡只留治理含义（如「77 个技能只有 61 个入包」）；不要为「有 5 个命令」单独出卡。所有数量以本次 `skill-map.json` 为准，换版本后重跑，不沿用旧总结。
- 命令卡写**可执行命令 + 成功标志 + 产物落点**；风险卡写**证据文件:行号 + 影响 + 建议**，不写「存在安全风险」这类空话。
- 技能名、命令名、配置键保留英文；解释、结论用简体中文。技能工程的「类图」通常不重要，优先架构/时序/流程，不要为凑 UML 画没有信息量的类图。

### D-1 单文件应用（一个 html：样式 + 内联库 + 应用脚本）

演示/单页工程常把 CSS、压缩库（Three.js / ECharts）和应用脚本都塞进一个 `index.html`，目录扫描会得出「0 模块、0 页面」。这类工程加 `--single-file`：

```bash
python3 $SKILL_DIR/scripts/code_scan.py --root <工程目录> --theme "<主题>" --single-file
```

- 自动识别 `<style>/<script>` 分区；内联压缩库（库 banner 命中，或「单行极长 + 均行极长」）标 `vendored`，**不计行数、不出卡**——别把压缩库当业务代码讲。
- 抓 `ROUTES.x = {` / `ROUTES['x-y'] = {` 建页面清单、`const X = {` 建状态/配置对象表、顶层函数与 UI 工具函数清单、`DOMContentLoaded` / `hashchange` 启动钩子。
- 卡与章节按「分区 → 路由 → 状态 → 组件 → 业务链路」组织：26 个页面不等于 26 张卡，讲注册方式、渲染契约、权限判定，样板链路走通 1–2 条。
- 这类工程通常零构建、零接口、内存态，六段生命周期改写成：分区 / 依赖与 CDN / 本地打开与调试 / 静态发布 / 烟雾清单 / 二开落点。

## 轨道 B：已有牌组续写 / 代码精讲（第 6–12 节）

下面是原有五步流程，适用于「按我现有牌组风格续写」「代码精讲成套出卡」。


### 1. 先读库，别猜格式

```bash
python3 $SKILL_DIR/scripts/anki_profile.py                 # 人读摘要
python3 $SKILL_DIR/scripts/anki_profile.py --json-out $OUT/anki-profile.json
```

看四件事：**主用笔记类型与字段名**、**牌组命名风格（单层还是嵌套）**、**标签用不用**、**是否富文本**。
读不到库就退化为「正面/背面 两字段 + 单层牌组 + 富文本答案」，并在交付时说明是默认格式。

只有用户明确要求"按我现有的某个类型出卡"时，才沿用该类型的 id 与字段；否则新建独立类型，避免覆盖既有模板。

### 2. 定卡片规格

| 项 | 取法 |
|---|---|
| 牌组 | 简单模式：用户指定优先，否则沿用同族命名、单层；仓库模式：`<主题>·代码精讲::01…06` 六个子牌组，见第 7 节 |
| 笔记类型 | 简单模式：已有「正面/背面」类型 → 沿用 id，否则新建；仓库模式：问答 + 填空两模型，字段固定见第 7 节 |
| 字段 | 简单模式两字段；仓库模式 `Category/Front/Back/Source/Chapter`、`Category/Text/Extra/Source/Chapter`，不混装 |
| 标签 | 库里基本不用标签 → 只保留 `主题 + 域 + 等级` 三类，不堆砌 |
| 出处 | 每张卡背面末尾标来源章节，便于回查与修订 |

### 3. 先出小样（首次合作必做）

写 `$OUT/test.json`（结构见下），出包并汇报，**首次合作等用户确认格式与文案口径再批量**；已确认过的连续系列（如已交付过 PC/M8.4/M8.2 三套代码精讲）可直接按同一模板批量，但第一套仍要抽检 3 张：

```bash
python3 $SKILL_DIR/scripts/build_apkg.py --cards $OUT/test.json --out $OUT/测试-3张.apkg
python3 $SKILL_DIR/scripts/build_preview.py --cards $OUT/test.json --out $OUT/测试预览
```

脚本会打印校验 JSON（notes 数、字段数、牌组是否唯一）。数不对就修数据重出，别带着问题给用户。仓库模式的小样直接走 `build_codewalk.py --check`（见第 7 节）。

### 4. 批量（每批 15–20 张）

- 按域/章节分批，一批一个 `cards.json`，便于局部返工；
- 每批出包后核对 `notes == cards`、`field_mismatch == 0`；简单模式 `deck` 只有目标牌组，仓库模式见第 7 节；
- 跨批合并时保持**同一牌组名、同一类型 id**，Anki 才会归到同一处；
- 全文不要重复卡：同一 `front` 已有卡就改写角度，不要换个说法再来一遍。

### 5. 交付

给用户四件东西，并写清导入步骤：

1. `<牌组>.apkg`：双击导入（首选）
2. `<牌组>.tsv`：想并进既有「问答题」类型时用（三列：正面/背面/标签）
3. `卡片总表.html`：先在浏览器里看内容、搜索、翻面，避免导进去再删
4. `卡片总表.md`：纯文本归档，便于评审与版本比对

仓库模式不只给四件东西，还要落到固定目录并跑索引/体检，见第 10 节。

导入步骤（写进交付说明）：双击 apkg → 确认牌组名与笔记类型 → 导入。全程不写用户的 `collection.anki2`。

## cards.json 结构

```json
{
  "title": "全栈交付 · 卡片总表",
  "deck": "全栈交付",
  "deck_id": 1800000000003,
  "decks": [
    {"id": 1800000000301, "name": "全栈交付::01 基础"},
    {"id": 1800000000302, "name": "全栈交付::02 进阶"}
  ],
  "model": {"name": "全栈交付·问答", "id": 1800000000001, "fields": ["正面", "背面"]},
  "cards": [
    {"front": "为什么 controller 不放业务逻辑？", "back": "<b>①</b> 职责边界…<br><b>②</b> 事务…", "source": "02 §2.2", "tags": ["后端", "L2"], "group": "后端与数据"},
    {"front": "子牌组卡示例？", "back": "…", "deck": "全栈交付::01 基础"}
  ]
}
```

- `group` 可选，用于预览分组；不给就取第一个标签。**多子牌组时预览优先按卡级 `deck` 的叶子名聚合。**
- `decks` 可选：子牌组清单（稳定 `id` + 全名）；每张卡可用 `deck`（完整 `::` 名）路由，**父级卡不写 `deck` 字段**。没有任何卡级 `deck` 时就是旧的单牌组格式，guid 计算与旧版完全一致。
- `source` 默认由 chunk 的文件与标题生成；代码解读轨道可在 atom 里给 `source`（如 `OrderServiceImpl.java:128`）覆盖，并可带 `refs: [{path,line_start,line_end,symbol}]` 结构化出处，merge 原样透传，供 `check_cards --code-root` 校验。
- `deck_id` / `model.id` 必须稳定：同 id 重复导入是更新，不会长出新类型或新牌组；子 deck id 由 merge 分配并记录在 `gen/deck.json`，重跑复用。新专题可用 `id_alloc.py` 扫描整个牌组目录，只读给出不冲突的父/子 ID 建议段。
- 已有牌组续写：复用上次的 `deck` 与 `deck_id`，否则会分裂成两个同名不同 id 的牌组。**已导入的单牌组不要直接改拆 `::` 子牌组**（牌组名变 → guid 变 → 被识别为新卡），先在 Anki 内迁移，详见 A4 红线。

### 图片与音频写法

优先用顶层 `image` 字段（任意题型都支持），比在 HTML 里手写 `<img>` 更稳：会自动包 `.figure`、带图注、支持点击放大。

```json
{"type": "qa", "front": "这套框架从下到上分几层？",
 "back": "<ul><li>核心层</li><li>基础 UI 层</li></ul>",
 "image": "img/框架分层.png", "image_caption": "框架分层示意图"}
```

字段里也可以直接用 HTML 或 Markdown 引用本地文件，`build_apkg.py` 同样会自动收集进包：

```json
{"front": "这个界面的主按钮在哪？", "back": "<img src=\"img/界面截图.png\">"}
{"front": "听写这一句", "back": "<img src='img/带 空格 的图.png'>[sound:audio/第3句.mp3]"}
{"front": "看图说结论", "back": "![](img/图表.png)"}
```

- 相对路径按 `cards.json` 所在目录解析；绝对路径也能用，但出包时会被改名，字段里不会留本地路径。
- 重命名规则：`哈希前缀-原名`（空格转 `_`、非法字符转 `_`），避免不同目录同名图互相覆盖；同一个文件多次引用只打包一份。
- 外链（`http(s)://`、`data:`）不打包，交给 Anki 联网取；本地找不到的文件会进 `media.missing`，导入后缺图。
- 也支持顶层 `"media": ["img/a.png"]` 额外打包没被字段直接引用的音频/图片。
- 别在字段里写 `<img src="/Users/...">` 就交付：旧脚本不改写路径，这就是「导入后图片不显示」的根因。

## 卡片写法（决定这批卡能不能背下来）

- **一卡一问**：正面只问一件事，别出现"是什么、为什么、怎么做"三连问。
- **答案是判据不是散文**：2–4 个要点、带小标题、能当 checklist 用；禁止"整体良好""注意规范"这类不可判定的表述。
- **反差与误区优先**：能答出"不这么做会怎样""为什么不是另一种做法"的卡，比定义卡记得牢。
- **出处必标**：章节号写进 `source`，文档改版后按出处回改重出，别凭记忆改文案。
- **不虚构成数字**：工时、阈值、权重等数字必须来自原文；没有就不写。

## 硬校验（不过不许交付）

以下校验脚本适合**简单模式**（单牌组、单模型）；仓库模式直接跑 `scripts/validate_codewalk.py`（见第 7 节）。

```bash
python3 - <<'PY'
import json, sqlite3, zipfile, tempfile, os, re
p = os.environ["APKG"]
d = tempfile.mkdtemp()
with zipfile.ZipFile(p) as z:
    names = set(z.namelist()); z.extractall(d)
c = sqlite3.connect(os.path.join(d, "collection.anki2")); cur = c.cursor()
decks = json.loads(cur.execute("select decks from col").fetchone()[0])
models = json.loads(cur.execute("select models from col").fetchone()[0])
n = cur.execute("select count(*) from notes").fetchone()[0]
m = list(models.values())[0]
flds = [f for (f,) in cur.execute("select flds from notes")]
bad = sum(1 for f in flds if len(f.split("\x1f")) != len(m["flds"]))
absref = sum(1 for f in flds if re.search(r'(?is)<img[^>]*src\s*=\s*("[\/~]|\'[\/~])', f))
media = {}
if os.path.exists(os.path.join(d, "media")):
    media = json.loads(open(os.path.join(d, "media"), encoding="utf-8").read() or "{}")
media_ok = all(k in names for k in media) and all(v in " ".join(flds) for v in media.values())
print({"decks": [v["name"] for v in decks.values()], "notes": n, "fields": [f["name"] for f in m["flds"]],
       "bad": bad, "media": len(media), "media_ok": media_ok, "abs_path_refs": absref})
assert len(decks) == 1 and bad == 0 and absref == 0 and (not media or media_ok)  # 仓库模式去掉 len(decks)==1
PY
```

- 简单模式牌组只有目标那一个；仓库模式是同一前缀下的 6 个子牌组，用 `validate_codewalk.py --prefix` 校验，不能套 `len(decks)==1`。
- 包内不能残留 `Default`（id=1），否则会撞用户重命名过的默认牌组 → `build_apkg.py` / `build_codewalk.py` 已自动剔除，别手搓包绕过它。
- 笔记类型 id 与字段要和既有的一致，否则导入会新建一个同名类型。
- 有图/音频时，校验 JSON 必须满足 `media.count > 0`、`media.in_package == true`、`absent_local_path == 0`；`media.missing` 非空说明有引用找不到文件，导入后必然缺图，先补文件再重出。

## 故障处置

| 现象 | 原因 | 处置 |
|---|---|---|
| `meta_missing: 作者,发布时间` | 页面结构变了或非公众号站点，脚本没抓到 | 解读稿写「未获取」，**不要猜**；确实需要时在 md 文件头手工补 `> 作者：…` 再重跑 ingest |
| atoms 里写了 `layer` / `image_origin`，`cards.json` 里却没有 | 旧版 `merge` 的 `build_card()` 不透传这两个字段 | 已修（1.3.0）：有则透传、无则不写键；确认用的是新版 `plan_cards.py` |
| 卡片 `source` 里没有原文链接 | 元信息写在文件级 `files[].meta`，旧版只读 `chunk["meta"]` | 已修：merge 改读文件级 meta；抓取头要写 `> 原文地址：…`（不是 `> 来源：…`） |
| 抓下来的 md 里有一个只有「来源：链接」的碎块 | 旧版文件头用 `> 来源：`，不在 `META_KEYS` 里 | 已修：文件头改用 META_KEYS 键，该行会被 ingest 抽进元信息、不再进正文块 |
| 一图流 / 长图文章抓完只有图、没有文字 | 信息全在图里 | 跑 A0.5 `article_ocr.py --source $OUT/source`；OCR 文本标「待校对」，事实条目标 `status: ocr` |
| `article_ocr.py` 退出码 3 | 没有 `swiftc` / 非 macOS | 按提示降级：Read 打开图人工读，或走外部 OCR 技能；不要在没有文字依据时硬拆点 |
| `--quote-source` 报 `quote_not_verbatim`，但引用其实来自图片 | OCR 文本与原图排版有出入 | 解读稿注明出处为 OCR；引用改短或改成转述 |
| 推广话术被当成作者主张出了卡 | `promo_signals` 只标记、不自动删 | 看 `source/fetch.json` 的 `promo_signals`，推广段落不出卡；按软文可信度分级处理 |
| `check_cards --profile article` 报 `layer_missing`（硬错误） | article 档要求每卡标分层 | 补 `layer=source/read/mine`；历史文章包不传 `--profile article` 即保持旧行为 |
| `no such collation sequence: unicase` | 新版库 `decks` 表用了自定义排序 | 连接后 `create_collation("unicase", ...)`，`anki_profile.py` 已内置 |
| `User site-packages are disabled` | 该机禁 `pip --user` | 用 `--target`（脚本已自动） |
| 导入后多出一个 `Default` 牌组 | genanki 固定写入 id=1 | 出包后删该 deck 再压包（`build_apkg.py` 已做） |
| 导入后类型重复 | 模型 id 与既有不同 | 复用既有 `model.id` 与 `fields` |
| 导入后卡片进了别的牌组 | `deck_id` 变了 | 沿用上次的 `deck_id` |
| 导入后图片不显示 / 显示「缺失媒体文件」 | ① 图片没进包（`media` 为空或重打包时漏掉数字序号文件）② 字段里留了本地路径，Anki 只认 `collection.media` 里的文件名 ③ CSS 里 `img` 没设宽度，图撑破卡片 | 用现在的 `build_apkg.py`：自动收集、改名、写入 `media`、重打包全量条目；校验看 `media.in_package` 与 `absent_local_path`；CSS 已内置 `img{max-width:100%}` |
| 图片显示成破图但 `media.count` 正常 | 两个源文件同名被覆盖，或引用名与包内名不一致 | 脚本已用「哈希前缀-原名」防重名；手改过 `front/back` 就别再手写文件名，重跑脚本 |
| 图片点不动 / 放不大 | ① 模型模板里没有放大脚本（旧包导入的模型）② 字段里手写了 `<img>` 且被 CSS 裁掉 | 用 `build_apkg.py` 重出包并重导（同 deck+front 只更新字段）；脚本在 `qfmt/afmt` 末尾注入点击放大逻辑，点图全屏、再点/按 Esc 还原 |
| 想画工程目录/模块/包结构图，手画太乱 | 没有绘图能力 | 用 `scripts/tree_diagram.py --from-dir <根> --depth 2` 自动扫描；要把关键文件写进图里用 `--spec tree.json`；画完 `--attach cards.json --cards 3,7` 直接挂卡 |
| 想画架构图/UML 类图/时序图/流程图/ER/状态机 | 目录树与概念图画不了正式代码结构 | 用 `scripts/code_diagram.py --spec`（type=architecture/class/sequence/flow/er/state），从 `tests/code_diagram/specs/` 改写；`code-map.json` 的 `symbols/relations` 给类图候选；字段见 `references/code-diagrams.md` |
| 组合/聚合箭头方向画反 | 菱形要在「整体」端 | `code_diagram` 类图把整体写在 `from`、部分写在 `to`；`inherit/implements` 三角指向父/接口 |
| 时序图消息错位、note 斜穿生命线 | actors id 与 messages 对不上 / note 未同行 | `from/to` 必须是 `actors[].id`（脚本会报错）；note 用 `after` 指消息序号，脚本自动水平挂到该行 |
| 状态图终态不显示文字 | `kind=end` 的 `label` 留空 | 填 `label` 自动用「◉+粗边框」画法；要纯终止符才留空 |
| 结构图/代码图里中文变成方框 | dot 默认字体无 CJK 字形 | `--font "PingFang SC"`（macOS）/ `"Noto Sans CJK SC"`（Linux）；或装 `fonts-noto-cjk` |
| 结构图太宽/太高，手机看不清 | 节点过多或层深 + 横向布局 | 降 `--depth`、拆成 2–3 张（总览/内部/包结构）、或 `--rankdir TB`；节点 >25 一律拆 |
| 一张结构图挂了 5 张卡 | 图册化，不是记忆卡 | 一图最多 3 卡且问法不同（分几组/这层放什么/改动落哪）；超了就把图拆细 |
| 配图卡比例过高／过低 | 把原文图全挂上，或一张没挂 | `check_cards.py` 输出 `image.ratio`，默认建议 15–45%（目标 20–35%）；太低用 `weread_figures.py` 从章节截图补裁图，太高按「不看图说不清」砍 |
| 同内容出现两张 | 更换了 `front` 文案 | 稳定 guid 依赖 `front`，改写文案即视为新卡 |
| `ingest` 报 `low_text` | 扫描件/图片型 PDF，抽不出正文 | 先 OCR（`verified-image-ocr` / mediakit），再喂 md |
| 切块把整节吞进表格 | 段落紧贴表格行，没有空行 | 源文件表格前后留空行；脚本已做「短引导句并入表格」的兜底 |
| PDF 抽取失败 | 该机没装 `pypdf` | 按脚本提示 `pip install --target <Caches>/pypdf pypdf` |
| `plan_cards.py merge` 提示 chunk 不存在 | atoms 里的 `chunk_id` 写错/串批 | 只用 `part-XX.md` 列出的 id，重新 merge |
| 公众号/网页抓下来全是字、没有图 | 图片是 `data-src` 懒加载 + Referer 防盗链，`web_fetch` 只返回正文 | 先跑 A0 `fetch_web.py --url`，再拿产出的 md + media 走 ingest |
| 所有卡的 `source` 都是一模一样的文章标题 | 原文没有小节标题（`headings: 1`），切块只继承了 H1 | 抓取阶段看 `headings:` 输出；正文其实是「一、」「二.」「写在最后」这类中文序号时新脚本已能识别，仍为 1 就在 md 里手工补 `##`，再重跑 ingest→split→merge |
| `headings: 0`、`candidates: N` | 小节是**裸短句**（无编号无标记，和正文一样一行） | 看候选文本确认是标题后重抓加 `--promote-candidates`；候选有误就手工补 `##` |
| 公众号抓完 media 目录几十 MB、apkg 巨大 | 原文配图是**动图 GIF 被存成 .jpg**（上百帧、单张 7–9MB） | 已修：`fetch_web.py` 下载后嗅探真实格式、动图取首帧、>900KB 重编码、超宽缩放；旧目录用 `rm -rf source ingest plan` 重抓即可 |
| 抓技术站/博客，正文里混着导航条和目录树 | 页面没有 `#js_content`，旧版直接取 `<body>` | 已修：按 class/id 找正文容器 + 丢弃纯链接行；`images` 只剩 logo/二维码时说明正文选对了但原文确实没配图 |
| 抓下来的代码缺花括号、缩进乱 | 旧版把单独一行 `}` 当「残留标点」删掉 | 已修：`<pre>` 抽成占位符再还原成 ``` 围栏，代码原样保留 |
| 图片能看到但 Anki 里不显示 | 扩展名与真实格式不符（GIF 存成 .jpg），Anki 渲染失败 | 同上，重抓让扩展名与文件头一致 |
| `source` 太长、手机信息条被撑爆 | 出处把文档级 H1（文章标题）也拼进去了 | 已修：只有一个层级的标题视为文档标题，不进 `source`；拼出的出处压到 42 字内 |
| 配图清单看不出哪张图属于哪一节 | 旧版只平铺 24 条路径、第 25 张起折叠 | 已修：每行带像素/体积/所在 chunk/挂卡提示，上限 60 张；仍找不到就 Read 打开图看 |
| 一张图挂了 4 张以上卡 | 图册化，不是记忆卡 | `check_cards.py` 报 `image_overused`；拆成不同图或改文字判据，一图最多 3 卡 |
| 归档 `卡片总表.md` 里判据粘成一行 | 旧版 md 导出直接剥 `<li>`，没有换行 | 已修：`<li>` 还原成「- 」列表行，重跑 `build_preview.py` 即可 |
| 预览 HTML 里没有图，Anki 里却有 | `build_preview.py` 旧版只渲染 front/back，没读 `image` 字段 | 已修：预览会拼 `.figure` 并收集 `image`；`media` 输出应等于配图卡数 |
| 导入报 `Close the affected editor before this API write` | Anki 里有编辑/浏览器窗口占着集合 | 先关掉浏览窗口（⌘W）或退出编辑器，再 `importPackage` |
| 来源只显示「（一）信息处理」，看不出是哪一章 | 旧版只取标题栈最后一级 | 已修：`source` 取最后两级（`01 痛点 > （一）信息处理`），重跑 merge 即可 |
| 题型比例和 `--type-mix` 差很多但没提示 | 旧版只报偏差，不告警 | 已修：`type_mix_off` 在偏差 >12pp 时提示，补拆/删减对应题型 |
| `check_cards.py` 退出码 1 | 有硬问题（结构/原子性/grounding…） | 看 `problems` 逐条改 atoms，别绕过校验出包 |
| 卡片背面只有一句散文 | 拆点没做判据化 | 按 `references/note-methods.md` 补 2–4 条可勾选判据 |
| `anki_import.py --ping` 退出码 2 | Anki 没开 / 插件没装 / 装了没重启 | 先 `open -a Anki` 等 5–10 秒；确认 `addons21/2055492159/__init__.py` 在；刚装完必须完整退出 Anki 再打开（`open -a` 连点两次只会开两个窗口，不会加载新插件） |
| 导入后牌组不在「F10 开发」下面 | 牌组名用了 `>` 或 `-` | 牌组名统一 `::`；已导入的用 `createDeck` + `changeDeck` 迁移卡片，再 `deleteDecks` 删旧牌组，别重新出包 |
| 导入后卡片翻倍 | 牌组名变了，guid（牌组名+正面）跟着变 | 改名前先迁移牌组再删旧包；同名的重复导入只会更新字段。**把旧的单牌组专题直接改成 `父::章节` 子牌组同样会翻倍**：先在 Anki 内 `createDeck`+`changeDeck` 迁移，或接受一次性重建并清理旧牌组；新专题无此历史包袱 |
| 手机上宽表格/长链接把卡片撑出屏幕 | 旧 CSS 无断词与横滑容器，预览页也缺 viewport | 已修：`_align.css` 加 `overflow-wrap:anywhere`、表格/代码块卡内横滑、安全区；预览模板加 `viewport-fit=cover`。重出包/重新生成预览即可；写作上仍应把超宽表拆成多条列表卡（见 `note-methods.md` 手机写作规则） |
| 手机上长行代码滑不动、右边被裁掉 | 共享规范被 `white-space:pre-wrap !important` + `overflow-x:hidden !important` 覆盖（逐行 span 又是 `white-space:pre`，既不折行也不横滑） | 已经定为「单行 + 块内横滑」：`mobile_check.py` 看 `code_clipped`（>0 即被裁），`anki_import.py --sync-styling --dry-run` 看模型是否 `stale` 再 `--sync-styling`；别再往 `pre.code` 加 `pre-wrap`/`hidden`，`tests/code/test_code_mobile_css.py` 会拦 |
| 卡片里出现两个代码框（代码一个、输出一个） | 还在用 `<pre class="out">` 单独放运行结果 | `scripts/inline_code.py --cards <cards.json> --normalize` 并进代码块末尾写成 `// 输出：…`，幂等可反复跑 |
| `// 输出：1` 和真跑结果不一致 | 凭印象写的运行结果 | 真跑 `demo/DNN_*.java` 再抄；散在各卡的断言集中到 `demo/verify/` 一个程序里跑 |
| 子牌组只有两三张卡、牌组树很碎 | 章节切得太细或该章内容本来就少 | `check_cards.py` 的 `subdeck_too_fragmented` 仅警告不阻断；把该章并回上一级（merge 用 `--subdeck-level` 调高层级，或 atoms 用 `deck` 指定父名），不要为凑章节硬拆 |
| 装插件后「工具 → 插件」里多一条 | AnkiConnect 已生效 | 不需要就删掉该插件并重启；已导入的卡不受影响 |
| 导入成功、张数也对，但 Anki 主界面看不到新牌组 | 牌组名用了 `::`，但父牌组没有独立 deck 条目，牌组树整支不显示 | 用 `createDeck("父牌组名")` 补建父级；验证要看 `deckNames` 里父子两级都在，不能只看 `--expect` 通过 |
| 刚装完 AnkiConnect，端口仍连不上 | 插件需重启 Anki 才加载；`osascript ... to quit` 常被权限违例 (-10004) 拦截 | 用 `kill -TERM <PID>` 优雅退出（SIGTERM 让 Anki 自行保存），再 `open -a Anki`，等 8765 监听后 ping |
| 微信读书按键后页码不变 | 后台 HID 事件被丢弃 / 窗口未前置 / osascript 权限违例 | 用 C1 的 `weread_capture.py`（NSWorkspace 前置 + `CGEventPost(kCGHIDEventTap)`），不要走 osascript |
| 截图带粗黑边或切掉正文 | Retina 窗口边框 / 深色主题导致自动检测失效 | `--crop auto` 失败时显式 `--crop x,y,w,h`，或 `--crop none` 后手工裁 |
| `page_shots.py` 每页都截到同一条启动动画/加载条 | 无头模式下 rAF 驱动的开场动画被节流或冻结，等多久都不结束 | 顶层 `base` 直接给主界面 hash（启动钩子命中 hash 就跳过动画），加载态/登录页单独用 `phase:"boot"` + `base:""` 重载后短等再截 |
| 截图全是错误页/首页，`route` 明明写对了 | 单文件应用的状态对象是 `const S`，没挂 `window`，`evaluate` 里读写 `window.S` 拿到 undefined | `setup` 里统一写 `typeof S !== 'undefined' ? ... : 0`；且先进有权限的基线路由再调 `go(key)`，直接改 hash 会被渲染入口回落 |
| 截图是空壳页（建模/初筛/修复结果区都是占位） | 这些页面只展示完成态，缺前置状态 | 用 `setup` 置终态（完成标记、阶段、百分比）再 `go()`；空态与完成态各拍一张，`expect_route` 防拍错页 |
| 补一章后 `gen/cards.json` 里老卡全重写、配图字段没了 | 用 `merge` 全量重建，它不保留手挂的图与 kid | 补章走 `append_chapter.py`（只 merge 本章、正面查重、kid 续号、写前备份），不要重跑 `merge` |
| 章节边界判断错、多截一章 | 拼图缩略图误读页码 | 只用 `page-map.json` 的 OCR 复核 + 全尺寸图判定；删越界图后清 text/text2 重跑 |
| OCR 行尾断字、形近字、表格错位 | Vision 对低分辨率/多列排版识别有限 | 放大 2× + autocontrast + SHARPEN 已内置；仍错就对照原截图人工校对，表格/代码直接重建 |
| 图片引用 MISSING | 页码补零位数不一致（2 位 vs 3 位） | 截图统一 `--pad 3`，并逐个修正 Markdown 引用 |
| 体检报「media 清单中的文件未进包」但图其实在包里 | 旧版 `verify_apkg.py` 拿 media 的**值**（文件名）比对 zip，而 genanki 用**键**（数字序号 0/1/2…）命名文件 | 已修：键/值两种命名都兼容；并新增「字段引用了包内找不到的图片」检查（`dangling_refs`） |
| 填空卡配了图却不显示 | 旧版 `build_apkg.py` 只在非 cloze 分支处理 `image`，cloze 的 `_image` 没设置 | 已修：cloze 也收集媒体，图渲染到 `Extra` 答案面 |
| 填空卡面只有一个空【】、看不到答案 | 挖空内容本身是标签名（`{{c1::<applet>}}`），渲染前 `plain()` 先跑 `<[^>]+>` 去标签，把挖空整段吃掉 | 已修（1.2.4）：`plain()` 先把 `{{cN::…}}` 抽成占位符，处理完再还原，挖空里的 `< >` 转成 `&lt; &gt;` 按字面显示；`check_cards.py` 新增 `cloze_blank_vanished`，挖空为空或只剩排版标签就报错 |
| 技术站抓下来的 md 里出现 `## public void start()`、`## 序号 方法描述` 这类脏标题 | `--promote-candidates` 只按「短句 + 后接长段」判形状，代码行与表头形状相同 | 已修（1.2.4）：候选过滤新增字符集拦截（括号、尖括号、等号、分号、箭头、竖线）、代码关键字开头、表头词 + 空格；仍有残留就剥掉 `##` 只留 H1，页级溯源足够 |
| 重出包导入后卡片翻倍 | guid 基准被从「原始 front」改成「包装后的 HTML front」 | guid 固定用原始 `front`（cloze 用原始 `text`）；迁移历史包时把旧 apkg 的 guid 写进 `cards.json` 的 `guid` 字段 |
| 问题/答案仍然居中、①②③ 挤成一段 | 旧模板 CSS 写死 `text-align:center`；答案用分号连写不换行 | 已修：`styles/_align.css` 强制左对齐（`!important`）+ `card_format.normalize_answer()` 编号逐行；重出包即生效 |
| 章节笔记一张配图都没有 | 只把整屏截图嵌进 Markdown，没裁图挂卡 | 走 C3.5：`weread_figures.py --detect` 找书中图 + `concept_diagram.py` 自绘结构图 |
| 页码复核「看着都对」，其实进了错章 | 旧版把底部条里任何数字都算命中，页脚年份/图注数字会假通过 | 已修：左页码只认左半页、右页码只认右半页，或整屏出现成对 `N/N+1`；出现别的页码对记 `mismatch_pairs`；要阻断加 `--strict` |
| 重跑一次裁图，自绘图/结构图全没了 | 旧版 `--apply` 会清空所有已有 `image` | 已修：默认保留 + 写 `cards.pre-figures.json` 备份；整批替换要显式 `--replace` |
| 自绘图在手机上看不清、字被挤成一团 | 横版、节点过多、字号太小 | `concept_diagram.py` 默认竖排、宽 ≤1080px、节点 ≤12、标题 ≤14 字；超限会告警，按提示拆图 |
| 候选图检测出一堆整页/空白 | `--detect` 只是启发式，把页面噪声也当图 | 结果必须看 `figs/_review/candidates.png` 勾选；整页图版用 `full`，跨中缝用 `LR`，其余手写 `box` 精修 |
| 解读写成了摘抄 | 全章都是定义卡，没有主张/论证/边界 | 按 `references/weread-interpretation.md`：每章至少 1 张主张卡 + 1 张前提假设卡，写不出主线句就回读 |
| 解读交付没有书籍整体介绍 | 跳过 C0.6，只有解读稿与卡片，读者不知道这本书是什么、从哪读起 | 跑 `weread_intro.py` 生成 `notes/书籍介绍.md`，补全「这本书讲什么」「阅读建议」，`--check` 通过再交付 |
| 笔记导出入口没有封面 / 评分 | 笔记 txt 不带封面图，可能也不带推荐值 | `weread_intro.py` 对缺项写「未获取」；补一张微信读书详情页截图 → `weread_cover.py --image … --json > "$OUT/book-cover.json"` → 重跑 `--force`；不 AI 造封面、不用网图冒充、不换算 10 分制 |
| `weread_intro.py --check` 报 `placeholder_left` / `advice_no_chapter_ref` | 「待补充」没填，或阅读建议是空话没点名章号 | 补全「这本书讲什么」5 项与「阅读建议」6 项，先读/精读/可略读至少两项写「第 N 章」+ 理由 |
| 重导后张数对，但卡片还是旧内容/旧样式 | 只查了 `getDeckStats`；同 id 旧模型 CSS 没被覆盖、字段没更新 | `--import` 默认内容级校验会报 `fields_missing_in_anki` 或「CSS 缺共享排版规范」；CSS 残留加 `--sync-styling`，字段没更新查 guid 是否漂移 |
| 导完图是破图 | 图在 apkg 里，但没落到 `collection.media` | 内容级校验的 `media.missing` 会列出缺的文件；重新导入包（Anki 会补媒体），别手工改字段 |
| 想复核已导入的牌组、但不想再导一次 | — | `--apkg <包> --check-only --deck "<牌组名>" --expect <张数>`，退出码 5 即内容不符 |
| Anki 里找不到第 X 章、以为「导入失败」 | 换过配置档/清空过牌组，本机 collection 与上次会话不是同一份 | 先 `findNotes` 按内容关键词全局找，再看 `deckNames`；确认确实没有再按全新导入处理，别凭记忆判断「会翻倍」 |
| 子牌组名变成 `01 01 需求落地` | 章节标题自带序号，`merge` 又加了一次 `{idx:02d}` | 已修：与序号相同的前缀先剥掉再渲染；历史牌组改名会改 guid，别为了美化去动已导入的名字 |
| `build_apkg` 报 `Tag "0 基" contains a space` | 标签里有空格（genanki 硬限制） | 标签去空格（`0基`、`Getset`），atoms 写完先扫一遍 `tags` |
| `ingest_source.py` 报 `unrecognized arguments: --theme` | 该脚本没有 `--theme` 参数 | 主题只影响 `merge --deck` 与目录名，ingest 只收 `--in/--out` |
| `code_scan` 把示例工程/子包全扫进来，页面数虚高 | 工作空间根下套着多个应用，`--root` 指到了父目录 | 用 `--only "模块A,模块B,scripts,docs"` 裁作用域；判据是模块数与 `estimated_cards` 落到可交付量级，不是越大越全 |
| `check_cards` 报 `code_line_out_of_range`（宿主文件只有 13–25 行） | `refs` 按印象写了行号，真实逻辑在组件包文件里 | 以 Read 的行号为准，指向 `epoint-bug-vue/src/router/static.js` 这类承载逻辑的文件；宿主文件只在接入处引 1–2 行 |
| 代码轨道一堆 `ungrounded_term/number` 警告 | chunks 是中文解读稿，术语/数字来自源码与 SQL | 属预期噪声，以 `problems` 为准；真要压掉就把关键词写进解读笔记原句 |
| `code-map.md` 没有「目录骨架」/`lifecycle` 为空 | 旧版 `code_scan` 只统计规模，不采集目录与生命周期线索 | 重跑 `code_scan`（新版输出 `structure`/`lifecycle`）；`--only` 范围内本来没有测试/部署文件时为空属正常，章节里写「当前无」 |
| 目录职责一栏写成了「其他/资源」 | 目录名不在启发式关键词里，或用了前缀式命名（`xxx-component` 早期版本匹配不到） | 读码后人工改「每个目录负责什么」；规则只做初稿，不当作事实 |
| 目录结构图节点挤成一团 / 只看见一层 | 顶层模块太多、`--depth` 太大或没指定展开 | `--depth 2` + `--expand "模块A,模块B"`（只展开重点模块），顶层 >12 个先合并或分两张图 |
| 环境/部署章节全是「待确认」 | 只扫了代码，没读构建文件与配置 | 用 `code-map.md` 的「生命周期线索」按图索骥，读 `pom.xml`/`package.json`/`application*.yml`/`scripts/*.sh` 后补命令与成功标志 |
| 卡里写了端口/版本，换机器就错 | 把环境快照写成了知识 | 改写成「判断方法 + 出处」，或注明「以 `application.yml:12` 为准，换环境要改」 |


## 6. 仓库模式：目录、命名与备份

适用：要长期维护、按技术栈成套出卡、并入本机 `~/我的待办/Soft/anki笔记`。

```text
anki笔记/
├── 00-源料/                 # 原始文档，只读
├── 10-牌组/                 # 成品，按 00~07 分类
│   └── <分类>/<牌组>/
│       ├── <牌组>.apkg
│       ├── 卡片总表.md / .html
│       ├── figs/            # 手绘图解、截图
│       ├── gen/             # 构建脚本与 deck.json（存量牌组放在 _过程/）
│       ├── _过程/           # 批次 spec、测试包、旧版、构建脚本
│       ├── README.md        # 索引脚本生成，勿手改
│       └── 使用说明.md      # 可选，人工补充，索引脚本不覆盖
├── 20-脚本/                 # make_index.py / check_decks.py 等
├── 30-文档/                 # 规范、迁移日志
└── 90-备份/                 # 结构变更前的 tar.gz
```

分类只有八类，新牌组必须落进其中之一：`00-在建与归档`、`01-语言与前端基础`、`02-公司框架与平台`、`03-客户端与小程序`、`04-AI与智能体`、`05-全栈与后端`、`06-业务与解决方案`、`07-管理与角色`。

命名硬规则：
- **目录名 = apkg 文件名 = 牌组名前缀**（`鸿蒙开发-代码精讲/鸿蒙开发-代码精讲.apkg`，包内 `鸿蒙开发·代码精讲::01 …`）。
- 不加 `anki-` 前缀；平台名统一 `APP-安卓` / `APP-苹果`；在建牌组加 `-在建` 后缀。
- 中文名用全角间隔号 `·` 连接主题与卡型，子牌组用 `::01`、`::02` 两位序号。

动目录结构（改名、移动、合并、拆包）前先备份：

```bash
cd "$REPO" && tar -czf "90-备份/10-牌组-整理前-$(date +%Y%m%d-%H%M).tar.gz" 10-牌组
```

## 7. 多子牌组 + 多笔记类型

> 轨道 A（文档拆点）的按章子牌组用 `plan_cards.py chapters` + `merge --subdeck chapter`，数据模型是顶层 `decks` + 卡级 `deck`（见 A1.5/A4、cards.json 结构）；本节是轨道 B 代码精讲的独立 `build_codewalk.py` schema（`decks` 字典 + 卡级 `deck` 代号 + Category/Chapter 字段）。两套流程不要混用脚本。

代码精讲固定 6 个子牌组，最后一个是改错题；每套 45–65 条笔记：

```text
<主题>·代码精讲::01 基础与工程
<主题>·代码精讲::02 核心语法
<主题>·代码精讲::03 组件与状态
<主题>·代码精讲::04 布局与交互
<主题>·代码精讲::05 路由、请求与数据
<主题>·代码精讲::06 改错题：……
```

两个模型，字段不许混：
- 问答/看图：`Category`、`Front`、`Back`、`Source`、`Chapter`
- 填空：`Category`、`Text`、`Extra`、`Source`、`Chapter`（`model_type=CLOZE`）
- `Category` = **笔记的分类**：可填仓库一级分类（`01-语言与前端基础`），也可填更细的知识分类（`HTML`、`CSS`、`JS`、`ArkTS`、`ArkUI`、`EUI 组件`）。卡面顶部渲染成橙色标签；`deck.json` 顶层给默认值，单卡可用 `category` 覆盖，同一套牌组保持同一口径。
- `Chapter` 存子牌组名（含序号），旁边渲染成蓝色标签。
- `Source` 末尾**必须**追加 `　｜　笔记生成：YYYY-MM-DD HH:MM`（本地时间），这是用户的固定要求；总表页头和每张卡也要能看到。
- 两个标签都必须非空；校验器会拦空的 `Category` 和缺时间的 `Source`。

用 `deck.json` 一次出多牌组（`scripts/build_codewalk.py`）：

```json
{
  "subject": "鸿蒙开发·代码精讲",
  "category": "ArkTS/ArkUI",
  "tag": "鸿蒙 HarmonyOS ArkTS",
  "parent": "鸿蒙开发·代码精讲",
  "out": "dist/鸿蒙开发-代码精讲.apkg",
  "media_dir": ".",
  "qa_model_id": 1796404011007,
  "cloze_model_id": 1796404011008,
  "decks": {
    "O1": {"id": 1796297951774, "name": "鸿蒙开发·代码精讲::01 工程与配置"},
    "O6": {"id": 1796297951779, "name": "鸿蒙开发·代码精讲::06 改错题：状态、路由与权限"}
  },
  "cards": [
    {"deck": "O1", "type": "qa", "category": "ArkTS",
     "front": "<pre class=\"code\"><code>@Entry @Component\nstruct Index {}</code></pre><div class=\"ask\">@Entry 与 @Component 各自管什么？</div>",
     "back": "<ul><li>@Entry 标记页面入口</li><li>@Component 标记可复用组件</li></ul><p class=\"tip\">换写法：去掉 @Entry 后只能被引用，不能独立成页。</p>",
     "source": "03-移动端/鸿蒙/01-工程结构.md §1.2"},
    {"deck": "O2", "type": "cloze", "category": "状态管理",
     "text": "@State 修饰的变量变化会触发 {{c1::UI 刷新}}。",
     "extra": "仅组件内部可改；跨组件用 @Link/@Provide。",
     "source": "03-移动端/鸿蒙/02-状态管理.md §2.1"},
    {"deck": "O6", "type": "img", "category": "ArkUI 布局",
     "front": "看图找错：为什么列表不刷新？",
     "image": "figs/hm_pits.png", "back": "<ul><li>数组元素直接赋值，引用没变</li></ul>",
     "source": "03-移动端/鸿蒙/06-改错题.md"}
  ]
}
```

```bash
python3 $SKILL_DIR/scripts/build_codewalk.py --spec gen/deck.json --check
python3 $SKILL_DIR/scripts/validate_codewalk.py dist/鸿蒙开发-代码精讲.apkg --prefix "鸿蒙开发·代码精讲"
```

`build_codewalk.py` 会：建多个子牌组、按 `type` 选模型、写入 `Category` 与 `Chapter` 双标签、收集 `figs/` 媒体、在每条 `Source` 末尾追加生成时间、剔除 `Default`、可选导出 `卡片总表.md/.html`；`--check` 出包后立即硬校验。

## 8. 代码精讲卡怎么写

卡面顶部固定两枚标签：橙色 `Category`（这条卡属于 HTML/CSS/JS 还是 ArkTS/ArkUI…）+ 蓝色 `Chapter`（第几章）；正文才是代码与问题。

问答卡正面 = 真实代码块 + 一句问题，背面 = 判据 + 换写法：

```html
<pre class="code"><code>const { data } = await request.get('/api/user')
if (!data) return</code></pre>
<div class="ask">这段请求代码少判了什么，会导致什么？</div>
```

背面 2–4 条，每条能被勾选：

```html
<ul>
  <li>少判 <code>code !== 0</code>：接口 200 但业务失败时仍往下走</li>
  <li>少判空数组：<code>data.list</code> 为 undefined 时渲染报错</li>
</ul>
<p class="tip">换写法：把判错收口到请求拦截器，页面只处理成功分支。</p>
```

硬要求：
- 代码必须来自真实文档/源码，截 5–20 行，保留能看出问题的上下文；不写伪代码、不写整文件。
- 一卡只问一个点：这段为什么错 / 这行删了会怎样 / 这两个写法的差别。
- 答案要落到具体行/具体字段，禁止“注意规范”“整体良好”。
- 每套配 2 张手绘图解：`<主题>_map.png`（语法地图）、`<主题>_pits.png`（六个坑），用看图卡挂进去。
- `image` 写 `figs/x.png` 即可；出包时脚本把字段 src 改成 `<8位hash>-x.png` 并 stage 同名文件，Anki 只认包内文件名，不要手写 hash。
- 含泛型、自定义标签的代码一律转义：`Record&lt;string, Object&gt;`、`&lt;em-cell&gt;`；直接写 `<em-cell>` 会被 genanki 判为非法 HTML。
- 填空题一句只挖 1 个空，`Extra` 写判断依据，不重复原文。

## 9. ID 分配（不得冲突）

出包前先查已用段位，新牌组顺延，禁止复用：

| 用途 | 已用区间 | 下一个 |
|---|---|---|
| 代码精讲子牌组 | `1796297951687`–`1796297951779` | `1796297951780` 起，连续 6 个 |
| 代码精讲问答/填空模型 | `1796404010001`–`1796404011008` | `1796404011009` 起，每套 2 个 |
| F10 主体系列模型 | `1796404001001`–`1796404009002` | 不复用 |
| 其他历史牌组 | 按同族前缀各自段位（如 `18000000000xx`、`17965000000xx`） | 扫描同前缀最大值 +1，不跨族取全局 max |

规则：
- 子牌组 id 与模型 id 都必须是稳定正整数，同一套内唯一；重复导入靠 id 归并。
- 新专题先跑 `python3 scripts/id_alloc.py --root <牌组根或仓库根> --subs <预计子牌组数>`：递归汇总 `cards.json`/`deck*.json` 已用 ID，输出空闲的父 ID 与 `父+100` 起的子 ID 段；给 `--base` 时做冲突校验（有冲突退出码 1）。脚本只建议、不改文件。
- `1800000000200`（问答模型）、`1800000000202`（填空模型）为当前默认共用模型 ID；字段结构兼容时不要每专题新造模型。
- 模型名带主题：`<主题>·代码精讲（<框架>）·问答` / `·填空`，避免导入后出现一堆同名类型。
- 续写既有牌组：复用原 deck id / model id，只加笔记，不新建。

## 10. 分类整理、索引与体检

结构变更后固定三步：

```bash
cd "$REPO"
python3 20-脚本/make_index.py       # 递归扫 10-牌组，重写根 README 与各牌组 README
python3 20-脚本/check_decks.py      # 递归体检：apkg/总表/figs/README、Default、字段、断标签
python3 20-脚本/check_decks.py "02-公司框架与平台/PC前端框架-代码精讲"
```

`check_decks.py` 支持传完整相对路径或末级目录名；退出码非 0 就是有问题牌组，修完再交付。`normalize_decks.py` 保存分类迁移映射，只用于追溯，不重复执行。

索引口径：只把**含顶层 apkg 的目录**算成品牌组；`_过程/`、`gen/` 里的测试包不计入统计。README 自动生成，人工说明写 `使用说明.md`。

## 11. 本仓库已知坑（出包前逐条排）

| 坑 | 现象 | 处置 |
|---|---|---|
| genanki 固定写 `Default` | 导入后多一个默认牌组 | 出包后解包删 id=1，再压回；`build_codewalk.py` 已内置 |
| 未转义标签 | `invalid html: <em-cell>` 警告，卡面错乱 | 代码统一 `html.escape` 或 `&lt; … &gt;` |
| 断裂标签 | `</li></b>`、`<b>…</li>`、`</b></code>` 导致整段残留加粗 | 出包前正则拦截，`validate_codewalk.py` 已查 |
| 媒体被改名 | apkg 内图片是 `0`、`1` 数字名 | 校验读 `media` JSON 映射，不能拿原名比 zip 条目 |
| md 导出吞代码 | 泛型 `<T>`、`<string>` 被当标签剥掉 | 先保护 `<pre class="code">` 再剥标签，最后还原为围栏代码块 |
| md 表格错行 | 表头下缺分隔行 | 每张表补 `| --- |` |
| `| head -1` | BrokenPipe，后面的 html 没生成 | 不接 `head`；需要截断用 Python 读前 N 行 |
| 字符串拼接 | `C("""…""")` 后直接跟字符串报语法错 | 显式写 `+` |
| 生成时间 | 用户要求每张卡可追溯 | `Source` 末尾统一追加本地 `YYYY-MM-DD HH:MM`，批量同一分钟 |

## 12. 新增一套代码精讲牌组：照做清单

> 本节是轨道 B（固定六段式框架教学）的清单。**解读真实业务工程/多模块仓库并产出解读笔记**走轨道 D：先读 `references/code-interpretation.md`，用 `code_scan.py` + `interpret_init.py` 起步，不要套用下面的固定 6 子牌组。

1. 读源料：`00-源料/<技术栈>/`，确认版本（M8.2 / M8.4 / 鸿蒙 API 版本），不同版本必须分开建牌组。
2. 定 6 个子牌组名，写 `deck.json`（放 `gen/`；存量项目的构建脚本在 `_过程/`），分配 id（第 11 节）。
3. 写 3 张样卡（qa / cloze / img 各 1），`build_codewalk.py --check` 通过后给用户抽检。
4. 按子牌组批量写卡，每批 15–20 张，随时 `validate_codewalk.py`。
5. 画 2 张图解（语法地图 + 六个坑），放 `figs/`，挂成看图卡。
6. 出正式包到 `10-牌组/<分类>/<牌组>/`，生成总表 md/html。
7. 视需要写 `使用说明.md`（版本差异、更新方式）；构建脚本与 spec 放 `gen/` 或 `_过程/`，不要散在根目录。
8. 跑 `make_index.py` + `check_decks.py`，0 问题再交付。

## 细节参考

- 微信读书轨道 C 的双页换算、章节边界判定、页码复核规则、OCR 校对清单与实战数据：`references/weread-workflow.md`
- 书籍解读方法论（三层结构、六类解读知识点、原文/解读分层、配图策略、失败模式、书籍整体介绍口径）：`references/weread-interpretation.md`；模板：`templates/书籍介绍.md`、`templates/解读笔记.md`、`templates/章节精读.md`
- **文章解读层（A2.5）**：元数据与溯源、可信度分级、六类解读知识点、事实标注口径（不联网）、概念表与单篇内对齐、时效性、配图与 OCR、与轨道 C/D 的边界、失败模式与自查清单：`references/article-interpretation.md`；模板：`templates/文章解读.md`、`templates/文章精读.md`
- 代码工程解读轨道 D：模式选择、侦察/读码/拆套/溯源/覆盖/维护全流程与命令：`references/code-interpretation.md`
- 技能工程解读轨道 E：技能清单/frontmatter/包漂移/安装链/IDE 部署/供应链风险与六维写法：`references/skill-interpretation.md`
- **示例代码卡**（知识卡内嵌 `<pre class="code">`：行宽/行数/注释/输出/批量补代码/手机端 CSS 与验收/坑表）：`references/example-code-cards.md`；脚本 `scripts/inline_code.py`（stats / normalize / inject）、`scripts/mobile_check.py`（390px 逐卡查横向溢出）
- 笔记方法、七类知识点问法、题型规则、原子性自检、正反例：`references/note-methods.md`
- 支持的格式矩阵、分块规则、文件夹遍历、出处生成、失败处置：`references/ingest-formats.md`
- 五套样式对照、信息条规格、新增样式的步骤：`styles/README.md`
- 包结构、schema、字段分隔符、媒体映射：`references/anki-format.md`
- 仓库分类、完整 ID 台账、模型字段、CSS、历史坑与校验矩阵：`references/repo-mode.md`
- 工程结构图（目录树/模块分层/包结构）的两种模式、schema、参数、坑表与验图回路：`references/diagram-trees.md`
- 代码架构/UML/逻辑图（架构/类/时序/流程/ER/状态机）的选型决策、六类 spec 字段、挂卡与坑表：`references/code-diagrams.md`；样例 `tests/code_diagram/specs/`
- 第一次搭流水线或给技能加能力：先读 `docs/新手从0到1开发指南.md`（最小闭环 → 接线六处 → 兼容红线 → 回归三层）。
- 只在需要排查包结构、跨平台路径或整理仓库时读对应文件。
