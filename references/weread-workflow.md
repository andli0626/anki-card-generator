# 微信读书章节 → 解读 → Anki：工作流与踩坑

> 本文是轨道 C 的详细参考。SKILL.md 只保留入口与命令，具体判定规则、参数选择、故障处置看这里。
> 经验来自四次实战：第 1 章（12 屏 / 第 10–32 页）、第 3 章（16 屏 / 第 54–84 页）、
> 第 4 章（10 屏 / 第 79–98 页），以及「只给导出笔记」的一次完整出卡。

## 1. 适用范围与前置条件

**先选入口，再决定要不要动 GUI**：

| 入口 | 素材 | 前置 | 动作 |
|---|---|---|---|
| A 笔记导出（默认） | 微信读书「笔记/划线/想法」导出 txt/md | 无 | `weread_notes.py` → A1 |
| B 截图包 | 已有 `pages/page_*.png` | 无 | 从 C2 开始 |
| C PDF/EPUB | 用户自有文件 | 无 | A1 `ingest_source.py` |
| D GUI 截图 | 客户端 + 屏幕录制/辅助功能权限 | macOS + pyobjc + Swift | C1 `weread_capture.py` |

D 入口的环境要求：

| 项 | 要求 |
|---|---|
| 系统 | **仅 macOS**（`screencapture -l`、Quartz CGEvent、Vision 都是 macOS 专有） |
| 应用 | 微信读书桌面版，已打开目标书籍；不要求登录态可见，但必须能看到正文 |
| 权限 | 屏幕录制 + 辅助功能均已授予；`osascript System Events` 在本环境常被拦截，不要依赖 |
| Python | `pyobjc-framework-Quartz`、`pyobjc-framework-Cocoa`、`Pillow` |
| Swift | `swiftc` 可用（Vision OCR 首次运行自动编译并缓存到 `~/.cache/anki-card-generator/`） |
| 输出 | 一个独立任务目录，如 `/Volumes/SanDis1TB/anki笔记/微信读书-第3章/` |

前置自检：

```bash
python3 -c "import Quartz, AppKit, PIL; print('gui deps ok')"
swiftc --version | head -1
```

> 环境不支持 GUI 时**立刻改走 A/B/C**，不要反复重试客户端操作。

## 2. 与轨道 A 的衔接

轨道 C 只做「把书变成可整理原文 + 章节地图 + 解读笔记」，语义拆点仍由模型完成；整理成 Markdown 后**自动接回轨道 A1–A7**：

```text
C0 选入口（A 笔记导出 / B 截图包 / C PDF / D GUI）
    → C0.5 章节地图（weread_map.py）
    → C1 逐屏截图（仅 D）→ C2 拆分/OCR/页码复核 → C3 整理 Markdown
    → C3.5 配图（书中图 --detect / 自绘图 concept_diagram）
    → C4.0 书籍整体介绍（weread_intro.py：封面 / 评分 / 主要章节 / 阅读建议，--check 校验）
    → C4 解读笔记（全书解读稿 + 章节精读）
    → A1 ingest_source → A2 plan_cards split → A3 atoms → A4 merge
    → A5 check_cards（--profile book --quote-source）→ A6 build_apkg + verify + preview
    → A7 可选导入 Anki（导入后内容级校验，退出码 5 即内容不符）
```

用户说「读取第 X 章并输出 Anki 笔记」时，**C3 之后不要停下来问**，直接继续 C3.5、C4 与 A1–A7 完成制卡。

A7 的导入不是「双击完事」：`--import` 会逐条比对包内字段与本机笔记、检查模型 CSS 是否含共享排版规范、图片是否落到 `collection.media`。章节包配图多、模板刚改过，**只查张数最容易漏掉「图是破的 / 还是居中」**。重制包后重导要再跑一次 `--check-only` 复核；本机同 id 旧模型没被覆盖 CSS 时加 `--sync-styling`。导入前先用 `findNotes` 按内容关键词确认本机是否真的已有这批卡（换过配置档或清空过牌组时，凭上次会话记忆判断「会翻倍」是错的）。

## 3. 双页换算与章节边界（最容易出错的地方）

### 3.1 页码换算

- 微信读书桌面版是**双页并排**：一屏显示两个页码，如 `54/55`、`56/57`。
- 方向键一次翻**一屏（2 页）**，不是单页。
- `--start 54` 表示从 `54/55` 这一屏开始；`--screens 16` 覆盖 54–85 页。
- 章节扉页通常在左页（如 54 页是 Chapter 3 标题、55 页是导语），仍按一屏计。

### 3.2 边界判定的正确顺序

1. **先看用户给的截图或当前窗口**，确认起始扉页屏。
2. 批量向前截图，宁可多截几屏，也不要靠猜页数。
3. 生成 contact sheet 做**粗看**，但**禁止用拼图缩略图读页码**——实战中把 `82/83` 肉眼误读成 `92/93`，导致多截了 11 张第 4 章的图。
4. 运行 `page-numbers`，以 `page-map.json` 的 OCR 复核结果为准。
5. 用**全尺寸缩小图**逐张确认边界屏：正文最后一屏 vs 下一章扉页。典型特征是「整页只有一个大标题的绿色扉页」。
6. 删除越界截图后，**重跑 pipeline**（旧 text/text2 必须清掉，否则会混进已删页的文本）。

`page-map.json` 的判定规则（2026-12 收紧，旧版「底部条出现该数字就算命中」会假通过）：

- `left_ok`：左页码只从左半页底部条取数；`right_ok`：右页码只从右半页底部条取数；
- 整屏同时 OCR 到成对的 `N/N+1` 也算通过（书页排版把两个页码印在一起时）；
- 出现不属于本屏的页码 → 记入 `mismatch_pairs`，`confidence=low`；`ok=false`；
- `right_absent_chapter_title`：右页读不到页码，但右页上半部 OCR 到 `Chapter N` / `第 N 章` / `本章小结`，视为**扉页合理缺页**，不算异常；
- 还会比对全书首末页与文件名区间，不一致时额外告警（多是混进了别的书或另一版本）；
- `ok=true` 才说明页码连续可信；`warnings` 非空时必须用增强截图人工复核，不要直接删页；批量流程加 `--strict`，有异常直接退出码 2 阻断。

## 4. 逐步操作

### C0 选入口 + 定位

1. 先看用户手上有什么：导出笔记 → 走 A；已有截图 → 走 B；PDF/EPUB → 走 C；什么都没有且 GUI 可用 → 走 D。
2. 入口 A：

```bash
python3 $SKILL_DIR/scripts/weread_notes.py --in ~/Downloads/笔记.txt --book "《思考，快与慢》" --out "$OUT"
```

解析器容错：`《书名》` 行归 meta、含句读的长句不误判成标题、`位置 3456`（阅读进度偏移）不当页码。产出 `source/<书名>.md`（划线转 `> 原文`、想法转 `> **我的批注**`）与 `<书名>.book.json`（章/划线/想法/字数/页码/`est_cards`）。解析后**先看 `book-map.md` 的章数与预估卡量**，与用户预期差太多说明导出格式变了，对照原文件调解析再往下走。
3. 入口 B：直接把 `pages/` 交给 C2。
4. 入口 D：用桌面控制能力列出窗口，找到微信读书的 window id 与当前页码；不在目标章节时 `--rewind N` 回翻 N 屏到扉页，或直接用 `--start`。

### C0.5 章节地图

```bash
python3 $SKILL_DIR/scripts/weread_map.py --notes "$OUT/source/<书名>.book.json" --out "$OUT"
python3 $SKILL_DIR/scripts/weread_map.py --chunks "$OUT/ingest/chunks.json" --book "<书名>" --out "$OUT"
python3 $SKILL_DIR/scripts/weread_map.py --notes ... --merge "$OUT/book-map.json" --set-status 3=已出卡
```

- 对齐主键 = 章序号 + 规范化章名；页码只作辅助（`--merge` 时页码变了只告警、保留旧值）。
- `book-map.md` 是给用户看的总览：章 → 页范围 / 屏数 / 预估卡量 / 状态（未开始 / 取原文中 / 已出卡）。
- 有地图后按章推进：一章一个子牌组，出一章勾一章，避免「18 屏截完才发现第 4 章漏了」。

### C1 截图

```bash
python3 $SKILL_DIR/scripts/weread_capture.py \
  --start 54 --screens 16 \
  --out "$OUT/pages" \
  --delay 0.55
```

- 缺省自动探测窗口 id；探测不到就用 `list_apps` 查到后传 `--window-id`。
- `--crop auto` 自动检测四周黑边；深色主题或检测异常时显式给 `--crop x,y,w,h`（第 1 章实测 `41,41,1868,2622`，含义 x,y,宽,高）。
- `--dry-run` 先打印将截哪些屏，确认页码换算无误再真跑。
- 单页 / 滚动模式加 `--mode single`（文件名为 `page_%03d.png`，步长 1 页）。
- 中途被打断后用 `--resume`：已存在且非空的截图跳过标题（仍按一次右键保持翻页节奏），窗口必须仍停在 `--start` 那一屏。
- `capture.json` 记录每屏 `ahash`，相邻帧完全相同会写 warning「翻页可能没生效」——先确认窗口焦点，再重截该段。
- 截图文件名是**预期页码**，不是实测页码；必须走 C2 复核。

### C2 拆分 + OCR + 页码复核 + 汇总

```bash
python3 $SKILL_DIR/scripts/weread_pipeline.py all --workdir "$OUT" [--clean] [--strict]
python3 $SKILL_DIR/scripts/weread_pipeline.py all --workdir "$OUT" --split-mode single   # 单页截图
```

- 拆分默认 `--split-mode gutter`：在中央 18% 区间找最暗列作为中缝，避免正文贴缝被切掉半个字；找不到明显暗列才回退中点。
- `--clean` 在 `all` 之前清掉 `text/`、`text2/`、`all_raw.txt`，避免删页后旧文本残留。
- `--strict` 有页码异常直接退出码 2，适合批处理；人盯的场合可以先跑不带 strict 的版本看告警。

产出：

| 文件 | 内容 |
|---|---|
| `text/page_*_L.png` / `_R.png` | 双页拆开的单页图 |
| `text2/*.png` | 放大 2× + 自动对比度 + 锐化后的增强图 |
| `text/*.txt` | OCR 文本（每页一份） |
| `page-map.json` | 页码复核结果，**判定边界以此为准** |
| `all_raw.txt` | 按页汇总，`===== PAGE n =====` 分隔 |
| `contact_sheet.png` | 缩略图拼图，只用于快速浏览 |

单图快速 OCR：`python3 weread_ocr.py --image <图>`（页码条建议 `--scale 3`）。

### C3 整理 Markdown

阅读 `all_raw.txt`，按章节结构还原。要求：

- 小节标题、表格、代码块**对照原截图重建**，不要照抄 OCR 的错位文本。
- 每节末尾嵌入对应截图：`![第55-56页 …](pages/page_055-056.png)`。
- 图片引用必须逐一验证存在：

```bash
grep -o 'pages/[^)]*' "$OUT/第3章_*.md" | sort -u | while read p; do
  [ -f "$OUT/$p" ] && echo "OK $p" || echo "MISSING $p"
done
```

- **OCR 必人工校对**：行尾断字、形近字（如「扌术」= 技术）、专有名词、URI、人名。图片与代码块以原始截图为准。
- 清理中间文件（text/、text2/、all_raw.txt、临时 png）后再交付，但保留 `pages/` 与 `page-map.json`。

### C3.5 配图：书中图重排 + 知识点自绘图

章节里的图/表/代码块不挂到卡片，Anki 就只剩纯文字；整屏截图直接挂也不行（字太小、大半是无关正文）。分两条路：**书中图裁出来**，**书中没有但看图才懂的自己画**。

**① 书中图：先自动检测，再人工勾选**

```bash
python3 $SKILL_DIR/scripts/weread_figures.py --detect --workdir "$OUT"
```

做法：用 `weread_ocr.py --json` 拿所有文字框当掩膜，把文字挖掉后剩下的连通墨迹块当候选图区，再按背景色众数剔空白。产出 `figures.candidates.json` + `figs/_review/candidates.png`。

- `--detect` 是启发式，**必须打开 candidates.png 勾选**：整页图版、双栏图表、空白页噪声都会进来。
- 跨中缝的流程图 / 表格 → `half: "LR"`（左右半页同 y 区间拼接，自动按 gutter 对齐）；整页图版 → `half: "full"`。
- 表格与代码块**不截图**：优先按 OCR + 原图重建成卡内 HTML 表格 / 代码块，手机可横滑、可搜索、可复制；只有版式复杂到重建失真时才退化为图。

```bash
# 2) 勾选后写 figures.json
#    {"chapter":"第3章 …","pages_dir":"pages","figs_dir":"figs","cards":"cards.json",
#     "figures":[{"name":"fig3-1-wsd.png","page":"page_056-057.png","half":"R",
#                 "box":[0.03,0.11,0.99,0.63],"caption":"图3-1 多义词消歧六段流程",
#                 "scale":1.6,"cards":[4,5,6]}]}
python3 $SKILL_DIR/scripts/weread_figures.py --spec "$OUT/figures.json" --preview
# 3) 看 figs/_review/contact.png 复核：图注被切/表格边线丢 → 调 box 重跑
python3 $SKILL_DIR/scripts/weread_figures.py --spec "$OUT/figures.json" --apply
```

- `half: L` = 文件名里的前一页，`R` = 后一页；`box` 用相对比例 `[x0,y0,x1,y1]`，跨章可复用。
- 裁后宽度 <800px 会标 `low_res` 并自动放大：应放大窗口字号重截该屏，别硬用糊图。
- `--apply` **默认保留**卡片已有 `image`（自绘图不会被抹），先写 `cards.pre-figures.json`，再写一份 `cards.pre-figures-<时间戳>.json`；整批替换必须显式 `--replace`；卡号越界直接退出、不落盘。
- 写回时补 `image_origin="book"` 与 `image_page`，并更新 `figs/figure-map.json`。
- 图注要写清图里的步骤/维度/数值（如「图3-2 四步流程：逻辑推理→一致性检查→完备性评估→不确定性处理」），别写「示意图」。
- 同一张图最多挂 3 张卡且问法不同；按需主题配图口径见第 7 节。

**② 自绘图：书中没有、但看图才懂**

```bash
cat > "$OUT/figs/rag-flow.json" <<'JSON'
{"type":"flow","title":"RAG 四段",
 "nodes":[{"id":"a","label":"问题改写"},{"id":"b","label":"向量召回"},
          {"id":"c","label":"重排"},{"id":"d","label":"生成并引用"}],
 "edges":[["a","b"],["b","c"],["c","d"]]}
JSON
python3 $SKILL_DIR/scripts/concept_diagram.py --spec "$OUT/figs/rag-flow.json" \
  --out "$OUT/figs/自绘-rag四段.png"
python3 $SKILL_DIR/scripts/concept_diagram.py --spec "$OUT/figs/rag-flow.json" \
  --out "$OUT/figs/自绘-rag四段.png" --attach "$OUT/gen/cards.json" --cards 3,7 \
  --caption "自绘：四段流程，先看箭头再看第二步输入"
```

- 五种图型：`flow`（机制/步骤）、`tree`（分类/层级）、`compare`（≤3 列对照）、`chain`（论证链，反驳边红色虚线）、`timeline`（时间演化）。
- **手机优先是硬要求**：默认竖排（TB）、宽 ≤1080px、节点 ≤12、节点标题 ≤14 字自动折行、边标签 ≤10 字、节点 16pt / 注释 11pt / 边 12pt；`--min-width 900` 时不足自动提高 dpi（上限 600）重渲染，宽度超 1080 告警。
- **出图必须打开看**：中文有方框（字体回退失败）、文字被节点裁掉、箭头交叉难读——按告警拆图或换图型，不要直接挂卡。
- `--attach` 写 `image` / `image_caption` / `image_origin="self"`，并自动给图注加「自绘：」前缀；元数据写 `<spec>.diagram.json`（不覆盖用户 spec）。
- 自绘图只能画**解释性结构**（流程、层级、对比、论证、时间线），不做装饰插画、不生成「看起来像照片」的示意图冒充原书插图。

**③ 按需补单卡本地主题图（不是每卡必配；单卡禁止 AI）**

每次专题必须先生成 1 张 专题总结图（`scripts/card_illustration.py topic --atoms ...` 默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回，`image_origin=self`、`image_scope=topic`；显式 `--ai-backend online` 才走公网 AI 生成 1 张/专题（缺省/auto 本机可用优先本机 ai_local），消耗 1 次积分）；书中裁图与自绘结构图未覆盖、但确实需要图解的卡，按需用 `scripts/card_illustration.py diagram --point-id`（archify）或 `render --point-id --provider drawio`（兜底 Pillow）本地补图（`references/topic-illustrations.md`，0 积分）；不是每张卡都要有图：

```bash
python3 $SKILL_DIR/scripts/card_illustration.py render --cards "$OUT/gen/cards.json" --point-id 5 --provider drawio
# 结构图（archify）：
python3 $SKILL_DIR/scripts/card_illustration.py diagram --atoms "$OUT"/plan/atoms/part-*.json \
  --point-id 5 --type workflow --spec wf.json
# 单卡 AI 绘图已停用（spec 报错退出；attach --origin ai 写回单卡会被拒绝）
```

- 已有 `book` / `self` / `code` 图且文件存在时默认保留；只给真正需要图解的卡补，已有图的卡不会被覆盖。AI 仅允许用于专题总结图（`image_origin="ai"`、`image_scope="topic"`、图注以「专题图：」开头，每专题最多 1 张），不冒充原书插图；单卡自绘图图注以「自绘：」开头；正面图不写背面答案。

### C4.0 书籍整体介绍（全书层第 0 块）

交付最前面先给「这本书是什么」：封面、评分（微信读书推荐值）、主要章节、阅读建议。口径见 `references/weread-interpretation.md` 第九节，模板 `templates/书籍介绍.md`。

```bash
# 1) 有封面/详情页截图：先认书（OCR 出书名/作者/字数/推荐值/点评人数）
python3 $SKILL_DIR/scripts/weread_cover.py --image cover.png --json > "$OUT/book-cover.json"
# 2) 生成 skeleton：元信息优先级 CLI > OCR > 笔记导出 meta；缺的写「未获取」
python3 $SKILL_DIR/scripts/weread_intro.py --out "$OUT" --book "<书名>" \
  [--cover cover.png] [--cover-from-pages "$OUT/pages"] [--notes-json "$OUT/source/<书名>.book.json"]
# 3) 补全「这本书讲什么」「阅读建议」后校验（退出码 1 = 占位符没清 / 建议没落到章号 / 评分换算越界 / 封面文件缺失）
python3 $SKILL_DIR/scripts/weread_intro.py --check "$OUT/notes/书籍介绍.md"
```

- 封面：`--cover` 给封面图；截图包入口自动取 `pages/` 第一屏有墨迹的一半裁成 `figs/书籍封面.png`；两者都没有就明示「封面：未获取」，**不 AI 造封面、不用网图冒充**。
- 评分只写微信读书推荐值原值（如 `80.4%（42 人点评）`），不换算 10 分制；缺失写 `未获取`，不联网抓豆瓣。
- 阅读建议六项（先读 / 精读 / 可略读 / 配速 / 怎么配合卡片复习 / 读前先问）必须落到具体章号与本次章节地图的数字，禁止「多读几遍」这类空话。
- `notes/解读-<书名>.md` 文首嵌一段「书籍整体介绍」摘要（封面图 + 名片表 + 2–3 句阅读建议 + 指向 `notes/书籍介绍.md`），见 `templates/解读笔记.md`。

### C4 解读笔记（全书 + 章节）

方法论见 `references/weread-interpretation.md`，模板见 `templates/解读笔记.md`、`templates/章节精读.md`。

- **全书层**：一句话主张 / 作者在反对谁 / 三条主线 / 论证骨架（前提→结论→最脆一环）/ 我的反驳 / 章节地图链接。
- **章节层**：主线句、3–8 条关键命题、≤3 段原文摘录、至少 1 张图（书中裁图或自绘）、我的批注、本章判据表（能否用自己的话复述、能否举反例、能否说出边界）。
- **六类解读知识点**：主张、论证链、概念、案例、前提假设、边界反例。只出定义卡＝没读到论证，每章至少 1 张主张卡 + 1 张前提假设卡。
- **三条底线**：转述为主、短引用 ≤80 字且每卡 ≤1 处、不编造原文与页码；原文归档只在本机。
- 卡内 `layer` 标 `source` / `read` / `mine`；`source` 格式 `书名 §03 章名 §3.2 小节（p.56）`，页码缺失可省。

## 5. OCR 质量与校对清单

| 误差类型 | 表现 | 处理 |
|---|---|---|
| 行尾断字 | 每末行少 1–2 字，或换行处粘连 | 结合上下文补全；必要时放大原图重识别 |
| 形近字 | 「技」→「扌」、「新」→「亲」、「而」→「马」 | 对照截图逐字修 |
| 表格错位 | 多列被压成一行 | 不照抄 OCR，直接看截图重建表格 |
| 代码块 | 缩进丢失、符号误识 | 看截图重写，保持可运行 |
| 页码 | 误读相邻数字 | 以 `page-map.json` + 全尺寸截图为准 |
| 扉页 | 右页无页码 | `right_absent_chapter_title=true` 属正常 |

## 6. 故障处置

| 现象 | 原因 | 处理 |
|---|---|---|
| 按键后页码不变 | 后台 HID 事件被丢弃 / 窗口未前置 | 用 `weread_capture.py`（NSWorkspace 前置 + `CGEventPost(kCGHIDEventTap)`）；不要走 osascript |
| `发生权限违例 (-10004)` | System Events 自动化未授权 | 放弃 osascript，改用 Quartz 脚本 |
| 截图有粗黑边 | 窗口 Retina 截图含边框 | `--crop auto`；失败才显式给 `--crop x,y,w,h` |
| **截图脚本报 `No such file: .raw_capture.png`** | **macOS `screencapture` 无法写入含中文的路径，静默失败且退出码仍为 0** | 已修复：`weread_capture.py` 先把原图落到 `/tmp` 纯 ASCII 路径，再用 PIL 处理保存到 `--out`；遇到类似脚本务必让 screencapture 走 /tmp 中转 |
| **沿用旧 `--crop` 值后页码被黑边覆盖、底部全黑** | **窗口尺寸可变（第1章 1868×2622 竖屏，第4章 2836×2082 横屏），固定裁剪框错位** | **不要硬编码他章的裁剪框**；改窗口/缩放后先用 `screencapture` 截一张原图看 `sips -g pixelWidth -g pixelHeight`，再用 `--crop auto` 重截；page-numbers 读空页码时先怀疑裁剪框 |
| 自动裁剪把浅色页面切掉 | 夜间/深色主题 | `--crop none` 或手动量边框 |
| 章节边界判断错、多截一章 | 拼图缩略图误读页码 | 只用 `page-map.json` + 全尺寸图判定；删图后重跑 pipeline |
| 删除越界页后文本仍含旧内容 | text/text2 是上次残留 | `rm -rf text text2 all_raw.txt` 后重跑 `all` |
| OCR 中文乱码/空 | Vision 未编译或图片太小 | 看 `weread_ocr.py` 的编译日志；小图用 `--scale 3` |
| 图片引用 MISSING | 文件名位数不一致（2 位 vs 3 位） | 统一 `--pad 3`，并逐个修 markdown 引用 |
| 卡包卡片数 > 笔记数 | cloze 多空号按 `c1…cN` 拆卡 | Anki 正常行为，解包核对即可 |
| 页码复核 ok=true 却装错了章 | 旧版把底部条上任何数字都算命中 | 已修：左右分条 + 成对 `N/N+1`；`mismatch_pairs` 出现即人看增强图，必要加 `--strict` |
| `--apply` 后自绘图消失 | 旧版默认清 `image` | 已修：默认保留 + 两份备份；替换要 `--replace` |
| `--apply` 报卡号越界 | figures.json 的 `cards` 是 1-based，超了卡数 | 脚本会先全量校验再落盘，改 figures.json 重跑，不会写出半成品 |
| 跨中缝的流程图裁成两半 | 只按 L 或 R 裁 | `half: "LR"`；中缝位置由 gutter 检测，拼接后检查中线是否跳行 |
| `--detect` 候选一堆整页/空白 | 启发式按墨迹连通块，图版页会被整片选中 | 看 `figs/_review/candidates.png` 人工勾选；整页用 `full`，其余手写 `box` |
| 裁出的图糊、字看不清 | 原屏字号小，裁后宽 <800px | 出现 `low_res` 就放大窗口字号重截该屏，不要放大糊图凑数 |
| 自绘图手机上字小/超出屏幕 | 横版、节点过多、字号被挤 | `concept_diagram.py` 默认竖排 ≤1080px；按告警拆成两张图 |
| 自绘图中文变方框 | 字体回退失败 | 脚本按 `Hiragino Sans GB / Songti / STHeiti` 回退；本机无 PingFang.ttc，别写死 |
| `check_cards` 报 `quote_not_verbatim` | 引号里的句子被改写或截断跨段 | 回原文找连续片段；跨段就换位置或改成纯转述 |
| 解读全成摘抄卡 | 只做「定义→解释」，没碰论证 | 按六类知识点补主张/前提/边界；见 `references/weread-interpretation.md` |
| 笔记导出入口没有封面 | 笔记 txt 不带封面图 | `weread_intro.py` 会写「封面：未获取」；补一张微信读书封面/详情页截图 → `weread_cover.py --image … --json > "$OUT/book-cover.json"` → 重跑 `weread_intro.py --force`；不要用网图或 AI 图冒充 |
| `weread_intro.py --check` 报 `placeholder_left` | 模板里的「待补充」没填 | 补全「这本书讲什么」5 项与「阅读建议」6 项；要重生成骨架加 `--force`（会覆盖手写内容，先备份） |
| `--check` 报 `advice_no_chapter_ref` | 阅读建议写了空话没点名章号 | 先读/精读/可略读 至少两项写出「第 N 章」+ 理由 |
| `--check` 报 `rating_scale_invalid` | 把推荐值换算成 9.2/10 或星级 | 写回推荐值原值（`80.4%`）或「未获取」 |

## 7. 实战参考数据

| 章节 | 起始屏 | 结束屏 | 屏数 | 截图 | OCR 文本 | 卡片 | 章节配图 |
|---|---|---|---|---|---|---|---|
| 第 1 章 | 9/10 | 31/32 | 12 | 12 张 | 24 单页 | 52 笔记 / 56 卡 | — |
| 第 3 章 | 54/55 | 84/85（左页为 3.4 小结） | 16 | 16 张 | 32 单页 | 56 笔记 / 58 卡 | 10 图 / 17 卡（30.4%） |
| 第 4 章 | 79/80 | 97/98（右页为 4.6 小结） | 10 | 10 张 | 20 单页 | 59 笔记 / 64 卡 | 10 图 / 17 卡（28.8%） |

第 3 章曾因缩略图误读页码多截到 124/125，最终靠 OCR 页码条确认真实边界为 84/85 并删除 11 张越界图——这是最值得复用的教训。

配图与校验口径（2026-12-20 起）：

| 场景 | 默认要求 | 校验命令 |
|---|---|---|
| 所有专题 | 必做 1 条 专题总结图（`image_scope=topic` + `image_origin=self`（默认）或 `ai`（每专题最多 1 张），缺图报 `topic_illustration_required`）；其余按需配图（不强制每卡有图），原文图优先，单卡补图只用本地 `diagram`/`render`（禁止单卡 AI） | `check_cards.py --cards …` |
| 书籍解读（`--profile book`） | 同上；按 20%/50% 建议比例告警；旧专题兼容可加 `--allow-no-topic-image`（`--allow-no-self-image` 同义别名） | `check_cards.py --cards … --profile book --quote-source source/` |

`--profile book` 同时启用引用逐字核对（`quote_not_verbatim` / `quote_too_long` / `quote_too_many`）、`layer` 必填检查（有「我认为/我觉得」等评价措辞却缺 layer 会报 `layer_missing`）、`image_origin` 与 `figs/figure-map.json` 交叉校验（`self` 图注必须以「自绘」开头，`ai` 仅允许专题总结图且图注以「专题图」开头）。按需主题配图完整规则见 `references/topic-illustrations.md`。

第 4 章则暴露了裁剪框与路径两处坑（见第 6 节）：窗口从竖屏变横屏后沿用旧裁剪框导致页码被裁没，且 screencapture 写中文路径静默失败。教训是**每章开截前先确认窗口尺寸、用 auto 裁剪、脚本内截图一律走 /tmp**。

卡片侧的历史坑现已从脚本层修掉，不必再手工补数据：

- `build_apkg.py` 现兼容 `basic`/`vocab`（`card_format.normalize_card()` 归一成 `qa`，术语卡的 `word/pos/meaning` 自动转成 front/back），`build_preview.py` 同样兼容 cloze 无 `front/back` 的情况。
- `cloze` 卡的 `image` 现在会渲染到 `Extra` 答案面（旧版被静默忽略，导致第 4 章少进 1 张图）。
- `verify_apkg.py` 的媒体比对改为兼容「数字序号」与「文件名」两种命名，并新增字段悬空图片引用检查。
- 历史包重出时把旧 apkg 的 guid 写进 `cards.json` 的 `guid` 字段即可「更新而非新增」；guid 基准固定为原始 `front`（cloze 为原始 `text`），不要改成包装后的 HTML。
- 旧模板 `text-align:center` 与「①②③ 挤成一段」由 `styles/_align.css` + `card_format.normalize_answer()` 统一修复，重出包即生效。

第 3、4 章补配图后的另一点经验：**配图要裁「图本身」，不要裁整屏**；`figs/figure-map.json` 记录每张图的来源页与挂卡号，是后续改版回改的唯一依据。
