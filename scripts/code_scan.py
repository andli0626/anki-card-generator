#!/usr/bin/env python3
"""代码工程侦察：模块 / 规模 / 接口 / 数据模型 / 定时任务 / 页面 / 配置 / 文档。

只做只读扫描与正则级启发（heuristic），不做编译/AST，所有结果都应在解读时
结合源码复核。产出：

  code-map.json   机器可读的工程地图 + 拆牌组建议
  code-map.md     人读摘要（终端同时打印 JSON 摘要）

用法：
  python3 code_scan.py --root <工程根> --out <目录> [--theme 名称] \
      [--deck-id 1800000000201] [--max-files 20000] [--max-file-kb 2048]
  # 真实工程只解读自研模块时，先裁作用域，别让宿主框架/第三方包淹掉信号
  python3 code_scan.py --root <工作空间> --only epoint-bug-component,epoint-bug-vue,sql,scripts

设计目标：给「解读现有代码工程 → 业务/技术学习笔记 + Anki」（轨道 D）提供
确定性的第一步；脚本不推断业务结论，只给线索与 file:line。
"""

import argparse
import datetime as _dt
import json
import os
import re
import sys

# ---------------------------------------------------------------- 常量

CODE_EXTS = {
    ".java", ".py", ".vue", ".ts", ".tsx", ".js", ".jsx", ".go", ".kt", ".kts",
    ".swift", ".sql", ".sh", ".xml", ".yml", ".yaml", ".properties", ".gradle",
    ".json", ".css", ".html", ".htm", ".ini", ".cfg", ".toml",
}
LOC_EXTS = {
    ".java", ".py", ".vue", ".ts", ".tsx", ".js", ".jsx", ".go", ".kt", ".kts",
    ".swift", ".sql", ".sh", ".css", ".html", ".htm",
}
DOC_EXTS = {".md", ".markdown", ".rst", ".txt"}
SKIP_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "target", "build", "dist", "out",
    ".idea", ".vscode", ".gradle", ".mvn", "vendor", "__pycache__", ".venv",
    "venv", "env", "coverage", ".nuxt", ".next", "unpackage", "bin", "obj",
    "logs", "tmp", ".cache",
}
CONFIG_NAMES = (
    "application", "bootstrap", "application-local", "application-dev",
    "application-prod", "application-test",
)
ENTRY_HINTS = ("@SpringBootApplication", "public static void main", "if __name__ ==")

JAVA_MAP_RE = re.compile(
    r"@(RequestMapping|GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping)"
    r"\s*(?:\((?P<args>[^)]*)\))?", re.S)
JAVA_CLASS_RE = re.compile(
    r"(?:public\s+|abstract\s+|final\s+)*(?:class|interface|enum)\s+(?P<name>\w+)")
QUOTED_RE = re.compile(r'["\']([^"\']+)["\']')
JAVA_ENTITY_TABLE_RE = re.compile(
    r"@TableName\s*\(\s*(?:value\s*=\s*)?[\"']([^\"']+)[\"']")
JAVA_JPA_TABLE_RE = re.compile(r"@Table\s*\([^)]*name\s*=\s*[\"']([^\"']+)[\"']", re.S)
JAVA_XLJOB_RE = re.compile(r"@XxlJob\s*\(\s*[\"']([^\"']+)[\"']")
JAVA_SCHEDULED_RE = re.compile(r"@Scheduled\s*\((?P<args>[^)]*)\)", re.S)
JAVA_LISTENER_RE = re.compile(
    r"@(RabbitListener|KafkaListener|RocketMQMessageListener|JmsListener)\s*\((?P<args>[^)]*)", re.S)
PY_ROUTE_RE = re.compile(
    r"@(?:\w+\.)?(route|get|post|put|delete|patch)\s*\(\s*[\"']([^\"']+)[\"']"
    r"(?:[^)]*methods\s*=\s*\[?([^\]\)]*))?", re.I)
SQL_TABLE_RE = re.compile(
    r"create\s+table\s+(?:if\s+not\s+exists\s+)?[`\"\[]?([\w.]+)[`\"\]]?", re.I)
VUE_ROUTE_RE = re.compile(r"[\"']?path[\"']?\s*:\s*[\"']([^\"']+)[\"']")
APPJSON_PAGE_RE = re.compile(r"[\"']pages/[^\"']+\.(?:vue|wxml|js)[\"']")

# ---------------------------------------------------------------- 工具


def rel(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def first_quoted(text, default=""):
    m = QUOTED_RE.search(text or "")
    return m.group(1) if m else default


def read_text(path, max_kb):
    try:
        if os.path.getsize(path) > max_kb * 1024:
            return None
        with open(path, "rb") as f:
            raw = f.read()
        if b"\x00" in raw[:4096]:
            return None
        return raw.decode("utf-8", errors="ignore")
    except OSError:
        return None


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def empty_module(name, path=""):
    return {"name": name, "path": path, "files": 0, "loc": 0,
            "apis": 0, "entities": 0, "jobs": 0, "listeners": 0, "pages": 0,
            "services": 0, "mappers": 0, "_top_dirs": {}}


# ---------------------------------------------------------------- 模块识别

def detect_maven_modules(root):
    """返回 [(模块目录绝对路径, artifactId)]；根 pom 有 <modules> 用之，否则找一层子 pom。"""
    result = []
    root_pom = os.path.join(root, "pom.xml")
    declared = []
    if os.path.isfile(root_pom):
        txt = read_text(root_pom, 4096) or ""
        art = re.search(r"<artifactId>\s*([^<\s]+)\s*</artifactId>", txt)
        root_art = art.group(1) if art else os.path.basename(root)
        for m in re.finditer(r"<module>\s*([^<\s]+)\s*</module>", txt):
            declared.append(m.group(1).strip())
        if not declared:
            # 单模块工程
            result.append((root, root_art))
    for sub in declared:
        d = os.path.normpath(os.path.join(root, sub))
        art = os.path.basename(d)
        pom = os.path.join(d, "pom.xml")
        if os.path.isfile(pom):
            t = read_text(pom, 4096) or ""
            # 子 pom 的 <parent> 块里也有 artifactId，先剔除，取本模块自己的
            t_no_parent = re.sub(r"<parent>.*?</parent>", "", t, flags=re.S)
            m = re.search(r"<artifactId>\s*([^<\s]+)\s*</artifactId>", t_no_parent)
            if m:
                art = m.group(1)
        if os.path.isdir(d):
            result.append((d, art))
    if result:
        return result
    # 兜底：一层含 pom/build.gradle 的目录
    try:
        for name in sorted(os.listdir(root)):
            d = os.path.join(root, name)
            if os.path.isdir(d) and name not in SKIP_DIRS and (
                    os.path.isfile(os.path.join(d, "pom.xml")) or
                    os.path.isfile(os.path.join(d, "build.gradle"))):
                result.append((d, name))
    except OSError:
        pass
    return result


def detect_gradle_modules(root):
    settings = None
    for fn in ("settings.gradle", "settings.gradle.kts"):
        p = os.path.join(root, fn)
        if os.path.isfile(p):
            settings = read_text(p, 1024) or ""
            break
    if not settings:
        return []
    mods = []
    for m in re.finditer(r"include\s*(?:\([^)]*\))?\s*[\"']([^\"']+)[\"']", settings):
        name = m.group(1).replace(":", "/").strip("/")
        d = os.path.normpath(os.path.join(root, name))
        if os.path.isdir(d):
            mods.append((d, os.path.basename(name)))
    return mods


def detect_npm_workspaces(root):
    pj = os.path.join(root, "package.json")
    if not os.path.isfile(pj):
        return []
    try:
        data = json.load(open(pj, encoding="utf-8"))
    except (ValueError, OSError):
        return []
    ws = data.get("workspaces")
    patterns = []
    if isinstance(ws, list):
        patterns = ws
    elif isinstance(ws, dict) and isinstance(ws.get("packages"), list):
        patterns = ws["packages"]
    out = []
    for pat in patterns:
        pat = pat.rstrip("/")
        if "*" in pat:
            base = pat.split("*", 1)[0].rstrip("/")
            d0 = os.path.join(root, base)
            if os.path.isdir(d0):
                for name in sorted(os.listdir(d0)):
                    d = os.path.join(d0, name)
                    if os.path.isdir(d) and os.path.isfile(os.path.join(d, "package.json")):
                        out.append((d, name))
        else:
            d = os.path.join(root, pat)
            if os.path.isdir(d):
                out.append((d, os.path.basename(d)))
    return out


GENERIC_MANIFESTS = (
    "package.json", "pages.json", "manifest.json", "go.mod", "requirements.txt",
    "pyproject.toml", "Cargo.toml", "build.gradle.kts", "pubspec.yaml",
)


def detect_manifest_dirs(root, covered):
    """一层子目录里有前端/其他语言清单、但没被 Maven/Gradle/npm 识别成模块的（如 uni-app 的 web/）。"""
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for name in names:
        d = os.path.normpath(os.path.join(root, name))
        if not os.path.isdir(d) or name in SKIP_DIRS or name.startswith("."):
            continue
        if any(d == c or d.startswith(c + os.sep) for c in covered):
            continue
        if any(os.path.isfile(os.path.join(d, m)) for m in GENERIC_MANIFESTS):
            out.append((d, name))
    return out


def detect_logical_dirs(root, covered, min_files=3):
    """扁平仓库的一级代码目录（如 scripts/、src/、templates/、styles/）。

    没有构建清单也按「代码文件数」识别成逻辑模块，避免整个仓库塌缩成一个同名根模块。
    已属于 Maven/Gradle/npm/清单模块的目录不重复识别。
    """
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for name in names:
        d = os.path.normpath(os.path.join(root, name))
        if not os.path.isdir(d) or name in SKIP_DIRS or name.startswith("."):
            continue
        if any(d == c or d.startswith(c + os.sep) for c in covered):
            continue
        count = 0
        for dp, dns, fns in os.walk(d):
            dns[:] = [x for x in dns if x not in SKIP_DIRS and not x.startswith(".")]
            for fn in fns:
                if os.path.splitext(fn)[1].lower() in CODE_EXTS:
                    count += 1
                    if count >= min_files:
                        break
            if count >= min_files:
                break
        if count >= min_files:
            out.append((d, name))
    return out


def detect_modules(root, theme, exclude_abs=None):
    mods = []
    for detector in (detect_maven_modules, detect_gradle_modules, detect_npm_workspaces):
        found = detector(root)
        if found:
            mods = [(os.path.normpath(d), n) for d, n in found]
            break
    covered = {d for d, _ in mods} | {os.path.normpath(x) for x in (exclude_abs or []) if x}
    for d, n in detect_manifest_dirs(root, covered):
        mods.append((d, n))
        covered.add(d)
    for d, n in detect_logical_dirs(root, covered):
        mods.append((d, n))
        covered.add(d)
    # 根目录兜底（聚合工程根级配置/脚本、未归到子目录的前端代码）；空模块扫描后过滤
    root_n = os.path.normpath(root)
    if root_n not in covered:
        mods.append((root_n, theme or os.path.basename(root.rstrip(os.sep))))
    # 去重保序
    seen, uniq = set(), []
    for d, n in mods:
        if d not in seen:
            seen.add(d)
            uniq.append((d, n))
    return uniq


def module_of(rel_path, module_prefixes):
    """module_prefixes: [(prefix_rel, name)] 按路径长度倒序匹配最长前缀；'.' 为根兜底。"""
    root_name = ""
    for prefix, name in module_prefixes:
        if prefix == ".":
            root_name = name
            continue
        if rel_path == prefix or rel_path.startswith(prefix + "/"):
            return name
    if root_name:
        return root_name
    for prefix, name in reversed(module_prefixes):
        if prefix != ".":
            return name
    return ""


# ---------------------------------------------------------------- 单文件解析

def parse_java(text, relp, apis, entities, jobs, listeners, counters):
    # 类级 base path
    base = ""
    cm = re.search(
        r"@RequestMapping\s*\((?P<args>[^)]*)\)[^{}]*?"
        r"(?:class|interface|enum)\s+\w+", text, re.S)
    if cm:
        base = first_quoted(cm.group("args"))
    # 方法级 mapping（注解与其后第一个方法签名）
    for m in JAVA_MAP_RE.finditer(text):
        kind = m.group(1)
        if kind == "RequestMapping" and re.search(
                r"class|interface", text[m.end():m.end() + 120]):
            continue  # 类级已处理
        sub = first_quoted(m.group("args"))
        tail = text[m.end():m.end() + 400]
        sig = re.search(
            r"(?:public|protected|private)?\s*(?:[\w<>\[\],.?]+\s+)+?(\w+)\s*\(", tail)
        method = sig.group(1) if sig else ""
        http = kind.replace("Mapping", "").upper()
        if http == "REQUESTMAPPING":
            mm = re.search(r"method\s*=\s*(?:RequestMethod\.)?(\w+)", m.group("args") or "")
            http = mm.group(1).upper() if mm else "REQUEST"
        path = (base.rstrip("/") + "/" + sub.lstrip("/")).rstrip("/") or base or "/"
        apis.append({"method": http, "path": path, "handler": method,
                     "file": relp, "line": line_of(text, m.start())})
    for rx in (JAVA_ENTITY_TABLE_RE, JAVA_JPA_TABLE_RE):
        for m in rx.finditer(text):
            tail = text[m.end():m.end() + 400]
            cm = JAVA_CLASS_RE.search(tail)
            entities.append({"table": m.group(1),
                             "class": cm.group("name") if cm else "",
                             "file": relp, "line": line_of(text, m.start())})
    for m in JAVA_XLJOB_RE.finditer(text):
        jobs.append({"kind": "xxl-job", "name": m.group(1),
                     "file": relp, "line": line_of(text, m.start())})
    for m in JAVA_SCHEDULED_RE.finditer(text):
        jobs.append({"kind": "scheduled", "name": first_quoted(m.group("args")) or "cron",
                     "file": relp, "line": line_of(text, m.start())})
    for m in JAVA_LISTENER_RE.finditer(text):
        listeners.append({"kind": m.group(1).lower().replace("rabbit", "rabbitmq"),
                          "target": first_quoted(m.group("args")) or "",
                          "file": relp, "line": line_of(text, m.start())})
    counters["services"] += len(re.findall(r"@Service\b", text))
    counters["mappers"] += len(re.findall(r"@(?:Mapper|Repository)\b", text))


def parse_python(text, relp, apis):
    for m in PY_ROUTE_RE.finditer(text):
        kind, path, methods = m.group(1).lower(), m.group(2), m.group(3) or ""
        http = "GET"
        if kind in ("post", "put", "delete", "patch"):
            http = kind.upper()
        elif methods:
            mm = re.search(r"(GET|POST|PUT|DELETE|PATCH)", methods.upper())
            http = mm.group(1) if mm else "GET"
        tail = text[m.end():m.end() + 300]
        fn = re.search(r"def\s+(\w+)\s*\(", tail)
        apis.append({"method": http, "path": path,
                     "handler": fn.group(1) if fn else "",
                     "file": relp, "line": line_of(text, m.start())})


def parse_sql(text, relp, entities):
    for m in SQL_TABLE_RE.finditer(text):
        entities.append({"table": m.group(1).split(".")[-1].strip("`\"[]"),
                         "class": "", "file": relp,
                         "line": line_of(text, m.start())})


def parse_frontend(text, relp, pages, routes):
    if relp.endswith(".vue") or relp.endswith(".wxml"):
        pages.append({"file": relp})
    if "router" in relp.lower() or relp.endswith("pages.json") or relp.endswith("app.json"):
        for m in VUE_ROUTE_RE.finditer(text):
            routes.append({"path": m.group(1), "file": relp,
                           "line": line_of(text, m.start())})
        for m in APPJSON_PAGE_RE.finditer(text):
            routes.append({"path": m.group(0).strip("\"'"), "file": relp,
                           "line": line_of(text, m.start())})


# ---------------------------------------------------------------- 扫描

def scan(root, theme, max_files, max_kb, deck_id, exclude_abs=None, only=None):
    exclude_abs = {os.path.normpath(x) for x in (exclude_abs or []) if x}
    # --only：真实工作空间里常混着宿主框架、第三方子包、构建产物；
    # 不裁作用域时 vue-web/node_modules 这类目录会把自研模块的信号淹掉（行数、页面数全被拉偏）。
    only = [x.strip().strip("/") for x in (only or []) if x and x.strip()]
    only_tops = {x.split("/")[0] for x in only}
    modules = detect_modules(root, theme, exclude_abs)
    if only_tops:
        kept = []
        for d, name in modules:
            pre = rel(d, root)
            top = pre.split("/")[0]
            if pre == "." or top in only_tops:
                kept.append((d, name))
        modules = kept
    prefixes = []
    mod_map = {}
    for d, name in modules:
        pre = rel(d, root)
        prefixes.append((pre, name))
        mod_map[name] = empty_module(name, pre)
    if not prefixes:  # 兜底：--only 写错时退回根模块，避免后面索引空列表
        prefixes = [(".", theme or os.path.basename(root.rstrip(os.sep)))]
        mod_map[prefixes[0][1]] = empty_module(prefixes[0][1], ".")
    # 最长前缀优先
    prefixes.sort(key=lambda x: len(x[0]), reverse=True)

    languages = {}
    apis, entities, jobs, listeners, pages, routes = [], [], [], [], [], []
    configs, docs, entries, mapper_xml = [], [], [], []
    scanned = skipped_size = 0

    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = rel(dirpath, root)
        if only_tops:
            if rel_dir == ".":
                dirnames[:] = [d for d in dirnames if d in only_tops]
            elif rel_dir.split("/")[0] not in only_tops:
                dirnames[:] = []
                continue
        # 排除 Anki 产物目录（anki/<主题> 或自定义 --out），避免把自己生成的笔记/chunks 当源码
        dirnames[:] = [
            d for d in dirnames
            if d not in SKIP_DIRS and not d.startswith(".")
            and os.path.normpath(os.path.join(dirpath, d)) not in exclude_abs]
        if os.path.normpath(dirpath) in exclude_abs:
            dirnames[:] = []
            continue
        for fn in sorted(filenames):
            ext = os.path.splitext(fn)[1].lower()
            full = os.path.join(dirpath, fn)
            rp = rel(full, root)
            if ext not in CODE_EXTS and ext not in DOC_EXTS and fn not in ("Dockerfile",):
                continue
            scanned += 1
            if scanned > max_files:
                break
            text = read_text(full, max_kb)
            if text is None:
                skipped_size += 1
                continue
            mname = module_of(rp, prefixes)
            mod = mod_map.get(mname) or mod_map[prefixes[-1][1]]
            if ext in LOC_EXTS:
                loc = sum(1 for ln in text.splitlines() if ln.strip())
                languages[ext] = languages.get(ext, {"files": 0, "loc": 0})
                languages[ext]["files"] += 1
                languages[ext]["loc"] += loc
                mod["files"] += 1
                mod["loc"] += loc
                if "/" in rp:
                    seg = rp.split("/", 1)[0]
                    mod["_top_dirs"][seg] = mod["_top_dirs"].get(seg, 0) + 1
            low = fn.lower()
            if ext in (".yml", ".yaml", ".properties") and any(
                    low.startswith(c) for c in CONFIG_NAMES):
                configs.append(rp)
            if low in ("config.json", "config.ini", "config.cfg", ".env") or \
                    low.startswith(".env.") or low in ("tox.ini", ".editorconfig"):
                configs.append(rp)
            if fn == "Dockerfile" or low.startswith("docker-compose"):
                configs.append(rp)
            if ext in DOC_EXTS:
                docs.append(rp)
            if any(h in text for h in ENTRY_HINTS):
                if ext in (".java", ".py"):
                    entries.append(rp)
            if ext == ".xml" and ("mapper" in rp.lower() or "<mapper" in text[:2000]):
                mapper_xml.append(rp)
            counters = {"services": 0, "mappers": 0}
            before = (len(apis), len(entities), len(jobs), len(listeners), len(pages))
            if ext == ".java":
                parse_java(text, rp, apis, entities, jobs, listeners, counters)
            elif ext == ".py":
                parse_python(text, rp, apis)
            elif ext == ".sql":
                parse_sql(text, rp, entities)
            elif ext in (".vue", ".ts", ".js", ".tsx", ".jsx", ".json", ".wxml"):
                parse_frontend(text, rp, pages, routes)
            if mod:
                mod["apis"] += len(apis) - before[0]
                mod["entities"] += len(entities) - before[1]
                mod["jobs"] += len(jobs) - before[2]
                mod["listeners"] += len(listeners) - before[3]
                mod["pages"] += len(pages) - before[4]
                mod["services"] += counters["services"]
                mod["mappers"] += counters["mappers"]
        if scanned > max_files:
            break

    # 实体去重（同表多文件）
    uniq_entities, seen_tables = [], set()
    for e in entities:
        key = e["table"].lower()
        if key and key not in seen_tables:
            seen_tables.add(key)
            uniq_entities.append(e)

    # 根兜底模块若代码全在同一个一级目录（如 web/src 布局），改名为该目录，便于读码与覆盖匹配
    for m in mod_map.values():
        tops = m.get("_top_dirs") or {}
        if m.get("path") == "." and len(tops) == 1:
            seg = next(iter(tops))
            if os.path.isdir(os.path.join(root, seg)):
                m["name"], m["path"] = seg, seg

    def _active(m):
        return any(m.get(k) for k in (
            "files", "apis", "entities", "jobs", "listeners", "pages", "services", "mappers"))

    module_list = [m for m in mod_map.values() if _active(m)]
    if not module_list and mod_map:  # 纯文档/配置仓：保留根模块占位
        module_list = list(mod_map.values())[:1]
    for m in module_list:
        m.pop("_top_dirs", None)
    module_list.sort(key=lambda m: m["loc"], reverse=True)
    suggestion = build_suggestion(module_list, theme, deck_id)

    return {
        "root": root, "theme": theme,
        "scanned_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "scanned_files": scanned, "skipped_oversize": skipped_size,
        "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1]["loc"])),
        "modules": module_list,
        "counts": {"apis": len(apis), "entities": len(uniq_entities), "jobs": len(jobs),
                   "listeners": len(listeners), "pages": len(pages), "routes": len(routes),
                   "mapper_xml": len(mapper_xml), "docs": len(docs)},
        "apis": apis[:500], "entities": uniq_entities[:500], "jobs": jobs[:200],
        "listeners": listeners[:200], "pages": pages[:300], "routes": routes[:300],
        "configs": sorted(set(configs))[:100], "entries": sorted(set(entries))[:50],
        "mapper_xml": mapper_xml[:200],
        "docs": sorted(docs)[:200],
        "deck_plan": suggestion,
        "heuristic": True,
        "note": "正则/约定式扫描结果，接口路径与表名等需结合源码复核；未做编译级解析。",
    }


def est_cards(m):
    """粗估业务卡量：代码行 + 接口/实体信号，仅用于拆套讨论。"""
    raw = m["loc"] / 300.0 + m["apis"] * 0.8 + m["entities"] * 0.4
    if m["loc"] < 300 and m["apis"] == 0:
        return 0
    return max(4, min(40, round(raw)))


def build_suggestion(modules, theme, deck_id):
    parent = theme or "<主题>"
    for m in modules:
        est = est_cards(m)
        m["est_cards"] = est
        is_root = (m.get("path") or ".") in (".", "")
        substantive = est >= 10 or m["loc"] >= 3000 or m["apis"] >= 12
        # 根模块代表父牌组自身（常与主题同名），不生成「父::父同名」式子牌组
        m["suggest_subdeck"] = bool(substantive and est > 0 and not is_root)

    total_est = sum(m["est_cards"] for m in modules)
    candidates = [m for m in modules if m["suggest_subdeck"]]

    # 拆套判定：总量过大/多业务域 → 多套；≥2 个充实模块，或单个大模块（≥30 张）→ 子牌组；
    # 只有一个中等模块或扁平工具仓 → 单牌组 + group/按笔记章节拆，避免空父级与碎片。
    if total_est > 80:
        mode = "multi-deck"
        advice = ("预估总量 >80 张或存在多个独立业务域：建议拆成多套牌组（如按"
                  "「业务模块 / 文档生成 / 环境搭建 / 子系统地图」分目录），每套 45–80 张。")
        emit_children = True
    elif len(candidates) >= 2 and total_est >= 30:
        mode = "subdecks"
        advice = "有 %d 个内容充足的模块，建议一套父牌组 + 按模块建 :: 子牌组。" % len(candidates)
        emit_children = True
    elif len(candidates) == 1 and candidates[0]["est_cards"] >= 30:
        mode = "subdecks"
        advice = ("仅一个较大的子目录/模块「%s」且预估卡量充足，可建 `父::%s` 子牌组；"
                  "若卡量主要来自一份连续文档，也可保持单牌组并按章节拆。"
                  % (candidates[0]["name"], candidates[0]["name"]))
        emit_children = True
    else:
        mode = "single"
        emit_children = False
        advice = ("当前规模或模块边界下建议单牌组（用 category/group 或解读笔记章节分组），"
                  "避免牌组碎片化；若解读笔记有清晰目录且每章卡量充足，"
                  "merge 时用 `--subdeck chapter` 按章拆，后续某模块卡量变大再独立子牌组。")

    names = []
    if emit_children:
        next_id = deck_id + 100
        for idx, m in enumerate(candidates, 1):
            clean = re.sub(r'[\\/:*?"<>|]', "", m["name"]).strip()[:30]
            names.append({"module": m["name"], "id": next_id + idx - 1,
                          "name": "%s::%02d %s" % (parent, idx, clean),
                          "est_cards": m["est_cards"]})
    return {"mode": mode, "estimated_cards": total_est, "advice": advice,
            "parent_deck": parent, "deck_id": deck_id,
            "subdeck_id_start": deck_id + 100, "subdecks": names}


# ---------------------------------------------------------------- 报告

def md_report(d):
    L = ["# %s · 工程地图（code_scan）" % d["theme"], "",
         "> 扫描时间：%s　｜　文件 %d（跳过超大 %d）　｜　**正则启发式结果，需结合源码复核**"
         % (d["scanned_at"], d["scanned_files"], d["skipped_oversize"]), ""]
    L += ["## 规模与语言", "", "| 扩展名 | 文件 | 非空行 |", "|---|---:|---:|"]
    for ext, v in d["languages"].items():
        L.append("| `%s` | %d | %d |" % (ext, v["files"], v["loc"]))
    c = d["counts"]
    L += ["", "合计：接口 **%d**、数据表 **%d**、定时/任务 **%d**、消息监听 **%d**、"
              "前端页面 **%d**、路由 %d、Mapper XML %d、文档 %d。"
          % (c["apis"], c["entities"], c["jobs"], c["listeners"], c["pages"],
             c["routes"], c["mapper_xml"], c["docs"]), ""]

    dp = d["deck_plan"]
    emitted = {s["module"] for s in dp.get("subdecks", [])}
    L += ["## 模块（按代码行倒序）", "",
          "| # | 模块 | 路径 | 行 | 接口 | 表 | 任务 | 页面 | 预估卡 | 建议 |",
          "|---:|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for i, m in enumerate(d["modules"], 1):
        if m["name"] in emitted:
            advice_cell = "建议子牌组"
        elif m.get("suggest_subdeck"):
            advice_cell = "内容较多，可按章/组拆"
        else:
            advice_cell = "并入父/分组"
        L.append("| %d | %s | `%s` | %d | %d | %d | %d | %d | ~%d | %s |" % (
            i, m["name"], m["path"] or ".", m["loc"], m["apis"], m["entities"],
            m["jobs"], m["pages"], m["est_cards"], advice_cell))
    L += ["", "## 拆牌组建议：`%s`" % dp["mode"], "", dp["advice"],
          "预估总卡量约 **%d**（仅按规模粗估，业务密度以读码为准）。" % dp["estimated_cards"], ""]
    if dp["subdecks"]:
        L += ["| 子牌组 | 模块 | 建议 id | 预估卡 |", "|---|---|---:|---:|"]
        for s in dp["subdecks"]:
            L.append("| `%s` | %s | %d | ~%d |" % (s["name"], s["module"], s["id"], s["est_cards"]))
        L.append("")
        L.append("> merge 时可在 atoms 逐卡写 `\"deck\": \"<上表全名>\"`；"
                 "或文档型分块用 `--subdeck chapter`。id 为建议值，落定前用 `id_alloc.py` 查重。")
        L.append("")

    def table(title, rows, headers, limit=60):
        if not rows:
            return []
        out = ["## %s" % title, "", "| " + " | ".join(headers) + " |",
               "|" + "---|" * len(headers)]
        for r in rows[:limit]:
            out.append("| " + " | ".join(str(x).replace("|", "\\|") for x in r) + " |")
        if len(rows) > limit:
            out.append("| … | 其余 %d 条见 code-map.json | |" % (len(rows) - limit))
        return out + [""]

    L += table("接口（前 60）",
               [(a["method"], a["path"], a["handler"], "`%s:%d`" % (a["file"], a["line"]))
                for a in d["apis"]], ["方法", "路径", "处理函数", "位置"])
    L += table("数据表（去重前 60）",
               [(e["table"], e["class"], "`%s:%d`" % (e["file"], e["line"]))
                for e in d["entities"]], ["表", "实体类", "位置"])
    L += table("定时/调度任务",
               [(j["kind"], j["name"], "`%s:%d`" % (j["file"], j["line"])) for j in d["jobs"]],
               ["类型", "名称/cron", "位置"])
    L += table("消息监听",
               [(x["kind"], x["target"], "`%s:%d`" % (x["file"], x["line"]))
                for x in d["listeners"]], ["类型", "目标", "位置"])
    if d["configs"]:
        L += ["## 配置/部署文件", ""] + ["- `%s`" % x for x in d["configs"][:40]] + [""]
    if d["entries"]:
        L += ["## 可执行入口/脚本（含 main 或 `__main__`）", ""] + \
             ["- `%s`" % x for x in d["entries"]] + [""]
    if d["docs"]:
        L += ["## 已有文档（解读前先读）", ""] + ["- `%s`" % x for x in d["docs"][:60]] + [""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True, help="代码工程根目录")
    ap.add_argument("--out", default=None, help="输出目录（默认 <root>/anki/<theme>/gen）")
    ap.add_argument("--theme", default=None, help="笔记/牌组主题名（默认根目录名）")
    ap.add_argument("--deck-id", dest="deck_id", type=int, default=1800000000201)
    ap.add_argument("--max-files", dest="max_files", type=int, default=20000)
    ap.add_argument("--max-file-kb", dest="max_kb", type=int, default=2048)
    ap.add_argument("--only", default=None,
                    help="只扫这些相对路径（逗号分隔，如 epoint-bug-component,epoint-bug-vue,sql）；"
                         "真实工作空间里宿主框架/第三方子包不必解读时用它裁作用域")
    args = ap.parse_args()

    root = os.path.abspath(os.path.expanduser(args.root))
    if not os.path.isdir(root):
        raise SystemExit("工程目录不存在：%s" % root)
    theme = args.theme or os.path.basename(root.rstrip("/"))
    out = args.out or os.path.join(root, "anki", theme, "gen")
    os.makedirs(out, exist_ok=True)

    # 排除产物目录：默认 <root>/anki、主题目录（gen 的上一级）与本次 --out
    exclude = [out, os.path.join(root, "anki")]
    topic_dir = os.path.dirname(out) if os.path.basename(out) == "gen" else out
    exclude.append(topic_dir)
    data = scan(root, theme, args.max_files, args.max_kb, args.deck_id,
                exclude_abs=exclude, only=[x for x in (args.only or "").split(",") if x.strip()])
    json_path = os.path.join(out, "code-map.json")
    md_path = os.path.join(out, "code-map.md")
    json.dump(data, open(json_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    open(md_path, "w", encoding="utf-8").write(md_report(data))
    print(json.dumps({"code_map_json": json_path, "code_map_md": md_path,
                      "modules": len(data["modules"]), "counts": data["counts"],
                      "deck_mode": data["deck_plan"]["mode"],
                      "estimated_cards": data["deck_plan"]["estimated_cards"],
                      "subdecks": [s["name"] for s in data["deck_plan"]["subdecks"]]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
