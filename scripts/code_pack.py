#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成脱敏 Context Pack（AI 输入包）：边界声明 + 目录树 + 代码地图 + 按链路切片 + 七维设计输入。

只读被解读工程；凭据替换为 <redacted>，报告只记录位置与类别，不保存原值。
用法：
  python3 code_pack.py --root <repo> --out <主题>/plan/context-pack --theme <主题> \
      [--code-map <gen/code-map.json>] [--profile <gen/project_profile.json>] \
      [--only a,b] [--max-files 8] [--max-lines-per-file 500]
"""

import argparse
import json
import os
import re
import shutil
from pathlib import Path

import code_profile as cp


TEXT_EXTS = {".js", ".jsx", ".ts", ".tsx", ".vue", ".wxml", ".wxss", ".json", ".java",
             ".kt", ".xml", ".gradle", ".kts", ".sql", ".html", ".htm", ".py",
             ".properties", ".yml", ".yaml", ".sh", ".md"}


def _read(path, limit=None):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            if limit:
                return [next(f, "") for _ in range(limit)]
            return f.read()
    except OSError:
        return None


def _line_of_file(path, limit=4000):
    try:
        lines = []
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for _ in range(limit):
                ln = f.readline()
                if not ln:
                    break
                lines.append(ln.rstrip("\n"))
        return lines
    except OSError:
        return []


def build_tree(root, only=None, max_entries=360):
    lines = [os.path.basename(root.rstrip(os.sep)) + "/"]
    count = 0

    def walk(d, prefix, depth):
        nonlocal count
        try:
            entries = sorted(os.listdir(d))
        except OSError:
            return
        dirs, files = [], []
        for name in entries:
            if name.startswith(".") or name in cp.SKIP_DIRS:
                continue
            full = os.path.join(d, name)
            rp = cp.rel(full, root)
            if only and rp:
                if not any(rp == o or rp.startswith(o + "/") or o.startswith(rp + "/") for o in only):
                    continue
            if os.path.isdir(full):
                dirs.append(name)
            elif os.path.splitext(name)[1].lower() in TEXT_EXTS or name in ("Dockerfile", "README.md"):
                files.append(name)
        # 目录在前，文件最多列 6 个，控制输出体积
        for i, name in enumerate(dirs[:30]):
            if count >= max_entries:
                lines.append(prefix + "└── ...（已截断）")
                return
            full = os.path.join(d, name)
            lines.append(prefix + ("└── " if i == len(dirs[:30]) - 1 and not files else "├── ") + name + "/")
            count += 1
            if depth < 2:
                walk(full, prefix + "    ", depth + 1)
        for i, name in enumerate(files[:6]):
            if count >= max_entries:
                lines.append(prefix + "└── ...（已截断）")
                return
            lines.append(prefix + ("└── " if i == len(files[:6]) - 1 else "├── ") + name)
            count += 1

    walk(root, "", 1)
    return "\n".join(lines) + "\n"


def _collect_candidates(root, profile, code_map, only):
    """按七维阅读优先级收集候选相对路径。"""
    ranked = {}
    def add(rp, score, reason):
        if not rp or rp.startswith("/") or ".." in rp:
            return
        rp = rp.replace("\\", "/")
        if only and not any(rp == o or rp.startswith(o + "/") for o in only):
            return
        full = os.path.join(root, rp)
        if not os.path.isfile(full):
            return
        low = rp.lower()
        if low.endswith((".min.js", ".min.css")) or any("/" + d + "/" in "/" + low for d in ("node_modules", "vendor", "dist", "build", "unpackage")):
            return
        ent = ranked.setdefault(rp, {"file": rp, "score": 0, "reasons": []})
        ent["score"] = max(ent["score"], score)
        if reason not in ent["reasons"]:
            ent["reasons"].append(reason)

    # 路由/页面入口
    for s in profile.get("subapps") or []:
        p = s.get("path") or "."
        for fn in ("app.json", "pages.json", "manifest.json", "project.config.json"):
            add((p.rstrip("/") + "/" + fn).lstrip("./"), 100, "路由/应用入口")
    for r in ((profile.get("routes") or {}).get("uni_app") or {}).get("router_files") or []:
        add(r.get("file"), 95, "uni-app router.js 路由来源")
    for r in ((profile.get("routes") or {}).get("oa") or {}).get("readmes") or []:
        add(r.get("file"), 45, "页面配置线索")
    # 请求封装、开关/配置、密钥位置（只给位置文件路径用于阅读，不贴值）
    for w in ((profile.get("api_inventory") or {}).get("wrappers") or []):
        add(w.get("file"), 85, "请求封装")
    for rf in profile.get("risk_flags") or []:
        add(rf.get("file"), 72, "环境/调试开关")
    # 七维线索文件
    for e in (profile.get("api_inventory") or {}).get("endpoints") or []:
        add(e.get("file"), 70, "接口定义")
    for e in (profile.get("data_model") or {}).get("tables") or []:
        add(e.get("file"), 72, "库表/实体")
    for e in (profile.get("data_model") or {}).get("storage_keys") or []:
        add(e.get("file"), 62, "存储键")
    for s in profile.get("syntax_candidates") or []:
        for ex in s.get("examples") or []:
            add(ex.get("file"), 55, "语法示例：" + s.get("label", ""))
    for h in profile.get("logic_hints") or []:
        add(h.get("file"), 50, "逻辑/校验")
    # code-map 的接口/实体/入口/配置/页面线索
    for key, score, reason in (("apis", 68, "接口"),
                               ("entities", 68, "实体/表"),
                               ("entries", 64, "入口"),
                               ("configs", 60, "配置"),
                               ("mapper_xml", 60, "Mapper XML"),
                               ("pages", 58, "页面"),
                               ("page_candidates", 56, "页面候选")):
        for item in (code_map or {}).get(key) or []:
            if isinstance(item, dict):
                rp = item.get("file") or item.get("path") or item.get("rel")
            else:
                rp = item
            add(rp, score, reason)
    # 兜底：按代码体量挑大文件（排除文档类）
    for rp, ent in _walk_code_files(root, only)[:60]:
        add(rp, 20 + min(30, ent // 80), "真实源码（篇幅优先）")
    # 同分时优先有代表性入口/资源文件
    return sorted(ranked.values(), key=lambda x: (-x["score"], x["file"]))


def _walk_code_files(root, only=None):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = cp.rel(dirpath, root)
        if only and rel_dir != "." and not any(
                rel_dir == o or rel_dir.startswith(o + "/") or o.startswith(rel_dir + "/") for o in only):
            dirnames[:] = []
            continue
        kept = []
        for d in dirnames:
            if d in cp.SKIP_DIRS or d.startswith("."):
                continue
            child = d if rel_dir == "." else rel_dir + "/" + d
            if only and not any(child == o or child.startswith(o + "/") or o.startswith(child + "/") for o in only):
                continue
            kept.append(d)
        dirnames[:] = kept
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in TEXT_EXTS or ".min." in fn.lower():
                continue
            rp = cp.rel(os.path.join(dirpath, fn), root)
            try:
                with open(os.path.join(dirpath, fn), encoding="utf-8", errors="ignore") as fh:
                    n = sum(1 for _ in fh)
            except OSError:
                continue
            out.append((rp, n))
    return sorted(out, key=lambda x: -x[1])


def _runtime_md(profile):
    lines = ["# 运行与截图准备", "", "> 仅记录从构建文件/画像推断的入口与命令；未实际执行的一律标「未验证」。", ""]
    cmds = []
    for b in profile.get("build_matrix") or []:
        if b.get("kind") == "package.json" and b.get("scripts"):
            for s in b["scripts"][:8]:
                cmds.append("- `%s`：`%s`（`%s/package.json`）" % (s["script"], s["command"], b.get("path") or "."))
        elif b.get("kind") == "pom.xml" and b.get("build_cmd"):
            cmds.append("- Maven：`mvn package`（`%s/pom.xml`，未验证）" % (b.get("path") or "."))
    if not cmds:
        cmds.append("- 未从构建文件识别到启动命令，请读 README/脚本后补；未运行的命令标「未验证」。")
    lines += cmds
    lines += [
        "", "## 页面截图口径", "",
        "- 能真实运行：`page_shots.py` 实拍，`image_origin=page_live`，图注以「页面实拍：」开头。",
        "- 缺私服依赖/后端/设备宿主：`page_replica.py render` 静态复刻，`image_origin=page_mock`，图注以「页面复刻（静态）：」开头；严禁写成实拍/真机/运行截图。",
        "- 先填 `plan/pages.json`（sources 带文件+行号，画面文案可在源码区间找到），再看 `_contact-sheet.jpg` 逐张核对。",
        "", "## 代码/工程图", "",
        "- 代码截图：`code_shots.py plan --cards gen/cards.json` → 勾选 selected → `render`。",
        "- 架构/流程/时序/ER：`code_figure.py render --type ...`；目录图 `tree_diagram.py --from-dir ...`。",
    ]
    return "\n".join(lines) + "\n"


def _constraints_md(theme, profile):
    return f"""# 约束与输出格式（{theme}）

## 硬约束
1. 只写能由 `file:line` 或输入材料直接核对的事实；核对不了的写「待确认（原因）」。
2. 所有接口路径、字段名、返回码、状态枚举、数字逐字回源码核对；注释不作为证据。
3. 不把真实 token/password/AESKey/内网 IP/账号口令写入笔记、卡片、截图；本包中已替换为 `<redacted>`。
4. 页面截图区分 `page_live` 实拍与 `page_mock` 静态复刻；静态复刻不得写成实拍/真机/运行截图。
5. 建议标 `[AI建议]`，运行态行为标 `[运行态需验证]`，业务口径标 `[业务待确认]`。
6. 代码片段 ≤18 行、单行 ≤72 字符，逐行命中 `code_ref` 区间；代码截图 20–50 行上下文。

## 七维交付清单（缺维写「不适用 + 依据」）
- [ ] 功能：页面清单 + 前端页面截图（有页面时必含）
- [ ] 架构：架构图/目录图/流程/时序/状态机/ER 图
- [ ] 代码：8–12 张文字代码卡 + 0–5 张代码截图
- [ ] 语法：6–12 张语法卡（语言基础/框架机制/构建配置，绑定真实代码）
- [ ] 库表：表/实体/字段/索引/关联/ER/读写路径；无库写存储键
- [ ] 接口：接口清单/请求封装/调用链；无接口写「纯前端/内存数据」
- [ ] 逻辑：流程/规则表/状态机/校验矩阵/异常分支/风险点

## atoms 字段约定
- 通用：`dim` ∈ `function|architecture|code|syntax|data|api|logic`；`source`/`refs` 带 `file:line`。
- 代码卡：`type: "code"`、`code`、`code_lang`、`code_ref`、`code_notes`、可选 `code_result`。
- 语法卡：`dim: "syntax"`、`lang`、`syntax_concept`、`syntax_category`（`language|framework|build`），必须绑定本工程代码。
- 不适用：在 `解读笔记/` 写明「某维不适用：依据…」，或在 `plan/content-coverage.json` 写 `{{"not_applicable": {{"data": "…"}}}}`。

## 本工程画像摘要
- 类型：`{profile.get('project_type')}`（needs_confirm={profile.get('needs_confirm')}）
- 子应用/子工程：{len(profile.get('subapps') or [])} 个
- 风险开关：{len(profile.get('risk_flags') or [])} 处；凭据/内网地址位置：{len(profile.get('secrets') or [])} 处（已脱敏）
"""


def _design_inputs_md(profile):
    r = profile.get("routes") or {}
    mini = r.get("miniprogram") or {}
    uni = r.get("uni_app") or {}
    dm = profile.get("data_model") or {}
    api = profile.get("api_inventory") or {}
    lines = ["# 七维设计输入（线索，不是结论）", "",
             "> 全部线索需回源码/截图核对；数字与清单以读码结果为准。", ""]
    lines += ["## ① 功能 / 页面与截图", "",
              "- 页面候选数：%s" % (profile.get("content_candidates") or {}).get("pages"),
              "- 小程序：主包 %d 页 / 分包 %d 页（共 %d）" % (
                  mini.get("main_pages", 0), mini.get("sub_pages", 0), mini.get("total_pages", 0)),
              "- uni-app：pages.json %d 页；router.js %d 个（估算 %d 页）" % (
                  uni.get("pages_json_pages", 0), len(uni.get("router_files") or []), uni.get("router_pages", 0)),
              "- 页面候选文件：%s" % "、".join("`%s`" % x.get("file") for x in ((profile.get("content_candidates") or {}).get("page_sources") or [])[:10]) or "—"]
    lines += ["", "## ② 架构 / 图示候选", ""]
    for f in (profile.get("content_candidates") or {}).get("figures") or []:
        lines.append("- `%s`" % f)
    lines += ["", "## ③ 代码精讲候选（按篇幅/入口，需按业务链筛选）", ""]
    for f in (profile.get("content_candidates") or {}).get("code") or []:
        lines.append("- `%s`" % f.get("file") if isinstance(f, dict) else "- `%s`" % f)
    lines += ["", "## ④ 语法基础候选（D11：每个候选绑定 examples 的 file:line）", ""]
    for s in profile.get("syntax_candidates") or []:
        exs = "、".join("`%s:%s`" % (e["file"], e["line"]) for e in (s.get("examples") or [])[:3])
        lines.append("- `%s`（%s，%s/%s，命中 %d）：%s" % (
            s["concept"], s["label"], s["category"], s["lang"], s["hits"], exs or "—"))
    if not profile.get("syntax_candidates"):
        lines.append("- 未扫描到语法候选，需人工读码补充或说明不适用")
    lines += ["", "## ⑤ 库表 / 存储", "",
              "- 存储形态：`%s`" % dm.get("storage_kind"),
              "- 表/实体：%d；存储键：%d" % (len(dm.get("tables") or []), len(dm.get("storage_keys") or []))]
    for t in (dm.get("tables") or [])[:20]:
        lines.append("- 表 `%s`（`%s:%s`）" % (t.get("table"), t.get("file"), t.get("line")))
    for k in (dm.get("storage_keys") or [])[:20]:
        lines.append("- 存储键 `%s`（`%s:%s`）" % (k.get("key"), k.get("file"), k.get("line")))
    lines += ["", "## ⑥ 接口", "",
              "- 后端接口注解：%d；前端调用：%d；请求封装：%d（未被引用 %d）" % (
                  len(api.get("endpoints") or []), api.get("frontend_calls", 0),
                  len(api.get("wrappers") or []), len(api.get("unused_wrappers") or []))]
    for e in (api.get("endpoints") or [])[:20]:
        lines.append("- `%s %s`（`%s:%s`）" % (e.get("method"), e.get("path"), e.get("file"), e.get("line")))
    for w in api.get("wrappers") or []:
        lines.append("- 封装 `%s:%s` 被引用 %d 个文件%s" % (
            w.get("file"), w.get("line"), w.get("references", 0),
            "（未被引用）" if w in (api.get("unused_wrappers") or []) else ""))
    lines += ["", "## ⑦ 逻辑 / 校验 / 风险线索", ""]
    for h in (profile.get("logic_hints") or [])[:30]:
        lines.append("- %s `%s`（`%s:%s`）" % (h.get("kind"), h.get("name"), h.get("file"), h.get("line")))
    if profile.get("risk_flags"):
        lines.append("\n开关默认值：")
        for f in profile["risk_flags"][:15]:
            lines.append("- `%s` = `%s`（`%s:%s`）" % (f["name"], f["value"], f["file"], f["line"]))
    lines.append("\n凭据/内网地址只记位置：")
    for s in (profile.get("secrets") or [])[:20]:
        lines.append("- `%s:%s`（%s）" % (s["file"], s["line"], s["kind"]))
    return "\n".join(lines) + "\n"


def generate_pack(root, out, theme=None, code_map=None, profile=None, only=None,
                  max_files=8, max_lines=500):
    root = os.path.abspath(os.path.expanduser(root))
    out = os.path.abspath(os.path.expanduser(out))
    theme = theme or os.path.basename(root.rstrip("/"))
    only = [x.strip().strip("/") for x in (only or []) if x.strip()]
    os.makedirs(out, exist_ok=True)
    cands = _collect_candidates(root, profile, code_map, only)
    chosen = cands[:max(1, max_files)]
    excerpts_dir = os.path.join(out, "03-excerpts")
    if os.path.isdir(excerpts_dir):
        shutil.rmtree(excerpts_dir)
    os.makedirs(excerpts_dir, exist_ok=True)
    redactions, excerpts = [], []
    for idx, c in enumerate(chosen, 1):
        full = os.path.join(root, c["file"])
        raw_lines = _line_of_file(full, limit=max_lines + 1)
        if not raw_lines:
            continue
        truncated = len(raw_lines) > max_lines
        raw_lines = raw_lines[:max_lines]
        out_lines, red = [], []
        for i, line in enumerate(raw_lines, 1):
            kinds = cp.find_secrets_in_line(line)
            if kinds:
                for kind in kinds:
                    red.append({"file": c["file"], "line": i, "kind": kind})
                line = cp.redact_line(line)
            out_lines.append("%5d  %s" % (i, line))
        safe = re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", c["file"]).strip("_")[:60] or "excerpt"
        fname = "%02d-%s.md" % (idx, safe)
        header = ["# %02d. `%s`" % (idx, c["file"]), "",
                  "> 来源：`%s:1-%d`；用途：%s；%s" % (
                      c["file"], len(raw_lines), "、".join(c["reasons"]),
                      "仅前 %d 行，文件尚未结束" % max_lines if truncated else "已到文件末尾"),
                  "> 原始行号保留在左侧；`<redacted>`/`<redacted-ip>` 为脱敏占位。", "", "```text"]
        content = "\n".join(header + out_lines + ["```", ""])
        Path(excerpts_dir, fname).write_text(content, encoding="utf-8")
        redactions.extend(red)
        excerpts.append({"file": fname, "source_file": c["file"], "lines": len(raw_lines),
                         "truncated": truncated, "reasons": c["reasons"],
                         "redacted": len(red)})

    Path(out, "00-scope.md").write_text(_scope_md(root, theme, profile), encoding="utf-8")
    Path(out, "01-tree.txt").write_text(build_tree(root, only), encoding="utf-8")
    cm = code_map if code_map is not None else {"theme": theme, "project_profile": profile}
    Path(out, "02-code-map.json").write_text(
        json.dumps(cm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.makedirs(os.path.join(out, "04-runtime"), exist_ok=True)
    Path(out, "04-runtime", "README.md").write_text(_runtime_md(profile), encoding="utf-8")
    Path(out, "05-constraints.md").write_text(_constraints_md(theme, profile), encoding="utf-8")
    Path(out, "06-design-inputs.md").write_text(_design_inputs_md(profile), encoding="utf-8")
    report = {
        "root": root, "theme": theme, "out": out,
        "project_type": profile.get("project_type"),
        "excerpts": excerpts,
        "redactions": redactions,
        "redaction_count": len(redactions),
        "note": "凭据只记录位置与类别，脱敏值已替换为 <redacted>/<redacted-ip>，本报告不含原值。",
    }
    Path(out, "redaction-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def _scope_md(root, theme, profile):
    lines = ["# 范围与边界（%s）" % theme, "",
             "- 工程根：`%s`" % root,
             "- 工程类型：`%s`%s" % (profile.get("project_type"), "（自动判定待确认）" if profile.get("needs_confirm") else ""),
             "- 本轮范围：待确认（按 --only 或手工指定）",
             "- 排除项：`.git/.svn/node_modules/dist/build/unpackage/PodsVendor/第三方库` 与生成物",
             "- 脱敏声明：本包凭据/内网地址已替换为 `<redacted>`/`<redacted-ip>`；报告只保留位置与类别。",
             "- 版本假设：待确认（多端/多版本按「端 × 子工程 × 版本」分行）", "",
             "## 子应用边界", ""]
    subs = profile.get("subapps") or []
    if subs:
        lines += ["| 路径 | 类型/端 | 框架 | 版本 | 构建 | 路由入口 | 备注 |", "|---|---|---|---|---|---|---|"]
        for s in subs[:30]:
            lines.append("| `%s` | %s | %s | %s | %s | %s | %s |" % (
                s.get("path", ""), s.get("type", ""), s.get("framework", ""), s.get("version", ""),
                s.get("build_cmd", ""), s.get("route_entry", ""), "；".join(s.get("notes") or [])))
    else:
        lines.append("- 未识别到子应用（根目录即工程）")
    lines += ["", "## 必做七维", "",
              "功能（含页面截图）/ 架构（架构图等）/ 代码（代码卡/截图/详细解读）/ 语法（编码基础）/ 库表 / 接口 / 逻辑；不适用需写依据。"]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--theme", default=None)
    ap.add_argument("--code-map", dest="code_map", default=None)
    ap.add_argument("--profile", default=None)
    ap.add_argument("--only", default="")
    ap.add_argument("--max-files", dest="max_files", type=int, default=8)
    ap.add_argument("--max-lines-per-file", dest="max_lines", type=int, default=500)
    ap.add_argument("--max-files-scan", dest="max_scan", type=int, default=12000)
    args = ap.parse_args(argv)
    root = os.path.abspath(os.path.expanduser(args.root))
    if not os.path.isdir(root):
        raise SystemExit("工程目录不存在：%s" % root)
    only = [x.strip() for x in args.only.split(",") if x.strip()]
    code_map = None
    if args.code_map and os.path.isfile(args.code_map):
        code_map = json.load(open(args.code_map, encoding="utf-8"))
    profile = None
    if args.profile and os.path.isfile(args.profile):
        profile = json.load(open(args.profile, encoding="utf-8"))
    if profile is None and isinstance(code_map, dict) and isinstance(code_map.get("project_profile"), dict):
        profile = code_map["project_profile"]
    if profile is None:
        out = os.path.abspath(os.path.expanduser(args.out))
        profile = cp.scan_profile(root, only=only, exclude_abs=[out], max_files=args.max_scan)
    report = generate_pack(root, args.out, theme=args.theme, code_map=code_map,
                           profile=profile, only=only, max_files=args.max_files,
                           max_lines=args.max_lines)
    print(json.dumps({"out": report["out"], "project_type": report["project_type"],
                      "excerpts": len(report["excerpts"]),
                      "redaction_count": report["redaction_count"],
                      "files": sorted(os.listdir(report["out"]))}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    main()