> 分轨参考。两字段批量制卡以 [主流程](../SKILL.md) 为准；入口选择、截图、OCR、页码等全流程命令细节见 [微信读书工作流](weread-workflow.md)。下文中直接合并、修改 gen、导入、维护和历史五字段命令只适用于相应的独立任务，不能用于已启用台账的专题。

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
- 卡片写 `image_origin`：`book`（书中裁图）/ `self`（自绘）/ `code`（工程结构图）/ `web`（网页·公众号原文配图）/ `ai`（仅专题总结图，`image_scope=topic`，每专题最多 1 张）；自绘图图注以「自绘：」开头，AI 专题图图注以「专题图：」开头，都不得冒充原书插图。单卡禁止 AI 图。
- 口径与失败模式见 `references/weread-interpretation.md`。

**③ 专题总结图（每次必做）+ 按需补单卡本地主题图（单卡禁止 AI）**

书中裁图与自绘结构图只覆盖一部分卡，其余真正需要图解的卡用 `card_illustration.py --point-id` 补本地主题图（`references/topic-illustrations.md`，0 积分）：

```bash
# 结构图（archify）
python3 $SKILL_DIR/scripts/card_illustration.py diagram --atoms "$OUT"/plan/atoms/part-*.json \
  --point-id <point_id> --type workflow --spec wf.json
# 纸感主题图（draw.io 优先，兜底 Pillow）
python3 $SKILL_DIR/scripts/card_illustration.py render --cards "$OUT/gen/cards.json" \
  --point-id <point_id> --provider drawio
# 单卡 AI 绘图已停用（spec 报错退出；attach --origin ai 写回单卡会被拒绝）
```

- 已有配图（书中裁图/自绘图/结构图）且文件存在时默认保留；`render`/`diagram` 只补缺图卡（加 `--force` 才重画）。
- 正面图只表现主题，不写背面答案；图注写「看什么」。

### C4. 解读笔记（全书 + 章节）

用 `templates/解读笔记.md` 与 `templates/章节精读.md`：

- 全书第 0 块：书籍整体介绍（C0.6 产出的 `notes/书籍介绍.md`：封面、评分、主要章节、阅读建议），解读稿文首嵌摘要；
- 全书一页：一句话主张、作者在反对什么、三条主线、论证骨架（前提/结论/最脆一环）、我的反驳；
- 每章一篇：主线句、3–8 条关键命题、≤3 段原文摘录、图解、我的批注、本章判据表；
- 六类解读知识点（主张 / 论证链 / 概念 / 案例 / 前提假设 / 边界反例）与问法见 `references/weread-interpretation.md`；
- 每次专题必须有 1 张 专题总结图（`card_illustration.py topic` 默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回（`image_origin=self`、`image_scope=topic`；显式 `--ai-backend online` 才走公网 AI 生成 1 张/专题（缺省/auto 本机可用优先本机 ai_local））、图注「专题图：」开头，旧专题兼容才加 `--allow-no-topic-image`）；其余按需，每章可至少 1 张图（书中裁图或自绘），但不要求每张卡都有图；单卡禁止 AI 绘图。

出卡时：

```bash
python3 $SKILL_DIR/scripts/check_cards.py --cards "$OUT/gen/cards.json" \
  --chunks "$OUT/ingest/chunks.json" --profile book \
  --quote-source "$OUT/source"
```

- `--profile book`：默认要求至少 1 条 专题总结图（缺专题图 `topic_illustration_required`）；其余按需配图，按比例下限 20%、上限 50% 给建议告警；旧专题兼容可加 `--allow-no-topic-image`（`--allow-no-self-image` 同义别名）。`--quote-source` 校验卡内引用逐字可查（`quote_not_verbatim` / `quote_too_long`）；`image_origin` 与 `figure-map.json` 交叉校验。
- A1–A7、guid 规则、子牌组策略完全不变。
