# 专题总结图（必做）与按需配图（默认 0 积分本地绘制）

默认口径：**每次生成 Anki 笔记，至少 1 条笔记要带一张「专题总结图」**（`image_scope=topic`、`image_origin=self` 本地绘制（默认）或 `ai`（显式文生图）、图注以「专题图：」开头）。**默认不调用 AI 文生图（不耗积分）**：`topic` 一条命令直出——draw.io 纸感总览图优先，失败自动降级内置 Pillow；复杂结构图用 archify（`diagram`），原文图优先 `book`/`web`/`code`。只有显式加 `--provider ai`（或走 `spec`→`attach`）才用 AI 绘图。**其余配图按需**，不强制每张卡都有图。缺专题图 `check_cards.py` 报硬问题 `topic_illustration_required`；普通配图按 `--profile` 给比例建议告警。

## 一、什么时候配图，什么时候不配

- **专题总结图（每次必做）**：每次生成一个专题都生成 1 张，汇总整套笔记的专题名、板块、核心概念，挂在本专题的一条已有笔记上，作为整套笔记的总览图。不新建「总览卡」，不改题型/字段结构/GUID/模板/样式。
- **值得配图的单卡**：概念结构、流程、层级、时序、架构、对比、空间关系、工程结构/页面截图、原文有解释力的图、容易混淆的机制差异。
- **不必配图**：一句话定义、单一数值/命令/版本、文字已经足够清楚的简单事实、纯列表记忆卡。
- **不要凑图**：不要为了比例、装饰或“看起来丰富”给所有卡加图；同一张图最多挂 3 张卡且问法不同，超过会被 `check_cards.py` 报 `image_overused`。
- **一图一信息点**：图要能帮助回忆这张卡在问的概念、结构或关系；不要头像、二维码、banner、无信息量的插画。
- **正面不剧透**：问答/判断/选择/代码卡的图渲染在正面，画面与图注只能表现主题和概念关系，不得写出背面答案、结论或判据要点。填空卡的图显示在答案面（Extra），可适度强化答案。`topic`/`render --provider drawio` 会自动过滤与 `back`/`extra`/完形答案撞车的文字，残留冲突报 `illustration_spoiler_risk`。
- **图注写看什么**：
  - 专题总结图（本地自绘）：`专题图：<专题名>（自绘）——一图看懂本专题的板块与核心概念`
  - 专题总结图（AI 文生图）：`专题图：<专题名>——一图看懂本专题的板块与核心概念`
  - 普通自绘/结构图：`自绘：主题图「…」，先看中心概念与分支关系`（或自定义以「自绘：」开头的图注）
  - 普通 AI 主题图：`主题图：<主题>——先看中心概念与分支关系`
- **不冒充来源**：原文图用 `book` / `web` / `code`；自绘结构图与本地主题图用 `self`、图注以「自绘：」开头（专题总览图为「专题图：…（自绘）…」）；AI 主题配图用 `ai`、图注以「主题图：」开头。AI 图只做主题概念示意，不伪造原书插图、真实截图、真人肖像或品牌 logo。

## 二、专题总结图（默认本地非 AI，一条命令直出）

### 何时生成

- 主流程（`delivery.py` 累计交付）在**全部 `plan/atoms/part-*.json` 写完后、`delivery.py prepare` 之前**生成并写回 atoms（首次 prepare 成功前 `gen/cards.json` 尚未发布到目标目录）。只有旧式独立 `plan_cards.py merge` 已产出 `gen/cards.json` 的直出流程才走 `--cards` 路线。
- 每次新专题必须有；累计交付时历史账本里已有专题总结图（`image_scope=topic` + `image_origin` 为 `self` 或 `ai`）可沿用，本批只新增其它卡不会重报缺专题图；若本批新增了核心板块、想更新总览图，可重跑 `topic --force`（或换一张无图载体卡）。
- 旧专题兼容：`check_cards.py` / `delivery.py` 可加 `--allow-no-topic-image`（`--allow-no-self-image` 为同义别名）临时放行，但新专题不要依赖。

### 挂在哪条笔记

- 不新建总览卡；默认选**第一条尚无配图的笔记**作载体（`anchor.selection=first_without_image`）。
- 可用 `--point-id <id>` 或 `--kid <kid>` 指定载体卡；若指定的卡已有配图，会提示将替换其配图（`replaces_image`）。
- 若全部笔记都已有图，默认选第一条并提示会替换该卡配图（`anchor.selection=replace_first`）。
- 该卡已有专题总结图（`self` 或 `ai`）且文件存在时，再次 `topic` 默认保留（`status=keep`）；要重画加 `--force`。

### 默认命令（非 AI，0 积分）

```bash
# 主流程（prepare 前写回 atoms）：一条命令出图 + 写回
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json

# 旧式独立 merge 已有 gen/cards.json 时：
# python3 scripts/card_illustration.py topic --cards "$OUT/gen/cards.json"
```

- 行为：聚合专题名/卡片数/题型分布/分类与概念（不读 `back`/`extra`/`summary` 答案面）→ 生成 `$OUT/figs/illustrations/topic-<专题>-<指纹>.drawio` 并用 draw.io CLI 导出同名 PNG（默认 1200 宽、纸感 `#FBF8F1` 底）→ 写回载体卡 `image` / `image_caption`（「专题图：…（自绘）——…」）/ `image_origin=self` / `image_scope=topic` + 备份 `before-illustration.json` + `manifest.json`。
- `--provider auto`（默认）：draw.io 可用就用，失败/未安装自动降级内置 Pillow 主题图；`--provider drawio` 严格要求 draw.io（失败 stderr JSON + 退出 1）；`--provider pillow` 直接 Pillow；`--provider ai` 走下方旧文生图三步。
- 输出 JSON 关键字段：`status`（`rendered` 完成 / `keep` 保留）、`provider`（`drawio`/`pillow`）、`fallback`（降级原因）、`out`、`image_ref`、`origin`、`scope`、`caption`、`source`（`.drawio` 路径）、`width`/`height`、`spec`、`manifest`。
- `--outline outline.json` 可手工指定板块覆盖自动聚合：`{"title":"…","sections":[{"label":"…","items":["短词1","短词2"]}]}`（3–6 个板块，每块 1–2 个 ≤10 字关键词）。图内文字撞上 `back`/`extra`/完形答案片段会被拒绝（stderr `illustration_spoiler_risk`），改概念/分类词或用 `--outline` 重跑。
- 后端自检：`python3 scripts/diagram_render.py doctor` 查看 drawio / graphviz / archify / node / chrome / pillow 是否可用。

### AI 文生图路线（仅显式 `--provider ai`，消耗积分）

```bash
# 1) 生成任务（topic-spec.json + topic-prompt.md），output 的 status=need 才需要出图
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json --provider ai
# 2) 用 AI 绘图工具按 topic-prompt.md（或 spec items[0].prompt）出图，保存到 items[0].out
# 3) 写回（识别 scope=topic → image_origin=ai、image_scope=topic，图注归一为「专题图：」开头）
python3 scripts/card_illustration.py attach --spec "$OUT/figs/illustrations/topic-spec.json"
```

- 默认尺寸 1200×900（4:3，PNG/JPG）；`attach` 超过 1440px 宽自动等比缩小。
- `attach` 对 `scope=topic` 按 item 的 `origin` 写回（`ai` 或 `self`），不再强制改标为 `ai`；自绘专题图缺「自绘」字样会自动补「（自绘）」。
- prompt 风格沿用 paper 纸张风：浅米色底、深蓝灰主线条、棕金点缀；中心放大专题名 + 四周放射板块节点。

## 三、单卡按需配图（0 积分优先）

1. **原文图优先**：`part-XX.md` 的「本批可用配图」、书中裁图、网页原文媒体、工程截图，能解释主题就挂上（`book` / `web` / `code`），直接在 atoms 写 `image` / `image_caption` / `image_origin`。
2. **结构类图用 archify（`diagram`）**：流程、时序、层级、架构、生命周期，以及 erd/class/dataflow/timeline。

```bash
python3 scripts/card_illustration.py diagram --atoms "$OUT"/plan/atoms/part-*.json \
  --point-id <point_id> --type workflow --spec wf.json [--provider auto]
```

- 必须用 `--point-id` 或 `--kid` 命中**恰好一张卡**；写回 `image` / `image_caption`（默认「自绘：…」，可用 spec 的 `caption` 指定）/ `image_origin=self`（不写 `image_scope`，是单卡图不是专题总览图）+ 备份 + `manifest.json`；已有配图默认 `keep`，`--force` 重画。
- 紧凑 spec 只需给内容，渲染器补 `schema_version` / `meta`，输出 PNG 保留 `candidate.json` 与 SVG 在 `$OUT/figs/illustrations/archify/`：
  - `tree`：`{"title":"…","nodes":[{"id":"r","label":"根"},{"id":"a","label":"子","parent":"r","sublabel":"说明"}]}`
  - `workflow`：`{"title":"…","nodes":[{"id":"n1","label":"请求","lane":"l1","col":1,"type":"frontend"},{"id":"n2","label":"查表","lane":"l1","col":2}],"edges":[{"from":"n1","to":"n2","label":"进入"}]}`（可选 `lane_labels`）
  - `sequence`：`{"title":"…","participants":[{"id":"u","label":"用户","type":"frontend"},{"id":"s","label":"服务"}],"messages":[{"from":"u","to":"s","label":"请求"},{"from":"s","to":"u","label":"响应","variant":"dashed"}]}`
  - `architecture`：`{"title":"…","components":[{"id":"web","label":"Web","type":"frontend"},{"id":"db","label":"MySQL","type":"database"}],"connections":[{"from":"web","to":"db","label":"读写"}]}`（type：frontend/backend/database/cloud/security/messagebus/external）
  - `lifecycle`：`{"title":"…","mainPath":["s1","s2"],"states":[{"id":"s1","type":"start","label":"注册"},{"id":"s2","type":"success","label":"完成"}],"transitions":[{"from":"s1","to":"s2","label":"提交"}]}`
  - `erd` / `class` / `dataflow` / `timeline`：直接传 archify candidate JSON（含 `schema_version` 与 `diagram_type`）。
- 依赖：本机需 archify（含 `export-svg` 的版本）、node、无头 Chrome。`--provider auto` 在缺失时降级 Pillow 单卡主题图并回报 `fallback`；默认 `--provider archify` 缺环境则 stderr JSON + 退出 1。
- 更底层可用 `python3 scripts/diagram_render.py archify --type workflow --spec wf.json --out path.png` 只出图不写卡；`diagram_render.py topic --spec overview.json --out path.png` 只出专题总览图。
3. **纸感单卡主题图（draw.io / Pillow）**：

```bash
python3 scripts/card_illustration.py render --atoms "$OUT/plan/atoms/part-01.json" \
  --point-id <point_id> --provider drawio   # auto=drawio 优先失败降级 pillow；默认 pillow
```

- 写回 `image_origin=self`（无 `image_scope`）、图注「自绘：主题图「…」…」，保留 `.drawio` 源文件；不覆盖已有配图（除非 `--force`）。
4. **其它自绘工具**：`concept_diagram.py`、`tree_diagram.py`、`code_diagram.py` 仍可用于小型结构图（`self` / `code`）。
5. **AI 文生图（按需，消耗积分）**：只有本地绘图不满足（需要写实插画/复杂视觉隐喻）时才用旧路线：

```bash
python3 scripts/card_illustration.py spec --cards "$OUT/gen/cards.json" --point-id <id>
# 按 items[].prompt 文生图保存到 items[].out 后：
python3 scripts/card_illustration.py attach --cards "$OUT/gen/cards.json" --spec "$OUT/figs/illustrations/spec.json"
```

- `spec` 只从主题信息取词，**不读 `back`/`extra`**；`attach --require-all` 只在专题明确要求每卡有图时使用。
- `spec` / `render` / `diagram` / `attach` 都支持 `--point-id` 与 `--kid`；不传则 `spec`/`render` 处理全部卡片（`diagram` 必须恰好 1 张）。
- 每张卡按内容指纹命名：`<point_id 或 kid>-<标题slug>-<指纹8位>.png`；已有配图且文件存在默认保留，`--force` 重画。

## 四、写回字段与校验

```json
{"image": "figs/illustrations/topic-持续学习与独立判断-1a2b3c4d.png",
 "image_caption": "专题图：持续学习与独立判断（自绘）——一图看懂本专题的板块与核心概念",
 "image_origin": "self",
 "image_scope": "topic"}
```

- `image`：相对 `OUT/gen` / `OUT`（cards）或相对 `OUT`（标准 atoms）的路径；`check_cards.py`、`build_apkg.py`、`build_preview.py` 都会收集进包。
- `image_origin`：`book` / `self` / `code` / `web` / `ai`；普通（`card`/未写 `image_scope`）`self` 图注须以「自绘：」开头，普通 `ai` 主题图图注以「主题图：」开头。
- `image_scope`（可选字符串）：`topic`＝专题总结图；`card` 或不写＝普通配图；其他值告警 `image_scope_invalid`。`plan_cards.py` 会透传、`delivery.py` 在合并/冻结/恢复历史配图时保留。
- 字段内嵌 `<img>` 或 Markdown 图片也视为有图，但优先用结构化 `image` 字段（便于出包、预览与体检）。
- `check_cards.py` 默认：
  - **必做专题总结图**：至少 1 条笔记同时满足「有图且文件存在 + `image_scope=topic` + `image_origin` 为 `self` 或 `ai` + 图注以「专题图：」开头」；否则报硬问题 `topic_illustration_required`。旧专题兼容可加 `--allow-no-topic-image`（`--allow-no-self-image` 为同义别名）。仅单卡自绘图（无 `image_scope=topic`）或普通 `ai` 主题图不算满足。
  - **其余按需**：不强制每张卡有图（`image.required=false`），给出图就校验路径、来源、图注与一图多用；按 `--profile` 给建议比例告警：tech 15–45%、book 20–50%、article 20–45%。
  - **告警（不阻断）**：`image_scope_invalid`（取值非法）；`topic_image_origin_mismatch`（`scope=topic` 但 origin 不是 `self`/`ai`，或 `origin=ai` 却标「自绘」）；`topic_image_caption_mismatch`（专题图图注未以「专题图：」开头，或 `self` 专题图缺「自绘」字样）；`image_origin_mismatch`（普通 AI 主题图图注未以「主题图：」开头 / 普通自绘图未以「自绘：」开头）。
  - 显式传 `--require-all-images` 才恢复逐卡必配（缺图报 `image_required`）；`--allow-missing-image` 仅为旧命令兼容保留，无额外作用。
  - 显式传 `--min-image-ratio` / `--max-image-ratio` 可覆盖默认比例。
  - 输出统计 `image.topic`（专题图条数，`self`+`ai` 合计）、`image.topic_required`、`image.self`（自绘图条数，含单卡与专题）。
- `delivery.py` 累计交付：历史账本已有 `self` 或 `ai` 的 `topic` 图会自动带 `--allow-no-topic-image` 沿用，不重报缺图。

## 五、常见问题

| 现象 | 处理 |
|---|---|
| `topic_illustration_required` | 跑一条 `card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json`（默认本地非 AI 直出并写回，0 积分）；旧式独立 merge 用 `--cards "$OUT/gen/cards.json"`；旧专题兼容加 `--allow-no-topic-image` |
| 只有单卡自绘图 / 普通 AI 主题图仍报缺专题图 | 专题必做项只认 `image_scope=topic` + `origin` 为 `self`/`ai` + 图注「专题图：」开头；单卡图不算，按上一条跑 `topic` |
| `topic` 返回 `status=keep` 但想重画 | 该载体卡已有专题图：`--force` 重画，或换 `--point-id <另一张无图卡>`（默认会选第一条无图卡） |
| `illustration_spoiler_risk` | 总览图板块/标题撞上背面答案片段：改概念或分类词；或用 `--outline outline.json` 手工指定板块关键词 |
| `drawio_unavailable` / `--provider drawio` 退出 1 | 本机没装 draw.io CLI 或导出失败：去掉 `--provider` 用默认 `auto`（自动降级 Pillow），或安装 draw.io 后 `diagram_render.py doctor` 复查 |
| `diagram` 报缺 archify / node / Chrome | 安装含 `export-svg` 的 archify 及 node、Chrome；或加 `--provider auto` 降级 Pillow 主题图；`diagram_render.py doctor` 可查当前可用后端 |
| `diagram` 报“需指定恰好一张卡” | `diagram` 只画单卡：补 `--point-id <id>` 或 `--kid <kid>`（多个命中时逐个跑） |
| 需要给部分卡补图 | 结构图 `diagram --point-id`；纸感主题图 `render --point-id --provider drawio`；AI 才用 `spec --point-id` |
| `image_required` | 只有显式开启 `--require-all-images` 才会报；若确需每卡有图，补齐缺图，否则去掉该参数 |
| `attach` 退出码 1 | 看输出 JSON 的 `missing` / `invalid` / `unspecified`；只有加了 `--require-all` 时缺图才会失败（专题总结图 spec 只有 1 条任务，不要加 `--require-all`） |
| 没有 Pillow | `render`/`topic` 的 Pillow 兜底不可用：`topic` 装 draw.io 走 `--provider drawio`（archify 只出单卡图）；或显式 `topic --provider ai` / `spec` → 文生图 → `attach` |
| `topic_image_origin_mismatch` / `topic_image_caption_mismatch` | 专题图须 `image_origin` 为 `self` 或 `ai`、图注以「专题图：」开头（`self` 还要含「自绘」；`ai` 不能含「自绘」）；重跑 `topic --force` 或按规则手工修正 |
| `image_missing`（路径找不到） | 检查 `image` 相对 `OUT/gen` / `OUT` 的路径与扩展名；重跑 `topic`/`render`/`attach` 写回 |
| 图片超宽包变大 | `topic`/`diagram`/`attach` 默认把 >1440px 的宽图等比缩小；原图本身很宽时先拆图 |