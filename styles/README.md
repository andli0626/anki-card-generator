# 内置显示样式（5 套）

<!-- STYLE-SYNC:START -->
> 样式同步状态（`scripts/sync_from_ankihub.py` 自动维护，请勿手改）：v1.33.1 · `paper-sheet-v2`（paper-sheet · 全端阅读优化 v2，v2.2.0）＋40 项微调覆盖层 · 36,147 字符 / 37,694 字节 / 701 行 · md5 `806fb699…`、sha1[:8] `90e2a16d`（PAPER_SHA）· AnkiHub 微调更新于 2026-12-30 16:49:49
<!-- STYLE-SYNC:END -->

样式只改「看起来怎样」，不改「写了什么」。5 套都完整渲染同一套信息条，换样式不需要重写卡数据，`build_apkg.py --style <key>` 重跑出包即可。

| key | 名称 | 视觉 | 适用 | 正面是否显示分类 |
|---|---|---|---|---|
| `classic` | 清爽学术 | 白底、蓝标题、细分割线、19px/1.75 | 默认，通用复习 | 显示（小标签） |
| `paper` | 纸感双卡（paper-sheet · 全端阅读优化 v2 + AnkiHub 微调覆盖层） | 暖纸底 `#f6f3ea` + 题/答双卡；**PC 宽屏与手机同款**：题卡暖黄底 `#fdf3dd`＋左侧 4px 金棕条、答卡近纯白＋顶部「答案」胶囊、题干宋体 700/19px/1.25、答案 17px/1.54、代码 13px/1.4、选项逐行、辅助信息 10px 灰色斜体；卡片零圆角、题答卡零间距、卡内边距 6/12、页面留白 0、文字块间距 0.6×；**自包含**（不追加 `_align.css`） | 默认，通用复习（2026-12-27 全端 v2 + 微调层起本机全库统一） | 不显示（有 `Chapter` 字段时显示章节标签） |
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

## paper-sheet（自包含样式）与 margin-note 皮肤

- **paper 已升级为「纸感双卡 paper-sheet」**（2026-12-23）：`style.css` 首行带 `/* paper-sheet` 标记，文件自带 `overflow-wrap`、手机端 `@media`、`pre/table/img.zoomed` 等全套规则。`card_format.rebase_align()` / `anki_import.sync_styling()` 遇到该标记会**跳过** `styles/_align.css`（`_align.css` 的 `.card > *{margin-left:0!important}` 会把 `.sheet` 白卡拉偏，`.enum-mark` 蓝色也会盖掉棕色）。改这份 CSS 时请保持首行标记不要改，也不要把 `_align.css` 手工拼回来。
- **模板**：`qfmt.html = <div class="sheet">__Q__</div>`，`afmt.html = {{FrontSide}}\n<div class="sheet"><div class="divider"><span>答案</span></div>__A__</div>`；填空题由 `card_render.templates()` 推导为「题 `{{cloze:Text}}` 白卡 + 答案 `{{Extra}}` 白卡」两段。
- **margin-note 皮肤**（`styles/margin-note/style.css`）：给 MarginNote 导入类型（`.section` 直接承载段落、字段内自带 `.a/.b/.c` 布局类）用的同色系专用 CSS——`.section` 做成白圆角卡，**不**定义 `.a/.b/.q/.t` 等旧类名，避免污染 MN 字段。不是可出包主题（不在 `config.json` 的 `styles` 里），只由 `scripts/anki_restyle.py` 读取。
- **全库统一脚本**：`python3 scripts/anki_restyle.py inventory`（只读盘点）→ `apply --execute`（经 AnkiConnect 改模板与 CSS）→ `verify`（复核，`remaining` 为空即达标）→ `preview`（无头 Chrome 渲染代表卡面）。以后升级 paper-sheet CSS 时，把新 CSS 覆盖进 `styles/paper/style.css` 再跑一遍 `apply --execute` + `verify` 即可让全库 200+ 笔记类型同步。
- **全端阅读优化 v2**（2026-12-27，v1.19.0）：`style.css` 来自 AnkiHub 当前默认资产 `paper-sheet · 全端阅读优化 v2`（v2.1.0，19,787 字符 / 20,785 字节，`md5 97b49db5`、`sha1[:8] e01da978`），在 C「书卷阅读」基线（14,300 字符）之后追加 v2 段（文件共 543 行），不改 `qfmt.html` / `afmt.html`、不改 `scm`。v2 段要点：**全宽度生效（不再只写在 `@media max-width:480px` 里）**——题卡 `#fdf3dd`＋左侧 4px `#c8923f` 竖条，答卡 `#fffefb`＋琥珀「答案」胶囊（隐藏旧 `.divider`），题干系统无衬线 700/19px/1.5、答案 17px/1.68、`li` 项目符号琥珀色，`.typetag/.t/.tag` 淡底徽标、`.verdict` 琥珀小牌、`.cloze` 浅琥珀高亮、`pre.code` 13px/1.58、`th/td min-width:96px`；`.q/.front/.question/.stem{white-space:pre-line}` 保证题干原始换行逐行显示、选项一行一条；辅助信息 `.footer/.meta/.b/.src/.source/.foot/.dsh-meta` 浅灰斜体（`#756d60`，夜间自动换浅灰）弱化；夜间模式 `#2e3138`/`#242a31` 同步适配。`≤480px` 仅保留手机安全区专属留白，手机端视觉与 PC 一致。改这份 CSS 后必须同步 `scripts/anki_restyle.py` 的 `PAPER_SHA`（`tests/cards/test_meta_source_render.py` 会校验）。
- **AnkiHub 微调覆盖层**（2026-12-27，v1.20.0）：在 v2 基础 CSS 末尾追加本机 AnkiHub 已保存的 19 项微调生成的覆盖层（段头 `/* ===== AnkiHub 样式微调层（自动生成，请勿手改） · asset: paper-sheet-v2 ===== */`，覆盖层 5,768 字符，基础段零改动），文件共 594 行 / 25,557 字符 / 26,588 字节，`md5 1a83986c`、`sha1[:8] e8973cbc`。变化：题干宋体＋行距 1.25、答案行距 1.54、代码行距 1.4、辅助信息 10px；卡片圆角 0、题答卡间距 0、卡内边距上下 6 / 左右 12、页面留白 0；文字块上下间距总控 0.6×（段落 4.8px、列表项 0、选项/说明/代码 3.6px、标题 6px、表格 4px、图片 4.8px、辅助信息 6px；段落与列表项前后 0、表格前后 4px、辅助信息前后 6px）。覆盖层由 AnkiHub `tweak.rs` 的 `normalize / override_css / render` 确定性生成，请勿手改；改后同步 `PAPER_SHA`。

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

