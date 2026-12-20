# 按需主题配图

默认口径：**按需配图，不是每张 Anki 笔记都必须配图；但每次调用技能生成一个 Anki 专题时，至少要生成 1 条带自绘配图的笔记**（`image_origin=self`，图注以「自绘：」开头）。`check_cards.py` 默认按需校验：缺自绘配图报硬问题 `self_illustration_required`，但不强制每张卡都有图。

## 一、什么时候配图，什么时候不配

- **值得配图**：概念结构、流程、层级、对比、空间关系、工程结构/页面截图、原文有解释力的图、容易混淆的机制差异。
- **不必配图**：一句话定义、单一数值/命令/版本、文字已经足够清楚的简单事实、纯列表记忆卡。
- **不要凑图**：不要为了比例、装饰或“看起来丰富”给所有卡加图；同一张图最多挂 3 张卡且问法不同，超过会被 `check_cards.py` 报 `image_overused`。
- **一图一信息点**：图要能帮助回忆这张卡在问的概念、结构或关系；不要头像、二维码、banner、无信息量的插画。
- **正面不剧透**：问答/判断/选择/代码卡的图渲染在正面，画面与图注只能表现主题和概念关系，不得写出背面答案、结论或判据要点。填空卡的图显示在答案面（Extra），可适度强化答案。
- **图注写看什么**：例如「主题图：RAG 四段——先看中心概念与分支关系」，不要只写「图片」「示意图」。
- **不冒充来源**：原文图用 `book` / `web` / `code`；自绘结构图与离线主题图用 `self`、图注以「自绘：」开头；文生图主题配图用 `ai`、图注以「主题图：」开头。AI 图只做主题概念示意，不伪造原书插图、真实截图、真人肖像或品牌 logo。

## 二、选图顺序

1. **原文图优先**：`part-XX.md` 的「本批可用配图」、书中裁图、网页原文媒体、工程结构图，能解释主题就挂上（`book` / `web` / `code`）。
2. **自绘结构图**：原文没有、但机制/层级/对比/论证链看图更清楚时，用 `concept_diagram.py`（`self`）或 `tree_diagram.py` / `code_diagram.py`（`code`）。
3. **按需主题图补齐**：其余真正需要图解的卡，用 `card_illustration.py` 按主题生成；不要给不需要图的卡补图。

## 三、路线 A：文生图主题配图（按需）

脚本本身不调用在线模型，只产出所选卡的 prompt 与输出路径；由 Agent 用绘图工具逐张生成到 `items[].out`，再写回。

```bash
# 1) 产出任务清单（spec.json + prompts.md）；可用 --point-id / --kid 只选需要图解的卡
python3 scripts/card_illustration.py spec --cards "$OUT/gen/cards.json" \
  --point-id <point_id> [more_point_ids...]

# 2) 只挑选真正需要图的 items，按 items[].prompt 生成图片并保存到 items[].out

# 3) 写回 image / image_caption / image_origin=ai
#    默认只写回已生成的图，不要求全量覆盖
python3 scripts/card_illustration.py attach --cards "$OUT/gen/cards.json" \
  --spec "$OUT/figs/illustrations/spec.json"
```

- `spec` / `render` / `attach` 都支持 `--point-id`（按 `point_id` 选中）与 `--kid`（按卡片编号选中）；不传则处理全部卡片。
- `spec` 只从主题信息取词：题型、分类、概念、正面问题/题干、关联、标签、考点；**不读取 `back` / `extra` 作为画面内容**。
- `attach` 校验图片魔数与 Pillow 解码，超过 1440px 宽自动等比缩小；写 `manifest.json`，并在改写前备份 `<目标>.before-illustration.json`。
- 每张卡按内容指纹命名：`<point_id 或 kid>-<标题slug>-<指纹8位>.png`。
- 已有配图且文件存在默认保留；需要重画时 `spec --force`（或 `render --force`）。
- `attach --require-all` 只在**专题明确要求每张卡都有图**时使用；遇到缺图/坏图/未覆盖卡退出码 1。默认按需模式下不要加。

## 四、路线 B：离线自绘兜底（每个专题至少 1 条）

没有绘图工具，或需要一个确定性的自绘配图时，用内置 Pillow 离线画 1200×900 的 paper 风格主题概念图（中心主题 + 2–4 个分支卡片）。**每个专题至少选 1 张适合图解的卡做自绘，用小范围选择只画这一张，不要批量给所有卡都画。**

```bash
# 选一张适合图解的卡，只给它生成自绘配图
python3 scripts/card_illustration.py render --cards "$OUT/gen/cards.json" \
  --point-id <point_id>

# 或 atoms 阶段（标准布局自动推断根目录与相对路径）
python3 scripts/card_illustration.py render --atoms "$OUT/plan/atoms/part-01.json" \
  --point-id <point_id>
```

写回 `image_origin=self`、图注以「自绘：」开头；`render` 不覆盖已存在且可解析的配图（除非 `--force`）。也可以用 `concept_diagram.py` 画出结构图并挂卡，同样计入自绘配图。**推荐至少有一条自绘配图，避免整批全是 AI 图。**

## 五、写回字段与校验

```json
{"image": "figs/illustrations/recall-检索练习-be396db6.png",
 "image_caption": "主题图：检索练习——先看中心概念与分支关系",
 "image_origin": "ai"}
```

- `image`：相对 `OUT/gen` / `OUT`（cards）或相对 `OUT`（标准 atoms）的路径；`check_cards.py`、`build_apkg.py`、`build_preview.py` 都会收集进包。
- `image_origin`：`book` / `self` / `code` / `web` / `ai`；`self` 图注须以「自绘：」开头，`ai` 图注以「主题图：」开头。
- 字段内嵌 `<img>` 或 Markdown 图片也视为有图，但优先用结构化 `image` 字段（便于出包、预览与体检）。
- `check_cards.py` 默认：
  - 不强制每张卡有图（`image.required=false`），给出图就校验路径、来源、图注与一图多用；按 `--profile` 给建议比例告警：tech 15–45%、book 20–50%、article 20–45%。
  - **要求至少 1 条自绘配图**：没有任何 `image_origin=self` 的卡时，报硬问题 `self_illustration_required`；旧专题兼容可加 `--allow-no-self-image`。
  - 显式传 `--require-all-images` 才恢复逐卡必配（缺图报 `image_required`）；`--allow-missing-image` 仅为旧命令兼容保留，无额外作用。
  - 显式传 `--min-image-ratio` / `--max-image-ratio` 可覆盖默认比例。

## 六、常见问题

| 现象 | 处理 |
|---|---|
| `self_illustration_required` | 选 1 张适合图解的卡跑 `card_illustration.py render --point-id <id>`，或加一条 `concept_diagram.py` 自绘结构图；旧专题兼容加 `--allow-no-self-image` |
| 需要给部分卡补图 | `card_illustration.py spec --point-id <id>` 只生成选中任务；`render --point-id <id>` 只画选中的卡 |
| `image_required` | 只有显式开启 `--require-all-images` 才会报；若确需每卡有图，补齐缺图，否则去掉该参数 |
| `attach` 退出码 1 | 看输出 JSON 的 `missing` / `invalid` / `unspecified`；只有加了 `--require-all` 时缺图才会失败 |
| 没有 Pillow | `render` 会明确报错；改用 `spec` → 外部文生图 → `attach`，或用 `concept_diagram.py` 自绘 |
| `image_missing`（路径找不到） | 检查 `image` 相对 `OUT/gen` / `OUT` 的路径与扩展名；重跑 `attach` 写回 |
| 图片超宽包变大 | `attach` 默认把 >1440px 的宽图等比缩小；原图本身很宽时先拆图 |