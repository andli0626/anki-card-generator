# 技能升级说明-2026-12-28-代码工程图drawio与archify路由

> 随 **v1.25.0** 发布；改动范围：`scripts/`、`tests/`、`references/`、`SKILL.md`、`README.md`、`docs/`、`LESSONS.md`；未动 `styles/`、`templates/`、`config.json`、`.github/`。

## 一句话

代码工程解读要画**架构图 / 设计图 / 流程图 / 时序图 / 状态机 / ER / 类图**时，新增统一入口 `scripts/code_figure.py`：按 spec 方言**按需路由 drawio-skill（可编辑 `.drawio` + `validate.py` 校验 + 从源码 `--from python|sql` 建图）/ archify（泳道紧凑图 + `archify.mjs validate` 校验）/ graphviz（`code_diagram.py` 六类 spec）**，一条命令完成渲图 → 校验 → 缩放/告警 → 挂卡，校验或工具缺失即 stderr JSON + 退出码 1，**不静默降级**。

## 背景

- 此前轨道 D 的正式工程图只有 `code_diagram.py`（graphviz，六类）；本机已装 `drawio-skill`（`diagramctl.py` / `validate.py` / Diagram IR / graphviz 自动布局）与 `archify`（10 类图 + `validate` / `export-svg`），但技能里没有统一入口去「按需」用它们：要么手敲各技能 CLI，要么一律 graphviz。
- 用户诉求：增强代码工程解读过程中架构图/设计图/流程图的绘制，按需使用 draw.io、archify 等技能。
- 约束：三条兼容红线不变（guid/字段/模型牌组 id）；`diagram_render.py` 原有 `topic` / `archify` / `card_illustration.py` 调用路径与产物不变（只新增函数与可选 `legend` 字段）。

## 新增文件

### `scripts/code_figure.py`（轨道 D 工程图统一入口）

```bash
python3 scripts/code_figure.py doctor [--json]
python3 scripts/code_figure.py render --type architecture --spec figs/arch.design.json --out figs/架构.png
python3 scripts/code_figure.py render --type architecture --tool drawio --from python path/to/pkg --out figs/模块依赖.png
python3 scripts/code_figure.py render --type workflow --spec figs/flow.archify.json --out figs/流程.png \
  --attach gen/cards.json --cards 3,7 --caption "看下单主流程"
python3 scripts/code_figure.py render --type flow --spec figs/flow.json --out figs/流程_gv.png
python3 scripts/code_figure.py render --attach gen/cards.json --image figs/架构.png --cards 2,5 --caption "分几层、数据往哪流"
```

- `--type` 统一：`architecture / workflow / sequence / lifecycle / class / erd / dataflow / timeline`（别名 `flow→workflow`、`state→lifecycle`、`er→erd`）。archify 同名直通；graphviz 映射为 `architecture/flow/sequence/state/class/er`（`dataflow/timeline` 不支持，直接报错）。
- `--tool auto`（默认）按 spec 方言判定：`schema:"drawio-skill/…"` / 带 `groups` 的紧凑设计图 spec → `drawio`；`schema_version+diagram_type` / `components|participants|lanes|mainPath` / `states[].type` / `nodes[].parent` → `archify`；`layers|classes|entities|actors` / `nodes[].shape` / `states[].kind` → `graphviz`；认不出 → 报错要求显式 `--tool`（不猜）。
- 紧凑「设计图 spec」→ drawio-skill Diagram IR（`build_design_ir`）：`{"title","subtitle","groups":[{"id","label"}],"nodes":[{"id","label","group","kind","note","source":"file:line","width","height"}],"edges":[{"from","to","label","kind"}]}`。
  - `id` 不得为 `0`/`1`、不得重复；边端点必须已声明；`kind` 别名归到 `service/database/queue/gateway/external/actor`（`frontend|web|page|controller|backend|module→service`、`api|nginx|lb→gateway`、`db|mysql|redis|cache→database`、`mq|kafka→queue`、`user|client→actor`），未知告警按 service 画；`source` → IR `provenance{path,line}`；`note` → `properties.note`；`group` → 顶层 `group`/`groupLabel`（用 `groups` 的 label 当容器标题，`"a/b"` 可嵌套）。
- drawio 流程：`diagramctl.py build --from ir|python|sql|...` → `validate.py --json`（有 error 即失败）→ `draw.io -x` 导出 → `_trim_whitespace` → 宽 >1440 等比缩小 → 告警。未给 `--direction` 时先用 TB 试建量包围盒，高 > 宽×1.8 自动改 LR 排布并告警；导出后仍「过扁（宽 > 高×6）」告警。
- archify 流程：紧凑 spec/candidate → `<name>.archify/candidate.json` → `archify.mjs validate <type> <cand> --quality showcase --json`（有失败诊断即失败，报错带诊断 message）→ `export-svg` → 无头 Chrome 截纯 SVG → PNG。
- graphviz 流程：复用 `code_diagram.render_spec`（paper 主题、dpi 自适应、<=1080 宽），元数据另写 `<name>.figure.json`。
- 产物：`<name>.png` + 源文件（`.drawio`/`.ir.json`、`candidate.json`+`diagram.svg`、`.png.dot`+`.diagram.json`）+ `<name>.figure.json`（`tool/type/title/png/size/source/validation/spec_sha256/fingerprint/created_at/attached_cards/warnings/direction`）。
- 同 spec 同参数再跑命中 `fingerprint` → `status:"keep"` 不重渲；`--force` 或改 spec 才重渲。
- 挂卡：`attach_cards` 写 `image`/`image_caption`/`image_origin=code`，图注以「架构图/类图/时序图/流程图/ER/状态图/自绘」开头不加前缀否则加「代码图：」；卡号越界不写盘；一图 >3 卡告警。
- 失败契约：spec 不合法 / 后端缺工具或缺技能 / 校验失败 / 卡号越界 / spec 方言认不出 → stderr `{"ok":false,"error":"..."}` + 退出码 1；不重试别的后端、不写 `.figure.json`、不动 `cards.json`。

### 测试与样例

- `tests/code-figure/test_code_figure.py`（24 项）：方言判定/类型别名/设计图 IR 正反例/挂卡/doctor/错误契约/真机 drawio（含 `validate`=0 error、同指纹 keep、`--force`）/archify（`legend:false` → `meta.legend.mode=hidden`、坏 candidate 报诊断）/graphviz（`.diagram.json`、挂卡）；缺工具的用例自动 skip。
- `tests/code-figure/specs/`：`architecture.design.json`（drawio 设计图，3 组 6 节点）、`architecture.ir.json`（drawio-skill IR）、`workflow.archify.json`（泳道 5 节点 + `legend:false`）、`flow.graphviz.json`（graphviz flow）。

## 改动文件

### `scripts/diagram_render.py`（只增不改旧行为）

- 探测：`find_drawio_skill()`（`DRAWIO_SKILL_HOME` → 同技能根并排 `drawio-skill` → 常见 `.user_skills`/`.agents`/`.claude` 等 → 豆包工作区 `*/agent_mode/workspace/.user_skills/drawio-skill`）；`detect_backends()` 新增键 `drawio_skill`。
- `archify_validate(dtype, candidate_path, repo_root=None, quality="showcase", ...)`：调 `archify.mjs validate --json`，未过即 `archify_invalid`（带诊断 message）。
- `build_drawio_from_source(source, source_type, out_drawio, title, direction, ir_output, ...)`、`validate_drawio_file(drawio_path)`（返回 `{errors,warnings,findings}`，有 error 即 `drawio_invalid`）、`drawio_content_size(drawio_path)`（根层顶点包围盒，用于定方向/预判高宽比）、`render_drawio_ir(ir, out_png, out_drawio, ir_path, width, direction, title, ...)`（返回含 `validation/content/width/height`）。
- `fit_png_width(path, max_width=1440)`：宽超限等比缩小（需 Pillow，缺则返回 None）。
- `build_archify_candidate` 紧凑 spec 新增可选 `"legend"`：`false`/`"hidden"` → `meta.legend={"mode":"hidden"}`；dict 原样透传（完整 candidate 自己写 `meta.legend`）。

### 测试辅助

- `tests/smoke/run_smoke.py`：新增只读步骤 `code_figure doctor --json` 并断言 7 个键（drawio/drawio_skill/graphviz/archify/node/chrome/pillow）；`check_cards` 步骤加 `--allow-local-ai-fallback`（冒烟刻意禁用本机模型验证非 AI 降级，本机离线模型恰好在线时不再被 `topic_illustration_local_required` 误拦）。

### 文档

- `references/code-diagrams.md`：改名/重排为「统一入口 `code_figure.py`」；新增第 2 节「工具路由」（选型表 + 实测口径 + 2.1 设计图 spec + 2.2 archify 紧凑 spec + 2.3 产物/校验/元数据）；原六类 spec 顺延为第 3 节；第 4 节命令补 `code_figure` 全套；第 6 节衔接、第 7 节坑表补 8 条（扁条、group 标题、`--from` 过密、缺工具/校验失败报错、英文 Legend、图注前缀）。
- `references/code-interpretation.md`：D2 第 3 条改写为 `code_figure.py` 三后端路由与选型口径；结构图归属同步。
- `references/track-maintenance.md`：工程图一行改为 `code_figure.py render` 路由。
- `references/topic-illustrations.md`：其它自绘工具一行补 `code_figure.py` 与 archify `legend:false`。
- `SKILL.md`：轨道 D 新增「工程图」bullet（路由/设计图 spec/选型/doctor/`--attach`/复核）；代码截图 bullet 里「架构/调用链/类关系仍用 code_diagram.py」改为 `code_figure.py`。
- `README.md`：首段工具一句话、快速命令、轨道 D 命令、`tests/code-figure/specs/` 说明、`scripts/` 清单。

## 实测记录（2026-12-28，本机 macOS）

- `code_figure.py doctor`：`drawio=/opt/homebrew/bin/drawio`、`drawio_skill=…/.user_skills/drawio-skill`、`graphviz=/opt/homebrew/bin/dot`、`archify=…/.user_skills/archify`、`node`（v22）、`chrome`、`pillow=true`。
- drawio 设计图样例（6 节点 3 组）：auto 判定 drawio；TB 试建 214×694 判定过高 → 自动 LR；`validate.py` 0 error / 0 warning；导出 1600 宽 → 缩到 1440×142，告警「图过扁」；产物 `.drawio`/`.ir.json`/`.figure.json`，容器标题为「接入层/业务层/数据层」；同 spec 再跑 `status:keep`，`--force` 重渲；耗时约 3–5 s。
- drawio `--from python scripts`：自动生成模块依赖图（约 40 节点），1440×196，告警「图过扁」→ 整仓过密，按包/子目录出图；耗时约 3.6 s。
- archify 泳道样例（5 节点 4 泳道，`legend:false`）：auto 判定 archify，`validate` 通过，输出 952×740，图例已隐藏，耗时约 3 s；坏 candidate（缺 lanes/edges/output）报 `archify_invalid: … must have required property 'lanes' …`。
- graphviz flow 样例：auto 判定 graphviz，898×1085，无告警，写 `.diagram.json` + `.figure.json`，耗时约 1 s。
- 挂卡：`--attach … --cards 2,4 --caption "看清下单主流程"` → 图注「代码图：看清下单主流程」、`image_origin=code`、`image` 为相对路径；卡号越界 `{"ok": false, "error": "卡号越界：[9]（共 5 张），未写入"}` 退出 1。

## 验证

- `python3 -m py_compile scripts/*.py` → OK。
- `python3 -m unittest discover -s tests -p 'test_*.py'` → 346 项全部 OK（含新增 `tests/code-figure` 24 项）。
- `python3 tests/smoke/run_smoke.py` → 7 步全 OK，`SMOKE OK`。

## 踩坑与修复

1. drawio-skill 的 `ir_to_graph` 只透传顶层 `group`，不透传 `groupLabel`，只写 `properties.group` 时容器标题显示成 group id → 设计图 spec 直接把 `groups` 的 label 写进顶层 `group`/`groupLabel`。
2. drawio 自动布局对单链只排一行/一列（6 节点 TB 得到 214×694、LR 得到 1440×142 扁条）→ 先试建量包围盒自动改 LR + 「图过扁」告警；选型口径引导单链走 archify/graphviz。
3. `tests/code_figure/` 目录名与 `scripts/code_figure.py` 在 `sys.path` 上撞名（`'code_figure' is not a package`）→ 测试目录改名 `tests/code-figure/`（对齐既有 `tests/code-diagram/` 写法）。
4. `/tmp` 符号链接导致 `Path.resolve()` 后的 png 与 cards.json 目录算出 `../../../private/tmp/...` 相对路径 → 统一用 `os.path.abspath` 拼 `image` 相对路径。
5. 本机离线模型在线时冒烟脚本在 `check_cards` 被 `topic_illustration_local_required` 拦下 → 冒烟 `check_cards` 步骤显式 `--allow-local-ai-fallback`（与冒烟「禁用本机模型验证非 AI 降级」的意图一致）。

## 已知边界

- `code_figure` 不处理 `tree`（目录树仍用 `tree_diagram.py` / `card_illustration.py diagram`）；erd/class/dataflow/timeline 走 archify 时需要完整 candidate（本脚本不把紧凑字段翻成这三类的 schema）。
- drawio 设计图的分组是「分层容器」，组内布局仍由 drawio-skill 自动排；不追求手工坐标级美化（要精修用 `.drawio` 在 draw.io 里改后重新导出）。
- 运行副本 `.user_skills/anki-card-generator` 已用 rsync 同步（不含 `.git`/`__pycache__`/`*.apkg`）；`VERSION` 随 v1.25.0 发版一并升级（1.24.0 → 1.25.0）。