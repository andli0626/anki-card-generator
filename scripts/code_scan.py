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

# 目录职责启发式：按目录名/路径片段给「这块是干什么的」，只用于骨架表与拆章，
# 结论仍要读码确认。顺序有意义（越靠前优先），例如 epoint-bug-vue 归前端、
# epoint-bug-component 归后端。
DIR_ROLE_RULES = (
    (("sql", "ddl", "dml", "migration"), "数据脚本"),
    (("test", "tests", "__tests__", "spec"), "测试"),
    (("doc", "docs", "manual", "wiki"), "文档"),
    (("script", "scripts", "tools", "tool", "bin"), "脚本/工具"),
    (("deploy", "docker", "k8s", "helm", "jenkins", ".github", "ci"), "部署/CI"),
    (("vue", "web", "front", "ui", "views", "pages", "components"), "前端"),
    (("component", "service", "server", "api", "backend", "src/main/java"), "后端/服务"),
)
BUILD_FILES = ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
               "settings.gradle.kts", "package.json", "requirements.txt",
               "pyproject.toml", "go.mod", "Cargo.toml", "gradle.properties")
TEST_FILE_RE = re.compile(r"(Test\.java|Tests\.java|_test\.py|\.spec\.(ts|js|tsx|jsx)$|\.test\.(ts|js|tsx|jsx)$)")
DEPLOY_FILE_RE = re.compile(
    r"(^Dockerfile$|^docker-compose.*\.ya?ml$|^Jenkinsfile$|^\.gitlab-ci\.yml$|^Chart\.yaml$"
    r"|/\.github/workflows/|/k8s/|/helm/|/deploy/)", re.I)
PORT_RE = re.compile(r"(?i)\b(?:server\.)?port\b\s*[:=]\s*[\"']?(\d{2,5})")


def dir_role(path):
    low = path.lower()
    tokens = {t for t in re.split(r"[/_.\-]+", low) if t}
    for keys, role in DIR_ROLE_RULES:
        for k in keys:
            if ("/" in k and k in low) or ("/" not in k and k in tokens):
                return role
    return "其他/资源"


def render_tree(nodes, root_label="."):
    """把前两层目录统计渲染成等宽文本树（贴 Markdown 用；图版走 tree_diagram.py）。"""
    tops = [n for n in nodes if n["depth"] == 1]
    lines = [root_label]
    for i, t in enumerate(tops):
        last = i == len(tops) - 1
        lines.append(("└── " if last else "├── ") + t["path"] + "/" + _tree_summary(t))
        kids = [n for n in nodes if n["depth"] == 2 and n["path"].startswith(t["path"] + "/")]
        for j, k in enumerate(kids):
            kl = j == len(kids) - 1
            lines.append(("    " if last else "│   ") + ("└── " if kl else "├── ")
                         + k["path"].split("/")[-1] + "/" + _tree_summary(k))
    return "\n".join(lines)


def _tree_summary(n):
    loc = (" · %s 行" % format(n["loc"], ",")) if n.get("loc") else ""
    return "　[%s] %d 文件%s" % (n.get("role", ""), n.get("files", 0), loc)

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

# ---- UML/架构线索（正则启发，为 code_diagram.py 的类图/架构图提供候选，需回源码复核）----
# Java 类声明：捕获修饰符/类型/名/继承父类/实现接口
JAVA_TYPE_DECL_RE = re.compile(
    r"(?P<mods>(?:public\s+|protected\s+|abstract\s+|final\s+|static\s+)*)"
    r"(?P<kind>class|interface|enum|record)\s+(?P<name>\w+)"
    r"(?:\s+extends\s+(?P<ext>[\w.<>,\s]+?))?"
    r"(?:\s+implements\s+(?P<impl>[\w.<>,\s]+?))?\s*[{]", re.S)
# Java 方法签名（ public/protected/... 返回类型 方法名(参数) ）
JAVA_METHOD_RE = re.compile(
    r"^\s*(?:public|protected|private)\s+(?:static\s+|final\s+|abstract\s+|synchronized\s+)*"
    r"(?:<[^>]+>\s+)?[\w.<>\[\],?]+\s+(?P<name>\w+)\s*\((?P<args>[^)]*)\)\s*(?:throws[\w,\s]+)?[{;]",
    re.M)
# Python 类声明 + 继承
PY_CLASS_RE = re.compile(r"^class\s+(?P<name>\w+)\s*(?:\((?P<bases>[^)]*)\))?\s*:", re.M)
PY_METHOD_RE = re.compile(r"^\s{4}def\s+(?P<name>\w+)\s*\((?P<args>[^)]*)\)", re.M)
# TS/JS class + extends/implements
TS_CLASS_RE = re.compile(
    r"(?:export\s+)?(?:default\s+)?class\s+(?P<name>\w+)"
    r"(?:\s+extends\s+(?P<ext>[\w.$]+))?"
    r"(?:\s+implements\s+(?P<impl>[\w.,\s$]+?))?\s*[{]", re.S)
# 前端状态管理线索
STATE_HINT_RES = (
    ("pinia", re.compile(r"\bdefineStore\s*\(")),
    ("vuex", re.compile(r"\bcreateStore\s*\(|\bnew\s+Vuex\.Store")),
    ("redux", re.compile(r"\bcreateSlice\s*\(|\bconfigureStore\s*\(")),
    ("zustand", re.compile(r"\bcreate\s*\(\s*(?:\(|<)")),
    ("mobx", re.compile(r"\bmakeObservable\s*\(|\bobservable\b")),
)
# Vue 组件 defineProps / emit（用于组件图候选）
VUE_COMPONENT_RE = re.compile(r"\bdefineProps\s*\(|\bdefineEmits\s*\(|\bprops\s*:\s*\{")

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


def _clean_types(raw):
    """把 extends/implements 后的类型串切成干净的类型名列表。"""
    if not raw:
        return []
    parts = re.split(r"[,]", raw)
    out = []
    for p in parts:
        t = p.strip().split("<")[0].split(".")[-1].strip()
        if t and re.fullmatch(r"\w+", t):
            out.append(t)
    return out[:6]


def parse_symbols(text, relp, ext, symbols, state_hints):
    """提取类/接口/继承/实现/方法签名与前端状态线索，供 UML/架构图选点。

    每个类一条记录：{kind,name,module?,extends,implements,methods,file,line}。
    只收事实，不推断业务含义；超量在 scan 层截断。
    """
    decls = []
    if ext == ".java":
        for m in JAVA_TYPE_DECL_RE.finditer(text):
            mods = (m.group("mods") or "")
            kind = m.group("kind")
            decls.append({
                "kind": kind,
                "name": m.group("name"),
                "stereotype": ("<<abstract>>" if "abstract" in mods else
                               "<<interface>>" if kind == "interface" else
                               "<<enum>>" if kind == "enum" else ""),
                "extends": _clean_types(m.group("ext")),
                "implements": _clean_types(m.group("impl")),
                "line": line_of(text, m.start()),
            })
        for m in JAVA_METHOD_RE.finditer(text):
            # 方法归属到最近的前一个类型声明
            owner = None
            for d in decls:
                if d["line"] <= line_of(text, m.start()):
                    owner = d
            if owner is not None:
                sig = "%s(%s)" % (m.group("name"), "…" if m.group("args").strip() else "")
                if sig not in owner.setdefault("methods", []):
                    owner["methods"].append(sig)
    elif ext == ".py":
        for m in PY_CLASS_RE.finditer(text):
            decls.append({
                "kind": "class", "name": m.group("name"), "stereotype": "",
                "extends": _clean_types(m.group("bases")), "implements": [],
                "line": line_of(text, m.start()),
            })
        for m in PY_METHOD_RE.finditer(text):
            owner = None
            for d in decls:
                if d["line"] <= line_of(text, m.start()):
                    owner = d
            if owner is not None:
                sig = "%s(%s)" % (m.group("name"), "…" if m.group("args").strip() else "")
                if sig not in owner.setdefault("methods", []):
                    owner["methods"].append(sig)
    elif ext in (".ts", ".tsx", ".js", ".jsx", ".vue"):
        for m in TS_CLASS_RE.finditer(text):
            decls.append({
                "kind": "class", "name": m.group("name"), "stereotype": "",
                "extends": _clean_types(m.group("ext")),
                "implements": _clean_types(m.group("impl")),
                "line": line_of(text, m.start()),
            })
        if VUE_COMPONENT_RE.search(text):
            state_hints.append({"kind": "vue-component", "file": relp,
                                "line": line_of(text, VUE_COMPONENT_RE.search(text).start())})
    for d in decls:
        d["file"] = relp
        d["methods"] = d.get("methods", [])[:10]
        symbols.append(d)
    for name, rx in STATE_HINT_RES:
        m = rx.search(text)
        if m:
            state_hints.append({"kind": name, "file": relp, "line": line_of(text, m.start())})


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
    symbols, state_hints = [], []
    configs, docs, entries, mapper_xml = [], [], [], []
    build_files, script_files, test_files, deploy_files = [], [], [], []
    ports = []
    dir_stats = {}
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

            # ---- 目录骨架：只统计前两层，文件数含文档，行数只算代码 ----
            parts = rp.split("/")[:-1]
            for depth in range(1, min(2, len(parts)) + 1):
                pref = "/".join(parts[:depth])
                st = dir_stats.setdefault(pref, {"files": 0, "loc": 0})
                st["files"] += 1
                if ext in LOC_EXTS:
                    st["loc"] += loc

            # ---- 生命周期线索：构建/脚本/测试/部署/端口（启发式，需复核） ----
            if fn in BUILD_FILES or low.endswith(".gradle") or low.endswith(".gradle.kts"):
                build_files.append(rp)
            if ext in (".sh", ".bat", ".ps1"):
                script_files.append(rp)
            if DEPLOY_FILE_RE.search("/" + rp):
                deploy_files.append(rp)
            if TEST_FILE_RE.search(fn) or "/test/" in "/" + rp.lower() or "/tests/" in "/" + rp.lower():
                test_files.append(rp)
            if low.startswith(".env") or ext in (".properties", ".yml", ".yaml", ".json"):
                for m in PORT_RE.finditer(text):
                    val = int(m.group(1))
                    if 1 <= val <= 65535 and (rp, val) not in ports:
                        ports.append((rp, val))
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
            if ext in (".java", ".py", ".ts", ".tsx", ".js", ".jsx", ".vue"):
                parse_symbols(text, rp, ext, symbols, state_hints)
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

    tree_nodes = [
        {"path": p, "depth": p.count("/") + 1, "files": st["files"],
         "loc": st["loc"], "role": dir_role(p)}
        for p, st in sorted(dir_stats.items(), key=lambda kv: (kv[0].count("/"), kv[0]))
    ]
    structure = {"tree": tree_nodes, "text": render_tree(tree_nodes),
                 "note": "前两层目录统计（文件数含文档，行数只算代码）；职责标签为目录名启发式，需读码确认。"}
    lifecycle = {
        "build": sorted(set(build_files))[:40],
        "scripts": sorted(set(script_files))[:40],
        "tests": sorted(set(test_files))[:60],
        "deploy": sorted(set(deploy_files))[:40],
        "configs": sorted(set(configs))[:60],
        "entries": sorted(set(entries))[:30],
        "ports": [{"file": f, "port": p} for f, p in ports[:40]],
        "note": "构建/测试/部署/端口线索来自文件名与配置文本，属启发式；端口要回配置文件确认用途。",
    }

    # UML 符号去重（同名同类只留首个）+ 截断；继承/实现关系单独汇总，便于画类图选点
    uniq_symbols, seen_sym = [], set()
    for s in symbols:
        key = (s.get("kind"), s.get("name"), s.get("file"))
        if s.get("name") and key not in seen_sym:
            seen_sym.add(key)
            uniq_symbols.append(s)
    uniq_symbols = uniq_symbols[:600]
    relations = []
    for s in uniq_symbols:
        for parent in s.get("extends", []):
            relations.append({"from": s["name"], "to": parent, "kind": "inherit"})
        for iface in s.get("implements", []):
            relations.append({"from": s["name"], "to": iface, "kind": "implements"})
    # 状态管理线索去重
    uniq_state, seen_state = [], set()
    for h in state_hints:
        key = (h["kind"], h["file"])
        if key not in seen_state:
            seen_state.add(key)
            uniq_state.append(h)

    return {
        "root": root, "theme": theme,
        "scanned_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "scanned_files": scanned, "skipped_oversize": skipped_size,
        "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1]["loc"])),
        "modules": module_list,
        "structure": structure,
        "lifecycle": lifecycle,
        "counts": {"apis": len(apis), "entities": len(uniq_entities), "jobs": len(jobs),
                   "listeners": len(listeners), "pages": len(pages), "routes": len(routes),
                   "mapper_xml": len(mapper_xml), "docs": len(docs),
                   "classes": len(uniq_symbols), "relations": len(relations),
                   "state_hints": len(uniq_state)},
        "apis": apis[:500], "entities": uniq_entities[:500], "jobs": jobs[:200],
        "listeners": listeners[:200], "pages": pages[:300], "routes": routes[:300],
        "symbols": uniq_symbols, "relations": relations[:400], "state_hints": uniq_state[:200],
        "configs": sorted(set(configs))[:100], "entries": sorted(set(entries))[:50],
        "mapper_xml": mapper_xml[:200],
        "docs": sorted(docs)[:200],
        "deck_plan": suggestion,
        "heuristic": True,
        "note": "正则/约定式扫描结果，接口路径、表名、继承实现关系需结合源码复核；未做编译级解析。",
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
    if c.get("classes"):
        L += ["> UML 线索：类/接口/枚举 **%d**、继承/实现关系 %d、状态管理线索 %d"
              "（正则启发，画类图/架构图前回源码复核；见 `code-map.json` 的 `symbols`/`relations`）。"
              % (c["classes"], c["relations"], c.get("state_hints", 0)), ""]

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

    st = d.get("structure") or {}
    if st.get("text"):
        L += ["## 目录骨架（前两层）", "", "```text", st["text"], "```", "",
              "> 图版：`tree_diagram.py --from-dir <工程根> --depth 2 "
              "--expand \"<重点模块>\"`，出 PNG 后挂到「目录结构」卡；一张图最多 3 张卡。", ""]
    lc = d.get("lifecycle") or {}

    def _lc(title, key, hint):
        items = lc.get(key) or []
        if not items:
            return []
        lines = ["### %s（%d）" % (title, len(items)), ""]
        lines += ["- `%s`" % (x if isinstance(x, str) else "%s:%s" % (x["file"], x["port"]))
                  for x in items[:25]]
        if len(items) > 25:
            lines.append("- …其余见 `code-map.json` 的 `lifecycle.%s`" % key)
        lines += ["", "> %s" % hint, ""]
        return lines

    body = []
    body += _lc("构建入口", "build", "版本/命令/产物目录要回文件确认，别按文件名猜。")
    body += _lc("运行脚本", "scripts", "启动顺序、依赖服务、失败重试写进「环境搭建」章。")
    body += _lc("测试线索", "tests", "分清单测/集成/冒烟；没有测试就写「当前无自动化测试」。")
    body += _lc("部署与 CI", "deploy", "部署形态（jar/容器/静态包）、环境差异、回滚方式。")
    body += _lc("端口线索", "ports", "端口用途要对照配置与启动日志，避免与其他服务冲突。")
    if body:
        L += ["## 生命周期线索（构建 / 运行 / 测试 / 部署）", ""] + body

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
    # UML 符号表（类图候选）
    syms = d.get("symbols") or []
    if syms:
        L += ["## 类 / 接口 / 枚举（UML 类图候选，需复核）", "",
              "| 类型 | 名称 | 继承 | 实现 | 方法数 | 位置 |",
              "|---|---|---|---|---:|---|"]
        for s in syms[:80]:
            L.append("| %s | %s | %s | %s | %d | `%s:%d` |" % (
                s.get("kind", ""), s.get("name", ""),
                ", ".join(s.get("extends") or []) or "—",
                ", ".join(s.get("implements") or []) or "—",
                len(s.get("methods") or []), s.get("file", ""), s.get("line", 0)))
        L += ["", "> 画类图：`code_diagram.py --spec`（type=class）。先把核心类的 "
              "attrs/methods 与关系补进 spec，正则只给方法名不给字段类型。", ""]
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
