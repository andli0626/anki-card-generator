# 拆点与笔记方法（Zettelkasten × 康奈尔 × 费曼）

这份文件是「怎么把一段文档拆成知识点，再变成卡」的执行口径。脚本按它做确定性约束，Agent 按它写内容，`check_cards.py` 按它验收。

## 一、三条支柱

| 支柱 | 来源 | 硬标准 | 违反的表现 |
|---|---|---|---|
| 原子化 | Zettelkasten 卡片笔记 | 一张卡只承载**一个命题**，20 秒内能被回答完 | 一张卡问三件事、把一节内容压成一张 |
| 线索化 | 康奈尔笔记 | 正面是一个**可回答的问题**（不是话题名），背面是**判据清单** | 正面写「事务管理」、背面写整段原文 |
| 可判据化 | 费曼技巧 + 自测 | 能讲给外行听懂，能当 checklist 勾选；数字/术语必须原文可查 | 「注意规范」「整体良好」「详见原文」 |

## 二、拆分五步

1. **切块**：以标题栈为最小语义单位（脚本已做，见 `ingest-formats.md`）。
2. **找命题**：每块里问自己「这块在主张什么？」一块通常 0–2 个命题，长块最多 3 个。
3. **判类型**：套下面的七类之一，决定问法与题型。
4. **写问句**：正面只问一件事，句尾问号，不用「简述/谈谈/说明」这种作文题动词。
5. **写判据**：背面 2–4 条，每条可勾选；有数字、有边界、有反例最好。

## 三、七类知识点与问法模板

| 类型 | 识别特征 | 问法模板（选一条） | 题型 |
|---|---|---|---|
| 定义 | 「X 是指/称为/定义为」 | 「X 是什么？和容易混淆的 Y 差在哪？」 | qa |
| 机制 / 因果 | 「因为…所以」「通过…实现」 | 「为什么必须先做 A 再做 B？跳过会怎样？」 | qa |
| 对比 / 区别 | 「相比/区别/而/不同」 | 「A 和 B 的关键差别是什么？选错会出什么问题？」 | qa / mcq |
| 流程 / 步骤 | 「先…然后…最后」「步骤 1/2/3」 | 「上线前必须按顺序做哪几步？漏一步会怎样？」 | qa / cloze |
| 数值 / 阈值 | 数字、百分比、版本号、超时 | 「X 的默认值是多少？调到 Y 会有什么后果？」 | cloze / qa |
| 易错 / 坑 | 「注意/常见问题/不要」 | 「这段配置最容易错在哪？错的表现是什么？」 | judge / qa |
| 示例 / 代码 | 代码块、配置片段、命令 | 「这段代码少判了什么？删掉这行会怎样？」 | qa(code) / cloze |

## 四、康奈尔三区 → Anki 字段

| 康奈尔 | 内容要求 | 落到 Anki（两字段模型） | 落到笔记 |
|---|---|---|---|
| 线索栏 | 一个短问句 / 一个关键词提示 | **正面**：问句（≤60 字） | 笔记表格「线索」列 |
| 笔记区 | 2–4 条判据，带数字与边界 | **背面**：`<ul><li>…</li></ul>` | 表格「笔记」列 |
| 总结栏 | 一句话（≤30 字）说清「记住什么」 | 背面末尾 `<p class="tip">一句话：…</p>` | 表格「总结」列 + Obsidian `> [!summary]` |
| — | 分类 / 生成时间 / 出处 | 背面底部 `div.meta` | frontmatter `category/created/source` |

## 五、题型与出题规则

默认配比：**问答 80% / 填空 12% / 判断 4% / 选择 4%**（问答为主，其余题型合计 20%；可调范围与理由见 SKILL.md）。

| 题型 | 什么时候用 | 硬规则 |
|---|---|---|
| `qa` 问答卡 | 概念、机制、对比、流程、代码 | 一卡一问；背面 2–4 条；答案能被勾选 |
| `cloze` 填空 | 术语、命令、参数、公式、枚举项 | 一句只挖 1 空；挖的必须是原文定义过的词；`Extra` 写判据不重复原文 |
| `judge` 判断 | 易混淆命题、常见误区 | 陈述必须能在原文找到依据；背面写「答案：正确/错误 + 错在哪一条 + 正确表述」 |
| `mcq` 选择 | 边界条件、参数取值、版本差异 | 4 个选项，干扰项来自原文真实混淆点；背面逐项写「为何错」；凑不出 3 个干扰项就降级成 qa |

**比例是上限指引**：内容不支持某类就少出，绝不为了凑比例造题。真实分布写进 `plan/type-mix-report.json`。

## 六、密度与取舍

- 标准密度：每千字 **3–6 张**；单个切块 0–2 张；上限按 `--max-cards` 先到先得。
- 只保留「可考、可用、可判」的内容：纯背景叙述、客套话、版本历史、目录页不出卡。
- 同一命题只出一张：换个说法再来一遍就是重复卡（`check_cards.py` 相似度 ≥0.86 会拦）。
- 宁可少一张，不要多一张背不下来的卡。

## 七、原子性自检 5 问

1. 这张卡正面能不能在 20 秒内答完？
2. 正面是不是只有一个问号、只问一件事？
3. 背面是不是 2–4 条能被勾选的判据，而不是一段散文？
4. 卡里的数字、术语、命令，原文能不能找到？
5. 换一个人只看这张卡，能不能判断自己答对没有？

五问有任一为「否」，重写这张卡。

## 八、正例 / 反例

**反例 1（复合问题）**
> 正面：Spring 事务的传播机制、失效场景和配置方式分别是什么？
> 背面：传播机制有 REQUIRED、REQUIRES_NEW……失效场景包括自调用、非 public 方法……

改后（拆三张，一张一个命题）：
> 正面：同一个类里 A 方法直接调用带 @Transactional 的 B 方法，事务为什么不生效？
> 背面：① 自调用不走代理，注解不生效；② 修法：注入自身代理或拆到另一个 Bean。

**反例 2（抄原文）**
> 背面：`F10 框架的产品组件体系大致划分为底层核心框架、上层框架组件以及独立部署的支撑服务三个层次。`

改后（判据化）：
> 背面：① 核心框架 = jar 包，Spring + Boot + Cloud 底座；② 框架组件 = jar 包，内嵌使用；③ 支撑服务 = war 包，独立部署；判据：发布形式能区分三者。

**反例 3（空话答案）**
> 背面：注意规范，保持代码整洁，整体良好即可。

改后：
> 背面：① 必填项必须有 `@Required`，否则前端可绕过；② 校验失败返回 `code != 0`，前端据此提示；③ 只做前端校验等于没校验。

## 九、Obsidian 双链笔记规范

对齐本机 `LLMWiki-项目/wiki` 的既有写法：

- **资料页** `source-<文档名>.md`：frontmatter `tags: [source, <主题>]`、`type: source`、`source: "<文件名>"`；正文按章节列要点，每节末尾 `来源：[[source-<文档名>]]`。
- **概念页** `<概念>.md`：frontmatter `tags: [concept, <主题>]`、`type: concept`、`source: "[[source-<文档名>]]"`；正文顺序为 一句话主张 → 判据（`## 判据`）→ `## 关联`（`[[相关概念]]`）→ `## 出处`。
- **索引**：不整篇重写 `index.md`，只产出 `index.snippet.md` 片段（按「资料摘要 / 实体 / 概念」分组），由人或脚本追加。
- **日志**：`log.snippet.md` 记一行「YYYY-MM-DD 导入 <文档>，新增 N 张卡、M 条笔记」。
- 断链为零：`[[目标]]` 必须能对上本次生成的笔记名或已存在的笔记名，否则 `plan_cards.py merge` 报 `broken_links`。

## 十、专题总结图（每次必做）+ 按需本地主题配图（AI 仅专题图 1 张/专题）

**默认口径：每次生成一个专题，至少 1 条笔记要带一张「专题总结图」**（默认本机离线模型可用就直出 `image_origin: "ai_local"`、`image_scope: "topic"`、图注「专题图：…」，0 公网积分；本机不可用才降级本地非 AI：`image_origin: "self"`、图注「专题图：…（自绘）——…」；显式 `--ai-backend online` 才走公网 AI 生成 1 张/专题、`image_origin: "ai"`，消耗 1 次积分），让学习者一眼看懂整个专题是什么；**其余配图按需且禁止单卡 AI**，不强制每张卡有图。`check_cards.py` 默认校验专题总结图（缺图 `topic_illustration_required`）与 AI 配额（非专题 AI 图 `ai_image_non_topic`、超配额 `ai_image_over_budget`），并按 `--profile` 给比例建议告警。只有专题明确要求每卡有图时才加 `--require-all-images`；`--allow-missing-image` 仅为旧命令兼容，旧专题续写可加 `--allow-legacy-ai`。完整流程见 `references/topic-illustrations.md`。

**专题总结图一条命令（必做，默认本机模型可用直出 ai_local、不可用降级非 AI）**：

```bash
python3 card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json   # 一条命令直出并写回：本机模型可用直出 ai_local；不可用降级 draw.io/Pillow 本地非 AI
# 旧式独立 merge 已有 gen/cards.json 用 --cards gen/cards.json；--outline outline.json 可手工指定板块
# 默认已本机优先；仅用户明确要求公网 AI 才加 --ai-backend online（每专题最多 1 张）：出 topic-prompt.md → AI 出图到 items[0].out → attach --spec figs/illustrations/topic-spec.json
```

默认挂在第一条尚无配图的笔记上（可用 `--point-id` / `--kid` 指定，不新建总览卡）；总览图只取专题名/板块/概念/标题短句，不读 `back`/`extra`，撞答案片段的词自动过滤、残留报 `illustration_spoiler_risk`。

**其余配图选图顺序（全部 0 积分，禁止单卡 AI）**：

1. **原文图优先**：`part-XX.md` 的「本批可用配图」、书中裁图（`book`）、网页原文媒体（`web`）、工程结构图（`code`）。界面截图、架构/分层图、流程图、状态迁移图、前后对比图、报错截图、趋势图，以及书籍解读里的主张/论证链/前提假设关系图，能解释主题就挂。
2. **自绘结构图**：原文没有、但机制/层级/对比/论证链看图更清楚时，用 `concept_diagram.py`（`self`，图注「自绘：」开头）；五种图型 `flow / tree / compare / chain / timeline`。
3. **按需主题图（本地绘制，0 积分）**：结构/流程/时序/层级/架构/生命周期图用 `card_illustration.py diagram --point-id <id> --type … --spec …`（archify，写回 `self`，图注「自绘：」开头）；纸感主题图用 `render --point-id <id> --provider drawio`（兜底 Pillow）。单卡 AI 绘图（`spec` / `attach --origin ai`）已停用。单卡图均不计入专题必做项。简单定义、单条命令/数值卡可不配图。

**硬规则**：

- **正面不剧透**：问答/判断/选择/代码卡的图渲染在正面，画面与图注只表现主题和概念关系，不能写背面答案、结论或判据要点；填空卡的图显示在答案面，可适度强化答案。
- **图注写「看什么」**：如「自绘：主题图「检索练习」——先看中心概念与分支关系」，不要只写「图片」「示意图」。
- **一图一信息点**：同一张图最多挂 3 张卡且问法不同；超过报 `image_overused`。
- **不冒充来源**：自绘图写 `self`、AI 专题总结图写 `ai`（仅 `image_scope=topic`）；`book` / `code` / `web` 必须真有来源（`--figure-map` / `--web-media-root` 会校验）。AI 图只做专题概念示意，不做装饰插画、不伪造原书插图/真实截图/真人肖像/品牌 logo，也不拿网图冒充原文图。
- **手机可读**：竖版或 4:3 主题图，宽 ≤1440px（`attach` 会自动缩超宽图）；生成后打开 PNG 复核中文无方框、文字没被裁、关系一眼懂。

```bash
# 按需单卡主题图（本地绘制，0 积分；--point-id 可多次，只处理选中卡）
python3 card_illustration.py render --cards gen/cards.json --point-id 2 --provider drawio
python3 card_illustration.py diagram --cards gen/cards.json --point-id 3 --type workflow --spec wf.json
# 单卡 AI 绘图已停用：spec 直接报错，attach --origin ai 写回单卡会被拒绝

# 自绘结构图（五种图型 flow / tree / compare / chain / timeline）
python3 concept_diagram.py --spec figs/rag-flow.json --out figs/自绘-rag四段.png \
  --attach gen/cards.json --cards 3,7 --caption "自绘：四段流程，先看箭头再看第二步输入"
```

需要每张卡都有图时才加 `--require-all-images`（`attach --require-all` / `check_cards.py --require-all-images`）；旧专题暂不补专题总结图可临时加 `--allow-no-topic-image`（`--allow-no-self-image` 为同义别名）。

写法：

```json
{"type": "qa", "front": "这套框架从下到上分几层？",
 "back": "<ul><li>核心层</li><li>基础 UI 层</li></ul>",
 "image": "figs/illustrations/layers-框架分层-a1b2c3d4.png",
 "image_caption": "自绘：主题图「框架分层」——先看中心概念与分支关系",
 "image_origin": "self"}
```

- 已有配图且文件存在时 `render` / `diagram` 默认保留；需要重画加 `--force`。单卡 `image_origin` 只用原文来源（`book`/`code`/`web`）或 `self`；`ai` 只能出现在 `image_scope: "topic"` 的专题总结图上（每专题最多 1 张）。
- 口径与失败模式见 `references/topic-illustrations.md` 与 `references/weread-interpretation.md` 第五节。

## 十一、手机阅读写作规则（AnkiDroid / Anki Mobile 为主场景）

样式层已做断词、宽表横滑、安全区和大图放大，但**排版救不了内容本身**。写 atoms 时遵守：

1. **一卡一屏**：正面问题控制在 2 行内；背面 2–4 条判据、每条 1–2 行。超过一屏的答案先拆成多张卡（按步骤、维度、场景拆），不要把一整节笔记塞进一张卡。
2. **宽表转列表**：超过 4 列、或单元格是长句的表格，不要原样搬。改成「一个维度一张卡」或 `<ul><li>` 列表；必须保留的对照表控制在 3 列内（如「项 / 值 / 判据」），让手机不用左右拖太多。
3. **代码只留关键行**：5–15 行、能看出因果即可；长文件先截核心方法。行宽尽量 ≤72 半角字符，避免在手机上横向滚动后丢失上下文；泛型 `<T>` 等记得转义。
4. **一图一个信息点**：截图/结构图只承载一个要看的点，图注直接写「先看哪里、对比什么」。密字整页截图在手机上放大也难读，优先用 `weread_figures.py` 裁出表格/流程/代码块；一张图配多个问法时拆成多张卡。
5. **结构图走竖向**：`tree_diagram.py` 优先 `--rankdir TB`、单层节点 ≤15、总节点 ≤25；太宽的横图在竖屏上必然缩成蚂蚁字，宁可拆成总览/局部多张。
6. **术语和长链接可断**：不要在词中间手动插空格或零宽字符，样式会自动断行；命令、路径、URL 保持原文完整，便于长按复制。
7. **信息条从简**：分类/时间/来源由模板统一渲染，正文里不要再贴一长串文件路径；来源保留「文件 §章节」即可。
8. **写完用手机视角验收**：生成预览 HTML 后把浏览器宽度调到 390px（或直接手机打开），逐张看是否需要横滑大表、是否一屏读不完、图上的字是否可辨；不合格回到 atoms 拆卡，而不是靠缩小字号硬塞。

## 十二、解读层字段（文章 / 书籍解读）

拆点只解决「记住」；解读层多四个字段，让卡片能看出「哪句是作者说的、哪句是我的判断」。
**`plan_cards.py merge` 会原样透传这四个字段**（有则写、无则不写键）——不写它们的旧 atoms 产出与改动前逐字段一致。

| 字段 | 取值 | 含义 | 校验（`check_cards.py --profile article`） |
|---|---|---|---|
| `layer` | `source` / `read` / `mine` | 原文 / 我的转述 / 我的判断 | 缺失是**硬错误**；`read`+`mine` 占比 <15% 报 `layer_ratio_low` |
| `kpoint` | `claim` 主张 / `chain` 论证链 / `concept` 概念 / `case` 案例 / `premise` 前提假设 / `bound` 边界 / `def` 定义 / `mech` 机制 / `cmp` 对比 / `flow` 流程 / `num` 数值 / `pit` 易错 / `code` 代码 | 知识点类型 | 缺失/非法告警；全篇缺 `claim` 或缺 `premise`/`bound` 报 `kpoint_structure`（摘抄式解读） |
| `claim` | `plan/claims.json` 的 id | 卡背数字 / 统计 / 引用对应的事实条目 | id 不存在是**硬错误**；卡背有数字却没标报 `claim_unmarked` |
| `image_origin` | `web` / `self` / `ai`（`book` / `code` 沿用） | 图片来源 | 每次专题至少 1 条专题总结图（`scope=topic` + `origin` 为 `self`（默认本地）或 `ai`，缺 `topic_illustration_required`）；其余按需且单卡禁止 AI。`web` 的图必须能在 `--web-media-root`（原文媒体目录）找到；普通 `self` 图注以「自绘：」开头，专题图图注以「专题图：」开头（`self` 专题图还须含「自绘」；`ai` 仅允许 `scope=topic`，图注同样以「专题图：」开头） |
| `image_scope` | `topic` / `card`（可空） | 配图作用域 | `topic`＝专题总结图，是本专题必做项；`card` 或不写＝普通配图；非法值告警 `image_scope_invalid` |

- 文章场景 `image_origin` 写 `web`：媒体来源是文章而不是书，**别混用 `book`**；`--web-media-root $OUT/source/media` 会校验图确实来自原文。
- 事实清单状态只有 `unverified` / `self_contradict` / `suspect` / `ocr` 四种——**本流程不联网核实，没有「已核实」**；
  后三种必须被处理（有卡引用，或在 `addressed_in` 写清解读稿哪一节交代了它）。
- 出包时信息条会多一个 `原文 / 转述 / 我的判断` 徽标（仅当卡有 `layer`），不改变 guid 与媒体收集。
- 完整口径见 `references/article-interpretation.md`（文章）与 `references/weread-interpretation.md`（书籍）。
