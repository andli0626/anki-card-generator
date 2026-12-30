# 历史复盘归档（已废止口径，仅供追溯，禁止直接照此执行）

> 本文件存放 `LESSONS.md` 中被后续版本明确取代的历史复盘条目。每条上方标注了**具体废止的部分**与**现行替代口径**；执行制卡任务请以 `SKILL.md` 与 `LESSONS.md` 现行正文为准。

---

> **归档状态：部分规则已废止，勿直接执行。**
> - 废止部分：「默认每卡至少一张主题图 / 默认报 `image_required` / 文生图走 `spec → 生成 → attach --require-all`」。
> - 现行替代：默认按需配图，仅用户明确要求每卡有图才加 `--require-all-images`；`card_illustration.py spec` 已停用，公网 AI 只准专题总结图；防剧透与离线兜底原则仍有效。见 `SKILL.md` 第 2 步「其余配图按需」。

## 2026-12-20 · 逐卡主题配图：正面不剧透，离线要有兜底

- 现象：旧口径按 15–45% 比例「按需配图」，多数卡没有图；直接让模型给每卡配图又容易把背面答案画在正面，或依赖外部绘图工具导致离线断链。
- 根因：配图被当成可选装饰而不是每卡必需；prompt 若直接吃整张卡（含 back/extra）会泄题；生成链路没有确定性落盘与校验。
- 规则：默认每卡至少一张主题图，`check_cards.py` 报 `image_required`，旧专题用 `--allow-missing-image`；非填空卡的 prompt/离线图只取主题信息，不引用 `back/extra/summary`；提供 Pillow 离线 `render` 兜底，文生图走 `spec → 生成 → attach --require-all`，写回前校验/缩宽/备份。
- 已固化为检查：`tests/code/test_card_illustration.py` 覆盖不剧透、离线渲染、attach 缺失/坏图/缩宽、保留已有图与 `image_required`；`tests/smoke/run_smoke.py` 断言包内每卡一张图。

---

> **归档状态：部分规则已废止，勿直接执行。**
> - 废止部分：「专题总结图必须 `image_origin=ai`（公网 AI 文生图）」。
> - 现行替代：默认 `poster` 排字合成（`image_origin=poster`），允许 `poster`/`ai_local`/`self`/`ai`；公网 `ai` 每专题≤1 张且非默认。见 `SKILL.md` 第 2 步专题总结图门禁与 `references/topic-illustrations.md`。

## 2026-12-20 · 专题必做图只认 AI 绘制的专题总结图

- 现象：v1.12.1 把必做项定为「至少 1 条自绘配图」，用户实际要的是「至少 1 条由 AI 绘制、能让学习者一眼看懂整个专题是什么的专题总结图」；旧口径下只认 `image_origin=self`，AI 专题总览图反而过不了卡检。
- 根因：把「兜底自绘」当成必做项，缺少专题级图片作用域（`image_scope=topic`）和汇总全套笔记的 prompt 取材流程，逐卡主题图 prompt 只看单张卡。
- 规则：每次生成 Anki 笔记至少 1 条笔记带 AI 专题总结图（`image_origin=ai` + `image_scope=topic` + 图注「专题图：」开头），卡检缺图报 `topic_illustration_required`；载体复用已有笔记不新建总览卡；prompt 只取专题级主题信息（专题名/板块/概念/标题短句，填空保留挖空），不读 `back`/`extra`/`summary` 不剧透答案；旧口径 `--allow-no-self-image` 保留为兼容别名，离线自绘降为单卡按需兜底。
- 已固化为检查：`tests/code/test_card_illustration.py` 覆盖专题 prompt 不剧透、载体选择/替换、`topic` → 出图 → `attach` 写回 4 字段与卡检放行/告警；`tests/code/test_page_evidence.py` 核对 `image_scope` 累计交付保留；`tests/smoke/run_smoke.py` 断言冒烟包内 1 张 AI 专题总结图。

---

> **归档状态：部分规则已废止，勿直接执行。**
> - 废止部分：「默认本地 `self` 自绘优先，文生图显式 `--provider ai` 即可」。
> - 现行替代：默认 `poster` 排字合成；本机离线模型可用时专题图仍是 `self`/`ai` 会被 `topic_illustration_local_required` 拦截。见 LESSONS「本地生图“带文字就乱码”…」与「专题海报 HTML 未复用 Playwright…」。

## 2026-12-25 · 配图从「AI 文生图必做」切到「本地非 AI 默认」

- 现象：v1.15.0 及之前 `check_cards.py` / `delivery.py` / 卡检文案 / 写卡模板 / 15 份参考文档都写死「专题图必须 `image_origin=ai`」；直接把 `topic` 默认改成本地绘制后，`self + topic` 的专题图被卡检判为不算数，旧测试与冒烟也因断言 `image_origin==ai` 而失败。
- 根因：口径把「专题总结图这个必做项」和「必须用 AI 画」绑死在一起，且 `attach` 对 `scope=topic` 强制把来源改写成 `ai`，没有给本地自绘留出处。
- 规则：必做项只认 `image_scope=topic` + 图注「专题图：」开头 + 来源为 `self`（默认本地绘制，图注含「（自绘）」）或 `ai`（显式 `--provider ai` 文生图，图注不得含「自绘」）；`attach` 尊重 item 的 `origin`，缺「自绘」自动补；历史账本沿用同时认 `self` 与 `ai`；文生图路线保留但必须显式 `--provider ai`。
- 已固化为检查：`tests/code/test_non_ai_illustration.py`（self/ai 两种专题图均过卡检、AI 旧三步回归、历史 self 沿用、防剧透与降级）、`tests/smoke/run_smoke.py`（默认非 AI topic 真实出图进包）。

---

> **归档状态：部分规则已废止，勿直接执行。**
> - 废止部分：「默认 `provider=auto` 分支先直出本机 `ai_local`，不可用才降级 draw.io/Pillow」。
> - 现行替代：默认 `auto` 在本机有 Chrome 时优先 `poster`，无 Chrome 才降级本机 `ai_local`，再降级 draw.io/Pillow（poster 运行失败仅在策略与 CLI 均 auto 时按同一降级链降级）。注：本条「新增默认行为必须测不传参调用形态」的测试原则仍有效。见 LESSONS 2026-12-28 排字合成与 2026-12-30 poster 条目。

## 2026-12-28 · 专题总结图默认命令绕过本机 AI 路由（只认显式 --provider ai）

- 现象：本机离线模型 `doctor` 显示可用，但直接运行 `card_illustration.py topic --atoms ... --outline ...` 生成的专题图是 `provider=drawio`、`origin=self`，并未调用本机 ComfyUI；只有显式 `--provider ai` 才会走本机 AI。
- 根因：`cmd_topic()` 的 `provider` 默认取 `config.json` 的 `illustration.topic_provider`（`"auto"`），而本机探测/生成逻辑全部包在 `if provider == "ai":` 内；`"auto"` 只会落到后面的 draw.io/Pillow 分支。即“v1.24 接线”只接了显式 AI 入口，没改默认路由，属于需求与实现口径不一致。
- 规则：默认口径“本机可用就直出本机、只有显式要求公网 AI 才走公网”必须在 `provider == "auto"` 分支实现：先只读探测本机，可用→`provider=ai` + `ai_backend=local` 直出 `ai_local`；不可用→降级 draw.io/Pillow；显式 `--provider drawio/pillow` 强制跳过探测；显式 `--ai-backend online`（可单用）直接走公网三步。新增「默认行为」需求时，测试必须覆盖“不传任何相关参数”的调用形态，不能只测显式开关。
- 已固化为检查：`tests/code/test_card_local_ai.py` 新增默认命令直出 `ai_local`、auto 不可用降级非 AI 且不调用 `generate()`、显式 `pillow`/`online` 不探测本机 3 项回归；`tests/code/test_non_ai_illustration.py` 测试夹具显式 mock 本机不可用；`tests/smoke/run_smoke.py` 设 `ANKI_LOCAL_IMAGE_DISABLE=1` 保持冒烟不依赖本机模型。
