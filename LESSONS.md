# LESSONS.md — 踩坑复盘与已固化检查（仅现行有效规则）

每条格式：`## YYYY-MM-DD · 标题`，正文四项：现象 / 根因 / 规则（下次怎么做）/ 已固化为检查。
新增条目追加在文末；能变成断言的就补进 `tests/`，不要只写在文档里。

**现行与归档分离**：本文件正文只保留当前仍有效的规则与教训。被后续口径取代的旧条目移入 [历史复盘归档](references/lessons-archive.md)（标注具体废止范围与现行替代），不在现行正文里保留会误导执行的旧「规则」；下表仅作去向索引，**切勿按索引描述的旧口径操作**。

## 已归档条目索引（仅登记去向；废止范围与现行替代见归档文件内逐条标注，勿照历史规则执行）

以下 4 条因口径被后续版本取代，已移入 [references/lessons-archive.md](references/lessons-archive.md)：
- 2026-12-20 · 逐卡主题配图：正面不剧透，离线要有兜底（仅防剧透原则仍有效，配图比例与旧 spec 流程已废止）
- 2026-12-20 · 专题必做图只认 AI 绘制的专题总结图（公网 AI 必做口径已废止）
- 2026-12-25 · 配图从「AI 文生图必做」切到「本地非 AI 默认」（默认本地 self 自绘口径已被 poster 默认取代）
- 2026-12-28 · 专题总结图默认命令绕过本机 AI 路由（只认显式 --provider ai）（默认 auto 路由结论已被 poster 默认取代；「测不传参默认形态」原则仍有效）

---

## 现行规则速查表（改前速扫；括号内日期=正文）

- **制卡**：`ingest_source --out` 直写 `<dir>/chunks.json`（`{"chunks":[…]}`）；写卡规则放 `writing-rules.md` 不按批内嵌（12-16/17/25）
- **分类**：未说明时自定并告知或询问，禁默认/留空/「未分类」；一级归属 ≠ 卡面 `category`（12-29/30）
- **卡面**：代码块保持单行内横滑防裁字；行号滑走会露填空答案；可选空字段落盘、填空 Extra 空要卡检；空 `<details>` 出空箭头（12-14/18/25）
- **配图**：poster 默认 Chrome；公网 AI 仅专题 ≤1 张、单卡禁；本地生图带文字必乱码走排字；`--no-local-ai` 硬禁本机模型（12-25/28/30/31）
- **页面卡**：跑不起来走 `page_mock` 复刻，退结构图被拦；布尔/绑定属性与 JSX 三失真；循环引用/无样式背景图要证据链闭环（12-26/28/29）
- **审核交付**：review 关联硬问题、禁批量 pass；重出包受台账/freeze 约束；atoms 备份 glob 不并入卡（12-18/25/28/29）
- **导入**：导入成功 ≠ 服务端收到，核对 `usn=-1`（12-21）
- **发版**：`VERSION` 与 tag 一致；tag/Release 不可变；打包只取 git 已跟踪文件，索引与文档同提交（12-17/30）
- **运行副本**：仓库改完走 `update_skill.py` 升级；快照「无消息」提交会覆盖口径（12-15）
- **ID**：父牌组 ID 由 `id_policy.py` 分配，禁硬编码 `1800000000201`；merge 成功路径不写 stderr（12-30）
- **门禁**：SKILL.md ≤10KB；卡检不实时 probe 服务（认 manifest/策略证据）；文档索引/断链/命令参数自动检查（12-30/31）
- **架构**：五组边界 + AST 门禁防反向依赖；分组 ≠ 流程归属；解耦不等于拆技能（12-30）
- **脚本**：写真库必须 argparse + `--dry-run` 且不藏 `--yes` 后；排版测试区分 CSS 注释与生效规则（12-18/25/30）
- **环境**：Chrome GPU 沙箱失败阻塞回归；并行共用 ComfyUI 会互杀任务（12-26/28）

## 现行有效条目（正文）

## 2026-12-14 · 代码块横滑被 `pre-wrap` 裁字

- 现象：手机端代码块不能横滑，长行被裁掉；`styles/_align.css` 里 `pre.code` 命中 `white-space: pre-wrap !important` 与 `overflow-x: hidden !important`。
- 根因：`_align.css` 的代码块规则被改回旧口径，覆盖了已发布的单行块内横滑方案。
- 规则：`_align.css` 的 `pre.code` 必须保持单行块内横滑（`white-space: pre`、`overflow-x: auto`），改动后必须跑代码块 CSS 回归；以后再改回 `pre-wrap + overflow-x: hidden` 一律视为回归。
- 已固化为检查：`tests/code/test_code_mobile_css.py`（`test_line_block_gets_intrinsic_width`、`test_no_clipping_rules_in_any_style`）。

## 2026-12-15 · 本地快照"无消息"提交把横滑口径二次覆盖

- 现象：已修复的 `_align.css` 再次出现 `pre-wrap` 口径（提交信息为 "no message"），全量单测 2 项失利。
- 根因：合并/快照覆盖时未跑全量回归，提交也没写改了什么、为什么。
- 规则：任何合并、快照导入、同步前先跑全量 `unittest`；提交信息必须写清「改了什么 / 为什么 / 怎么验证」。
- 已固化为检查：自动化流水线的确定性校验门（`py_compile` + 全量 `unittest` + 冒烟脚本），未过门不产出可合并分支。

## 2026-12-15 · 仓库改了但运行副本没同步

- 现象：仓库里 `_align.css` 已是横滑版，用户端手机仍滑不动。
- 根因：技能实际运行的是 `.user_skills/anki-card-generator` 副本，改仓库后没有 rsync 过去。
- 规则：仓库合并后必须同步到运行副本（先备份再同步，同步后做 `py_compile` + `SKILL.md` 存在性 + 抽查样式口径），同步失败要能回滚。
- 已固化为检查：`autodev approve` 的 sync 步骤（备份 → rsync → post_check，失败自动回滚 git 与运行副本）。

## 2026-12-16 · `ingest_source --out` 不会自动补 `ingest` 子层

- 现象：把主题目录直接传给 `--out`，`chunks.json` 落到主题根下，后续 `plan_cards merge --chunks OUT/ingest/chunks.json` 找不到文件。
- 根因：`--out` 是原样使用的输出目录，脚本不会替你补层。
- 规则：约定 `--out` 传 `<主题>/ingest`；下游命令统一按 `OUT/ingest/chunks.json`、`OUT/gen/cards.json` 取文件。
- 已固化为检查：`tests/smoke/run_smoke.py`（按该目录约定走完整链路）。

## 2026-12-17 · 把 `chunks.json` 当纯列表 / 纯字典键取 id

- 现象：冒烟脚本首版 `chunks.keys()` 取到的是 `version/generated_at/files/chunks`，chunk id 全部对不上，`plan_cards merge` 产 0 张卡后报 `ZeroDivisionError`。
- 根因：没有先读文件真实结构就写读取代码。`chunks.json` 形如 `{"version":1,"chunks":[{"id":"S-0001",...}]}`。
- 规则：写脚本/测试读 JSON 前先 `json.load` 打印结构与键名；atoms 的 `chunk_id` 必须取自 `chunks[].id`；`atoms` 文件形如 `{"atoms":[...]}`。
- 已固化为检查：`tests/smoke/run_smoke.py`（从 `chunks["chunks"]` 动态取 id 并逐条回填）。

## 2026-12-17 · 文档里的路径表述会过期

- 现象：`SKILL.md` 中权威仓库路径仍写着 `~/我的待办/Soft/anki笔记`，而重内容已外置到 `/Volumes/SanDis1TB/anki笔记/`。
- 根因：目录迁移后没有全局扫一遍文档里的路径口径；路径类文字没有任何检查兜底。
- 规则：文档里写路径前先 `ls` 验证；迁移目录后检索全部 `md/scripts` 里的旧路径；夜间巡检固定扫描路径漂移。
- 已固化为检查：autodev nightly 提示词第 2 步（文档漂移扫描）；待补一条 tests 级路径断言。

## 2026-12-17 · 发版要求 `VERSION` 与 tag 一致

- 现象/约束：`release.yml` 校验 `VERSION` 与推送的 tag `vX.Y.Z` 必须一致，不一致不发版。
- 规则：发版顺序固定为：更新 `docs/技能升级说明-*.md` 与索引 → 改 `VERSION` → 提交 → 推主远端 → 打 tag → 只推 github 远端 tag 触发 `release.yml`；先用 `release --dry-run --version X.Y.Z` 预演。
- 已固化为检查：`autodev run <project> release --version X.Y.Z --dry-run` 的只读检查清单。

## 2026-12-18 · 误导入、来源冲突与累计交付

- 现象：预演可能执行导入，同名 README 来源互相覆盖，同题异答和无效卡被静默丢弃，缺图时覆盖旧包。
- 根因：只在同步样式时判断 dry-run，按短文件名生成来源键，合并时只比较正面，写包后才检查媒体。
- 规则：只读分支先返回，重名来源使用路径区分，冲突全部进入待处理。发布前核对证据、实际 GUID 与路由，暂存全部文件再替换。补交保留合格卡和媒体快照。
- 已固化为检查：`tests/code/test_page_evidence.py` 的 DeliveryTests 覆盖无副作用、来源冲突、数字依据、逐项隔离、两轮补交和替换失败恢复。

## 2026-12-18 · 代码行号在短行结束处滑走，填空预览露出答案

- 现象：横滑到底时短行行号消失，填空正面直接显示答案，句中小数被拆为列表。
- 根因：sticky 行号受所在短行宽度限制，预览使用派生 front，编号识别没有区分数字边界。
- 规则：代码内层按最长行撑宽，填空只从 Text 展开，正反面及预览共用模板，数字按真实列表位置识别。
- 已固化为检查：`scripts/style_matrix.py --patch` 在临时副本测量滚动前后的行号位置和正反面；DeliveryTests 另测小数、版本、IP、内联 HTML 与五主题填空。

## 2026-12-18 · 共享排版测试误把 CSS 注释当作生效规则

- 现象：独立样式补丁通过浏览器矩阵，应用补丁后的整套回归却要求出现 `pre-wrap`。
- 根因：原测试只搜索字符串，命中的是旧注释，实际代码要求保持单行横滑。
- 规则：校验共享段与当前文件逐字一致，并确认实际单行声明。浏览器矩阵同时运行代码样式及版本替换检查。
- 已固化为检查：`tests/code/test_inline_code.py` 的 `test_rebase_replaces_old_block` 和 `scripts/style_matrix.py --patch`。

## 2026-12-21 · 导入成功不等于同步到服务端

- 现象：`anki_import.py` 导入并校验成功后，本机牌组已有新卡，但 AnkiWeb 端没有；脚本从未触发同步，退出码仍是 0。
- 根因：把 `importPackage` 成功当成交付完成，缺少「同步」步骤和「服务端已收到」的判定口径。
- 规则：客户端导入校验通过后默认调用 AnkiConnect `sync`（含媒体），并用本地只读状态确认本牌组 `notes.usn = -1` 归零；同步失败退出码 6 并给出处置提示；离线导入用 `--no-sync`，存量未同步用 `--sync-only`。
- 已固化为检查：`tests/anki_sync/test_anki_import_sync.py`（mock AnkiConnect + 临时 SQLite，覆盖同步归零成功、返回成功但仍余留判失败、认证/超限/检查数据库/全量同步/超时提示、导入默认同步与 `--no-sync` 跳过）。

## 2026-12-25 · 把共享写卡规则按批内嵌导致拆点 Token 随批数线性膨胀

- 现象：切 10 批时 `PROMPT_RULES`（约 40 行规则与配图说教）在 10 个 `part-XX.md` 各写一遍，另附 `候选锚点` 和每来源最多 60 条图片清单，同一来源多批还重复列同一批图；实测非原文开销 23,490 估算 token。
- 根因：把「每次会话都要给 Agent 的提示词」当成「每个分片文件都必须内嵌的自包含文本」，忽略了同一 Agent 在同一专题内可共享一次规则文件。
- 规则：默认每次 split 只写一次 `plan/writing-rules.md` 与 `plan/brief.md`，批次 `part-XX.md` 只放精简批次头 + 原文 + 按需精简图片清单；外部自包含流程需旧格式时显式加 `--inline-rules`。
- 已固化为检查：`tests/code/test_token_budget.py`（10 批对比非原文开销节省 ≥60%、含原文总输入 ≥30%，并验证 `--inline-rules` 回退与 `brief.md` 排除过期批次）。

## 2026-12-25 · 审核包为每张卡重复附原文与 Agent 报错整段 traceback

- 现象：`review/tasks.json` 在多卡共享长 chunk 时反复嵌入完整 `evidence`；缺专题图等全局错误通过未捕获 ValueError 输出几十行 traceback，提示还让 Agent 去对尚不存在的 `gen/cards.json` 跑 `attach --cards`，引发失败重试循环。
- 根因：把机器归档格式（完整证据快照）直接当作 Agent 阅读界面；命令行入口未把业务异常格式化为短文本；文档没区分「首次 prepare 前 atoms」与「旧式独立 merge 后 gen/cards.json」两个阶段。
- 规则：Agent 默认读去重后的 `review/review-packet.json`（共享原文一份、`evidence_ids` 引用、16 位唯一前缀指纹）与 `review/brief.md`；`tasks.json` 保留兼容；专题图在 prepare 前用 `topic --atoms` + `attach --spec` 写回 atoms，已传 `--spec` 的 attach 自动从 `spec.target` 推断目标；命令行 `ValueError` 只输出单行 JSON 到 stderr。
- 已固化为检查：`tests/code/test_token_budget.py`（审核包节省 ≥50%、短指纹唯一性/<16 位拒绝/原文改动失效、attach 只传 `--spec` 对 atoms/cards 写回、子进程 stderr 无 Traceback、退出码 1 与 16 位指纹发布全闭环）；原 `DeliveryTests` 验证完整指纹兼容。

## 2026-12-25 · atoms 目录内的配图备份被默认 glob 当正式卡片合并

- 现象：`card_illustration attach` 在 `plan/atoms/` 旁生成 `*.before-illustration.json`，在无 `split-index.json` 且未显式传 `--atoms` 时，delivery 默认 `*.json` 会把备份一起 merge，造成同 `point_id` 重复、卡片进 pending。
- 根因：备份命名以 `.json` 结尾且与正式 atoms 同目录，默认通配没排除备份后缀。
- 规则：`delivery.merge()` 自己展开 `plan/atoms/*.json` 时排除 `.before-illustration.json`；有备份文件存在也绝不能混入合并。
- 已固化为检查：`tests/code/test_token_budget.py` 的端到端测试在 `plan/atoms` 放置备份文件后执行 prepare/publish，断言合并结果只含 2 个真实 `point_id`。

## 2026-12-25 · CSS 选择器扩展导致精确字符串匹配测试误判

- 现象：基线单测 `test_generic_pre_keeps_single_line` 失败，但 paper 样式里的通用 `pre` 规则确实保留了 `white-space: pre` 与 `overflow-x: auto`。
- 根因：测试用 `\.card pre, \.a pre, \.back pre\s*\{` 精确匹配三个选择器组成的串，样式后续扩展为 `.card pre, .a pre, .back pre, .q pre, .front pre, pre` 后匹配不到。
- 规则：校验 CSS 属性时按规则块解析选择器集合（逗号拆分后包含目标选择器即可），不绑定选择器的书写顺序与完整列表；不要为了过测试去删有效样式或放宽属性断言。
- 已固化为检查：`tests/code/test_code_mobile_css.py` 的 `test_generic_pre_keeps_single_line` 改为选择器集合匹配并逐个断言属性。

## 2026-12-25 · 非 AI 绘图后端实测踩坑（draw.io / archify）

- 现象：① draw.io XML 属性值里写 `<br/>` 报 `not well-formed (invalid token)`；② 边 `source/target` 指向不存在的 vertex id 时 draw.io 不报错但静默丢线；③ archify `export-svg` 报 `[output/meta-extension]` 退出，输出的 SVG 含 CSS 变量用 `rsvg-convert` 转 PNG 全黑丢字；④ archify `visual-check` 整页截图自带工具栏和节点索引，不能直接挂卡；⑤ 旧副本 `~/.agents/skills/archify` 等没有 `export-svg`，会打印 usage 退出码 2。
- 根因：draw.io 属性是转义后的 HTML 文本；archify 的候选渲染入口校验 `meta.output` 必须 `.html`，且样式靠浏览器解析 CSS 变量；多个安装副本版本不一致。
- 规则：`diagram_render._esc` 先 `html.escape(quote=True)` 再把换行替换成 `&lt;br/&gt;`；生成 XML 后用 `validate_drawio_xml` 校验边引用与根节点；archify 只选含 `export-svg` 的副本（`find_archify`），`export-svg` 出 SVG 后用极简 `.wrap` HTML + 无头 Chrome 截图并裁剪留白，禁用 `rsvg-convert` 与 `visual-check` 整页图。
- 已固化为检查：`tests/code/test_non_ai_illustration.py`（drawio 专题图 `.drawio` 源文件经 `validate_drawio_xml` 零错误；archify workflow 端到端真实出图并写回单卡）。

## 2026-12-25 · 卡背来源包在空 `<details>` 里导致空箭头/空白虚线块

- 现象：Anki 卡背信息条出现一行空的 ▶ 与上下两条虚线（截图反馈），点开无内容；来源文字另起一行。
- 根因：`meta_html()` 把来源包进 `<details class="source"><summary><span class="src">来源：…</span></summary></details>`，details 内没有任何可展开内容；旧版 paper CSS 中 `.meta span{display:block}` 把 `.src` 挤到下一行，`.src/.source` 又套用了页脚虚线样式。
- 规则：信息条来源直接输出 `<span class="src">来源：…</span>`（源码 `source` strip 后为空则不输出）；paper CSS 保留对旧包空 details 的兼容（去边距/边框 + 隐藏折叠箭头），避免旧笔记继续显示空块；已出包的旧专题需刷新笔记类型 CSS 或重发重导才能生效。
- 已固化为检查：`tests/cards/test_meta_source_render.py`（meta_html 不含 `<details>`、空白 source 不输出、prepare 后的背面无 details、paper CSS 含旧包兼容与箭头隐藏规则）。

## 2026-12-25 · 可选空字段一律落盘 + 填空 Extra 为空无卡检

- 现象：批量抽查 171（140 张）/172（47 张）cards.json，`concept`/`links`/`tags` 100% 空、无图卡 `image`/`image_caption` 写空串、顶层 `category` 为空串，看起来像字段缺失；171 的 `summary` 140/140 为空；填空卡 `extra` 为空时卡检不报问题，卡背只剩页脚。
- 根因：`plan_cards.build_card` 对可选字段统一用 `or ""`/`or []` 写占位值；`check_cards` 只校验 QA 的 front/back，没有校验 cloze 的 extra，也没有空字段分布统计；写卡规则里「可空/按需」没有说清楚不留占位。
- 规则：可选字段（summary/concept/links/tags/image/image_caption）有值才落盘，空串/空数组不写；顶层 category 未指定时用出现最多的卡片分类回填；填空卡 `extra` 不允许为空；`quality.json["empty_fields"]` 与 `review/brief.md` 输出空字段分布（空数/总数）；写卡规则写明「没有就不写，不用空串占位」。
- 已固化为检查：`tests/cards/test_empty_fields.py`（build_card 省略空可选字段、保留真实值、cloze 空 extra 报 `empty_extra`、`empty_fields` 分布统计）。

## 2026-12-25 · 配图 AI 配额外溢到单卡（每专题 1 张专题总结图）

- 现象：v1.16.0 虽默认本地绘图，但 `card_illustration.py spec --point-id` 与文档里「确需 AI 才用 spec → 出图 → attach」的旧引导仍在，单卡可以继续走 AI；历史 80 余个专题中有 60 个 `cards.json` 含 `image_origin=ai`，多的一个专题 12 张，积分持续消耗。
- 根因：AI 只有「显式可选」入口而没有配额与作用域硬约束；`attach --origin` 默认值仍是 `ai`；卡检只统计 `image_origins`，不区分专题/单卡、不检查专题 AI 数量。
- 规则：AI 绘图每专题最多 1 张，且只允许 `image_scope=topic` 的专题总结图；唯一出口是显式 `topic --provider ai`（已有专题图未 `--force` 不重复消耗）；单卡配图一律 0 积分本地/原文图（`diagram`/`render --provider drawio/Pillow`/`book`/`web`/`code`）；`spec` 停用，`attach` 拒绝写回单卡 AI；`config.json` 的 `illustration` 段声明策略；卡检对非专题 AI 图、超配额、`ai_policy=off` 禁用三类硬错，旧专题用 `--allow-legacy-ai` 显式降级。
- 已固化为检查：`tests/cards/test_ai_image_policy.py`（非专题 AI 报 `ai_image_non_topic`、2 张专题 AI 报 `ai_image_over_budget`、1 张专题 AI + 本地图通过、`--allow-legacy-ai` 降 warning、`attach` 拒绝单卡 AI/允许专题 AI、`spec` 报错、brief 含配图来源行、delivery 透传策略）。

## 2026-12-25 · 样式矩阵沿用旧来源结构，夜间遗漏编号与徽标

- 现象：新来源已输出完整 `.meta .src`，矩阵仍要求 6 个 `details.source`；paper 夜间编号/导语沿用浅色棕色，分层徽标对比度不足；直接全主题验收不便单独试选定的样式。
- 根因：验收断言绑定旧折叠 DOM；夜间只给根节点加类，未覆盖 `.card.nightMode`；新增文本角色没有进入深浅色检查。
- 规则：来源按 `.meta .src` 的数量与完整文本验收，同时兼容旧 details；根与卡面同步切换夜间类；编号、导语、徽标与代码行号必须一起测对比度。受保护样式只在临时副本应用补丁，允许指定补丁文件及主题，不改原仓库。
- 已固化为检查：`tests/cards/test_meta_source_render.py` 新增 9 项补丁与矩阵入口回归；`scripts/style_matrix.py --patch-file references/paper-reading-c.patch --themes paper` 覆盖五个宽度、六种题型、正反面和深浅模式，共 120 个卡面，来源完整、代码横滑及最低普通文本对比度均通过。

## 2026-12-26 · macOS Chrome CLI 的 GPU 沙箱初始化失败阻塞全量回归

- 现象：archify 的 export-svg 成功，但 Chrome CLI 截图报 GPU process isn't usable；仅增加临时 profile 或在进程内运行 GPU 仍可能超时。
- 根因：SVG 生成与浏览器截图是两个不同的后端阶段，旧实现只走 CLI；本机已有可用的 Playwright 离线浏览器驱动却未被复用。
- 规则：有 Playwright 时优先驱动已安装的本机 Chrome，阻断 HTTP/HTTPS、等待字体和图片后只截 `.wrap` 画布，失败保持硬错误并关闭浏览器。没有 Playwright 时保持 CLI，使用临时 profile，不碰日用浏览器配置，不联网安装依赖。
- 已固化为检查：`tests/code/test_non_ai_illustration.py` 新增 3 项离线截图回归（本机浏览器与网络阻断、异常关闭、无依赖 CLI 与临时 profile 清理）；真实 archify workflow 回归及全量 191 项测试全部通过。

## 2026-12-26 · 页面跑不起来就退回结构图，页面卡缺「样子」证据

- 现象：`nqt-study` 这类全栈多端工程（Web/H5/微信小程序/Android/iOS）依赖私服 Nexus/npm/Pod 或原生宿主，本机起不来；按旧 D2.2 规则只能画结构图/流程图，讲具体页面的卡片没有页面图，读者对不上「他说的那个页面」。
- 根因：截图能力只覆盖「单文件 HTML + 全局 S + go() 路由」的 `page_shots.py`；`code_scan` 只把 `.vue/.wxml` 记为页面，识别不到 Android layout / iOS XIB 与所属 Activity/VC；配图来源也没有区分「真实运行截图」与「按源码画的静态复刻」，容易来源误导。
- 规则：两条路径分工固定——页面能在本机真实运行就 `page_shots.py` 实拍（`page_live`，图注「页面实拍：」开头）；缺私服依赖/后端/设备宿主就用 `page_replica.py` 按源码证据做**静态复刻**（`page_mock`，图注「页面复刻（静态）：」开头，图顶部固定「页面静态复刻（非真机）· 依据源码绘制」标识条）。**不能把静态复刻冒充真实运行截图**（图注/正文/`image_origin` 三处一致，禁写实拍/真机截图/运行截图）；**前端页面卡片不能只给结构图**，流程固定为：侦察页面 → 填 `plan/pages.json` → 能跑实拍/不能跑静态复刻 → 看 `_contact-sheet.jpg` 逐张核对 → 写页面卡。
- 静态复刻红线：HTML 自包含离线（无脚本/CDN/外链字体/远程图，浏览器层阻断 HTTP(S)）；每页填源码文件+行号，画面文案必须能在这些行区间找到，示例数据只能走 `sample_texts` 并进报告单列；空白页/文件缺失/文案对不上/截图失败硬报错，不产图也不写回卡片（落盘与挂卡原子）；报告记录平台、视口、来源哈希、图片哈希、`capture_kind`、示例文案与挂卡，`check_cards.py` 对比清单与报告，缺图/改哈希/来源不一致/静态复刻标成实拍都拦。
- 已固化为检查：`tests/code/test_page_replica.py`（五端渲染尺寸/非空白/无外链/网络阻断、来源文案校验与 sample_texts、截图失败不写卡、静态复刻标实拍/缺图/改哈希/清单报告不一致拦截、旧专题 `--allow-missing-page-shots`、Vue/WXML/Android/iOS 页面扫描与第三方排除）；`nqt-study` 五端 6 图回归产物在 `nqt-study/anki/page-shot-regression-20261226/`。

## 2026-12-28 · AI 绘图接入本机离线模型（ai_local）与旧测试误触真机

- 现象：把 `topic --provider ai` 默认改为 `--ai-backend auto`（本机 ComfyUI 可用就直接生成）后，原有一批「`topic --provider ai` 走公网旧三步」的回归测试在本机会真去拉起 ComfyUI 出图（单张 3 分钟）；另 `test_topic_prompt_summarizes_whole_topic_without_answers` 断言的「专题总结图」「【…】」是旧纸张风 prompt 文案，默认改 GA成都风格模板后不匹配。
- 根因：AI 后端默认值从「总是三步」改成「本机优先」属于行为变更；旧测试没有绑定后端（也没禁本机），默认风格模板替换了旧 prompt 结构。`check_cards` 只认 `ai/self` 会把本机专题图判成缺图；`delivery.review_brief_md` 与 `交付说明.md` 只统计公网 AI。
- 规则：本机离线模型出图用独立 `image_origin=ai_local`（不计公网 AI 配额，但 `ai_policy=off` 一并禁用）；本机不可用才退回旧三步并写 `fallback=local_unavailable`/`ai_backend=online_pending`；单卡本机 AI 图注必须以「AI图：」开头，公网 AI 仍禁单卡。测试旧三步要显式 `--ai-backend online`，跑全量测试可设 `ANKI_LOCAL_IMAGE_DISABLE=1` 防止真机误触；本机后端 `local_image_backend.py` 自包含维护、独立演进（跨技能复用走 CLI 契约，不手工双写）。
- 已固化为检查：`tests/code/test_local_image_backend.py`（probe 可用/缺模型/缺目录/缺 venv/禁用、generate 成功/超时中断/启动失败）、`tests/code/test_card_local_ai.py`（topic auto 直出 ai_local、auto 不可用退回三步、local 不可用退出 1、超时退出 2 不改卡、style/seed 透传、render ai-local、attach ai_local、check_cards `local_ai_images` 与 `ai_policy=off`、brief 行、merge 继承）；全量 280 项 + SMOKE OK。

## 2026-12-28 · 本机 AI 专题图：outline 只对非 AI 生效、英文标签截半、重跑另挑载体卡

- 现象：`topic --provider ai --outline plan/topic-outline.json --force` 出的专题图标题/板块仍是自动聚合结果，卡片标签变成 `Ontolo` / `LLMWik` / `AgentH`；再次 `--force` 时新图挂到了另一张笔记，旧载体卡残留指向已删除旧图的引用。
- 根因：`cmd_topic()` 先构造 AI 提示词，`--outline` 到后面的非 AI 分支才读取，AI 路径从未把 outline 写入 `profile`；`_clip_label(x, 6)` 先删空格再硬切 6 字符，英文技术词必截半；`pick_topic_anchor()` 永远优先「第一条无配图笔记」，不识别已有 `image_scope=topic` 的载体卡。
- 规则：`--outline` 必须在 `cmd_topic()` 入口统一加载并同时作用于标题/指纹/提示词/图注/文件名；英文标签不得按固定字符数拦腰截断，要按词边界保留完整术语；已有专题图时必须优先沿用原载体卡（`existing_topic`），keep 与 `--force` 都不得换卡重复挂专题图。
- 已固化为检查：`tests/code/test_card_local_ai.py` 新增 `test_topic_ai_honors_outline_and_keeps_english_labels`（断言 outline 标题/板块/关键词进入提示词、英文术语完整）与 `test_topic_ai_reuses_existing_topic_anchor`（keep/--force 均保持同一载体卡且第二张卡不被挂图）；`tests/code/test_card_illustration.py` 更新已有专题图选择行为断言；全量 282 项 + SMOKE OK。

## 2026-12-28 · 并行会话共用本机 ComfyUI：先完成者停服务杀掉别人排队的 prompt，丢任务后空等超时

- 现象：多个专题会话同时用本机离线模型出专题图时，A 会话拉起的 ComfyUI 被 B 会话复用提交了第二个 prompt；A 完成后按「只停自己拉起的服务」直接 kill 掉服务，B 的 prompt 还没开始就静默消失，B 只能空等 `/history/<自己的 prompt_id>` 直到超时（900s）才报超时。
- 根因：① `stop_server()` 停服务前不看 `/queue` 是否有别的 prompt 在跑/排队；② `generate()` 轮询只看自己 prompt 的 `/history`，服务重启/队列清空后 prompt 丢失与「还在排队」无法区分，只能等超时；③ 提交瞬间若正好撞上别人停服务会直接 `submit_failed` 不重试。
- 规则：停服务前必须查 `/queue`（`queue_running`/`queue_pending` 非空或查不到都按「忙」跳过，保留服务与 state 文件）；`generate()` 收尾时无论服务是否自己拉起，只要队列空就调用 `stop_server()`（最后完成的会话关灯，队列忙则自动跳过）；轮询时若 prompt 既不在 `/history` 也不在 `/queue` 连续 2 次即判 `prompt_lost`，对 `prompt_lost`/`submit_failed`/`server_lost` 自动用同一 seed 重提一次（`retries=1`），不空等超时。该队列安全口径约束本仓库 `local_image_backend.py`（外部技能的生图脚本自行维护，不手工双写）。
- 已固化为检查：`tests/code/test_local_image_backend.py` 新增 `test_stop_server_skips_when_queue_busy`、`test_stop_server_stops_when_queue_idle`、`test_queue_has_work_true_when_queue_unreachable`、`test_generate_prompt_lost_retries_once`、`test_generate_prompt_lost_without_retry_errors_fast`。

## 2026-12-28 · 前端页面截图可被「纯 HTML 0 候选 / 空清单 + reason / 缺清单」绕过

- 现象：解读纯 HTML 多页站点（jQuery/layui/原生）时，`page_replica.py plan` 给出 0 个候选，清单写空数组加 `reason: 无前端页面` 即可通过卡检；Vue 工程即使 `code-map.json` 里有页面候选，只要不建 `plan/pages.json`，`delivery.py` 也照样放行；静态模拟只能手写 `blocks`，复杂页面失真。
- 根因：① `code_scan.scan_pages` 只扫 `.vue/.jsx/.tsx/.wxml` 与原生 layout/XIB，没有 `.html/.htm` 业务页候选，`frontend_pages` 标记缺失；② `check_cards`/`delivery` 只看「有没有清单」，不核对 `code-map` 的 `page_candidates`，空清单只校验是否有字符串 `reason`；③ `page_replica` 只支持声明式 `blocks`，不复用源码模板与样式。
- 规则：解读前端代码工程页面截图是必含项而非按需配图。`code_scan` 要为纯 HTML 业务页产出 `web/html` 候选并汇报 `frontend_pages{has_pages,candidate_count,by_platform}`（排除挂载壳/打包产物/docs/第三方）；静态网页模拟新增 `source_html` 块，直接读 `.vue`/`.wxml`(+`.wxss`)/`.html`(+内联或 link CSS)/`.jsx` 源码，静态展开指令并离线净化，`data` 字符串值必须进 `sample_texts` 且能在源码行区间找到，不支持的表达式报错并提示改用 `data`/`blocks`；`code-map` 有页面候选时，缺 `plan/pages.json` 报 `page_plan_missing`，空清单（带 reason 也算）报 `page_plan_empty_despite_frontend`，`delivery.py` 同步拒绝，仅 `--allow-missing-page-shots` 降为告警；静态模拟永不冒充实拍。
- 已固化为检查：`tests/code/test_page_replica.py`（HTML 业务页候选与挂载壳/打包产物/docs/第三方排除、Vue/WXML/HTML/JSX 四类 `source_html` 渲染与离线净化、不支持表达式/缺 data/SCSS 报错、data 文案须进 `sample_texts`、端到端 Chrome 渲染挂 `page_mock`、缺计划/空清单/无候选放行/`--allow-missing-page-shots` 放宽、`delivery` 拒绝空清单）；全量 345 项 + `SMOKE OK`（本机 ComfyUI 在线时加 `ANKI_LOCAL_IMAGE_DISABLE=1`）。

## 2026-12-28 · 工程图路由（drawio/archify/graphviz）：分组标题丢 label、单链扁条、测试目录与脚本撞名

- 现象：① 直接写 drawio-skill IR 把 `group` 放进 `properties` 时，生成的 `.drawio` 没有分层容器、即使手写 `groupLabel` 容器标题也显示成 group id（如 `access`）；② drawio-skill 自动布局把 6 节点单链排成一行/一列，TB 出 214×694、LR 导出 1440×142 的「扁条」，字偏小；③ 冒烟在 `check_cards` 报 `topic_illustration_local_required`（本机离线模型恰好在线）；④ `tests/code_figure/` 包被 `scripts/code_figure.py` 在 `sys.path` 上遮蔽，`unittest discover` 报 `'code_figure' is not a package`。
- 根因：① `diagram_ir.ir_to_graph` 只透传顶层 `group` 不透传 `groupLabel`；② dot 分层布局没有「折行」，单链只能一列/一行，导出宽度又按 `--width` 放大，高宽比失控；③ 冒烟本身设了 `ANKI_LOCAL_IMAGE_DISABLE=1` 走非 AI，但 `check_cards` 只看本机模型当前可用与否；④ 测试包名与 `scripts/` 模块同名且测试把 `scripts` 插进 `sys.path`。
- 规则：`code_figure.py` 紧凑设计图 spec 把 `groups[].label` 直接写进 IR 顶层 `group`/`groupLabel`；drawio 自动布局先 TB 试建量包围盒（`drawio_content_size`），高 > 宽×1.8 自动改 LR 并告警，导出仍宽 > 高×6 报「图过扁」，路由口径把单链引向 archify/graphviz；测试目录用连字符 `tests/code-figure/` 避开与脚本同名；图片相对路径用 `os.path.abspath` 不用 `Path.resolve()`（防 `/tmp` 符号链接跑偏）；冒烟 `check_cards` 加 `--allow-local-ai-fallback`。
- 已固化为检查：`tests/code-figure/test_code_figure.py`（设计图 spec → IR 的 group/groupLabel、provenance、kind 别名与非法输入拦阻、方言判定、失败不降级/不落半成品/不改卡、挂卡前缀与越界、真机 drawio/archify/graphviz 渲染与 keep/force、archify 坏 candidate 诊断）；`tests/smoke/run_smoke.py` 增 `code_figure doctor --json` 键断言与 `--allow-local-ai-fallback`；全量 346 项 + `SMOKE OK`。

## 2026-12-28 · 本地生图“带文字就乱码”：专题总结图/海报改走排字合成（AI 只出无文字底图）

- 现象：本机离线模型（Qwen-Image-2.1 Turbo）生图时主标题基本正确，但只要卡片关键词、说明小字、胶囊等多处中文同时出现，就出现错字/缺笔/乱码（批次 195 专题总结图、F10 海报都复现）；把标签缩短到 4 字也只是降低概率，无法根除。
- 根因：扩散模型对中文小字的字形建模弱，文字越多、字号越小越不稳；这是模型能力边界，不是提示词能完全解决的。
- 规则：带多处文字的专题总结图/信息图默认改为**排字合成**——文字、卡片、箭头、图标全部由 HTML/CSS/SVG 精确排版，再由无头 Chrome 2x 截图（本仓库 `scripts/topic_poster.py`，`image_origin=poster`，本仓库自维护、独立演进）。AI 只负责“无文字底图”（`--bg ai`，prompt 明确不要任何文字/字母/数字/水印；失败/`ai_policy=off` 回退纯 CSS 背景并写 warnings）。纯模型路线保留为显式 `--provider ai`；单卡 `render --provider ai-local` 无法排字，提示词限字（除主标题外 ≤3 个 ≤4 字短词、不要小字说明/英文长句/编号圆圈），文字多的单卡优先 `diagram`/`drawio`。排字合成不算 AI 图：`image_origin=poster` 在 `ai_policy=off` 下仍允许，不计公网配额。
- 已固化为检查：`tests/code/test_topic_poster.py`（规格映射、默认 auto 优先 poster 即使本机模型可用也不调用模型、旧 self 自动升级、keep、`--theme dark`、`--bg ai` 策略回退/无文字底图、无 Chrome `poster_unavailable`、防剧透过滤/拒绝、attach、单卡限字、`check_cards` poster 规则与 `typeset_images`、Chrome 真渲染）；旧降级链测试显式 mock `chrome_available=False`；全量 366 项 + `SMOKE OK`。

## 2026-12-28 · 小程序静态复刻严重失真（图丢属性/样式污染/fixed 越界）

- 现象：按 WXML+WXSS 源码直出的 33 张页面复刻图被用户判定「严重失真」：背景图与图标变灰块、卡片按钮错位、缺导航栏、fixed 搜索框压到状态栏上、个别类被撑成红方块。
- 根因：`image` 被替换成无属性的 `<i class="src-img">` 且未改写 `view/text/image` 标签选择器；`BASE_CSS` 声明式块的通用类（`.section/.row/.card`）未隔离覆盖了源码同名类；小程序默认导航栏未生成；`position:fixed` 直接按浏览器视口定位；动态 class 未求值、`==` 未按 JS 宽松相等、内联 rpx 未换算。
- 规则：静态复刻必须按真实渲染保真——图片保留 class/style/mode 并内联本地图、标签选择器同步改名、声明式样式全部 `.decl` 隔离、小程序页面按 `.json` 注入默认导航栏、`fixed` 以 `.src-page` 为包含块；渲染完必须打开 contact sheet 与单页对照源码核对，不能只看「渲染成功」。
- 已固化为检查：`tests/code/test_page_replica.py::TestSourceHtmlFidelity`（7 项），全量 382 tests + 冒烟。

## 2026-12-28 · 宁企通多端大仓实战：code_scan 静默截断 / war 内前端资源淹没 / drawio 大图失序 / archify 超时残留进程

- 现象：在宁企通工作区（17 万文件，APP/H5/web/web-emp/web-sfbsso/web-zwbg-soa/微信小程序）跑技能时：① `code_scan --only …` 输出只剩 4 个模块，`APP / web-emp / web-sfbsso` 凭空消失、`web` 被合并成一个"前端"模块，JSON/MD 无任何提示；② 调大 `--max-files 40000` 仍被 `web/*/src/main/webapp` 的框架 js 吃满；③ `code_figure render` 用 drawio 设计图画 19 节点 6 分组的总体架构图，得到 1440×400 扁条、分组框相互重叠、标签压线，`warnings` 为空；④ 首次 archify 渲染偶发 45s 超时后，下一次 validate 53s、export-svg 再超时——残留 `render-architecture.mjs` 进程 128% CPU 在后台空转；⑤ `--from javascript <Vue src>` 出 1440×36 扁条。
- 根因：① `scan()` 在 `scanned > max_files` 时直接 break，不记录截断，也不核对 `--only` 哪些路径没扫到；② 顶层 `web/` 自己没 pom，`detect_maven_modules` 只认顶层 pom 或根 pom 声明的 modules，`web/*` 全落进一个逻辑模块，其海量 webapp 静态 JS 既把行数/页面数拉偏又最先触顶；③ drawio-skill autolayout 按全局 rank 排节点，不按 `groups` 分块，`_post_resize` 只对"宽>高×6"告警；④ `subprocess.run(timeout=…)` 只杀直接子进程，archify 的 node→无头 Chrome 孙进程不随父进程退出；45s 对 validate+export 各 ~40s 的冷启动余量太小；⑤ drawio javascript 导入不解析 Vue SFC。
- 规则：`code_scan` 用独立 `truncated` 标记（`scanned >= max_files` 即停）并在 JSON/MD/stderr 三处告警，`only_missing` 报告 `--only` 中无产出的路径；`--only` 支持子路径（`web/epoint-web-yst/src/main/java`），war 工程裁掉 `webapp` 只扫 java+resources 与要看的前端子工程；顶层无 pom 但一级子目录有多个 pom 时按 artifactId 拆模块（父目录不再整包成模块），兜底识别也取 artifactId。图路由：drawio 设计图 ≤10–12 节点且 ≤4–6 分组，>12 节点或 ≥11 节点且宽高比 ≥3.2 时 `code_figure` 追加告警引导改 `graphviz architecture` / `archify architecture`；总体架构用 graphviz `layers` 分簇或 archify `architecture`。所有外部绘图子进程统一走 `diagram_render.run_cmd`（`start_new_session=True` + 超时/结束 `os.killpg` 清进程组），archify 超时默认 90s 并支持 `ANKI_ARCHIFY_TIMEOUT`/`ANKI_DRAWIO_TIMEOUT`/`ANKI_CHROME_TIMEOUT`。
- 已固化为检查：`tests/code/test_code_scan_modules.py`（顶层 pom 取 artifactId、嵌套 Maven 拆模块且父目录不重复、嵌套 `--only` 裁掉 webapp 静态资源、`truncated` 标记与 MD 告警、`only_missing`）；`tests/code-figure/test_code_figure.py::LayoutWarnAndProcessTests`（drawio 13 节点/11 节点过扁告警、9 节点小图不告警、`run_cmd` 正常返回、超时后孙进程确已退出、`_env_timeout` 覆盖）；宁企通实测：子路径裁剪后 5.3s 扫完 2617 个 Java 文件 / 1035 接口不截断；drawio 9 节点 4 分组 1440×428 可读；graphviz 13 节点总体架构 1051×593、archify 12 组件 917×446、时序图 1255×615 可读；全量单测 + `SMOKE OK`。

## 2026-12-28 · 重出包被台账拦住 & 旧图沿用（--attach 格式不匹配 / freeze 不刷新媒体）

- 现象：修好渲染后重渲染页面并 `page_replica render --attach gen/cards.json` 挂图，再 `delivery.py publish` 报「历史清单或包已被改动，停止覆盖」；即使绕过，`delivery.freeze` 对已发布卡会沿用旧 `media_snapshot`，新图不会进包。
- 根因：`page_replica.py`/`page_shots.py`/`code_shots.py` 写 `gen/cards.json` 用 `indent=1` 无结尾换行，而 `delivery.py` 规范是 `indent=2` + `\n`，字节级 `cards_hash` 对不上；`freeze` 只要 raw 路径在 `saved` 里就直接复用冻结资产，不比较原文件是否已变。
- 规则：`--attach` 写回 cards.json 必须与 delivery 同格式；已交付专题重渲染同名图片后要能按新内容重新冻结并进入语义审核（原始文件缺失才沿用旧快照）。
- 已固化为检查：`TestSourceHtmlFidelity.test_cards_writer_keeps_delivery_canonical_format`、`test_delivery_freeze_refreshes_changed_image_in_place`。

## 2026-12-28 · 新专题首次 delivery 两处卡点：atoms 备份通配重名丢卡 / prepare 页面门禁与 --cards

- 现象：① `card_illustration topic --atoms "$OUT"/plan/atoms/part-*.json` 写回后，re-merge 卡片数 63→62，专题图那卡消失，`check_cards` 报 `topic_illustration_required`；② 新专题先手工 `plan_cards.py merge` 产出 `gen/cards.json`，再跑 `delivery.py prepare` 报「已有 gen/cards.json，首次迁移须提供 --baseline-apkg」；③ 带 `--code-root/--code-map` 跑 `prepare` 时，即使加了 `--allow-missing-page-shots`，缺 `plan/pages.json` 仍被 `elif is_code: raise` 拦住。
- 根因：① 备份文件命名 `part-01.json.before-illustration.json` 仍匹配 `part-*.json` 通配，与正式原子 `point_id` 重复，merge 去重静默丢一张且专题图卡丢失；② `delivery.baseline` 只把既有 `gen/cards.json` 当历史迁移身份输入；SKILL 第 57 行建议的 `--cards` 在 `delivery.py` argparse 中并未定义（文档与实现不一致）；③ `allow_missing_page_shots` 只作用于 `plan/pages.json` 已存在的分支，缺失分支未放行。
- 规则：atoms 备份放 `plan/atoms-backup/`（不放 `plan/atoms/` 且不以 `.json` 结尾）；新专题首次交付前不要手工 merge 到 `gen/`，把 `gen/code-map.{json,md}` 放好、写好 `plan/pages.json`（架构图类专题可 `pages=[]` + `reason`），直接让 `delivery.py prepare` 合并 atoms；`prepare/publish` 同带 `--allow-missing-page-shots`。已在 `宁企通·工程架构图` 专题实测通过（63 卡、6 图、5 子牌组）。
- 已固化为检查（2026-12-31 收口）：`SKILL.md` 现已无 `delivery.py --cards` 指引（`delivery.py` 仍不提供 `--cards`，首次交付走 `--atoms`）；缺失 `plan/pages.json` 的分支已认 `--allow-missing-page-shots` 降级；回归测试见 `tests/code/test_code_track_fixes.py`（带旗标放行 / 不带旗标报错成对断言）。

## 2026-12-28 · 前端页面解读只有截图不够：要静态解剖组件/交互/生命周期/缺口

- 现象：批次 206「北京精通小程序部门服务页面解读」的 33 张页面卡只有外观截图与页面说明，读者问「这页点了按钮干什么、由哪些组件/字段撑起来、界面文案代码真拦吗」时没有卡可答；直接让模型看源码写又容易编造 handler 行为或运行时画面。
- 根因：旧流程页面维度只要求 `plan/pages.json` + 截图（`page_mock`/`page_live`），没有把模板组件树、事件→handler 副作用、生命周期、路由/接口与契约缺口落成可核验的结构化分析，也没有对应卡字段与门禁；模型写卡缺少带 `file:line` 的静态证据源，且容易把源码行号数字抄进正文触发 `ungrounded_number`。
- 规则：前端页面解读在截图之外必须补「六视图」静态解剖：`scripts/page_analysis.py scan` 只读解析 WXML+JS / Vue SFC / JSX / HTML，产出 `plan/page-analysis.json`（schema `page-analysis/v1`，每页组件树、data、事件→handler→副作用、call_chain、生命周期、routes/api_calls、unresolved、带 sha256 的 evidence），`report` 生成 `解读笔记/页面解剖总览.md`；`plan/pages.json` 每页标 `analysis_depth`（默认 overview，重点页 deep + `analysis_required_aspects`）；解剖卡 atom 填 `page` / `page_aspect`（appearance/component/data/interaction/lifecycle/gap/contract）/ `page_analysis_ref`；正文不放源码行号数字，精确出处放 `refs`。门禁阶段 1 默认 warning（`page_analysis_missing/stale/uncovered/page_aspect_invalid`），`--require-page-analysis` 升硬错误，`--allow-missing-page-analysis` 兼容降级；解析不了的 handler 写 `unresolved`，卡面明确写未定位不编造。
- 已固化为检查：`tests/code/test_page_analysis.py`（10 项：WXML/Vue 扫描、报告、missing/stale、严格/兼容门禁、overview 覆盖、build_card 透传）；批次 206 试点 6 个 deep 页（33 页回填外观 aspect + 24 张解剖卡，共 268 卡，`--require-page-analysis` 通过并导入同步）。

## 2026-12-29 · 分类未说明时不得静默默认或留空

- 现象：用户未明确说明笔记分类时，旧规则没有统一口径，可能默认套用历史分类或产出「未分类」占位卡。
- 根因：分类规则只散落在各轨道文档（如代码解读写「业务承接默认 06」），主流程与写卡规则未明确要求先定分类；`plan_cards.build_card` 缺分类时静默兜底「未分类」。
- 规则：用户已明确分类直接采用；未说明时必须二选一——按内容自定并在开工前告知用户（可改），或先问用户输入所属分类。专题目录、牌组归属、卡面 `category` 三处口径一致，不得留空或写「未分类」。
- 已固化为检查：`tests/cards/test_classification_rule.py`（SKILL/references 规则存在、writing-rules 与 brief 含分类提醒、build_card 不再兜底「未分类」、check_cards 拦截空分类 `no_category` 与占位 `uncategorized_category`）。

## 2026-12-29 · 静态网页模拟中布尔属性、绑定属性与 JSX 入口的三个失真陷阱

- 现象：源码直出 Vue/JSX 页面时，`<van-nav-bar left-arrow>` 不画左箭头、`<van-cell is-link>` 不画右箭头；`:title="title"` 传给子组件后渲染成字面量 `title`；多组件 `.jsx` 文件渲染的是第一个子组件的内容而不是默认导出页面。
- 根因：① `page_ui_kit.flag` 把无值 HTML 布尔属性（值为 `""`）当成假值；② `parse_html_fragment` 属性值统一是 `str` 而非 `ExprNode`，`_attr_val` 只对 `ExprNode` 调 `eval_expr`；③ `extract_jsx_source` 取文件里第一个 `return (`，在多组件文件里抓到首个子组件的 JSX。
- 规则：布尔属性裸写（值 `""`/`None`）一律视为 true，仅显式 `false`/`0`/`v-bind:false` 为假；`:`/`v-bind`/`v-model` 属性值无论 `ExprNode` 还是 `str` 都按表达式求值；JSX 页面入口优先定位 `export default` 对应组件的函数 JSX，找不到再回退首个 `return (`。HTML 模板无值布尔属性判断不能复用「非空字符串」真值逻辑。
- 已固化为检查：`tests/code/test_source_html_fidelity_v2.py`（`test_vant_and_antd_components`、`test_nested_child_expansion_and_sources_merge`、`test_jsx_same_file_function_component_expands`、`test_dialog_open_state_via_data`）。

## 2026-12-29 · 子组件循环引用与无样式背景图要在证据链内闭环

- 现象：子组件互相 import 时若直接递归展开会栈溢出；CSS 背景图 `url()` 被一刀切清空后，带背景图的横幅/卡片完全变样；页面通用类名 `.card` 裸写会污染卡片外层结构。
- 根因：子组件展开缺少路径栈去重与深度/实例上限；`_url_sub` 只放行 `data:`；`sanitize_css` 只对部分选择器加 `.src-page`。
- 规则：子组件展开维护 `_child_stack`（循环即截断并记 `unresolved_components`）、深度 ≤4、实例 ≤200，子组件文件并入 `sources` 后再跑 `verify_texts`；CSS `url()` 优先按 CSS 文件自身目录解析本地文件内联成 `data:`（远程 URL 仍清除）；所有普通选择器（含 `@media` 内部）统一加 `.src-page` 前缀，`@keyframes` 内部与 `@font-face` 例外处理。
- 已固化为检查：`tests/code/test_source_html_fidelity_v2.py`（`test_circular_child_reference_truncated`、`test_local_background_url_inlined_offline_safe`、`test_sanitize_css_scope_isolation_and_fontface`、`test_style_scope_does_not_leak_to_card`）。

## 2026-12-29 · 真实工程回归暴露：review 漏关联硬问题导致带病放行 / 审计阈值数学互斥

- 现象：110 张真实牌组开 `--require-page-analysis` 跑 `delivery.py prepare`，`review/quality.json` 明明有 24 个 hard problems、`ok:false`，但 `review/tasks.json` 里 110 张卡 `warnings` 全空，写 pass 就能批准出包；`code_audit` 的 code 维永远 warn（8–12 张与 12–25% 在 110 张下互斥）；`refs` 写 `{"path","line_start","line_end"}` 不被 `extract_refs` 识别；`source` 里的 `app.json` 被 `CODE_PATH_RE` 截成 `app.js` 误报缺文件。
- 根因：① `check_cards.check_page_analysis` 的循环变量 `kid` 是 1 基整数下标而非卡号，`page_analysis_uncovered` 用页面名做 `card`，`delivery.review()` 只按 `c["kid"]`（`K-0001`）建 errors 索引，整数/页面名键匹配不到任何卡被静默丢弃；② code 维把「8–12 张」写死，总量 >100 时 12 张 <12% 需要 ≥14 张却超上限；③ `extract_refs.walk` 只认 `file`+`start/line/lines`，不认 `path`+`line_start/line_end`；④ 正则分支 `js` 排在 `json` 前且无词边界。
- 规则：`prepare/publish` 放行前必须同时确认 `review/quality.json` 的 `problems == []`，不能只看 `tasks.json` 是否为空；`delivery.review()` 对任何无法关联到卡片或页面的硬问题必须 fail-closed 抛错；页面级硬问题挂到该页 `page=<name>` 的卡；`code_audit` 张数阈值须随总量缩放；引用支持 `file/path` 双形状。
- 已固化为检查：`tests/code/test_v1301_regression_fixes.py`（`test_int_index_kid_and_page_problems_map_to_cards`、`test_unmapped_problem_is_fail_closed`、`test_page_aspect_problem_reports_real_kid`、`test_large_deck_allows_scaled_code_count`、`test_path_with_line_start_and_line_end`、`test_json_files_not_truncated_to_js`、`test_raw_lt_in_back_is_warned` 等 10 项）。

## 2026-12-30 · 专题海报 HTML 未复用 Playwright 后端导致真机全挂，auto 遇运行失败无降级

- 现象：全量回归与冒烟中 `topic_poster` / `card_illustration topic` 在 macOS 稳定失败：Chrome CLI 退出码 -5（`sandbox initialization failed` / `GPU process exited unexpectedly`）；即使放开外层沙箱也复现。同机 Playwright 驱动同一 Chrome 完全正常。此外 `topic --provider auto` 一旦海报渲染运行时报错直接整体退出，且 `doctor` 只查二进制存在。
- 根因：12-26 已规定 HTML 截图统一复用 `browser_shot` 的 Playwright 后端（见 2026-12-26 条目），但后加的 `topic_poster` 仍自写 `chrome_run` 起两次 Chrome CLI（一次截图、一次 dump-dom）；`card_illustration` 的 `auto` 只在选路前判能力，路由后执行失败不做降级；全局 `~/.gitignore_global` 的裸 `tests` / `code` 规则还会让 `tests/code/` 下新增测试被静默忽略。
- 规则：① HTML 截图/排字检测一律走 `browser_shot.capture_html`，用单次 Playwright 会话完成 `wait_js` 等待 + PNG 截图 + DOM 获取；CLI 仅作显式允许时的兜底（poster 场景带 `--virtual-time-budget` 与独立临时 profile）。② `doctor` 默认跑真实渲染探针（`--binary-only` 才只查文件）。③ 显式 `--provider poster` 失败必须硬报错；仅策略与 CLI 都是 auto 时，poster 运行失败才按「本机离线 AI（可用且允许）→ draw.io → Pillow」降级，内容剧透门禁绝不降级绕过。④ 仓库 `.gitignore` 必须显式 `!tests` / `!tests/code/` 抵消全局 ignore。
- 已固化为检查：`tests/code/test_topic_poster.py`（`PosterRuntimeFallbackTests` 5 项）、`tests/code/test_browser_shot.py`（路由 3 项 + 真实 Playwright 单会话 1 项）、`tests/test_repo_hygiene.py`。

## 2026-12-30 · 自更新器快照放目标目录内会递归膨胀，且恢复元数据不能等同步完才写

- 现象：旧 `update_skill.py` 把快照写进 `<dest>/.update-backup/` 且回滚 `keep_extra=True`（回滚后本次新增脚本残留），资产包内 `VERSION` 与 tag 不一致只警告继续；`raise SystemExit("...")` 实际退出码是 1 而非文档承诺的 2；git 模式盲拉本地 `origin`（可能是 Gitee/Gitea）。测试中模拟「同步中途断电」发现：若 `created_files` 等同步完才计算写入 meta，崩溃恢复就不知道该删哪些新文件。
- 根因：把「快照元数据落盘」放在「同步完成」之后，恢复依赖后置状态；异常类型未收敛导致 `BadZipFile` 等裸抛；备份与目标同目录天然有递归/生命周期耦合。
- 规则：① 快照一律放 `dest` 外部兄弟目录 `.anki-card-generator-backups/`，并在写任何 `dest` 文件**之前**把 `planned_files - pre_files`（计划新增文件）原子写入 `meta.json`，保证任意时刻中断都能精确恢复与清理新增文件；② 包内 `VERSION` 严格等于 tag、sha256（有 GitHub digest 或 `--asset-sha256` 时）不符一律 `UpdateError` 硬中止；业务错误统一 `main` 捕获返回退出码 2；③ git 模式只拉 `https://github.com/<repo>.git` 并用 `ls-remote` peeled commit SHA 核对 `FETCH_HEAD` 和 `merge --ff-only` 结果。
- 已固化为检查：`tests/test_update_skill.py`（17 项：sha256 不符零写入、VERSION/SKILL/语法/坏 zip 硬中止、同步中途崩溃自动清掉半截新文件、精确回滚删新增并兼容旧内部快照、prune 只碰托管清单、规范远端 SHA 校验等）。

## 2026-12-30 · 发版 tag 与 Release 资产不可变，样式矩阵不能绑死 /tmp/pw-venv

- 现象：旧 `sync_from_ankihub.release()` 在已存在同版本 tag 且指向 HEAD 时用 `git commit --amend` + `git tag -f` 移动已发布 tag；`release.yml` 对已有 Release 用 `gh release upload --clobber` 覆盖资产，且打包前只 AST 解析一个脚本、不跑单测和冒烟；样式矩阵门禁只在 `/tmp/pw-venv/bin/python` 存在时才跑（本机该路径不存在，导致矩阵被静默跳过）。本机全局 `~/.gitignore_global` 含 `.github` 与 `docs` 裸规则，新建 workflow/新文档会被 `git add` 漏掉。
- 根因：把「同一版本号重复修正」当成覆盖发布，破坏内容寻址与已下载用户一致性；Playwright 环境探测写死单一虚拟环境路径。
- 规则：① 已发布 tag 与 Release 永不覆盖——同版本 tag 存在但还有新改动/不指向 HEAD 时硬报错要求 `--bump`；`release.yml` 先跑 `py_compile` + 全量 `unittest` + `SMOKE OK` 冒烟，再用 `package_release.py` 白名单确定性打包（git 模式只取已跟踪文件），Release 已存在直接 exit 1；② 新增 `ci.yml` 在 main push / PR 跑同样门禁；③ Playwright 解释器按可 `import playwright.sync_api` 动态探测；④ `.gitignore` 显式 `!docs`、`!.github` 抵消全局 ignore。
- 已固化为检查：`tests/cards/test_release_immutability.py`（白名单/确定性 zip、git 只打已跟踪文件、解释器探测、同 tag 拒绝改动且不调 amend/tag -f、YAML 与 workflow 命令断言）；`tests/test_repo_hygiene.py` 扩展 docs/.github 路径检查。

## 2026-12-30 · 父牌组 ID 硬编码 1800000000201 会撞模型 ID 或串牌组，merge 成功路径不可写 stderr

- 现象：`plan_cards merge` 与 `code_scan` 把 `--deck-id` 写死默认 `1800000000201`；只读查本机 AnkiConnect 发现该号在库里其实是模型「保险业务·问答」的 ID（不是牌组 ID），且多个新专题不传参时会共用同一父牌组 ID。重跑旧专题不传 `--deck-id` 也会把台账里的自定义父 ID 打回 201。另外 `merge` 新增一行 `sys.stderr.write` 诊断日志，直接打破 `delivery.py`「失败时 stderr 仅一行 JSON 错误」契约（`test_token_budget.py` 断言 `stderr.splitlines()` 长度为 1）。历史 `model_shared.py` 无人 import，表中 1800000100382/383 实际已被其他主题模型占用，名实不符。
- 根因：ID 策略散落在 `plan_cards` / `code_scan` / `id_alloc` / 死代码 `model_shared` 多处；把「模型 ID 占用」与「牌组 ID 占用」当两个独立空间；在共用库函数里输出诊断日志。
- 规则：① 模型/牌组 ID 口径统一收敛到 `scripts/id_policy.py`：默认共用模型仍 `1800000000200` / `1800000000202` 不动；父 `deck_id` 按「显式 `--deck-id` > 本专题 `gen/deck.json` 台账（含台账 model_id/cloze_model_id）> 自动避让分配」解析；自动分配同时比对本地台账 JSON 与只读 AnkiConnect（仅 `deckNamesAndIds`/`modelNamesAndIds`，1s 超时、离线静默回退、`ANKI_ID_POLICY_OFFLINE=1` 可关），并永久避开历史保留号 `1800000000201`。② `plan_cards.cmd_merge` 成功路径绝不写 stderr，附加信息只放 stdout JSON（`deck_id`/`deck_id_source`）。③ 死代码 `model_shared.py` 已删除，`id_alloc.py` 只保留兼容导出并复用 `id_policy`。
- 已固化为检查：`tests/cards/test_id_policy.py`（10 项：默认不取 201、台账复用与显式优先、兄弟专题避让、Anki 模型 ID 避让与只读动作白名单、离线回退、`id_alloc --base` 撞模型 ID 退出 1、`code_scan` 默认建议来源、死脚本移除）；`tests/code/test_token_budget.py` 单行 stderr 契约回归。

## 2026-12-30 · 「一级牌组归属」与「卡面知识主题分类 category」混为一谈导致规则自相矛盾

- 现象：`SKILL.md` 第 0 步要求定 `10-牌组` 一级分类并「三处口径保持一致」把卡面 `category` 也绑成一级分类，下一步又要求 `category` 是「构建」「状态管理」这类细主题却「与第 0 步分类一致」；`plan_cards` 写卡规则一边举例细主题、一边让按第 0 步自定分类填，Agent 照做就会把「05-全栈与后端」这种目录名填进每张卡的 `category`。
- 根因：一个「分类」词同时指代仓库/牌组归属（10-牌组 一级分类）与卡片细粒度知识标签（card.category），文档和参数说明未区分。
- 规则：① 第 0 步定的叫**一级牌组归属**：只约束仓库落点 `10-牌组/<一级分类>/<牌组>/`、`--deck` 牌组归属和可选台账字段 `deck_category`；② atom/card 的 `category` 是**知识主题分类**（细粒度主题如「构建」「状态管理」「缓存」），按各卡内容写、不要求等于一级归属（除非用户明确要求）；`--category` 只作默认知识主题兜底（atom 自带优先），`--deck-category` 只写台账顶层不改卡片 `category`；③ `check_cards` 对空 `category`（`no_category`）与「未分类」（`uncategorized_category`）的硬门禁保持不变；卡字段、GUID、模型 ID 均不受影响。
- 已固化为检查：`tests/cards/test_classification_rule.py`（`TestDeckCategoryVsTopicCategory`：SKILL/写卡规则不再混同、merge `--deck-category` 不覆盖 atom 细主题而 `--category` 只兜底缺省卡）。

## 2026-12-30 · SKILL.md 膨胀到 30KB 挤占每次会话上下文，细节下沉按需参考并设 10KB 硬上限

- 现象：`SKILL.md` 达 30,580 字节，第 2 步里 poster 风格包/manifest 字段、source_html SCSS/组件展开、工程图节点坑表等与 `references/topic-illustrations.md`、`references/code-interpretation.md`、`references/code-diagrams.md` 大段重复；Agent 每轮未读参考先背 30KB 主手册。
- 根因：历次升级把新增细则直接叠加进 SKILL.md，缺少体积预算测试与单一存放点。
- 规则：① `SKILL.md` 只保留场景路由、第 0–5 步主流程、不可绕过的硬门禁与精确 reference 指针，详细参数/manifest/坑表/映射表统一放对应 `references/*.md` 并在 SKILL 指明小节；② 保留 `STYLE-SYNC` 标记块、分类硬门禁与 `review-packet.json` 契约不变；③ `SKILL.md` 体积不得超过 10,240 字节（留同步标记浮动余量）。
- 已固化为检查：`tests/cards/test_skill_budget.py`（体积 ≤10KB + STYLE-SYNC 标记 + `references/` 链接全部存在）；精简后 SKILL.md 约 9.8KB，相关 classification/token_budget/style_sync 测试全绿。

## 2026-12-30 · 卡检实时 probe ComfyUI/Chrome 导致同一批产物时过时不过，改为确定性 manifest/策略证据

- 现象：`check_cards.py` 的 `topic_illustration_local_required` 门禁先实时调用 `local_image_backend.probe()`，只有探测返回 `available=True` 才拦截 `self`/`ai` 专题图。结果 ComfyUI 在线时旧 `self` 图被拦，重启后或换台没装模型的机器跑同一批 `cards.json` 又放行；卡检结论依赖运行瞬间的外部服务状态。
- 根因：把「生成时选路探测」放进了「验收时卡检」，两者职责混淆；真正该防的是「Agent 绕过标准命令手写塞 `self`」与「不符合显式策略」，而不是探测此刻本机服务活没活着。
- 规则：① 实时 probe 只留在生成路由层（`card_illustration.py`），`check_cards` / `delivery` 验收绝不调用 `local_image_backend.probe()` 或 `topic_poster.chrome_available()`；② 非 `poster`/`ai_local` 专题图仅在三类确定性证据下放行：标准命令落盘 `manifest.json`（`scope=topic`、同 `origin`、`provider` 属 `drawio`/`pillow`/`local-ai`/`topic-poster` 且图片路径或 `image_ref` 匹配）、静态配置 `illustration.topic_provider` 显式为 `drawio`/`pillow`、显式 `--allow-local-ai-fallback`（或 `ai_policy=off`）；③ 结果报告新增 `topic_illustration_policy: {mode, unverified_cards}` 便于审计放行依据。
- 已固化为检查：`tests/cards/test_ai_image_policy.py` 新增/改写 3 项（probe 抛 AssertionError 时无证据 `self` 仍被拦且有 `--allow-local-ai-fallback` 可放行；标准 manifest 降级证据在 probe/Chrome 探测全禁下直接放行且 `mode=manifest`；`topic_provider=drawio` 配置放行且 `mode=explicit-config`）。

## 2026-12-30 · 文档索引漏 19 篇且 SOP 残留 rsync/--example 错误命令，靠人工维护必然漂移

- 现象：`docs/README.md` 漏索引 19 篇顶层 `docs/*.md`（含 `新手从0到1开发指南.md`）；`AGENTS.md` 写 `style_gallery.py`「不改任何文件」而它实际会生成/覆盖 `docs/样式总览.html`；`docs/样式同步发布SOP.md` 两处把 `--bin style_export` 写成 `--example style_export`（按文档跑 cargo 必失败）并残留「rsync 运行副本」；`references/delivery.md` 的 `doctor` 行还教用户「rsync 同步再复查」（既没提 `config.json` 豁免又会诱导误删运行副本）。
- 根因：文档索引与操作命令说明只靠手写同步，缺少自动校验索引完整性、相对链接有效性与关键命令字符串的测试。
- 规则：① `docs/` 下新增/历史顶层 `.md` 必须全部在 `docs/README.md` 以 `](文件名)` 链接索引；② 同步发布只走受控清单（`sync_runtime`）或 `update_skill.py`，文档不得再引导手工 `rsync`（尤其 `rsync --delete`）；`style_export` 一律 `--bin`；③ 说「只读」要区分「不改源数据」与「会写输出 HTML」。
- 已固化为检查：`tests/test_docs_consistency.py`（全量 `docs/*.md` 索引覆盖；4 份根文档 + `references/*.md` + `docs/*.md` 本地相对链接零断链（剔除代码示例后）；SOP/delivery/AGENTS/style_gallery 关键口径防回归；SKILL.md 提及脚本存在）。

## 2026-12-30 · 自更新器缺跨进程互斥产生孤儿 staging，补外部 PID+token 锁与保守回收

- 现象：两个进程并发升级同一运行副本时，后启动的一方看到对方遗留/残留的 `.anki-skill-update-*` staging 目录，只能人工辨别后挪走；若允许 `--rollback` 与更新并发跑，还可能交叉覆盖刚写入的文件。
- 根因：`update_skill.py` 每个实例独立 `mkdtemp` + 写 `dest`，无跨进程互斥；退出时只清理自己的 `work` 目录，进程崩溃留下的 staging 永远没人收。
- 规则：① 所有写操作（更新、`--rollback`，不含 `--dry-run`）必须先拿 `<dest.parent>/.anki-card-generator-update.lock`（`O_CREAT|O_EXCL` + 唯一 token，`finally` 校验 token 才删锁）；② **活进程持有的锁永不过期强抢**，只有锁内 PID 确认已退出、或无有效 PID 且 mtime 超过 1 小时才回收，软链锁一律拒绝；③ 孤儿 staging 只在持锁后清理，按目录树内最新 mtime 超 24 小时判定，软链、`dest` 本身与近期有写入的目录一律不动。
- 已固化为检查：`tests/test_update_skill.py` 的 `UpdateLockAndStagingTests` 6 项（活 PID 锁拦截更新与回滚且不删对方锁、死 PID 锁回收与成败路径释放锁、空锁宽限期与软链拒绝、互斥与 token 防误删、孤儿目录只清超期真实目录且按内部最新 mtime 判断）。

## 2026-12-30 · 样式测试把历史补丁往现代样式切片断言，测到已被覆盖的死规则且依赖外部 patch 命令

- 现象：`test_meta_source_render.py` 的 `PaperReadingPatchTest` 用 `\n/* paper-reading-c:` 切当前 `styles/paper/style.css` 当 `baseline`：有标记就跳过打补丁（`startswith` 断言恒真），没标记就拿 2026-12-25 的旧 patch 硬打现代 CSS 并调外部 `patch` 二进制；且断言的「答案 16px」命中的是已被后续 v2（17px）与 AnkiHub 微调层（18px）覆盖的早期媒体查询块。
- 根因：历史补丁验收测试没随样式多次叠加升级而改测「当前最终生效值」，而是继续围绕补丁文本切片做同义反复断言。
- 规则：① 历史补丁（如 `references/paper-reading-c.patch`）只作旧基线存档与参数透传校验，测试绝不把旧 patch 应用到现代 `styles/` 上；② 样式效果断言针对当前 CSS 的最后一条同名选择器同名属性声明（或直接断言关键规则），不拿切片子串冒充生效样式；③ 单元测试不调用外部 `patch` 命令、不复制改动 `styles/` 保护目录。
- 已固化为检查：`tests/cards/test_meta_source_render.py` 的 `PaperReadingStyleTest`（当前 CSS 自包含与 PAPER_SHA 指纹、最后一条题干字体声明含 Songti SC、最后一条答案字号 ≥16px、无外部字体导入、代码横滑/夜间模式/来源规则保留、历史 patch 仅静态校验 unified diff 头）。

## 2026-12-30 · 71 个脚本平铺在 scripts/ 缺显式模块边界，靠口头分层难以防止跨层反向依赖

- 现象：主制卡流水线、代码工程解读、配图引擎、直接改用户 Anki 库的维护工具全混在同一目录；维护脚本仅靠文件名前缀区分，新脚本随手 import 上游或维护模块不会触发任何检查。
- 根因：缺少机器可校验的分组清单与依赖方向断言，文档分层与真实 import 图容易脱节。
- 规则：① 新增 `scripts/*.py` 必须在 `scripts/module_groups.py` 显式登记到 primitive/core/code-reading/illustration/maintenance 之一；② `maintenance` 不被非维护脚本 import；`core` 不 import `illustration`/`maintenance`；`illustration` 不反向依赖 `code-reading`；`check_cards` 不 import 生图/实时探测模块；跨组窄入口只允许 `module_groups.ALLOWED_CORE_TO_CODE_READING` 白名单。③ 为兼容桌面启动器与既有文档，`anki_optimize.py` 等维护脚本保留原路径，用依赖隔离 + 默认 dry-run 隔离风险。
- 已固化为检查：`tests/test_module_boundaries.py` 6 项（分组唯一且 100% 覆盖磁盘脚本、维护隔离、core/illustration 依赖方向、白名单与实际 import 精确一致、check_cards 零生图 import、叶子模块零本地依赖）。

## 2026-12-30 · 「与 local-image-gen 同源、改一处同步另一处」不可执行且早已事实分叉，改走自包含 + CLI 契约

- 现象：文档与复盘长期要求 `local_image_backend.py`、`topic_poster.py` 与外部 `local-image-gen` 技能「同源、改一处要同步另一处」。实际核查发现：① `local-image-gen` 只装在本机 DoubaoWork 隐藏 `.user_skills` 目录，无独立 git 仓库、无 CI、不随本仓库 GitHub Release 分发；② 代码早已分叉（`local_image_backend.py` 与 `comfy.py` 长行重合仅约 21%，`topic_poster.py` 1,688 行与 `poster.py` 968 行重合仅约 35%）；③ 外部脚本与接收 Anki 规格、环境变量（`ANKI_LOCAL_IMAGE_*`）、队列语义的口径各不相同。
- 根因：把「同一台机器、同一个 ComfyUI 服务」误当成「两份代码必须逐行一致」；用人工记忆做跨目录代码同步，既不可验证又阻碍各自演化。
- 规则：① 本仓库 `local_image_backend.py` 与 `topic_poster.py` 自包含、独立维护，**严禁** import 或硬编码外部 `local-image-gen` 路径，也不再承担向外部目录同步源码的义务；② 外部技能/脚本需要本机生图能力时，通过 `local_image_backend.py` 的子进程 CLI 契约复用（`doctor`/`status`/`stop` 退出码 0 + stdout JSON；`run` 退出码 0=success / 2=skipped_timeout / 1=error，stdout 末行 JSON）；③ 共享 ComfyUI 服务的并行安全靠共同的 HTTP `/queue` 协议约束，不靠复制代码。
- 已固化为检查：`tests/code/test_image_backend_cli_contract.py`（doctor/status/stop/run 退出码与 JSON 字段、非法 size 不调 generate、子进程 `--help` 列出全部子命令、docstring/参考文档无旧双写口径、scripts/ 零外部 local-image-gen 路径）；原有 `test_local_image_backend.py` 继续覆盖 probe/generate/队列安全。

## 2026-12-30 · 一次性库修复脚本无 argparse 且 main() 直接 close_anki + fold_wal + 写真库

- 现象：`scripts/anki_repair_v1_templates.py` 没有任何参数解析，`main()` 一上来就 `close_anki()`、`fold_wal(DB_PATH)` 并直接 update 真实 `collection.anki2`（甚至用户加 `--help` 或 `--dry-run` 都会照样执行写库）；备份库用 `sqlite3.connect` 读写方式打开，写前也没有给目标库做全量备份。
- 根因：事故应急修复脚本按「只跑这一次」写成硬编码脚本，事后没有补安全护栏就与 slim 系列一起留在 `scripts/`。
- 规则：① 所有直接操作 Anki SQLite 的维护脚本必须支持 `main(argv=None)` 与 argparse，**默认 dry-run**（只在临时目录复制主库+WAL 快照上完整跑改写与 `integrity_check`），只有显式 `--yes` 才写真目标库；② dry-run 绝不调用 `close_anki` / `fold_wal`；读备份库用 `mode=ro` URI；③ `--yes` 写目标库前强制 `backup_collection` 全量备份；④ 只有目标路径等于默认真实库 `DB_PATH` 时才在 `--yes` 下关 Anki，修副本时绝不影响用户正在运行的 Anki。路径保持在 `scripts/anki_*.py` 不动以兼容既有引用。
- 已固化为检查：`tests/test_repair_v1_safety.py` 3 项（目标等于真实 DB_PATH 时 dry-run 仍零字节改动且 close/fold_wal 一调就炸、--yes 对副本也强制写前备份并验证重放后模板/CSS 字节与 scm、缺备份/目标返回退出码 1）；`tests/test_module_boundaries.py` 保证 maintenance 组不被主流水线 import。

## 2026-12-30 · anki_optimize 的 --dry-run 反而先要 --yes 才进得去，去确认即提示非交互失败

- 现象：`anki_optimize.py --compress --dry-run` 不带 `--yes` 时，在 `--dry-run` 生效前就撞上 `if not args.yes:`：非 TTY 环境报「非交互环境，需加 --yes 才会执行」并返回 0，TTY 里弹交互确认，永远走不到 `compress(..., dry_run=True)`；压缩 dry-run 也只打印参数不估算可删规模。`anki_slim_notes` / `anki_slim_phase2` dry-run 虽不改库但临时快照目录用完不清理。
- 根因：把「确认闸门」放在了「dry-run 分支」前面，把预览功能绑死在写入确认参数上；快照目录缺 `finally` 回收。
- 规则：① 维护脚本的 CLI 写操作（`--compress` / `--dedupe-styles` / `--dedupe-media`）**未传 `--yes` 一律等价 dry-run/预览**，直接走演练分支并返回 0，绝不进确认交互、绝不 `close_anki()`；② `--dry-run` 单独或配合 `--yes` 使用都必须强制 dry-run；③ dry-run 临时快照目录在 `finally` 中 `rmtree` 清理；④ 交互菜单 `menu_loop` 只由无参 TTY 进入，保留人工逐项确认。
- 已固化为检查：`tests/test_maintenance_dry_run.py` 6 项（`--compress` 无 `--yes` 与 `--yes --dry-run` 均不改库不关 Anki 且输出快照估算、副本 `--compress --yes` 走写入分支、`--dedupe-*` 无 `--yes` 只预览、slim 两期 dry-run 走临时快照且不关 Anki 且退出后快照目录已清理）；`tests/test_module_boundaries.py` 保证维护脚本不被核心流水线 import。

## 2026-12-30 · 模块解耦不等于拆独立技能：code-reading 与红线区双向耦合，先包内收敛再谈拆包

- 现象：评审 P2 提出评估拆分伴随技能 `anki-code-reading`；单看「17 个代码模块、13.6K 行」似乎体量够大，但实测它既被 `check_cards`/`delivery` 直接 import 做门禁，又反向 import `build_apkg`/`card_format`/`card_quality`/`id_policy`。
- 根因：把「文件数量多」当成「低耦合可独立」；忽略拆包后 GUID/字段/模型 ID 三条红线与出包/卡检门禁要跨包同步版本，重蹈 local-image-gen 双写漂移。
- 规则：① 模块解耦优先在单包内用分组清单 + AST 依赖门禁收敛，不为架构洁癖盲拆 skill；② 未来若要拆 `anki-code-reading`，必须先满足 `docs/伴随技能拆分评估-anki-code-reading.md` 的三个前置条件（去掉内部 API 直调改 CLI/契约、证明独立使用价值、契约测试跨包 CI 可跑），且优先做薄 prompt 包装调用主技能 CLI，绝不复制核心渲染/出包代码。
- 已固化为检查：`tests/test_docs_consistency.py` 增加拆分评估结论锚点测试（防文档缺失结论或索引遗漏），`tests/test_module_boundaries.py` 持续限制 `core → code-reading` 白名单不扩张。

## 2026-12-31 · 生成的《使用说明》自相矛盾 + 文档教了不存在的参数（代码解读轨道）

- 现象：① `references/code-interpretation.md` 与 `README.md` 教 `page_shots.py ... --cards K-0061`，而 `page_shots.py` 只有 `--attach`，照抄退出码 2；② `interpret_init.py` 生成的《使用说明》里 ingest 写 `--out "$TOP"`，后续命令却读 `--chunks "$TOP/ingest/chunks.json"`，同处还写死了本机技能路径；③ `delivery.py` 缺 `plan/pages.json` 的分支无视 `--allow-missing-page-shots`。
- 根因：① 挂卡口径早已改成 spec 的 `shots[].cards`（1-based 卡号），文档没跟着改；② 生成物里的路径是手写示例，没和 `ingest_source.py --out <dir>` 直接写 `<dir>/chunks.json` 的真实落点对齐——正是本文件 2026-12-16「`--out` 不会自动补 `ingest` 子层」那条坑在生成物里的复刻；③ 豁免旗标只加在"清单已存在"分支。共同点是**文档与生成物没有机器校验**，靠人读不出错。
- 规则：① 权威文档（`SKILL.md` / `README.md` / `references/*.md`）里出现的每个脚本命令行参数，必须真实存在于 `scripts/X.py [子命令] --help`；`docs/技能升级说明-*` 记录当时状态，不参与；② 脚本生成的示例命令必须与被调脚本的真实落点自洽（ingest 的 `--out` 落点 == 后续 `--chunks` 路径），且不写死本机路径；③ 门禁豁免旗标要在所有相关分支同时生效，不能只覆盖"资源已存在"这一支；④ 文档/生成物类门禁必须带负向自证（把历史真实缺陷喂回去必须被抓到），否则"全绿"可能只是解析器什么都没抓到。
- 已固化为检查：`tests/test_docs_command_flags.py`（权威文档 228 条命令逐条核对 `--help`；`ALLOW` 白名单默认为空并断言无过期条目；附负向自证用例）；`tests/code/test_code_track_fixes.py`（`usage_md` 的 `--out`/`--chunks` 自洽与无写死路径、`delivery` 缺清单分支带旗标放行 / 不带旗标报错）；全量 570 项 + `SMOKE OK`。

## 2026-12-31 · 发版只改 VERSION 与 docs 索引，漏根 README「近期版本」表被门禁拦下

- 现象：v1.34.0 发版时递增 `VERSION`、新增 `docs/技能升级说明-*` 并补 `docs/README.md` 索引，release 门禁失败于 `test_docs_consistency.test_readme_version_table_matches_version_file`（README 版本表最大 v1.33.3 ≠ VERSION 1.34.0），tag 已推送不可重打，被迫递增 v1.34.1 重发。
- 根因：发版 checklist 把「根 README 版本表」当成手工记忆项而非固定步骤；版本表一致性断言此前从未在发版路径上被触发过（上一版 v1.33.3 发版时同步过表）。
- 规则：递增 `VERSION` 发版的固定四件套缺一不可——① `VERSION`；② `docs/技能升级说明-*`；③ `docs/README.md` 索引；④ **根 `README.md`「近期版本」表（新版本条目 + 表头范围「vA → vB」）**。发版前先本地跑 `python -m unittest tests.test_docs_consistency` 再推 tag。
- 已固化为检查：`tests/test_docs_consistency.py::test_readme_version_table_matches_version_file`（既有断言，本次实际拦截生效）。
