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

MODES = ("business", "tech", "inventory")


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
    c = d.get("counts", {})
    langs = "、".join("%s(%d行)" % (e, v["loc"]) for e, v in
                     list(d.get("languages", {}).items())[:6]) or "待识别"
    dp = d.get("deck_plan", {})
    emitted = {s.get("module") for s in dp.get("subdecks", [])}
    if mode == "business":
        read_first = """## 业务主流程（先读这里）

> 待确认：用 5–8 步写清主链路（如：下单 → 校验 → 支付 → 履约 → 结算），
> 每步标注入口页面/接口/任务，详见 [01-业务主流程](01-业务主流程.md)。"""
    elif mode == "tech":
        read_first = """## 核心执行链路（先读这里）

> 待确认：选 2–4 条主链路，按「入口/CLI → 关键函数 → 数据结构/外部调用 → 产物」描述，
> 详见 [02-核心机制与调用链](02-核心机制与调用链.md) 与 [01-分层架构与技术栈](01-分层架构与技术栈.md)。"""
    else:
        read_first = """## 资产盘点总表（先读这里）

> 先看 [01-资产盘点表](01-资产盘点表.md)，再按模块读 `02-模块详解/`；
> 每个工具/项目的定位、技术栈、能力边界与差异在盘点表中补齐。"""
    docs = {}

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
        docs["05-环境搭建与部署.md"] = f"""# 05 环境搭建与部署

## 配置文件

{src_ref(d.get('configs', []), 30)}

> 待确认：JDK/Node/数据库/中间件版本、初始化 SQL、必填环境变量、启动顺序、常见启动失败。

## 本地启动步骤

1. 待确认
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

    # 模块详解
    for m in d.get("modules", []):
        docs["02-模块详解/%s.md" % slug(m["name"])] = "# %s\n" % m["name"] + module_block(m, mode)

    return docs


def usage_md(theme, root, mode, d):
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
SK=~/.agents/skills/anki-card-generator
TOP=<本目录>   # {root}/anki/{theme}
# 1) 侦察与骨架（已生成可跳过；重跑加 --force，使用说明不会被覆盖）
python3 $SK/scripts/code_scan.py --root "{root}" --theme "{theme}"
python3 $SK/scripts/interpret_init.py --root "{root}" --theme "{theme}" --mode {mode} \
  --code-map "$TOP/gen/code-map.json"
# 2) 把解读笔记作为 chunks 来源（--out 传本目录，生成 ingest/chunks.json）
python3 $SK/scripts/ingest_source.py --in "$TOP/解读笔记" --out "$TOP"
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
    return {"atoms": atoms}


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
