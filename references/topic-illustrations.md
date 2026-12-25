# AI 专题总结图（必做）与按需主题配图

默认口径：**每次生成 Anki 笔记，至少 1 条笔记要带一张由 AI 绘制的「专题总结图」**（`image_origin=ai`、`image_scope=topic`、图注以「专题图：」开头），让学习者一眼看懂整个专题是什么；**其余配图按需**，不强制每张卡都有图。`check_cards.py` 默认校验专题总结图，缺失报硬问题 `topic_illustration_required`；普通配图则按 `--profile` 给比例建议告警。

## 一、什么时候配图，什么时候不配

- **专题总结图（每次必做）**：每次生成一个专题都生成 1 张，汇总整套笔记的专题名、板块、核心概念，挂在本专题的一条已有笔记上，作为整套笔记的总览图。不新建「总览卡」，不改题型/字段结构/GUID/模板/样式。
- **值得配图的单卡**：概念结构、流程、层级、对比、空间关系、工程结构/页面截图、原文有解释力的图、容易混淆的机制差异。
- **不必配图**：一句话定义、单一数值/命令/版本、文字已经足够清楚的简单事实、纯列表记忆卡。
- **不要凑图**：不要为了比例、装饰或“看起来丰富”给所有卡加图；同一张图最多挂 3 张卡且问法不同，超过会被 `check_cards.py` 报 `image_overused`。
- **一图一信息点**：图要能帮助回忆这张卡在问的概念、结构或关系；不要头像、二维码、banner、无信息量的插画。
- **正面不剧透**：问答/判断/选择/代码卡的图渲染在正面，画面与图注只能表现主题和概念关系，不得写出背面答案、结论或判据要点。填空卡的图显示在答案面（Extra），可适度强化答案。
- **图注写看什么**：专题总结图用「专题图：<专题名>——一图看懂本专题的板块与核心概念」；普通 AI 主题图用「主题图：<主题>——先看中心概念与分支关系」；自绘图用「自绘：主题图「…」，先看中心概念与分支关系」。不要只写「图片」「示意图」。
- **不冒充来源**：原文图用 `book` / `web` / `code`；自绘结构图与离线主题图用 `self`、图注以「自绘：」开头；文生图主题配图用 `ai`、图注以「主题图：」开头；AI 专题总结图用 `ai` + `image_scope=topic`、图注以「专题图：」开头。AI 图只做主题概念示意，不伪造原书插图、真实截图、真人肖像或品牌 logo。

## 二、AI 专题总结图（每次必做）

### 何时生成

- 主流程（`delivery.py` 累计交付）在**全部 `plan/atoms/part-*.json` 写完后、`delivery.py prepare` 之前**生成专题总结图并写回 atoms（首次 prepare 成功前 `gen/cards.json` 尚未发布到目标目录）。只有旧式独立 `plan_cards.py merge` 已产出 `gen/cards.json` 的直出流程才走 `--cards` 路线。
- 每次新专题必须有；累计交付时历史账本里已有 AI 专题总结图（`image_scope=topic` + `image_origin=ai`）可沿用，本批只新增其它卡不会重报缺专题图；若本批新增了核心板块、想让总览图更新，可重跑 `topic --force`。
- 旧专题兼容：`check_cards.py` / `delivery.py` 可加 `--allow-no-topic-image`（`--allow-no-self-image` 为同义别名）临时放行，但新专题不要依赖。

### 挂在哪条笔记

- 不新建总览卡；默认选**第一条尚无配图的笔记**作载体（`anchor.selection=first_without_image`）。
- 可用 `--point-id <id>` 或 `--kid <kid>` 指定载体卡；若指定的卡已有配图，会提示将替换其配图（`replaces_image`）。
- 若全部笔记都已有图，默认选第一条并提示会替换该卡配图（`anchor.selection=replace_first`）。
- 该卡已有 AI 专题总结图且文件存在时，再次 `topic` 默认保留（`status=keep`）；要重画加 `--force`。

### 三条命令

脚本本身不联网、不调用绘图模型，只出任务；由 Agent 用 AI 绘图工具（文生图）出图，再用 `attach` 写回。

```bash
# 主流程（prepare 前写回 atoms）：1) 生成任务
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json
# 2) 用 AI 绘图工具按 topic-prompt.md（或 topic-spec.json 的 items[0].prompt）出图，保存到 items[0].out
# 3) 写回 image / image_caption / image_origin=ai / image_scope=topic（按 spec.target 自动定位 atoms）
python3 scripts/card_illustration.py attach --spec "$OUT/figs/illustrations/topic-spec.json"

# 旧式独立 merge 已有 gen/cards.json 时（topic 与 attach 都显式带 --cards）：
# python3 scripts/card_illustration.py topic --cards "$OUT/gen/cards.json"
# python3 scripts/card_illustration.py attach --cards "$OUT/gen/cards.json" --spec "$OUT/figs/illustrations/topic-spec.json"
```

- 专题名默认取 `cards.json` 的 `deck` 或 `plan/part-*.json` 的 `topic`；也可 `--topic "..."` 显式指定。
- 默认尺寸 1200×900（4:3，PNG/JPG）；`attach` 超过 1440px 宽自动等比缩小，并备份 `<目标>.before-illustration.json`、写 `manifest.json`。
- `attach` 识别 `scope=topic` 的 item：强制写 `image_origin=ai`、`image_scope=topic`，图注归一为「专题图：」开头（即使误传 `--origin self` 也不会把专题图标成自绘）。

### prompt 取材与不剧透

- 只汇总专题级主题信息：专题名、卡片数、题型分布、分类/子牌组（作为核心板块 3–6 个）、`concept` 关键词、各卡标题短句（填空题保留 `【…】` 挖空，不填答案）。
- **不读取 `back` / `extra` / `summary` 等答案面字段**，并明确要求画面「不写任何一道题的具体答案、结论或判据」，避免挂在卡正面时剧透。
- 画面风格沿用 paper 纸张风：浅米色底（`#FBF8F1`）、深蓝灰主线条（`#1B2A41`）、棕金点缀（`#B9A88C`）；中心放大专题名 + 四周放射板块节点（知识地图/教材章节总览），主标题必须准确写专题名，其余只允许极少中文短标签。

## 三、选图顺序（其余按需配图）

1. **原文图优先**：`part-XX.md` 的「本批可用配图」、书中裁图、网页原文媒体、工程结构图，能解释主题就挂上（`book` / `web` / `code`）。
2. **自绘结构图**：原文没有、但机制/层级/对比/论证链看图更清楚时，用 `concept_diagram.py`（`self`）或 `tree_diagram.py` / `code_diagram.py`（`code`）。
3. **按需主题图补齐**：其余真正需要图解的卡，用 `card_illustration.py spec` 按主题生成；不要给不需要图的卡补图。

## 四、路线 A：文生图单卡主题配图（按需）

```bash
# 1) 产出任务清单（spec.json + prompts.md）；可用 --point-id / --kid 只选需要图解的卡
python3 scripts/card_illustration.py spec --cards "$OUT/gen/cards.json" \
  --point-id <point_id> [more_point_ids...]

# 2) 只挑选真正需要图的 items，按 items[].prompt 生成图片并保存到 items[].out

# 3) 写回 image / image_caption / image_origin=ai / image_scope=card
#    默认只写回已生成的图，不要求全量覆盖
python3 scripts/card_illustration.py attach --cards "$OUT/gen/cards.json" \
  --spec "$OUT/figs/illustrations/spec.json"
```

- `spec` / `render` / `attach` 都支持 `--point-id`（按 `point_id` 选中）与 `--kid`（按卡片编号选中）；不传则处理全部卡片。
- `spec` 只从主题信息取词：题型、分类、概念、正面问题/题干、关联、标签、考点；**不读取 `back` / `extra` 作为画面内容**。
- 每张卡按内容指纹命名：`<point_id 或 kid>-<标题slug>-<指纹8位>.png`。
- 已有配图且文件存在默认保留；需要重画时 `spec --force`（或 `render --force`）。
- `attach --require-all` 只在**专题明确要求每张卡都有图**时使用；遇到缺图/坏图/未覆盖卡退出码 1。默认按需模式下不要加。

## 五、路线 B：离线自绘（可选，仅单卡按需兜底）

没有绘图工具，或需要一个确定性的单卡自绘配图时，用内置 Pillow 离线画 1200×900 的 paper 风格主题概念图（中心主题 + 2–4 个分支卡片）。**离线自绘不计入专题必做项**（专题必做只认 AI 专题总结图）；仍可用于某个真正需要图解的卡。

```bash
# 选一张适合图解的卡，只给它生成自绘配图
python3 scripts/card_illustration.py render --cards "$OUT/gen/cards.json" \
  --point-id <point_id>

# 或 atoms 阶段（标准布局自动推断根目录与相对路径）
python3 scripts/card_illustration.py render --atoms "$OUT/plan/atoms/part-01.json" \
  --point-id <point_id>
```

写回 `image_origin=self`、`image_scope=card`、图注以「自绘：」开头；`render` 不覆盖已存在且可解析的配图（除非 `--force`）。也可以用 `concept_diagram.py` 画出结构图并挂卡（`image_origin=self`）。

## 六、写回字段与校验

```json
{"image": "figs/illustrations/topic-持续学习与独立判断-1a2b3c4d.png",
 "image_caption": "专题图：持续学习与独立判断——一图看懂本专题的板块与核心概念",
 "image_origin": "ai",
 "image_scope": "topic"}
```

- `image`：相对 `OUT/gen` / `OUT`（cards）或相对 `OUT`（标准 atoms）的路径；`check_cards.py`、`build_apkg.py`、`build_preview.py` 都会收集进包。
- `image_origin`：`book` / `self` / `code` / `web` / `ai`；`self` 图注须以「自绘：」开头，普通 `ai` 主题图图注以「主题图：」开头。
- `image_scope`（可选字符串）：`topic`＝AI 专题总结图；`card` 或不写＝普通配图；其他值告警 `image_scope_invalid`。`plan_cards.py` 会透传、`delivery.py` 在合并/冻结/恢复历史配图时保留。
- 字段内嵌 `<img>` 或 Markdown 图片也视为有图，但优先用结构化 `image` 字段（便于出包、预览与体检）。
- `check_cards.py` 默认：
  - **必做 AI 专题总结图**：至少 1 条笔记同时满足「有图且文件存在 + `image_origin=ai` + `image_scope=topic`」；否则报硬问题 `topic_illustration_required`。旧专题兼容可加 `--allow-no-topic-image`（`--allow-no-self-image` 为同义别名）。仅自绘图或普通 `ai` 主题图不算满足。
  - **其余按需**：不强制每张卡有图（`image.required=false`），给出图就校验路径、来源、图注与一图多用；按 `--profile` 给建议比例告警：tech 15–45%、book 20–50%、article 20–45%。
  - **告警（不阻断）**：`image_scope_invalid`（取值非法）；`topic_image_origin_mismatch`（`scope=topic` 但 `origin!=ai`）；`topic_image_caption_mismatch`（专题图图注未以「专题图：」开头）；`image_origin_mismatch`（普通 AI 主题图图注未以「主题图：」开头）。
  - 显式传 `--require-all-images` 才恢复逐卡必配（缺图报 `image_required`）；`--allow-missing-image` 仅为旧命令兼容保留，无额外作用。
  - 显式传 `--min-image-ratio` / `--max-image-ratio` 可覆盖默认比例。
  - 输出统计 `image.topic`（专题图条数）、`image.topic_required`、`image.self`（自绘图条数，仅统计）。

## 七、常见问题

| 现象 | 处理 |
|---|---|
| `topic_illustration_required` | 跑 `card_illustration.py topic --cards "$OUT/gen/cards.json"`（或 `--atoms ...`）→ 用 AI 绘图工具按 `figs/illustrations/topic-prompt.md` 生成图保存到 `topic-spec.json` 的 `items[0].out` → `card_illustration.py attach --spec .../topic-spec.json`；旧专题兼容加 `--allow-no-topic-image` |
| 只有自绘图 / 普通 AI 主题图仍报缺专题图 | 专题必做项只认 `image_origin=ai` + `image_scope=topic`；自绘/单卡主题图不计入，按上一条补 AI 专题总结图 |
| 需要给部分卡补图 | `card_illustration.py spec --point-id <id>` 只生成选中任务；`render --point-id <id>` 只画选中的卡（可选兜底） |
| `image_required` | 只有显式开启 `--require-all-images` 才会报；若确需每卡有图，补齐缺图，否则去掉该参数 |
| `attach` 退出码 1 | 看输出 JSON 的 `missing` / `invalid` / `unspecified`；只有加了 `--require-all` 时缺图才会失败（专题总结图 spec 只有 1 条任务，不要加 `--require-all`） |
| 没有 Pillow | `render` 会明确报错；专题总结图走 `topic` → 外部文生图 → `attach`，单卡图走 `spec` → 文生图 → `attach`，或用 `concept_diagram.py` 自绘 |
| `topic_image_origin_mismatch` / `topic_image_caption_mismatch` | 专题图必须是 `image_origin=ai`、图注以「专题图：」开头；重新 `topic` → 出图 → `attach` 写回 |
| `image_missing`（路径找不到） | 检查 `image` 相对 `OUT/gen` / `OUT` 的路径与扩展名；重跑 `attach` 写回 |
| 图片超宽包变大 | `attach` 默认把 >1440px 的宽图等比缩小；原图本身很宽时先拆图 |