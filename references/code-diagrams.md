# 代码工程分析图：架构 / UML / 逻辑（脚本 `code_diagram.py`）

> 轨道 D「代码工程解读」专用绘图规范。与 `diagram-trees.md`（目录树/模块分层/包结构）、
> `weread-interpretation.md`（书籍知识点自绘）互补：那两者画「空间结构」与「概念解释」，
> 本篇画**代码的正式表达**——分层架构、UML 类图/时序图、逻辑流程、ER、状态机。
> 产出 PNG + 同名 `.json` 元数据（含 dot 源路径、尺寸、字体、告警），paper 配色与卡片同色系。

---

## 1. 从全栈视角选图（先判断画哪种）

一张图只表达一个维度，别把架构、类关系、时序塞一张。配图口径：**每次生成专题至少 1 条笔记带 专题总结图**（`card_illustration.py topic` 默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回（`image_origin=self`、`image_scope=topic`；显式 `--ai-backend online` 才走公网 AI 生成 1 张/专题（缺省/auto 本机可用优先本机 ai_local）），缺图报 `topic_illustration_required`）；其余配图按需且单卡禁止 AI，不强制每张卡都有图。画图选择口径：**「不看图说不清、看了图一眼记住」才画**，否则不画；需要补单卡图的用 `card_illustration.py diagram --point-id`（archify）或 `render --point-id --provider drawio`（兜底 Pillow）（见 `references/topic-illustrations.md`）。

| 你想讲清什么 | 用哪种 `type` | 典型场景 |
|---|---|---|
| 系统分几层、模块怎么依赖、数据往哪流 | `architecture` | 前端→网关→服务→数据；单体/微服务边界；第三方集成点 |
| 类/接口之间的继承、实现、组合、依赖 | `class` | 领域模型、设计模式、框架扩展点、二开要改的类族 |
| 一次调用各角色按什么顺序交互、谁等谁 | `sequence` | 下单/登录/回调链路；同步 vs 异步；事务边界 |
| 一段逻辑怎么分支、判断条件与出口 | `flow` | 状态判定、校验流程、异常分支、算法步骤 |
| 表结构、主外键、一对多关系 | `er` | 数据模型精讲、DDL 解读、迁移影响面 |
| 对象有哪些状态、什么事件触发迁移 | `state` | 订单/审批/工单状态机、终态与非法迁移 |

组合建议：一份业务模块精讲通常配 **架构图（总览）+ 类图或 ER（结构）+ 时序或流程图（行为）** 共 2–3 张，挂在对应卡上；一张图最多挂 3 张卡且问法不同；其余真正需要图解的卡按需用 `card_illustration.py diagram --point-id`（archify）或 `render --point-id --provider drawio`（兜底 Pillow）补本地单卡图（0 积分，禁止单卡 AI）；专题必做的 专题总结图（`topic`）另算，不计入这 2–3 张结构图。

---

## 2. 六类 spec 字段速查

通用字段：`type`（必填）、`title`、`theme`（paper/classic/code）、`rankdir`（TB/LR）、`footnote`。各类型其余字段：

### 2.1 architecture（分层架构）
```json
{"type":"architecture","rankdir":"TB",
 "layers":[{"label":"接入层","note":"可选，作 tooltip",
            "nodes":[{"id":"h5","label":"H5 门户","note":"可选"}]}],
 "flows":[{"from":"h5","to":"gw","label":"HTTPS","kind":"async"}]}
```
- 每个 `layer` 画成一个 cluster（分层带底色）；`flows` 画跨层箭头，`kind=async` 用虚线。
- `id` 在 flows 里引用节点；层内 `id` 全图唯一。

### 2.2 class（UML 类图）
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

### 2.3 sequence（UML 时序图）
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

### 2.4 flow（逻辑流程图）
```json
{"type":"flow","rankdir":"TB",
 "nodes":[{"id":"s","label":"开始","shape":"start"},
          {"id":"q","label":"库存足够？","shape":"decision","note":"查可用库存"},
          {"id":"e","label":"结束","shape":"end"}],
 "edges":[{"from":"s","to":"q"},{"from":"q","to":"e","label":"否","kind":"no"}]}
```
- `shape` 六选一：`start`（椭圆）、`end`（双圆）、`decision`（菱形）、`io`（平行四边形）、`process`（矩形，默认）、`subroutine`（立体框）。
- `edges[].kind=no/false/reject` 时该分支线标红，用于突出异常出口。

### 2.5 er（ER 图）
```json
{"type":"er","rankdir":"LR",
 "entities":[{"id":"order","name":"t_order","note":"订单主表","attrs":[
    {"name":"id","type":"bigint","key":"PK"},
    {"name":"user_id","type":"bigint","key":"FK"}]}],
 "relations":[{"from":"user","to":"order","label":"下单","card":"1 : N"}]}
```
- `attrs[].key` 填 `PK`/`FK`/`UK` 会红色方括号标注；`type` 灰字。`card` 与 `label` 用 `·` 连接显示在无向关系线上。
- 关系是**无向**的（`arrowhead=none`），基数写进 `card` 文本，不靠箭头方向表达。

### 2.6 state（状态机）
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

## 3. 命令与挂卡

```bash
SKILL_DIR=/Volumes/SanDis1TB/anki笔记/20-脚本/skills/anki-card-generator
# 渲图（产出 <name>.png + <name>.diagram.json 元数据）
python3 "$SKILL_DIR/scripts/code_diagram.py" --spec figs/arch.json --out figs/arch.png
# 渲图并直接挂卡（一条命令完成，避免「图没生成就挂上去」）
python3 "$SKILL_DIR/scripts/code_diagram.py" --spec figs/class.json --out figs/class.png \
  --attach gen/cards.json --cards 3,7,11 --caption "看继承树与组合关系"
# 只把已画好的图挂卡
python3 "$SKILL_DIR/scripts/code_diagram.py" --attach gen/cards.json \
  --image figs/arch.png --cards 2,5 --caption "分几层、数据往哪流"
```

- `--theme` 覆盖 spec 配色；`--font "PingFang SC"` 解决中文方框；`--rankdir` 覆盖方向。
- `--attach` 写 `image`/`image_caption`/`image_origin=code`，只改指定卡号（1-based），并回打印 `image_ratio`；卡号越界直接退出不落盘。
- 图注写「看什么」，不要只写「示意图」；`image_origin=code` 与自绘 (`self`)、书中裁图 (`book`) 区分，便于 `check_cards` 交叉核对。
- 测试 spec 在 `tests/code_diagram/specs/`，六种齐全，可直接改字段复用。

---

## 4. 手机优先与复核（红灯）

- 默认按类型选方向（架构/流程/状态=TB，类/时序/ER=LR），宽自动压到 ≤1080px（超宽降 dpi、过窄提 dpi 防糊）；高宽比 >1.8 会告警「手机需多次滑动」。
- 主节点≤12、时序 actors≤6 / messages≤14，超出告警并建议拆图；一图最多挂 3 张卡。
- **画完必须打开 PNG 复核**：中文无方框、文字没被裁、父子/调用/迁移关系一眼懂；大图先 `sips -Z 900` 缩小再看。
- 终端态、菱形判断、组合菱形、虚线返回值是最容易被裁/看错的地方，重点看这几处。

---

## 5. 与轨道 D 的衔接

1. `code_scan.py` 侦察给模块/接口/表/页面地图 → 按第 1 节选型，决定画哪 2–3 张图。
2. `interpret_init.py` 生成解读笔记骨架 → 人工读码补齐后，在 `figs/` 写图的 spec（可先仿 `tests/` 样例）。
3. 本脚本渲图 → 看图复核 → `--attach` 挂到 `gen/cards.json`（或写 atoms 时直接给 `image`）。
4. `check_cards.py --code-root --code-map` 校验溯源；`build_apkg.py` 出包时图自动进包。
5. 数据类图（ER/状态/时序）的结论必须来自读码，spec 只是表达形式；不确定写「待确认」，禁止凭类名机翻。

---

## 6. 常见坑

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
