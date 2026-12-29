> 分轨参考。两字段批量制卡以 [主流程](../SKILL.md) 为准。下文中直接合并、修改 gen、导入、维护和历史五字段命令只适用于相应的独立任务，不能用于已启用台账的专题。

## 轨道 D：代码工程解读 → 解读笔记 + Anki

给的是**真实业务工程/多模块仓库目录**、诉求是「解读这个项目、业务模块精讲、快速承接二开、技术实现盘点」时走这里。完整方法论（D0–D7、读码路径、拆套阈值、atoms 写法、维护更新）在 **`references/code-interpretation.md`**，执行前读一遍。与轨道 B 的分工：框架教学型、要固定六段式结构的代码走读用 B；业务工程的模块/链路/数据/接口/坑与可维护解读笔记用 D。

**解读范围不止业务链路**：固定覆盖六段生命周期——① 目录结构与职责（含图）② 环境搭建要求 ③ 开发与调试 ④ 构建与部署 ⑤ 测试与验收 ⑥ 变更维护；每段 3–8 张卡，见 `references/code-interpretation.md` 的 D1.2。

最小流程：

```bash
# 1) 侦察：构建形态、模块规模、接口/表/任务/页面线索 + 目录骨架 + 构建/测试/部署/端口线索
python3 $SKILL_DIR/scripts/code_scan.py --root /path/to/repo --theme "<主题>"
#    默认产物在 <root>/anki/<主题>/gen/code-map.{json,md}，可用 --out 改
#    工作空间根下套着示例工程时：--only "模块A,模块B,scripts,docs" 只扫本次交付范围

# 2) 生成解读笔记骨架（business 默认；另有 tech/inventory）
python3 $SKILL_DIR/scripts/interpret_init.py --root /path/to/repo --theme "<主题>" \
  --mode business --code-map <主题目录>/gen/code-map.json
#    已存在的笔记默认保留，--force 才重写；使用说明.md 永不覆盖
#    骨架含：目录结构与职责、环境搭建/构建/部署、开发与调试、工程生命周期管理

# 2.5) 目录结构图：重点模块展开两层，节点 ≤12
python3 $SKILL_DIR/scripts/tree_diagram.py --from-dir /path/to/repo --depth 2 \
  --expand "模块A,模块B" --out <主题目录>/figs/目录结构.png --mermaid

# 2.6) 代码架构 / UML / 逻辑图（读码后按维度选 2–3 张，spec 从 tests/code_diagram/specs 改写）
#     code-map.json 的 symbols/relations 给类图候选，apis/entities 给时序/ER 线索（正则启发，需复核）
python3 $SKILL_DIR/scripts/code_diagram.py --spec <主题目录>/figs/arch.json \
  --out <主题目录>/figs/架构.png
python3 $SKILL_DIR/scripts/code_diagram.py --spec <主题目录>/figs/seq.json \
  --out <主题目录>/figs/下单时序.png --attach <主题目录>/gen/cards.json \
  --cards 4,8 --caption "看同步调用、返回与事务边界"
#     六类：architecture/class/sequence/flow/er/state；选型与字段见 references/code-diagrams.md

# 3) 沿 Controller→Service→Mapper、前端路由→API 读码，补「解读笔记/」，结论带 file:line；
#    环境/调试/部署/测试四段要给可执行命令与成功标志，不能只写概念；
#    有目录/章节的笔记用 chapters 检测，模块大（est≥10/loc≥3000/接口≥12）建议子牌组，
#    总量 >80 或多业务域建议拆多套；拆法先与用户确认。

# 4) 解读笔记作为 chunks 来源（--out 传 <主题目录>/ingest；脚本直接把 chunks.json 写在 --out 下）；
#    在 plan/atoms/ 写原子（source/refs 指向真实代码），merge 的 --out 传主题目录（自动写 gen/cards.json）
python3 $SKILL_DIR/scripts/ingest_source.py --in <主题目录>/解读笔记 --out <主题目录>/ingest
python3 $SKILL_DIR/scripts/plan_cards.py merge \
  --chunks <主题目录>/ingest/chunks.json --atoms <主题目录>/plan/atoms/*.json \
  --out <主题目录> --deck "<父牌组>" --deck-id <id_alloc 分配> \
  --style paper --subdeck none   # 有清晰章节且用户同意时用 chapter

# 5) 校验（含代码溯源/模块覆盖）→ 出包/验证/预览，同 A5–A6
python3 $SKILL_DIR/scripts/check_cards.py --cards <主题目录>/gen/cards.json \
  --chunks <主题目录>/ingest/chunks.json \
  --code-root /path/to/repo --code-map <主题目录>/gen/code-map.json
```

注意：

- 自动扫描只填**事实线索**（路径、接口、表名、行数、目录职责）；业务规则、状态机、异常分支、端口用途必须读码/看配置确认，不确定写「待确认（file:line）」，禁止类名机翻。
- 目录职责标签是**目录名启发式**（如含 `vue/web` 归前端、含 `component/service/api` 归后端），跨命名约定的工程要人工纠正后再写「每个目录负责什么」。
- 生命周期四段（环境/调试/部署/测试）优先写**判断方法与可复现命令**；具体端口、版本要标出处，换环境会漂。
- 每个关键结论/卡背面标代码出处；`source` 可写 `相对路径:行号`，`refs` 可给 `{path,line_start,line_end,symbol}`，merge 会透传进 `cards.json`。
- **有界面就配截图，别只给文字**：页面 12–18 张（核心链路 + 有状态差异的页），关键页面/流程卡用「截图 + 成对 `file:line` 实现说明」；每次专题至少 1 条笔记带 专题总结图（`card_illustration.py topic` 默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回（`image_origin=self`、`image_scope=topic`；显式 `--ai-backend online` 才走公网 AI 生成 1 张/专题（缺省/auto 本机可用优先本机 ai_local），单卡禁止 AI））；其余配图按需，不是每张卡都必须有图（`references/topic-illustrations.md`）；截图统一用 `page_shots.py`（spec 记录 baseline 路由与各页前置状态，可复现）。用户说「效果截图 + 核心代码解读 + 实现方式」时，这三样必须在同一张卡的背面闭合，只贴图不给代码等价于没解读。
- **必写一类「UI 声明 vs 代码执行」卡**：原型里常见的「P2 不可签署」「四项校验全过才可执行」往往只是文案或静态 ✓，代码里并无拦截；每条缺口一张卡，写清 UI 声称 / 实际判据（`file:line`）/ 后果。这类卡比再补两个页面更能说明你读懂了。
- 大仓一期只做 3–6 个核心模块、45–80 张卡；每模块 12–20 张，过小模块并入总览。
- **代码图按维度选、不硬凑**：架构总览用 `architecture`、类族用 `class`、调用链用 `sequence`、分支校验用 `flow`、表关系用 `er`、状态迁移用 `state`；一份模块精讲配 2–3 张即可（架构 + 结构 + 行为），一图最多挂 3 卡。spec 字段与坑表见 `references/code-diagrams.md`，样例在 `tests/code_diagram/specs/`。`code_scan` 的 `symbols/relations` 只是类图候选，字段类型与业务含义必须读码确认。
- 产物默认落 `<代码根>/anki/<主题>/`；在 anki 笔记仓库内则落 `10-牌组/<分类>/`（分类按 SKILL.md「先定笔记分类」确定：用户指定优先；未说明时自定并告知用户或先问用户，自定可参考 `06-业务与解决方案`），并写 `使用说明.md`（结构、口径、学习顺序、更新命令）。
- 新专题用 `python3 $SKILL_DIR/scripts/id_alloc.py --root <牌组根> [--subs N]` 分配/校验 deck_id 段，避免复制旧 `deck.json` 撞号；该脚本只读不改。

## 轨道 E：技能工程解读 → 解读笔记 + Anki

给的是 **skills 仓库 / 技能平台 / Agent 方法库**（根下有 `skills/*/SKILL.md`，可能还有 `commands/agents/rules/knowledge/scripts/bin/`），诉求是「解读这套技能工程、盘点技能包、讲清安装与路由、出 Anki」时走这里。完整方法论（E0–E7）在 **`references/skill-interpretation.md`**，执行前读一遍。与轨道 D 的分工：业务代码怎么跑用 D；AI 工作方法怎么被组织、安装、路由、约束、演进用 E。

最小流程：

```bash
# 1) 侦察：技能清单/frontmatter/包漂移/CLI 双实现/IDE 目标/供应链风险
python3 $SKILL_DIR/scripts/skill_scan.py --root /path/to/skill-repo \
  --theme "<主题>" --out <主题目录>/gen
#    产物：gen/skill-map.json（机器可读）+ skill-map.md（人读总表）

# 2) 按六维写解读笔记：定位分层 / 资产结构 / 包与安装 / 生命周期 /
#    技能规范 / 治理与供应链；数量一律引用 skill-map 的 summary，并写生成时间

# 3) 图：分层架构 + 生命周期/部署/路由（code_diagram 的 architecture/sequence/flow）
python3 $SKILL_DIR/scripts/code_diagram.py --spec <主题目录>/figs/arch.json \
  --out <主题目录>/figs/架构分层.png
python3 $SKILL_DIR/scripts/code_diagram.py --spec <主题目录>/figs/seq.json \
  --out <主题目录>/figs/安装时序.png --attach <主题目录>/gen/cards.json \
  --cards 12,15 --caption "看安装脚本删旧目录、复制技能、写状态文件的顺序"

# 4) 笔记 → chunks → atoms → merge，同轨道 D
python3 $SKILL_DIR/scripts/ingest_source.py --in <主题目录>/解读笔记 --out <主题目录>/ingest
python3 $SKILL_DIR/scripts/plan_cards.py merge \
  --chunks <主题目录>/ingest/chunks.json --atoms <主题目录>/plan/atoms/*.json \
  --out <主题目录> --deck "<父牌组>" --deck-id <id_alloc 分配> \
  --style paper --subdeck chapter
```

注意：

- **不要逐技能出卡**。技能超过 40 个时，正文按平台维度出 45–60 张，技能明细放附录表；只给「入口技能 / 生成型技能 / 只读子技能」各一个代表做深卡。
- `skill_scan` 是正则/启发式：`description_len`、`unlisted_skills`、`risks` 都是线索；写卡前回读 `config/products.yaml`、`scripts/bin/eai-zwbg`、`skills/*/SKILL.md` 确认，禁止把扫描结论直接当事实。
- 数字卡只留治理含义（如「77 个技能只有 61 个入包」）；不要为「有 5 个命令」单独出卡。所有数量以本次 `skill-map.json` 为准，换版本后重跑，不沿用旧总结。
- 命令卡写**可执行命令 + 成功标志 + 产物落点**；风险卡写**证据文件:行号 + 影响 + 建议**，不写「存在安全风险」这类空话。
- 技能名、命令名、配置键保留英文；解释、结论用简体中文。技能工程的「类图」通常不重要，优先架构/时序/流程，不要为凑 UML 画没有信息量的类图。

### D-1 单文件应用（一个 html：样式 + 内联库 + 应用脚本）

演示/单页工程常把 CSS、压缩库（Three.js / ECharts）和应用脚本都塞进一个 `index.html`，目录扫描会得出「0 模块、0 页面」。这类工程加 `--single-file`：

```bash
python3 $SKILL_DIR/scripts/code_scan.py --root <工程目录> --theme "<主题>" --single-file
```

- 自动识别 `<style>/<script>` 分区；内联压缩库（库 banner 命中，或「单行极长 + 均行极长」）标 `vendored`，**不计行数、不出卡**——别把压缩库当业务代码讲。
- 抓 `ROUTES.x = {` / `ROUTES['x-y'] = {` 建页面清单、`const X = {` 建状态/配置对象表、顶层函数与 UI 工具函数清单、`DOMContentLoaded` / `hashchange` 启动钩子。
- 卡与章节按「分区 → 路由 → 状态 → 组件 → 业务链路」组织：26 个页面不等于 26 张卡，讲注册方式、渲染契约、权限判定，样板链路走通 1–2 条。
- 这类工程通常零构建、零接口、内存态，六段生命周期改写成：分区 / 依赖与 CDN / 本地打开与调试 / 静态发布 / 烟雾清单 / 二开落点。
