# 内置 AI 绘图风格库（illustration-styles）

供 `card_illustration.py` 的纯模型 AI 绘图路径（本机离线模型 / 公网 AI）读取：**决定画面长什么样、提示词怎么写、参考图在哪**。

> 专题总结图默认走**排字合成 `poster`**（`scripts/topic_poster.py`，HTML/CSS/SVG + 无头 Chrome 精确排字，不依赖扩散模型画字），**与 AI 路线共用同一套动态风格解析**：每个风格包的 `poster` 契约（皮肤：背景/墨色/色板/装饰/卡片/徽章/胶囊/`bg_prompt`）决定画面皮肤，结构信号或变体 `layout` 决定版式（row/grid/steps/layers/columns/checklist/alert/hub）；无匹配时自动设计的风格同样输出 `poster` 契约。`--bg ai` 按命中风格的 `bg_prompt` 只让本机模型画无文字底图再叠字；未传契约时保持旧 GA成都 `ga-chengdu` 默认皮肤（行为不变）。

默认不再是固定某一套风格，而是 `--style auto`（不传 `--style` 时的默认值）：**先按专题/单卡内容提取关键词与领域信号，动态匹配下面各版式；内置版式都不匹配时，自动为当前专题重新设计一套专属风格（落 `figs/illustrations/style_custom.json`，不写回本目录）**。显式传 `--style cankao` / `paper` / `cankao:steps` 或 `--style-file <json>` 时保持锁定，不参与动态匹配。

## 目录

| 风格 id | 角色 | 文件 | 说明 |
|---|---|---|---|
| `cankao` | 参考风格库（含 8 个自动匹配版式） | `cankao/style.json`、`cankao/design-notes.md`、`cankao/examples/`（14 张） | 参考业务图文卡的基础视觉语言（马卡龙圆图标卡片）；`poster` 契约 `ga-chengdu`（含 `alt` 深色霓虹变体，`variants.dark` 亦有 `poster`）。自动模式下按 `cankao/style.json` 的 `variants` 逐版式匹配（`auto_exclude: true` 仅显式启用） |
| `gov` | 政务红金 | `gov/style.json` | 模板 `gov-paper`：米白纸感 + 回纹角饰 + 朱红印章 + 政务色板（红/金/墨蓝/松绿），衬线标题；关键词：政务/帮办/代办/窗口/审批/办件/受理/一网通办/台账/取号等 |
| `tech` | 科技冷蓝 | `tech/style.json` | 模板 `tech-grid`：冷白到浅灰蓝 + 网格/电路走线装饰 + 圆角矩形徽章 + 冷色板，无衬线标题；关键词：代码/架构/接口/服务/模块/部署/前端/后端/调用链/分层/微服务等（`poster.decor: ["grid","circuit"]`） |
| `humanities` | 人文纸墨 | `humanities/style.json` | 模板 `humanities-ink`：暖米到浅赭 + 水墨远山/笔触 + 朱印 + 墨绿/赭石/朱砂色板，衬线标题；关键词：历史/文学/哲学/诗歌/朝代/科举/典籍/文物等 |
| `safety` | 安全警示（深色） | `safety/style.json` | 模板 `safety-hex`：**默认深色** 深墨蓝到午夜蓝 + 六边形网格/雷达环/底部警示带 + 琥珀/朱红/青色板；默认版式 `alert`（2 列警示卡 + 顶部色条/斜纹角标）；关键词：安全/攻防/漏洞/应急/告警/风险/审计/加密/密钥/越权/CSRF/XSS/国密等 |
| `minimal` | 极简黑白 | `minimal/style.json` | 模板 `minimal-mono`：白到极浅灰 + 细黑线框/红色小方块 + 黑白灰+一点红色板，锐利直角卡片（`radius: 2` 硬投影）；关键词：方法论/原理/概念/思维/学习/记忆/复习/认知/习惯/笔记/元认知等 |
| `paper` | 旧纸张风 | `paper/style.json` | 浅米底 + 深蓝灰线条；`auto_exclude: true` 只在显式 `--style paper` 时启用（自动匹配由 `humanities` 承担）；`poster` 契约 `paper-classic` |

### 风格包 `poster` 契约字段（排字合成皮肤）

`template`（模板名，写入 spec/manifest）、`theme`（light/dark，`--theme` 可覆盖）、`layout` + `layout_policy`（`fixed` 固定 / `signal` 按结构信号选版式，低于阈值回退 `layout`）、`title_font`（serif/sans）、`accent`、`bg`（CSS 背景）、`ink`/`sub`/`muted`（文字色）、`palette`（hex 色板，卡片色与之派生 c/l/bg/bd/txt/sh/ring；`null` 用旧马卡龙色）、`decor`（装饰列表：`skyline`/`paper`/`meander`/`seal`/`grid`/`circuit`/`ink`/`hex`/`radar`/`alert`/`minimal`/`dots`）、`card{bg,border,radius,shadow}`、`badge{radius,bg,shadow}`、`pill{bg,border,color,shadow}`、`mini_bg`、`bg_prompt`（`--bg ai` 底图提示词）、可选 `alt`（另一深浅变体字段）。

### `cankao` 的可匹配版式（`style.json → variants`）

| 版式 id | 适用内容 | 画面特征（节选） | 示例子集 |
|---|---|---|---|
| `steps` | 步骤、流程、阶段、时间轴、教程、进阶路线 | 一排 3–5 张淡彩卡片 + 马卡龙渐变圆徽 + 箭头串联 | 示例1 / 3 / 9 / 14 |
| `swimlane` | 业务全景、能力地图、平台模块、业务线 | 4–5 条彩色圆角泳道列 + 列内白色小卡片 | 示例2 / 6 / 12 |
| `layers` | 分层架构、调用链、接口、源码剖析 | 同色系渐变大色块 + 粗箭头串联层级 | 示例4 / 11 |
| `pitfalls` | 踩坑、易错、风险警示、故障排障、违规禁忌 | 浅粉/浅灰卡片 + 红橙警示三角 + 粗体坑名 | 示例5 / 7 / 10 / 13 |
| `relations` | 数据模型、实体关系、表结构、主外键 | 核心实体大色块 + 关联实体小卡片 + 曲线连线 | 示例11 |
| `topology` | 本地环境、组件拓扑、工具链、部署依赖 | 中央入口卡片 + 左右组件卡片 + 细箭头汇向中心 | 示例8 |
| `checklist` | 规范、制度、条款、指南、管理要点、检查清单 | 一排淡彩竖卡 + 圆形徽章 + 勾选/彩条串联 | 示例14 |
| `dark` | 安全攻防、监控告警、应急、夜间/暗色主题 | 深藏青夜空 + 霓虹光轨 + 深色玻璃卡片 | 示例12 / 13 |

### 无匹配时自动设计

`card_illustration.py` 的 `design_custom_style()` 会在所有内置版式最高分仍低于阈值（默认 3）时，按内容画像的**领域**（制度规范 / 技术研发 / 数据模型 / 人文教材 / 风险安全 / 综合知识）与**结构信号**（步骤 / 泳道 / 分层 / 避坑 / 关系 / 拓扑 / 清单 / 深色 / 概念）重新组合配色、背景、母题、版式（并输出对应的 `poster` 契约：`template: custom`、按领域预设的皮肤 + 按结构信号映射的版式），生成：

- 风格 id：`custom-<内容指纹 8 位>`（不同专题不会串用）
- 输出：`figs/illustrations/style_custom.json`（单卡为 `style_custom-<point_id>.json`）
- 留痕：`topic-spec.json` / `manifest.json` / CLI JSON 写入 `style_selection`（mode/style/source/score/matched_signals/reason/domain/design_basis 等）

## 怎么选

- 默认动态匹配：`topic --provider ai` / `render --provider ai-local` 不传 `--style` 即可，输出里查看 `style_selection.style` / `source`（`variant` / `builtin` / `designed`）与 `reason`。**注意：此时命中风格仅作为可选配色/质感软参考，图片形式、构图与画幅默认由 AI 按内容自主判断（`format_policy=ai`），不再照搬固定卡片海报版式。**
- 想固定某套版式：`--style cankao:pitfalls`（或 `steps` / `swimlane` / `layers` / `relations` / `topology` / `checklist` / `dark`）；想用原通用参考图：`--style cankao`；旧纸张风：`--style paper`。显式指定 `--style` / `--style-file` 默认 `format_policy=template` 锁定模板；若只想借配色而版式仍交给 AI，加 `--format-policy ai`。若已有明确内容判断，也可用 `--format-brief '{"form":"...","composition":"...","aspect":"3:4"}'` 或 `--aspect` 指定方向/画幅。
- 想用自己设计的风格文件：`--style-file path/to/style.json`（不写回公共风格库）。
- 专题总结图（默认排字合成，**同样走风格库**）：`python3 scripts/card_illustration.py topic --atoms OUT/plan/atoms/part-*.json [--style auto|gov|tech|humanities|safety|minimal|cankao|paper] [--theme light|dark] [--bg css|ai] [--outline outline.json]`
- 专题总结图（显式纯模型 AI）：`python3 scripts/card_illustration.py topic --atoms OUT/plan/atoms/part-*.json --provider ai [--ai-backend auto|local|online] [--style auto|cankao|paper|cankao:steps] [--style-file <json>] [--seed N]`
- 单卡本机 AI 图：`python3 scripts/card_illustration.py render --atoms OUT/plan/atoms/part-01.json --point-id <id> --provider ai-local [--style auto|cankao|paper|cankao:steps] [--style-file <json>] [--seed N]`
- 公网 AI 路线（显式 `--ai-backend online` 或本机不可用时退回）：按生成的 `topic-prompt.md` / `topic-spec.json` 出图后 `attach --spec`。spec 里带 `style`、`style_selection` 与 `style_examples` 相对路径，可把示例图作为参考图一起喂给支持参考图的绘图工具；`source=designed` 时没有固定示例图，按 `design_basis` 与 prompt 生成。

## 提示词写法（从 13 张逐张复刻实测总结，已写进 `constraints`）

本机模型 Qwen-Image-2.1 Turbo（int8）复刻 13 张参考图的实测结论（综合均分 8.79/10）：

1. **大字稳、小字乱**：主标题 / 列名 / 卡片短词 / 底部口号几乎逐字正确；灰色说明行、关键词胶囊、手写小标语等次级小字大面积乱码。→ 画面小字 ≤ 6 字并逐条用「」列出，不写“灰色小字说明”。
2. **编号超过 4 个会重号/跳号**：`1,2,3,3,4,6`、`1,2,3,4,6,6` 都出现过。→ 卡片 3–5 张，尽量不写序号圆圈。
3. **插画会“换角”**：同类对象放多张卡时容易重复（如两张都画大象）。→ 每张卡只放 1 个具体母题图标，对象写成具体名词。
4. **单张约 3 分钟**：1216 宽 688/768/784/816 高，171.9–252.9 s；13 张串行约 43 分钟，无卡死。
5. **单卡正面不剧透**：单卡图只读 `front` / `concept`，不读 `back` / `extra`；画面只表现主题和概念关系。

## 风格文件字段（新增风格照此扩展）

`style.json`：`id`、`name`、`summary`、`sizes.topic/card`（本机模型会按 16 的倍数对齐）、`palette`、`motifs`、`constraints`（写进提示词末尾的硬约束列表）、`examples`（相对本目录的图片路径）、`topic_template` / `card_template`（占位符：`{ratio}` `{topic}` `{title}` `{subtitle}` `{n}` `{labels}` `{k}` `{pills}` `{constraints}`）。

自动匹配可补充的元数据：`keywords`、`anti_keywords`、`content_domains` / `domains`、`priority`、`auto_exclude`；含多版式的风格可在根级放 `variants`，每个 variant 提供 `name`、`summary`、`best_for`、`layout`、`keywords`、`anti_keywords`、`domains`、`priority`、`background`、`palette`、`motifs`、`title_style`、`structure`、`examples`，可选 `topic_template` / `card_template`（不提供则用根模板占位符自动拼装）。`paper` 用 `prompt_mode: builtin-paper`，不提供模板。