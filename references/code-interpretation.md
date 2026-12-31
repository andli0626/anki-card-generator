# 代码工程解读 → 解读笔记 + Anki（轨道 D）

把一个**已有代码工程**解读成可复习、可交接、可承接开发的笔记与牌组。典型诉求：

- 「解读这个项目，出业务模块精讲 / 帮我快速承接二开」（`business`，默认）
- 「把这套框架/源码的技术实现讲透，出技术精讲」（`tech`）
- 「盘点这批工具/项目，出资产对比清单」（`inventory`）

> 与轨道 B（`build_codewalk.py` 固定六类：环境/结构/运行/分层/机制/改动点）的边界：
> 轨道 B 适合**单个框架教学型代码走读**；轨道 D 面向**真实业务工程/多模块仓库**，
> 先侦察、再沿业务链路读码、产出可维护的解读笔记，最后按模块拆套/拆子牌组。
> 若用户明确要「六段式代码走读模板」，仍走轨道 B。

---

## D0 定模式、范围与落点（先确认，别直接全仓开读）

1. 确认模式：`business`（业务承接）/ `tech`（技术精讲）/ `inventory`（资产盘点）。用户没说就按 `business`。
2. 确认范围：大仓只选 **3–6 个核心业务模块/链路**先做，其余在全景笔记里列「未覆盖/二期」。不要试图一次读完几百个文件。
3. **先判工程类型与子应用边界（P1）**：用 `code_scan.py` 输出的 `project_profile`（类型、子应用边界、路由真实来源、构建矩阵、调试开关、凭据位置）确认本轮读哪类工程、哪个子应用/端/版本；混合 OA 多子应用、多端矩阵、工作空间套示例工程必须写 `00-scope.md` 边界表，不能跨子应用混读。未知类型返回 `unknown` 时先人工确认，不猜。
4. 确认产出位置：
   - 被解读工程内：`<代码根>/anki/<主题>/`（默认，随仓库走）；
   - 或 anki 笔记仓库：`/Volumes/SanDis1TB/anki笔记/10-牌组/<分类>/<主题>-业务模块精讲/`
     （分类先按 SKILL.md「先定笔记分类」确定：用户指定优先；未说明时自定并告知用户或先问用户，自定参考：业务承接→`06-业务与解决方案`，技术/框架→`02-公司框架与平台` 或 `05-全栈与后端`，工具盘点→`04-AI与智能体`）。
5. 用 `id_alloc.py` 分配 deck_id 段，避免复制旧 `deck.json` 撞 ID；模型 ID 全库共用，不要新造。

产物目录约定（`interpret_init.py` 自动建骨架）：

```
<主题>/
├── 解读笔记/                 # 人读的 Markdown，也是 chunks 来源
│   ├── 00-全景与导航.md
│   ├── 01-业务主流程.md       # business；tech/inventory 为各自章节
│   ├── 02-模块详解/<模块>.md
│   └── 03..06-*.md
├── figs/                     # 架构图/时序图/ER 图（drawio/png）
├── gen/                      # code-map.json/md、cards.json、apkg、预览
├── plan/                     # deck-plan.md、atoms/、chapters.json
└── 使用说明.md               # 牌组结构、口径、学习顺序、维护命令（永不覆盖）
```

## D1 自动侦察：code_scan

```bash
SKILL_DIR=/Volumes/SanDis1TB/anki笔记/20-脚本/skills/anki-card-generator
python3 "$SKILL_DIR/scripts/code_scan.py" \
  --root /path/to/repo --theme <主题>
# 可选：--out <主题目录>/gen --max-files 4000 --max-file-kb 512
```

`code-map.json/md` 给出（**正则启发式结果，必须回源码复核，不是 AST 精确解析**）：

- 构建形态：Maven/Gradle 多模块、npm workspaces、兜底顶层目录；
- 每模块：文件数、代码行、Controller/接口、实体/表名（`@TableName` 等）、定时任务、前端页面；
- 规模与出卡预估 `est_cards`、`suggest_subdeck`；
- 全仓 `suggest_multi_deck`（总量过大或多业务域时建议拆成多套牌组）。

侦察只解决「地图与线索」。接口清单、表名、页面路径可直接引用；**业务含义、状态流转、为什么这么做必须读码/问人确认**，禁止把类名机翻成业务结论。

**工程画像 `project_profile`（默认随 `code_scan` 生成，`--no-profile` 可跳过）**：同目录写出 `project_profile.json/.md`，并嵌入 `code-map.json`。字段：
- `project_type` / `types[]`：7 类工程 + 单文件，依据 `file:line`；无法判定为 `unknown + needs_confirm`。
- `subapps[]`：子应用/子工程边界（路径、框架/版本、构建、路由入口、备注：注释停用/未 include/同名多版本）。
- `routes`：小程序 `app.json` 主包+分包、uni-app `pages.json` + `modules/*/router.js`、M7/OA 页面配置、多端矩阵。
- `build_matrix` / `risk_flags` / `secrets[]`（只出 `{file,line,kind}`，绝不输出值）。
- `languages` / `frameworks` / `syntax_candidates[]`：D11 语法卡选点。
- `data_model` / `api_inventory` / `logic_hints` / `content_candidates`：七维内容线索（库表/存储、接口与封装引用、逻辑校验、候选清单）。

七维内容产出标准与 D11 写法见 `references/code-reading-checklist.md`、`references/code-syntax-cards.md`；提示词模板见 `references/code-prompts.md`。读码前可用 `scripts/code_pack.py` 生成脱敏 Context Pack。

**多端大仓（实测：宁企通工作区 17 万文件）注意三点**：
- `--max-files`（默认 20000）触发截断后，`code-map.json` 标 `"truncated": true`，MD 顶部与 stderr 都会告警「结果不完整」，`only_missing` 列出 `--only` 里没扫到代码的路径；看到告警就**别引用模块表**，用 `--only` 裁子路径或调大 `--max-files` 重扫（40k 仍可能被 war 内 `src/main/webapp` 静态 JS 吃满）。
- `--only` 支持**子路径**（如 `--only web/epoint-web-yst/src/main/java,web/epoint-web-yst/src/main/resources,H5/二级页面H5包/ejs.m8.zwfw.appnqt/src,微信小程序/人才服务小程序`）：Maven war 工程的 `webapp` 里有大量框架/第三方 js，整包扫会把页面数撑到几千、接口数失真；只裁 `src/main/java` + `src/main/resources` + 真正要看的前端子工程，宁企通实测 5 秒扫完 2617 个 Java 文件 / 1035 个接口、不截断。
- 顶层目录下是多个带 `pom.xml` 的子工程（`web/epoint-blxx-web`…）时，自动按 **artifactId 拆成独立模块**（父目录不再整包成一个模块）；顶层 pom 的兜底识别也取 artifactId。

### D1.1 工作空间里套着示例工程时，先裁作用域

给的是「工作空间根」（`WK-Java/demo-f10/demo` 这种，里面既有所解读的应用，也有框架示例、`node_modules` 同级子包）时，直接 `--root` 扫全量会得到失真的结果：页面数、接口数、模块数都被示例代码撑大，出卡预估和「建议拆套」跟着错。

```bash
# 只扫本次要解读的目录（逗号分隔，相对 --root）
python3 "$SKILL_DIR/scripts/code_scan.py" --root /path/to/repo --theme "<主题>" \
  --only "epoint-bug-component,epoint-bug-vue,scripts,tools,sql,docs" \
  --out <主题目录>/gen
```

判定口径：`--only` 里的目录 = 本次交付的代码 + 它的文档；宿主 `vue-web`/`epoint-web` 只在「接入改动」一章里点名小段，不整包扫。回归验证看两项：`modules` 数量与 `estimated_cards` 是否落到 15–25（156 文件 / 4 模块 / 16 张是可交付的量级），不是越大越全。

## D1.2 全生命周期六段：目录 → 环境 → 开发调试 → 构建部署 → 测试验收 → 变更维护

只讲「业务怎么走」的解读，接得住需求但接不住工程：新人第一天卡在装不起来，改完不知道去哪验证，上线不知道谁回滚。
所以除业务链路外，固定补六个维度；每一维都要有「可执行命令 + 可核对证据」，不能只写概念。

| 维度 | 必须回答 | 证据从哪来 | 典型卡 |
|---|---|---|---|
| ① 目录结构 | 每个顶层目录干什么、谁是源码/产物/第三方、新人先读哪 3 个文件 | `code-map.json` 的 `structure.tree`；`tree_diagram.py --from-dir` 出图 | 目录职责、为什么分这三个包、改错目录的后果 |
| ② 环境搭建 | 运行时与版本、依赖服务、初始化数据、端口、必填配置 | 构建文件、`application*.yml`、`.env`、README、`scripts/*.sh` | 起服务顺序、端口冲突怎么查、缺表报什么错 |
| ③ 开发与调试 | 改一个需求的前后端落点、热更新/重启、断点与日志、联调桩 | 路由/页面、Controller→Service、启动脚本 | 「参数传了后端为空」怎么五步定位、改完谁要重启 |
| ④ 构建与部署 | 构建命令、产物、环境差异、配置外置、部署形态 | `pom.xml`/`package.json`、Dockerfile/compose、部署脚本 | jar 怎么出、前端代理指哪、换库要改什么 |
| ⑤ 测试与验收 | 有无自动化测试、冒烟清单、回归范围、证据留存 | `test/`、`tests/`、`*Test.java`、检查记录 | 12/9 基准怎么验、删完为什么回到 12/9 |
| ⑥ 变更维护 | 版本/分支、影响分析、回滚、数据迁移、交接清单 | git 历史、发布脚本、迁移 SQL | 改表影响谁、回滚回包还是回库 |

落地方式（`interpret_init.py` 已生成对应章节骨架）：

- business：`02-目录结构与模块职责`、`05-环境搭建与部署`、`07-开发与调试`、`08-工程生命周期管理`；坑统一进 `06-现状坑与承接清单`。
- tech：`06-目录结构与模块职责`、`07-环境搭建与开发调试`、`08-构建部署与测试验收`、`09-工程生命周期管理`。
- inventory：`04-目录结构与工程生命周期`。

**目录结构图**（含图，不是只贴文字树）：

```bash
# ① 文本骨架：code_scan 已写进 code-map.md 的「目录骨架（前两层）」
# ② 图版：重点模块展开到两层，其余一层，控制节点 ≤12
python3 "$SKILL_DIR/scripts/tree_diagram.py" --from-dir <工程根> --depth 2 \
  --expand "模块A,模块B" --title "<主题> 目录结构" \
  --out "$OUT/figs/目录结构.png" --mermaid
# ③ 挂到「目录结构」卡（一图最多 3 卡，问法要不同：分几块 / 这块放什么 / 改动落哪）
python3 "$SKILL_DIR/scripts/tree_diagram.py" --from-dir <工程根> --depth 2 \
  --expand "模块A,模块B" --out "$OUT/figs/目录结构.png" \
  --attach "$OUT/gen/cards.json" --image figs/目录结构.png --cards 3 \
  --caption "先看三个顶层目录的分工，再看各自 src 下的层级"
```

写法要求：

1. 环境章节给**可直接粘的命令**（含工作目录、端口、成功标志），不要写「配置好数据库即可」。
2. 调试章节按「现象 → 先看哪 → 再看哪 → 怎么确认修好」写，复用真实排错顺序（如 500 三层排查）。
3. 构建/部署章节写清**产物落在哪、谁触发、换环境改哪几个值**；没有 CI 就写「手工发布，步骤为…」。
4. 测试章节没有测试就直说「当前无自动化测试」，给手工冒烟清单，不虚构覆盖率。
5. 生命周期章节至少写「改 A 影响 B、回滚怎么做、交接要交什么」，这是从「会改代码」到「能维护工程」的分界。
6. 六段各出 3–8 张卡即可，别把配置项逐条做成卡；总卡量仍按 D3 的 45–80 控制。

## D1.3 单文件应用 / 前端演示工程

一个 `index.html` 里同时装着 `<style>`、内联第三方库和应用脚本（常见于演示原型、单页大屏、比赛作品）时，目录/模块侦察会失效：`code_scan` 得到 0 模块、0 页面，`est_cards` 为 0。改用单文件模式：

```bash
python3 "$SKILL_DIR/scripts/code_scan.py" --root <工程目录> --theme "<主题>" --single-file
```

`code-map.json` 的 `single_file` 给：

- `sections[]`：每个 `<style>/<script>` 的行区间、行数、最长行；`kind=app|style|vendored|external`
- `vendored[]`：内联压缩库区间与原因（`<script>` 里出现库 banner，或「单行极长 + 均行极长」）。**这些行不计规模、不出卡、不引用**
- `routes[]`：`ROUTES.x = {` 与 `ROUTES['x-y'] = {` 两种注册写法
- `state_objects[]`：顶层 `const X = {`，附键预览（状态字典、权限矩阵、角色表、文案常量）
- `functions[]` / `ui_helpers[]`：顶层函数与纯渲染工具（chip/panel/kpi/table/svg*）
- `boot_hooks[]`：`DOMContentLoaded` / `hashchange` 等启动与导航入口

读码顺序固定：**启动钩子 → 路由渲染入口 → 状态字典 → 权限判定 → 核心算法 → 一条样板业务链路**。判定口径：

1. 先读 `render()` / 路由表，弄清「一页怎么被画出来」，再看具体页面，否则 26 个页面会读成 26 份说明书。
2. 状态对象是事实来源：枚举、角色、状态机全在这里，卡的数量与口径都以它为准。
3. 页面里重复出现的 `panel()/table()/kpi()` 是组件库，单独一章讲契约，不在每页重复讲。
4. 内联压缩库只记「用的是什么库、哪一段、负责什么」，不逐行解读。

演示工程通常零构建、零接口、数据在内存里，六段生命周期换成：分区 / 依赖与 CDN / 本地打开与调试 / 静态发布 / 烟雾清单 / 二开落点。写「边界与真实化差距」比硬凑部署章节有价值。

## D2 沿链路读码，写有证据的解读笔记
按模式选读码路径：

- **business**：从入口（Controller / 前端路由页面 / 定时任务 / MQ 消费者）出发，沿
  `Controller → Service → Mapper/外部接口` 与 `前端路由 → 页面 → API 封装` 两条线，
  讲清「谁在什么场景触发、校验什么、改了哪些表/状态、调了什么外部系统、异常怎么处理」。
- **tech**：聚焦分层、核心机制（缓存/锁/事务/异步/编排）、典型代码模式、配置与中间件、可改错题。
- **inventory**：聚焦每个项目/工具解决什么问题、技术栈、能力边界、同类差异、接入成本与成熟度。

写作要求：

1. **每个关键结论带 `相对路径:行号` 或方法名**，例如 `OrderServiceImpl.java:128 状态机校验`。
   不确定的写「待确认（file:line）」，不要编业务规则、金额、状态枚举。
2. **文档与代码不一致要单列**（`06-现状坑与承接清单`）：README/需求文档怎么写、代码实际怎么做、以哪个为准、风险。
3. 复杂流程画图（架构/时序/ER/状态机），图存 `figs/` 并在笔记里引用；成卡时把关键图挂到对应卡（`image` 字段）。
   - **绘图分工**：`tree_diagram.py` 画目录树/模块分层/包结构；**正式工程图（架构图 / 设计图 / 流程图 / 时序图 / 状态机 / ER / 类图）统一用 `code_figure.py render`**（`--type`：`architecture/workflow/sequence/lifecycle/class/erd/dataflow/timeline`，别名 `flow/state/er`），按需路由三后端：
     - `drawio`（drawio-skill）——分层设计图 spec（`groups`+`nodes`+`edges`，`source:"file:line"` 写出处）出**可编辑 `.drawio`** 并过 `validate.py`；看源码模块依赖直接 `--from python <pkg>` / `--from sql`；
     - `archify`——泳道流程图 / 分层架构 / 时序 / 状态机 / ERD / 类 / 数据流 / 时间线，卡片首选好看（紧凑 spec 写 `"legend": false` 隐藏英文图例）；
     - `graphviz`（`code_diagram.py` 六类 spec）——最快，缺 drawio/archify 兜底（要显式 `--tool graphviz`，`auto` 不降级）。
     - 选型口径：单链 3–5 步 → archify / graphviz（drawio 自动布局会把单链排成扁条、字偏小）；多层多节点 → drawio 设计图；要交可编辑文件 → drawio；前先 `python3 scripts/code_figure.py doctor --json` 看本机后端。按维度选 2–3 张，别把架构/类/时序塞一张。
   - `code-scan` 的 `symbols/relations`（类/接口/继承/实现候选）、`apis`（时序入口）、`entities`（ER 表）是选点线索，正则启发需回源码复核；spec 从 `tests/code-figure/specs/`（drawio 设计图 / IR / archify 泳道 / graphviz flow）或 `tests/code_diagram/specs/` 改写。字段、方言、路由表与坑表见 `references/code-diagrams.md`。
   - 画完必须打开 PNG 复核（中文无方框、文字不裁、关系可读），看 `<name>.figure.json` 的 `tool/validation/warnings` 确认走了预期后端；再 `--attach cards.json --cards N --caption` 挂卡（一图≤3 卡，`image_origin=code`）。
4. 笔记面向「接手开发的人」：先全局与主流程，再逐模块；每模块给入口、核心表/接口、关键分支、改动落点、本地调试方法。
5. 手机阅读友好：短段落、表格列数克制、宽表拆成「字段:说明」列表；细则见 `note-methods.md` 第十一节。

## D2.1 核心代码示例卡（snippet + 逐行注释）

「代码精讲」最容易退化成文字概述。要把一段**真实源码**搬进卡里，并且手机能读完，按下面四条做：

1. **选段标准**（一套工程 8–12 张代码卡，占总量 12%–25%）：
   - 状态/数据模型：状态字典、权限矩阵、枚举
   - 注册机制：路由表、插件注册、事件绑定
   - 核心算法：计算、几何变换、布局、解析
   - 判定与入口：权限判定、渲染入口、启动钩子
   - 不能选：压缩库、模板字符串拼出的整页 HTML、需要 40 行才成立的业务分支
2. **切段硬指标**：≤18 行（手机一屏）、单行 ≤72 字符；长函数只留「签名 + 关键分支 + 收尾」，中间用 `⋮` 或 `⋮3`（跳过 3 行）标省略，行号要顺延。
3. **注释三条式**：每条回答一种问题——「这行在干什么」「为什么这么写」「改这里会发生什么」；2–5 条，禁止逐行翻译语法。示例：
   ```json
   {"line": 6636, "text": "越权访问回落到首页：权限检查放在渲染前，避免先画再藏的信息泄露"}
   ```
4. **可机检**：`code_ref` 写 `相对路径:起始行-结束行`，`code` 里的每一行（省略行除外）必须能在该区间按序逐字命中；`check_cards` 会报
   `code_snippet_mismatch`（对不上，并给最近似行）、`code_ref_missing`、`code_snippet_too_long`、`code_line_too_wide`、`code_card_no_note`、`code_vendored_excerpt`。
5. **呈现样式与运行结果**：文字代码块由 `styles/_code.css` 统一渲染（离线语法高亮、语言/文件/行区间代码条、重点行浅琥珀底 + 序号圆标，与背面 `code_notes` 序号对应）；需要给读者看执行结果时在 atoms 加 `"code_result": "输出或结论"`，正面下方会渲染独立「运行结果」块（自动折行，不横滑）。
6. **文字代码块 / 代码截图 / 结构图三选一**（按需，不重复）：
   - 默认文字代码块：≤18 行、单行 ≤72 字符的片段，逐行讲解；一套 8–12 张代码卡。
   - **代码截图**（`code_shots.py`，`image_origin=code_shot`）：需要 20–50 行上下文、版式/缩进本身是信息（YAML/JSON/SQL/模板）、同屏标 2–4 个关注点、读码定位图时用；每专题 0–5 张、涉及卡 ≤25%，图注必须以「代码截图：」开头，不要和同卡文字代码块重叠。最短命令：
     ```bash
     python3 "$SKILL_DIR/scripts/code_shots.py" plan --cards "$OUT/gen/cards.json" --out "$OUT/plan/code-shots.json"
     # 勾选 selected:true 后：
     python3 "$SKILL_DIR/scripts/code_shots.py" render --manifest "$OUT/plan/code-shots.json" \
       --code-root "/path/to/repo" --out "$OUT/gen/figs/code" \
       --cards "$OUT/gen/cards.json" --attach "$OUT/gen/cards.json" --image-prefix figs/code/
     ```
     清单 schema、挂卡字段（`image_slot`/`image_fit`）、7 项校验码与手机验收见 `references/code-shots.md`。
   - 结构图（`code_figure.py` → drawio / archify / graphviz，`image_origin=code`）：架构/调用链/类关系/状态流转用图表达，不要用代码截图代替。

atoms 写法：

```json
{
  "type": "code",
  "front": "页面是怎么被路由表驱动渲染出来的？",
  "code": "function render() {\n  LungReader.unmount();\n  if (!S.logged) return;\n  ⋮\n  $('#view').innerHTML = r.render();\n  renderShell();\n}",
  "code_lang": "javascript",
  "code_ref": "正式版/index.html:6633-6645",
  "code_notes": [
    {"line": 6634, "text": "先卸载上一页的观察器，避免定时器泄漏"},
    {"line": 6636, "text": "越权访问回落到首页，权限检查在渲染前"}
  ],
  "code_result": "登录态有效：整页重绘后顶栏/侧栏同步；未登录：直接 return 不重绘",
  "back": "<ol><li>整页 innerHTML 重绘，不是组件级更新</li><li>渲染后同步顶栏/侧栏</li></ol>",
  "source": "正式版/index.html:6633-6645",
  "refs": [{"path": "正式版/index.html", "line_start": 6633, "line_end": 6645, "symbol": "render"}]
}
```

字段速查与反例见 `references/code-cards.md`。渲染由 `card_format.render_code_block()` 统一完成，出包与预览一致。

## D2.2 页面效果实证（截图入卡 + 实现方式）

有可运行界面的工程（单文件原型、H5、小程序、鸿蒙/客户端），**默认配页面截图**：只讲代码不给样子，接手的人得自己跑起来才能对上「他说的那个页面」。截图不是装饰，是证据链的一半：图回答「长什么样」，`file:line` 回答「怎么做的」，两者必须成对出现。

**两条截图路径，先判能不能跑，再选路径**（页面跑不起来也**不再**只画结构图了事）：

| 路径 | 适用 | image_origin | 图注前缀 | 脚本 |
|---|---|---|---|---|
| 运行实拍 | 页面能在本机真实启动 | `page_live` | `页面实拍：` | `page_shots.py` |
| 静态复刻（静态网页模拟） | 缺私服依赖 / 后端 / 设备宿主，跑不起来 | `page_mock` | `页面复刻（静态）：` | `page_replica.py`（`blocks` 或 `source_html`） |

**尽量包含口径（解读的代码涉及前端页面即适用，不限纯前端工程）**：笔记应尽量包含前端页面截图，无真机截图就用静态网页代码模拟界面、尽量与真机效果一致并截图保存到笔记中；`code_scan.py` 会给出 `frontend_pages.has_pages/candidate_count/by_platform`（纯 `.html/.htm` 业务页也算候选），`code-map.json` 里的 `page_candidates` 非空就视为有前端页面。此时缺 `plan/pages.json` 报 `page_plan_missing`，清单 `selected` 为空（即使写了 `reason`）报 `page_plan_empty_despite_frontend`，`delivery.py prepare/publish` 同样拒绝；只有 `code-map` 无候选（或旧专题/用户明确确认无页面后加 `--allow-missing-page-shots`）才允许空清单。

结构图/流程图继续用于架构、调用链、时序，**不替代页面外观**。

**拍摄用脚本，不手写 Playwright**：

```bash
python3 "$SKILL_DIR/scripts/page_shots.py" --html "<单文件或入口 URL>" \
  --spec plan/pages.json --out figs/pages --attach gen/cards.json
# 挂哪些卡由 spec 的 shots[].cards（1-based 卡号数组）决定；page_shots.py 没有 --cards 命令行参数
```

spec 是一个 JSON，`shots[]` 每项 = 一页截图：

```json
{
  "base": "#/dashboard",
  "boot_wait": 900,
  "shots": [
    {"name": "01-login", "phase": "boot", "base": "", "wait": 2600, "caption": "登录页：编译动画进行中"},
    {"name": "02-dashboard", "route": "dashboard", "role": "platform", "expect_route": "dashboard"},
    {"name": "03-screen", "route": "ai-screening", "role": "ai",
     "setup": "S.screening.flowDone = true; S.aiFlow = {phase:'confirmed', pct:100}",
     "expect_route": "ai-screening", "caption": "AI 初筛完成态"}
  ]
}
```

字段：`name`（输出文件名，自排序）、`route`（目标路由）、`param`、`role`（写进 `S.role` 再切角色）、`setup`（切过去之前改状态的 JS）、`actions`（切过去之后的动作，如点按钮）、`phase: "boot"`（重载一次并短等，专拍加载/登录态）、`base`（覆盖顶层 base）、`wait`、`expect_route`（失败即报错，防拍错页）、`caption`、`cards`（要挂的卡号）。

产物：`figs/pages/*.jpg`（默认压到宽 1400、JPEG q≈84，单张 100–200 KB）、`_report.json`/`_report.md`、`_contact-sheet.jpg`（一张缩略总览，**必须打开看一遍**再入卡）。

四条硬约束（都是踩过的）：

1. **headless 下自带启动动画不会自己跑完**：rAF 驱动的开场动画在无头模式被节流甚至冻结，等到超时还停在加载态。默认让 `base` 带 hash 直接进主界面（启动钩子命中 hash 就跳过动画）；加载态/登录页单独用 `phase:"boot"` 重载后短等再截。
2. **单文件应用的状态对象多是 `const S = {...}`**，不挂在 `window` 上，`page.evaluate` 里只能写 `typeof S !== 'undefined' ? ... : 0`，写 `window.S` 会拿到 `undefined` 并静默拍出错误页面。
3. **直接改 hash 打开非授权页会被渲染入口回落**（`if (!can(route)) S.route = homeRoute()`）。正确姿势是先进一个有权限的基线路由，再调页面自己的 `go(key, param)`。
4. **只展示完成态的页面**（建模结果、初筛结果、修复结果）要先 `setup` 出终态，否则拍到的全是空壳/占位；对拍两张（空态 + 完成态）时用不同 `name`，让读者看到入口与结果的区别。

**入卡三种写法**（同章混用，别每页都写三种）：

- `img` 卡：正面「这个页面靠什么撑起信息密度？」背面 3–4 条实现方式 + 图 + `file:line`；
- `qa` 卡带图：正面讲交互或状态流转，图作为背面佐证；
- `code` 卡：正面「这一页的渲染入口做了什么」，`code_ref` 指向 ROUTES/组件函数，背面补「为什么这样组织」，图按需配（只在能解释结构/流程/页面时配；原文/结构图优先，确需补图时用 `card_illustration.py --point-id`）。

图注写「页面名 + 角色视角 + 关键交互点」（如「M7 载入不合格样例：红色越界行 + 右栏可下发工单」），不要写「截图」。

**必出的一类卡：UI 声明 vs 代码执行**。原型里的「P2 不可签署」「四项校验全过才可执行」常常只是文案/静态勾选，代码里没有对应拦截。每条缺口一张卡，正面问「界面说 X，代码真的拦吗？」，背面写：UI 怎么声称 / 代码实际判据（`file:line`）/ 后果。这类卡是解读质量的试金石，比再补两个页面有用。

规模与配图：页面截图尽量覆盖核心页面（常见 12–20 张：核心链路 + 多端代表页 + 有状态差异的页），单卡不超 2 图；配图口径：每次专题至少 1 条笔记带 专题总结图（`card_illustration.py topic` 默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI；显式 `--ai-backend online` 才走公网 AI 生成 1 张/专题（缺省/auto 本机可用优先本机 ai_local））；其余按需且禁止单卡 AI，不是每张卡都有图。关键页面/流程优先用页面截图或结构图，确需补图的卡用 `card_illustration.py diagram --point-id`（archify）或 `render --point-id --provider drawio`（兜底 Pillow）本地绘制。

**跑不起来的工程：不走实拍，改走静态复刻（page_mock），别硬拍也别退回结构图**。先判定「能不能起服务」，别把时间花在 `npm install` 上：

| 症状 | 判定 | 处理 |
|---|---|---|
| `vue.config.js` 里 `require('./build')` 但仓库无 `build/` | 构建链缺件 | 不可跑 → 静态复刻 |
| 配置全在 `node_modules/<cli 包>` 里、仓库无 `node_modules` | 需私服装依赖 | 不装依赖 → 静态复刻（用户明确授权再试实拍） |
| `devServerProxy` 指向 `localhost:8070`、`180.101.x.x:8080` | 后端不在本机 | 不启后端 → 静态复刻 |
| 需要 APP 容器（`ejs.os.ejs` 为真才出内容） | 无宿主 | 静态复刻 |
| Android layout / iOS XIB、Storyboard 需要原生宿主 | 无设备宿主 | 静态复刻 |

**固定动作（五步，顺序别跳）：侦察页面 → 填 `plan/pages.json` → 能跑实拍 / 不能跑静态复刻 → 看总览图逐张核对 → 再写页面卡**。

```bash
# 1) 侦察多端页面候选（code_scan 结果里的 page_candidates 也可直接看）
python3 "$SKILL_DIR/scripts/page_replica.py" plan --root "<工程根>" --out plan/pages.json
# 2) 按源码补全 plan/pages.json 的 selected / sources / blocks / sample_texts / caption / cards 后渲染并挂卡
python3 "$SKILL_DIR/scripts/page_replica.py" render --plan plan/pages.json \
  --out gen/figs/pages --attach gen/cards.json --image-prefix figs/pages/
```

`plan` 默认按「每端最佳页保底 + 跨端/跨模块轮询补足」预选最多 20 页（`--max-select` 可调；显式 `--per-platform N` 恢复每端固定 N 页），其余标 `selected=false` 写非空原因；人工核对核心业务链页面后可继续把关键页改 `selected=true`。选页口径：**每端至少一页，尽量覆盖主要功能页面；主链路有状态差异的页补一张状态图**（如同一 H5 页「有数据 / 空态」各一张，弹窗/抽屉可用 `:visible` 开关变量置 true 拍打开态）。`code_audit.py` 对前端候选 ≥10 页但选中 <5 页记 `page_coverage_low` 告警。每页在清单里填：`platform`（web/h5/miniprogram/android/ios）、`viewport`、`sources`（源码文件 + 行号区间）、画面写法（声明式 `blocks`，或下文 `source_html` 源码直出，可混用）、`sample_texts`（示例数据）、`caption`、`cards`（挂卡卡号）。

**静态网页模拟的两种写法：`blocks` 声明式 vs `source_html` 源码直出**。页面结构复杂、手写 `blocks` 容易失真时，优先用 `source_html`：不跑 npm、不手写 HTML，直接拿现有前端源码静态展开成自包含 HTML。

```json
{
  "blocks": [
    {"type": "source_html", "file": "src/views/order/list.vue", "lines": "1-120",
     "data": {"loading": false, "rows": [{"id": 1, "name": "示例订单A", "active": true}]}}
  ],
  "sample_texts": ["示例订单A"]
}
```

| 源码类型 | `file` 指向 | 自动读取 | 静态展开 / 净化 |
|---|---|---|---|
| Vue | `.vue` | `<template>` + `<style>`（`scoped` 直接内联） | `v-for`/`v-if`/`v-else`/`v-show`/`v-model`/`{{ }}`；Element/Vant/AntD/uView 常见 UI 组件渲染成真实外观；同目录 import 的本地子组件递归展开（props/默认值/本地 data/具名与默认插槽，子组件并入 `sources`）；去掉 `@click`、`v-on:`、`v-html` |
| 小程序 | `.wxml` | 自动带同名 `.wxss`（`rpx` 按视口宽换算 px） | `wx:for`/`wx:if`/`wx:else`/`wx:elif`/`{{ }}`；去掉 `bind*`/`catch*` |
| 静态 HTML | `.html` / `.htm` | `<body>` + 内联 `<style>` + 同目录 `<link rel=stylesheet>` | 去掉 `<script>`、`on*` 事件、外链/远程资源（本地图走占位块，不留 `src`） |
| React | `.jsx` / `.tsx` | `return (` 的 JSX 片段 | `{rows.map(...)}`、`{cond && <JSX/>}`、`{cond ? <A/> : <B/>}`、`{expr}`、`className={...}`；同文件内大写函数组件（如 `<FilterBar items={...}/>`）自动展开；去掉 `onClick` 等 |

- `data` 提供模板里用到的变量（含循环项字段）；`data` 里的字符串值与 `sample_texts` 必须能在 `sources` 行区间里找到，否则渲染直接报错停止（不产图、不写回卡）。
- 只做静态求值，不执行任意 JS：不支持函数调用/复杂方法（如 `rows.filter(x => ...)`）会报错并提示「改用 data 预计算或 blocks」。
- **样式保真（SCSS/Less + 本地背景图 + 作用域隔离）**：`<style lang="scss">`/Less 直接用内置子集编译器展开（变量、`$var`/Less `@var` 注意 Less 的 `@media`/`@import` 边界、`@mixin`/`@include`、嵌套、`&`/`&:hover`/`&-title` 拼接、`#{$var}` 插值、`@media` 递归），一般无需 `ignore_style`；确实要用编译产物或框架全量 CSS 时用 `"css_from": ["dist/app.css"]`（显式指定时不受 `ignore_style` 影响）。所有规则统一加 `.src-page` 前缀隔离（含 `@media` 内部；`@keyframes` 内部与 `@font-face` 特殊处理，外部 `@font-face` 剔除），不会污染卡片外层 `.card`；CSS `url()` 指向本地图片/背景图（相对 CSS 文件自身目录解析）内联成 `data:` URI，远程 `url()` 与 `@import` 仍清除；无法编译的片段跳过并记 `style_warnings`。
- 报告 `_report.json` 的 `shots[]` 会写 `render_mode: "source_html" | "blocks"`、`source_parts: [{file, lines, part, kind, title, css}]`、`sample_texts_used`；图注、图顶标识条、`image_origin=page_mock` 与 `blocks` 路径完全一致，静态模拟永不冒充实拍。另含 `fidelity` 字段（UI 组件渲染数、子组件展开数、未解析组件 `unresolved_components`、样式告警 `style_warnings`、内联背景图数）——渲染后先看 `unresolved_components` 与 `_contact-sheet.jpg`，有未展开大块组件时用 `data` 预计算或 `blocks` 补齐重渲，让画面尽量贴近真机。
- 纯 HTML 多页站点（jQuery/layui/原生）：`page_replica.py plan` 也会把业务 `.html` 列为候选（排除挂载壳 `public/index.html`、打包产物、`docs/` 文档站与第三方目录），可直接 `source_html` 指向该文件并由它引同目录 CSS。

静态复刻的硬约束（违反即硬错误，不产图、不写回卡片）：

- **自包含离线**：HTML 内联 CSS、系统字体；禁止 `<script>`、CDN、外链字体、远程图片、`@import`、iframe；截图时浏览器层阻断 HTTP(S)（Playwright 路由拦截，无 Playwright 时 Chrome CLI 用死端口代理 + DNS 黑洞）。
- **源码证据**：每页必须填存在的源码文件与行号；渲染出的可见文案必须能在这些行区间里找到。确需示例数据（脱敏号码、示例企业名）只能写进 `sample_texts`，报告单独列出，不能夹带自编业务规则或结论。
- **身份标记**：图顶部固定标识条「页面静态复刻（非真机）· 依据源码绘制」（不覆盖页面内容）；图注、HTML、报告三处一致。`image_origin=page_mock` 只认「页面复刻（静态）：」图注，**严禁出现「实拍 / 真机截图 / 运行截图 / 真机」**。
- **可复核产物**：`figs/pages/*.png` + 同名 `.html`、`_report.json`、`_report.md`、`_contact-sheet.jpg`；报告记录平台、视口、来源文件与行号、源码哈希、图片哈希、`capture_kind=page_mock`、示例文案、挂卡卡号。
- **失败即停**：空白页、文件缺失、文案对不上源码、截图失败都报错退出，不留下半成品；先看 `_contact-sheet.jpg` 再逐张 Read 原图核对（没截错页、文字不溢出、元素不重叠、没有把未证实状态画进去）。
- **检查闭环**：`check_cards.py` 在存在 `plan/pages.json` 时校验选中页缺图、图不存在、报告哈希不符、图没被卡片引用、来源与清单不一致、把静态复刻标成实拍；带代码根/`code-map` 时还会读 `code-map.json` 的页面候选——缺 `plan/pages.json` 报 `page_plan_missing`，清单 `selected` 为空报 `page_plan_empty_despite_frontend`（`page_shots.frontend_candidates` 记录候选数）；旧专题放宽加 `--allow-missing-page-shots`（以上降为 warning）。代码解读交付（带 `--code-root`/`--code-map`）同样拒绝缺清单与空清单；确实没有前端页面的工程（`code-map` 无候选）写空清单并加顶层 `reason` 即可通过。

**截图之外：页面静态解剖（组件 / 数据 / 交互 / 生命周期 / 缺口）**。页面图只解决「长什么样」，还要回答「谁在驱动这一页」：组件树、数据字段、事件→handler→副作用链路、生命周期钩子、路由跳转、接口调用与「界面说 X、代码是否真拦」的契约缺口。只读源码静态提取（不执行 JS），每条带 `file:line`，解析不了写 `unresolved`：

```bash
python3 "$SKILL_DIR/scripts/page_analysis.py" scan --pages "$OUT/plan/pages.json" --out "$OUT/plan/page-analysis.json"
python3 "$SKILL_DIR/scripts/page_analysis.py" report --pages "$OUT/plan/pages.json" \
  --analysis "$OUT/plan/page-analysis.json" --out "$OUT/解读笔记/页面解剖总览.md"
```

- `plan/pages.json` 每页写 `analysis_depth`：`overview`（默认，仅需 1 张带 `page`+`page_aspect` 的卡，通常是外观卡）或 `deep`（再加 `analysis_required_aspects`，如 `["component","interaction","gap"]`）。支持 WXML+JS、Vue SFC、JSX/TSX、静态 HTML。
- 解剖卡在 atom 里加 `page`、`page_aspect`（`appearance|component|data|interaction|lifecycle|gap|contract`）、`page_analysis_ref`（`page-analysis.json#<page>`）；卡面讲结论，行号数字放 `refs` 不放正文（避免 `ungrounded_number`）。
- `check_cards`/`delivery` 校验 `page_analysis_missing`、`page_analysis_stale`（源码 `sha256` 变了要重跑 `scan`）、`page_analysis_uncovered`、`page_aspect_invalid`；**阶段 1 默认 warning**，加 `--require-page-analysis` 升硬错误，`--allow-missing-page-analysis` 兼容降级。详见 [页面解剖](page-analysis.md)。

实拍路径同样统一口径：`page_shots.py` 报告写 `capture_kind=page_live`、图注自动补「页面实拍：」前缀、挂卡写 `image_origin=page_live`。容器/架构类图仍优先选这五张：架构分层（谁调谁）、启动装配（入口几条分支）、协议/契约（宿主与页面的约定）、加密或鉴权链路（一条数据从进入到落地）、卡片/页面全景（在册 vs 历史、启用 vs 废弃）。

确实存在无法静态复刻的外观（相机/相册纹理、真实地图、第三方 WebView 内容）时，在 `使用说明.md` 的「已知限制」写明「N 张图为页面静态复刻（非真机），M 张为运行实拍」+ 原因，别让读者以为是漏拍。

## D2.3 七维交付物清单（读完代码后的产出核对）

轨道 D 的解读内容默认覆盖七个层面，不能静默缺失；某维不适用必须写「不适用 + 依据」：

| 层面 | 必须产出 | 对应脚本/字段 |
|---|---|---|
| 功能 | 页面清单/角色入口/交互状态/核心链路 + **前端页面截图**（`page_live` 实拍优先，跑不起来 `page_mock` 静态复刻） | `code_scan` 页面候选、`plan/pages.json`、`page_shots.py`/`page_replica.py` |
| 架构 | 架构图/目录图/流程/时序/状态机/ER 图（`image_origin=code`，看 PNG 与 `figure.json` warnings） | `code_figure.py`、`tree_diagram.py` |
| 代码 | 8–12 张核心文字代码卡（≤18 行 + `code_notes` + `code_ref`）+ 按需 0–5 张代码截图（20–50 行上下文/多关注点） | `code_shots.py`、atoms `code_*` |
| 语法 | 6–12 张语法卡：语言基础/框架机制/构建配置三类，每张绑定工程真实 `file:line` 与代码片段 | `references/code-syntax-cards.md`、atoms `dim:"syntax"`/`lang`/`syntax_concept` |
| 库表 | 表/实体/字段/索引/关联/读写路径 + ER 图；无数据库写清本地/缓存存储键与结构 | `code_profile` 的 `data_model`、`code_figure.py --type erd` |
| 接口 | 接口清单（方法/路径/入参/出参/鉴权/错误码）、请求封装与调用链、环境差异；无接口写「纯前端/内存数据」 | `code_profile` 的 `api_inventory`、时序/数据流图 |
| 逻辑 | 核心流程/规则表/状态机/校验矩阵/权限/异常分支/风险点，每条带 `file:line` | `code_profile` 的 `logic_hints`、流程图/状态图、`code_audit.py` |

atoms 推荐带 `dim`：`function | architecture | code | syntax | data | api | logic`（语法卡另带 `lang`、`syntax_concept`、可选 `syntax_category`）。质检统一跑 `python3 scripts/code_audit.py --out "$OUT" --code-root <repo> [--strict]`，输出 `review/code-audit.json/md`；`--strict` 会拦截缺维无说明、敏感值泄露、缺少边界声明与类型硬项缺失。

## D3 拆套与子牌组（建议 + 用户确认，不自动改结构）

阈值（`code_scan` 给建议，最终在 `plan/deck-plan.md` 确认）：

- 单模块 `est_cards ≥ 10` 或代码行 `≥ 3000` 或接口 `≥ 12`：建议作为父牌组下的子牌组（`父::模块名`）。
- 整套目标 **45–80 张**；单模块 **12–20 张**为宜。
- 总量 `> 80` 张、或存在多个独立业务域（如交易、结算、报表）：建议**拆成多套牌组**，各自有 `deck_id` 与 `使用说明.md`，而不是一个巨型父牌组。
- 模块只有 1–3 张卡时不要单开子牌组（`check_cards` 会给 `subdeck_too_fragmented` 警告），并入「总览/公共机制」。

有目录或分章节的解读笔记，同样可以在 merge 时用 `--subdeck chapter` 按笔记标题自动建议子牌组（见 SKILL.md A4）。两个容易踩的细节：

- 笔记文件已按 `01-…` 编号命名时，标题里常也带 `01`；`merge` 会先剥掉与序号相同的标题前缀，不会再出现 `01 01 需求落地`。
- 宿主工程里的接入文件往往只有十几行（`router/index.js` 21 行、`theme/index.ts` 13 行），`refs` 不要凭印象写行号；承载真实逻辑的通常是组件包里的 `router/static.js`、`views/*.vue`，行号以 Read 结果为准，否则 `check_cards` 报 `code_line_out_of_range`。

## D4 原子化：从解读笔记到 atoms

在 `plan/atoms/` 写原子 JSON（对象 `{"atoms":[...]}` 或数组均可，每批一个文件；可参考 `interpret_init.py` 生成的 `plan/atoms-example.json`，它特意放在 `atoms/` 目录外，避免被 `*.json` 通配误读）。
每张卡一个可独立作答的知识点，沿用标准字段：

```json
{
  "type": "qa",
  "front": "下单接口在什么条件下会拒绝库存扣减？",
  "back": "<ol><li>……（依据 OrderServiceImpl.java:128）</li></ol>",
  "chunk_id": "c-012",
  "deck": "订单业务精讲::交易下单",
  "chapter": "交易下单",
  "source": "order-service/src/main/java/.../OrderServiceImpl.java:128",
  "refs": [
    {"path": "order-service/src/main/java/.../OrderServiceImpl.java",
     "line_start": 118, "line_end": 145, "symbol": "createOrder"}
  ],
  "tags": ["订单", "库存"]
}
```

要点：

- `front/back` 两字段问答，背面 2–4 条要点、≤420 字，标出处；生成时间由出包统一补。
- `deck` 是完整牌组名（最高优先）；不填则用 `chapter` 匹配或全部归父牌组。
- `source` 可直接写 `file:line`；`refs` 是结构化代码出处，供 `check_cards --code-root` 校验。
- **七维与语法元数据**：推荐每条 atom 写 `dim`（`function/architecture/code/syntax/data/api/logic`）；语法卡另写 `dim:"syntax"`、`lang`、`syntax_concept`、可选 `syntax_category`（`language/framework/build`）；可选 `evidence_tag`、`confidence`。这些字段会原样进入 `cards.json` 供 `code_audit.py` 统计，不改变卡片模板与字段结构。
- **配图字段是 `image` + `image_caption`**，`image` 写相对 `OUT/gen` / `OUT` 的路径或绝对路径。每次专题至少要有 1 条带 专题总结图的笔记（`image_scope=topic`、`image_origin=self` 本地自绘（默认）或 `ai`（显式 `--provider ai`，每专题最多 1 张）、图注「专题图：」开头，缺图报 `topic_illustration_required`）；其余配图按需且禁止单卡 AI，不强制每张卡都有图。给出配图就校验路径/来源/图注。需要补单卡图时用 `card_illustration.py diagram --point-id`（archify）或 `render --point-id --provider drawio`（兜底 Pillow）本地绘制（`self`，图注「自绘：」，0 积分）；一图最多挂 3 张不同问法的卡，别让同一张图在相邻两卡重复出现。
- **chunk 从哪来**：先把写好的解读笔记（`解读笔记/` 整个目录）喂给 `ingest_source.py` 生成 `chunks.json`，
  原子的 `chunk_id` 指向笔记块；`source/refs` 再指向真实代码。这样既满足 grounding，又保留代码溯源。
- 业务模式优先「业务规则/流程/数据/接口/坑」类卡；技术模式增加代码对比、改错、配置类卡（`type: code`）。

**填空卡（`type: cloze`）的字段是 `text` + `extra`，不是 `front` + `back`**：写成 `front` 的挖空文本会被 merge 静默丢弃，出包后是一批空卡（`check_cards` 报 `cloze_empty`）。正确写法：

```json
{"type": "cloze",
 "text": "工程 <code>src/</code> 下共 {{c1::1098}} 个文件。",
 "extra": "<ol><li>整包约 16MB</li><li>行数前八全是框架与第三方</li></ol>",
 "chunk_id": "01-工程定位-0004", "source": "src/ 目录统计", "tags": ["体量"]}
```

`text` 里**只放一个 `{{c1::}}`**：`check_cards` 要求"填空一句恰好 1 个挖空"，多挖空（c2/c3）会同时触发 `cloze_count`。其余要点写进 `extra`，不要让 `text` 里出现 `…` 占位（读起来像缺字）。

**`judge` 与 `mcq` 有硬格式，凭「写得像」一定会被 check 拦下**（都是 `problems`，退出码 1）：

- `judge`：背面必须出现「答案」，且含「正确/错误/对/错」之一，否则 `judge_no_answer`。同时背面要点要 2–4 条（`bullet_count`），所以不能写成一段话，写成：

```json
{"type": "judge",
 "front": "判断：直接编辑 <code>src/pages.json</code> 加页面，构建后会保留。",
 "back": "<ol><li><b>答案：错误</b>。pages.json 是 78 个 router.js 合并的产物</li><li>手改会在下次构建被覆盖，要改对应目录的 router.js</li></ol>"}
```

- `mcq`：**4 个选项必须写在 `front` 里、行首是 `A.` `B.` `C.` `D.`**（正则逐行匹配 `^\s*[A-D][.、．:：]`），写在背面不算，报 `mcq_options … 实际 0`；背面还要有「答案：X」（`mcq_no_answer`）。选项放进正面后正面会变长，但 `front_too_long` 只对 `qa` 生效，不会误报。

```json
{"type": "mcq",
 "front": "哪张卡片的数据不来自 homepage 聚合接口？<br>\nA. 轮播图\nB. 热门专区\nC. 新闻资讯\nD. 一件事",
 "back": "<ol><li><b>答案：C</b>。新闻走配置项 + 栏目列表两段接口</li><li>其余三张都取 custom.*_json</li></ol>"}
```

批量修法：atoms 是 JSON，用一段脚本按 `type` 统一补齐（判定正误看背面首字是不是「错/不能/不一定」），比逐张手改快，但**改完要 grep 一遍确认语义没抄反**——「答案：正确/错误」一旦判反，比格式错误更伤。

## D5 merge 与质量闸门

```bash
OUT=<主题目录>   # 例如 <代码根>/anki/<主题>
# ingest 的 --out 传 "$OUT/ingest"：脚本直接把 chunks.json 写在 --out 目录下，不会自动再加一层
python3 "$SKILL_DIR/scripts/ingest_source.py" --in "$OUT/解读笔记" --out "$OUT/ingest"

# merge 的 --out 也传主题目录，cards.json/deck.json 写到 $OUT/gen/
python3 "$SKILL_DIR/scripts/plan_cards.py" merge \
  --chunks "$OUT/ingest/chunks.json" \
  --atoms "$OUT"/plan/atoms/*.json \
  --out "$OUT" \
  --deck "<父牌组名>" --deck-id <id_alloc 分配> \
  --style paper \
  --subdeck none          # 或 chapter：按解读笔记章节自动拆子牌组

python3 "$SKILL_DIR/scripts/check_cards.py" \
  --cards "$OUT/gen/cards.json" \
  --chunks "$OUT/ingest/chunks.json" \
  --code-root /path/to/repo \
  --code-map "$OUT/gen/code-map.json"
```

子牌组命名模板（`--deck-template`）的占位符是 **`{parent} {idx} {title}`**，`idx` 自动补两位；不是 `{index}` / `{chapter}`。写错不报错，只会静默生成一个名为 `::{index} {chapter}` 的牌组把全部卡装进去。改命名前先看 `plan_cards.py` 的 `render_deck_name`。

代码模式新增的检查结果：

- `code_source_missing`（警告）：`source/refs` 里的文件在 `--code-root` 下不存在。
  若该出处是需求文档/网页而非代码，可忽略，或不传 `--code-root`。
- `code_line_out_of_range`（警告）：引用行号超出文件实际行数。
- `module_no_cards`（警告）：`code-map` 建议覆盖的模块没有任何卡溯源到它；本期不做就在 `deck-plan.md` 标注范围。
- `result.code.modules[]`：每模块实际溯源到的卡数，用于判断覆盖是否偏科。

其余结构、去重、数字 grounding、子牌组碎片等检查与普通专题一致；有 error（退出码 1）先修。

**代码解读专项质检**：在 `check_cards` 之后运行 `code_audit.py --out "$OUT" --code-root <repo> [--strict]`，读取七维覆盖（功能/架构/代码/语法/库表/接口/逻辑）、证据覆盖/抽样行号、反幻觉与分类型验收，输出 `review/code-audit.json/md`；`delivery.py prepare/publish` 带 `--code-root` 时也会自动调用并把摘要写入 `review/brief.md`，可用 `--no-code-audit` 关闭。

### D5.1 已出过包的牌组再补一章：用 append_chapter，不要重跑 merge

`merge` 是按全部 atoms 重建 `cards.json`：它会把已有的 60 张整份重写、清空手工挂的配图、重排 kid，已导入的牌组等于从头再来。补一章（第 09 章「页面效果与实现方式」这类）走增量：

```bash
# 先把新章的 19 块并进 chunks.json，再：
python3 "$SKILL_DIR/scripts/append_chapter.py" \
  --cards "$OUT/gen/cards.json" --chunks "$OUT/ingest/chunks.json" \
  --atoms "$OUT/plan/atoms/08-pages.json" \
  --subdeck-name "<父牌组名>::08 页面效果与实现方式" \
  --category "<父牌组名>" --dry-run     # 看 planned/new/dup 与 cards_after
# 去掉 --dry-run 才写盘；写前自动备份 cards.before-append-<章>.json
```

它做四件事：只 merge 本章 atoms（临时目录）、**按正面归一化查重**（撞上旧卡就列出来并指向旧 `kid`，退出码 1 中止）、`kid` 接着已有最大值续号、补 `deck/category` 后追加。撞题是真问题（同一正面重复导入 = Anki 里两张卡），改正面再跑，别用 `--allow-dup`。

## D6 出包、验证、预览、导入

```bash
python3 "$SKILL_DIR/scripts/build_apkg.py" \
  --cards "$OUT/gen/cards.json" --out "$OUT/<牌组名>.apkg" --style paper
python3 "$SKILL_DIR/scripts/verify_apkg.py" \
  --apkg "$OUT/<牌组名>.apkg" --expect-cards <张数> \
  --deck "<父牌组名>" --expect-deck-count <子牌组数>   # 只数 :: 子牌组，不含父牌组
python3 "$SKILL_DIR/scripts/build_preview.py" \
  --cards "$OUT/gen/cards.json" --out "$OUT/卡片总表" --style all
# 用户要求直接导入时：anki_import.py（先 --ping），命令见 SKILL.md A7
```

**导入前先对账牌组名**（尤其接过别人的牌组、或自己以前改过牌组名）：

```bash
python3 "$SKILL_DIR/scripts/deck_align.py" --cards "$OUT/gen/cards.json" --deck "<父牌组名>"
```

只读检查三件事：声明的每个牌组在 Anki 里是否存在、父牌组名是否漂移（会给出 Anki 里的真实名）、同一正面是否重复。退出码 0 = 一致、1 = 漂移或重复、2 = 连不上 AnkiConnect。**发现漂移就改 `cards.json` 的 deck 名去对齐 Anki，绝不要在 Anki 里改名对齐 cards.json**——父名一改，`guid`（牌组名 + 正面）全变，重导会把每张卡再插一遍，60 张变 120 张。

多子牌组时确认：父牌组在 Anki 牌组树可见（`verify_apkg` 已校验层级）、预览按子牌组聚合、手机端宽表/大图可读。

## D7 交付与后续维护

交付物：`<牌组>.apkg`、`卡片总表*.html`、`解读笔记/`、`figs/`（含 `figs/pages/` 页面图：实拍 `page_live` 或静态复刻 `page_mock`，按报告 `capture_kind` 区分；按需含 `figs/code/` 代码截图与 `_report.json`）、`gen/code-map.*`、`plan/`（含页面清单 `pages.json` 与实拍 spec、代码截图清单 `code-shots.json`）、`使用说明.md`。

`使用说明.md` 至少写清：牌组结构与子牌组对应模块、内容口径（哪些是代码事实/哪些待确认）、建议学习顺序、
**六段生命周期里哪些章节已经写过、哪些仍是待补**、代码更新后的维护命令（重新 `code_scan` 对比、改解读笔记、增量补 atoms、同 deck+front 更新卡片），
以及**截图怎么复现**（实拍：`plan/pages.json` 的基线路由与各页前置状态 + `page_shots.py` 一条命令；静态复刻：同一份页面清单的 `sources`/`blocks` + `page_replica.py render` 一条命令，并注明哪些图是 `page_mock` 非真机；代码截图：`plan/code-shots.json` 的源码行区间 + `code_shots.py render --manifest ... --code-root ... --out gen/figs/code` 一条命令，改源码后重跑）、**追加章节走 `append_chapter.py`**、**导入前 `deck_align.py` 对账**。

目录结构、环境、构建部署这类内容会随环境漂移，写卡时优先写「判断方法」而不是「此刻的端口号」；
确需写具体值，标清「以 `application.yml:12` 为准，换环境要改」。

代码有改动时：重新跑 `code_scan`，对照 `code-map.json` 的接口/表/行数变化定位受影响模块，
更新对应解读笔记与原子；已导入的卡保持 `deck` 与正面不变即可按 guid 更新，**不要随意改父牌组名或把单牌组改成 `::` 分层**，
否则会被 Anki 当成新卡（历史教训，见 SKILL.md guid 兼容说明）。

---

## 一次完整解读的节奏建议

1. D0–D1：定模式/范围/落点，跑侦察，产出全景、模块清单与目录骨架（约占 20% 时间）。
2. D2：先写 `00 全景 + 01 主流程 + 02 目录职责 + 一个样板模块`，与用户确认口径和深度，再批量推进其余模块。
3. D1.2/D4：每读完一个模块立刻落 atoms（12–20 张），生命周期六段各补 3–8 张，不要等全读完再回忆。
4. D5–D6：分批 merge/check，最后统一出包验证。
5. 大仓分多期：一期一条核心链路 + 3–6 个模块、45–80 张卡；`00-全景与导航` 维护二期清单。
