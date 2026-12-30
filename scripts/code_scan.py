#!/usr/bin/env python3
"""代码工程侦察：模块 / 规模 / 接口 / 数据模型 / 定时任务 / 页面 / 配置 / 文档。

只做只读扫描与正则级启发（heuristic），不做编译/AST，所有结果都应在解读时
结合源码复核。产出：

  code-map.json   机器可读的工程地图 + 拆牌组建议
  code-map.md     人读摘要（终端同时打印 JSON 摘要）

用法：
  python3 code_scan.py --root <工程根> --out <目录> [--theme 名称] \
      [--deck-id 父牌组ID] [--max-files 20000] [--max-file-kb 2048]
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

# ---- 单文件应用（单 html 里塞 style + 内联库 + 应用脚本）----
# 这类工程没有目录/模块可切，靠「分区 + 路由注册表 + 全局状态对象」建地图。
HTML_EXTS = (".html", ".htm")
# 第三方内联整包的特征：UMD 头、库 banner、单行超长。命中即整块跳过，不计入行数/符号/卡量。
VENDOR_HEAD_RES = (
    ("Three.js", re.compile(r"Three\.js\s+r\d{2,3}")),
    ("license banner", re.compile(r"@license", re.I)),
    ("UMD bundle", re.compile(r"!function\s*\(\s*[te]\s*,\s*[te]\s*\)")),
    ("UMD bundle", re.compile(r"\(this,\s*function\s*\(")),
    ("known library", re.compile(
        r"react\.production\.min|vue(\.runtime)?\.(global|min)\.js|jquery|echarts", re.I)),
)
VENDOR_LINE_CHARS = 5000      # 单行超过这个长度，基本只能是压缩过的库
ROUTE_ASSIGN_RES = (
    re.compile(r"^ROUTES\[['\"](?P<k>[\w$.-]+)['\"]\]\s*=\s*\{", re.M),
    re.compile(r"^ROUTES\.(?P<k>[\w$]+)\s*=\s*\{", re.M),
)
TOP_CONST_RE = re.compile(r"^(?:const|let|var)\s+(?P<name>[\w$]+)\s*=\s*\{", re.M)
TOP_FUNC_RE = re.compile(r"^(?:async\s+)?function\s+(?P<name>[\w$]+)\s*\((?P<args>[^)]*)\)", re.M)
TOP_ARROW_RE = re.compile(r"^const\s+(?P<name>[\w$]+)\s*=\s*(?:\([^)]*\)|[\w$]+)\s*=>", re.M)
OBJ_KEY_RE = re.compile(r"^\s{2,4}(?P<key>[\w$\u4e00-\u9fa5-]+)\s*:\s*", re.M)
INLINE_KEY_RE = re.compile(r"(?:^|[{,])\s*['\"]?(?P<key>[A-Za-z_$][\w$-]*|[\u4e00-\u9fa5]{2,8})['\"]?\s*:")
UI_HELPER_RE = re.compile(r"(chip|panel|kpi|table|svg|prog|^ic$|pageHead|Chip$|^go$|^can$)", re.I)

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
    # 兜底：一层含 pom/build.gradle 的目录（pom 优先取 artifactId，与子模块口径一致）
    try:
        for name in sorted(os.listdir(root)):
            d = os.path.join(root, name)
            if not os.path.isdir(d) or name in SKIP_DIRS:
                continue
            pom = os.path.join(d, "pom.xml")
            if os.path.isfile(pom):
                art = name
                t = read_text(pom, 4096) or ""
                t_no_parent = re.sub(r"<parent>.*?</parent>", "", t, flags=re.S)
                m = re.search(r"<artifactId>\s*([^<\s]+)\s*</artifactId>", t_no_parent)
                if m:
                    art = m.group(1)
                result.append((d, art))
            elif os.path.isfile(os.path.join(d, "build.gradle")):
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
        if any(d == c or d.startswith(c + os.sep) or c.startswith(d + os.sep) for c in covered):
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
        if any(d == c or d.startswith(c + os.sep) or c.startswith(d + os.sep) for c in covered):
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


def detect_nested_maven_modules(root, covered):
    """顶层目录本身没有 pom、但一级子目录是一组 Maven 工程（如 web/epoint-xxx）时的模块识别。

    只认「直接子目录里有 pom.xml」的一层，不递归聚合 pom；父目录已被识别为模块时不重复拆。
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
        if os.path.isfile(os.path.join(d, "pom.xml")):
            continue  # 自身就是 Maven 工程，走 detect_maven_modules
        try:
            kids = sorted(os.listdir(d))
        except OSError:
            continue
        for kid in kids:
            kd = os.path.normpath(os.path.join(d, kid))
            if kid in SKIP_DIRS or kid.startswith(".") or not os.path.isdir(kd):
                continue
            pom = os.path.join(kd, "pom.xml")
            if not os.path.isfile(pom):
                continue
            art = kid
            t = read_text(pom, 4096) or ""
            t_no_parent = re.sub(r"<parent>.*?</parent>", "", t, flags=re.S)
            m = re.search(r"<artifactId>\s*([^<\s]+)\s*</artifactId>", t_no_parent)
            if m:
                art = m.group(1)
            out.append((kd, art))
    return out


def detect_modules(root, theme, exclude_abs=None):
    mods = []
    for detector in (detect_maven_modules, detect_gradle_modules, detect_npm_workspaces):
        found = detector(root)
        if found:
            mods = [(os.path.normpath(d), n) for d, n in found]
            break
    covered = {d for d, _ in mods} | {os.path.normpath(x) for x in (exclude_abs or []) if x}
    for d, n in detect_nested_maven_modules(root, covered):
        mods.append((d, n))
        covered.add(d)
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


def _html_page_like(root, rp):
    """判断一个 .html/.htm 是不是业务页面候选。返回 (title, related, bonus) 或 None。

    排除：生成式文档站目录、打包产物（/assets/<hash>.js）、只有挂载壳的模板页
    （public/index.html 这种正文为空的 <div id="app"></div>）、纯文本页面。
    """
    segs = rp.lower().split("/")[:-1]
    if any(s in HTML_CAND_SKIP_SEGS for s in segs):
        return None
    path = os.path.join(root, rp)
    try:
        if os.path.getsize(path) > HTML_CAND_MAX_BYTES:
            return None
        with open(path, "rb") as fh:
            text = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    if not text.strip() or HTML_BUNDLE_RE.search(text):
        return None
    body = text
    m = re.search(r"<body\b[^>]*>(.*?)</body\s*>", text, re.S | re.I)
    if m:
        body = m.group(1)
    visible = re.sub(r"(?is)<(script|style|noscript|template)\b.*?</\1\s*>|<!--.*?-->", " ", body)
    visible = re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", visible)).strip()
    if len(visible) < 15:
        return None
    tagset = {t.lower() for t in re.findall(r"<\s*([a-zA-Z][\w-]*)\b", body)}
    controls = len(tagset & HTML_CONTROL_TAGS)
    struct = len(tagset & HTML_STRUCT_TAGS)
    base = os.path.splitext(os.path.basename(rp))[0].lower()
    is_index = base in ("index", "home", "main", "welcome")
    if not is_index and controls < 1 and struct < 2:
        return None
    tm = re.search(r"(?is)<title\b[^>]*>(.*?)</title\s*>", text)
    title = re.sub(r"\s+", " ", tm.group(1)).strip() if tm else ""
    related = []
    for href in HTML_ASSET_RE.findall(text):
        if "://" in href or href.startswith("//"):
            continue
        cand = os.path.normpath(os.path.join(os.path.dirname(rp), href)).replace(os.sep, "/")
        if not cand.startswith("../") and os.path.isfile(os.path.join(root, cand)):
            related.append(cand)
    bonus = (12 if is_index else 0) + min(controls, 3) * 3 + min(struct, 3) * 2
    return title, related[:3], bonus


def scan_pages(root, exclude=None, only=None):
    """多端页面候选侦察（page_replica.py plan 的数据来源，只读）。

    覆盖五端：Web/H5（Vue/React 页面 + 纯 HTML 业务页）、微信小程序（WXML + app.json 路由）、
    Android（res/layout/*.xml + 引用它的 Activity/Fragment + strings.xml）、
    iOS（XIB/Storyboard + 所属 ViewController；以及可识别的 SwiftUI View）。
    第三方库/示例/测试/构建产物目录不参与候选；结果只是启发式候选，需人工核对后再写进 pages.json。
    返回 {"candidates": [...], "counts": {platform: n}}。
    """
    root = os.path.abspath(root)
    only_tops = {x.strip("/").split("/")[0] for x in (only or []) if x and x.strip()}
    vue_pages, react_pages, wxmls, layouts, xibs, boards, swift_files = [], [], [], [], [], [], []
    java_like, appjsons, strings_xml, objc_files, htmls = [], [], [], [], []
    for rp, fn in _page_walk(root, exclude):
        if only_tops and rp.split("/")[0] not in only_tops:
            continue
        ext = os.path.splitext(fn)[1].lower()
        low = rp.lower()
        if ext == ".wxml":
            wxmls.append(rp)
        elif ext == ".vue":
            vue_pages.append(rp)
        elif ext in (".jsx", ".tsx") and _react_page_like(rp):
            react_pages.append(rp)
        elif ext in HTML_EXTS:
            htmls.append(rp)
        elif ext == ".xib":
            xibs.append(rp)
        elif ext == ".storyboard":
            boards.append(rp)
        elif ext == ".swift":
            swift_files.append(rp)
        elif ext in (".m", ".mm"):
            objc_files.append(rp)
        elif ext == ".java" or ext == ".kt":
            java_like.append(rp)
        elif ext == ".xml" and ("/res/layout" in "/" + rp or low.startswith("res/layout")):
            layouts.append(rp)
        elif ext == ".xml" and ("/res/values" in "/" + rp) and fn == "strings.xml":
            strings_xml.append(rp)
        elif fn == "app.json":
            appjsons.append(rp)

    # 小程序 app.json：pages 列表 → 路由
    mp_routes = {}
    for aj in appjsons:
        txt = _read_text_limited(os.path.join(root, aj))
        for m in re.finditer(r"[\"'](pages/[^\"']+)[\"']", txt):
            mp_routes.setdefault(m.group(1).split("/")[-1], "/" + m.group(1))
    # Vue 路由：router 文件里 path ↔ import(...) 的后缀映射
    vue_routes = _vue_route_map(root, exclude)
    # Android：R.layout.<stem> → 引用它的 Activity/Fragment
    layout_users = {}
    stem_re = re.compile(r"R\.layout\.(\w+)")
    for jf in java_like:
        txt = _read_text_limited(os.path.join(root, jf))
        if "R.layout." not in txt:
            continue
        for m in stem_re.finditer(txt):
            layout_users.setdefault(m.group(1), []).append(jf)
    # iOS：ViewController 文件与 SwiftUI View
    vc_by_stem = {}
    for f in swift_files + objc_files:
        vc_by_stem.setdefault(os.path.splitext(os.path.basename(f))[0], []).append(f)
    swiftui = []
    for f in swift_files:
        txt = _read_text_limited(os.path.join(root, f))
        m = re.search(r"struct\s+(\w+)\s*:\s*(?:some\s+)?View\b", txt) or re.search(r"var\s+body\s*:\s*some\s+View", txt)
        if m and not re.search(r"\bPreviewProvider\b", txt[:200]):
            swiftui.append((f, m.group(1) if m.lastindex else os.path.splitext(os.path.basename(f))[0]))

    cands = []

    def add(platform, page_file, kind, related=None, title="", route="", score=0):
        cands.append({"platform": platform, "page_file": page_file, "kind": kind,
                      "related_files": [r for r in dict.fromkeys(related or []) if r and r != page_file],
                      "title": title or os.path.splitext(os.path.basename(page_file))[0],
                      "route": route or "",
                      "score": int(score) + _page_score(platform, page_file)})

    for rp in vue_pages + react_pages:
        kind = _vue_page_kind(rp)
        if not kind:
            continue
        platform = "h5" if kind == "h5" else "web"
        route = ""
        for suf, rt in vue_routes.items():
            if rp.endswith(suf):
                route = rt
                break
        if not route:
            m = re.search(r"/pages/(.+?)(?:\.[a-z0-9]+)?$", rp)
            if m and kind == "h5":
                route = "/" + m.group(1)
        add(platform, rp, "react" if rp.endswith((".jsx", ".tsx")) else "vue",
            title=_vue_title(rp), route=route)

    for rp in htmls:
        info = _html_page_like(root, rp)
        if not info:
            continue
        title, related, bonus = info
        add("web", rp, "html", related=related, title=title or os.path.splitext(os.path.basename(rp))[0],
            route=rp, score=bonus)

    for rp in wxmls:
        if any(seg.lower() in ("components", "component", "custom-tab-bar", "template", "templates")
               for seg in rp.split("/")[:-1]):
            continue
        stem = os.path.splitext(rp)[0]
        related = [stem + e for e in (".js", ".json", ".wxss") if os.path.isfile(os.path.join(root, stem + e))]
        parent = rp.split("/")[-2] if "/" in rp else ""
        add("miniprogram", rp, "wxml", related=related, title=parent or "index",
            route=mp_routes.get(parent, ""))

    for rp in layouts:
        stem = os.path.splitext(os.path.basename(rp))[0]
        related = list(layout_users.get(stem, []))[:3]
        prefix = rp.split("/res/layout")[0]
        sxml = [s for s in strings_xml if s.startswith(prefix + "/res/values")][:1]
        related += sxml
        route = os.path.splitext(os.path.basename(related[0]))[0] if layout_users.get(stem) else ""
        add("android", rp, "android-layout", related=related, title=stem, route=route)

    for rp in xibs + boards:
        stem = os.path.splitext(os.path.basename(rp))[0]
        related = sorted(vc_by_stem.get(stem, []), key=lambda f: (-_common_prefix_len(f, rp), f))[:2]
        if not related:
            txt = _read_text_limited(os.path.join(root, rp))
            for m in re.finditer(r"customClass=\"(\w+)\"", txt):
                related += vc_by_stem.get(m.group(1), [])[:1]
        title = stem if not stem.endswith("ViewController") else stem[:-len("ViewController")] + "ViewController"
        add("ios", rp, "ios-xib" if rp.endswith(".xib") else "ios-storyboard",
            related=related[:3], title=title, route=(related[0].split("/")[-1].rsplit(".", 1)[0] if related else ""))

    for rp, name in swiftui:
        # 已有 XIB/Storyboard 同名 VC 的不重复算
        if rp in sum((vc_by_stem.get(os.path.splitext(os.path.basename(x))[0], []) for x in xibs + boards), []):
            continue
        add("ios", rp, "swiftui", title=name, route=name, score=-5)

    cands.sort(key=lambda c: (c["platform"], -c["score"], c["page_file"]))
    counts = {}
    for c in cands:
        counts[c["platform"]] = counts.get(c["platform"], 0) + 1
    return {"candidates": cands, "counts": counts}


PAGE_SKIP_DIRS = SKIP_DIRS | {
    "Pods", "Carthage", "DerivedData", "miniprogram_npm", "bower_components",
    "third_party", "thirdparty", "ThirdParty", "__tests__", "__mocks__", "mocks",
    "WeexFramework", "fastclick",
}
# 示例/演示目录只在靠顶层时排除（避免误伤 src/main/java/com/xxx/demo 这类包路径）
PAGE_TOP_SKIP = {"example", "examples", "Example", "Examples", "sample", "samples", "Sample", "Samples",
                 "demo", "demos", "Demo", "Demos"}
PAGE_SKIP_SEG_RE = re.compile(r"(^|/)(third[-_]?party|external|vendor/bundle)(/|$)", re.I)
VUE_IMPORT_ROUTE_RE = re.compile(
    r"path\s*:\s*[\"']([^\"']+)[\"'][^{}]*?component\s*:\s*\(?\)?\s*=>\s*import\(\s*[\"']([^\"']+)[\"']")
# ---- 纯 HTML/静态前端页面候选（jQuery / layui / 原生多页站点，无 .vue 可扫）----
HTML_CAND_SKIP_SEGS = {"docs", "doc", "documentation", "site", "coverage", "reports", "manual", "wiki"}
HTML_CAND_MAX_BYTES = 300 * 1024
# Vite/webpack 打包产物（dist 已被 SKIP_DIRS 排除，这里兜底散落的 bundles）
HTML_BUNDLE_RE = re.compile(
    r"""<script[^>]+type=["']module["'][^>]+src=["'][^"']*/assets/[^"']+-[A-Za-z0-9_-]{6,}\.js""", re.I)
HTML_CONTROL_TAGS = {"button", "input", "select", "textarea", "form", "table"}
HTML_STRUCT_TAGS = {"nav", "header", "aside", "main", "section", "footer", "ul", "ol"}
HTML_ASSET_RE = re.compile(r"""<(?:link[^>]+href|script[^>]+src)=["']([^"'#?]+\.(?:css|js))["']""", re.I)


def _page_walk(root, exclude=None):
    extra = {x.strip("/") for x in (exclude or []) if x and x.strip()}
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = rel(dirpath, root)
        depth = 0 if rel_dir == "." else rel_dir.count("/") + 1
        keep = []
        for d in dirnames:
            if d.startswith(".") or d in PAGE_SKIP_DIRS or d in extra:
                continue
            if d in PAGE_TOP_SKIP and depth <= 1:
                continue
            if PAGE_SKIP_SEG_RE.search((rel_dir if rel_dir != "." else "") + "/" + d):
                continue
            keep.append(d)
        dirnames[:] = sorted(keep)
        for fn in sorted(filenames):
            yield (fn if rel_dir == "." else rel_dir + "/" + fn), fn


def _react_page_like(rp):
    low = rp.lower()
    if low.endswith((".test.jsx", ".test.tsx", ".spec.jsx", ".spec.tsx", ".d.ts")):
        return False
    return _vue_page_kind(rp) is not None


VUE_SKIP_SEGMENTS = {"components", "component", "libs", "lib", "plugins", "element-ui", "assets",
                     "static", "vendor", "common", "utils", "utils", "mixins", "directives", "webapp",
                     "customize", "partials", "layout-components"}
VUE_PAGE_SEGMENTS = {"views", "view", "pages", "page", "screens", "screen"}


def _vue_page_kind(rp):
    """判断一个 .vue/.jsx/.tsx 是不是页面：必须落在 pages/views/screens 目录下，且不在组件/第三方/静态目录里。

    返回 'h5'（uni-app 等 pages 结构）、'web'（views 结构）或 None（不是页面候选）。
    """
    segs = [s.lower() for s in rp.split("/")[:-1]]
    if any(s in VUE_SKIP_SEGMENTS for s in segs):
        return None
    if not any(s in VUE_PAGE_SEGMENTS for s in segs):
        return None
    low = rp.lower()
    if "pages" in segs and "views" not in segs:
        return "h5"
    if "/h5" in low or low.startswith("h5/"):
        return "h5"
    return "web"


def _vue_title(rp):
    parts = rp.split("/")
    stem = os.path.splitext(parts[-1])[0]
    par = parts[-2] if len(parts) >= 2 else ""
    if stem.lower() not in ("index", "main"):
        return stem
    if par.lower() in ("pages", "views", "page", "view"):
        for seg in reversed(parts[:-2]):
            if seg.lower() not in ("src", "pages", "views", "page", "view"):
                return seg
    return par or stem


def _read_text_limited(path, limit=512 * 1024):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", errors="replace")
    except OSError:
        return ""


def _common_prefix_len(a, b):
    n = 0
    for x, y in zip(a.split("/"), b.split("/")):
        if x != y:
            break
        n += 1
    return n


def _vue_route_map(root, exclude=None):
    """从 router 文件里抽 path ↔ 组件 import 的对应关系，key 为组件路径后缀（去 @/ 前缀与扩展名）。"""
    out = {}
    for rp, fn in _page_walk(root, exclude):
        low = rp.lower()
        if "router" not in low or os.path.splitext(fn)[1].lower() not in (".js", ".ts"):
            continue
        txt = _read_text_limited(os.path.join(root, rp), 256 * 1024)
        for m in VUE_IMPORT_ROUTE_RE.finditer(txt):
            path, imp = m.group(1), m.group(2)
            key = re.sub(r"^@/", "", imp.split("?")[0])
            key = re.sub(r"\.(vue|jsx?|tsx?)$", "", key)
            if key:
                out.setdefault(key, path)
    return out


def _page_score(platform, rp):
    low = rp.lower()
    base = os.path.splitext(os.path.basename(rp))[0].lower()
    score = 0
    if base in ("index", "home", "main", "welcome"):
        score += 30
    if base in ("login", "mine", "personal", "user", "center", "profile"):
        score += 20
    if any(h in low for h in ("welcome", "home", "login", "main", "mine", "personal", "index")):
        score += 10
    if "历史记录" in rp or "备份" in rp or "backup" in low:
        score -= 25
    if "/branch/" in low or low.startswith("branch/"):
        score -= 20
    if "launchscreen" in base:
        score -= 60
    return score - rp.count("/")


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


# ---------------------------------------------------------------- 单文件应用扫描

def _brace_block(lines, start_line, limit=400):
    """从 start_line（1 基，形如 `const S = {`）取到与之配平的 `}` 行，返回 (end_line, body_text)。

    只做括号计数，遇到字符串里的花括号会有偏差；单文件工程里用于「状态对象取键预览」足够，
    关键结论仍要回源码确认。
    """
    depth = 0
    started = False
    body = []
    end_line = start_line
    for i in range(start_line - 1, min(len(lines), start_line - 1 + limit)):
        ln = lines[i]
        body.append(ln)
        for ch in ln:
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
        end_line = i + 1
        if started and depth <= 0:
            break
    return end_line, "\n".join(body)


def scan_single_html(text, relp):
    """单文件应用的工程地图：style/script 分区、内联第三方库识别、路由表、状态对象、函数清单。

    针对「一个 html 里包含样式 + 内联库 + 应用脚本」的演示/单页工程。返回的结构直接并入
    code-map.json 的 `single_file` 字段；`vendored` 区间内的内容不参与行数、符号与卡量估算。
    """
    lines = text.splitlines()
    total = len(lines)
    blocks, open_kind, start = [], None, 0
    for i, ln in enumerate(lines, 1):
        low = ln.lower()
        if open_kind is None:
            m = re.search(r"<(style|script)\b", low)
            if m:
                open_kind = m.group(1)
                start = i
                tail = low[low.find("<" + open_kind) + 1:]
                if ("</%s>" % open_kind) in tail:
                    blocks.append((open_kind, i, i))
                    open_kind = None
        elif ("</%s>" % open_kind) in low:
            blocks.append((open_kind, start, i))
            open_kind = None
    if open_kind:
        blocks.append((open_kind, start, total))

    sections, vendored = [], []
    app_texts = []          # [(起始行, 文本)]
    app_loc = style_loc = 0
    for kind, s, e in blocks:
        seg = lines[s - 1:e]
        body = "\n".join(seg)
        longest = max((len(x) for x in seg), default=0)
        chars = sum(len(x) for x in seg)
        ext_hit = re.search(r"<script[^>]*\bsrc\s*=", seg[0], re.I) if kind == "script" else None
        is_vendor, reason, sec_kind = False, "", kind
        if kind == "script" and ext_hit and len(seg) <= 1:
            sec_kind, reason = "external", "外链脚本，未下载"
        elif kind == "script":
            head = body[:400]
            avg = chars / float(max(1, len(seg)))
            banner = ""
            for label, rx in VENDOR_HEAD_RES:
                if rx.search(head):
                    banner = label
                    break
            # 压缩产物是「行极少、单行极长」；而业务代码里可能有超长 base64/内联 SVG 的个别行，
            # 所以不看最长行本身，看最长行与平均行长的组合，避免把应用脚本误判成库。
            dense = longest >= VENDOR_LINE_CHARS and (avg >= 400 or longest >= 200000)
            if banner:
                is_vendor, reason = True, "库 banner 命中：%s" % banner
            elif dense:
                is_vendor, reason = True, "单行 %d 字符、均行 %.0f，按压缩产物跳过" % (longest, avg)
            sec_kind = "vendored" if is_vendor else "app"
        # 非空行：style 与 app 都按有效行统计
        nz = sum(1 for x in seg if x.strip())
        if kind == "style":
            style_loc += nz
        elif sec_kind == "app":
            app_loc += nz
            app_texts.append((s, body))
        rec = {"kind": sec_kind, "start_line": s, "end_line": e, "lines": e - s + 1,
               "nonempty": nz, "chars": chars, "max_line_chars": longest}
        if reason:
            rec["note"] = reason
        sections.append(rec)
        if is_vendor:
            vendored.append({"start_line": s, "end_line": e, "lines": e - s + 1,
                             "chars": chars, "reason": reason})

    routes, state_objects, functions, boot_hooks = [], [], [], []
    for base, body in app_texts:
        for rx in ROUTE_ASSIGN_RES:
            for m in rx.finditer(body):
                routes.append({"key": m.group("k"), "line": base + body[:m.start()].count("\n")})
        for m in TOP_CONST_RE.finditer(body):
            ln = base + body[:m.start()].count("\n")
            end_ln, blk = _brace_block(lines, ln)
            if end_ln == ln:   # 单行字典（DEVICE_STATE = {...} 这类）按内联键提取
                keys = [k for k in dict.fromkeys(INLINE_KEY_RE.findall(lines[ln - 1]))][:8]
            else:
                keys = [k for k in dict.fromkeys(OBJ_KEY_RE.findall(blk))][:8]
            state_objects.append({"name": m.group("name"), "line": ln,
                                  "end_line": end_ln, "keys": keys})
        for m in TOP_FUNC_RE.finditer(body):
            functions.append({"name": m.group("name"),
                              "line": base + body[:m.start()].count("\n"),
                              "kind": "function",
                              "args": m.group("args").strip()[:60]})
        for m in TOP_ARROW_RE.finditer(body):
            functions.append({"name": m.group("name"),
                              "line": base + body[:m.start()].count("\n"),
                              "kind": "arrow", "args": ""})
        for m in re.finditer(r"DOMContentLoaded|hashchange|window\.onload", body):
            boot_hooks.append({"event": m.group(0),
                               "line": base + body[:m.start()].count("\n")})
    # 去重（同一 key 重复注册是覆盖，保留首次）
    seen_r, uniq_routes = set(), []
    for r in routes:
        if r["key"] not in seen_r:
            seen_r.add(r["key"])
            uniq_routes.append(r)
    seen_f, uniq_func = set(), []
    for f in functions:
        if f["name"] not in seen_f:
            seen_f.add(f["name"])
            uniq_func.append(f)
    ui_helpers = [f for f in uniq_func if UI_HELPER_RE.search(f["name"])]
    state_objects.sort(key=lambda x: x["line"])

    return {
        "file": relp, "total_lines": total,
        "style_loc": style_loc, "app_loc": app_loc,
        "sections": sections, "vendored": vendored,
        "routes": uniq_routes,
        "state_objects": state_objects[:40],
        "functions": uniq_func[:400],
        "ui_helpers": ui_helpers[:60],
        "boot_hooks": boot_hooks[:20],
        "counts": {"sections": len(sections), "vendored": len(vendored),
                   "routes": len(uniq_routes), "state_objects": len(state_objects),
                   "functions": len(uniq_func), "ui_helpers": len(ui_helpers)},
        "note": "正则启发：路由/状态对象/函数清单需回源码复核；vendored 区间不计入规模与卡量。",
    }


# ---------------------------------------------------------------- 扫描

def _only_match(rel_path, only_list):
    """--only 条目命中判定：rel_path 等于条目、位于条目之下、或是条目的祖先目录（支持按子路径裁作用域）。"""
    for o in only_list:
        if rel_path == o or rel_path.startswith(o + "/") or o.startswith(rel_path + "/"):
            return True
    return False


def scan(root, theme, max_files, max_kb, deck_id, exclude_abs=None, only=None, single_file=False):
    exclude_abs = {os.path.normpath(x) for x in (exclude_abs or []) if x}
    # --only：真实工作空间里常混着宿主框架、第三方子包、构建产物；
    # 不裁作用域时 vue-web/node_modules 这类目录会把自研模块的信号淹掉（行数、页面数全被拉偏）。
    # 既支持顶层目录（web），也支持子路径（web/epoint-web-yst/src/main/java）。
    only = [x.strip().strip("/") for x in (only or []) if x and x.strip()]
    modules = detect_modules(root, theme, exclude_abs)
    if only:
        kept = []
        for d, name in modules:
            pre = rel(d, root)
            if pre == "." or _only_match(pre, only):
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
    truncated = False
    html_best = None   # (非空行, 相对路径, 文本)：单文件应用的候选
    html_big = 0       # 非空行 ≥500 的 html 个数；有多个说明是多页站点/预览集合，不按单文件应用处理

    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = rel(dirpath, root)
        if only:
            if rel_dir == ".":
                dirnames[:] = [d for d in dirnames if _only_match(d, only)]
            elif not _only_match(rel_dir, only):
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
            if scanned >= max_files:
                truncated = True
                break
            scanned += 1
            text = read_text(full, max_kb)
            if text is None:
                skipped_size += 1
                continue
            if ext in HTML_EXTS:
                nz = sum(1 for ln in text.splitlines() if ln.strip())
                if nz >= 500:
                    html_big += 1
                if html_best is None or nz > html_best[0]:
                    html_best = (nz, rp, text)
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
        if truncated:
            break

    # ---- 单文件应用：一个 html 里塞样式/内联库/应用脚本时，按分区建模 ----
    single = None
    if html_best:
        html_nz, html_rp, html_text = html_best
        total_loc = sum(v["loc"] for v in languages.values()) or 1
        html_loc = sum(v["loc"] for ext, v in languages.items() if ext in HTML_EXTS)
        # 自动启用只在「小而单页」的工程上开：文件很多、html 又多，是站点/文档集，不是单文件应用
        if single_file or (scanned <= 60 and html_big == 1 and html_nz >= 800
                           and html_loc >= 0.6 * total_loc):
            single = scan_single_html(html_text, html_rp)
            owner = mod_map.get(module_of(html_rp, prefixes))
            if owner is not None:
                # 样式与内联库不是业务逻辑：从模块规模里扣掉，否则 6666 行会估出 20+ 张卡
                excluded = sum(s["nonempty"] for s in single["sections"]
                               if s["kind"] in ("style", "vendored", "external"))
                owner["loc"] = max(1, owner["loc"] - excluded)
                owner["_est_override"] = min(80, max(8, round(single["app_loc"] / 55.0)))
                owner["single_file"] = html_rp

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
    scanned_paths = [m.get("path") or "." for m in module_list]
    only_missing = [o for o in only if not any(
        p == o or p.startswith(o + "/") or o.startswith(p + "/") for p in scanned_paths)]
    if not module_list and mod_map:  # 纯文档/配置仓：保留根模块占位
        module_list = list(mod_map.values())[:1]
    for m in module_list:
        m.pop("_top_dirs", None)
    module_list.sort(key=lambda m: m["loc"], reverse=True)
    suggestion = build_suggestion(module_list, theme, deck_id)
    if single:
        suggestion["single_file"] = True
        if not suggestion["subdecks"]:
            suggestion["advice"] = (
                "单文件应用：%d 个路由注册、%d 个顶层函数，建议一套父牌组 + 按解读章节拆 :: 子牌组"
                "（分区/状态/路由权限/组件库/业务链路/边界），不要按 26 个页面逐页出卡。"
                % (single["counts"]["routes"], single["counts"]["functions"]))
    for m in module_list:
        m.pop("_est_override", None)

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

    try:
        page_scan = scan_pages(root, only=only)
    except Exception:  # noqa: BLE001 —— 页面候选只是辅助线索，不能拖垮主导航扫描
        page_scan = {"candidates": [], "counts": {}}

    return {
        "root": root, "theme": theme,
        "scanned_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "scanned_files": scanned, "skipped_oversize": skipped_size,
        "truncated": truncated, "max_files": max_files,
        "only": [x.strip().strip("/") for x in only],
        "only_missing": only_missing,
        "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1]["loc"])),
        "modules": module_list,
        "structure": structure,
        "lifecycle": lifecycle,
        "counts": {"apis": len(apis), "entities": len(uniq_entities), "jobs": len(jobs),
                   "listeners": len(listeners), "pages": len(pages),
                   "routes": len(single["routes"]) if single else len(routes),
                   "mapper_xml": len(mapper_xml), "docs": len(docs),
                   "classes": len(uniq_symbols), "relations": len(relations),
                   "state_hints": len(uniq_state)},
        "single_file": single,
        "apis": apis[:500], "entities": uniq_entities[:500], "jobs": jobs[:200],
        "listeners": listeners[:200], "pages": pages[:300], "routes": routes[:300],
        "symbols": uniq_symbols, "relations": relations[:400], "state_hints": uniq_state[:200],
        "configs": sorted(set(configs))[:100], "entries": sorted(set(entries))[:50],
        "mapper_xml": mapper_xml[:200],
        "docs": sorted(docs)[:200],
        "deck_plan": suggestion,
        "page_candidates": page_scan["candidates"][:200],
        "page_candidate_counts": page_scan["counts"],
        "frontend_pages": {"has_pages": bool(page_scan["candidates"]),
                           "candidate_count": len(page_scan["candidates"]),
                           "by_platform": page_scan["counts"]},
        "heuristic": True,
        "note": "正则/约定式扫描结果，接口路径、表名、继承实现关系需结合源码复核；未做编译级解析。",
    }


def est_cards(m):
    """粗估业务卡量：代码行 + 接口/实体信号，仅用于拆套讨论。"""
    if m.get("_est_override"):
        return m["_est_override"]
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
    prof = d.get("project_profile") or {}
    if prof:
        L += ["## 工程类型与边界（project_profile）", "",
              "- 工程类型：`%s`%s；扫描文件 %d" % (
                  prof.get("project_type"), "（待确认）" if prof.get("needs_confirm") else "",
                  prof.get("scanned_files", 0))]
        if prof.get("subapps"):
            L += ["", "| 子应用/子工程路径 | 类型/端 | 框架 | 版本 | 构建命令 | 备注 |", "|---|---|---|---|---|---|"]
            for s in prof["subapps"][:20]:
                L.append("| `%s` | %s | %s | %s | %s | %s |" % (
                    s.get("path", ""), s.get("type", ""), s.get("framework", ""),
                    s.get("version", ""), s.get("build_cmd", ""), "；".join(s.get("notes") or [])))
        rf = prof.get("risk_flags") or []
        if rf:
            L += ["", "### 风险开关（默认值/位置）", ""]
            L += ["- `%s:%s` `%s` = `%s`" % (x["file"], x["line"], x["name"], x["value"]) for x in rf[:20]]
        sec = prof.get("secrets") or []
        if sec:
            L += ["", "### 凭据/内网地址位置（已脱敏，只记位置）", ""]
            L += ["- `%s:%s`（%s）" % (x["file"], x["line"], x["kind"]) for x in sec[:30]]
        L += ["", "> 完整画像见同目录 `project_profile.json` / `project_profile.md`（含语法候选、存储/接口/逻辑线索）。", ""]
    if d.get("truncated"):
        L += ["", "> ⚠️ **扫描已达 `--max-files` 上限（%d），结果不完整**：未扫到的目录会整块缺失（模块表可能漏工程）。"
              "请用 `--only` 裁作用域（如只扫本次交付的子工程）或调大 `--max-files` 后重扫。" % d.get("max_files", 0), ""]
    if d.get("only_missing"):
        L += ["", "> ⚠️ `--only` 中的这些路径没有扫到任何代码（目录名写错 / 目录不存在 / 被截断 / 只有非代码文件）：%s"
              % "、".join("`%s`" % x for x in d["only_missing"]), ""]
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

    sf = d.get("single_file")
    if sf:
        L += ["## 单文件分区：`%s`" % sf["file"], "",
              "总行 **%d**；应用脚本有效行 **%d**、样式 **%d**。" % (
                  sf["total_lines"], sf["app_loc"], sf["style_loc"]),
              "",
              "| # | 类型 | 行区间 | 行数 | 最长行 | 说明 |",
              "|---:|---|---|---:|---:|---|"]
        for i, s in enumerate(sf["sections"], 1):
            L.append("| %d | %s | %d–%d | %d | %d | %s |" % (
                i, s["kind"], s["start_line"], s["end_line"], s["lines"],
                s["max_line_chars"], s.get("note", "")))
        L += ["", "> `vendored` 是内联的第三方压缩库：不计行数、不出卡，读码与出卡一律跳过。", ""]
        if sf["routes"]:
            L += ["### 路由注册表（%d）" % sf["counts"]["routes"], "",
                  "| key | 行 |", "|---|---:|"]
            for r in sf["routes"]:
                L.append("| `%s` | %d |" % (r["key"], r["line"]))
            L += ["", "> 路由 key 即页面身份；出卡讲「注册方式 + 渲染契约」，不要逐页写说明书。", ""]
        if sf["state_objects"]:
            L += ["### 顶层状态/配置对象（%d）" % sf["counts"]["state_objects"], "",
                  "| 名称 | 行区间 | 键预览 |", "|---|---|---|"]
            for o in sf["state_objects"][:16]:
                L.append("| `%s` | %d–%d | %s |" % (
                    o["name"], o["line"], o["end_line"],
                    ", ".join(o["keys"][:6]) or "—"))
            L += [""]
        if sf["ui_helpers"]:
            L += ["### UI 组件/工具函数（%d）" % len(sf["ui_helpers"]), ""]
            L += ["- `%s()` — 行 %d" % (f["name"], f["line"]) for f in sf["ui_helpers"][:20]]
            L += [""]
        if sf["boot_hooks"]:
            L += ["### 启动/导航钩子", ""]
            L += ["- `%s` — 行 %d" % (h["event"], h["line"]) for h in sf["boot_hooks"]]
            L += [""]
        L += ["> 代码示例卡选段顺序：启动钩子 → 路由渲染入口 → 状态字典 → 权限判定 → 核心算法。"
              "片段 ≤18 行、单行 ≤72 字符，用 `code_scan` 给的行号做 `code_ref`。", ""]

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
    ap.add_argument("--deck-id", dest="deck_id", type=int, default=None,
                    help="建议父牌组 ID；不传则由 id_policy 只读扫描本地与 AnkiConnect 给出避让占用的建议值")
    ap.add_argument("--max-files", dest="max_files", type=int, default=20000)
    ap.add_argument("--max-file-kb", dest="max_kb", type=int, default=2048)
    ap.add_argument("--only", default=None,
                    help="只扫这些相对路径（逗号分隔，如 epoint-bug-component,epoint-bug-vue,sql）；"
                         "真实工作空间里宿主框架/第三方子包不必解读时用它裁作用域")
    ap.add_argument("--single-file", dest="single_file", action="store_true",
                    help="按单文件应用扫描（一个 html 含 style+内联库+应用脚本）："
                         "识别 vendored 压缩块、路由注册表、顶层状态对象；默认在 html 占比 ≥60%% 时自动启用")
    ap.add_argument("--no-profile", dest="no_profile", action="store_true",
                    help="跳过工程画像（project_profile：类型/子应用边界/路由/开关/凭据位置/语法与七维线索）")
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
    deck_id_source = "explicit"
    if args.deck_id is None:
        import id_policy
        _lu, _sc, _hint = id_policy.scan_local_ids([os.path.join(root, "anki")])
        _used = id_policy.merge_anki_into_used(dict(_lu), id_policy.query_anki_ids(timeout=1.0))
        deck_id, _child_start = id_policy.suggest_block(
            _used, 0, id_policy.DEFAULT_PREFIX, start_hint=_hint)
        deck_id_source = "suggested"
    data = scan(root, theme, args.max_files, args.max_kb, deck_id,
                exclude_abs=exclude, only=[x for x in (args.only or "").split(",") if x.strip()],
                single_file=args.single_file)
    data["deck_plan"]["deck_id_source"] = deck_id_source
    profile_json = profile_md_path = None
    project_type = None
    if not getattr(args, "no_profile", False):
        try:
            import code_profile
            prof = code_profile.scan_profile(
                root, only=[x for x in (args.only or "").split(",") if x.strip()],
                exclude_abs=exclude)
            data["project_profile"] = prof
            profile_json = os.path.join(out, "project_profile.json")
            profile_md_path = os.path.join(out, "project_profile.md")
            json.dump(prof, open(profile_json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            open(profile_md_path, "w", encoding="utf-8").write(code_profile.profile_md(prof))
            project_type = prof.get("project_type")
        except Exception as exc:  # noqa: BLE001 - 画像失败不阻断主扫描
            sys.stderr.write("WARN 工程画像生成失败（已跳过 project_profile）：%s\n" % exc)
            data["project_profile_error"] = str(exc)
    json_path = os.path.join(out, "code-map.json")
    md_path = os.path.join(out, "code-map.md")
    json.dump(data, open(json_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    open(md_path, "w", encoding="utf-8").write(md_report(data))
    if data.get("truncated"):
        sys.stderr.write("WARN code_scan 已到 --max-files=%d 上限，结果不完整（漏扫目录）；用 --only 裁作用域或调大 --max-files\n"
                         % args.max_files)
    if data.get("only_missing"):
        sys.stderr.write("WARN --only 中这些路径没有扫到代码：%s\n" % "、".join(data["only_missing"]))
    print(json.dumps({"code_map_json": json_path, "code_map_md": md_path,
                      "project_profile_json": profile_json,
                      "project_profile_md": profile_md_path,
                      "project_type": project_type,
                      "modules": len(data["modules"]), "counts": data["counts"],
                      "truncated": bool(data.get("truncated")),
                      "only_missing": data.get("only_missing") or [],
                      "deck_mode": data["deck_plan"]["mode"],
                      "estimated_cards": data["deck_plan"]["estimated_cards"],
                      "subdecks": [s["name"] for s in data["deck_plan"]["subdecks"]]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
