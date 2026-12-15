#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill_scan.py —— 技能工程侦察（Track E：Skill 工程解读）

面向「一堆 SKILL.md + commands/agents/rules + 安装脚本」的技能仓库，
只做只读扫描与启发式统计，产出机器可读的 skill-map.json 与人读的 skill-map.md。

它回答：
  - 这个技能仓库由哪些层组成（命令 / 智能体 / 规则 / 技能 / 知识 / 脚本）
  - 每个技能是否有合法 frontmatter、描述是否过长、名称是否与目录一致
  - 技能包清单与目录是否漂移（列出未入包 / 包内缺失）
  - 安装、升级、恢复、IDE 部署的生命周期入口
  - 明显的工程质量与供应链风险（http、curl|bash、无校验、rm -rf 范围）

用法：
  python3 skill_scan.py --root /path/to/skill-repo [--out /path/to/gen] [--theme 名称]

设计口径：所有结论都是「线索」，不是事实判决；写卡前要回读对应文件确认。
"""

import argparse
import datetime as _dt
import json
import os
import re
import sys

try:
    import yaml  # 可选；没有就走轻量解析
except Exception:  # pragma: no cover
    yaml = None

SKIP_DIRS = {".git", ".svn", "node_modules", "__pycache__", ".idea", ".vscode",
             "dist", "build", "target", "vendor", ".venv", "venv", "temp", "tmp"}
ASSET_DIRS = ("commands", "agents", "rules", "skills", "knowledge", "scripts",
              "config", "codex", "templates", "references", "sub-skills")
TEXT_EXT = {".md", ".markdown", ".txt", ".yaml", ".yml", ".json", ".sh", ".ps1",
            ".bat", ".cmd", ".py", ".js", ".ts", ".toml"}


def rel(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def read_text(path, max_kb=1024):
    try:
        if os.path.getsize(path) > max_kb * 1024:
            return ""
        with open(path, "rb") as f:
            raw = f.read()
        for enc in ("utf-8", "utf-8-sig", "gb18030"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", "ignore")
    except OSError:
        return ""


def line_of(text, needle):
    """返回 needle 首次出现的行号（1-based），找不到返回 1。"""
    if not text or not needle:
        return 1
    idx = text.find(needle)
    if idx < 0:
        return 1
    return text.count("\n", 0, idx) + 1


def parse_frontmatter(text):
    """返回 (meta, raw_front, start_line, body_start_line)。支持 YAML 与轻量键值。"""
    if not text.startswith("---"):
        return {}, "", 1, 1
    lines = text.splitlines()
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, "", 1, 1
    raw = "\n".join(lines[1:end])
    meta = {}
    if yaml is not None:
        try:
            data = yaml.safe_load(raw) or {}
            if isinstance(data, dict):
                meta = data
        except Exception:
            meta = {}
    if not meta:
        for line in lines[1:end]:
            if ":" in line and not line.lstrip().startswith("-"):
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip().strip('"').strip("'")
    # 统一成可 JSON 序列化的值
    clean = {}
    for k, v in meta.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            clean[str(k)] = v
        else:
            clean[str(k)] = v
    return clean, raw, 1, end + 2


def as_list(v):
    if isinstance(v, list):
        return [str(x) for x in v]
    if v in (None, ""):
        return []
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("[") and s.endswith("]"):
            s = s[1:-1]
        return [x.strip().strip('"').strip("'") for x in re.split(r"[,，]", s) if x.strip()]
    return [str(v)]


def count_files(path, exts=None):
    n = 0
    for base, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if exts and os.path.splitext(f)[1].lower() not in exts:
                continue
            n += 1
    return n


def load_yaml(path):
    if not os.path.exists(path):
        return {}
    text = read_text(path)
    if yaml is not None:
        try:
            data = yaml.safe_load(text)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def scan_skills(root):
    base = os.path.join(root, "skills")
    if not os.path.isdir(base):
        return []
    out = []
    for name in sorted(os.listdir(base)):
        d = os.path.join(base, name)
        if not os.path.isdir(d) or name in SKIP_DIRS:
            continue
        f = os.path.join(d, "SKILL.md")
        text = read_text(f)
        meta, raw, start, body_start = parse_frontmatter(text)
        raw_name = str(meta.get("name", "")).strip()
        clean_name = raw_name.strip('"').strip("'")
        desc = str(meta.get("description", "") or "").strip()
        issues = []
        if not os.path.exists(f):
            issues.append("no_skill_md")
        if not meta:
            issues.append("no_frontmatter")
        if not desc:
            issues.append("no_description")
        if raw_name and clean_name != name:
            issues.append("name_mismatch")
        if re.search(r'^name:\s*["\']', raw, re.M):
            issues.append("name_quoted")
        if len(desc) > 300:
            issues.append("description_too_long")
        if not meta.get("version"):
            issues.append("no_version")
        if not as_list(meta.get("triggers")):
            issues.append("no_triggers")
        refs = os.path.join(d, "references")
        scripts = os.path.join(d, "scripts")
        assets = os.path.join(d, "assets")
        item = {
            "name": name,
            "frontmatter_name": clean_name,
            "description": desc,
            "description_len": len(desc),
            "version": str(meta.get("version", "") or ""),
            "has_frontmatter": bool(meta),
            "frontmatter_line": start,
            "body_line": body_start,
            "triggers": as_list(meta.get("triggers")),
            "inputs": as_list(meta.get("inputs")),
            "outputs": as_list(meta.get("outputs")),
            "modes": as_list(meta.get("modes")),
            "tags": as_list(meta.get("tags")),
            "files": count_files(d),
            "md_files": count_files(d, {".md", ".markdown"}),
            "references": count_files(refs) if os.path.isdir(refs) else 0,
            "scripts": count_files(scripts) if os.path.isdir(scripts) else 0,
            "assets": count_files(assets) if os.path.isdir(assets) else 0,
            "chars": len(text),
            "issues": issues,
            "path": rel(d, root),
        }
        out.append(item)
    return out


def scan_simple_dir(root, name):
    d = os.path.join(root, name)
    if not os.path.isdir(d):
        return []
    out = []
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        if not os.path.isfile(p):
            continue
        text = read_text(p)
        meta, _, _, _ = parse_frontmatter(text)
        out.append({"name": os.path.splitext(f)[0], "file": rel(p, root),
                    "lines": len(text.splitlines()),
                    "description": str(meta.get("description", "") or "").strip()[:160]})
    return out


def scan_packs(root, skills, cfg):
    packs_cfg = cfg.get("skill_packs") if isinstance(cfg, dict) else {}
    packs = []
    listed = set()
    if isinstance(packs_cfg, dict):
        for pname, p in packs_cfg.items():
            if not isinstance(p, dict):
                continue
            names = [str(x) for x in (p.get("skills") or [])]
            listed.update(names)
            packs.append({
                "name": pname,
                "description": str(p.get("description", "") or ""),
                "default_init": bool(p.get("default_init")),
                "source": str(p.get("source", "") or ""),
                "origin_repo": str(p.get("origin_repo", "") or ""),
                "skills": names,
                "skill_count": len(names),
            })
    dirs = {s["name"] for s in skills}
    return packs, sorted(dirs - listed), sorted(listed - dirs)


def scan_cli(root):
    path = os.path.join(root, "scripts", "bin", "eai-zwbg")
    text = read_text(path)
    commands = []
    m = re.search(r"case \"\$\{1:-help\}\" in\n(.*?)\nesac", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            mm = re.match(r"\s*([\w|*-]+)\)", line)
            if mm:
                for c in mm.group(1).split("|"):
                    c = c.strip()
                    if c and c not in commands and c not in ("*",):
                        commands.append(c)
    version = ""
    v = re.search(r'ZWBG_VERSION="([^"]+)"', text)
    if v:
        version = v.group(1)
    impl = os.path.join(root, "scripts", "bin", "_eai-zwbg-impl.ps1")
    return {
        "entry": rel(path, root) if os.path.exists(path) else "",
        "version": version,
        "commands": commands,
        "bash_lines": len(text.splitlines()),
        "powershell_entry": rel(impl, root) if os.path.exists(impl) else "",
        "powershell_lines": len(read_text(impl).splitlines()),
    }


def scan_ide_targets(root):
    files = []
    for base, dirs, fs in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and d != ".git"]
        for f in fs:
            if f in ("eai-zwbg", "_eai-zwbg-impl.ps1", "install.sh",
                     "install-remote.sh", "install-remote.ps1"):
                files.append(os.path.join(base, f))
    text = "\n".join(read_text(p) for p in files)
    found = []
    for label, pat in (
        ("Claude Code", r"\.claude"),
        ("Agents/Codex", r"\.agents"),
        ("Trae", r"\.trae"),
        ("Trae CN", r"\.trae-cn"),
        ("Cursor", r"\.cursor"),
        ("Antigravity", r"\.gemini/antigravity"),
        ("Codex", r"\.codex"),
    ):
        if re.search(pat, text):
            found.append(label)
    return found


def scan_risks(root, cfg):
    risks = []

    def add(level, code, msg, evidence):
        risks.append({"level": level, "code": code, "msg": msg, "evidence": evidence})

    cfg_text = read_text(os.path.join(root, "config", "products.yaml"))
    if re.search(r"git:\s*[\"']?http://", cfg_text):
        add("warn", "http_repo", "产品/框架仓库使用 http，缺少传输层保护",
            "config/products.yaml")
    remote = read_text(os.path.join(root, "scripts", "install-remote.sh"))
    if re.search(r"curl[^\n]*\|\s*(bash|sh)", remote):
        add("warn", "curl_pipe_shell", "远程安装使用 curl | bash，脚本内容未固定",
            "scripts/install-remote.sh")
    if "sha256" not in (remote + read_text(os.path.join(root, "scripts", "install.sh"))).lower():
        add("warn", "no_checksum", "安装/升级未校验下载产物摘要", "scripts/install-remote.sh")
    cli = read_text(os.path.join(root, "scripts", "bin", "eai-zwbg"))
    for m in re.finditer(r"rm -rf \"\$\{?([A-Za-z0-9_]+)", cli):
        add("info", "rm_rf", "安装/升级过程存在 rm -rf，需确认变量范围",
            "scripts/bin/eai-zwbg:%d" % line_of(cli, m.group(0)))
        break
    if os.path.exists(os.path.join(root, "scripts", "bin", "_eai-zwbg-impl.ps1")):
        add("info", "dual_cli", "同一 CLI 存在 bash 与 PowerShell 两套实现，需做行为对齐",
            "scripts/bin/eai-zwbg + _eai-zwbg-impl.ps1")
    if not os.path.isdir(os.path.join(root, "tests")) and not os.path.isdir(os.path.join(root, "test")):
        add("info", "no_tests", "仓库没有 tests/ 目录，脚本改动缺少自动回归",
            ".")
    return risks


def build_map(root, theme):
    cfg = load_yaml(os.path.join(root, "config", "products.yaml"))
    skills = scan_skills(root)
    packs, unlisted, missing = scan_packs(root, skills, cfg)
    layers = []
    for name in ASSET_DIRS:
        d = os.path.join(root, name)
        if os.path.isdir(d):
            layers.append({"name": name, "path": name,
                           "files": count_files(d),
                           "md": count_files(d, {".md", ".markdown"}),
                           "code": count_files(d, {".py", ".sh", ".ps1", ".js", ".ts"})})
    issues = {}
    for s in skills:
        for i in s["issues"]:
            issues[i] = issues.get(i, 0) + 1
    summary = {
        "theme": theme,
        "root": root,
        "generated_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "skills": len(skills),
        "packs": len(packs),
        "packs_default": [p["name"] for p in packs if p["default_init"]],
        "listed_skills": len({x for p in packs for x in p["skills"]}),
        "unlisted_skills": len(unlisted),
        "commands": len(scan_simple_dir(root, "commands")),
        "agents": len(scan_simple_dir(root, "agents")),
        "rules": len(scan_simple_dir(root, "rules")),
        "skill_issue_counts": issues,
        "avg_description_len": round(sum(s["description_len"] for s in skills) / len(skills), 1) if skills else 0,
        "max_description_len": max((s["description_len"] for s in skills), default=0),
        "with_triggers": sum(1 for s in skills if s["triggers"]),
        "with_version": sum(1 for s in skills if s["version"]),
        "with_scripts": sum(1 for s in skills if s["scripts"]),
        "with_references": sum(1 for s in skills if s["references"]),
    }
    return {
        "summary": summary,
        "layers": layers,
        "skills": skills,
        "packs": packs,
        "unlisted_skills": unlisted,
        "missing_skills": missing,
        "commands": scan_simple_dir(root, "commands"),
        "agents": scan_simple_dir(root, "agents"),
        "rules": scan_simple_dir(root, "rules"),
        "cli": scan_cli(root),
        "ide_targets": scan_ide_targets(root),
        "risks": scan_risks(root, cfg),
        "warnings": [],
    }


def render_md(d):
    s = d["summary"]
    lines = ["# %s · 技能工程地图" % s["theme"], "",
             "> 生成：%s　根目录：`%s`" % (s["generated_at"], s["root"]), "",
             "## 一、总览", "",
             "| 项 | 值 |", "|---|---|",
             "| 技能目录 | %d |" % s["skills"],
             "| 技能包 | %d（默认：%s） |" % (s["packs"], ", ".join(s["packs_default"]) or "无"),
             "| 已入包技能 | %d |" % s["listed_skills"],
             "| 未入包技能 | %d |" % s["unlisted_skills"],
             "| 命令 / 智能体 / 规则 | %d / %d / %d |" % (s["commands"], s["agents"], s["rules"]),
             "| 描述平均 / 最长 | %.1f / %d 字 |" % (s["avg_description_len"], s["max_description_len"]),
             "| 带 triggers / 带 version | %d / %d |" % (s["with_triggers"], s["with_version"]),
             "", "## 二、分层资产", "",
             "| 目录 | 文件数 | Markdown | 脚本 |", "|---|---:|---:|---:|"]
    for l in d["layers"]:
        lines.append("| `%s/` | %d | %d | %d |" % (l["path"], l["files"], l["md"], l["code"]))
    lines += ["", "## 三、技能包", ""]
    for p in d["packs"]:
        lines.append("- **%s**（%d 个，默认：%s，来源：%s）" %
                     (p["name"], p["skill_count"], "是" if p["default_init"] else "否", p["source"] or "-"))
    if d["unlisted_skills"]:
        lines += ["", "未入包目录：" + "、".join(d["unlisted_skills"])]
    if d["missing_skills"]:
        lines += ["", "包内缺失目录：" + "、".join(d["missing_skills"])]
    lines += ["", "## 四、frontmatter 质量", "",
              "| 问题 | 数量 |", "|---|---:|"]
    for k, v in sorted(s["skill_issue_counts"].items(), key=lambda x: -x[1]):
        lines.append("| `%s` | %d |" % (k, v))
    bad = [x for x in d["skills"] if x["issues"]]
    if bad:
        lines += ["", "有问题的技能（前 20 个）：", "",
                  "| 技能 | 描述长度 | 问题 |", "|---|---:|---|"]
        for x in bad[:20]:
            lines.append("| `%s` | %d | %s |" % (x["name"], x["description_len"], ", ".join(x["issues"])))
    lines += ["", "## 五、生命周期入口", "",
              "- CLI：`%s`，版本 `%s`，命令：%s" % (d["cli"]["entry"], d["cli"]["version"] or "-",
                                               ", ".join(d["cli"]["commands"]) or "-"),
              "- 实现：bash %d 行；PowerShell %s %d 行" %
              (d["cli"]["bash_lines"], d["cli"]["powershell_entry"] or "-", d["cli"]["powershell_lines"]),
              "- IDE 目标：" + ("、".join(d["ide_targets"]) or "-"),
              "", "## 六、风险线索", ""]
    for r in d["risks"]:
        lines.append("- **[%s] %s**：%s（`%s`）" % (r["level"], r["code"], r["msg"], r["evidence"]))
    lines += ["", "> 以上均为扫描线索，写卡/改工程前需回读对应文件确认。"]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description="技能工程侦察（Track E）")
    ap.add_argument("--root", required=True, help="技能仓库根目录")
    ap.add_argument("--out", default="", help="输出目录，默认 <root>/gen")
    ap.add_argument("--theme", default="", help="主题名，默认取目录名")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        raise SystemExit("目录不存在：%s" % root)
    theme = args.theme or os.path.basename(root)
    out = os.path.abspath(args.out or os.path.join(root, "gen"))
    os.makedirs(out, exist_ok=True)

    data = build_map(root, theme)
    jp = os.path.join(out, "skill-map.json")
    mp = os.path.join(out, "skill-map.md")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    with open(mp, "w", encoding="utf-8") as f:
        f.write(render_md(data))
    print(json.dumps(data["summary"], ensure_ascii=False, indent=2))
    print("skill-map: %s" % jp)
    print("report: %s" % mp)


if __name__ == "__main__":
    main()
