# 微信读书章节 → 笔记 → Anki：工作流与踩坑

> 本文是轨道 C 的详细参考。SKILL.md 只保留入口与命令，具体判定规则、参数选择、故障处置看这里。
> 经验来自两次完整实战：第 1 章（12 屏 / 第 10–32 页）与第 3 章（16 屏 / 第 54–84 页）。

## 1. 适用范围与前置条件

| 项 | 要求 |
|---|---|
| 系统 | **仅 macOS**（`screencapture -l`、Quartz CGEvent、Vision 都是 macOS 专有） |
| 应用 | 微信读书桌面版，已打开目标书籍；不要求登录态可见，但必须能看到正文 |
| 权限 | 屏幕录制 + 辅助功能均已授予；`osascript System Events` 在本环境常被拦截，不要依赖 |
| Python | `pyobjc-framework-Quartz`、`pyobjc-framework-Cocoa`、`Pillow` |
| Swift | `swiftc` 可用（Vision OCR 首次运行自动编译并缓存到 `~/.cache/anki-card-generator/`） |
| 输出 | 一个独立任务目录，如 `/Users/lilin/我的待办/Soft/anki笔记/微信读书-第3章/` |

前置自检：

```bash
python3 -c "import Quartz, AppKit, PIL; print('gui deps ok')"
swiftc --version | head -1
```

## 2. 与轨道 A 的衔接

轨道 C 只做「把书页变成可整理文本 + 截图」，语义整理仍由模型完成；整理成 Markdown 后**自动接回轨道 A1–A7**：

```text
C0 定位章节 → C1 逐屏截图 → C2 拆分/OCR/页码复核 → C3 整理 Markdown
    → C3.5 裁图配图（weread_figures.py，提升配图比例）
    → A1 ingest_source → A2 plan_cards split → A3 atoms → A4 merge
    → A5 check_cards → A6 build_apkg + verify_apkg + preview
    → A7 可选导入 Anki（导入后内容级校验，退出码 5 即内容不符）
```

用户说「读取第 X 章并输出 Anki 笔记」时，**C3 之后不要停下来问**，直接继续 C3.5 与 A1–A7 完成制卡。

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

`page-map.json` 的判定规则：

- `left_ok`：左页码 OCR 命中；
- `right_ok`：右页码 OCR 命中；
- `right_absent_chapter_title`：右页读不到页码，但右页上半部 OCR 到 `Chapter N` / `第 N 章` / `本章小结`，视为**扉页合理缺页**，不算异常；
- `ok=true` 才说明页码连续可信；`warnings` 非空时必须用增强截图人工复核，不要直接删页。

## 4. 逐步操作

### C0 定位

用桌面控制能力列出窗口，找到微信读书的 window id 与当前页码。若当前不在目标章节，用 `--rewind N` 回翻 N 屏（每次 2 页）到扉页，或用 `--start` 直接指定从哪一屏开始截。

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
- 截图文件名是**预期页码**，不是实测页码；必须走 C2 复核。

### C2 拆分 + OCR + 页码复核 + 汇总

```bash
python3 $SKILL_DIR/scripts/weread_pipeline.py all --workdir "$OUT"
```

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

### C3.5 裁图配图（章节类必做）

章节里的图/表/代码块不挂到卡片，Anki 就只剩纯文字；整屏截图直接挂也不行（字太小、大半是无关正文）。用 `weread_figures.py` 从 `pages/` 裁出图示：

```bash
# 1) 写 figures.json
#    {"chapter":"第3章 …","pages_dir":"pages","figs_dir":"figs","cards":"cards.json",
#     "figures":[{"name":"fig3-1-wsd.png","page":"page_056-057.png","half":"R",
#                 "box":[0.03,0.11,0.99,0.63],"caption":"图3-1 多义词消歧六段流程",
#                 "scale":1.6,"cards":[4,5,6]}]}
python3 $SKILL_DIR/scripts/weread_figures.py --spec "$OUT/figures.json" --preview
# 2) 看 figs/_contact.png 复核：图注/表格边线被切 → 调 box 重跑
python3 $SKILL_DIR/scripts/weread_figures.py --spec "$OUT/figures.json" --apply
```

- `half: L` = 文件名里的前一页，`R` = 后一页；`box` 用相对比例 `[x0,y0,x1,y1]`，跨章可复用。
- 裁图只留图本身 + 图注；表格/代码块放大 1.7–2.0×，脚本做轻度 autocontrast + 锐化。
- 图注要写清图里的步骤/维度/数值（如「图3-2 四步流程：逻辑推理→一致性检查→完备性评估→不确定性处理」），别写「示意图」。
- 同一张图最多挂 3 张卡且问法不同；`figure-map.json` 记录来源页、图注、挂卡号与 `ratio`，改版按它回改。
- 目标配图比例 20–35%，`check_cards.py` 默认下限 15%、上限 45%；本次第 3 章 17/56=30.4%、第 4 章 17/59=28.8%。
- **挑图靠放大看原半页，别靠缩略图**：第 3 章曾用缩略图误判 82/83 为 92/93，多截 11 张。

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

## 7. 实战参考数据

| 章节 | 起始屏 | 结束屏 | 屏数 | 截图 | OCR 文本 | 卡片 | 章节配图 |
|---|---|---|---|---|---|---|---|
| 第 1 章 | 9/10 | 31/32 | 12 | 12 张 | 24 单页 | 52 笔记 / 56 卡 | — |
| 第 3 章 | 54/55 | 84/85（左页为 3.4 小结） | 16 | 16 张 | 32 单页 | 56 笔记 / 58 卡 | 10 图 / 17 卡（30.4%） |
| 第 4 章 | 79/80 | 97/98（右页为 4.6 小结） | 10 | 10 张 | 20 单页 | 59 笔记 / 64 卡 | 10 图 / 17 卡（28.8%） |

第 3 章曾因缩略图误读页码多截到 124/125，最终靠 OCR 页码条确认真实边界为 84/85 并删除 11 张越界图——这是最值得复用的教训。

第 4 章则暴露了裁剪框与路径两处坑（见第 6 节）：窗口从竖屏变横屏后沿用旧裁剪框导致页码被裁没，且 screencapture 写中文路径静默失败。教训是**每章开截前先确认窗口尺寸、用 auto 裁剪、脚本内截图一律走 /tmp**。

卡片侧的历史坑现已从脚本层修掉，不必再手工补数据：

- `build_apkg.py` 现兼容 `basic`/`vocab`（`card_format.normalize_card()` 归一成 `qa`，术语卡的 `word/pos/meaning` 自动转成 front/back），`build_preview.py` 同样兼容 cloze 无 `front/back` 的情况。
- `cloze` 卡的 `image` 现在会渲染到 `Extra` 答案面（旧版被静默忽略，导致第 4 章少进 1 张图）。
- `verify_apkg.py` 的媒体比对改为兼容「数字序号」与「文件名」两种命名，并新增字段悬空图片引用检查。
- 历史包重出时把旧 apkg 的 guid 写进 `cards.json` 的 `guid` 字段即可「更新而非新增」；guid 基准固定为原始 `front`（cloze 为原始 `text`），不要改成包装后的 HTML。
- 旧模板 `text-align:center` 与「①②③ 挤成一段」由 `styles/_align.css` + `card_format.normalize_answer()` 统一修复，重出包即生效。

第 3、4 章补配图后的另一点经验：**配图要裁「图本身」，不要裁整屏**；`figs/figure-map.json` 记录每张图的来源页与挂卡号，是后续改版回改的唯一依据。
