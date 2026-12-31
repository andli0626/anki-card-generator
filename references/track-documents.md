> 分轨参考。两字段批量制卡以 [主流程](../SKILL.md) 为准。下文中直接合并、修改 gen、导入、维护和历史五字段命令只适用于相应的独立任务，不能用于已启用台账的专题。组件库文档站逐页出卡（三表 + 示例画像）见 [UI 组件文档方法论](ui-component-docs.md)。

## 轨道 A：文档 → 笔记 → 卡片（六步，不可跳步）

用户给的是「文档」或「文件夹」时走这里。整套流程用几个脚本做确定性部分，语义拆点由你按分批任务包写。

### A0. 网页 / 公众号链接（脚本，可选但优先）

用户给的是 URL（公众号、知乎、博客、在线文档网页）时，**不要直接把 web_fetch 的文字存成 md**：公众号图片是 `data-src` 懒加载 + Referer 防盗链，纯文本抓取会丢掉全部配图，后面「按需主题配图」的原文图就无图可挂。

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
- 装饰图（头像、二维码、公众号尾部 banner）也在 media 里，拆点时按 A3 的主题相关原则挑，不要全挂；没被原文图覆盖的卡用 `card_illustration.py` 补主题图。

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

默认产出 `plan/brief.md`（摄取状态/失败跳过原因/章节建议/当次有效批次）、`plan/writing-rules.md`（共享写卡规则，只读一次）与紧凑 `plan/part-XX.md`（批次头 + 原文 + 按需精简图片清单），机器清单 `part-XX.json`、`split-index.json` 保留。`--inline-rules` 可恢复旧式每批内嵌完整规则、锚点与最多 60 条图片清单的自包含包。

`part-XX.md` 就是你写卡的唯一原文依据：**只许用里面给出的原文**，不得引入外部知识；未列入 `brief.md` 的旧批次忽略。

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

把 `atoms/part-01.json` 写回同目录。主流程默认只读 `plan/writing-rules.md`（已含原子化、线索化、判据化与四类题型/schema 规则），只有需要七类问法或康奈尔映射等扩展细节时才按标题查 `references/note-methods.md` 对应小节：

- **原子化**：一张卡一个命题，20 秒能答完；禁止一卡三问。
- **线索化**：正面是能回答的问句（不是话题名）；背面 2–4 条可勾选判据。
- **可判据化**：数字、术语、命令必须能在原文找到；禁止「注意规范」「详见原文」。
- 一张卡综合了两个小节时，atoms 里写 `"chunks": ["…-0004","…-0005"]`，让 grounding 同时查这两块；只写 `chunk_id` 会把另一块的数字误判为「原文找不到」。
- **文章解读层的四个字段**（A2.5 跑过或 `--profile article` 时写）：`"layer": "source|read|mine"`（原文 / 我的转述 / 我的判断）、`"kpoint"`（`claim` 主张 / `chain` 论证链 / `concept` 概念 / `case` 案例 / `premise` 前提假设 / `bound` 边界 / `def` 定义 / `mech` 机制 / `cmp` 对比 / `flow` 流程 / `num` 数值 / `pit` 易错 / `code` 代码）、`"claim": "C01"`（指向 `plan/claims.json`）、`"image_origin": "web|self|ai"`。`merge` 会原样透传进 `cards.json`；不写这些字段的旧 atoms 产出与改动前逐字段一致。

**专题总结图（每次必做）+ 按需主题配图（其余不是每张卡都要图，详见 `references/topic-illustrations.md`）**：

- 默认口径：每次专题必须生成 1 张 专题总结图（`card_illustration.py topic` 默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回 `image_origin=self`、`image_scope=topic`、图注「专题图：…（自绘）」开头；显式 `--ai-backend online` 才走公网 AI 生成 1 张/专题（缺省/auto 本机可用优先本机 ai_local）），`check_cards.py` 缺图报 `topic_illustration_required`；其余配图按需且单卡禁止 AI，不强制每张卡都有图，并按 `--profile` 给比例建议告警；只有专题明确要求每卡有图时才加 `--require-all-images`。旧专题兼容可加 `--allow-no-topic-image`（`--allow-no-self-image` 同义别名）。
- 选图顺序：先挑 `part-XX.md`「本批可用配图」里的原文图（`image_origin: web/book/code`），再自绘结构图（`concept_diagram.py`），其余真正需要图解的卡用 `card_illustration.py --point-id` 补本地图：结构图 `diagram --type … --spec …`（archify）或 `render --provider drawio`（兜底 Pillow）本地自绘（`self`，图注「自绘：」，0 积分）；单卡 AI 绘图已停用（`spec` 报错，`attach --origin ai` 写回单卡会被拒绝）；简单事实卡可不配图。
- 配图只说明主题，**正面不剧透**：问答/判断/选择/代码卡的图显示在正面，画面与图注不写背面答案、结论或判据；填空卡图在答案面，可强化答案。
- atoms 写 `"image": "<路径>"` + `"image_caption": "看这张图先看什么"` + `"image_origin"`；图注别写「图片」「示意图」这类空话。字段内嵌 `<img>` 也算有图，但优先用结构化 `image` 字段。
- 紧凑模式默认只列本批正文引用到的图片（每行 `路径` + 像素 + 块号，异常图附短提示），上限 20 张（`plan_cards split --media-list-limit` 可调，0 为不列）；完整图片列表始终在 `part-XX.json` 的 `media` 字段，`--inline-rules` 模式恢复最多 60 行带体积/提示的列表。先按块号对上原文上下文，再选真正解释主题的图。
- 一图最多挂 **3 张卡** 且问法必须不同；超过报 `image_overused`。
- **章节配图用 `scripts/weread_figures.py`**（C3.5）：`--detect` 先找候选图区 → 人工复核 → `--apply` 按卡号写回 `image`/`image_caption`/`image_origin` → 输出 `figure-map.json`；知识点自绘图用 `concept_diagram.py`，其余按需主题图用 `card_illustration.py --point-id`。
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
- 一张结构图最多挂 3 张卡，问法要不同（分几组 / 这层放什么 / 改动落在哪）；工程类笔记按需用 2–3 张（总览 / 内部 / 包结构），其余卡不强求配图（详见 `topic-illustrations.md`）。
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
