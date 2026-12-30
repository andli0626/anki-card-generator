# 伴随技能拆分评估：`anki-code-reading`（P2-4）

评估日期：2026-12-30。结论基于静态 AST 依赖图、`module_groups.py` 分组、文件规模与交付/卡检集成点实测统计。

## 结论：暂不拆分

**现阶段不把代码工程解读拆成独立的伴随技能 `anki-code-reading`。** 保持单仓库、单 Release 包、单 `VERSION`
版本号与统一 CI；通过包内模块分组与窄接口白名单（见 [模块边界与依赖方向](模块边界与依赖方向.md)）收敛边界。

拆分的核心收益（独立演进、按需安装、缩小上下文）目前不成立，而拆开的代价会直接冲击三条兼容红线。

## 实测依据

### 1. 规模可观，但与核心流水线双向强耦合，不是独立插件

- `code-reading` 分组共 **17 个模块、13,599 行代码**；组内互相 import 边 9 条（组内自洽度尚可）。
- 代码阅读 → 核心/底层反向依赖：
  - `build_codewalk → build_apkg`：直接 import 核心出包内部模块生成卡片包（不是稳定 CLI 契约）；
  - `code_shots → card_format`（样式/代码渲染原语）、`card_quality`（卡质量规则）、`browser_shot`（截图底层）；
  - `code_scan → id_policy`（牌组/模型 ID 分配口径——直接对应红线③）；
  - 依赖 primitive 组 `code_highlight`（代码高亮）与 illustration 组 `diagram_render` / `tree_diagram`。
- 核心流水线 → 代码阅读的正向耦合：
  - `check_cards → page_analysis`：页面解剖覆盖门禁直接参与卡检放行（`page_analysis_uncovered` 等）；
  - `delivery → code_audit`：`delivery.py` 在进程内 `import code_audit` 执行审计，并把 `code-audit.json`、
    `review_brief_md` 审计段落、页面实证清单 `plan/pages.json`、 `--page-analysis` / `--require-page-analysis` /
    `--allow-missing-page-shots` 等参数深度写进统一交付门禁与 `review-packet.json`。

这意味着拆成两个技能后，每次改卡格式、代码块样式、出包字段或页面门禁，都要**同时发两个包的版本并校验版本匹配**。

### 2. 三条兼容红线高度共享，跨包维护极易漂移

- 红线①（`guid` 由 `card_format`/牌组名生成）、②（问答 Front/Back、填空 Text/Extra 字段）、③（共享模型
  `1800000000200`/`1800000000202` 与 `id_policy` 分配规则）都被代码阅读产物直接继承。
- 刚在 P2-2 验证过的反例：与外部 `local-image-gen` 仅靠「同源、改一处同步另一处」约束时，代码在两年内就分叉到
  行重合度约 21%–35%。若把共享 `card_format` / `build_apkg` / `id_policy` / `check_cards` 的卡检与出包逻辑拆到另一个包，
  同样的双写漂移会发生在**比出图后端核心得多的红线区**。

### 3. 测试、文档与发布资产共享，拆开维护成本大于收益

- 代码阅读专属测试约 **13 个测试文件、4,210 行**，且大量复用制卡通用夹具、`card_format` 样式与 `delivery` 门禁测试；
  专题图/页面截图门禁还与 `test_card_illustration.py`、`check_cards` 硬门禁交叉。
- 相关参考文档 8 篇（`code-interpretation.md`、`code-diagrams.md`、`code-prompts.md` 等，合计约 1,576 行）已挂在
  `SKILL.md` 的场景路由表下按需读取，主手册本身已瘦身至 ≤10KB——拆技能对**上下文预算**的边际收益很小（SKILL.md 不拆也已在 10KB 内）。
- 拆分还会把现有的单套不可变发版、Playwright CI、受控清单运行副本同步变成两套，CI 矩阵与运行副本排查成本翻倍。

## 当前替代方案（已落地）

1. `scripts/module_groups.py` 显式划分 `primitive` / `core` / `code-reading` / `illustration` / `maintenance` 五组。
2. `tests/test_module_boundaries.py` 强制：`code-reading` 可以依赖 `core`/`primitive`/`illustration`，但反向的
   `core → code-reading` 仅限白名单 `ALLOWED_CORE_TO_CODE_READING`（`check_cards→page_analysis`、`delivery→code_audit`），
   不允许新增暗中扩散的跨层 import。
3. `SKILL.md` 保持场景路由与 ≤10KB 预算，代码阅读细节只在 `references/code-*.md` 按需加载。

## 未来重新评估拆分的触发条件（满足全部再谈拆包）

1. **接口已解耦**：先把 `build_codewalk → build_apkg` 的内部 Python import 改为稳定的公开子进程 CLI / `cards.json` 契约；
   把 `delivery.py` 中的代码审计与页面截图门禁抽成可注册的「代码解读 profile」回调，消除 `delivery` 对 `code_audit` 的内部函数直调。
2. **独立价值验证**：出现明确「只想要代码工程解读、完全不想装 Anki 制卡/样式/微信读书」的外部使用场景，且该场景连续 2 个以上版本迭代时核心门禁改动频率显著降低。
3. **契约测试就位**：跨包契约测试（`cards.json` schema、牌组名/模型 ID 分配、GUID 基准）可在 CI 中独立跑通，不依赖读取另一个包源码目录的 `sys.path.insert`。

届时优先拆法也应是**薄入口包装**（独立 skill 只提供代码场景 prompt 路由，底层仍调用主技能命令行），而不是把
`card_format`/`build_apkg`/`check_cards` 复制一份出去。

## 附：可顺手收敛的小债（未做，留作后续独立小任务）

- `build_codewalk.py` 直接 `import build_apkg`：后续可改为调用核心公开入口函数/CLI，减少代码阅读层对打包内部细节的依赖。
- `delivery.py` 中代码专用参数与报告段落较多：当代码审计继续增长时，可先在仓库内抽为 `delivery_code_profile.py`（归属 `core` 或经白名单桥接），保持 `delivery.py` 主流程清爽。
