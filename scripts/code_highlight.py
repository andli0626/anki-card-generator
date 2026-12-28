#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线轻量语法高亮（标准库实现，零第三方依赖、零网络）。

用途：
  1. card_format.render_code_block() 渲染 `type: code` 的真实源码片段；
  2. card_render.prepare() 对字段里的 `<pre class="code">...</pre>` 做后处理高亮；
  3. code_shots.py 渲染代码截图 HTML，与卡面共用同一套 token 类名与配色变量。

设计取舍：
  - 保守分词：只认注释、字符串、数字、关键字、类型、注解、函数调用，不认识的语言退化为纯转义；
  - 所有文本先 html.escape 再包 span，保证 `<` `&` 安全；
  - 支持常见块注释跨行状态（C 系 /* */、HTML <!-- -->）与 Python 三引号；
  - 行号/省略行等结构由调用方负责，本模块只处理单行文本 → HTML。
"""

import html
import re

LANG_ALIASES = {
    "js": "js", "javascript": "js", "jsx": "js", "ts": "js", "typescript": "js",
    "tsx": "js", "node": "js", "vue": "vue", "mjs": "js", "cjs": "js",
    "py": "python", "python": "python", "python3": "python",
    "java": "java", "kotlin": "kotlin", "kt": "kotlin", "groovy": "java",
    "go": "go", "golang": "go",
    "rs": "rust", "rust": "rust", "c": "c", "h": "c", "cpp": "c", "c++": "c",
    "cc": "c", "hpp": "c", "cs": "c", "csharp": "c", "swift": "c",
    "sql": "sql", "mysql": "sql", "postgresql": "sql", "pgsql": "sql",
    "sh": "bash", "bash": "bash", "shell": "bash", "zsh": "bash",
    "json": "json", "jsonc": "json", "yaml": "yaml", "yml": "yaml",
    "xml": "html", "html": "html", "htm": "html", "vue-html": "html",
    "css": "css", "scss": "css", "less": "css",
    "properties": "yaml", "ini": "yaml", "toml": "yaml",
    "md": "plain", "markdown": "plain", "text": "plain", "txt": "plain", "plaintext": "plain",
}

KEYWORDS = {
    "python": {
        "def", "class", "return", "if", "elif", "else", "for", "while", "in",
        "not", "and", "or", "is", "import", "from", "as", "with", "try", "except",
        "finally", "raise", "yield", "lambda", "pass", "break", "continue",
        "global", "nonlocal", "assert", "async", "await", "del",
        "None", "True", "False",
    },
    "js": {
        "function", "const", "let", "var", "return", "if", "else", "for", "while",
        "do", "switch", "case", "default", "break", "continue", "new", "class",
        "extends", "import", "export", "from", "as", "async", "await", "try",
        "catch", "finally", "throw", "typeof", "instanceof", "in", "of", "this",
        "super", "null", "undefined", "true", "false", "void", "delete", "yield",
        "static", "get", "set", "interface", "type", "enum", "public", "private",
        "protected", "readonly", "declare", "namespace", "keyof", "infer",
    },
    "java": {
        "public", "private", "protected", "class", "interface", "enum", "extends",
        "implements", "static", "final", "abstract", "synchronized", "volatile",
        "transient", "native", "void", "new", "return", "if", "else", "for",
        "while", "switch", "case", "default", "break", "continue", "try", "catch",
        "finally", "throw", "throws", "import", "package", "this", "super", "null",
        "true", "false", "instanceof", "var", "val", "fun", "when", "object",
        "data", "sealed", "override", "open", "lateinit", "companion",
    },
    "kotlin": {
        "fun", "val", "var", "if", "else", "when", "for", "while", "do", "return",
        "class", "object", "interface", "data", "sealed", "enum", "override",
        "open", "private", "public", "protected", "internal", "import", "package",
        "try", "catch", "finally", "throw", "in", "is", "as", "null", "true",
        "false", "this", "super", "companion", "lateinit", "by",
    },
    "go": {
        "package", "import", "func", "var", "const", "type", "struct", "interface",
        "map", "chan", "go", "defer", "return", "if", "else", "for", "range",
        "switch", "case", "default", "break", "continue", "select", "nil", "true",
        "false", "fallthrough", "goto",
    },
    "rust": {
        "fn", "let", "mut", "pub", "use", "mod", "crate", "struct", "enum", "impl",
        "trait", "for", "in", "if", "else", "match", "return", "loop", "while",
        "break", "continue", "as", "where", "self", "Self", "true", "false",
        "async", "await", "move", "ref", "unsafe", "const", "static", "type",
    },
    "c": {
        "void", "int", "long", "short", "char", "float", "double", "unsigned",
        "signed", "struct", "union", "enum", "typedef", "static", "const", "if",
        "else", "for", "while", "do", "switch", "case", "default", "break",
        "continue", "return", "sizeof", "NULL", "nullptr", "true", "false",
        "class", "public", "private", "protected", "namespace", "using",
        "template", "typename", "new", "delete", "this", "virtual", "override",
    },
    "sql": {
        "select", "from", "where", "join", "left", "right", "inner", "outer", "on",
        "group", "by", "order", "limit", "offset", "insert", "into", "update",
        "delete", "set", "values", "create", "table", "alter", "drop", "index",
        "and", "or", "not", "null", "is", "in", "like", "between", "as",
        "distinct", "union", "all", "having", "case", "when", "then", "else",
        "end", "primary", "key", "foreign", "references", "default", "varchar",
        "int", "bigint", "decimal", "timestamp", "count", "sum", "avg", "max",
        "min", "asc", "desc",
    },
    "bash": {
        "if", "then", "else", "elif", "fi", "for", "do", "done", "while", "case",
        "esac", "function", "return", "export", "local", "echo", "cd", "exit",
        "set", "source", "in", "read", "shift", "test",
    },
    "json": {"true", "false", "null"},
    "yaml": {"true", "false", "null", "yes", "no", "on", "off"},
    "css": {"important", "media", "import", "supports", "keyframes", "from", "to"},
}

TYPE_WORDS = {
    "java": {"String", "Integer", "Long", "Double", "Float", "Boolean", "List",
             "Map", "Set", "Object", "Void", "Exception", "RuntimeException",
             "HashMap", "ArrayList", "Optional", "Stream"},
    "kotlin": {"String", "Int", "Long", "Double", "Float", "Boolean", "List",
               "Map", "Set", "Any", "Unit", "Nothing", "Array"},
    "js": {"String", "Number", "Boolean", "Object", "Array", "Promise", "Map",
           "Set", "Date", "RegExp", "Error", "Symbol", "BigInt"},
    "python": {"str", "int", "float", "bool", "list", "dict", "set", "tuple",
               "bytes", "object", "Exception", "ValueError", "KeyError"},
    "go": {"string", "int", "int64", "int32", "uint", "byte", "rune", "bool",
           "error", "float64", "float32", "any"},
    "rust": {"String", "Vec", "Option", "Result", "Box", "Arc", "Rc", "u8",
             "u16", "u32", "u64", "usize", "i32", "i64", "f32", "f64", "bool"},
    "c": {"size_t", "uint8_t", "uint32_t", "int32_t", "int64_t", "std", "string",
          "vector", "auto"},
    "sql": {"count", "sum", "avg", "max", "min", "coalesce", "now"},
}

_IDENT_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_NUM_RE = re.compile(r"(?:0[xX][0-9a-fA-F]+|0[bB][01]+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)")
_HTML_TAG_RE = re.compile(r"</?[A-Za-z][\w:-]*")


def norm_lang(lang):
    s = str(lang or "").strip().lower().lstrip(".")
    if not s:
        return ""
    return LANG_ALIASES.get(s, s if s in KEYWORDS or s in ("vue", "html", "plain") else "")


def _profile(lang):
    """返回 (line_comments, block_pairs, keywords, types, flags)。"""
    line_comments, blocks, flags = [], [], set()
    kw = set()
    ty = set()
    if lang in ("js", "java", "kotlin", "go", "rust", "c", "css"):
        line_comments = ["//"] if lang != "css" else []
        blocks = [("/*", "*/")]
    elif lang == "python":
        line_comments = ["#"]
    elif lang == "sql":
        line_comments = ["--"]
        blocks = [("/*", "*/")]
        flags.add("ci")          # SQL 关键字大小写不敏感
    elif lang == "bash":
        line_comments = ["#"]
    elif lang in ("json", "yaml"):
        line_comments = ["#"] if lang == "yaml" else []
        flags.add("colon_key")
    elif lang == "css":
        line_comments = []
        blocks = [("/*", "*/")]
        flags.add("colon_key")
    elif lang == "html":
        blocks = [("<!--", "-->")]
    elif lang == "vue":
        blocks = [("<!--", "-->")]
        line_comments = ["//"]
        flags.add("html")
    kw = set(KEYWORDS.get(lang, ()))
    ty = set(TYPE_WORDS.get(lang, ()))
    if lang == "java":
        kw |= KEYWORDS["java"]
    elif lang == "kotlin":
        kw |= KEYWORDS["kotlin"]
    return line_comments, blocks, kw, ty, flags


def display_width(text):
    """视觉列宽：CJK/全角按 2 列，其余按 1 列。"""
    import unicodedata
    n = 0
    for ch in str(text or ""):
        if ch == "\t":
            n += 2
            continue
        n += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return n


def _esc(s):
    return html.escape(str(s), quote=False)


def _tokenize_line(line, lang, profile, state):
    line_comments, blocks, kw, ty, flags = profile
    ci = "ci" in flags
    html_mode = "html" in flags or lang == "html"
    colon_key = "colon_key" in flags
    out = []
    i, n = 0, len(line)
    state = dict(state or {})

    def emit(cls, text):
        if text:
            out.append('<span class="%s">%s</span>' % (cls, _esc(text)) if cls else _esc(text))

    # HTML/Vue：标签、属性、字符串、注释逐行处理（支持跨行注释状态）
    if html_mode:
        while i < n:
            blk = state.get("block")
            if blk:
                j = line.find(blk, i)
                if j < 0:
                    emit("tok-com", line[i:])
                    return "".join(out), state
                emit("tok-com", line[i:j + len(blk)])
                i = j + len(blk)
                state["block"] = None
                continue
            if line.startswith("<!--", i):
                state["block"] = "-->"
                j = line.find("-->", i + 4)
                if j < 0:
                    emit("tok-com", line[i:])
                    return "".join(out), state
                emit("tok-com", line[i:j + 3])
                i = j + 3
                state["block"] = None
                continue
            ch = line[i]
            if ch == "<":
                m = _HTML_TAG_RE.match(line, i)
                if m:
                    emit("tok-kw", m.group(0))
                    i = m.end()
                    # 标签内属性：name 或 name="val"
                    while i < n and line[i] not in "<>":
                        if line[i] in " \t":
                            j = i
                            while j < n and line[j] in " \t":
                                j += 1
                            emit("", line[i:j])
                            i = j
                            continue
                        am = re.match(r"[A-Za-z_:][\w:.-]*", line[i:])
                        if am:
                            emit("tok-fn", am.group(0))
                            i += am.end()
                            continue
                        if line[i] in "\"'":
                            q = line[i]
                            j = line.find(q, i + 1)
                            j = n if j < 0 else j + 1
                            emit("tok-str", line[i:j])
                            i = j
                            continue
                        emit("", line[i])
                        i += 1
                    continue
                emit("", ch)
                i += 1
                continue
            emit("", ch)
            i += 1
        return "".join(out), state

    pending_plain = []

    def flush_plain():
        if pending_plain:
            emit("", "".join(pending_plain))
            pending_plain.clear()

    while i < n:
        blk = state.get("block")
        tri = state.get("triple")
        if tri:
            j = line.find(tri, i)
            flush_plain()
            if j < 0:
                emit("tok-str", line[i:])
                return "".join(out), state
            emit("tok-str", line[i:j + 3])
            i = j + 3
            state["triple"] = None
            continue
        if blk:
            j = line.find(blk, i)
            flush_plain()
            if j < 0:
                emit("tok-com", line[i:])
                return "".join(out), state
            emit("tok-com", line[i:j + len(blk)])
            i = j + len(blk)
            state["block"] = None
            continue

        ch = line[i]
        # 块注释 / 行注释
        matched_block = None
        for start, end in blocks:
            if line.startswith(start, i):
                matched_block = (start, end)
                break
        if matched_block:
            start, end = matched_block
            flush_plain()
            j = line.find(end, i + len(start))
            if j < 0:
                emit("tok-com", line[i:])
                state["block"] = end
                return "".join(out), state
            emit("tok-com", line[i:j + len(end)])
            i = j + len(end)
            continue
        hit_line = None
        for p in line_comments:
            if line.startswith(p, i):
                hit_line = p
                break
        if hit_line == "#" and i > 0 and line[i - 1] not in " \t({[,;=":
            # `#` 只在行首或空白/符号后才当注释，避免 `a#b`、颜色值误伤
            hit_line = None
        if hit_line:
            flush_plain()
            emit("tok-com", line[i:])
            break
        # Python 三引号
        if lang == "python" and (line.startswith('"""', i) or line.startswith("'''", i)):
            q = line[i:i + 3]
            flush_plain()
            j = line.find(q, i + 3)
            if j < 0:
                emit("tok-str", line[i:])
                state["triple"] = q
                return "".join(out), state
            emit("tok-str", line[i:j + 3])
            i = j + 3
            continue
        # 字符串
        if ch in ("'", '"', "`"):
            if lang == "bash" and ch == "'":
                pass
            flush_plain()
            q = ch
            j = i + 1
            while j < n:
                if line[j] == "\\":
                    j += 2
                    continue
                if line[j] == q:
                    break
                j += 1
            end = min(j + 1, n)
            # key: "value" 形式（JSON/CSS 等）把键名标成 tok-fn
            cls = "tok-str"
            if colon_key:
                rest = line[end:].lstrip()
                if rest.startswith(":"):
                    cls = "tok-fn"
            emit(cls, line[i:end])
            i = end
            continue
        # 注解 @xxx
        if ch == "@" and lang in ("java", "kotlin", "python"):
            m = _IDENT_RE.match(line, i + 1)
            if m:
                flush_plain()
                emit("tok-ann", line[i:m.end()])
                i = m.end()
                continue
        # 数字
        if ch.isdigit():
            m = _NUM_RE.match(line, i)
            if m and (i == 0 or not (line[i - 1].isalnum() or line[i - 1] == "_")):
                flush_plain()
                emit("tok-num", m.group(0))
                i = m.end()
                continue
        # 标识符
        m = _IDENT_RE.match(line, i)
        if m:
            word = m.group(0)
            low = word.lower()
            cmp = low if ci else word
            cls = None
            if (cmp in kw) or (ci and low in kw):
                cls = "tok-kw"
            elif word in ty:
                cls = "tok-type"
            else:
                # 函数调用：后面紧跟 `(`
                rest = line[m.end():].lstrip()
                if rest.startswith("(") and not rest.startswith("( "):
                    cls = "tok-fn"
                elif colon_key and lang == "css":
                    rest2 = line[m.end():].lstrip()
                    if rest2.startswith(":") and line[:i].strip() == "":
                        cls = "tok-fn"
                elif lang == "yaml" and line[:i].strip() == "" and line[m.end():].lstrip().startswith(":"):
                    cls = "tok-fn"
            if cls:
                flush_plain()
                emit(cls, word)
            else:
                pending_plain.append(word)
            i = m.end()
            continue
        pending_plain.append(ch)
        i += 1
    flush_plain()
    return "".join(out), state


_GENERIC_PROFILE = (["//", "#"], [("/*", "*/")], set(), set(), {"generic"})


def highlight_lines(lines, lang=""):
    """逐行返回带 `<span class="tok-*">` 的 HTML 字符串列表（行数与入参一致）。

    未给语言或语言不认识时按通用规则高亮注释/字符串/数字（不猜关键字）。
    """
    lg = norm_lang(lang)
    if lg == "plain":
        return [_esc(ln) for ln in lines]
    profile = _profile(lg) if lg else _GENERIC_PROFILE
    state = {}
    out = []
    for ln in lines:
        segs, state = _tokenize_line(ln, lg or "generic", profile, state)
        out.append(segs)
    return out


def highlight_line(line, lang="", state=None):
    """高亮一行并返回 (html, state)，供需要自行管理状态的调用方使用。"""
    lg = norm_lang(lang)
    if lg == "plain":
        return _esc(line), dict(state or {})
    profile = _profile(lg) if lg else _GENERIC_PROFILE
    return _tokenize_line(line, lg or "generic", profile, state)


_PRE_CODE_RE = re.compile(
    r'(?is)<pre\s+([^>]*\bclass=["\'][^"\']*\bcode\b[^"\']*["\'][^>]*)>(.*?)</pre>')
_LANG_ATTR_RE = re.compile(r'(?i)\b(?:data-lang|lang)=["\']([^"\']+)["\']')


def highlight_pre_blocks(html_text, default_lang=""):
    """把一段字段 HTML 中所有 `<pre class="code">…</pre>` 的内容做离线高亮。

    - 幂等：已有 `data-hl="1"` 或内部已是逐行 `.cl` 结构的跳过；重复调用不会二次包裹；
    - 只认 class 含 `code` 的 `<pre>`，裸 `<pre>`/`<pre class="out">` 不动；
    - 返回 (新 HTML, 命中并高亮的块数)。
    """
    text = str(html_text or "")
    if not text or "<pre" not in text.lower():
        return text, 0
    count = 0

    def repl(m):
        nonlocal count
        attrs, inner = m.group(1), m.group(2)
        if "data-hl=" in attrs or 'class="cl"' in inner or "class='cl'" in inner:
            return m.group(0)
        if not inner.strip():
            return m.group(0)
        lang = default_lang
        lm = _LANG_ATTR_RE.search(attrs)
        if lm:
            lang = lm.group(1)
        body = inner.strip()
        wrapped = False
        cm = re.match(r'(?is)^<code[^>]*>(.*)</code>$', body)
        if cm:
            body = cm.group(1)
            wrapped = True
        body = re.sub(r"(?i)<br\s*/?>", "\n", body)
        plain = html.unescape(body)
        lines = plain.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        hl = "\n".join(highlight_lines(lines, lang))
        inner_new = ("<code>%s</code>" % hl) if wrapped else hl
        count += 1
        return "<pre %s data-hl=\"1\">%s</pre>" % (attrs, inner_new)

    return _PRE_CODE_RE.sub(repl, text), count


if __name__ == "__main__":
    import sys
    src = sys.stdin.read()
    lg = sys.argv[1] if len(sys.argv) > 1 else ""
    print("\n".join(highlight_lines(src.split("\n"), lg)))