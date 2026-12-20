# 逐卡主题配图

从 2026-12-20 起，Anki 制卡的默认口径是：**每张笔记（卡片）至少有一张说明当前主题的配图**。`check_cards.py` 默认逐卡检查，缺图会报硬问题 `image_required`；旧专题暂时兼容时才加 `--allow-missing-image`。

## 一、配图原则

- **说明主题，不是装饰**：图要能帮助回忆这张卡在问的概念、结构或关系；不要头像、二维码、banner、无信息量的插画。
- **正面不剧透**：问答/判断/选择/代码卡的图渲染在正面，画面与图注只能表现主题和概念关系，不得写出背面答案、结论或判据要点。填空卡的图显示在答案面（Extra），可以适度强化答案。
- **一图一信息点**：同一张图最多挂 3 张卡且问法不同；超过会被 `check_cards.py` 报 `image_overused`。
- **图注写看什么**：例如「主题图：RAG 四段——先看中心概念与分支关系」，不要只写「图片」「示意图」。
- **不冒充来源**：原文图用 `book` / `web` / `code`；自绘结构图与离线主题图用 `self`、图注以「自绘：」开头；文生图主题配图用 `ai`、图注以「主题图：」开头。AI 图只做主题概念示意，不伪造原书插图、真实截图、真人肖像或品牌 logo。

## 二、选图顺序

1. **原文图优先**：`part-XX.md` 的「本批可用配图」、书中裁图、网页原文媒体、工程结构图，能解释主题就挂上（`book` / `web` / `code`）。
2. **自绘结构图**：原文没有、但机制/层级/对比/论证链看图更清楚时，用 `concept_diagram.py`（`self`）或 `tree_diagram.py` / `code_diagram.py`（`code`）。
3. **逐卡主题图补齐**：其余卡用 `card_illustration.py` 按主题生成，每张卡都要覆盖。

## 三、路线 A：文生图主题配图（推荐）

脚本本身不调用在线模型，只产出逐卡 prompt 与输出路径；由 Agent 用绘图工具逐张生成到 `items[].out`，再统一写回。

```bash
# 1) 产出逐卡任务清单（spec.json + prompts.md）；已有配图且文件存在默认保留
python3 scripts/card_illustration.py spec --cards "$OUT/gen/cards.json"
#    atoms 阶段也可以先做：python3 scripts/card_illustration.py spec --atoms "$OUT"/plan/atoms/part-*.json

# 2) 按 spec.json 的 items[].prompt 生成图片，保存到 items[].out

# 3) 写回 image / image_caption / image_origin=ai；有缺图/坏图/未覆盖时退出码 1
python3 scripts/card_illustration.py attach --cards "$OUT/gen/cards.json" \
  --spec "$OUT/figs/illustrations/spec.json" --require-all
```

- `spec` 只从主题信息取词：题型、分类、概念、正面问题/题干、关联、标签、考点；**不读取 `back` / `extra` 作为画面内容**。
- `attach` 校验图片魔数与 Pillow 解码，超过 1440px 宽自动等比缩小；写 `manifest.json`，并在改写前备份 `<目标>.before-illustration.json`。
- 每张卡按内容指纹命名：`<point_id 或 kid>-<标题slug>-<指纹8位>.png`。
- 已有配图且文件存在默认保留；需要重画时 `spec --force`（或 `render --force`）。

## 四、路线 B：离线主题图兜底

没有绘图工具时用内置 Pillow 离线画 1200×900 的 paper 风格主题概念图（中心主题 + 2–4 个分支卡片），直接写回 atoms 或 cards。

```bash
python3 scripts/card_illustration.py render --cards "$OUT/gen/cards.json"
# 或 atoms 阶段（标准布局自动推断根目录与相对路径）
python3 scripts/card_illustration.py render --atoms "$OUT/plan/atoms/part-01.json"
```

写回 `image_origin=self`、图注以「自绘：」开头；`render` 不覆盖已存在且可解析的配图（除非 `--force`）。

## 五、写回字段与校验

```json
{"image": "figs/illustrations/recall-检索练习-be396db6.png",
 "image_caption": "主题图：检索练习——先看中心概念与分支关系",
 "image_origin": "ai"}
```

- `image`：相对 `OUT/gen` / `OUT`（cards）或相对 `OUT`（标准 atoms）的路径；`check_cards.py`、`build_apkg.py`、`build_preview.py` 都会收集进包。
- `image_origin`：`book` / `self` / `code` / `web` / `ai`；`self` 图注须以「自绘：」开头，`ai` 图注以「主题图：」开头。
- 字段内嵌 `<img>` 或 Markdown 图片也视为有图，但优先用结构化 `image` 字段（便于出包、预览与体检）。
- `check_cards.py` 默认 `require_image=true`：`image_min=max=1.0`，缺图报 `image_required`，不再因为「配图太多」报 `image_too_many`。旧专题排查可加 `--allow-missing-image`（此时按 `--profile` 的 15–50% 比例告警）；`delivery.py prepare/publish` 也支持透传 `--allow-missing-image`。
- 显式传 `--min-image-ratio` / `--max-image-ratio` 可覆盖默认比例。

## 六、常见问题

| 现象 | 处理 |
|---|---|
| `image_required` | 每张卡都要有图：先跑 `spec` → 生成 → `attach --require-all`；无绘图工具改跑 `render` |
| `attach` 退出码 1 | 看输出 JSON 的 `missing` / `invalid` / `unspecified`；补齐或重新生成坏图后重跑 |
| 没有 Pillow | `render` 会明确报错；改用 `spec` → 外部文生图 → `attach` |
| `image_missing`（路径找不到） | 检查 `image` 相对 `OUT/gen` / `OUT` 的路径与扩展名；重跑 `attach` 写回 |
| 图片超宽包变大 | `attach` 默认把 >1440px 的宽图等比缩小；原图本身很宽时先拆图 |