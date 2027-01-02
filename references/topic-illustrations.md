# 专题总结图（必做；默认排字合成 poster：本机 Chrome 精确排字，0 积分、约 1 秒；无 Chrome 降级本机离线模型 ai_local → 非 AI 自绘；公网 AI 1 张/专题）

默认口径：**每次生成 Anki 笔记，至少 1 条笔记要带一张「专题总结图」**（`image_scope=topic`，`image_origin` 为 `poster` 排字合成（默认）/ `ai_local` 本机离线模型（无 Chrome 时）/ `self` 本地绘制 / `ai` 显式公网 AI，图注以「专题图：」开头；仅 `self` 图注带「（自绘）」）。**公网 AI 绘图配额：每专题最多 1 张，且只允许用于专题总结图**（`config.json` 的 `illustration.ai_policy=topic-only`、`ai_max_per_topic=1`）。默认 `topic` 不传 `--provider`（`auto`）时：**本机有 Chrome/Chromium → 排字合成 `poster`**（HTML/CSS/SVG 排字 + 无头 Chrome 2x 截图，**与 AI 路线共用 `resolve_style`：按专题主题动态匹配风格包的 `poster` 皮肤与版式**——`gov`/`tech`/`humanities`/`safety`/`minimal`/`cankao`/`paper`，无匹配自动设计专属风格，文字逐字准确、0 积分、约 1 秒）；**本机没 Chrome** 才降级本机离线模型（可用则 `ai_local`），再不可用降级 draw.io/Pillow（`self`）；**显式 `--provider poster`** 严格要求 Chrome（不可用退出 1）；**显式 `--provider drawio` / `pillow`** 强制本地非 AI，即使本机可用也不探测、不调用模型；**显式 `--provider ai`** 走纯模型 AI 路线（`--ai-backend auto` 本机优先、不可用退回公网三步；`--ai-backend online` 或单独 `--ai-backend online` 直接公网三步，`image_origin=ai`）；单卡公网 AI 一律禁止（`spec` 已停用、`attach --origin ai` 写回单卡会被拒绝），**本机离线模型可用时单卡可用 `render --provider ai-local`**（`image_origin=ai_local`、图注「AI图：」开头、0 公网积分、已限字）。缺专题图 `check_cards.py` 报硬问题 `topic_illustration_required`；非专题公网 AI 图报 `ai_image_non_topic`、超配额报 `ai_image_over_budget`、`ai_policy=off` 同时禁 `ai`/`ai_local`（`ai_image_disabled`）；普通配图按 `--profile` 给比例建议告警。

## 一、什么时候配图，什么时候不配

- **专题总结图（每次必做）**：每次生成一个专题都生成 1 张，汇总整套笔记的专题名、板块、核心概念，挂在本专题的一条已有笔记上，作为整套笔记的总览图。默认排字合成（`poster`）由 HTML/CSS/SVG 精确排版、文字不会乱码；不新建「总览卡」，不改题型/字段结构/GUID/模板/样式。
- **值得配图的单卡**：概念结构、流程、层级、时序、架构、对比、空间关系、工程结构/页面截图、原文有解释力的图、容易混淆的机制差异。单卡配图可用原文图、本地绘制（archify/draw.io/Pillow，0 积分，文字精确）或本机离线模型（`render --provider ai-local`，0 公网积分，可用时才允许；提示词已限字防小字乱码）；**公网 AI 不得用于单卡**。
- **不必配图**：一句话定义、单一数值/命令/版本、文字已经足够清楚的简单事实、纯列表记忆卡。
- **不要凑图**：不要为了比例、装饰或“看起来丰富”给所有卡加图；同一张图最多挂 3 张卡且问法不同，超过会被 `check_cards.py` 报 `image_overused`。
- **一图一信息点**：图要能帮助回忆这张卡在问的概念、结构或关系；不要头像、二维码、banner、无信息量的插画。
- **正面不剧透**：问答/判断/选择/代码卡的图渲染在正面，画面与图注只能表现主题和概念关系，不得写出背面答案、结论或判据要点。填空卡的图显示在答案面（Extra），可适度强化答案。`topic`/`render --provider drawio` 会自动过滤与 `back`/`extra`/完形答案撞车的文字，残留冲突报 `illustration_spoiler_risk`。
- **图注写看什么**：
  - 专题总结图（排字合成 `poster` / 本机离线模型 `ai_local` / 公网 AI `ai`，图注均不带「自绘」）：`专题图：<专题名>——一图看懂本专题的板块与核心概念`
  - 专题总结图（draw.io / Pillow 本地自绘 `self`）：`专题图：<专题名>（自绘）——一图看懂本专题的板块与核心概念`
  - 普通自绘/结构图：`自绘：主题图「…」，先看中心概念与分支关系`（或自定义以「自绘：」开头的图注）
  - 普通单卡本机 AI 图（`render --provider ai-local`）：`AI图：主题图「…」——…`（必须以「AI图：」开头）
  - 普通单卡公网 AI 主题图已停用：不再新建单卡公网 AI 图；旧专题遗留图可用 `--allow-legacy-ai` 兼容校验
- **不冒充来源**：原文图用 `book` / `web` / `code`；自绘结构图与本地主题图用 `self`、图注以「自绘：」开头（专题总览图为「专题图：…（自绘）…」）；排字合成专题图为 `origin=poster`（模板渲染，非 AI 非手绘）、公网 AI 专题图为 `origin=ai`、本机离线模型为 `origin=ai_local`，图注都以「专题图：」开头，单卡本机 AI 图图注以「AI图：」开头。AI 图只做主题概念示意，不伪造原书插图、真实截图、真人肖像或品牌 logo。

## 二、专题总结图（默认排字合成 poster，一条命令直出）

### 何时生成

- 主流程（`delivery.py` 累计交付）在**全部 `plan/atoms/part-*.json` 写完后、`delivery.py prepare` 之前**生成并写回 atoms（首次 prepare 成功前 `gen/cards.json` 尚未发布到目标目录）。只有旧式独立 `plan_cards.py merge` 已产出 `gen/cards.json` 的直出流程才走 `--cards` 路线。
- 每次新专题必须有；累计交付时历史账本里已有专题总结图（`image_scope=topic` + `image_origin` 为 `poster` / `self` / `ai` / `ai_local`）可沿用，本批只新增其它卡不会重报缺专题图。若载体卡仍是旧的非 AI 自绘专题图（`image_origin=self`），默认命令 `topic` 在本机有 Chrome（出 `poster`）或本机模型可用（出 `ai_local`）时会自动升级重画（`upgrade_from=self`，无需 `--force`）；已有 `poster`/`ai`/`ai_local` 想更新总览图，重跑 `topic --force`（或换一张无图载体卡）。
- 旧专题兼容：`check_cards.py` / `delivery.py` 可加 `--allow-no-topic-image`（`--allow-no-self-image` 为同义别名）临时放行，但新专题不要依赖；历史上有多张单卡 AI 图的旧专题续写时加 `--allow-legacy-ai`（把 AI 配额规则降为告警）。

### 挂在哪条笔记

- 不新建总览卡；默认选**第一条尚无配图的笔记**作载体（`anchor.selection=first_without_image`）。
- 可用 `--point-id <id>` 或 `--kid <kid>` 指定载体卡；若指定的卡已有配图，会提示将替换其配图（`replaces_image`）。
- 若全部笔记都已有图，默认选第一条并提示会替换该卡配图（`anchor.selection=replace_first`）。
- 该卡已有专题总结图且文件存在时：`poster`/`ai`/`ai_local` 默认保留（`status=keep`），要重画加 `--force`；若是 `self` 旧自绘图，默认命令 `topic` 在本机可出 `poster`（有 Chrome）或本机模型可用时自动升级重画（`upgrade_from=self`），都不可用才保留 `self`。

### 默认命令（auto：有 Chrome 排字合成 poster；无 Chrome 才降级本机模型 / 非 AI，0 公网积分）

```bash
# 主流程（prepare 前写回 atoms）：一条命令出图 + 写回
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json \
  [--outline "$OUT/plan/topic-outline.json"] [--theme light|dark] [--bg css|ai]

# 旧式独立 merge 已有 gen/cards.json 时：
# python3 scripts/card_illustration.py topic --cards "$OUT/gen/cards.json"

# 想强制指定路线：--provider poster（无 Chrome 退出 1）/ drawio / pillow / ai
# 想临时关闭排字合成（回退旧路线/测试）：ANKI_TOPIC_POSTER_DISABLE=1
```

- 行为（`auto` 默认，按顺序）：
  1. **排字合成 `poster`（本机有 Chrome 就优先）**：聚合专题名/板块/关键词（只读专题名、分类、概念、正面信息，不读答案面）→ **与 AI 路线同一套 `resolve_style(--style auto)` 动态解析风格**：命中风格包（`gov` 政务红金 `gov-paper` / `tech` 科技冷蓝 `tech-grid` / `humanities` 人文纸墨 `humanities-ink` / `safety` 安全警示深色 `safety-hex` / `minimal` 极简黑白 `minimal-mono` / `cankao` 马卡龙 `ga-chengdu` / `paper` 纸感 `paper-classic`，无匹配则自动设计 `custom-*` 并输出 `poster` 契约）→ 皮肤（背景/墨色/色板/装饰/卡片/徽章/胶囊）取自 `poster` 契约，版式按变体 `layout` 或结构信号从 row/grid/steps/layers/columns/checklist/alert/hub 中选（模型如 `safety` 默认深色 + `alert`；`--theme` 可覆盖深浅、`--style` 可显式锁定）→ HTML/CSS/SVG 排字，无头 Chrome 2x 截图后缩到 ≤1440 宽 → 写回载体卡 `image` / `image_caption`（「专题图：…——一图看懂本专题的板块与核心概念」，不带「自绘」）/ `image_origin=poster` / `image_scope=topic`，同时写 `topic-spec.json`（`style`、`style_variant`、`style_source`、`style_reason`、`style_selection`、`poster{template,theme,layout,bg,html,render_s,background}`）与 `manifest.json`（`provider=topic-poster`、`template`、`style`、`style_variant`、`style_source`、`style_reason`、`style_selection`、`layout`、`theme`、`background`、`render_s`、`source=html`）。超长标题/板块自动缩字并检测溢出（只告警不阻断）；实测约 1~2 秒/张，0 积分、不调用模型（`--bg ai` 时只调本机模型出无文字底图，prompt 取命中风格的 `bg_prompt`）。
  2. **本机无 Chrome → 本机模型可用 → `ai_local`**：按原纯模型路线直出（默认 `--style auto` 匹配版式/自动设计，约 3 分钟，`provider=local-ai`）。
  3. **本机模型也不可用 → 非 AI 自绘 `self`**：draw.io 纸感总览图（失败降级 Pillow），图注「专题图：…（自绘）——…」。
- 排字合成选项：
  - `--outline outline.json`：手工指定板块覆盖自动聚合：`{"title":"…","sections":[{"label":"…","items":["短词1","短词2"]}]}`（建议 3–6 个板块，每块 1–2 个短词；单板块会自动展开为多张卡片，>7 个板块截断为 7 张）。图内文字撞上 `back`/`extra`/完形答案片段（≥4 字）会自动过滤，残留会以 `illustration_spoiler_risk` 拒绝。
  - `--style auto|gov|tech|humanities|safety|minimal|cankao|paper|cankao:<版式>`（或 `--style-file <json>`）：与 AI 路线同一套动态风格解析（默认 `auto` 按主题匹配；显式锁定不参与匹配）。
  - `--theme light|dark`：不传跟随命中风格包的深浅（如 `safety` 默认深色、`gov` 默认浅色）；显式传入则覆盖风格包默认（如 `--style gov --theme dark`）。
  - `--bg css|ai`：默认 `css`（纯 CSS/SVG 矢量背景，1 秒内出图）；`--bg ai` 先调本机离线模型只画一张**无文字底图**（prompt 明确不要任何文字/字母/数字/水印，缓存到 `_bg/bg_<hash8>.png`）再叠精确文字；`ai_policy=off` 时自动回退 `css` 并在 `warnings` 说明；本机模型不可用/超时也自动回退 `css` 并把原因写进 `warnings`（不会阻断出图）。`--seed`/`--timeout` 透传给底图生成。
  - 显式 `--provider poster`：严格要求本机 Chrome，不可用 stderr JSON `{"ok":false,"error":"poster_unavailable"}` + 退出 1；`ANKI_TOPIC_POSTER_DISABLE=1` 等价于关闭排字合成（用于测试或强制回退）。
- 输出 JSON 关键字段：`status`（`rendered` 完成 / `keep` 保留）、`provider`（`topic-poster` / `local-ai` / `drawio` / `pillow`；keep 时 `poster` / `local-ai` / `self` 等）、`origin`（`poster` / `ai_local` / `self` / `ai`）、`template`、`theme`、`layout`、`background`（`css-vector` 或 `_bg/bg_*.png`）、`render_s`、`fallback`（降级原因）、`warnings`、`out`、`image_ref`、`scope`、`caption`、`width`/`height`、`spec`、`manifest`、`style`、`style_variant`、`style_source`、`style_reason`、`style_selection`、`ai_used`、`ai_quota`（`0/1` 或 `1/1`）、`ai_backend`（`none`/`local`/`online`/`online_pending`）。
- 后端自检：`python3 scripts/diagram_render.py doctor` 查看 Chrome / drawio / graphviz / archify / node / pillow；`python3 scripts/topic_poster.py doctor` 单独看排字合成（Chrome）是否可用；`python3 scripts/local_image_backend.py doctor` 看本机离线模型。

### 纯模型 AI 路线（显式 `--provider ai`；本机离线模型优先，公网 AI 每专题最多 1 张）

```bash
# 0) 只读自检本机离线模型是否可用（模型文件在盘 + 服务在线或可拉起；不启动任何东西）
python3 scripts/local_image_backend.py doctor

# A) 显式纯模型 AI：--provider ai，默认 --ai-backend auto（本机可用直出 ai_local，0 公网积分）
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json --provider ai \
  [--style auto|cankao|paper|cankao:steps] [--style-file <json>] [--seed 123] [--timeout 900]
#    → 本机可用：status=rendered, provider=local-ai, origin=ai_local, ai_quota=0/1（写回 atoms + manifest + topic-spec.json）
#    → 显式 --provider ai 且本机不可用：自动退回旧三步，status=need, fallback=local_unavailable,
#       ai_backend=online_pending，产出 topic-spec.json + topic-prompt.md（下面 B 的 2/3 步）

# B) 用户明确要求公网 AI（跳过本机探测，以下两种写法等价）：
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json --provider ai --ai-backend online
#    2) 用公网 AI 绘图工具按 topic-prompt.md（或 spec items[0].prompt）出图，保存到 items[0].out
#    3) 写回（识别 scope=topic → image_origin=ai、image_scope=topic，图注归一为「专题图：」开头）
python3 scripts/card_illustration.py attach --spec "$OUT/figs/illustrations/topic-spec.json"

# C) 只允许本机，不可用直接失败（不退回公网）：
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json --provider ai --ai-backend local
```

- **路由**：显式 `--provider ai`：`--ai-backend auto`（默认）本机离线模型（模型文件齐 + ComfyUI 在线或 venv 可拉起）→ 直出 `ai_local`；否则退回旧三步。`local`：只走本机，不可用 stderr JSON `local_ai_unavailable` + 退出 1。`online`：不探测本机，直接出 `topic-spec.json`/`topic-prompt.md` 等公网 AI 出图。`ANKI_LOCAL_IMAGE_DISABLE=1` 可临时强制视为不可用（测试/强制降级用）。显式 `--provider drawio`/`pillow` 走非 AI（见上）。
- **本机后端**：`scripts/local_image_backend.py`（只用标准库，自包含、独立维护；跨技能复用走它的子进程 CLI 契约 `doctor`/`status`/`stop`/`run`，不复制源码双写）调用本机 ComfyUI（默认根 `/Volumes/SanDis1TB/MLX/ComfyUI`，服务 `http://127.0.0.1:8188`，模型 `Qwen-Image-2.1-viggle-turbo-v0.3-6step-int8_convrot`，6 步 euler/simple），自动拉起服务、看门狗轮询 `/history`、超时 `/interrupt`+`/queue delete` 跳过、队列空时自动停服务。环境变量：`ANKI_LOCAL_IMAGE_ROOT`/`COMFY_ROOT`、`ANKI_LOCAL_IMAGE_URL`/`COMFY_HOST`、`ANKI_LOCAL_IMAGE_PYTHON`/`COMFY_PYTHON`、`ANKI_LOCAL_IMAGE_MODEL`（`turbo_int8` 默认 / `turbo`）、`ANKI_LOCAL_IMAGE_TIMEOUT`（默认 900 秒）、`ANKI_LOCAL_IMAGE_DISABLE=1`。单独出图：`python3 scripts/local_image_backend.py run --prompt "…" --out x.png --size 1216x688`。
- **内置风格库**：`references/illustration-styles/`。
  - `cankao`：参考业务图文卡风格库（原「GA成都」已脱敏为 `cankao`）——浅蓝到白渐变天空、左上/右下绿叶、飞鸟、底部淡蓝波浪色带与城市天际线，顶部深藏青粗衬线标题，中部淡彩圆角卡片 + 马卡龙渐变圆形图标，底部彩色胶囊；含 `style.json`（`topic_template`/`card_template`/`constraints`/14 张 `examples` + `variants` + `poster` 契约含深色 `alt`）、`design-notes.md` 与 `examples/` 14 张示例。**排字合成 `poster` 使用其 `poster` 契约（`ga-chengdu` 皮肤 + `skyline` 装饰）**（`scripts/topic_poster.py`，文字/卡片/图标全由 HTML/CSS/SVG 精确绘制）；`--style auto` 时按各风格包与 `cankao` 的 8 个版式（`steps`/`swimlane`/`layers`/`pitfalls`/`relations`/`topology`/`checklist`/`dark`）加权打分匹配（领域强词 ×2）。
  - `gov` / `tech` / `humanities` / `safety` / `minimal`：领域风格包，均含 `keywords`/`anti_keywords`/`domains`/`priority`/`topic_template`/`card_template` 与 `poster` 皮肤契约（模板 `gov-paper` / `tech-grid` / `humanities-ink` / `safety-hex` / `minimal-mono`）；`safety` 默认深色 + `alert` 版式；`paper` 加 `auto_exclude: true` 仅显式启用。
  - `paper`：旧纸张风提示词（`prompt_mode=builtin-paper`，回退旧 `build_topic_prompt`/`build_prompt` 文案）。
  - 实测经验：大字稳、小字易乱码，圆圈编号 >4 易重号/跳号，插画易换角；单张约 3 分钟（首次拉起服务另加启动时间）。→ 所以**带多处文字的专题总结图默认改走排字合成**；仍走纯模型时单卡已限字（≤3 个 ≤4 字短词）。
- 默认尺寸 1200×900（排字合成 2x 截图后自动缩到宽 ≤1440；本机模型自动对齐 16 倍数并限 512–1536，如 1200×896）。
- 配额与写回：公网 AI 每专题只允许 1 张专题总结图；载体卡已有 `poster`/`ai`/`ai_local` 专题图且未 `--force`，`topic` 返回 `status=keep`；若是 `self` 旧自绘图且排字合成或本机模型可用，默认自动升级（`upgrade_from=self`、`replaces_image` 记录旧图）；`config.json` 设 `ai_policy=off` 或 `ai_max_per_topic=0` 时：显式 `--provider ai` 或 `--ai-backend online` 直接报错退出，`--bg ai` 自动回退 CSS 背景，默认 `auto` 仍可走排字合成（排字合成本身不算 AI 图，`poster` 在 `ai_policy=off` 下仍允许）。`manifest.json` 写回各路线各自的 `provider`/`style`/`theme`/`background`/`render_s`/`seed`/`elapsed_s`/`generator`/`prompt` 等字段；`topic-spec.json` 记录对应路线依据。本机纯模型超时：stderr JSON `local_ai_timeout` + 退出码 2，卡片不改；其他失败退出 1。
- `attach` 对 `scope=topic` 按 item 的 `origin`（`ai` / `ai_local` / `poster` / `self`）写回；`self` 自绘专题图缺「自绘」会自动补「（自绘）」，`poster`/`ai`/`ai_local` 不许带「自绘」；单卡（非 `scope=topic`）`origin=ai`（公网）会被拒绝，`origin=ai_local` 允许且图注自动补「AI图：」前缀。历史交付账本 `poster`/`self`/`ai`/`ai_local` 专题图沿用。

### AI 图片形式与画幅：默认由 AI 按内容自主判断（不固定图片格式）

纯模型 AI 路线（`topic --provider ai` 与 `render --provider ai-local`）默认不再把提示词硬套进「顶部标题 + 一排卡片 + 底部胶囊 + 固定横版」的模板：

- **格式策略 `--format-policy auto|ai|template`（默认 `auto`）**：
  - `auto`：未显式锁风格（即 `--style` 不传或传 `auto`）时用 **`ai`（AI 自主形式）**；显式传了 `--style cankao:steps` 等固定风格或 `--style-file` 时沿用 `template`（尊重显式锁定语义）。
  - `ai`：提示词只给主题内容（专题名、核心板块、分支/概念词、用途与不剧透约束）和可选配色/质感软参考，**由 AI 自行判断最适合的图片形式**（流程图、时序图、左右对比、分层剖面、关系网络、时间轴、场景示意图、概念隐喻插画等，可混合）、构图重心、视觉风格和画幅比例（横版 16:9 / 4:3、方图 1:1、竖版 3:4 / 9:16 均可），并在 `topic-spec.json` 记录 `format_policy`。
  - `template`：强制沿用旧版固定风格模板提示词。
- **Agent 按内容给创意方向 `--format-brief`**：接受 JSON 字符串或 JSON 文件路径。字段均可选：`form`（图片形式）、`composition`（构图）、`style`（视觉风格）、`palette`（配色）、`aspect`（画幅比例如 `"3:4"`）、`size`（`[w, h]`）、`labels`（建议短标签数组）、`extra`（补充要求）。给出 `form`/`composition` 后 prompt 会按该创意方向出图（不再要求 AI 另选形式）。
- **画幅与像素尺寸联动**：`topic` 与 `render` 的 `--width`/`--height` 默认改为不锁定（缺省 1200×900）；传 `--aspect 16:9`（或 `--format-brief` 里的 `aspect`/`size`）且未显式给 `--width`/`--height` 时，自动换算为 16 倍数像素尺寸（如 `3:4`→`960×1280`、`1:1`→`1024×1024`、`16:9`→`1280×720`），本机 ComfyUI 出图尺寸与公网 `topic-prompt.md` 建议尺寸同步生效。自由模式下公网出图工具可把 prompt 里的比例作为参考，按 AI 判断的横/竖/方画幅选择 `size`。
- **不受影响的路线**：`poster` 排字合成仍走 HTML/CSS 精确排版与动态皮肤/版式（文字 0 错字）；显式 `--style paper` 仍用旧纸张风 prompt。

### 用户明确「不用本地 AI 生成图片」时（`--no-local-ai`：全程硬禁用 `ai_local`）

用户明确要求不用本地 AI 出图时，**不要靠"记得别用"，而是全程加 `--no-local-ai`**——它在生成侧与卡检侧同时封死本机离线模型（`image_origin=ai_local`）：撞到任何本机模型路径直接报错（stderr JSON `local_ai_forbidden`，退出 1），绝不静默降级、也不改走公网。

```bash
# 专题总结图：只走 poster → draw.io → Pillow（无 Chrome 也不探本机模型）；--bg ai 自动回退纯 CSS 背景
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json --no-local-ai [--force]

# 单卡图：--provider ai-local 直接报错，改用 pillow / drawio / auto（均为非 AI）
python3 scripts/card_illustration.py render --cards "$OUT/gen/cards.json" --point-id <id> --provider auto --no-local-ai

# 写回：--origin ai_local 或 spec 里 origin=ai_local 一律拒绝
python3 scripts/card_illustration.py attach --spec "$OUT/figs/illustrations/topic-spec.json" --no-local-ai

# 卡检 / 交付：同名参数按「零 ai_local」拦截（硬问题 local_ai_image_forbidden，不受 --allow-legacy-ai 影响）
python3 scripts/check_cards.py --cards "$OUT/gen/cards.json" --no-local-ai
python3 scripts/delivery.py prepare --out "$OUT" --deck "$DECK" --no-local-ai   # publish 同样要加
```

- **与显式 AI 路线冲突即报错**：`--no-local-ai` 叠加 `--provider ai --ai-backend local|auto` → 直接 `local_ai_forbidden` 退出 1。本机被禁后唯一 AI 路径是公网，必须先取得用户明确同意再显式 `--ai-backend online`。
- **机器级一刀切**：`ANKI_LOCAL_IMAGE_DISABLE=1` 让本机后端一律视为不可用（CI/测试默认开）。`--no-local-ai` 是「本次用户要求」的显式开关，两者可叠加。
- **卡检只加严不放宽**：`--no-local-ai` 不改变专题图证据门禁——`topic_illustration_local_required` 仍按落盘 `manifest.json` / `topic_provider` 判定，不因为禁了本机模型就放行来历不明的 `self` 图。
- **历史卡**：已有 `image_origin=ai_local` 的旧卡在 `--no-local-ai` 下会被判硬问题；确需保留旧图时先与用户确认是"本次不新生成"还是"整副牌都不能有本地 AI 图"，后者才按硬问题重画。

## 三、单卡按需配图（默认 0 积分本地/原文图；本机离线模型可用时可单卡出图，公网 AI 禁止单卡）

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
4. **本机离线模型单卡图（0 公网积分；本机可用才允许）**：

```bash
python3 scripts/card_illustration.py render --atoms "$OUT/plan/atoms/part-01.json" \
  --point-id <point_id> --provider ai-local [--style auto|cankao|paper] [--style-file <json>] [--seed N] [--timeout 900]
```

- 写回 `image_origin=ai_local`（无 `image_scope`）、图注「AI图：主题图「…」…」（单卡必须以「AI图：」开头）；`manifest.json` 记录 `provider=local-ai`、`generator`、`style`、`seed`、`elapsed_s`、`model`、`prompt`；已有配图默认保留，`--force` 重画。约 3 分钟/张；不可用 stderr JSON `local_ai_unavailable` + 退出 1（不降级），超时 `local_ai_timeout` + 退出 2 且卡片不变。prompt 只读卡面主题/分类词，自动过滤撞背面答案的片段；**本机模型文字限制**：除主标题外只列 ≤3 个 ≤4 字短词卡片，明确不要灰色小字说明/英文长句/编号圆圈（模型画小字中文易乱码）；文字多的单卡优先 `diagram` / `render --provider drawio`（浏览器/矢量排字，逐字准确）。
5. **其它自绘工具**：`code_figure.py`（工程图统一入口：drawio 设计图 / archify 泳道图 / graphviz 六类，见 `references/code-diagrams.md`）、`concept_diagram.py`、`tree_diagram.py`、`code_diagram.py` 仍可用于小型结构图（`self` / `code`）。注意本文件的 archify 紧凑 spec 也支持可选的 `"legend": false`（→ `meta.legend.mode=hidden`）关掉底部英文图例。
6. **单卡公网 AI 绘图已停用**：`card_illustration.py spec` 子命令直接报错退出；`attach --origin ai` 写回单卡（`image_scope` 非 `topic`）会被拒绝。公网 AI 只允许走上面的专题总结图路线（每专题最多 1 张）；单卡需要图时用原文图、`diagram` / `render --provider drawio` / Pillow，或本机可用时 `render --provider ai-local`。

- `diagram` / `render` / `attach` 均支持 `--point-id` 与 `--kid`；`diagram` 必须恰好命中 1 张；`render` 不传则处理全部卡片。
- 每张卡按内容指纹命名：`<point_id 或 kid>-<标题slug>-<指纹8位>.png`；已有配图且文件存在默认保留，`--force` 重画。

## 四、写回字段与校验

```json
// 默认：排字合成专题图
{"image": "figs/illustrations/topic-持续学习与独立判断-1a2b3c4d.png",
 "image_caption": "专题图：持续学习与独立判断——一图看懂本专题的板块与核心概念",
 "image_origin": "poster",
 "image_scope": "topic"}
// 本机无 Chrome 降级 draw.io / Pillow 自绘时：origin=self，图注带「（自绘）」
```

- `image`：相对 `OUT/gen` / `OUT`（cards）或相对 `OUT`（标准 atoms）的路径；`check_cards.py`、`build_apkg.py`、`build_preview.py` 都会收集进包。
- `image_origin`：`book` / `self` / `code` / `web` / `poster` / `ai` / `ai_local`（另有页面图 `page_live`/`page_mock`/`code_shot`）；`poster` 为排字合成专题图，只允许 `image_scope=topic`（单卡报 `image_origin_mismatch` 告警），图注不能带「自绘」；`ai`（公网）只允许用于 `image_scope=topic` 的专题总结图（每专题最多 1 张）；`ai_local`（本机离线模型）可用于 `topic` 或普通单卡（单卡图注须以「AI图：」开头，0 公网积分，`ai_policy=off` 时同样禁用）；普通（`card`/未写 `image_scope`）配图公网 AI 禁止，原文图或 `self` 本地绘制时 `self` 单卡图注须以「自绘：」开头。
- `image_scope`（可选字符串）：`topic`＝专题总结图；`card` 或不写＝普通配图；其他值告警 `image_scope_invalid`。`plan_cards.py` 会透传、`delivery.py` 在合并/冻结/恢复历史配图时保留。
- 字段内嵌 `<img>` 或 Markdown 图片也视为有图，但优先用结构化 `image` 字段（便于出包、预览与体检）。
- `check_cards.py` 默认（AI 策略取 `config.json` 的 `illustration`：`ai_policy=topic-only`、`ai_max_per_topic=1`）：
  - **必做专题总结图**：至少 1 条笔记同时满足「有图且文件存在 + `image_scope=topic` + `image_origin` 为 `poster` / `self` / `ai` / `ai_local` + 图注以「专题图：」开头」；否则报硬问题 `topic_illustration_required`。旧专题兼容可加 `--allow-no-topic-image`（`--allow-no-self-image` 为同义别名）。仅单卡自绘图（无 `image_scope=topic`）不算满足。
  - **AI 配额（硬规则）**：`topic-only` / `off` 下非专题 `image_origin=ai`（公网）报 `ai_image_non_topic`；`off` 下任何 `ai` 或 `ai_local` 图报 `ai_image_disabled`；专题公网 AI 图超过 `ai_max_per_topic`（默认 1）报 `ai_image_over_budget`；`poster`（排字合成）与 `ai_local` 均不计公网配额，`poster` 在 `ai_policy=off` 下仍允许（不是 AI 图）。**确定性证据门禁（不实时探测本机服务）**：专题图有 `poster`/`ai_local` 即通过；若是 `self`/`ai`，卡检只认落盘证据——匹配到标准命令写入的 `manifest.json`（`scope=topic`、同 `origin`、`provider` 为 `drawio`/`pillow`/`local-ai`/`topic-poster`）或 `config.json` 的 `topic_provider` 显式设为 `drawio`/`pillow`，否则报 `topic_illustration_local_required`（防止绕过标准命令手写塞 `self`，也避免同一份产物因 ComfyUI/Chrome 当前是否在线而得出不同卡检结论）。可用 `--ai-policy topic-only|off|allow`、`--ai-max-per-topic N` 临时覆盖；旧专题续写可显式加 `--allow-legacy-ai` 把以上三条降为 warning（新专题不要加）。
  - **其余按需**：不强制每张卡有图（`image.required=false`），给出图就校验路径、来源、图注与一图多用；按 `--profile` 给建议比例告警：tech 15–45%、book 20–50%、article 20–45%。
  - **告警（不阻断）**：`image_scope_invalid`（取值非法）；`topic_image_origin_mismatch`（`scope=topic` 但 origin 不是 `poster`/`self`/`ai`/`ai_local`，或 `origin=poster`/`ai`/`ai_local` 却标「自绘」）；`topic_image_caption_mismatch`（专题图图注未以「专题图：」开头，或 `self` 专题图缺「自绘」字样）；`image_origin_mismatch`（普通自绘图未以「自绘：」开头，或单卡 `ai_local` 图注未以「AI图」开头，或单卡/非专题写成 `poster`）。
  - 显式传 `--require-all-images` 才恢复逐卡必配（缺图报 `image_required`）；`--allow-missing-image` 仅为旧命令兼容保留，无额外作用。
  - 显式传 `--min-image-ratio` / `--max-image-ratio` 可覆盖默认比例。
  - 输出统计 `image.topic`（专题图条数，`poster`+`self`+`ai`+`ai_local` 合计）、`image.topic_required`、`image.self`（自绘图条数，含单卡与专题），`typeset_images: {total, topic}`（排字合成 `poster` 张数）、`ai_images: {total, topic, card, policy, max_per_topic, exceeded}`（仅公网 `ai`），以及 `local_ai_images: {total, topic, card}`（本机离线模型 `ai_local`，不计公网配额）；`delivery.py` 的 `review/brief.md` 会输出「配图来源：ai X（专题 Y / 普通卡 Z，配额 1/专题）…；ai_local A（专题 B / 普通卡 C，本机离线模型，0 公网积分）；排字合成 D」并把 `poster` 计入专题图合计。
- `delivery.py` 累计交付：历史账本已有 `poster` / `self` / `ai` / `ai_local` 的 `topic` 图会自动带 `--allow-no-topic-image` 沿用，不重报缺图；`--ai-policy`、`--allow-legacy-ai` 透传给 `check_cards.py`，`交付说明.md` 也会写明本专题公网 AI 配图用量与本机离线模型张数。

## 五、常见问题

| 现象 | 处理 |
|---|---|
| `topic_illustration_required` | 跑一条 `card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json`（默认有 Chrome 即排字合成 `poster`、无 Chrome 降级本机模型 `ai_local` / 本地非 AI 并写回，0 公网积分）；旧式独立 merge 用 `--cards "$OUT/gen/cards.json"`；旧专题兼容加 `--allow-no-topic-image` |
| 只有单卡自绘图 / 普通公网 AI 主题图仍报缺专题图 | 专题必做项只认 `image_scope=topic` + `origin` 为 `poster`/`self`/`ai`/`ai_local` + 图注以「专题图：」开头（`self` 还要含「自绘」）；单卡图不算，按上一条跑 `topic` |
| 排字合成（Chrome）是否可用 / 怎么排查 | 跑只读 `python3 scripts/topic_poster.py doctor`（或 `diagram_render.py doctor` 看 chrome 项）；`available=false` 时默认 `auto` 会自动降级本机模型/非 AI；Chrome 路径可用 `CHROME_BIN` 环境变量指定 |
| 本机离线模型是否可用 / 怎么排查 | 先跑只读 `python3 scripts/local_image_backend.py doctor`：`available=false` 看 `reasons`（`mount_missing` 移动硬盘未挂载 / `model_missing` 模型文件缺失 / `python_missing` venv 缺失 / `port_busy` 端口被非 ComfyUI 占用 / `disabled` 环境变量关闭）。`--provider ai` 默认 `auto`，不可用会自动退回旧三步（`fallback=local_unavailable`）产出 prompt/spec；`--ai-backend local` 则直接退出 1。 |
| `local_ai_unavailable`（退出码 1） | 本机不可用且用了 `--ai-backend local` 或 `render --provider ai-local`：按 `doctor` 的 `reasons` 修复环境；或 `topic` 改用 `--ai-backend auto`（退回公网三步）/ `--provider auto`（draw.io/Pillow），单卡改用 `diagram`/`render --provider drawio|pillow`。 |
| `local_ai_timeout`（退出码 2） | 本机生成超时已 `/interrupt` 并跳过，卡片未改动：换 `--seed` 重试、放宽 `--timeout`（默认 900 秒），或先用 `local_image_backend.py status` / 查看 `logs/imagegen/server_*.log` 排查服务是否卡死。 |
| 本机出图想换风格 / 固定复现 | 默认 `--style auto` 按内容动态匹配风格包与版式，无匹配时自动设计专题专属风格（`style_selection.source=designed`，落 `style_custom.json`）；可显式 `--style gov|tech|humanities|safety|minimal|cankao|paper`、`--style cankao:pitfalls` 锁定某版式、`--style-file <json>` 用自定义风格文件；`poster` 与 `ai` 同一套语义；加 `--seed N` 固定种子（本机模型），实际 seed 会记在 `manifest.json` 与输出 JSON。 |
| `topic` 返回 `status=keep` 但想重画 | 该载体卡已有 `poster`/`ai`/`ai_local` 专题图：`--force` 重画（换主题用 `--theme dark` 也要配 `--force`），或换 `--point-id <另一张无图卡>`；若已有 `self` 旧自绘图且本机有 Chrome 或本机模型可用，默认命令已会自动升级，无需 `--force` |
| `illustration_spoiler_risk` | 总览图板块/标题撞上背面答案片段：改概念或分类词；或用 `--outline outline.json` 手工指定板块关键词 |
| `poster_unavailable`（`--provider poster` 退出 1） | 本机没有 Chrome/Chromium：去掉 `--provider poster` 用默认 `auto`（自动降级本机模型/非 AI），或安装 Google Chrome 后跑 `python3 scripts/topic_poster.py doctor` 复查 |
| `topic_illustration_local_required` | 专题图非 `poster`/`ai_local` 且无标准命令 `manifest.json` 降级记录（也未显式配置 `topic_provider=drawio/pillow`）：重跑 `card_illustration.py topic`（自动按环境出 poster 或落 drawio/pillow 并写 manifest）；仅用户明确要求非 AI/保留旧图时才加 `--allow-local-ai-fallback` |
| `--bg ai` 没用上 AI 底图 / 速度仍约 1 秒 | 看输出 `warnings` 与 `background`：`ai_policy=off` 或本机模型不可用/超时会自动回退 `css-vector`；`background` 为 `_bg/bg_*.png` 才表示用了无文字 AI 底图（底图缓存在输出目录 `_bg/`） |
| `drawio_unavailable` / `--provider drawio` 退出 1 | 本机没装 draw.io CLI 或导出失败：去掉 `--provider` 用默认 `auto`（自动降级 Pillow），或安装 draw.io 后 `diagram_render.py doctor` 复查 |
| `diagram` 报缺 archify / node / Chrome | 安装含 `export-svg` 的 archify 及 node、Chrome；或加 `--provider auto` 降级 Pillow 主题图；`diagram_render.py doctor` 可查当前可用后端 |
| `diagram` 报“需指定恰好一张卡” | `diagram` 只画单卡：补 `--point-id <id>` 或 `--kid <kid>`（多个命中时逐个跑） |
| 需要给部分卡补图 | 原文图，或结构图 `diagram --point-id`，或纸感主题图 `render --point-id --provider drawio`（兜底 Pillow）；本机离线模型可用时可 `render --point-id --provider ai-local`（`ai_local`，0 公网积分）；单卡禁止公网 AI |
| `ai_image_non_topic` | 单卡出现 `image_origin=ai`（公网）：公网 AI 只允许专题总结图（`image_scope=topic`，每专题 1 张）。改挂原文图、本地绘制（`diagram`/`render`）或本机模型 `render --provider ai-local`（`image_origin=ai_local`）；旧专题续写可显式加 `--allow-legacy-ai` 降为告警 |
| `ai_image_over_budget` | 专题 AI 图超过 `ai_max_per_topic`（默认 1）：只保留 1 张专题总结图，其余改本地/原文图；旧专题兼容加 `--allow-legacy-ai`，或 `config.json` 调整配额（不推荐） |
| `ai_image_disabled` | `illustration.ai_policy=off`（或 `--ai-policy off`）禁用了 AI 绘图（同时禁 `ai` 与 `ai_local`）：改用本地非 AI `topic`/`render --provider drawio|pillow`/`diagram`，或旧专题加 `--allow-legacy-ai` |
| `spec` 子命令报错退出 / `attach --origin ai` 被拒绝 | 单卡公网 AI 文生图已停用；公网 AI 只在 `topic --provider ai --ai-backend online`（每专题 1 张专题总结图）。单卡补图改用原文图、`diagram`、`render` 或本机模型 `render --provider ai-local` |
| `image_required` | 只有显式开启 `--require-all-images` 才会报；若确需每卡有图，补齐缺图，否则去掉该参数 |
| `attach` 退出码 1 | 看输出 JSON 的 `missing` / `invalid` / `unspecified`；只有加了 `--require-all` 时缺图才会失败（专题总结图 spec 只有 1 条任务，不要加 `--require-all`） |
| 没有 Pillow | `render`/`topic` 的 Pillow 兜底不可用：`topic` 装 draw.io 走 `--provider drawio`（archify 只出单卡图）；或本机模型可用时直接 `topic`（默认 auto 直出 ai_local，0 公网积分）或安装 Pillow |
| `topic_image_origin_mismatch` / `topic_image_caption_mismatch` | 专题图须 `image_origin` 为 `poster`/`self`/`ai`/`ai_local`、图注以「专题图：」开头（`self` 还要含「自绘」；`poster`/`ai`/`ai_local` 不能含「自绘」；单卡 `ai_local` 图注须以「AI图：」开头；单卡不许 `poster`）；重跑 `topic --force` 或按规则手工修正 |
| `image_missing`（路径找不到） | 检查 `image` 相对 `OUT/gen` / `OUT` 的路径与扩展名；重跑 `topic`/`render`/`attach` 写回 |
| 图片超宽包变大 | `topic`/`diagram`/`attach` 默认把 >1440px 的宽图等比缩小；原图本身很宽时先拆图 |