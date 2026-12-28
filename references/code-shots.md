# 代码截图（`code_shots.py`）：按需给源码配「能定位」的截图

> 轨道 D「代码工程解读」专用。和文字代码块（`type: code`）、结构图（`code_diagram.py`）并列的第三种代码呈现方式。
> 代码截图**不是 IDE 截图**：按 `相对路径:起始行-结束行` 从真实源码渲染（行号、重点行、编号与 `code_notes` 对应），可校验源码是否改过，可复现。

## 1. 什么时候用 / 不用

| 想解决的问题 | 用哪种 | 说明 |
|---|---|---|
| 一段 ≤18 行、单行 ≤72 字符的源码，要逐行讲解 | **文字代码块**（`type: code`） | 默认选择；可批注、可检索、手机横滑；字段见 `references/code-cards.md` |
| 需要 20–50 行上下文才能看懂、版式/缩进本身是信息（YAML/JSON/SQL/模板/列对齐）、要在同屏标 2–4 个关注点、做「读码定位图」 | **代码截图**（`image_origin=code_shot`） | 本文档；配图回答「在哪、长什么样、重点行之间什么关系」 |
| 谁调谁、分层架构、类关系、时序、状态流转、ER | **结构图**（`code_diagram.py`，`image_origin=code`） | 见 `references/code-diagrams.md`；别拿截图代替结构图 |
| 页面长什么样（运行 / 静态复刻） | `page_shots.py` / `page_replica.py` | `page_live` / `page_mock`，见 D2.2 |

决策口径：
- 每专题 **0–5 张**代码截图，涉及卡片 ≤25%；`type: code` 文字卡仍按 8–12 张/60 张。
- **不截短片段**：≤18 行且单行 ≤72 字符的片段用文字代码块；截图要看上下文（前后留 3–10 行）。
- **不重复展示**：同一张卡不要既放文字代码块、又配覆盖同一 `code_ref` 的截图（`check_cards` 报 `code_shot_duplicate_code` 告警）。需要「图看全貌、文字抠细节」时，把截图挂到另一张问法不同的卡，或改文字卡引用区间为不同片段。
- 原始图片不确定时宁可不用截图：图注必须诚实（见 §5）。

## 2. 最短流程（3 条命令）

```bash
SKILL_DIR="/path/to/anki-card-generator"
OUT="<主题目录>"

# 1) 生成候选清单（只读；默认 selected=false，人工勾选想截的条目）
python3 "$SKILL_DIR/scripts/code_shots.py" plan \
  --cards "$OUT/gen/cards.json" --out "$OUT/plan/code-shots.json"

# 2) 编辑 plan/code-shots.json：把要截的条目 selected 改为 true，按需调整 pad_before/pad_after/title/caption
# 3) 渲染 + 挂回 cards.json（先自动备份 cards.json.before-code-shots.bak，原子写盘）
python3 "$SKILL_DIR/scripts/code_shots.py" render \
  --manifest "$OUT/plan/code-shots.json" \
  --code-root "/path/to/repo" \
  --out "$OUT/gen/figs/code" \
  --cards "$OUT/gen/cards.json" \
  --attach "$OUT/gen/cards.json" \
  --image-prefix figs/code/
```

渲染后先看 `<out>/_contact-sheet.jpg` 总览，再逐张打开原图核对行号、高亮行、编号与 `code_notes` 是否对应。`render` 不提供「半成品」：缺 Chrome/截图空白/HTML 含外链会报错退出，不写回卡片。

## 3. 清单 `plan/code-shots.json`

```json
{
  "theme": "paper",
  "shots": [
    {
      "name": "01-render-entry",
      "file": "src/router/index.js",
      "start": 118,
      "end": 150,
      "focus": [128, 129, 136],
      "lang": "javascript",
      "title": "渲染入口 render()",
      "cards": [12],
      "caption": "代码截图：render() 先做权限校验再整页重绘",
      "selected": true,
      "max_cols": 52
    }
  ]
}
```

- 显式条目：`name`（唯一、不能含路径分隔符）、`file`（相对 `--code-root`）、`start`/`end`（1-based，含端点）、`focus`（行号或 `{"line":128,"label":1}`）、`lang`、`title`、`cards`（1-based 卡号列表）、`caption`、`selected`（**只有 `false` 会被跳过，缺省视为选中**）。
- **卡片简写**：`{"name":"05-x","card":12,"pad_before":4,"pad_after":4,"selected":true}` —— 自动取第 12 张卡的 `code_ref` 文件与区间，向上下各扩 `pad_before`/`pad_after` 行；`focus` 默认按 `code_notes` 的顺序取行号并自动编号（与卡面序号一致），无注释时高亮整段（不带编号）。也可显式覆盖 `file`/`start`/`end`/`focus`。
- `plan` 生成的候选带 `selected:false`、`recommended`、`reason`（版式型语言、长行、多条注释、片段较长时推荐），**不会自动渲染**；不采用的条目留在清单里即可（`check_cards` 只对选中的提醒）。
- `theme` 可选 `paper`（默认，暖纸底）或 `dark`（深色底）；单条可用 `theme` 覆盖。

## 4. 渲染规格

- 源码行号、缩进、`focus` 高亮行、编号圆标（`data-n`）全部来自清单与 `code_notes`；续行左侧显示 `↪`、不重复行号，`report.wrapped_lines` 记录折行行号。
- 长行按视觉列宽折行（CJK 按 2 列），默认 `max_cols=52`，优先在 `,` `;` 空格处断行；可在条目里改 `max_cols`。
- 画布宽度按最长行自适应（460–680 CSS px，字体 15px/行高 22px），默认 DPR=2 输出 PNG（`--format jpeg --jpeg-quality 88` 可选），适合手机整宽显示；`--theme dark` 切深色。
- 离线自包含：单文件 HTML 内联 CSS、系统等宽字体，无 `<script>` / CDN / 外链；复用 `browser_shot.audit_offline_html()` 与 `capture_html()`（Playwright 优先、Chrome CLI 兜底）；Chrome 不可用直接报错（退出码 2），不产半成品。
- 输出目录：
  - `<name>.png`、`<name>.html`
  - `_report.json`：`file/start/end/focus/lang/title/caption/cards`、`source_sha256`、`range_sha256`、`line_hashes`、`image_sha256`、尺寸/大小、`wrapped_lines`、`css_width`、`browser`
  - `_report.md`（表格摘要）、`_contact-sheet.jpg`（缩略图总览）
- 其它参数：`--dpr 2`、`--browser <可执行文件>`、`--timeout N`、`--no-contact-sheet`、`--sheet-cols 2`、`--sheet-thumb 560`。

## 5. 挂卡字段与渲染

`render --attach` 只改清单指定卡号（卡号越界报错且不落盘），写回前备份为 `cards.json.before-code-shots.bak`，原子写入：

| 字段 | 写入值 | 说明 |
|---|---|---|
| `image` | `<image-prefix><name>.png` | 默认 `figs/code/`；按 cards.json 所在目录解析 |
| `image_caption` | 以 `代码截图：` 开头 | 缺省由 `title` 或卡面问题补；**不允许**改写为「页面实拍/页面复刻/截图示意」等混淆来源 |
| `image_origin` | `code_shot` | 与 `page_live`/`page_mock`/`code` 区分；卡检强制校验 |
| `image_scope` | `card` | 单卡图，不是专题总结图 |
| `image_fit` | `contain` | 默认缩放到卡宽；`scroll` 可让宽图在容器内横滑（手动设置） |
| `image_slot` | 不覆盖（默认 `front`） | 需要图放答案面时在 atoms 写 `"image_slot": "back"`；填空卡恒在答案面 |

卡面样式：`.figure.code-shot` 由 `styles/_code.css` 统一（细边、圆角、浅纸底、提示「代码截图 · 点图放大」），与语法高亮、重点行、逐行注释、运行结果同一色系。**不要手改 `styles/paper/style.css`**（AnkiHub 同步资产，`PAPER_SHA` 校验）。

## 6. 自动校验（`check_cards.py`）

`check_cards` 自动定位 `<gen>/figs/code/_report.json`（或 `--code-shots-report`）并校验：

| 检查码 | 级别 | 含义与修复 |
|---|---|---|
| `code_shot_caption_mismatch` | error | 图注不以 `代码截图：` 开头；改 `image_caption` 或重跑 `render --attach` |
| `code_shot_report_missing` | error | 找不到 `_report.json`，或卡片引用的图不在报告里，或清单有选中条目但无卡挂图；重跑 `code_shots.py render` |
| `code_shot_missing` | error | 图不存在，或图片哈希与报告不符；重跑 `render` |
| `code_shot_stale` | error | 给了 `--code-root` 且当前源码行哈希与报告不一致（源码改过）；重跑 `render` 并重新挂卡 |
| `code_shot_out_of_range` | error | 报告区间非法、`focus` 行不在截图区间、源文件不存在/区间超出当前源码行数、卡片 `code_ref` 不在截图范围或文件不一致；调 `start/end/pad_*` 后重跑 |
| `code_shot_duplicate_code` | warn | 同卡文字代码块与截图范围重叠；二选一或改卡 |
| `code_shot_overuse` | warn | 代码截图 >5 张或涉及卡片 >25%；删减或换文字/结构图 |

统计输出：`result.code_shots = {report,total,ok,stale,cards}`，并汇总进 `result.code.code_shots = {total,stale,cards}`。

## 7. 手机端验收

1. `python3 scripts/build_preview.py --style paper` 生成样卡后，无头 Chrome 在 **390×844** 与 **760px** 下截图检查：
   - 页面无整页横向溢出（只有代码块/宽图自身可滑）；
   - `pre.code` 单行不折行、可横滑、行号 sticky 不漂移；
   - 重点行浅琥珀底与 `.ln` 左侧色条、`data-n` 圆标清晰，与背面 `code_notes` 序号一一对应；
   - `code_result` 结果块自动折行、不被裁切；
   - 代码截图整宽可读，行号/标题不糊；点图可放大。
2. 真实渲染 1–2 张 `code_shots.py` 图，打开 `_contact-sheet.jpg` 与原图核对；改一行源码后复跑 `check_cards.py --code-root` 应报 `code_shot_stale`。

## 8. 常见坑

- **把 `selected:false` 的候选当已渲染**：`plan` 只是草稿，必须把要用的条目改为 `selected:true` 再 `render`；`render` 全部被跳过时会报错，不产空目录。
- **截图区间没覆盖 `code_ref`**：`check_cards` 报 `code_shot_out_of_range`；用 `pad_before/pad_after` 或直接写 `start/end` 扩到覆盖引用区间。
- **改源码不重跑**：`line_hashes` 只校验截图涉及的 `start–end` 行；只要行内容变了就报 `code_shot_stale`。
- **把代码截图标成 `page_live`/`page_mock` 或反过来**：来源类型与图注必须匹配；`check_cards` 按 `image_origin` 分流校验。
- **同时放文字代码块和重叠截图**：触发 `code_shot_duplicate_code` 告警；同卡「二选一」。
- **在 `styles/paper/style.css` 里加代码样式**：不要动同步资产；代码呈现样式统一放 `styles/_code.css`（`card_render.load_style()` 在所有样式后幂等追加）。
- **截图 HTML 引入外链/脚本**：会被 `audit_offline_html` 拦截；保持纯内联 CSS/HTML。