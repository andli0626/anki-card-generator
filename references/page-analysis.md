# 前端页面静态解剖（组件 / 数据 / 交互 / 生命周期 / 缺口）

页面截图回答「长什么样」，`page-analysis.json` 回答「由哪些组件、数据、事件与路由撑起来」。本能力只读源码做静态解析（不执行 JS、不装依赖、不联网），所有结论必须带 `file:line` 证据；解析不了就写入 `unresolved`，禁止猜测。

## 命令

```bash
# 扫描选中页（默认只扫 selected=true；--all 扫清单全部页）
python3 scripts/page_analysis.py scan --root "<工程根>" --pages "$OUT/plan/pages.json" --out "$OUT/plan/page-analysis.json"

# 生成 Markdown 总览（汇总路由、组件、事件、接口与 unresolved）
python3 scripts/page_analysis.py report --pages "$OUT/plan/pages.json" --analysis "$OUT/plan/page-analysis.json" --out "$OUT/解读笔记/页面解剖总览.md"

# 只读校验覆盖与源码证据哈希（源码改动后需重跑 scan）
python3 scripts/page_analysis.py check --pages "$OUT/plan/pages.json" --analysis "$OUT/plan/page-analysis.json"
```

`scan` 的 `root` 默认取 `plan/pages.json` 的 `root`（相对路径按清单所在目录解析）。支持四类源：小程序 WXML + 同名 JS（优先）、Vue SFC、JSX/TSX、静态 HTML/HTM。

## 输出 schema：`page-analysis/v1`

`plan/page-analysis.json` 顶层包含 `schema`、`root`、`generated_at`、`counts`（`pages/deep/events/unresolved_pages`）与 `pages`。每个页面记录包含：

| 字段 | 含义 |
|---|---|
| `name` / `module` / `title` / `analysis_depth` | 与 `plan/pages.json` 对齐；`analysis_depth` 取 `overview`（默认，仅外观卡）或 `deep`（需解剖卡） |
| `files` | 本页参与解析的源码文件及其 `sha256`（卡检据此检测证据过期） |
| `component_tree` / `components` | 模板标签树、使用到的自定义组件、`usingComponents` 声明与未声明项 |
| `data` / `computed` / `props` | data 字段、computed/属性与初值（能静态读到的部分） |
| `events` | 绑定事件 → handler → 副作用链：`setData`、`wx.navigateTo`/`redirectTo`/`switchTab` 等导航、接口调用、toast/loading/alert 反馈、guard、helper 调用 |
| `call_chain` | handler → helper 一层调用链（带 file:line） |
| `lifecycle` | 页面生命周期（`onLoad/onShow/onReady/...` 或 Vue/React 钩子）与钩子里的动作摘要 |
| `routes` / `api_calls` | 页面发起的路由目标与接口清单（来自全脚本汇总与模块配置） |
| `unresolved` | 静态解析不了的项（handler 未在页面 JS 定义、动态表达式、跨文件未知等），逐条带原因与位置 |
| `evidence` | 每条结论对应的 `file:line` 与片段摘录，供复核与门禁校验 |

`check` 只做只读校验：选中页是否有记录、记录里的 `files[].sha256` 是否与当前源码一致、覆盖率是否达标。

## 七类解读维度（`page_aspect`）

| aspect | 回答的问题 | 典型卡面 |
|---|---|---|
| `appearance` | 页面上有哪些区块、文案、图示、状态 | 原有页面复刻/实拍卡（保留 `image_origin=page_mock|page_live`） |
| `component` | 页面由哪些组件/标签组成，哪些是自定义组件，是否有未声明组件 | 组件树 + 自定义组件清单 |
| `data` | 页面依赖哪些数据字段/计算结果/入参 | 关键字段与初值、计算属性 |
| `interaction` | 用户点/滑/输 → 哪个 handler → 做什么（导航/接口/反馈/状态更新） | 事件链路卡 |
| `lifecycle` | 进入/显示/离开页面时自动发生什么 | 生命周期与路由卡 |
| `gap` | 界面承诺与代码实际不一致、未处理分支、缺失校验 | 「界面说 X，代码真拦吗？」 |
| `contract` | 接口入参/出参/路由参数契约与前端消费是否一致 | 接口/路由契约卡 |

## 在 `plan/pages.json` 标记解读深度

- 每个选中页默认 `analysis_depth: "overview"`（`page_replica.py plan` 新生成清单即如此）。
- 重点页改为 `"analysis_depth": "deep"`，并可写 `"analysis_required_aspects": ["component","interaction","gap"]`（未写时取源码中存在的前两类 aspect）。
- `overview` 页：至少 1 张带 `page` + `page_aspect` 的卡（通常是原有外观卡）。
- `deep` 页：必须覆盖 `analysis_required_aspects` 里每个 aspect 各至少 1 张解剖卡。

## 解剖卡字段（`plan/atoms/part-XX.json`）

在原有 `qa/fill/mcq/judge/code` 字段外，增加三个有值才落盘的字符串字段：

```json
{
  "point_id": "pg-change_phone-change_mobile_phone-index-component",
  "chunk_id": "02-CHANGE-PHON-0002",
  "type": "qa",
  "category": "变更注册手机号",
  "page": "change_phone-change_mobile_phone-index",
  "page_aspect": "component",
  "page_analysis_ref": "page-analysis.json#change_phone-change_mobile_phone-index",
  "front": "「变更注册手机号」页的组件树由哪几层组成？",
  "back": "<ul><li>…</li></ul>"
}
```

- `page` 必须与 `plan/pages.json` 的页面 `name` 一致；`page_aspect` 取上表 7 类之一；`page_analysis_ref` 写 `page-analysis.json#<page>`（或截断到 `page-analysis.json`）。
- 文案不要照抄源码行号数字（数字未在原文落地会被 `ungrounded_number` 拦）；精确出处放 atom 的 `refs`（`file:line`）。
- 外观卡继续用 `page_replica.py render --attach` 挂图，`page_aspect: "appearance"`；解剖卡按需配图，不强制每张有图。

## 门禁（`check_cards.py` / `delivery.py`）

存在 `plan/pages.json` 与 `plan/page-analysis.json` 时自动校验（`--page-analysis <路径>` 可显式指定），结果写入 `result["page_analysis"]`：

- `page_analysis_missing`：选中页缺解剖记录，或分析文件缺失/不可解析/schema 不对；
- `page_analysis_stale`：记录里的源码 `sha256` 与当前文件不一致（改过源码需重跑 `scan`）；
- `page_analysis_uncovered`：页面没有任何带 `page` + `page_aspect` 的卡，或 `deep` 页未覆盖要求的 aspect；
- `page_aspect_invalid`：卡上的 `page` / `page_aspect` / `page_analysis_ref` 非法或不一致。

**阶段 1 默认 warning**：不阻断出包，便于试点；稳定后加 `--require-page-analysis` 升为硬错误（`delivery.py prepare/publish` 同名参数透传）。兼容旧专题可加 `--allow-missing-page-analysis` 把缺失降为告警（即使开了严格开关）。旧专题没有 `page-analysis.json` 时不报新错。

## 流程与建议

1. 先完成页面截图与 `plan/pages.json`（含 `selected`、`sources`、`analysis_depth`）。
2. 跑 `page_analysis.py scan` 与 `report`，抽查 `unresolved`：源码确实缺失的 handler 或动态表达式在卡里明确写「未定位/需人工确认」，不要编造。
3. 对 `deep` 页每页至少补 `component/interaction/lifecycle/gap` 各 1 张卡（`data/contract` 视页面需要补）；overview 页保留原有外观卡并回填 `page`/`page_aspect=appearance`/`page_analysis_ref`。
4. `delivery.py prepare` → 语义复核写 `review/decisions.json` → `publish`；`--require-page-analysis` 可在试点批次先行验证。
5. 改了页面源码后重跑 `scan` 更新哈希；`check_cards` 会拦过期分析。