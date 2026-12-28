# 文章解读方法论（公众号 / 微信文章 / 网页文章）

> 轨道 A 的**解读层**口径（A2.5）。`note-methods.md` 管「一块文字怎么拆成卡」，本文管「一篇文章怎么读成自己的解读」。
> 一句话区别：拆点解决「记住」，解读解决「读懂 + 能用 + 能反驳」。
> 与 `weread-interpretation.md`（书籍）的差别：文章**没有页码与书中裁图**，但有**原文链接、外链引用链、营销噪声与时效性**，
> 所以溯源与可信度分级是文章场景的第一等工作。

## 一、四条底线

1. **转述为主，短引用为辅**：每张卡最多 1 处直接引用、不超过 80 字；原文与图片只留本机（`source/`），不整篇外发、不进公开文档。
2. **原文 / 转述 / 我的判断必须分层**：卡与笔记都要能看出哪句是作者说的、哪句是我转述的、哪句是我自己的判断。
   字段 `layer` 取 `source` / `read` / `mine`；`check_cards.py --profile article` 下**缺 layer 是硬错误**。
3. **不编造**：作者、公众号、发布时间、平台判定抓不到就写「未获取」，**绝不补一个看起来合理的值**；
   数字、机构、案例必须能在原文或 `plan/claims.json` 找到。
4. **不联网核实**：本流程**不做外部事实核查**。事实条目只有四种状态——
   `unverified`（原文声称·未核实）/ `self_contradict`（原文内部矛盾）/ `suspect`（存疑）/ `ocr`（OCR 待校对）。
   **没有「已核实」这一档**，解读稿必须写明「未做外部核实」，避免读者误以为已验证。

## 二、产物与流程

```text
source/  →  ingest/  →  plan/part-XX.md  →  ① article_init.py（骨架 + 候选）
                                            ② 你写解读稿 / 精读 / claims.json / concepts.json
                                            ③ 写 atoms（带 layer / kpoint / claim / image_origin）
                                          →  merge  →  check_cards --profile article  →  出包
```

| 层 | 要回答的问题 | 产物 |
|---|---|---|
| 全篇 | 作者主张什么、反对什么、靠什么论证、哪里不成立 | `notes/解读-<文章>.md`（`templates/文章解读.md`，一页十块） |
| 小节 | 这一节在全篇里干什么、给出哪几条判据、留了什么坑 | `notes/精读-<序号> <小节>.md`（`templates/文章精读.md`） |
| 事实 | 哪些数字 / 统计 / 引用 / 机构名需要标注 | `plan/claims.json`（脚本给候选 `claims.candidates.json`） |
| 概念 | 文中的术语怎么定义、与常识差在哪 | `plan/concepts.json`（候选 `concepts.candidates.json`） |
| 卡 | 哪几个命题值得背 | `plan/atoms/part-XX.json` |

**全篇层不写满**：一页以内。写不出「一句话主张」说明还没读懂，不要用小节摘要凑。

## 三、元数据与溯源（文章场景的第一等公民）

`fetch_web.py` 抓取时落 `source/fetch.json`（url / 标题 / 作者 / 公众号 / 发布时间 / 抓取时间 / 正文 sha1 /
图片清单 / 外链清单 / 推广信号 / 已写出的元信息键），文件头只用 `ingest_source.META_KEYS` 的键
（`原文地址` / `作者` / `所属平台` / `导出时间`）。

- **溯源链要闭合**：卡片 `source` 形如 `<文件> §<小节>（原文：<url>）`；解读稿元信息条写清作者、公众号、发布时间与平台判定。
- **抓不到就写「未获取」**：脚本会打印 `meta_missing:`，解读稿照实写，不要从正文语气猜作者。
- **正文 sha1 是归档凭据**：公众号文章会被删、被改版；`fetch.json` 里的 `content_sha1` + `fetched_at` 用来判断「我读的是哪一版」。
- **外链是作者依据**：`fetch.json.links` 里的链接要过一遍——它指向论文 / 官方文档 / 仓库的，是可追的依据；
  指向自家课程 / 报名页的，多半是推广。

## 四、可信度分级（解读前先判级）

| 判级 | 依据 | 解读时的处理 |
|---|---|---|
| 原创 · 有依据 | 平台判定「原创」，关键结论带外链或可复现的方法 | 正常解读，事实条目照标 `unverified` |
| 原创 · 无依据 | 原创但通篇断言、无出处、无方法 | 主张卡照出，事实条目集中标 `suspect`，解读稿写明「无出处」 |
| 转载 / 未声明 | 平台判定「转载」或「未声明」 | 溯源到原出处；不得把转载文当一手资料 |
| 软文信号 | `promo_signals` 命中（限时 / 报名 / 课程 / 咨询 / 加微信 / 扫码领 / 往期推荐） | 推广段落不出卡；把「作者主张」与「卖什么」分开写 |

判级写进解读稿元信息条；软文信号**只标记不自动删**，删不删由解读人按上下文决定。

## 五、六类解读知识点（补在七类技术知识点之外）

| 类型 | `kpoint` | 识别特征 | 问法模板 | 题型 |
|---|---|---|---|---|
| 主张 / 论点 | `claim` | 「我们认为」「本文要说明」「真正的问题在于」 | 作者的核心主张是什么？它反对的另一种说法是什么？ | qa |
| 论证链 | `chain` | 「因为…所以」「由此可知」「首先/其次/因此」 | 作者用什么前提推出这个结论？抽掉哪个前提结论就塌？ | qa（配 `chain` 图） |
| 概念 | `concept` | 「所谓 X」「X 指的是」「区别于」 | 作者定义的 X 和常识里的 X 差在哪？ | qa / cloze |
| 案例 | `case` | 具体公司、实验、历史事件 | 这个案例想证明什么？换成反例会怎样？ | qa |
| 前提假设 | `premise` | 「在…条件下」「假设」「只要」 | 这套方法默认了什么条件？条件不成立时先崩哪一步？ | judge / qa |
| 边界 / 反例 | `bound` | 「除非」「局限」「不适用于」 | 结论在什么范围内成立？超出边界会怎样？ | judge / qa |

写作要点：

- **主张卡背面要给「它反对什么」**，只写主张等于没读。
- **论证链卡**背面按「前提 → 主张 → 结论」写三条；缺一条就不是论证链，是观点。
- **前提假设卡**最容易出高分卡：作者没明说、但结论依赖的条件。
- **金句不做孤立摘抄卡**：只能做成「这句话在支撑哪个论点」。
- `check_cards.py --profile article` 会检查：全篇至少 1 张 `claim` 类卡、至少 1 张 `premise`/`bound` 类卡，
  且「转述 + 我的判断」占比 ≥15%——否则判为摘抄式解读。

## 六、事实清单怎么写（`plan/claims.json`）

```json
{"claims": [
  {"id": "C01", "text": "据 IDC 数据，2024 年中国 XX 市场增长 37%", "chunk_id": "ABC-0004",
   "status": "unverified", "note": "", "addressed_in": "notes/解读-XX.md §事实清单摘要"},
  {"id": "C02", "text": "文中先说「不需要训练」后又说「需要少量标注」", "chunk_id": "ABC-0009",
   "status": "self_contradict", "note": "两处相隔两节，结论依赖后者",
   "addressed_in": "notes/解读-XX.md §我的反驳与疑问"}
]}
```

- 候选由 `article_init.py` 从原文抽（数字 + 单位 / 年份 / 「据…显示」/ 成对引号长句 / 外链），**脚本只给候选，状态一律 `unverified`**。
- 状态只有四种（见底线 4）；`self_contradict` / `suspect` / `ocr` 三种**必须被处理**：要么有卡引用它的 id，
  要么在 `addressed_in` 写清解读稿哪一节交代了它，否则 `check_cards` 报 `claim_unaddressed`。
- 卡背出现数字 / 统计时，在 atom 里写 `"claim": "C01"`；没标且清单里对不上数字，会报 `claim_unmarked`。

## 七、概念表与单篇内对齐

`plan/concepts.json` 每条：`term` / `definition`（转述 ≤80 字）/ `diff`（与常识或相邻概念的差别）/ `chunk_id` / `obsidian_page`。

- **单篇内对齐**：`obsidian_page` 填本次 `merge` 产出的概念页名，保证「文章里的术语」与「笔记里的概念页」是同一套命名。
- **不跨篇查重**：本流程不读用户既有 vault / Anki 库，也不做跨文章冲突检测；同术语在不同文章里定义不同，
  先在解读稿「我的反驳与疑问」里记一条，留给后续人工合并。
- 术语只在**文中被定义过**时才建概念页；顺带提一句的专有名词不建。

## 八、时效性

- 发布时间写进解读稿元信息条；卡片 `source` 已带原文链接，回查时能对上版本。
- 结论带明显时代前提时（版本号、榜单、「最新」「目前」），卡面写成「按 <年份> 的说法：…」，不要写成 timeless 事实。
- 抓不到发布时间就写「未获取」，并在该卡的 `claim` 备注里写「时效未知」。

## 九、配图：原文图优先 + 按需本地主题图（AI 专题总结图本机模型优先、公网 1 张/专题）

- 默认口径：**每次专题至少 1 条笔记带 专题总结图**（`image_scope=topic`、`image_origin=self` 本地自绘（默认）/ `ai_local`（本机离线模型，`--provider ai` 默认 `auto` 可用即直出）/ `ai`（显式公网 AI，`--provider ai --ai-backend online`，每专题最多 1 张）、图注「专题图：」开头，缺图报 `topic_illustration_required`）；**其余配图按需；公网 AI 禁止单卡，本机离线模型可用时单卡可用 `render --provider ai-local`（`image_origin=ai_local`，图注「AI图：」开头）**，不是每张卡都要图。完整规则见 `references/topic-illustrations.md`。
- **原文图**：`image_origin: "web"`，图只能来自 `source/media/`（或 `ingest/media/`），`check_cards --web-media-root` 会校验。装饰图（头像、二维码、尾部 banner）不挂；图注写「看什么」，不写「示意图」。
- **自绘图**：文中没有、但「看图才懂」的机制 / 层级 / 对比 / 论证链，用 `concept_diagram.py`（`flow` / `tree` / `compare` / `chain` / `timeline`），或 `card_illustration.py diagram`（archify）/ `render --provider drawio`（兜底 Pillow）；图注以「自绘：」开头，`image_origin: "self"`。
- **按需补单卡主题图**：只给真正需要图解的卡用 0 积分本地绘制：结构/机制关系用 `diagram` 或 `concept_diagram.py`，纸感主题图用 `render --point-id --provider drawio`（`image_origin: "self"`，图注「自绘：」开头）。本机离线模型可用时单卡也可用 `render --point-id --provider ai-local`（`image_origin: "ai_local"`，图注「AI图：」开头，0 公网积分）；单卡公网 AI 绘图（`spec` / `attach --origin ai`）已停用。画面只表现主题与概念关系，**正面不剧透答案**。
- **一图流 / 长图文章**：先跑 `article_ocr.py` 把图里的文字补成 `source/<标题>-OCR补充.md`（标「待人工校对」），
  再走 ingest。OCR 文本进卡时，事实条目标 `status: "ocr"`，引用不得当作逐字原文。
- 一图最多挂 3 张卡且问法不同；配图比例按 `--profile` 给建议告警（tech 15–45% / book 20–50% / article 20–45%），只为需要的卡配图。

## 十、与轨道 C / D 的边界

| | 文章解读（本篇） | 书籍解读（轨道 C） | 代码解读（轨道 D） |
|---|---|---|---|
| 素材 | 公众号 / 网页文章 | 微信读书书籍 | 真实代码工程 |
| 溯源主键 | 原文链接 + 小节名 | 章名 + 小节（页码会漂） | `file:line` |
| 图 | 原文图 `web` + 自绘/主题图 `self`/`ai_local`/`ai` | 书中裁图 `book` + 自绘/主题图 `self`/`ai_local`/`ai` | 工程结构图 `code` + 主题图 `self`/`ai_local`/`ai` |
| 特有工作 | 元数据、可信度分级、推广信号、时效、OCR | 章节地图、OCR 校对 | 侦察、生命周期六段、模块覆盖 |
| 共用 | 六类解读知识点、`layer` 分层、引用 ≤80 字、出卡链路 A3–A7 | | |

## 十一、交付前自查 8 问

1. 解读稿十块是否齐全，还有没有 `> 待确认` 残留？
2. 元信息条里的作者 / 公众号 / 发布时间是抓到的，还是我猜的？（猜的一律改回「未获取」）
3. 有没有至少 1 张「作者在反对什么」的主张卡？全篇只有定义卡 = 解读失败。
4. 有没有至少 1 张前提假设 / 边界卡？
5. `claims.json` 里 `self_contradict` / `suspect` / `ocr` 的条目，是否都被卡或解读稿处理了？有没有出现「已核实」？（不允许）
6. 推广段落有没有被当成作者主张出卡？
7. 引用能不能逐字回到原文？`--quote-source` 有没有报 `quote_not_verbatim`？OCR 段落是否注明出处为 OCR？
8. `check_cards.py --profile article` 是否 0 problem？

## 十二、常见失败模式

| 失败 | 表现 | 纠正 |
|---|---|---|
| 摘抄式解读 | 全篇定义卡，没有主张 / 前提 / 边界 | 强制 1 张主张卡 + 1 张前提假设卡；`kpoint_structure` 会告警 |
| 把解读当原文 | 卡面出现「其实 / 我认为」但 `layer` 缺失 | article 档下缺 layer 直接报错；补 `layer=mine` 并把评价与判据分开 |
| 编造元信息 | 作者 / 发布时间是「看起来像」的值 | 抓不到写「未获取」，`meta_missing:` 是线索不是许可 |
| 软文当主张 | 课程 / 报名话术被拆成卡 | 看 `promo_signals`，推广段落不出卡 |
| 事实当已验证 | 解读稿写「经核实」「确实如此」 | 本流程不联网，只能写「原文声称·未核实」 |
| 引用过长 | 整段抄原文，一张卡 200 字 | 引用 ≤80 字，其余转述 |
| OCR 当原文 | 长图识别结果被逐字引用 | 标 `status=ocr`，解读稿注明出处为 OCR，引用前对照原图 |
| 图册化 | 一张图挂 5 张卡，或给所有卡凑无关装饰图 | 一图 ≤3 卡；只给需要图解的卡配主题图 |
| 自绘图/AI 图冒充原图 | `image_origin` 缺失或写错、图注写「原图」 | 自绘图图注以「自绘：」开头；公网 AI 仅允许专题总结图（`ai` + `image_scope=topic` + 图注以「专题图：」开头）；本机离线模型可用于专题总结图（`ai_local` + `image_scope=topic`）或单卡（`ai_local` + 图注以「AI图：」开头）；单卡公网 AI 禁止 |
| 缺 专题总结图 | 卡检报 `topic_illustration_required` | 跑 `card_illustration.py topic --atoms OUT/plan/atoms/part-*.json`（旧式独立 merge 用 `--cards OUT/gen/cards.json`）默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回；旧专题兼容可加 `--allow-no-topic-image` |
| 时效丢失 | 2023 年的结论写成 timeless 事实 | 卡面写「按 <年份> 的说法」，或标 claim 备注 |
