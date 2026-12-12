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
3. 确认产出位置：
   - 被解读工程内：`<代码根>/anki/<主题>/`（默认，随仓库走）；
   - 或 anki 笔记仓库：`~/我的待办/Soft/anki笔记/10-牌组/<分类>/<主题>-业务模块精讲/`
     （业务承接默认分类 `06-业务与解决方案`，技术/框架放 `02-公司框架与平台` 或 `05-全栈与后端`，工具盘点放 `04-AI与智能体`）。
4. 用 `id_alloc.py` 分配 deck_id 段，避免复制旧 `deck.json` 撞 ID；模型 ID 全库共用，不要新造。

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
SKILL_DIR=~/我的待办/Soft/anki笔记/20-脚本/skills/anki-card-generator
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

### D1.1 工作空间里套着示例工程时，先裁作用域

给的是「工作空间根」（`WK-Java/demo-f10/demo` 这种，里面既有所解读的应用，也有框架示例、`node_modules` 同级子包）时，直接 `--root` 扫全量会得到失真的结果：页面数、接口数、模块数都被示例代码撑大，出卡预估和「建议拆套」跟着错。

```bash
# 只扫本次要解读的目录（逗号分隔，相对 --root）
python3 "$SKILL_DIR/scripts/code_scan.py" --root /path/to/repo --theme "<主题>" \
  --only "epoint-bug-component,epoint-bug-vue,scripts,tools,sql,docs" \
  --out <主题目录>/gen
```

判定口径：`--only` 里的目录 = 本次交付的代码 + 它的文档；宿主 `vue-web`/`epoint-web` 只在「接入改动」一章里点名小段，不整包扫。回归验证看两项：`modules` 数量与 `estimated_cards` 是否落到 15–25（156 文件 / 4 模块 / 16 张是可交付的量级），不是越大越全。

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
4. 笔记面向「接手开发的人」：先全局与主流程，再逐模块；每模块给入口、核心表/接口、关键分支、改动落点、本地调试方法。
5. 手机阅读友好：短段落、表格列数克制、宽表拆成「字段:说明」列表；细则见 `note-methods.md` 第十一节。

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
- **chunk 从哪来**：先把写好的解读笔记（`解读笔记/` 整个目录）喂给 `ingest_source.py` 生成 `chunks.json`，
  原子的 `chunk_id` 指向笔记块；`source/refs` 再指向真实代码。这样既满足 grounding，又保留代码溯源。
- 业务模式优先「业务规则/流程/数据/接口/坑」类卡；技术模式增加代码对比、改错、配置类卡（`type: code`）。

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

代码模式新增的检查结果：

- `code_source_missing`（警告）：`source/refs` 里的文件在 `--code-root` 下不存在。
  若该出处是需求文档/网页而非代码，可忽略，或不传 `--code-root`。
- `code_line_out_of_range`（警告）：引用行号超出文件实际行数。
- `module_no_cards`（警告）：`code-map` 建议覆盖的模块没有任何卡溯源到它；本期不做就在 `deck-plan.md` 标注范围。
- `result.code.modules[]`：每模块实际溯源到的卡数，用于判断覆盖是否偏科。

其余结构、去重、数字 grounding、子牌组碎片等检查与普通专题一致；有 error（退出码 1）先修。

## D6 出包、验证、预览、导入

```bash
python3 "$SKILL_DIR/scripts/build_apkg.py" \
  --cards "$OUT/gen/cards.json" --out "$OUT/<牌组名>.apkg" --style paper
python3 "$SKILL_DIR/scripts/verify_apkg.py" \
  --apkg "$OUT/<牌组名>.apkg" --expect-cards <张数> \
  --deck "<父牌组名>" --expect-deck-count <父+子牌组数>
python3 "$SKILL_DIR/scripts/build_preview.py" \
  --cards "$OUT/gen/cards.json" --out "$OUT/卡片总表" --style all
# 用户要求直接导入时：anki_import.py（先 --ping），命令见 SKILL.md A7
```

多子牌组时确认：父牌组在 Anki 牌组树可见（`verify_apkg` 已校验层级）、预览按子牌组聚合、手机端宽表/大图可读。

## D7 交付与后续维护

交付物：`<牌组>.apkg`、`卡片总表*.html`、`解读笔记/`、`figs/`、`gen/code-map.*`、`plan/`、`使用说明.md`。

`使用说明.md` 至少写清：牌组结构与子牌组对应模块、内容口径（哪些是代码事实/哪些待确认）、建议学习顺序、
代码更新后的维护命令（重新 `code_scan` 对比、改解读笔记、增量补 atoms、同 deck+front 更新卡片）。

代码有改动时：重新跑 `code_scan`，对照 `code-map.json` 的接口/表/行数变化定位受影响模块，
更新对应解读笔记与原子；已导入的卡保持 `deck` 与正面不变即可按 guid 更新，**不要随意改父牌组名或把单牌组改成 `::` 分层**，
否则会被 Anki 当成新卡（历史教训，见 SKILL.md guid 兼容说明）。

---

## 一次完整解读的节奏建议

1. D0–D1：定模式/范围/落点，跑侦察，产出全景与模块清单（约占 20% 时间）。
2. D2：先写 `00 全景 + 一条主流程 + 1 个样板模块`，与用户确认口径和深度，再批量推进其余模块。
3. D3–D4：每读完一个模块立刻落 atoms（12–20 张），不要等全读完再回忆。
4. D5–D6：分批 merge/check，最后统一出包验证。
5. 大仓分多期：一期一条核心链路 + 3–6 个模块、45–80 张卡；`00-全景与导航` 维护二期清单。
