# 代码工程分析图：架构 / 设计图 / 流程 / UML / ER（统一入口 `code_figure.py`；graphviz 六类 spec 走 `code_diagram.py`）

> 轨道 D「代码工程解读」专用绘图规范。与 `diagram-trees.md`（目录树/模块分层/包结构）、
> `weread-interpretation.md`（书籍知识点自绘）互补：那两者画「空间结构」与「概念解释」，
> 本篇画**代码的正式表达**——分层架构、UML 类图/时序图、逻辑流程、ER、状态机。
> 统一入口 `scripts/code_figure.py`：按需路由 **drawio（drawio-skill）/ archify / graphviz（code_diagram.py）**；
> 产出 PNG + 源文件（`.drawio`/`.ir.json`、`candidate.json`、`.dot`）+ `<name>.figure.json` 元数据（工具/校验/指纹/告警）。

---

## 1. 从全栈视角选图（先判断画哪种）

一张图只表达一个维度，别把架构、类关系、时序塞一张。配图口径：**每次生成专题至少 1 条笔记带 专题总结图**（`card_illustration.py topic` 默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回（`image_origin=self`、`image_scope=topic`；显式 `--ai-backend online` 才走公网 AI 生成 1 张/专题（缺省/auto 本机可用优先本机 ai_local）），缺图报 `topic_illustration_required`）；其余配图按需且单卡禁止 AI，不强制每张卡都有图。画图选择口径：**「不看图说不清、看了图一眼记住」才画**，否则不画；需要补单卡图的用 `card_illustration.py diagram --point-id`（archify）或 `render --point-id --provider drawio`（兜底 Pillow）（见 `references/topic-illustrations.md`）。

| 你想讲清什么 | 用哪种图（统一 `--type`） | 典型场景 |
|---|---|---|
| 系统分几层、模块怎么依赖、数据往哪流 | `architecture` | 前端→网关→服务→数据；单体/微服务边界；第三方集成点 |
| 类/接口之间的继承、实现、组合、依赖 | `class` | 领域模型、设计模式、框架扩展点、二开要改的类族 |
| 一次调用各角色按什么顺序交互、谁等谁 | `sequence` | 下单/登录/回调链路；同步 vs 异步；事务边界 |
| 一段逻辑怎么分支、判断条件与出口 | `workflow`（别名 `flow`） | 状态判定、校验流程、异常分支、算法步骤 |
| 表结构、主外键、一对多关系 | `erd`（别名 `er`） | 数据模型精讲、DDL 解读、迁移影响面 |
| 对象有哪些状态、什么事件触发迁移 | `lifecycle`（别名 `state`） | 订单/审批/工单状态机、终态与非法迁移 |

**和代码截图的边界**：结构图回答「谁调谁、怎么分层、什么状态」，`code_shots.py`（`image_origin=code_shot`）回答「这段 20–50 行源码长什么样、重点行在哪」，文字代码块（`type: code`）回答「≤18 行片段逐行讲解」——三者按需选，互不替代、同卡不重复展示同一段内容。结构/时序/状态/架构用 `code_figure.py`（路由 drawio / archify / graphviz，见第 2 节）；代码截图的清单、挂卡与校验见 `references/code-shots.md`。

组合建议：一份业务模块精讲通常配 **架构图（总览）+ 类图或 ER（结构）+ 时序或流程图（行为）** 共 2–3 张，挂在对应卡上；一张图最多挂 3 张卡且问法不同；其余真正需要图解的卡按需用 `card_illustration.py diagram --point-id`（archify）或 `render --point-id --provider drawio`（兜底 Pillow）补本地单卡图（0 积分，禁止单卡 AI）；专题必做的 专题总结图（`topic`）另算，不计入这 2–3 张结构图。

---

## 2. 工具路由：drawio / archify / graphviz 怎么选（统一入口 `code_figure.py`）

三种后端都能画架构/流程/时序/状态/类/ER，**先按「要交什么」选工具**，再用一套命令渲染：`code_figure.py render --type ... --spec ... --out ...`。`--tool auto` 按 spec 方言自动判后端；选中后端不可用或校验失败就 **stderr JSON + 退出码 1，不静默降级**（不会偷偷改 graphviz 出个次品）。

| 你要的 | `--tool` | spec 方言 | 产物 |
|---|---|---|---|
| 可编辑 `.drawio` 设计图（分层容器 + 节点/连线 + 源码出处） | `drawio` | 紧凑设计图 spec：`groups`+`nodes`+`edges`（见 2.1） | `.png` + `.drawio` + `.ir.json` + `.figure.json` |
| 让 drawio-skill 直接从源码建图（模块依赖 / SQL / OpenAPI / 已有 IR） | `drawio` + `--from KIND PATH` | `--from python scripts`、`--from sql db.sql`、`--from openapi api.json`…（KIND 同 drawio-skill） | 同上（`.ir.json` 自动写） |
| 卡片首选的好看紧凑图（泳道流程 / 分层架构 / 时序 / 状态机 / ERD / 类 / 数据流 / 时间线） | `archify`（或 auto） | archify 紧凑 spec 或完整 candidate（字段见 `topic-illustrations.md`；紧凑 spec 可写 `"legend": false` 关掉英文图例） | `.png` + `<name>.archify/candidate.json` + `diagram.svg` + `.figure.json` |
| 一眼快出 / 本机缺 drawio 或 archify 的保底 | `graphviz`（或 auto） | `code_diagram.py` 六类 spec（第 3 节） | `.png` + `.png.dot` + `.diagram.json` + `.figure.json` |

实测选型口径：

- **单链 / 少量节点**（3–5 步流程）→ `archify`（泳道好看、可关图例）或 `graphviz`（paper 配色、约 1s）；drawio 自动布局会把单链排成一行或一列，6 节点就是 1440×142 的「扁条」，字偏小（脚本会告警）。
- **多层多节点**（每层 ≥2 个节点）→ `drawio` 设计图（分组容器清楚、可编辑）或 `graphviz architecture`。
- **drawio 设计图有容量上限**：自动布局把所有节点按全局 rank 摆放、不按分组分块。宁企通实测：**9 节点 / 4 分组 → 1440×428 可读**；**19 节点 / 6 分组 → 1440×400 扁条、分组框互相重叠、标签压线**（`code_figure` 会告警「drawio 设计图 N 节点 / M 分组…自动布局按全局 rank 摆放」）。多分组大图（多端总体架构、全系统调用网）改用 `graphviz architecture`（`layers` 当分层 cluster：宁企通 13 节点 5 层 → 1051×593 可读）或 `archify architecture`（12 组件 → 917×446 可读）；drawio 留给 ≤10–12 节点的单模块设计图。
- **看源码结构**（模块依赖、表→类）→ `drawio --from python|sql|pyclasses`；整仓一屏会很密，按单个包/子目录出图，或先拆子域。实测 `--from javascript <Vue2 项目 src>` 会退化成 1440×36 扁条（触发「图过扁」告警），Vue/前端页面工程改用设计图 spec 或 `archify architecture`。
- **要交可编辑文件** → `drawio`（`.drawio` 直接用 draw.io 打开拖）。
- ER / 类图要快用 `graphviz er/class`；要精细字段/多重性表达用 archify 完整 candidate（`schemas/erd.schema.json`、`class.schema.json`）。
- **archify 渲染耗时**：validate + export-svg 各约 40s（宁企通实测单图约 84s），默认超时已提到 90s，可用环境变量 `ANKI_ARCHIFY_TIMEOUT` / `ANKI_DRAWIO_TIMEOUT` / `ANKI_CHROME_TIMEOUT` 调整；超时会连进程组一起杀掉（node / 无头 Chrome 不残留）。

`--type` 统一取值：`architecture / workflow / sequence / lifecycle / class / erd / dataflow / timeline`（别名 `flow→workflow`、`state→lifecycle`、`er→erd`）。后端映射：archify 同名直通；graphviz 映射为 `architecture/flow/sequence/state/class/er`，`dataflow/timeline` 不支持（直接报错）。

### 2.1 drawio 紧凑「设计图 spec」

```json
{"title":"订单模块设计图","subtitle":"Controller → Service → Mapper → MySQL",
 "groups":[{"id":"access","label":"接入层"},{"id":"biz","label":"业务层"}],
 "nodes":[{"id":"h5","label":"H5 页面","group":"access","kind":"frontend","source":"web/src/order/list.js:12"},
          {"id":"svc","label":"OrderService","group":"biz","kind":"service","note":"下单/取消/查询"}],
 "edges":[{"from":"h5","to":"svc","label":"调用","kind":"data"}]}
```

- `nodes[].id/label` 必填；`id` 不能是 `0`/`1`（draw.io 保留 id）、不能重复；`edges[].from/to` 必须指向已声明节点，否则报错拦住（和 drawio-skill 规矩一致）。
- `groups[]` 是分层容器：标题取 `label`；`group` 写 `"接入层/订单模块"` 可画嵌套容器；不写 `group` 的节点画在容器外。
- `kind` 归到 drawio-skill 已知类型：`service`（默认）/ `database` / `queue` / `gateway` / `external` / `actor`；也收常见别名（`frontend|web|page|controller|backend|module → service`、`api|nginx|lb → gateway`、`db|mysql|redis|cache → database`、`mq|kafka → queue`、`user|client → actor`），认不出的告警并按 service 画。
- `source`: `"path/file.ext:行号"` → IR `provenance`；`note` → `properties.note`；`width`/`height` 可选（默认 160×70）。
- 也直接吃 drawio-skill Diagram IR（`{"schema":"drawio-skill/diagram-ir/v1","metadata":{},"nodes":[],"edges":[]}`）。

### 2.2 archify 紧凑 spec（摘要，全表见 `topic-illustrations.md`）

- workflow：`{"title","legend":false,"nodes":[{"id","label","sublabel","type","lane","col"}],"lane_labels":{"user":"用户"},"edges":[{"from","to","label"}]}`；`type` ∈ `frontend/backend/database/cloud/security/messagebus/external`。
- architecture：`components/connections`；sequence：`participants/messages`；lifecycle：`states/mainPath/transitions`；tree：`nodes[].parent`（`code_figure` 不走 tree，目录树仍用 `tree_diagram.py` / `card_illustration.py diagram`）。
- erd / class / dataflow / timeline：传 archify 完整 candidate（`schema_version` + `diagram_type` + `meta` + 各类型字段）。
- 图例：紧凑 spec 写 `"legend": false`（或 `"hidden"`）→ `meta.legend={"mode":"hidden"}`，中文卡片里不再带底部英文 Legend；也可给 `{"mode":"all","entries":{...}}`。

### 2.3 产物、校验与元数据

- 校验：drawio 过 `validate.py --json`（有 error 即失败，结果写 `validation.errors/warnings`）；archify 过 `archify.mjs validate <type> <candidate> --quality showcase --json`（有失败诊断即失败，写 `validation={ok,checks}`）。
- `<name>.figure.json`：`tool / type / title / png / size / source / validation / spec_sha256 / fingerprint / created_at / attached_cards / warnings`。
- 同 spec 同参数再跑命中 `fingerprint` → `status:"keep"` 不重渲；改 spec 或加 `--force` 才重渲。
- 尺寸：宽 >1440px 自动等比缩小（需 Pillow）；高宽比 >1.8 或宽高比 >6 告警（拆图 / `--direction LR` / 换 archify 分泳道）。drawio 未给 `--direction` 时先按 TB 试建量包围盒，太瘦高自动改 LR 排布并告警。
- 失败契约：spec 不合法 / 后端不可用 / 校验不过 / 卡号越界 → stderr `{"ok":false,"error":"..."}` + 退出码 1；不落半成品、不改 `cards.json`。
- 样例 spec：`tests/code-figure/specs/`（`architecture.design.json`、`architecture.ir.json`、`workflow.archify.json`、`flow.graphviz.json`），测试在 `tests/code-figure/test_code_figure.py`。

---

## 3. graphviz 六类 spec 字段速查（`code_diagram.py`）

通用字段：`type`（必填）、`title`、`theme`（paper/classic/code）、`rankdir`（TB/LR）、`footnote`。各类型其余字段：

### 3.1 architecture（分层架构）
```json
{"type":"architecture","rankdir":"TB",
 "layers":[{"label":"接入层","note":"可选，作 tooltip",
            "nodes":[{"id":"h5","label":"H5 门户","note":"可选"}]}],
 "flows":[{"from":"h5","to":"gw","label":"HTTPS","kind":"async"}]}
```
- 每个 `layer` 画成一个 cluster（分层带底色）；`flows` 画跨层箭头，`kind=async` 用虚线。
- `id` 在 flows 里引用节点；层内 `id` 全图唯一。

### 3.2 class（UML 类图）
```json
{"type":"class","rankdir":"LR",
 "classes":[{"id":"order","name":"Order","stereotype":"<<Entity>>",
             "attrs":["orderNo: String","status: OrderStatus"],
             "methods":["pay()","cancel(): void"],"note":"订单主对象"}],
 "relations":[{"from":"order","to":"base","kind":"inherit"}]}
```
- `stereotype` 写在类框顶部灰字；`attrs`/`methods` 逐行列；`note` 列在最后一行。
- `kind` 六选一：`inherit`（泛化，空心三角→父类）、`implements`（实现，空心三角虚线→接口）、`associate`（关联，实线箭头）、`depend`（依赖，虚线开放箭头）、`aggregate`（聚合，空心菱形在整体端）、`compose`（组合，实心菱形在整体端）。**菱形画在 `from` 端**，所以「整体 → 部分」写 `from=整体`。
- `label` 可给关系加卡标（如 `1 : *`）。

### 3.3 sequence（UML 时序图）
```json
{"type":"sequence","rankdir":"TB",
 "actors":[{"id":"u","label":"用户","role":"actor"},
           {"id":"s","label":"OrderService","stereotype":"<<Service>>"}],
 "messages":[{"from":"u","to":"s","label":"createOrder()","kind":"sync","activate":true},
             {"from":"s","to":"u","label":"OrderVO","kind":"return"}],
 "notes":[{"after":2,"label":"事务边界说明"}]}
```
- `actors[].role=actor` 用深色框区分外部角色；`stereotype` 放在名字上方。
- `kind` 四选一：`sync`（实线实心箭头）、`async`（实线开放箭头）、`return`（虚线开放箭头）、`self`（自调用回环）。`activate=true` 把该消息箭头加粗表示激活。
- 消息按数组顺序自上而下编号 ①②③…；`notes[].after` 指第几条消息（1-based），note 水平挂在该行、不斜穿生命线。
- 每个参与者在每一行都有个点节点，保证 rank 对齐；上限 actors≤6、messages≤14（超出告警，建议拆图）。

### 3.4 flow（逻辑流程图）
```json
{"type":"flow","rankdir":"TB",
 "nodes":[{"id":"s","label":"开始","shape":"start"},
          {"id":"q","label":"库存足够？","shape":"decision","note":"查可用库存"},
          {"id":"e","label":"结束","shape":"end"}],
 "edges":[{"from":"s","to":"q"},{"from":"q","to":"e","label":"否","kind":"no"}]}
```
- `shape` 六选一：`start`（椭圆）、`end`（双圆）、`decision`（菱形）、`io`（平行四边形）、`process`（矩形，默认）、`subroutine`（立体框）。
- `edges[].kind=no/false/reject` 时该分支线标红，用于突出异常出口。

### 3.5 er（ER 图）
```json
{"type":"er","rankdir":"LR",
 "entities":[{"id":"order","name":"t_order","note":"订单主表","attrs":[
    {"name":"id","type":"bigint","key":"PK"},
    {"name":"user_id","type":"bigint","key":"FK"}]}],
 "relations":[{"from":"user","to":"order","label":"下单","card":"1 : N"}]}
```
- `attrs[].key` 填 `PK`/`FK`/`UK` 会红色方括号标注；`type` 灰字。`card` 与 `label` 用 `·` 连接显示在无向关系线上。
- 关系是**无向**的（`arrowhead=none`），基数写进 `card` 文本，不靠箭头方向表达。

### 3.6 state（状态机）
```json
{"type":"state","rankdir":"LR",
 "states":[{"id":"beg","kind":"start"},
           {"id":"wait","label":"待支付","note":"30 分钟有效"},
           {"id":"done","label":"完成","kind":"end"}],
 "transitions":[{"from":"beg","to":"wait","label":"创建订单"}]}
```
- `kind`：`start`（实心圆）、`end`（命名时=粗边圆角框带 ◉，无名时=双圆）、省略=普通圆角状态。
- 终态若要显示文字就在 `label` 里写，脚本会自动选带字的画法；只画终止符就留空 `label`。

---

## 4. 命令与挂卡

```bash
SKILL_DIR=/Volumes/SanDis1TB/anki笔记/20-脚本/skills/anki-card-generator

# 0) 先看本机有什么（只读，不落文件）：drawio / drawio_skill / graphviz / archify / node / chrome / pillow
python3 "$SKILL_DIR/scripts/code_figure.py" doctor --json

# 1) drawio 设计图（auto 认出设计图 spec → validate.py → draw.io 导出 PNG）
python3 "$SKILL_DIR/scripts/code_figure.py" render --type architecture \
  --spec figs/arch.design.json --out figs/架构.png
# 2) drawio 从源码直接建模块依赖图（KIND：python/sql/openapi/pyclasses/js/go/rust/ir…）
python3 "$SKILL_DIR/scripts/code_figure.py" render --type architecture --tool drawio \
  --from python path/to/pkg --out figs/模块依赖.png
# 3) archify 泳道流程图 + 渲完直接挂卡
python3 "$SKILL_DIR/scripts/code_figure.py" render --type workflow \
  --spec figs/flow.archify.json --out figs/流程.png \
  --attach gen/cards.json --cards 3,7 --caption "看下单主流程"
# 4) graphviz（六类 spec 直接复用，参数 --direction / --width / --repo-root / --force）
python3 "$SKILL_DIR/scripts/code_figure.py" render --type flow \
  --spec figs/flow.json --out figs/流程_gv.png
# 5) 只把画好的图挂卡（不重渲，--type/--spec 可省）
python3 "$SKILL_DIR/scripts/code_figure.py" render --attach gen/cards.json \
  --image figs/架构.png --cards 2,5 --caption "分几层、数据往哪流"

# 直接用 graphviz 后端（等同 code_figure --tool graphviz）
python3 "$SKILL_DIR/scripts/code_diagram.py" --spec figs/arch.json --out figs/arch.png
python3 "$SKILL_DIR/scripts/code_diagram.py" --attach gen/cards.json \
  --image figs/arch.png --cards 2,5 --caption "分几层、数据往哪流"
```

- `code_figure.py render` 默认输出一行 JSON 到 stdout（`status: rendered|keep|attached`，含 `tool/size/warnings/attach`）；失败看 stderr JSON。
- `--attach` 写 `image`/`image_caption`/`image_origin=code`，只改指定卡号（1-based），回打印 `image_ratio`；卡号越界直接退出不落盘；>3 张卡告警。
- 图注写「看什么」，不要只写「示意图」；`image_origin=code` 与自绘 (`self`)、书中裁图 (`book`) 区分，便于 `check_cards` 交叉核对。
- 图注以「架构图/类图/时序图/流程图/ER/状态图/自绘」开头不加前缀，否则自动加「代码图：」。
- graphviz 专属参数：`code_diagram.py --theme` 覆盖配色、`--font "PingFang SC"` 解中文方框、`--rankdir` 覆盖方向。
- 测试 spec：graphviz 六类在 `tests/code_diagram/specs/`；code_figure 四方言样例在 `tests/code-figure/specs/`。

---

## 5. 手机优先与复核（红灯）

- 默认按类型选方向（架构/流程/状态=TB，类/时序/ER=LR），宽自动压到 ≤1080px（超宽降 dpi、过窄提 dpi 防糊）；高宽比 >1.8 会告警「手机需多次滑动」。
- 主节点≤12、时序 actors≤6 / messages≤14，超出告警并建议拆图；一图最多挂 3 张卡。
- **画完必须打开 PNG 复核**：中文无方框、文字没被裁、父子/调用/迁移关系一眼懂；大图先 `sips -Z 900` 缩小再看。
- 终端态、菱形判断、组合菱形、虚线返回值是最容易被裁/看错的地方，重点看这几处。

---

## 6. 与轨道 D 的衔接

1. `code_scan.py` 侦察给模块/接口/表/页面地图 → 按第 1 节选型，决定画哪 2–3 张图。
2. `code_figure.py doctor --json` 看本机可用后端；按第 2 节路由表定每个图用 drawio / archify / graphviz。
3. `interpret_init.py` 生成解读笔记骨架 → 人工读码补齐后，在 `figs/` 写对应方言语的 spec（可先仿 `tests/code-figure/specs/` 或 `tests/code_diagram/specs/` 样例）；源码依赖图可直接 `--from python <pkg>`。
4. `code_figure.py render ... --out figs/xx.png` 渲图（自动校验）→ **打开 PNG 复核** → `--attach` 挂到 `gen/cards.json`（或写 atoms 时直接给 `image`）。看 `<name>.figure.json` 的 `tool/validation/warnings` 确认走了预期后端。
5. `check_cards.py --code-root --code-map` 校验溯源；`build_apkg.py` 出包时图自动进包。
6. 数据类图（ER/状态/时序）的结论必须来自读码，spec 只是表达形式；不确定写「待确认」，禁止凭类名机翻。

---

## 7. 常见坑

| 现象 | 原因 | 处置 |
|---|---|---|
| 中文方框 | dot 字体无 CJK 字形 | `--font "PingFang SC"`（macOS）/ `Noto Sans CJK SC`（Linux） |
| 图超宽/超高 | 节点多、LR 层级深 | 降节点数、拆图、改 `--rankdir TB`；一图≤3 卡 |
| 组合/聚合菱形方向反了 | 写在 `to` 端 | 改成 `from=整体, to=部分` |
| 时序图消息错位 | actors id 与 messages 对不上 | 确认 `from/to` 都在 `actors[].id` 里（脚本会报错拦住） |
| 终态没文字 | `end` 状态 `label` 留空 | 填 `label` 自动改粗边带字画法；要纯终止符才留空 |
| 挂卡后图不显示 | image 用了绝对路径或文件不在 cards.json 同级 | 用相对路径；`build_apkg.py` 会改名进包 |
| ER 主外键没标红 | `key` 写成小写或全名 | 只认 `PK`/`FK`/`UK`（大小写不敏感） |
| 缺 专题总结图 | 卡检报 `topic_illustration_required` | 跑 `card_illustration.py topic --atoms ...`（或 `--cards ...`）默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回（0 积分）；结构图仍按需挂卡 |
| 一图挂太多卡 | 图册化 | 一图 ≤3 卡，超了拆图或改文字判据；旧专题兼容模式才看 `image_ratio` |
| drawio 出图 1440×142 这种「扁条」/字偏小 | drawio-skill 自动布局把单链排成一行或一列（6 节点一行）；告警「图过扁」/「TB 布局过高已自动改 LR」 | 单链改 `archify`（泳道）或 `graphviz`；或拆成 2 张；要 drawio 就改多节点分层设计 |
| drawio 设计图 N 节点 / M 分组时分组框重叠、标签压线 | 自动布局按全局 rank 摆放节点，不按 `groups` 分块；>12 节点或 ≥11 节点且宽高比 ≥3.2 时 `code_figure` 告警 | 拆成每张 ≤10–12 节点的子图；总体架构/调用网改 `graphviz architecture`（layers）或 `archify architecture` |
| 报 `archify_timeout` / `archify_validate_timeout`（45s） | archify 冷启动 validate、export-svg 各约 40s，45s 上限偶发超时；旧版超时只杀直接子进程，node/Chrome 孙进程残留会拖垮后续渲染 | 默认超时已提 90s；急用 `ANKI_ARCHIFY_TIMEOUT=180`；确认没有残留 `render-architecture.mjs` 进程后重试（新版 `run_cmd` 会杀整个进程组） |
| `--from javascript <Vue src>` 出 1440×36 扁平条 | drawio-skill javascript 导入不解析 Vue SFC / 仅按 import 建边，前端工程退化 | 前端工程用设计图 spec（≤10 节点）或 `archify architecture`；`--from` 以 python/sql/openapi 为主 |
| drawio 设计图的分组标题显示成 group id（如 access） | 直接写 IR 时只给了 `properties.group`；drawio-skill 只认顶层 `group`/`groupLabel` 画容器 | 用 `code_figure` 紧凑设计图 spec（`groups[]`+`groups` 的 label 自动当容器标题），或手写 IR 时把 `group` 放节点顶层 |
| `--from python 整仓` 一屏密密麻麻看不清 | 模块依赖图节点太多 | 按单个包/子目录出图，或先拆子域再合；同目录会撞图的先压成 1 张总览 + N 张子域 |
| 报 `drawio_skill_unavailable` / `drawio_unavailable` / `archify_unavailable` | 缺 drawio-skill / draw.io CLI / archify 或 node / Chrome | `code_figure.py doctor --json` 查哪个缺；装对应工具或 `export DRAWIO_SKILL_HOME=...` / `ARCHIFY_HOME=...`；没装就先 `--tool graphviz` 显式改走 graphviz（不会自动降级） |
| 报 `archify_invalid` / `drawio_invalid` | 候选没过 archify validate / drawio-skill validate.py（少必填字段、边端点不存在、缺 `meta.output` 等） | 按 stderr 里的诊断改 spec；archify 完整 candidate 记得 `meta.output:"diagram.html"` 与必需字段（workflow 要 `lanes`+`edges`） |
| archify 图底部带英文 Legend（User UI / Agent logic…） | archify 默认 `mode:auto` 图例 | 紧凑 spec 加 `"legend": false`；完整 candidate 写 `"meta":{"legend":{"mode":"hidden"}}` |
| 挂卡后图注前面多了「代码图：」 | 图注不以「架构图/类图/时序图/流程图/ER/状态图/自绘」开头 | 不想带前缀就把图注写成「架构图：…」这种开头，或直接用 `--image` 手写 `image_caption` |
