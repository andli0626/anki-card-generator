# 示例代码卡（知识卡里内嵌代码）

一页纸口径：**判据说清规则，代码演一遍，注释点明每一行在干什么，输出贴在代码末尾。**
适用于语法/API/命令/正则这类技术文档精读（Java、Python、前端、Shell、SQL）。

和 `type: code`（`references/code-cards.md`）的区别：

| | 示例代码卡（本文） | 源码摘抄卡（code-cards） |
|---|---|---|
| 题型 | `qa` / `judge` / `mcq` / `cloze` 都可能带 | 固定 `type: code` |
| 代码来源 | 按知识点**自己写**单文件可运行片段 | **真实源码**按行号节选 |
| 代码字段 | `back`/`extra` 里的 `<pre class="code">` | `code` + `code_ref` + `code_notes` |
| 校验 | `check_cards` 的 `code_inline_*`（行宽/行数/注释/输出/花括号） | `code_snippet_*`（逐字命中源码） |
| 比例 | 技术类**尽量 100%**（纯概念卡除外） | 12%–25% |

## 三段式模板

```html
<ul><li>整数型：byte 8 位、short 16 位、int 32 位、long 64 位</li>
    <li>浮点型：float 32 位、double 64 位</li>
    <li>字符型：char 16 位 Unicode；布尔型：boolean 只记 true/false</li></ul>
<pre class="code">byte  b = 1;        // 整数 8 位，-128 ~ 127
short s = 2;        // 整数 16 位
int   i = 3;        // 整数 32 位
long  l = 4L;       // 整数 64 位，字面量要加 L
float f = 5.0f;     // 浮点 32 位，字面量要加 f
double d = 6.0;     // 浮点 64 位，默认就是 double
// 输出：6 种基本类型的位数与默认写法</pre>
```

顺序固定：**判据（2–4 条）→ 代码块 → 判据里没说完的话**，不把代码塞进 `<li>` 里。

## 硬指标（超了手机就读不动）

| 指标 | 上限 | 目标 | 说明 |
|---|---|---|---|
| 行数（非空行） | **14** | 5–9 | 一屏读完；一卡一知识点，不写整段程序 |
| 单行宽度 | **76** 字符 | ≤60 | 手机 11.5px 等宽字体约 44 个 ASCII 字符一行，超了折行 |
| 注释 | 每个代码块至少 1 条 | 关键行 1 条 | 解释「这行在干什么/为什么」，不是逐行翻译语法 |
| 运行结果 | 有 `print/println` 就必须有 | 有输出的都写 | `// 输出：…` 贴在代码末尾 |
| 代码块个数 | 1 | 1 | 一卡两个框，手机上要来回滑 |

代码行宽是**视觉行宽**：中文注释一个字占两格，`byte b = 1;   // 整数 8 位` 大约算 26 格。宁可把注释换到下一行，也别让一行 80+ 字符。

## 注释怎么写

- 好：`int   i = 3;        // 整数 32 位`、`byte b = (byte) 200;  // 溢出回绕成 -56`
- 好：`// 先算再赋值，所以 x 还是 10`（解释现象，不是复述语法）
- 反例：`// 定义变量`、`// 输出结果`、`// 这里很重要` —— 等于没写。

`// 输出：` 是**约定标记**，`check_cards` 与 `inline_code.py` 都靠它判断「这张卡给没给运行结果」。

## 输出怎么写

单行：`// 输出：3`
多行：第一行 `// 输出：a / b / c` 或
```
// 输出：Exception in thread "main"
//      java.lang.ArithmeticException: / by zero
```
多行时续行统一用 `//` + 6 个空格对齐，别用空行、别用第二个 `<pre>`。

**不要写「今天」「当前时间」这类会变的输出**：日期示例固定成 `new Date(0)`、`2025-10-01` 这种确定值。

## 代码从哪来

1. **自己写**（多数情况）：按知识点写最小单文件程序，放到 `demo/DNN_*.java`（或 `.py`），
   `javac -encoding UTF-8` + `java` 真跑一遍，把**真实输出**抄进卡片。
2. **原文节选**（原文代码块可用时）：保留能看懂上下文的那几行，删掉无关 import 与 main 之外的壳。
3. **绝不用**：从记忆里拼出来的「大概是这样」、跑不通的残码、故意写错的示例（除非这是一张「找错卡」，且背面写明错在哪）。

写卡里出现「输出：1」这种具体数值时，**必须由真跑得到**；`demo/verify/` 放一个总校验程序把散落各卡的关键断言跑一遍，比逐卡点开划算得多。

## 批量补代码：`scripts/inline_code.py`

纯文字卡先盘点再补，不要一张张手贴：

```bash
# ① 盘点：多少卡有代码、注释率、输出率、最长行
python3 scripts/inline_code.py --cards $OUT/gen/cards.json --stats

# ② 把旧的 <pre class="out"> 并进代码块（幂等，可反复跑）
python3 scripts/inline_code.py --cards $OUT/gen/cards.json --normalize

# ③ 外挂代码库按 front 精确匹配灌进去（幂等；replace=true 才替换旧代码）
python3 scripts/inline_code.py --cards $OUT/gen/cards.json --inject plan/codebank
```

代码库格式：`.py` 里 `BANK = {页号: {front: {"code": "…"}}}`，或 `.json` 扁平 `{front: "…"}`；
填空卡（`type=cloze`）的代码进 `extra`（答案面），不动挖空题干。

> 直接在 atoms 里写代码也行，但**批量补**更适合「先写完判据、再统一补代码」的节奏：
> 判据卡不会被 420 字的背面预算卡住，代码可以按页集中写、集中真跑。

## 手机端渲染（CSS 与验收）

`styles/_align.css` 末尾的「代码块：手机端可读」段负责渲染，五套样式共用：

- `white-space: pre-wrap` + `overflow-wrap: anywhere`：长行折行，**不用左右拖**；
- 浅纸底 `#fbf7ec` + 深字 `#33291e` + 左侧 3px 木色边，和 paper 纸感一致；
- 字号 12.5px，屏宽 ≤430px 降到 11.5px / 行高 1.55。

**改了这段 CSS 之后，已经导入 Anki 的模型不会自动更新**（Anki 保留旧模型 CSS）。要推一次：

```bash
python3 scripts/anki_import.py --apkg $OUT/<牌组>.apkg --sync-styling --dry-run   # 先看哪些模型落后
python3 scripts/anki_import.py --apkg $OUT/<牌组>.apkg --sync-styling             # 整段替换成当前版本
```

`--sync-styling` 是**整段替换**共享规范（样式自身的自定义 CSS 保持不动），所以旧版规范会被新版覆盖；
`--check-only` 的 `content_check.css[*].shared_version` 会标 `current` / `stale` / `missing`。

机检：

```bash
python3 scripts/check_cards.py --cards $OUT/gen/cards.json      # 看 result.inline_code 与 code_inline_* 警告
python3 scripts/mobile_check.py --cards $OUT/gen/cards.json --out 手机预览.png   # 390px 下逐卡查横向溢出/代码横滑
```

`mobile_check.py` 退出码 1 = 有卡撑出 390px 或代码块仍要横滑，按 `overflow` / `pre_scroll` 里的卡号去修。

## 常见坑

| 现象 | 原因 | 处置 |
|---|---|---|
| 背面 `back_too_long`（>420 字） | 代码文本被 `plain()` 计入背面长度 | 代码压到 5–9 行、判据从 4 条降到 3 条；不要靠删注释腾空间 |
| 手机上一行折成两句、看着像两行代码 | 行宽 >76 | 把行尾注释换到上一行，或把表达式拆成两行（`pre-wrap` 折行不缩进，视觉最难看） |
| 卡片里出现两个代码框 | 还在用 `<pre class="out">` 放输出 | `inline_code.py --normalize` 并进代码块 |
| `// 输出：1` 实际是 3 | 凭印象写输出 | 真跑一遍 `demo/`，或用 `demo/verify/` 统一断言 |
| 代码少了收尾 `}`，看着能跑 | 抄的时候漏了括号 | `check_cards` 报 `code_brace_unbalanced`；补回去再真跑 |
| 导入后手机还是老样子（深底、不折行） | 模型 CSS 停在旧版共享规范 | `--sync-styling`（新版会整段替换，不再「有标记就跳过」） |
| 示例代码里出现 `<String>` 之类被吃掉 | 尖括号被当 HTML 标签 | 转义成 `&lt;String&gt;`，或写在 `<code>` 里再转义 |
| 代码块位置偏下、和判据脱节 | 代码写在 `<ul>` 后面但判据太长 | 判据压短；代码紧跟判据，不要中间夹 `</div>` |
