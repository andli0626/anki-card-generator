#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码工程画像：工程类型 / 子应用边界 / 路由来源 / 构建矩阵 / 开关与凭据位置 / 语法与七维候选。

只读扫描，不修改被解读工程；所有凭据只记录 {file,line,kind}，绝不保存原值。
用法：
  python3 code_profile.py --root <repo> [--only a,b] [--out <主题>/gen]
不给 --out 时只把 JSON 打到 stdout。
"""

import argparse
import json
import os
import re
import sys

SKIP_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "target", "dist", "out", "build",
    ".idea", ".vscode", ".gradle", ".mvn", "vendor", "__pycache__", ".venv",
    "venv", "env", "coverage", ".nuxt", ".next", "unpackage", "bin", "obj",
    "logs", "tmp", ".cache", "PodsVendor", "reverse-engineering-reports",
}
CODE_EXTS = {
    ".js", ".jsx", ".ts", ".tsx", ".vue", ".wxml", ".wxss", ".json", ".java",
    ".kt", ".xml", ".gradle", ".kts", ".sql", ".html", ".htm", ".py",
    ".properties", ".yml", ".yaml", ".sh",
}
LANG_BY_EXT = {
    ".js": "JavaScript", ".jsx": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".vue": "Vue", ".wxml": "WXML", ".wxss": "WXSS", ".json": "JSON", ".java": "Java",
    ".kt": "Kotlin", ".xml": "XML", ".gradle": "Gradle", ".kts": "Kotlin DSL",
    ".sql": "SQL", ".html": "HTML", ".htm": "HTML", ".py": "Python",
    ".properties": "Properties", ".yml": "YAML", ".yaml": "YAML", ".sh": "Shell",
}
MAX_READ = 384 * 1024
MAX_STORE = 1200

END_TOKENS = (
    ("微信小程序", ("微信小程序", "miniprogram", "wechat.xcx", "xcx")),
    ("微信公众号", ("公众号", "wechat.h5", "wxh5")),
    ("uni-app", ("uniapp", "uni-app", "m8")),
    ("H5", ("h5", "mobileframe", "webapp")),
    ("iOS", ("ios", "ios版本", "iphone")),
    ("Android", ("android", "安卓", "app")),
    ("PC/Web", ("pc", "web", "web-admin")),
    ("微信小程序", ("小程序",)),
)

SECRET_PATTERNS = [
    ("secret_key", re.compile(r"(?i)\b(AESKey|AES_KEY|secretKey|secret_key|appSecret|app_secret|privateKey|private_key|apiKey|api_key)\b\s*[:=]\s*['\"]?([^'\"\s,;]{4,})")),
    ("password", re.compile(r"(?i)\b(password|passwd|pwd)\b\s*[:=]\s*['\"]?([^'\"\s,;]{4,})")),
    ("token", re.compile(r"(?i)\b(accessToken|refreshToken|token)\b\s*[:=]\s*['\"]?([^'\"\s,;]{6,})")),
]
INTERNAL_IP_RE = re.compile(r"\b(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}\b")
SECRET_PLACEHOLDERS = {"true", "false", "null", "undefined", "none", "token", "password", "secret", "***", "******"}

RISK_NAMES = (
    "isAutoProxy", "isAutoFingerprint", "isUseSelfToken", "isDebugPanel", "isMock",
    "enableDebug", "debugMode", "useMock", "mock", "debug",
)
RISK_RE = re.compile(r"\b(" + "|".join(RISK_NAMES) + r")\b\s*[:=]\s*([^,;\n}]+)")


def rel(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def _match_only(rp, only):
    if not only:
        return True
    rp = rp.strip("/")
    return any(rp == o or rp.startswith(o + "/") for o in only)


def _line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def _read(path):
    try:
        if os.path.getsize(path) > MAX_READ:
            return None
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except OSError:
        return None


def _is_vendored(rp, text):
    low = rp.lower()
    if ".min." in low or low.endswith("-min.js") or "/lib/" in low or "/vendor/" in low:
        return True
    lines = text.splitlines()
    if len(lines) >= 3:
        avg = sum(len(x) for x in lines) / len(lines)
        if avg > 600 and max(len(x) for x in lines) > 1500:
            return True
    return False


def _line_evidence(rp, text, pattern, limit=3):
    out = []
    rx = re.compile(pattern)
    for m in rx.finditer(text):
        note = m.group(1) if (m.lastindex or 0) >= 1 else pattern
        out.append({"file": rp, "line": _line_of(text, m.start()), "note": note})
        if len(out) >= limit:
            break
    return out


def _is_placeholder(v):
    low = v.strip().strip("'\"").lower()
    return low in SECRET_PLACEHOLDERS or low.startswith("$") or low.startswith("{") or low.startswith("<")


def find_secrets_in_line(line):
    """返回该行命中的风险类别列表（不返回匹配值）。"""
    kinds = []
    for kind, rx in SECRET_PATTERNS:
        for m in rx.finditer(line):
            if not _is_placeholder(m.group(2)):
                kinds.append(kind)
                break
    if INTERNAL_IP_RE.search(line):
        kinds.append("internal_ip")
    return kinds


def find_secrets_in_text(text):
    """返回 [(line_no, kind)]，用于卡片/笔记泄露检查与打包脱敏，不返回原值。"""
    hits = []
    if not isinstance(text, str) or not text:
        return hits
    for i, line in enumerate(text.splitlines(), 1):
        for kind in find_secrets_in_line(line):
            hits.append((i, kind))
    return hits


def redact_line(line):
    """把凭据值替成 <redacted>、内网 IP 替成 <redacted-ip>，保持行号与其余文本不变。"""
    out = line
    for _, rx in SECRET_PATTERNS:
        def _sub(m):
            s, e = m.span(2)
            start, end = m.span(0)
            whole = m.group(0)
            a, b = s - start, e - start
            return whole[:a] + "<redacted>" + whole[b:]
        out = rx.sub(_sub, out)
    out = INTERNAL_IP_RE.sub("<redacted-ip>", out)
    return out


def _safe_value(raw):
    v = raw.strip().strip(",").strip()
    if v in ("true", "false", "null", "undefined"):
        return v
    if re.fullmatch(r"-?\d{1,4}", v):
        return v
    if (v.startswith("'") or v.startswith('"')) and len(v) <= 32 and not re.search(r"(?i)key|secret|token|pass|ip", v):
        return v
    return "<value>"


SYNTAX_GROUPS = [
    ("js", (".js", ".jsx", ".ts", ".tsx", ".vue"), [
        ("arrow-function", "箭头函数", "language", "JavaScript", r"=>"),
        ("promise", "Promise/.then/.catch", "language", "JavaScript", r"new\s+Promise|\.then\s*\(|\.catch\s*\("),
        ("async-await", "async/await", "language", "JavaScript", r"\basync\s+(?:function|\()|\bawait\s+"),
        ("destructuring", "解构赋值", "language", "JavaScript", r"const\s*\{[^}]*\}|let\s*\{[^}]*\}|=\s*\{[^}]*\}\s*="),
        ("module-import", "ES/CommonJS 模块导入导出", "language", "JavaScript", r"\bimport\s+.+\bfrom\b|\bexport\s+(?:default|function|const)\b|require\s*\("),
        ("closure-scope", "闭包/作用域", "language", "JavaScript", r"function\s*\([^)]*\)\s*\{[\s\S]{0,240}return\s+function|\b(?:const|let)\s+\w+\s*=\s*\([^)]*\)\s*=>"),
        ("optional-chaining", "可选链/空值合并", "language", "JavaScript", r"\?\.|\?\?"),
        ("try-catch", "异常捕获", "language", "JavaScript", r"\btry\s*\{|\bcatch\s*\("),
        ("settimeout", "定时器/回调", "framework", "JavaScript", r"\b(?:setTimeout|setInterval)\s*\("),
        ("event-binding", "事件绑定", "framework", "JavaScript", r"addEventListener\s*\(|\.(?:on|click)\s*\(|bindtap|@click"),
        ("local-storage", "本地存储 API", "framework", "JavaScript", r"localStorage\.|wx\.setStorage|uni\.setStorage"),
        ("wx-request", "网络请求 API", "framework", "微信小程序", r"wx\.request\s*\(|uni\.request\s*\("),
        ("wx-page", "Page/Component 注册与生命周期", "framework", "微信小程序", r"\bPage\s*\(|\bComponent\s*\(|onLoad\s*\(|onShow\s*\("),
        ("set-data", "setData 响应式更新", "framework", "微信小程序", r"\.setData\s*\("),
        ("wxml-directive", "WXML 指令", "framework", "WXML", r"\bwx:(?:for|if|else|elif|model|bindtap|catchtap)\b"),
        ("vue-directive", "Vue 模板指令", "framework", "Vue", r"\bv-(?:for|if|else|model|show)\b"),
        ("vue-lifecycle", "Vue 生命周期", "framework", "Vue", r"\b(?:created|mounted|beforeDestroy|onMounted|onUnmounted)\s*\("),
        ("vue-computed", "computed/watch", "framework", "Vue", r"\b(?:computed\s*:|watch\s*:)"),
        ("router-guard", "路由守卫", "framework", "Vue Router", r"beforeEach\s*\(|beforeEnter\s*\("),
        ("conditional-compile", "条件编译", "build", "uni-app", r"#ifdef|#ifndef|#endif"),
    ]),
    ("java", (".java", ".kt"), [
        ("annotation", "Java 注解", "language", "Java", r"@[A-Z]\w+"),
        ("spring-controller", "Spring Controller 映射", "framework", "Spring", r"@(?:RestController|Controller|RequestMapping|GetMapping|PostMapping)\b"),
        ("spring-di", "Spring 依赖注入", "framework", "Spring", r"@(?:Autowired|Resource)\b"),
        ("transactional", "@Transactional 事务", "framework", "Spring", r"@Transactional\b"),
        ("aop", "AOP/拦截器", "framework", "Spring", r"@Aspect\b|HandlerInterceptor|OncePerRequestFilter"),
        ("generic-lambda", "泛型与 Lambda", "language", "Java", r"<[A-Z]\w*>|->"),
        ("stream-api", "Stream API", "language", "Java", r"\.stream\s*\(\)|\.filter\s*\(|\.collect\s*\("),
        ("java-exception", "try/catch/throw", "language", "Java", r"\btry\s*\{|\bcatch\s*\(|\bthrow\s+new\b"),
        ("mybatis", "MyBatis 映射/实体", "framework", "MyBatis", r"@TableName\b|@Select\b|@Mapper\b"),
    ]),
    ("vue-template", (".wxml", ".html"), [
        ("html-form", "表单/表格基础", "language", "HTML", r"<(?:form|table|input|select|button)\b"),
        ("wxml-directive", "WXML 指令", "framework", "WXML", r"\bwx:(?:for|if|else|elif|model|bindtap|catchtap)\b"),
        ("template-bind", "模板插值/数据绑定", "framework", "模板", r"\{\{[^}]+\}\}"),
    ]),
    ("sql", (".sql", ".xml"), [
        ("sql-join", "SQL JOIN", "language", "SQL", r"\b(?:inner|left|right|full)?\s*join\b"),
        ("sql-ddl", "CREATE TABLE/INDEX", "language", "SQL", r"\bcreate\s+(?:table|index)\b"),
        ("sql-group", "GROUP BY/聚合", "language", "SQL", r"\bgroup\s+by\b|\b(?:count|sum|max|min|avg)\s*\("),
        ("sql-paging", "分页查询", "language", "SQL", r"\blimit\s+\d+|\brownum\b|offset\s+\d+"),
    ]),
    ("gradle", (".gradle", ".kts", ".xml"), [
        ("gradle-dependency", "Gradle 依赖配置", "build", "Gradle", r"\b(?:implementation|api|compileOnly|runtimeOnly)\s*[\(\s'\"]"),
        ("gradle-include", "settings.gradle 模块 include", "build", "Gradle", r"\binclude\s*[\(\"' ]"),
        ("android-buildtype", "buildTypes/混淆配置", "build", "Android", r"\b(?:buildTypes|minifyEnabled|signingConfigs|flavorDimensions)\b"),
        ("android-manifest", "AndroidManifest 声明", "framework", "Android", r"<manifest\b|<application\b|<activity\b|intent-filter"),
        ("android-lifecycle", "Activity 生命周期", "framework", "Android", r"\b(?:onCreate|onStart|onResume|onDestroy)\s*\("),
    ]),
]


def _scan_syntax(rp, ext, text, syntax):
    for group, exts, pats in SYNTAX_GROUPS:
        if ext not in exts:
            continue
        for concept, label, cat, lang, pattern in pats:
            rx = syntax["_rx"].setdefault((concept, pattern), re.compile(pattern, re.I if group == "sql" else 0))
            m = rx.search(text)
            if not m:
                continue
            ent = syntax["items"].setdefault(concept, {
                "concept": concept, "label": label, "category": cat, "lang": lang,
                "hits": 0, "examples": [],
            })
            ent["hits"] += len(rx.findall(text))
            if len(ent["examples"]) < 3:
                line = _line_of(text, m.start())
                item = {"file": rp, "line": line}
                if item not in ent["examples"]:
                    ent["examples"].append(item)


def scan_profile(root, only=None, exclude_abs=None, max_files=12000):
    root = os.path.abspath(os.path.expanduser(root))
    exclude_abs = {os.path.normpath(x) for x in (exclude_abs or []) if x}
    only = [x.strip().strip("/") for x in (only or []) if x and x.strip()]
    files = {
        "app_json": [], "package_json": [], "pages_json": [], "pom": [], "settings_gradle": [],
        "gradle_build": [], "manifest": [], "router_js": [], "readme": [], "html": [], "index_html": [],
    }
    markers = {}  # dir -> set(marker kinds)
    syntax = {"items": {}, "_rx": {}}
    languages = {}
    texts_for_refs = {}
    scanned = skipped_size = 0
    truncated = False
    risk_flags, secrets, endpoints, wrappers = [], [], [], []
    warnings = []
    sql_tables, entity_tables, storage_hits, logic_hints = [], [], [], []
    frontend_calls = 0
    gradle_active, gradle_commented = [], []
    manifest_apps, manifest_launchers = [], []
    pom_artifacts, inline_style_html = [], []
    route_pages = {"miniprogram_main": [], "miniprogram_sub": [], "tabbar": [],
                   "uni_pages": [], "router_js": [], "oa_readmes": []}
    top_dirs = set()

    all_rp = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = rel(dirpath, root)
        if only:
            if rel_dir == ".":
                dirnames[:] = [d for d in dirnames if _match_only(d, only)]
            elif not _match_only(rel_dir, only):
                dirnames[:] = []
                continue
        dirnames[:] = [d for d in dirnames
                       if d not in SKIP_DIRS and not d.startswith(".")
                       and os.path.normpath(os.path.join(dirpath, d)) not in exclude_abs]
        if rel_dir != ".":
            top_dirs.add(rel_dir.split("/", 1)[0])
        for fn in sorted(filenames):
            ext = os.path.splitext(fn)[1].lower()
            if ext not in CODE_EXTS and fn not in ("Dockerfile", "README", "README.md"):
                continue
            if scanned >= max_files:
                truncated = True
                break
            full = os.path.join(dirpath, fn)
            rp = rel(full, root)
            scanned += 1
            low = fn.lower()
            text = _read(full)
            if text is None:
                skipped_size += 1
                continue
            if _is_vendored(rp, text):
                continue
            all_rp.append(rp)
            if ext in LANG_BY_EXT:
                loc = sum(1 for ln in text.splitlines() if ln.strip())
                ent = languages.setdefault(ext, {"lang": LANG_BY_EXT[ext], "files": 0, "loc": 0})
                ent["files"] += 1
                ent["loc"] += loc
            # 文件角色标记
            dname = rel_dir
            if low == "app.json":
                files["app_json"].append((rp, text))
                markers.setdefault(dname, set()).add("mini_program")
            elif low == "package.json":
                files["package_json"].append((rp, text))
                markers.setdefault(dname, set()).add("package")
            elif low == "pages.json":
                files["pages_json"].append((rp, text))
                markers.setdefault(dname, set()).add("uni_app")
            elif low == "pom.xml":
                files["pom"].append((rp, text))
                markers.setdefault(dname, set()).add("java_spring")
                m = re.search(r"<artifactId>\s*([^<]+?)\s*</artifactId>", text)
                if m:
                    pom_artifacts.append({"dir": dname, "artifact": m.group(1).strip()})
            elif low in ("settings.gradle", "settings.gradle.kts"):
                files["settings_gradle"].append((rp, text))
                markers.setdefault(dname, set()).add("android")
            elif low in ("build.gradle", "build.gradle.kts"):
                files["gradle_build"].append((rp, text))
                markers.setdefault(dname, set()).add("android")
            elif low == "androidmanifest.xml":
                files["manifest"].append((rp, text))
                markers.setdefault(dname, set()).add("android")
            if low == "router.js":
                files["router_js"].append((rp, text))
                markers.setdefault(dname, set()).add("uni_app")
            if low.startswith("readme"):
                files["readme"].append((rp, text))
            if ext in (".html", ".htm"):
                files["html"].append((rp, text))
                if low in ("index.html", "index.htm"):
                    files["index_html"].append((rp, text))
                if "<style" in text.lower() and "<script" in text.lower():
                    inline_style_html.append((rp, text))
            # 凭据/开关
            for i, line in enumerate(text.splitlines(), 1):
                for kind in find_secrets_in_line(line):
                    secrets.append({"file": rp, "line": i, "kind": kind})
                for m in RISK_RE.finditer(line):
                    risk_flags.append({"file": rp, "line": i, "name": m.group(1),
                                       "value": _safe_value(m.group(2))})
            # 依赖/框架
            if low == "package.json":
                try:
                    pkg = json.loads(text)
                    deps = dict(pkg.get("dependencies") or {}, **(pkg.get("devDependencies") or {}))
                    if any("uni-app" in k or "dcloudio" in k for k in deps):
                        markers.setdefault(dname, set()).add("uni_app")
                    for d in deps:
                        if d in ("vue", "react", "vue-router", "vuex", "jquery", "layui"):
                            markers.setdefault(dname, set()).add("frontend")
                except ValueError:
                    pass
            if ext in (".java",):
                if "@SpringBootApplication" in text or "@RestController" in text or "@Controller" in text:
                    markers.setdefault(dname, set()).add("java_spring")
                for m in re.finditer(r"(?m)^\s*@(RequestMapping|GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping)\s*(?:\(|\b)", text):
                    line = _line_of(text, m.start())
                    seg = text[m.start(): m.start() + 240]
                    pm = re.search(r"@\w+Mapping\s*(?:\(\s*(?:value\s*=\s*)?)?[\"']([^\"']+)", seg)
                    endpoints.append({"file": rp, "line": line, "method": m.group(1).replace("Mapping", "").upper() or "ANY",
                                      "path": pm.group(1) if pm else ""})
                for m in re.finditer(r"@TableName\s*\(\s*[\"']([^\"']+)[\"']", text):
                    entity_tables.append({"table": m.group(1), "file": rp, "line": _line_of(text, m.start())})
                for m in re.finditer(r"@Entity\b[\s\S]{0,120}?class\s+(\w+)", text):
                    entity_tables.append({"table": m.group(1), "file": rp, "line": _line_of(text, m.start())})
                for m in re.finditer(r"class\s+(\w+)\s+extends\s+\w*(?:Activity|AppCompatActivity)\b", text):
                    logic_hints.append({"kind": "activity", "name": m.group(1), "file": rp, "line": _line_of(text, m.start())})
            if ext == ".sql":
                for m in re.finditer(r"(?i)\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?[`\"\[]?([\w.]+)", text):
                    sql_tables.append({"table": m.group(1).strip("`\"[]"), "file": rp, "line": _line_of(text, m.start())})
            if ext in (".js", ".ts", ".vue", ".jsx", ".tsx", ".wxml"):
                for m in re.finditer(r"(?:wx\.setStorageSync|wx\.setStorage|uni\.setStorageSync|localStorage\.setItem|sessionStorage\.setItem)\s*\(\s*[\"']([^\"']+)", text):
                    storage_hits.append({"key": m.group(1), "kind": "web_local", "file": rp, "line": _line_of(text, m.start())})
                for m in re.finditer(r"[\"'](user-session|token|userInfo|user_info)[\"']", text):
                    if len(storage_hits) < 120:
                        storage_hits.append({"key": m.group(1), "kind": "session_key", "file": rp, "line": _line_of(text, m.start())})
                for m in re.finditer(r"wx\.request\s*\(|uni\.request\s*\(|axios\.", text):
                    frontend_calls += 1
                if re.search(r"(?:export\s+default\s+function\s+request|function\s+request\s*\(|const\s+request\s*=\s*(?:async\s*)?\()", text):
                    line = _line_of(text, re.search(r"(?:export\s+default\s+function\s+request|function\s+request\s*\(|const\s+request\s*=\s*(?:async\s*)?\()", text).start())
                    wrappers.append({"file": rp, "line": line, "name": "request"})
                if re.search(r"@Transactional|synchronized|\.lock\(|redisTemplate", text):
                    logic_hints.append({"kind": "concurrency_or_tx", "name": "事务/锁/缓存", "file": rp, "line": 1})
                lines_with_import = [ln for ln in text.splitlines() if re.search(r"(?:require\s*\(|from\s+[\"'])", ln)]
                if lines_with_import:
                    texts_for_refs[rp] = "\n".join(lines_with_import)
                if "user-session" in text:
                    logic_hints.append({"kind": "state_key", "name": "user-session", "file": rp,
                                        "line": _line_of(text, text.find("user-session"))})
            if ext in (".json", ".properties", ".yml", ".yaml", ".xml"):
                for m in re.finditer(r"(?i)\b(debug|mock|token|password|secret|aeskey)\b\s*[:=]", text):
                    logic_hints.append({"kind": "config", "name": m.group(0), "file": rp, "line": _line_of(text, m.start())})
            _scan_syntax(rp, ext, text, syntax)
        if truncated:
            break

    # ---- 解析 JSON / 配置 ----
    def parse_json(text):
        try:
            return json.loads(text)
        except ValueError:
            pass
        # pages.json / app.json 常见 JSON5 风格：行注释 + 尾逗号
        cleaned = re.sub(r"(?m)^\s*//.*$", "", text)
        cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
        try:
            return json.loads(cleaned)
        except ValueError:
            return None

    for rp, text in files["app_json"]:
        d = parse_json(text)
        if not isinstance(d, dict) or "pages" not in d:
            continue
        pages = [p for p in (d.get("pages") or []) if isinstance(p, str)]
        route_pages["miniprogram_main"].extend(pages)
        subs = d.get("subPackages") or d.get("subpackages") or []
        for sp in subs if isinstance(subs, list) else []:
            if isinstance(sp, dict):
                rootp = sp.get("root", "")
                for p in sp.get("pages") or []:
                    route_pages["miniprogram_sub"].append("%s/%s" % (rootp.rstrip("/"), str(p).lstrip("/")))
        tb = d.get("tabBar") or {}
        if isinstance(tb, dict):
            route_pages["tabbar"].extend(tb.get("list") or [])
    for rp, text in files["pages_json"]:
        d = parse_json(text)
        if isinstance(d, dict):
            got = [p.get("path", "") for p in (d.get("pages") or []) if isinstance(p, dict)]
            route_pages["uni_pages"].extend(got)
            for sp in d.get("subPackages") or []:
                if isinstance(sp, dict):
                    for p in sp.get("pages") or []:
                        if isinstance(p, dict):
                            route_pages["uni_pages"].append("%s/%s" % (sp.get("root", ""), p.get("path", "")))
            if not got and not (d.get("subPackages") or []):
                if ("不再生成" in text and "router" in text) or "pages.router.json" in text:
                    warnings.append({"code": "pages_json_no_routes",
                                     "msg": "%s 不含 pages 路由（文件内注释说明由各模块 router.js 决定），以 router.js 合并结果为准" % rp})
        else:
            # 解析失败时退化为按键统计，仍标告警提醒人工复核
            cnt = len(re.findall(r"[\"']path[\"']\s*:", text))
            route_pages["uni_pages"].extend(["<raw:%d>" % i for i in range(cnt)])
            warnings.append({"code": "pages_json_unparsed",
                             "msg": "%s 非标准 JSON，路由页面数按 \"path\" 键统计为 %d，需人工复核" % (rp, cnt)})
    for rp, text in files["router_js"]:
        cnt = len(re.findall(r"\bpath\s*:\s*[\"']", text))
        route_pages["router_js"].append({"file": rp, "pages": cnt})
    for rp, text in files["readme"]:
        if re.search(r"页面|pages/|pageConfig|模块", text) and len(text) < 60000:
            if len(route_pages["oa_readmes"]) < 20:
                route_pages["oa_readmes"].append({"file": rp, "lines": len(text.splitlines())})

    # ---- Gradle 生效/注释/未 include ----
    for rp, text in files["settings_gradle"]:
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(r"\binclude\b", line):
                if re.match(r"\s*//", line):
                    for m in re.finditer(r"[\"']:?([\w.-]+)[\"']", line):
                        gradle_commented.append({"module": m.group(1), "file": rp, "line": i})
                else:
                    for m in re.finditer(r"[\"']:?([\w.-]+)[\"']", line):
                        gradle_active.append(m.group(1))
    gradle_dirs = set()
    for rp, text in files["gradle_build"]:
        d = rp.rsplit("/", 1)[0] if "/" in rp else "."
        if d != "." and os.path.basename(d) not in ("buildSrc",):
            gradle_dirs.add(d)
    active_set = set(gradle_active)
    gradle_not_included = sorted(d for d in gradle_dirs if d.split("/")[-1] not in active_set and d not in active_set)

    # ---- Android Manifest ----
    for rp, text in files["manifest"]:
        for m in re.finditer(r"<application\b[^>]*android:name\s*=\s*[\"']([^\"']+)", text):
            manifest_apps.append({"name": m.group(1), "file": rp, "line": _line_of(text, m.start())})
        for m in re.finditer(r"<activity\b[^>]*android:name\s*=\s*[\"']([^\"']+)", text):
            tail = text[m.start():m.start() + 500]
            if "android.intent.action.MAIN" in tail and "android.intent.category.LAUNCHER" in tail:
                manifest_launchers.append({"name": m.group(1), "file": rp, "line": _line_of(text, m.start())})

    # ---- 构建矩阵 / 子应用 ----
    build_matrix = []
    subapps = []
    for rp, text in files["package_json"]:
        d = parse_json(text)
        if not isinstance(d, dict):
            d = {}
        dname = rp.rsplit("/", 1)[0] if "/" in rp else "."
        scripts = d.get("scripts") or {}
        deps = dict(d.get("dependencies") or {}, **(d.get("devDependencies") or {}))
        fw = "uni-app" if any("uni-app" in k or "dcloudio" in k for k in deps) else (
            "Vue" if "vue" in deps else "React" if "react" in deps else "npm")
        matrix = []
        default = ""
        for k, v in scripts.items():
            if isinstance(v, str) and v.strip():
                default = default or (k if k in ("dev", "build", "serve") else "")
                matrix.append({"script": k, "command": v.strip()[:160]})
        if any("H5" in m["command"].upper() or "h5" in m["script"].lower() for m in matrix):
            pass
        build_matrix.append({"path": dname, "kind": "package.json", "framework": fw,
                             "name": d.get("name", ""), "version": d.get("version", ""),
                             "default_script": default, "scripts": matrix[:12]})
        subapps.append({"path": dname, "type": "uni_app_m8" if fw == "uni-app" else "frontend",
                        "framework": fw, "version": str(d.get("version") or ""),
                        "name": str(d.get("name") or ""),
                        "build_cmd": ("npm run " + default) if default else "",
                        "route_entry": "pages.json" if os.path.exists(os.path.join(root, dname, "pages.json")) else "",
                        "in_scope": True, "notes": []})
    for rp, text in files["pom"]:
        dname = rp.rsplit("/", 1)[0] if "/" in rp else "."
        art = re.search(r"<artifactId>\s*([^<]+?)\s*</artifactId>", text)
        ver = re.findall(r"<version>\s*([^<]+?)\s*</version>", text)
        modules = re.findall(r"<module>\s*([^<]+?)\s*</module>", text)
        has_spring = ("spring-boot" in text.lower() or "springframework" in text.lower())
        build_matrix.append({"path": dname, "kind": "pom.xml",
                             "artifact": art.group(1) if art else "", "version": ver[0] if ver else "",
                             "modules": modules[:30], "spring": has_spring})
        subapps.append({"path": dname, "type": "java_spring" if has_spring else "java",
                        "framework": "Spring" if has_spring else "Maven", "version": ver[0] if ver else "",
                        "name": art.group(1) if art else "", "build_cmd": "mvn package",
                        "route_entry": "src/main/java", "in_scope": True, "notes": []})
    for rp, text in files["app_json"]:
        dname = rp.rsplit("/", 1)[0] if "/" in rp else "."
        subapps.append({"path": dname, "type": "mini_program", "framework": "微信小程序",
                        "version": "", "name": "", "build_cmd": "",
                        "route_entry": "app.json", "in_scope": True, "notes": []})
    for rp, text in files["pages_json"]:
        dname = rp.rsplit("/", 1)[0] if "/" in rp else "."
        if not any(s["path"] == dname for s in subapps):
            subapps.append({"path": dname, "type": "uni_app_m8", "framework": "uni-app",
                            "version": "", "name": "", "build_cmd": "",
                            "route_entry": "pages.json", "in_scope": True, "notes": []})
    if files["settings_gradle"] or files["manifest"]:
        dname = "."
        if files["settings_gradle"]:
            rp = files["settings_gradle"][0][0]
            dname = rp.rsplit("/", 1)[0] if "/" in rp else "."
        elif files["manifest"]:
            rp = files["manifest"][0][0]
            dname = rp.split("/", 1)[0] if "/" in rp else "."
        subapps.append({"path": dname, "type": "android_gradle", "framework": "Android Gradle",
                        "version": "", "name": "", "build_cmd": "./gradlew assembleDebug",
                        "route_entry": "AndroidManifest.xml", "in_scope": True,
                        "notes": [{"commented_modules": [x["module"] for x in gradle_commented],
                                   "not_included_dirs": gradle_not_included}]})
    # 顶层端目录（多端矩阵 / OA 子应用）
    end_hits = {}
    for d in sorted(top_dirs):
        low = d.lower()
        if low in ("miniprogram_npm", "wxcomponents") or low.endswith("_npm"):
            continue  # 构建产物/依赖目录，不是端或子应用
        if low == "app" and not os.path.isfile(os.path.join(root, d, "AndroidManifest.xml")):
            continue  # 通用 app 目录名只在确实内含 AndroidManifest 时按端处理
        for end, keys in END_TOKENS:
            if any(k in low for k in keys):
                end_hits[d] = end
                break
    for d in sorted(top_dirs):
        if d not in end_hits:
            continue
        nested = [s for s in subapps if s["path"] != d and s["path"].startswith(d + "/")]
        if nested:
            subapps.append({"path": d, "type": "multi_end", "framework": end_hits[d],
                            "end": end_hits[d], "version": "", "name": "",
                            "build_cmd": "", "route_entry": "", "in_scope": True,
                            "notes": ["含 %d 个子工程：%s" % (len(nested), "、".join(s["path"] for s in nested[:4]))]})
        elif not any(s["path"] == d for s in subapps):
            subapps.append({"path": d, "type": "multi_end", "framework": end_hits[d],
                            "end": end_hits[d], "version": "", "name": "",
                            "build_cmd": "", "route_entry": "", "in_scope": True, "notes": []})
    # 去重 + 去掉被父级子应用包含的纯配置重复项（如 package 子应用下的 src）
    uniq, seen = [], set()
    for s in subapps:
        key = s["path"]
        if key in seen:
            continue
        seen.add(key)
        s["path"] = s["path"] or "."
        if not s.get("end") and s["path"] in end_hits:
            s["end"] = end_hits[s["path"]]
        uniq.append(s)
    paths_set = {s["path"] for s in uniq}
    filtered = []
    for s in uniq:
        p = s["path"]
        parent = p.rsplit("/", 1)[0] if "/" in p else ""
        if parent in paths_set and s.get("route_entry") in ("pages.json", "") and not s.get("build_cmd") and not s.get("version"):
            continue
        filtered.append(s)
    subapps = filtered[: MAX_STORE]
    by_base = {}
    for s in subapps:
        base = s["path"].rstrip("/").split("/")[-1]
        by_base.setdefault(base, []).append(s)
    for base, rows in by_base.items():
        if len(rows) > 1 and base not in (".",):
            for r in rows:
                r["notes"] = (r["notes"] if isinstance(r["notes"], list) else []) + ["同名多版本：%d 个子路径" % len(rows)]
            warnings.append({"code": "same_name_versions", "msg": "同名子应用 %s 存在 %d 个路径，需按版本分行" % (base, len(rows))})
    for s in subapps:
        if isinstance(s.get("notes"), list):
            s["notes"] = [json.dumps(n, ensure_ascii=False) if isinstance(n, dict) else str(n) for n in s["notes"]]

    # ---- 类型判定 ----
    types = {}

    def add_type(t, score, ev):
        if t not in types:
            types[t] = {"type": t, "score": 0, "evidence": []}
        types[t]["score"] += score
        for e in ev:
            if len(types[t]["evidence"]) < 6 and e not in types[t]["evidence"]:
                types[t]["evidence"].append(e)

    mini_main = len(route_pages["miniprogram_main"])
    mini_sub = len(route_pages["miniprogram_sub"])
    if files["app_json"] and (mini_main or files["app_json"]):
        ev = []
        for rp, text in files["app_json"]:
            ev += _line_evidence(rp, text, r'"pages"\s*:', 1)
            ev += _line_evidence(rp, text, r'"subPackages"\s*:', 1) or _line_evidence(rp, text, r'"subpackages"\s*:', 1)
        add_type("mini_program", 5 + (1 if mini_sub else 0), ev)
    uni_ext = any(".vue" in ext or ".wxml" in ext for ext in languages)
    if files["pages_json"] or any(s["framework"] == "uni-app" for s in subapps) or files["router_js"]:
        ev = []
        for rp, text in files["pages_json"]:
            ev += _line_evidence(rp, text, r'\{\s*"pages"|\"pages\"\s*:', 1)
        for r in route_pages["router_js"][:3]:
            ev.append({"file": r["file"], "line": 1, "note": "router.js"})
        add_type("uni_app_m8", 4 + (2 if files["router_js"] else 0), ev)
    if files["settings_gradle"] or files["manifest"]:
        ev = []
        for rp, text in files["settings_gradle"][:2]:
            ev.append({"file": rp, "line": _line_of(text, max(0, text.find("include"))) if "include" in text else 1,
                       "note": "settings.gradle include"})
        for rp, text in files["manifest"][:2]:
            ev.append({"file": rp, "line": 1, "note": "AndroidManifest.xml"})
        add_type("android_gradle", 5, ev)
    if any("java_spring" in v for v in markers.values()) or (files["pom"] and ".java" in languages):
        ev = []
        for rp, text in files["pom"][:2]:
            ev.append({"file": rp, "line": 1, "note": "pom.xml"})
        add_type("java_spring", 4 + (2 if any("java_spring" in v for v in markers.values()) else 0), ev)
    distinct_ends = {s.get("end") for s in subapps if s.get("end")}
    if len(distinct_ends) >= 2:
        add_type("multi_end_matrix", 4 + min(2, len(distinct_ends) - 2),
                 [{"file": s["path"], "line": 1, "note": "端目录：" + (s.get("end") or "")}
                  for s in subapps if s.get("end")][:4])
    h5_like = len(files["html"]) >= 3 or len([s for s in subapps if s["type"] in ("frontend", "uni_app_m8")]) >= 2
    oa_hint = "oa" in root.lower() or "oa" in os.path.basename(root).lower()
    if h5_like and not (files["settings_gradle"] or files["manifest"]):
        ev = [{"file": rp, "line": 1, "note": "HTML 页面"} for rp, _ in files["html"][:3]]
        add_type("traditional_h5_oa", 3 + (2 if oa_hint else 0) + (1 if len(distinct_ends) >= 2 else 0), ev)
    single_candidates = []
    for rp, text in files["html"]:
        nz = sum(1 for ln in text.splitlines() if ln.strip())
        if nz >= 700 and "<style" in text.lower() and "<script" in text.lower():
            single_candidates.append((rp, nz, text))
    if single_candidates and len(files["html"]) <= 3 and not any(
            t for t in ("mini_program", "uni_app_m8", "android_gradle", "java_spring") if t in types):
        rp, nz, text = max(single_candidates, key=lambda x: x[1])
        add_type("single_file", 6, [{"file": rp, "line": 1, "note": "单文件 HTML（%d 行）" % nz}])

    type_list = sorted(types.values(), key=lambda x: (-x["score"], x["type"]))
    # 优先级：混合 OA 目录优先 traditional_h5_oa
    if oa_hint and "traditional_h5_oa" in types and type_list:
        primary = types["traditional_h5_oa"]
    elif distinct_ends and len(distinct_ends) >= 2 and "multi_end_matrix" in types:
        primary = types["multi_end_matrix"]
    elif type_list:
        primary = type_list[0]
    else:
        primary = {"type": "unknown", "score": 0, "evidence": []}
    project_type = primary["type"]
    needs_confirm = project_type == "unknown"
    if needs_confirm:
        warnings.append({"code": "project_type_unknown", "msg": "工程类型无法自动判定，请人工确认类型与边界"})

    # ---- 接口封装引用 ----
    for w in wrappers:
        refs = 0
        ref_files = []
        for rp, text in texts_for_refs.items():
            if rp == w["file"]:
                continue
            if re.search(r"(?:from\s+[\"'][^\"']*request|require\s*\([^)]*request)", text):
                refs += 1
                if len(ref_files) < 8:
                    ref_files.append(rp)
        w["references"] = refs
        w["referencing_files"] = ref_files
    unused_wrappers = [w for w in wrappers if w["references"] == 0]

    # ---- 数据模型 ----
    tables = []
    seen_t = set()
    for x in sql_tables + entity_tables:
        key = x["table"].lower()
        if key not in seen_t:
            seen_t.add(key)
            tables.append(x)
    storage_keys = []
    seen_k = set()
    for x in storage_hits:
        if x["key"] not in seen_k and len(storage_keys) < 60:
            seen_k.add(x["key"])
            storage_keys.append(x)
    kinds = []
    if tables:
        kinds.append("relational")
    if any(x["kind"] in ("web_local", "session_key") for x in storage_hits):
        kinds.append("local")
    if re.search(r"redis", json.dumps(logic_hints, ensure_ascii=False), re.I):
        kinds.append("cache")
    if not kinds:
        kinds = ["none"]
    data_model = {
        "storage_kind": ",".join(kinds),
        "storage_kinds": kinds,
        "tables": tables[:120],
        "storage_keys": storage_keys,
        "evidence": [{"file": x["file"], "line": x["line"], "note": x["table"]} for x in tables[:10]] +
                    [{"file": x["file"], "line": x["line"], "note": "storage:" + x["key"]} for x in storage_keys[:10]],
    }

    # ---- 路由/构建/语法/候选整理 ----
    for r in route_pages["router_js"]:
        r["role"] = "route_source"
    build_scripts = [m for b in build_matrix if b["kind"] == "package.json" for m in b["scripts"]]
    uni_targets = sorted({m["script"] for m in build_scripts
                          if re.search(r"h5|mp-weixin|app|mp|wechat|alipay|h5|build", m["script"], re.I)})
    android_conf = []
    for rp, text in files["gradle_build"]:
        for pat, label in ((r"minifyEnabled\s+\w+", "minifyEnabled"),
                           (r"versionCode\s+\d+", "versionCode"),
                           (r"versionName\s+[\"'][^\"']+[\"']", "versionName"),
                           (r"signingConfigs\s*\{", "signingConfigs")):
            m = re.search(pat, text)
            if m:
                android_conf.append({"file": rp, "line": _line_of(text, m.start()), "note": label})
    build_matrix.append({
        "path": ".", "kind": "summary",
        "uni_targets": uni_targets,
        "gradle_included": gradle_active,
        "gradle_commented": gradle_commented,
        "gradle_dirs_not_included": gradle_not_included,
        "android": android_conf,
        "manifest_application": manifest_apps,
        "manifest_launchers": manifest_launchers,
        "package_scripts": build_scripts[:30],
    })

    # frameworks
    fw_set = set()
    if mini_main or any(s["type"] == "mini_program" for s in subapps):
        fw_set.add("微信小程序")
    if files["pages_json"] or files["router_js"]:
        fw_set.add("uni-app")
    if ".vue" in languages:
        fw_set.add("Vue")
    if files["settings_gradle"] or files["manifest"]:
        fw_set.add("Android Gradle")
    if any("java_spring" in v for v in markers.values()) or (files["pom"] and ".java" in languages):
        fw_set.add("Spring")
    if ".sql" in languages or sql_tables:
        fw_set.add("SQL")
    if any(low in json.dumps(build_matrix, ensure_ascii=False).lower() for low in ("jquery", "layui")):
        fw_set.add("jQuery/layui")

    syntax_list = sorted(syntax["items"].values(), key=lambda x: (-x["hits"], x["concept"]))
    syntax_list = [x for x in syntax_list if x["hits"] >= 1][:40]

    # logic hints 摘要
    logic_summary = []
    seen_l = set()
    for h in logic_hints:
        key = (h["kind"], h["name"], h["file"])
        if key in seen_l:
            continue
        seen_l.add(key)
        logic_summary.append(h)
        if len(logic_summary) >= 80:
            break

    page_sources = [{"file": rp, "note": "html"} for rp, _ in files["html"][:10]]
    if files["app_json"]:
        page_sources.append({"file": files["app_json"][0][0], "note": "主包 %d / 分包 %d" % (mini_main, mini_sub)})
    if files["pages_json"]:
        page_sources.append({"file": files["pages_json"][0][0],
                             "note": "uni-app pages.json（路由可能由 router.js 定义，%d 个路由文件）" % len(files["router_js"])})
    content_candidates = {
        "pages": len(files["html"]) + mini_main + mini_sub + (len(route_pages["uni_pages"]) or sum(r["pages"] for r in route_pages["router_js"])),
        "page_sources": page_sources,
        "figures": ["architecture", "directory-tree", "workflow/sequence", "erd" if tables else "storage-design"],
        "code": [{"file": rp, "loc": languages.get(os.path.splitext(rp)[1].lower(), {}).get("loc", 0)}
                 for rp in sorted(all_rp, key=lambda p: -len(p))[:12]],
        "syntax": syntax_list[:12],
        "data": {"tables": len(tables), "storage_keys": len(storage_keys), "kind": data_model["storage_kind"]},
        "apis": {"backend_endpoints": len(endpoints), "frontend_calls": frontend_calls, "wrappers": len(wrappers)},
        "logic": {"hints": len(logic_summary), "risk_flags": len(risk_flags)},
    }

    return {
        "root": root,
        "scanned_files": scanned,
        "skipped_size": skipped_size,
        "truncated": truncated,
        "project_type": project_type,
        "needs_confirm": needs_confirm,
        "types": type_list,
        "subapps": subapps,
        "routes": {
            "miniprogram": {"main_pages": mini_main, "sub_pages": mini_sub,
                            "total_pages": mini_main + mini_sub, "tabbar": len(route_pages["tabbar"]),
                            "has_subpackages": mini_sub > 0, "sample_pages": (route_pages["miniprogram_main"] + route_pages["miniprogram_sub"])[:20]},
            "uni_app": {"pages_json_pages": len(route_pages["uni_pages"]),
                        "router_files": route_pages["router_js"],
                        "router_pages": sum(r["pages"] for r in route_pages["router_js"])},
            "oa": {"readmes": route_pages["oa_readmes"], "subapps": len([s for s in subapps if s["type"] in ("frontend", "uni_app_m8", "multi_end")])},
            "matrix": [{"path": s["path"], "end": s.get("end") or s.get("framework"),
                        "type": s["type"], "version": s.get("version", "")}
                       for s in subapps if s.get("end") or s["type"] == "multi_end"],
        },
        "build_matrix": build_matrix,
        "gradle": {"included": gradle_active, "commented": gradle_commented,
                   "dirs_not_included": gradle_not_included},
        "risk_flags": risk_flags[:200],
        "secrets": secrets[:500],
        "languages": languages,
        "frameworks": sorted(fw_set),
        "syntax_candidates": syntax_list,
        "data_model": data_model,
        "api_inventory": {"endpoints": endpoints[:300], "frontend_calls": frontend_calls,
                          "wrappers": wrappers, "unused_wrappers": unused_wrappers},
        "logic_hints": logic_summary,
        "content_candidates": content_candidates,
        "warnings": warnings,
        "only": only,
        "evidence": primary.get("evidence", []),
    }


def profile_md(p):
    lines = [
        "# 工程画像（project_profile）", "",
        "- 工程根：`%s`" % p.get("root", ""),
        "- 工程类型：`%s`%s" % (p.get("project_type"), "（待确认）" if p.get("needs_confirm") else ""),
        "- 扫描文件：%d（truncated=%s）" % (p.get("scanned_files", 0), p.get("truncated")),
        "- 框架/语言：%s" % "、".join(p.get("frameworks") or []) or "—",
        "### 类型依据", "",
    ]
    for t in p.get("types") or []:
        ev = "；".join("%s:%s" % (e.get("file"), e.get("line")) for e in (t.get("evidence") or [])[:5])
        lines.append("- `%s`（score %s）：%s" % (t.get("type"), t.get("score"), ev or "—"))
    lines += ["", "### 子应用边界", ""]
    subs = p.get("subapps") or []
    if subs:
        lines += ["| 路径 | 类型/端 | 框架 | 版本 | 构建 | 路由入口 | 备注 |", "|---|---|---|---|---|---|---|"]
        for s in subs[:40]:
            lines.append("| `%s` | %s | %s | %s | %s | %s | %s |" % (
                s.get("path", ""), s.get("type", ""), s.get("framework", ""), s.get("version", ""),
                s.get("build_cmd", ""), s.get("route_entry", ""), "；".join(s.get("notes") or [])))
    else:
        lines.append("- 未识别到独立子应用（根目录即工程）")
    r = p.get("routes") or {}
    mini = r.get("miniprogram") or {}
    uni = r.get("uni_app") or {}
    lines += [
        "", "### 路由来源", "",
        "- 小程序：主包 %d 页 / 分包 %d 页（共 %d，tabBar %d）" % (
            mini.get("main_pages", 0), mini.get("sub_pages", 0), mini.get("total_pages", 0), mini.get("tabbar", 0)),
        "- uni-app：pages.json %d 页；router.js %d 个（估算 %d 页）" % (
            uni.get("pages_json_pages", 0), len(uni.get("router_files") or []), uni.get("router_pages", 0)),
        "- 多端矩阵行：%d" % len(r.get("matrix") or []),
        "", "### 构建矩阵", "",
    ]
    for b in p.get("build_matrix") or []:
        if b.get("kind") == "summary":
            lines.append("- 汇总：UNI 目标 %s；Gradle include %s；注释 include %s；未 include 目录 %s" % (
                "、".join(b.get("uni_targets") or []) or "—",
                "、".join(b.get("gradle_included") or []) or "—",
                "、".join(x.get("module", "") for x in (b.get("gradle_commented") or [])) or "—",
                "、".join(b.get("gradle_dirs_not_included") or []) or "—"))
        elif b.get("kind") == "package.json":
            lines.append("- `%s`（%s %s）：scripts %d 个，默认 `%s`" % (
                b.get("path"), b.get("framework"), b.get("version") or "", len(b.get("scripts") or []), b.get("default_script") or "—"))
        elif b.get("kind") == "pom.xml":
            lines.append("- `%s`（%s %s）" % (b.get("path"), b.get("artifact") or "pom", b.get("version") or ""))
    lines += ["", "### 风险开关与凭据位置（已脱敏）", ""]
    for f in (p.get("risk_flags") or [])[:30]:
        lines.append("- `%s:%s` `%s` = `%s`" % (f["file"], f["line"], f["name"], f["value"]))
    if not p.get("risk_flags"):
        lines.append("- 未扫描到调试/开关项")
    sec = p.get("secrets") or []
    if sec:
        lines.append("\n凭据/内网地址只记录位置与类别（不输出值）：")
        for s in sec[:40]:
            lines.append("- `%s:%s`（%s）" % (s["file"], s["line"], s["kind"]))
    else:
        lines.append("- 未扫描到凭据/内网地址位置")
    dm = p.get("data_model") or {}
    api = p.get("api_inventory") or {}
    lines += [
        "", "### 七维候选线索", "",
        "- 数据模型：%s；表/实体 %d；存储键 %d" % (dm.get("storage_kind"), len(dm.get("tables") or []), len(dm.get("storage_keys") or [])),
        "- 接口：后端注解 %d；前端调用 %d；请求封装 %d（未被引用 %d）" % (
            len(api.get("endpoints") or []), api.get("frontend_calls", 0),
            len(api.get("wrappers") or []), len(api.get("unused_wrappers") or [])),
        "- 语法候选：%s" % "、".join("%s×%d" % (x["label"], x["hits"]) for x in (p.get("syntax_candidates") or [])[:15]),
    ]
    if p.get("warnings"):
        lines += ["", "### 告警", ""] + ["- `%s`：%s" % (w["code"], w["msg"]) for w in p["warnings"]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default=None, help="输出目录（写 project_profile.json/.md）；省略只输出 JSON")
    ap.add_argument("--max-files", dest="max_files", type=int, default=12000)
    args = ap.parse_args(argv)
    root = os.path.abspath(os.path.expanduser(args.root))
    if not os.path.isdir(root):
        raise SystemExit("工程目录不存在：%s" % root)
    only = [x.strip() for x in args.only.split(",") if x.strip()]
    p = scan_profile(root, only=only, max_files=args.max_files)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        jp = os.path.join(args.out, "project_profile.json")
        mp = os.path.join(args.out, "project_profile.md")
        json.dump(p, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        open(mp, "w", encoding="utf-8").write(profile_md(p))
        print(json.dumps({"project_profile_json": jp, "project_profile_md": mp,
                          "project_type": p["project_type"], "needs_confirm": p["needs_confirm"],
                          "subapps": len(p["subapps"]), "syntax_candidates": len(p["syntax_candidates"]),
                          "secrets": len(p["secrets"])}, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(p, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    main()