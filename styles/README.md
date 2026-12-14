# 内置显示样式（5 套）

样式只改「看起来怎样」，不改「写了什么」。5 套都完整渲染同一套信息条，换样式不需要重写卡数据，`build_apkg.py --style <key>` 重跑出包即可。

| key | 名称 | 视觉 | 适用 | 正面是否显示分类 |
|---|---|---|---|---|
| `classic` | 清爽学术 | 白底、蓝标题、细分割线、19px/1.75 | 默认，通用复习 | 显示（小标签） |
| `paper` | 卡片笔记 | 暖纸底 `#fdfaf3`、左侧竖线、衬线标题、卡片化成块 | Zettelkasten 阅读型、书籍/文档类 | 不显示 |
| `cornell` | 康奈尔三区 | 左侧 72px 线索栏 + 右侧问题；背面笔记区；底部双线总结带 | 教学、复盘、与拆点方法同构 | 线索栏即分类替代 |
| `code` | 代码精讲 | 深色底 `#0d1117`、等宽代码块、荧光绿标记、橙色分类标签 | 技术栈、源码类卡片 | 显示（橙色标签） |
| `dark` | 夜间聚焦 | 深灰底 `#1c1f24`、低饱和标签、21px 大字距 | 夜间、长时间复习 | 不显示 |

## 统一信息条（5 套共用结构）

出包时由 `build_apkg.py` 在答案可见面底部渲入，字段数仍是 2（问答）或 Text/Extra（填空）：

```html
<div class="meta">
  <span class="cat">分类：ArkTS / 状态管理</span>
  <span class="date">生成：2026-12-04 18:20</span>
  <span class="src">来源：F10-开发文档/01-服务端F10/137-FAQ/FAQ.md §构建 vue 的时候提示内存溢出</span>
</div>
```

- 三段缺一不可：`分类` 来自卡片的 `category`，`生成` 来自出包时间（`--stamp-time`），`来源` 来自卡片 `source`。
- 长路径用 `word-break:break-all` 换行，不撑破卡面。
- 颜色由样式决定，信息内容不随样式变化。

## 样式文件结构

```text
styles/<key>/
├── style.css     # 必填，作为 Anki 模型的 css
├── qfmt.html     # 可选，正面模板；用 __Q__ 代表问题字段
├── afmt.html     # 可选，背面模板；用 __A__ 代表答案字段，{{FrontSide}} 原样保留
└── style.json    # 可选，{"name": "显示名", "show_category_on_front": true}
```

`build_apkg.py` 的替换规则：`__Q__` → `{{<问题字段名>}}`（填空模型为 `{{cloze:Text}}`），`__A__` → `{{<答案字段名>}}`（填空模型为 `{{Extra}}`）。没有 `qfmt.html`/`afmt.html` 时用默认模板：`{{Q}}` / `{{FrontSide}}<hr id=answer>{{A}}`。

## 新增第 6 套

1. 复制 `styles/classic/` 改名，改 `style.css` 的配色与排版；
2. 需要改布局（如左右分栏、侧栏标签）才写 `qfmt.html` / `afmt.html`，`__Q__`/`__A__` 占位必须保留；
3. 在 `styles/README.md` 的表格里加一行；
4. 跑一次 `build_apkg.py --cards <样卡> --style <新key> --dry-run` 与 `build_preview.py --style <新key>` 验证；
5. 在 `SKILL.md` 的「题型配比与显示样式」表格登记。

约束：新样式必须完整渲染 `.meta` 三段，不允许把「生成日期」或「来源」藏起来——这是可追溯的底线。

## 配图与放大（5 套共用）

- 卡面带图时统一走 `.figure`：`<div class="figure"><img ...><span class="hint">图注</span></div>`，图注 11px 浅灰。
- 点击图片：`img.zoomed` 全屏居中（`_align.css` 统一提到 96vw / 92vh 上限，覆盖各主题旧值），底部加 `#imgzoom-mask` 暗色遮罩；再点图片、点遮罩或按 Esc 还原。脚本由 `build_apkg.py` 注入 `qfmt/afmt`，样式只管外观。
- 手机端排版：`.typetag` 缩到 11px、靠左单独一行，不挤题干；`.q` 22px/700，`.a` 20px/1.8；`.meta` 改浅灰虚线信息条，退到末位。480px 以下再降一档。
- 防横向溢出（`_align.css`）：正文 `overflow-wrap:anywhere`；裸表格与 `<pre>` 在卡内横滑（`display:block;overflow-x:auto`），`≤480px` 表格字号/内边距收紧；图片、视频、SVG 不超过卡宽；左右内边距用 `max(16px, env(safe-area-inset-*))` 兼容刘海/手势条。预览 HTML（`build_preview.py`）带 `viewport-fit=cover`，搜索框手机端 16px 防 iOS 自动放大。
- 内容侧规则（一卡一屏、宽表转列表、代码行宽、结构图竖向）见 `references/note-methods.md` 第十一节；CSS 只兜底，超宽表/超长答案仍应在拆卡阶段处理。

## 代码示例卡（`type: code` + `code` 字段，5 套共用）

- 结构由 `card_format.render_code_block()` 生成，出包与预览共用同一函数；样式只允许改颜色变量，不要各自重写 `.cl/.ln`。
- 版式：`.codebar`（语言 · `file:start-end` · 长行横滑提示）→ `pre.code`（逐行 `.cl`，行号 `.ln` 固定 3.1em、`position:sticky` 横向滑动时钉在左侧）→ `.codenotes`（答案面逐行注释）。
- 手机端硬指标（`_align.css`，所有 `pre.code` 共用）：字号 12.5px（≤430px 降 11.5px）、行高 1.62、`white-space:pre` + `overflow-x:auto`（长行块内左右滑动，行号 sticky 贴左，不折行、不裁切）、`tab-size:4`、圆角 8px + 左侧 3px 竖线；`.codeblock` 收口溢出，避免整页被撑宽。
- 配色走 CSS 变量：`--code-bg / --code-fg / --code-border / --code-edge`。浅色样式不写默认值（落纸底 `#fbf7ec`），`code` 与 `dark` 在自己的 `.card` 里覆盖成深色，所以同一段规则既能在 paper 里是纸质代码框，也能在 code 主题里保持深底。
- 知识卡里的 `pre.code`（判据 + 示例代码，非 `type: code`）同规则渲染；写作硬指标见 `references/example-code-cards.md`（≤14 行、单行 ≤76 字符、`// 输出：`）。
- 一卡 ≤18 行、单行 ≤72 字符（`check_cards` 用 `code_snippet_too_long` / `code_line_too_wide` 把关）；超长函数只留关键段，用 `⋮` 标省略，`⋮3` 表示跳过 3 行。
- 验收方法：`build_preview.py --style code` 后在 390×844 视口检查 `document.scrollWidth === clientWidth`，并逐张看行号是否错位、长行是否可滑。
