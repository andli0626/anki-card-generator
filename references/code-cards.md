# 代码示例卡速查（`type: code`）

一页纸口径：**真实源码 + 逐行注释 + 手机一屏读完 + 可机检**。
渲染由 `card_format.render_code_block()` / `render_code_notes()` / `render_code_result()` 统一完成，`build_apkg.py` 与 `build_preview.py` 共用，不用手写 `<pre>`。
呈现样式由共享叠加层 `styles/_code.css` 统一（`card_render.load_style()` 追加，**不动** `styles/paper/style.css`）：离线语法高亮、代码条（语言徽标 + 文件名 + 行区间 + 长行横滑提示）、重点行浅琥珀底 + 行号槽色条/序号圆标、与背面 `code_notes` 序号一一对应、`code_result` 运行结果块。

## 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `type` | 是 | 固定 `code`（题型标签显示「代码题」） |
| `front` | 是 | 一个问题，≤1 个问号；代码块会渲染在问题下方 |
| `code` | 是 | 真实源码片段，`\n` 换行；省略处单独一行写 `⋮` 或 `⋮3` |
| `code_lang` | 建议 | `javascript` / `python` / `java` / `bash` …，显示在代码条 |
| `code_ref` | 是 | `相对路径:起始行[-结束行]`，行号以 Read/`code_scan` 结果为准 |
| `code_notes` | 是 | `[{"line":6636,"text":"…"}]` 或纯字符串数组；2–5 条；行号对应代码重点行（卡面自动显示序号圆标） |
| `code_result` | 否 | 运行结果/控制台输出（纯文本）；渲染成代码块下方独立「运行结果」块（自动折行，不横滑） |
| `back` | 是 | 2–4 条要点（HTML `<ol>` 或编号文本），讲契约/影响/坑 |
| `source` / `refs` | 是 | 与 `code_ref` 对齐，`refs` 供 `check_cards --code-root` 校验 |

## 何时改用代码截图

文字代码块是默认选择；需要 **20–50 行上下文 / 版式缩进本身是信息（YAML/JSON/SQL/模板）/ 同屏标 2–4 个关注点 / 读码定位图** 时，改用 `code_shots.py` 生成 `image_origin=code_shot` 的代码截图，字段、命令与校验见 `references/code-shots.md`。不要同卡既放文字代码块又配重叠区间的截图（`code_shot_duplicate_code` 告警），短片段也不建议截图。

## 硬指标（超了就出不了包或手机读不了）

- 代码 ≤ **18 行**（不含空行与 `⋮` 行）
- 单行 ≤ **72 字符**（中文按 1 字符算，但视觉更宽，尽量 ≤40）
- 注释 2–5 条，且**不逐行翻译语法**
- `code` 每行必须能在 `code_ref` 区间**按序逐字命中**（缩进归一化后比较）
- 禁止摘抄压缩库 / 打包产物（`code-map.single_file.vendored` 区间）

## 选段优先级

1. 状态与数据模型（状态字典、权限矩阵、枚举）
2. 注册机制（路由表、事件绑定、插件）
3. 核心算法（计算、几何、解析、布局）
4. 判定与入口（权限判定、渲染入口、启动钩子）
5. 样板业务链路的关键分支

一套 60 张卡里放 **8–12 张**（12%–25%）；全是代码卡会变成代码抄写本。

## 注释写法

每条只回答一种问题：

- **这是干什么**：「取路由对象，取不到就回首页」
- **为什么这样**：「权限校验在渲染前，避免先画再藏」
- **改这里会怎样**：「改成组件级更新要先拆 renderShell 的 DOM 依赖」

反例：`// 定义函数`、`// 如果未登录则返回`、`// 循环数组` —— 这是翻译，不是解读。

## 省略与行号

```
6633 function render() {
6634   LungReader.unmount();
      ⋮                 ← 单独一行，渲染成「省略 N 行」，不加行号
6641   renderShell();
```

`⋮3` 表示跳过 3 行，后续行号自动 +3；`...`、`…` 等价于 `⋮`（跳 1 行）。

## 校验与自检

```bash
python3 scripts/check_cards.py --cards gen/cards.json \
  --code-root /path/to/repo --code-map gen/code-map.json
```

| 检查码 | 级别 | 含义 |
|---|---|---|
| `code_snippet_mismatch` | error | 片段与源码对不上（附最近似行，便于按内容重定位） |
| `code_ref_missing` | error | 有代码没写 `code_ref` |
| `code_vendored_excerpt` | error | 片段落在压缩库区间 |
| `code_snippet_too_long` | warn | >18 行 |
| `code_line_too_wide` | warn | 有行 >72 字符 |
| `code_card_no_note` | warn | 有代码没注释 |
| `code_card_low_ratio` | warn | 代码卡占比 <8% |
| `single_file_section_uncovered` | warn | 单文件应用有脚本分区没卡覆盖 |
| `code_shot_*` | error/warn | 代码截图相关校验（图注/报告/哈希/源码过期/范围/重复/过量），详见 `references/code-shots.md` |

`result.code.code_cards` 给出 `code_cards / snippet_checked / snippet_failed / avg_lines / ratio`，用于判断配额与真实性。

## 手机端验收

```bash
python3 scripts/build_preview.py --cards gen/cards.json --out 卡片总表 --style code
```

390×844 视口下检查：

- `document.documentElement.scrollWidth === clientWidth`（整页不横溢）
- 代码块内部可横向滑动，行号槽固定在左侧、不随内容滚走
- 一段代码一屏读完（≤18 行、`max-height:62vh` 内纵向滚动）
- 注释在答案面、按行号排列，不与代码混排；注释序号（圆标）与代码重点行行号槽上的 `data-n` 一一对应
- `code_result` 运行结果块自动折行，不出现横向裁切
- 重点行浅琥珀底、行号槽固定、长行只出现「长行可左右滑动」提示而不撑破整页
