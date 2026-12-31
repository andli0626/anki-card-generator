#!/usr/bin/env python3
"""代码解读笔记初始化：读 code-map.json，生成结构化解读笔记骨架 + 出卡目录。

不推断业务事实：自动填充的只有扫描到的规模/接口/表/文件位置，业务结论一律
留 `> 待确认` 占位，由解读人（Agent）读码补全。已存在的笔记文件默认不覆盖，
只补齐缺失文件；--force 才重写骨架（使用说明.md 永不覆盖）。

用法：
  python3 interpret_init.py --root <工程根> --theme <主题> \
      [--out <root>/anki/<主题>] [--mode business|tech|inventory] \
      [--code-map <gen/code-map.json>]
"""

import argparse
import datetime as _dt
import json
import os
import re

MODES = ("business", "tech", "inventory", "single")


def build_single_docs(theme, d):
    """单文件应用（一个 html：样式 + 内联库 + 应用脚本）的解读骨架。

    章节按「分区 → 启动/渲染 → 状态 → 路由权限 → 组件 → 业务链路 → 边界」组织，
    与 code_scan 的 single_file 字段一一对应，避免把 26 个页面写成 26 份说明书。
    """
    sf = d.get("single_file") or {}
    stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    f = sf.get("file", "index.html")

    def table(rows, heads):
        return "| " + " | ".join(heads) + " |\n|" + "---|" * len(heads) + "\n" + \
            "\n".join("| " + " | ".join(str(x) for x in r) + " |" for r in rows)

    docs = {}
    sec_rows = [(i, s["kind"], "%d–%d" % (s["start_line"], s["end_line"]),
                 s["lines"], s.get("note", "")) for i, s in enumerate(sf.get("sections") or [], 1)]
    docs["00-全景与分区.md"] = f"""# {theme} · 00 全景与分区

> 生成：{stamp}　模式：`single`（单文件应用）
> 扫描对象：`{f}`，共 {sf.get('total_lines', 0)} 行；应用脚本 {sf.get('app_loc', 0)} 行、样式 {sf.get('style_loc', 0)} 行。
> `vendored` 是内联第三方压缩库：不读、不出卡，只记「用了什么库、负责什么」。

## 一句话定位

> 待确认：这是什么系统/演示，演示给谁看，跑通哪条链路；哪些是真实能力、哪些是演示数据。

## 分区表

{table(sec_rows, ["#", "类型", "行区间", "行数", "说明"])}

## 技术形态

- 页面路由 {len(sf.get('routes') or [])} 个、顶层函数 {sf.get('counts', {}).get('functions', 0)} 个、状态对象 {sf.get('counts', {}).get('state_objects', 0)} 个
- 依赖：{", ".join("`%s`" % s.get("note", "") for s in sf.get("sections") or [] if s.get("kind") == "external") or "无外链脚本"}
- 构建/后端：待确认（单文件演示工程通常零构建、数据在内存）

## 阅读顺序

`01 启动与渲染` → `02 状态与数据` → `03 路由与权限` → `04 UI 组件库` → `05 业务链路` → `06 边界与二开`。
"""

    boot_rows = [("`%s`" % h["event"], h["line"]) for h in (sf.get("boot_hooks") or [])]
    docs["01-启动与渲染管线.md"] = f"""# {theme} · 01 启动与渲染管线

> 先弄懂「一页怎么被画出来」，再看具体页面。

## 启动钩子

{table(boot_rows, ["事件", "行"]) if boot_rows else "_未扫描到 DOMContentLoaded / hashchange，读码补。_"}

## 渲染管线

1. `DOMContentLoaded` → 登录页 / 恢复 hash 路由（`{f}:行号`）
2. `go(key)` → 写入 `S.route` → `render()`
3. `render()`：卸载旧页观察器 → 权限回落 → 取 `ROUTES[key]` → `innerHTML` 重绘 → `renderShell()`
4. 页面局部初始化：`initDashHero` / `LungReader.mount` / `initModel3D`

> 待确认：渲染是整页重绘还是局部更新；副作用（计时器、观察器、3D 场景）的挂载与卸载是否成对。
"""

    st_rows = [("`%s`" % o["name"], "%d–%d" % (o["line"], o["end_line"]),
                ", ".join(o["keys"][:5]) or "—") for o in (sf.get("state_objects") or [])]
    docs["02-状态与数据模型.md"] = f"""# {theme} · 02 状态与数据模型

## 顶层状态/配置对象

{table(st_rows, ["对象", "行区间", "键预览"]) if st_rows else "_未扫描到顶层对象。_"}

## 状态字典与枚举

> 待确认：设备状态、工单状态、告警级别、检验结果各自的取值与显示映射（颜色/文案）；
> 这些字典是卡片的「唯一事实来源」，写卡时以它为准，不要转述页面文案。

## 数据从哪来

> 待确认：演示数据写死在状态对象里？有无 localStorage / 接口？刷新后哪些会丢。
"""

    rt_rows = [("`%s`" % r["key"], r["line"]) for r in (sf.get("routes") or [])]
    docs["03-路由与权限.md"] = f"""# {theme} · 03 路由与权限

## 页面路由注册表（{len(sf.get('routes') or [])}）

{table(rt_rows, ["key", "注册行"]) if rt_rows else "_未扫描到 ROUTES 注册。_"}

> 两种写法：`ROUTES.x = {{...}}` 与 `ROUTES['x-y'] = {{...}}`；每项至少提供 `render()`。

## 菜单与角色

> 待确认：`NAV` 分组、`CAN[role]` 权限矩阵、`homeRoute()` 回落规则、8 个角色工作台标题。

## 导航与鉴权

1. `go(key, param)` 写 `location.hash = #/key/param`，`hashchange` 再进 `render()`
2. 越权：`can(key)` 为假时回落 `homeRoute()`；登录页与工作台如何切换
3. 待确认：演示账号、角色切换方式、退出登录清哪些状态
"""

    ui_rows = [("`%s()`" % u["name"], u["line"]) for u in (sf.get("ui_helpers") or [])]
    docs["04-UI组件库.md"] = f"""# {theme} · 04 UI 组件库

## 纯渲染工具函数

{table(ui_rows, ["函数", "行"]) if ui_rows else "_未扫描到组件函数。_"}

> 待确认：每个函数的入参契约（哪些是 HTML 片段、哪些需要转义）、组合方式（panel 套 table/kpi）、
> 以及「为什么用字符串模板而不是组件框架」。
"""

    docs["05-业务链路.md"] = f"""# {theme} · 05 业务链路（样板 1–2 条）

> 26 个页面不逐个讲。选「设备全周期」这类主链，按角色走一遍：谁在什么页面、点什么、状态怎么变、落到哪个对象。

## 链路一：待确认（如 设备接入 → 上机放行 → 治疗锁定 → 运维工单）

| 步骤 | 页面/路由 | 触发 | 状态变化 | 代码位置 |
|---|---|---|---|---|
| 1 | `待确认` | | | `{f}:行` |

## 链路二：待确认（如 AI 初筛 → 3D 建模 → 方案确认 → 术中留痕）

> 每步给入口、校验、状态字段与异常回退；没有的写「演示未实现」。
"""

    docs["06-边界与二开.md"] = f"""# {theme} · 06 边界与二开

## 演示与真实的差距

- 数据：写死在内存 / 脱敏人名（`ROLE_USER`），无持久化与并发
- 权限：前端 `CAN` 判定，无服务端校验
- 集成：AI/3D/影像均为演示态或本地计算，无真实接口
- 合规：审计日志为前端模拟（append-only 文案），不可当证据

## 二开落点

> 待确认：要接真实后端时，从哪几个函数换掉（数据读写、鉴权、上传/下载）、
> 哪些状态字典需要与后端枚举对齐、哪些页面可以直接复用。

## 已知坑

> 待确认：整页 `innerHTML` 重绘导致的输入框失焦、观察器/计时器泄漏、超长内联 SVG 撑宽布局等。
"""

    return docs


def slug(name):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_")[:40] or "module"


def write_if_absent(path, content, force=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path) and not force:
        return "kept"
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return "written"


def src_ref(items, limit=20):
    if not items:
        return "_（未扫描到，按需补充）_"
    lines = []
    for x in items[:limit]:
        if isinstance(x, dict):
            loc = x.get("file") and "`%s:%s`" % (x["file"], x.get("line", "")) or ""
            label = x.get("path") or x.get("table") or x.get("name") or x.get("file") or ""
            extra = x.get("method") or x.get("kind") or ""
            lines.append("- %s %s %s" % (extra, "`%s`" % label if label else "", loc))
        else:
            lines.append("- `%s`" % x)
    if len(items) > limit:
        lines.append("- …其余 %d 条见 `gen/code-map.json`" % (len(items) - limit))
    return "\n".join(lines)


def structure_block(d):
    st = d.get("structure") or {}
    if st.get("text"):
        return "```text\n%s\n```" % st["text"]
    return "_（未扫描到目录结构：重跑 code_scan.py，脚本会写 `structure.text`）_"


def lifecycle_list(d, key, limit=20, empty="_（未扫描到，读 README / 构建脚本 / 部署文档补）_"):
    items = (d.get("lifecycle") or {}).get(key) or []
    if not items:
        return empty
    lines = []
    for x in items[:limit]:
        if isinstance(x, dict):
            lines.append("- `%s`　端口 %s" % (x.get("file"), x.get("port")))
        else:
            lines.append("- `%s`" % x)
    if len(items) > limit:
        lines.append("- …其余 %d 条见 `gen/code-map.json` 的 `lifecycle.%s`" % (
            len(items) - limit, key))
    return "\n".join(lines)


def ports_inline(d):
    items = (d.get("lifecycle") or {}).get("ports") or []
    if not items:
        return "待确认（配置文件/启动日志）"
    return "；".join("%s（`%s`）" % (x.get("port"), x.get("file")) for x in items[:6])


def module_block(m, mode):
    head = "- 路径：`%s`　规模：%d 行 / %d 文件；接口 %d、表 %d、任务 %d、页面 %d\n" % (
        m.get("path", "."), m["loc"], m["files"], m["apis"],
        m["entities"], m["jobs"], m["pages"])
    if mode == "business":
        return head + """
### 一句话定位（这个模块为谁解决什么业务问题）

> 待确认：读入口页面/Controller 注释/README 后补。

### 核心功能点

> 待确认：按「角色 → 操作 → 结果」列 5–10 条，每条对应可出卡的判据。

1. 

### 关键流程 / 状态流转

> 待确认：单据/任务从什么状态到什么状态，谁触发、异常怎么回退；需要时画状态机/流程图。

### 核心表与字段

> 待确认：表名、关键字段、状态枚举、与哪些表关联（扫描线索见下）。

### 对外接口 / 定时任务 / 消息

> 待确认：每个入口的业务含义、权限、幂等/重试/补偿。

### 权限、租户与数据范围

> 待确认：角色、数据权限、租户/部门过滤。

### 现状坑 / 文档与代码不一致

> 高价值卡来源：记录「文档说 A，代码实际是 B」、硬编码、历史兼容、TODO。

### 承接 checklist

- [ ] 能说清入口页面与主流程
- [ ] 能定位 Controller→Service→Mapper/表
- [ ] 能说清状态机与异常补偿
- [ ] 能本地跑起来并验证一条主链路

"""
    if mode == "tech":
        return head + """
### 入口、参数与产物

> 待确认：可执行入口/CLI 子命令/导出函数/页面路由；输入参数、环境变量、输出文件或副作用。

### 核心流程与数据流

> 待确认：数据从哪里来（文件/接口/剪贴板/网络）、经过哪些函数或阶段、写到哪里去；
> 按「入口 → 关键函数 → 数据结构 → 产物」列调用链，标 `file:line`。

### 模块边界与复用关系

> 待确认：本目录/模块对外暴露什么、依赖哪些其他脚本或库；哪些函数被多处复用。
> Web 工程再补：Controller→Service→Mapper、前端路由→页面→API 封装。

### 典型代码模式（可出精讲卡）

> 待确认：贴 5–20 行真实代码，说明为什么这么写、删了会怎样、换写法；
> 优先选正则解析、状态流转、文件/媒体处理、兼容兜底、幂等与 ID 生成等有判据的片段。

### 配置、外部依赖与运行环境

> 待确认：第三方库/二进制、网络服务、配置项与默认值、操作系统差异（如 macOS textutil）。

### 报错、兼容与坑

> 待确认：异常处理、退出码、重试/超时、历史数据兼容、常见报错与修复。

"""
    return head + """
### 工具/模块定位

> 待确认：名称、解决的问题、目标用户。

### 技术栈与依赖

> 待确认：语言、框架、关键中间件/库及版本。

### 核心能力清单

> 待确认：3–8 项，每项一句「能力 + 实现方式/边界」。

### 亮点 / 与同类对比

> 待确认：差异化设计、性能/工程化指标；没有真实数据不要编。

"""


def build_docs(theme, d, mode):
    if mode == "single":
        return build_single_docs(theme, d)
    c = d.get("counts", {})
    langs = "、".join("%s(%d行)" % (e, v["loc"]) for e, v in
                     list(d.get("languages", {}).items())[:6]) or "待识别"
    dp = d.get("deck_plan", {})
    emitted = {s.get("module") for s in dp.get("subdecks", [])}
    if mode == "business":
        read_first = """## 业务主流程（先读这里）

> 待确认：用 5–8 步写清主链路（如：下单 → 校验 → 支付 → 履约 → 结算），
> 每步标注入口页面/接口/任务，详见 [01-业务主流程](01-业务主流程.md)。

## 全生命周期阅读顺序

`00 全景` → `01 业务主流程` → `02 目录结构与模块职责` → `03 数据模型` → `04 接口与集成`
→ `05 环境搭建与部署` → `07 开发与调试` → `08 工程生命周期管理` → `06 现状坑与承接清单`（当 checklist 用）。"""
    elif mode == "tech":
        read_first = """## 核心执行链路（先读这里）

> 待确认：选 2–4 条主链路，按「入口/CLI → 关键函数 → 数据结构/外部调用 → 产物」描述，
> 详见 [02-核心机制与调用链](02-核心机制与调用链.md) 与 [01-分层架构与技术栈](01-分层架构与技术栈.md)。

## 全生命周期阅读顺序

`00 全景` → `01 分层与技术栈` → `02 核心链路` → `03 代码模式` → `06 目录结构`
→ `07 环境与调试` → `08 构建部署与测试` → `09 生命周期管理` → `05 报错与改错题`。"""
    else:
        read_first = """## 资产盘点总表（先读这里）

> 先看 [01-资产盘点表](01-资产盘点表.md)，再按模块读 `02-模块详解/`；
> 每个工具/项目的定位、技术栈、能力边界与差异在盘点表中补齐。

## 安装与生命周期

`03 功能对比` → `04 目录结构与工程生命周期`（安装/运行/测试/升级）。"""
    docs = {}
    tree = (d.get("structure") or {}).get("tree") or []
    roles = {n["path"]: n for n in tree}

    def dir_cell(path):
        n = roles.get(path or ".") or {}
        if not n:
            return "待确认"
        loc = (" · %d 行" % n["loc"]) if n.get("loc") else ""
        return "%s（%d 文件%s）" % (n.get("role") or "待确认", n.get("files", 0), loc)

    docs["00-全景与导航.md"] = f"""# {theme} · 解读笔记 · 00 全景与导航

> 生成：{_dt.datetime.now().strftime("%Y-%m-%d %H:%M")}　模式：`{mode}`
> 本笔记由 code_scan + interpret_init 搭骨架，**业务结论需读源码补全**；标注「待确认」处不要直接当事实。

## 一句话系统定位

> 待确认：这是什么系统/工具，服务谁，解决什么问题；与上下游的关系。

## 技术栈与规模

- 主要语言/文件：{langs}
- 接口 {c.get('apis', 0)}、数据表 {c.get('entities', 0)}、任务 {c.get('jobs', 0)}、消息监听 {c.get('listeners', 0)}、页面 {c.get('pages', 0)}、文档 {c.get('docs', 0)}
- 模块数：{len(d.get('modules', []))}（明细与 file:line 见 `gen/code-map.md`）

## 模块地图

| 模块 | 行 | 接口 | 表 | 任务 | 页面 | 建议 |
|---|---:|---:|---:|---:|---:|---|
""" + "\n".join(
        "| [{n}](02-模块详解/{s}.md) | {loc} | {apis} | {ent} | {jobs} | {pages} | {sug} |".format(
            n=m["name"], s=slug(m["name"]), loc=m["loc"], apis=m["apis"],
            ent=m["entities"], jobs=m["jobs"], pages=m["pages"],
            sug=("建议子牌组" if m["name"] in emitted
                 else "内容较多，可按章/组拆" if m.get("suggest_subdeck")
                 else "父级/分组"))
        for m in d.get("modules", [])) + f"""

## 目录骨架（前两层）

{structure_block(d)}

> 职责与「不要动的目录」见 [02-目录结构与模块职责](02-目录结构与模块职责.md)
> （tech 模式为 `06-目录结构与模块职责.md`，inventory 为 `04-目录结构与工程生命周期.md`）。

{read_first}

## 拆牌组建议

- 脚本判断：`{dp.get('mode', 'single')}`，预估 ~{dp.get('estimated_cards', 0)} 张。
- 建议：{dp.get('advice', '')}
- 最终按业务密度与用户确认调整；模块→子牌组名见 `plan/deck-plan.md`。

## 已有文档（先读）

{src_ref(d.get('docs', []), 40)}

## 疑似启动入口 / 配置

{src_ref(d.get('entries', []), 10)}

{src_ref(d.get('configs', []), 20)}
"""

    if mode == "business":
        docs["01-业务主流程.md"] = f"""# {theme} · 01 业务主流程

> 待确认：按角色与时间顺序描述主链路；每个环节给「入口（页面/接口/定时任务）→ 处理（Service/表）→ 结果/状态」。

## 角色与权限

| 角色 | 能做什么 | 数据范围 |
|---|---|---|
| 待确认 | | |

## 主流程步骤

1. **环节一**：待确认（入口 `path:line`、核心表、状态变化）

## 状态机总览

> 待确认：状态枚举、正向流转、回退/作废/重复提交的处理；建议配一张状态图（tree_diagram/Mermaid）。

## 跨模块协作与外部集成

> 待确认：HTTP/消息/文件/AI/第三方系统，失败重试与补偿。
"""
        docs["03-数据模型与状态机.md"] = "# 03 数据模型与状态机\n\n## 扫描到的数据表线索\n\n" + \
            src_ref(d.get("entities", []), 80) + \
            "\n\n> 待确认：表关系、关键字段含义、状态/类型枚举、逻辑删除与租户字段。\n"
        docs["04-接口与集成清单.md"] = "# 04 接口、任务与集成清单\n\n## HTTP 接口（扫描线索）\n\n" + \
            src_ref(d.get("apis", []), 100) + "\n\n## 定时任务\n\n" + \
            src_ref(d.get("jobs", []), 40) + "\n\n## 消息监听\n\n" + \
            src_ref(d.get("listeners", []), 40) + \
            "\n\n> 待确认：每个接口的业务含义、权限、幂等、分页与错误码；脚本结果需复核。\n"
        docs["02-目录结构与模块职责.md"] = f"""# {theme} · 02 目录结构与模块职责

## 目录骨架（前两层）

{structure_block(d)}

> 图版：`python3 $SKILL_DIR/scripts/tree_diagram.py --from-dir <工程根> --depth 2 --expand "<重点模块>" --out figs/目录结构.png`，
> 出图后挂到本章的「目录结构」卡（`--attach gen/cards.json --cards N`）；一张图最多 3 张卡。

## 每个目录负责什么

| 目录 | 职责（一句话） | 入口/关键文件 | 改动落点 | 证据 |
|---|---|---|---|---|
""" + "\n".join(
            "| `%s` | %s | 待确认 | 待确认 | 待确认 |" % (m.get("path") or ".", dir_cell(m.get("path")))
            for m in d.get("modules", [])) + f"""

## 源码 / 产物 / 第三方边界

> 待确认：哪些目录是业务源码、哪些是构建产物（`target`、`dist`）、哪些是宿主框架或第三方包；
> 改错目录是新人最常见的事故，必须写清「不要动」的目录。

## 新人第一天先读哪几个文件

1. 构建文件：
{lifecycle_list(d, 'build', 5)}
2. 应用入口：
{lifecycle_list(d, 'entries', 5)}
3. 一条主链路的 Controller → Service → 页面（读码后补 `file:line`）

## 目录约定与坑

- 待确认：命名约定、生成代码目录、历史遗留目录、被 gitignore 的文档目录（新增文件要 `git add -f`）。
"""

        docs["05-环境搭建与部署.md"] = f"""# 05 环境搭建、构建与部署

## 环境要求

| 项 | 版本/要求 | 从哪确认 |
|---|---|---|
| 运行时（JDK/Node/Python…） | 待确认 | 构建文件 / README |
| 包管理/构建工具 | 待确认 | 构建文件 |
| 数据库/中间件 | 待确认 | 配置文件 / 初始化 SQL |
| 端口 | {ports_inline(d)} | 配置文件 / 启动日志 |

## 构建入口与命令

{lifecycle_list(d, 'build')}

> 待确认：完整命令（含跳过测试、指定 profile）、产物路径、版本号来源、依赖私服/镜像。

## 配置文件与环境变量

{src_ref(d.get('configs', []), 30)}

> 待确认：必填项与默认值、本地/测试/生产差异、密钥怎么给（不要写进仓库）、配置外置方式。

## 本地启动步骤

1. 待确认：起依赖（数据库/缓存/工作流等）
2. 待确认：初始化数据（SQL 脚本或接口）
3. 待确认：起后端（命令、端口、健康检查地址）
4. 待确认：起前端（命令、代理指向、登录账号）
5. 待确认：验证一条主链路（页面 → 接口 → 表）

## 运行脚本

{lifecycle_list(d, 'scripts')}

## 常见启动失败

| 现象 | 根因 | 处置 |
|---|---|---|
| 待确认 | 待确认 | 待确认 |
"""
        docs["07-开发与调试.md"] = """# 07 开发与调试

## 改一个需求，从哪下手

> 待确认：给前后端各一条「改这里 → 影响那里」的路径。
> 例：页面 `views/x/list.vue` → `definePageMeta` 的 url → `XController.list` → `XService` → 表。

## 本地开发循环

- 热更新/重启方式：待确认（前端 dev server？后端热部署？改了配置要不要重启？）
- 改动生效范围：待确认（前端打包产物是否被宿主缓存、后端 jar 是否需要重新 install）
- 多服务联调顺序：待确认

## 调试手段

| 场景 | 手段 | 关键位置 |
|---|---|---|
| 接口入参不对 | 直调接口 / 看请求体原始串 | 待确认 |
| 返回结构不对 | 断点或日志打响应包装 | 待确认 |
| 页面不刷新 | Network + 前端状态模型 | 待确认 |
| 数据不对 | 直接查表 / 开 SQL 日志 | 待确认 |

## 联调依赖与 mock

> 待确认：哪些外部服务本地没有、用什么桩替代、桩的边界（不能进生产）。

## 常见错误与定位顺序

1. 先看现象属于哪一层（页面 / 接口 / 服务 / 存储 / 外部依赖）
2. 每层留一条可复现命令（curl、日志关键字、SQL）
3. 修一层回归上一层，别攒到最后一起验

> 具体踩坑与文档差异记到 `06-现状坑与承接清单.md`，这里只写「怎么调出来」。
"""
        docs["08-工程生命周期管理.md"] = """# 08 工程生命周期管理

## 版本与分支

> 待确认：版本号规则、分支模型、提交信息约定、发布 tag 怎么打。

## 构建 → 发布 → 部署

| 阶段 | 做什么 | 产物/落点 | 谁触发 |
|---|---|---|---|
| 构建 | 待确认 | 待确认 | 待确认 |
| 发布 | 待确认 | 待确认 | 待确认 |
| 部署 | 待确认 | 待确认 | 待确认 |

## 环境差异

> 待确认：本地 / 测试 / 生产在配置、数据、外部依赖、端口上的差异；哪些必须改、哪些必须一致。

## 测试与验收

""" + lifecycle_list(d, 'tests', 20, "_（当前未扫描到测试目录/用例，写明「无自动化测试」及手工冒烟清单）_") + """

- 冒烟清单：登录 → 主链路一条 → 关键写操作 → 统计/列表一致
- 回归范围：改动模块 + 依赖它的上游入口
- 证据留存：命令输出、截图、检查记录（放 `docs/` 或主题目录）

## 变更影响分析与回滚

> 待确认：改表/改接口/改配置分别影响谁；回滚是回包、回库还是回配置；数据迁移是否可逆。

## 运维与交接

- 日志在哪、怎么看
- 健康检查/监控项
- 定时任务与手工补偿
- 交接清单：账号、密钥、部署入口、联系人
"""
        docs["06-现状坑与承接清单.md"] = """# 06 现状坑、文档差异与承接清单

## 文档与代码不一致

| 主题 | 文档说法 | 代码实际 | 位置 | 影响 |
|---|---|---|---|---|
| 待确认 | | | | |

## 已知坑 / 技术债

- 待确认（硬编码、历史表前缀、兼容分支、无事务、循环调用等）

## 新人承接验收

- [ ] 本地跑通并登录
- [ ] 走通一条主业务链路并定位前后端代码
- [ ] 说清核心表、状态机、定时任务与外部依赖
- [ ] 能独立修复一个典型问题并验证
"""
    elif mode == "tech":
        docs["01-分层架构与技术栈.md"] = "# 01 分层架构与技术栈\n\n" + \
            docs["00-全景与导航.md"].split("## 技术栈与规模")[1].split("## ")[0] + \
            "\n> 待确认：各层职责、调用方向、基类/通用封装、模块依赖。\n"
        docs["02-核心机制与调用链.md"] = """# 02 核心机制与调用链

> 待确认：选 2–4 条关键链路（如登录鉴权、核心生成/交易流程、任务调度），
> 按「入口 → 校验 → 服务 → 数据/外部调用 → 返回」记录，贴关键代码与 file:line。

## 链路一：待命名
"""
        docs["03-典型代码模式.md"] = """# 03 典型代码模式（精讲素材）

> 每个模式一张卡：真实代码 5–20 行 + 一句问题 + 2–4 条判据 + 「换写法/删了会怎样」。

## 模式一：待命名
"""
        docs["04-配置部署与中间件.md"] = "# 04 配置、部署与中间件\n\n" + \
            src_ref(d.get("configs", []), 40) + "\n\n> 待确认：数据源/缓存/MQ/注册中心/网关/容器与环境差异。\n"
        docs["05-报错坑与改错题.md"] = """# 05 报错、兼容与改错题素材

| 现象/报错 | 根因 | 处置 | 代码位置 |
|---|---|---|---|
| 待确认 | | | |
"""
        docs["06-目录结构与模块职责.md"] = f"""# 06 目录结构与模块职责

## 目录骨架（前两层）

{structure_block(d)}

> 图版：`tree_diagram.py --from-dir <工程根> --depth 2 --expand "<重点模块>" --out figs/目录结构.png`，
> 出图后挂到「目录结构」卡。

## 目录职责表

| 目录 | 职责 | 关键文件 | 依赖方向 | 证据 |
|---|---|---|---|---|
""" + "\n".join(
            "| `%s` | %s | 待确认 | 待确认 | 待确认 |" % (m.get("path") or ".", dir_cell(m.get("path")))
            for m in d.get("modules", [])) + """

## 源码 / 产物 / 第三方边界

> 待确认：构建产物、生成代码、vendored 依赖、不能改的宿主目录。
"""
        docs["07-环境搭建与开发调试.md"] = f"""# 07 环境搭建与开发调试

## 环境要求

| 项 | 版本/要求 | 从哪确认 |
|---|---|---|
| 运行时 | 待确认 | 构建文件 |
| 依赖服务 | 待确认 | 配置/README |
| 端口 | {ports_inline(d)} | 配置/启动日志 |

## 构建与启动

{lifecycle_list(d, 'build')}

{lifecycle_list(d, 'scripts')}

> 待确认：命令、产物、启动顺序、健康检查。

## 配置项

{src_ref(d.get('configs', []), 30)}

## 调试手段

| 场景 | 手段 | 关键位置 |
|---|---|---|
| 待确认 | 断点/日志/直调 | |

## 常见失败与定位顺序

1. 待确认
"""
        docs["08-构建部署与测试验收.md"] = """# 08 构建、部署与测试验收

## 部署形态

> 待确认：jar/war、容器、静态包、脚本；单机还是多服务。

## 环境差异

| 环境 | 配置差异 | 数据来源 | 外部依赖 |
|---|---|---|---|
| 本地 | 待确认 | | |
| 测试/生产 | 待确认 | | |

## 测试与验收

""" + lifecycle_list(d, 'tests', 20, "_（未扫描到测试；写清手工冒烟清单）_") + """

- 冒烟：核心链路一条 + 关键写操作 + 统计一致
- 回归：改动模块与上游入口
- 证据：命令输出/截图/检查记录

## 发布与回滚

> 待确认：发布步骤、灰度、回滚方式、数据迁移是否可逆。
"""
        docs["09-工程生命周期管理.md"] = """# 09 工程生命周期管理

## 版本与分支

> 待确认：版本号规则、分支模型、发布 tag。

## 变更影响分析

> 待确认：改核心函数/接口/表分别影响哪些调用方与模块；哪些卡要同步更新。

## 维护动作清单

- 依赖升级：待确认
- 配置变更：待确认
- 数据迁移：待确认
- 兼容旧版本：待确认

## 交接清单

- [ ] 能构建、能启动、能跑一条主链路
- [ ] 知道日志/健康检查/部署入口
- [ ] 能判断一次改动的影响范围与回归项
"""
    else:
        docs["01-资产盘点表.md"] = """# 01 工具/项目资产盘点表

| 名称 | 定位 | 技术栈 | 核心功能 | 亮点/指标 | 代码位置 |
|---|---|---|---|---|---|
""" + "\n".join(
            "| %s | 待确认 | 待确认 | 待确认 | 待确认 | `%s` |" % (m["name"], m.get("path", "."))
            for m in d.get("modules", [])) + "\n"
        docs["02-技术栈与依赖.md"] = "# 02 技术栈与依赖\n\n" + \
            "\n".join("- %s：%d 行" % (e, v["loc"]) for e, v in d.get("languages", {}).items()) + \
            "\n\n> 待确认：关键依赖与版本、运行方式。\n"
        docs["03-功能清单与对比.md"] = """# 03 功能清单与同类对比

## 功能点（按模块）

> 待确认：每个工具/模块 3–8 条可考功能点。

## 对比与选型

| 维度 | 本方案 | 同类方案 |
|---|---|---|
| 待确认 | | |
"""
        docs["04-目录结构与工程生命周期.md"] = f"""# 04 目录结构与工程生命周期

## 目录骨架

{structure_block(d)}

## 安装与使用

{lifecycle_list(d, 'build', 10, '构建/安装入口')}

{lifecycle_list(d, 'scripts', 10, '启动脚本')}

> 待确认：安装步骤、依赖、运行方式、权限要求。

## 测试与发布

{lifecycle_list(d, 'tests', 10, '测试线索')}

> 待确认：验证方式、版本发布与升级路径、兼容边界。
"""

    # 模块详解
    for m in d.get("modules", []):
        docs["02-模块详解/%s.md" % slug(m["name"])] = "# %s\n" % m["name"] + module_block(m, mode)

    return docs


def usage_md(theme, root, mode, d):
    scan_flag = " --single-file" if d.get("single_file") else ""
    return f"""# {theme} · 解读笔记与 Anki 出卡

## 这是什么

对 `{root}` 的代码解读产物（模式 `{mode}`）。`解读笔记/` 是面向承接/复习的结构化笔记，
卡片在出包后位于 `gen/`。

## 建议使用顺序

1. 先读 `解读笔记/00-全景与导航.md` 与 `01*`，建立全局；
2. 按模块读 `解读笔记/02-模块详解/`，对照 `gen/code-map.md` 的 file:line 回源码；
3. 把可考判据写成 atoms（`plan/atoms/`），按模块用卡级 `deck` 路由到子牌组；
4. merge → check（`--code-root {root}`）→ build → verify → preview。

## 常用命令

```bash
SK=<技能根>   # SKILL.md 所在目录；下面命令里的 scripts/... 都相对它
TOP=<本目录>   # {root}/anki/{theme}
# 1) 侦察与骨架（已生成可跳过；重跑加 --force，使用说明不会被覆盖）
python3 $SK/scripts/code_scan.py --root "{root}" --theme "{theme}"{scan_flag}
python3 $SK/scripts/interpret_init.py --root "{root}" --theme "{theme}" --mode {mode} \
  --code-map "$TOP/gen/code-map.json"
# 2) 把解读笔记作为 chunks 来源（--out 传 ingest 子目录：ingest_source 直接写 <out>/chunks.json，
#    不会自动再拼一层 ingest；传 $TOP 会落在 $TOP/chunks.json，与下面 --chunks 路径对不上）
python3 $SK/scripts/ingest_source.py --in "$TOP/解读笔记" --out "$TOP/ingest"
# 3) 在 plan/atoms/*.json 写卡后合并（--out 同样传本目录，生成 gen/cards.json）
python3 $SK/scripts/plan_cards.py merge --chunks "$TOP/ingest/chunks.json" \
  --atoms "$TOP"/plan/atoms/*.json --out "$TOP" --deck "{theme}" --style paper
# 4) 代码溯源/模块覆盖校验
python3 $SK/scripts/check_cards.py --cards "$TOP/gen/cards.json" \
  --chunks "$TOP/ingest/chunks.json" --code-root "{root}" --code-map "$TOP/gen/code-map.json"
```

> atoms 的 `chunk_id` 必须存在于 `ingest/chunks.json`，因此先对 `解读笔记/`（或 README）跑 ingest；
> 代码出处写在 atom 的 `source`/`refs`，由 check 的 `--code-root` 校验。
> 框架教学型、要 Category/Chapter 与固定 6 子牌组的代码走读改用 `build_codewalk.py`（轨道 B）。

## 页面截图（解读前端代码工程必含，硬门禁）

口径：只要解读的代码涉及前端页面，笔记中就应尽量包含前端页面截图（无真机截图时用静态网页代码模拟界面，尽量与真机效果一致并截图保存到笔记中）。固定动作：侦察页面 → 填 `plan/pages.json` → 能跑就实拍、不能跑就按现有源码做高保真静态网页模拟 → 看总览图与 `fidelity.unresolved_components` 逐张核对 → 再挂卡写页面卡。

```bash
# 1) 多端页面候选（Web/H5 Vue·React、纯 HTML 业务页、小程序 WXML、Android layout、iOS XIB/Storyboard/SwiftUI）
python3 $SK/scripts/page_replica.py plan --root "{root}" --out "$TOP/plan/pages.json"
# 2) 页面跑不起来（缺私服依赖/后端/设备宿主）：按源码证据静态模拟并挂卡（page_mock）
python3 $SK/scripts/page_replica.py render --plan "$TOP/plan/pages.json" \\
  --out "$TOP/gen/figs/pages" --attach "$TOP/gen/cards.json" --image-prefix figs/pages/
#    页面能在本机真实运行：改用 page_shots.py 实拍（page_live，图注「页面实拍：」开头）
```

- 静态模拟两种写法：`blocks` 声明式；或 `source_html` 块直接指向 `.vue`/`.wxml`（+同名 `.wxss`）/`.html`（+内联或 link CSS）/`.jsx` 源码文件并给 `data`，工具静态展开 `v-for`/`v-if`/模板插值/JSX `map`/三元、渲染 Element/Vant/AntD/uView 常见 UI 组件、递归展开同目录 Vue 子组件与同文件 JSX 函数组件、编译 SCSS/Less 子集并内联本地背景图（统一 `.src-page` 作用域），无需 npm 或手写 HTML；弹窗/抽屉用 `:visible` 对应 `data` 变量设为 `true` 展示打开态；`data` 里的字符串值须同时写进 `sample_texts` 且能在源码行区间找到。
- `page_replica.py plan` 默认每端最佳页保底并跨端/跨模块轮询补足到 20 页（`--max-select` 可调，`--per-platform N` 恢复旧口径）；候选多而选中少时 `code_audit` 会提示 `page_coverage_low`。`page_mock` 图注必须以「页面复刻（静态）：」开头，图注/正文都不得写「实拍 / 真机截图 / 运行截图」；图片顶部自带「页面静态复刻（非真机）· 依据源码绘制」标识条。
- 每页在 `plan/pages.json` 里写 `sources`（源码文件 + 行号），画面文案必须能在源码里找到，示例数据只能走 `sample_texts`；渲染完报告记 `render_mode`/`source_parts`/`sample_texts_used`，先打开 `_contact-sheet.jpg` 逐张核对再写页面卡。
- 检查与交付：`check_cards.py` 自动校验 `plan/pages.json` 与 `_report.json`（缺图、哈希不符、来源不一致、把静态复刻标成实拍都会被拦）。前端工程 `code-map` 有页面候选时必须有非空清单：缺清单报 `page_plan_missing`，空清单（即使写了 `reason`）报 `page_plan_empty_despite_frontend`，`delivery.py` 同样拒绝；确实没有前端页面的工程才写空清单加 `reason`（旧专题用 `--allow-missing-page-shots` 放宽）。

## 维护

源码变更后重跑 `code_scan.py`（已有人工笔记默认保留，新模块补骨架）；
卡面 `source` 写真实相对路径，check 会用 `--code-root` 校验文件是否存在。
"""


def atoms_example(theme, d):
    subs = d.get("deck_plan", {}).get("subdecks", [])
    atoms = []
    for s in subs[:3]:
        atoms.append({
            "chunk_id": "<对应笔记块id>", "type": "qa", "category": theme,
            "deck": s["name"],
            "front": "（示例）%s 模块的核心职责与主流程是什么？" % s["module"],
            "back": "<ul><li>待读码补全：入口与主链路</li><li>关键表/状态/异常回退</li></ul>",
            "source": "path/to/Controller.java"})
    if not atoms:
        atoms.append({
            "chunk_id": "<id>", "type": "qa", "category": theme,
            "front": "（示例）这个系统的主流程分哪几步？",
            "back": "<ul><li>步骤一</li><li>步骤二</li></ul>"})
    if d.get("single_file"):
        # 单文件应用至少给一张代码示例卡样板：字段用法见 references/code-cards.md
        f = d["single_file"].get("file", "index.html")
        atoms.append({
            "chunk_id": "<id>", "type": "code", "category": "渲染管线",
            "front": "（示例）页面是怎么被路由表驱动渲染出来的？",
            "code": "function render() {\n  待替换：从源码复制的真实片段\n  ⋮\n  $('#view').innerHTML = r.render();\n}",
            "code_lang": "javascript", "code_ref": "%s:起始行-结束行" % f,
            "code_notes": [{"line": 0, "text": "（示例）这条注释回答「这行在干什么」"},
                           {"line": 0, "text": "（示例）这条回答「改这里会怎样」"}],
            "back": "<ol><li>整页重绘，不是组件级更新</li><li>渲染后同步顶栏</li></ol>",
            "source": "%s:起始行-结束行" % f,
            "refs": [{"path": f, "line_start": 1, "line_end": 1, "symbol": "render"}]})
    return {"atoms": atoms}


def build_scope_md(theme, root, d, mode):
    """00-scope.md：先定类型与边界，再读码；凭据只写位置不写值。"""
    prof = d.get("project_profile") or {}
    ptype = prof.get("project_type") or "待确认"
    stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# %s · 00 范围与边界（scope）" % theme, "",
        "> 生成：%s　模式：`%s`" % (stamp, mode),
        "- 工程根：`%s`" % root,
        "- 工程类型：`%s`%s" % (ptype, "（自动判定待确认）" if prof.get("needs_confirm") else ""),
        "- 本轮范围：待确认（列出本次交付的目录/模块/链路；其余列入「未覆盖/二期」）",
        "- 版本假设：待确认（多端/多版本时按「端 × 子工程 × 版本」分行）",
        "- 排除项：`.git/.svn/node_modules/dist/build/unpackage/PodsVendor/第三方库` 与宿主/框架生成物",
        "",
        "## 子应用/子工程边界", "",
    ]
    subs = prof.get("subapps") or []
    if subs:
        lines += ["| 路径 | 类型/端 | 框架 | 版本 | 构建入口 | 路由入口 | 本轮范围 | 备注 |",
                  "|---|---|---|---|---|---|---|---|"]
        for s in subs[:40]:
            lines.append("| `%s` | %s | %s | %s | %s | %s | 待确认 | %s |" % (
                s.get("path", ""), s.get("type", ""), s.get("framework", ""), s.get("version", ""),
                s.get("build_cmd", ""), s.get("route_entry", ""), "；".join(s.get("notes") or [])))
    else:
        lines.append("- 未识别到独立子应用（根目录即工程）；范围待确认。")
    lines += ["", "## 路由/构建与开关线索", ""]
    routes = prof.get("routes") or {}
    mini = routes.get("miniprogram") or {}
    uni = routes.get("uni_app") or {}
    lines += [
        "- 小程序：主包 %d 页 / 分包 %d 页（共 %d）" % (
            mini.get("main_pages", 0), mini.get("sub_pages", 0), mini.get("total_pages", 0)),
        "- uni-app：pages.json %d 页；router.js %d 个" % (
            uni.get("pages_json_pages", 0), len(uni.get("router_files") or [])),
        "- 多端矩阵 %d 行；风险开关 %d 处；凭据/内网地址位置 %d 处（已脱敏，仅位置）" % (
            len(routes.get("matrix") or []), len(prof.get("risk_flags") or []), len(prof.get("secrets") or [])),
    ]
    if prof.get("risk_flags"):
        lines += ["", "| 开关 | 默认值 | 位置 |", "|---|---|---|"]
        for f in prof["risk_flags"][:15]:
            lines.append("| `%s` | `%s` | `%s:%s` |" % (f["name"], f["value"], f["file"], f["line"]))
    if prof.get("secrets"):
        lines += ["", "凭据/内网地址只记录位置与类别（不复制原值）："]
        for s in prof["secrets"][:20]:
            lines.append("- `%s:%s`（%s）" % (s["file"], s["line"], s["kind"]))
    lines += [
        "", "## 脱敏与证据声明", "",
        "- 不把真实 token/password/AESKey/内网 IP/账号口令写入解读笔记、卡片或截图。",
        "- 所有业务结论带 `file:line`；无法核对的写「待确认」，注释不作为证据。",
        "- 页面截图区分 `页面实拍：` 与 `页面复刻（静态）：`；静态复刻不得写成真机/运行截图。",
        "",
        "## 七维交付清单（缺维必须写「不适用 + 依据」）", "",
        "- [ ] 功能：页面清单/角色入口/交互状态/核心链路 + 前端页面截图（尽量包含；无真机用高保真静态模拟）",
        "- [ ] 架构：架构图/目录图/流程/时序/状态机/ER 图",
        "- [ ] 代码：8–12 张文字代码卡 + 按需 0–5 张代码截图",
        "- [ ] 语法：6–12 张语法卡（语言基础/框架机制/构建配置，绑定真实代码）",
        "- [ ] 库表：表/实体/字段/索引/关联/ER/读写路径；无库写存储键",
        "- [ ] 接口：接口清单/请求封装/调用链；无接口写纯前端/内存数据",
        "- [ ] 逻辑：流程/规则表/状态机/校验矩阵/异常分支/风险点",
        "",
        "不适用记录示例：库表不适用：纯前端无数据库，数据存于 localStorage（`path/to/file.js:12`）。",
    ]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True)
    ap.add_argument("--theme", default=None)
    ap.add_argument("--out", default=None, help="产物根目录，默认 <root>/anki/<theme>")
    ap.add_argument("--mode", choices=MODES, default="business")
    ap.add_argument("--code-map", dest="code_map", default=None)
    ap.add_argument("--force", action="store_true", help="重写已存在的骨架（使用说明除外）")
    args = ap.parse_args()

    root = os.path.abspath(os.path.expanduser(args.root))
    theme = args.theme or os.path.basename(root.rstrip("/"))
    out = args.out or os.path.join(root, "anki", theme)
    cm_path = args.code_map or os.path.join(out, "gen", "code-map.json")
    if not os.path.isfile(cm_path):
        raise SystemExit("缺少 %s；先运行 code_scan.py" % cm_path)
    d = json.load(open(cm_path, encoding="utf-8"))

    notes_dir = os.path.join(out, "解读笔记")
    status = {}
    for relp, content in build_docs(theme, d, args.mode).items():
        status[relp] = write_if_absent(os.path.join(notes_dir, relp), content, args.force)

    # 工程画像与边界声明（00-scope.md）；老 code-map 无 project_profile 时仍生成范围骨架
    prof = d.get("project_profile")
    if not prof:
        pp = os.path.join(out, "gen", "project_profile.json")
        if os.path.isfile(pp):
            try:
                prof = json.load(open(pp, encoding="utf-8"))
            except (ValueError, OSError):
                prof = None
    scope_d = dict(d)
    if prof:
        scope_d["project_profile"] = prof
        os.makedirs(os.path.join(out, "plan"), exist_ok=True)
        write_if_absent(os.path.join(out, "plan", "code-profile.json"),
                        json.dumps(prof, ensure_ascii=False, indent=2) + "\n", args.force)
    status["00-scope.md"] = write_if_absent(
        os.path.join(notes_dir, "00-scope.md"), build_scope_md(theme, root, scope_d, args.mode), args.force)

    # deck-plan + atoms 示例 + 目录
    os.makedirs(os.path.join(out, "figs"), exist_ok=True)
    os.makedirs(os.path.join(out, "plan", "atoms"), exist_ok=True)
    os.makedirs(os.path.join(out, "gen"), exist_ok=True)
    dp = d.get("deck_plan", {})
    plan_lines = ["# 子牌组规划（建议）", "", dp.get("advice", ""), ""]
    subs = dp.get("subdecks", [])
    if subs:
        plan_lines += ["| 子牌组全名 | 模块 | 建议 id | 预估卡 |", "|---|---|---:|---:|"]
        for s in subs:
            plan_lines.append("| `%s` | %s | %d | ~%d |" % (
                s["name"], s["module"], s["id"], s["est_cards"]))
    else:
        plan_lines += [
            "当前没有达到拆分阈值的独立模块，建议先保持**单牌组**：",
            "",
            "- 用 atoms 的 `category`/标签或预览 `group` 做分组；",
            "- 若解读笔记本身有清晰目录/章节，merge 时加 `--subdeck chapter` 按章节拆；",
            "- 若后续补读的模块预估 ≥10 卡（或 ≥3000 行、≥12 个接口），再回到本文件更新拆分。",
        ]
    write_if_absent(os.path.join(out, "plan", "deck-plan.md"),
                    "\n".join(plan_lines) + "\n", args.force)
    # 放在 atoms/ 目录外，避免被 merge 的 plan/atoms/*.json 通配当成真实原子（占位 chunk_id 会报错）
    write_if_absent(os.path.join(out, "plan", "atoms-example.json"),
                    json.dumps(atoms_example(theme, d), ensure_ascii=False, indent=2),
                    args.force)
    usage_path = os.path.join(out, "使用说明.md")
    write_if_absent(usage_path, usage_md(theme, root, args.mode, d), False)

    print(json.dumps({"out": out, "notes_dir": notes_dir, "mode": args.mode,
                      "written": sum(v == "written" for v in status.values()),
                      "kept": sum(v == "kept" for v in status.values()),
                      "files": sorted(status)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
