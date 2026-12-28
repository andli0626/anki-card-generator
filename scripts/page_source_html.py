#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""page_replica 的 source_html 块：直接拿现有前端源码做静态网页模拟。

支持四类页面源码（纯 Python 文本/结构转换，不执行任何脚本、不装依赖）：
  - .vue   抽 <template> + <style>，展开 v-if/v-else-if/v-else/v-show/v-for/{{ }}；
  - .wxml  配同名 .wxss（或 css_from），展开 wx:if/wx:elif/wx:else/wx:for/{{ }}；
  - .html/.htm  取 <body> 片段 + 内联 <style>/本地 <link>，剥离 <script>；
  - .jsx/.tsx   取 return/箭头返回的 JSX，支持 {expr}、{cond && <JSX/>}、{cond ? <A/> : <B/>}、
                {arr.map(item => <JSX/>)} 基础写法。

红线与 page_replica 一致：剥离 <script>、事件处理器、外链资源；CSS 内联并阻断外链；
渲染文案逐段登记给 ctx.T 做源码证据校验（静态模板段必须能在源码行区间找到，
插值出的示例值必须写进 plan 的 sample_texts）；无法静态化的写法显式报错，提示改用声明式 blocks。
"""
import ast
import base64
import html as _html
import json
import os
import re
from html.parser import HTMLParser
from pathlib import Path

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
             "param", "source", "track", "wbr", "image"}
UNWRAP_TAGS = {"template", "block", "fragment", "transition", "transition-group", "keep-alive", "teleport"}
WXML_TAG_MAP = {"view": "div", "text": "span", "navigator": "div", "scroll-view": "div",
                "swiper": "div", "swiper-item": "div", "image": "img", "block": "template",
                "icon": "span", "label": "span", "rich-text": "div", "picker": "div"}
VISIBLE_ATTRS = {"placeholder", "title", "value", "aria-label"}
UNITLESS_STYLE_PROPS = {"opacity", "z-index", "flex", "flex-grow", "flex-shrink", "font-weight",
                        "line-height", "order", "zoom"}


class SourceHtmlError(Exception):
    pass


def _fail(msg):
    raise SourceHtmlError(msg)


def _esc(s):
    return _html.escape("" if s is None else str(s), quote=True)


def _val_str(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return "、".join(_val_str(x) for x in v)
    if isinstance(v, dict):
        return "，".join("%s %s" % (k, _val_str(x)) for k, x in v.items())
    return str(v)


# --------------------------------------------------------------------------- 表达式静态求值（只读 data，禁函数调用）
def _to_py(expr):
    s = str(expr).strip()
    s = re.sub(r"\btrue\b", "True", s)
    s = re.sub(r"\bfalse\b", "False", s)
    s = re.sub(r"\b(?:null|undefined)\b", "None", s)
    s = s.replace("&&", " and ").replace("||", " or ")
    s = re.sub(r"!(?!=)", " not ", s)
    s = s.replace("===", "==").replace("!==", "!=")
    return s.strip()


def _js_num(v):
    """JS 数值化：bool→0/1，数字原样，字符串能转数字就转，其它返回 None。"""
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        t = v.strip()
        if not t:
            return 0
        try:
            return float(t) if ("." in t or "e" in t.lower()) else int(t)
        except ValueError:
            return None
    return None


def _js_eq(a, b):
    """WXML 表达式 `==` 是 JS 宽松相等：0 == '0'、1 == '1'、true == 1 都为真。"""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) and isinstance(b, bool):
        return a == b
    if isinstance(a, bool):
        a = 1 if a else 0
    if isinstance(b, bool):
        b = 1 if b else 0
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, str):
        n = _js_num(b)
        return n is not None and a == n
    if isinstance(a, str) and isinstance(b, (int, float)):
        n = _js_num(a)
        return n is not None and n == b
    if isinstance(a, (list, tuple)) and not isinstance(b, (list, tuple, dict)):
        return _js_eq(_val_str(a), b)
    if isinstance(b, (list, tuple)) and not isinstance(a, (list, tuple, dict)):
        return _js_eq(a, _val_str(b))
    return a == b


_CMP_OPS = {
    ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b,
    ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b,
    ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
    ast.Is: lambda a, b: a is b, ast.IsNot: lambda a, b: a is not b,
}


def _eval_node(node, scope, raw):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in scope:
            return scope[node.id]
        _fail("模板表达式变量未在 data 里提供：%s（表达式 %r）" % (node.id, raw))
    if isinstance(node, ast.Attribute):
        base = _eval_node(node.value, scope, raw)
        if node.attr == "length" and isinstance(base, (list, tuple, str, dict)):
            return len(base)
        if isinstance(base, dict) and node.attr in base:
            return base[node.attr]
        if isinstance(base, (list, tuple)) and str(node.attr).isdigit():
            return base[int(node.attr)]
        # WXML 语义：对未赋值/缺字段的对象取属性渲染为空，不报错
        if base is None or isinstance(base, dict):
            return ""
        _fail("模板表达式不支持属性 .%s（表达式 %r；改用 data 预计算）" % (node.attr, raw))
    if isinstance(node, ast.Subscript):
        base = _eval_node(node.value, scope, raw)
        key = _eval_node(node.slice, scope, raw)
        try:
            return base[key]
        except Exception:  # noqa: BLE001
            if base is None or isinstance(base, dict):
                return ""
            _fail("模板表达式取值失败：%r（表达式 %r）" % (key, raw))
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            v = True
            for x in node.values:
                v = _eval_node(x, scope, raw)
                if not v:
                    return v
            return v
        v = False
        for x in node.values:
            v = _eval_node(x, scope, raw)
            if v:
                return v
        return v
    if isinstance(node, ast.UnaryOp):
        v = _eval_node(node.operand, scope, raw)
        if isinstance(node.op, ast.Not):
            return not v
        if isinstance(node.op, ast.USub):
            return -v
        if isinstance(node.op, ast.UAdd):
            return +v
        if isinstance(node.op, ast.Invert):
            return ~v
    if isinstance(node, ast.IfExp):
        return _eval_node(node.body if _eval_node(node.test, scope, raw) else node.orelse, scope, raw)
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, scope, raw)
        right = _eval_node(node.right, scope, raw)
        if isinstance(node.op, ast.Add):
            if isinstance(left, str) or isinstance(right, str):
                return _val_str(left) + _val_str(right)
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Mod):
            return left % right
        _fail("模板表达式运算符不支持：%r（改用 data 预计算）" % raw)
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, scope, raw)
        for op, comp in zip(node.ops, node.comparators):
            right = _eval_node(comp, scope, raw)
            if isinstance(op, ast.Eq):
                ok = _js_eq(left, right)
            elif isinstance(op, ast.NotEq):
                ok = not _js_eq(left, right)
            else:
                fn = _CMP_OPS.get(type(op))
                if not fn:
                    _fail("模板表达式比较运算不支持：%r" % raw)
                a, b = left, right
                if type(a) is not type(b):
                    na, nb = _js_num(a), _js_num(b)
                    if na is not None and nb is not None:
                        a, b = na, nb
                try:
                    ok = fn(a, b)
                except TypeError:
                    ok = fn(left, right)
            if not ok:
                return False
            left = right
        return True
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval_node(e, scope, raw) for e in node.elts]
    if isinstance(node, ast.Dict):
        # JS 对象字面量 {active: row.active}：裸标识符键按字符串处理（不查 data）
        out = {}
        for k, v in zip(node.keys, node.values):
            key = k.id if isinstance(k, ast.Name) else _eval_node(k, scope, raw)
            out[key] = _eval_node(v, scope, raw)
        return out
    _fail("模板表达式不支持这种写法：%r（改用 data 预计算或 blocks 声明式补全）" % raw)


def _split_ternary(code):
    """找顶层 JS 三元 `cond ? a : b`，返回 (cond, a, b) 或 None（支持嵌套）。"""
    depth, i, n = 0, 0, len(code)
    q = -1
    while i < n:
        c = code[i]
        if c in "'\"`":
            quote = c
            i += 1
            while i < n:
                if code[i] == "\\":
                    i += 2
                    continue
                if code[i] == quote:
                    break
                i += 1
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and c == "?" and code[i:i + 2] not in ("?.", "??") \
                and (i == 0 or code[i - 1] != "?"):
            q = i
            break
        i += 1
    if q < 0:
        return None
    nested, depth, i = 0, 0, q + 1
    while i < n:
        c = code[i]
        if c in "'\"`":
            quote = c
            i += 1
            while i < n:
                if code[i] == "\\":
                    i += 2
                    continue
                if code[i] == quote:
                    break
                i += 1
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and c == "?" and code[i:i + 2] not in ("?.", "??"):
            nested += 1
        elif depth == 0 and c == ":":
            if nested == 0:
                return code[:q].strip(), code[q + 1:i].strip(), code[i + 1:].strip()
            nested -= 1
        i += 1
    return None


def eval_expr(expr, scope, where=""):
    raw = " ".join(str(expr if expr is not None else "").strip().split())
    if not raw:
        _fail("空模板表达式（%s）" % where)
    tern = _split_ternary(raw)
    if tern:
        cond, yes, no = tern
        return eval_expr(yes, scope, where) if eval_expr(cond, scope, where) else eval_expr(no, scope, where)
    try:
        tree = ast.parse(_to_py(raw), mode="eval")
    except SyntaxError:
        _fail("模板表达式不是受支持的静态写法：%r（%s；改用 data 预计算或 blocks）" % (raw, where))
    return _eval_node(tree.body, scope, raw)


# --------------------------------------------------------------------------- 极简 DOM
class El:
    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag, attrs=None, children=None):
        self.tag = tag
        self.attrs = list(attrs or [])
        self.children = list(children or [])


class ExprNode:
    __slots__ = ("code",)

    def __init__(self, code):
        self.code = code


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = El("#root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        el = El(tag.lower(), [(str(k).lower(), "" if v is None else v) for k, v in attrs])
        self.stack[-1].children.append(el)
        if tag.lower() not in VOID_TAGS:
            self.stack.append(el)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(
            El(tag.lower(), [(str(k).lower(), "" if v is None else v) for k, v in attrs]))

    def handle_endtag(self, tag):
        t = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == t:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse_html_fragment(text):
    b = _TreeBuilder()
    b.feed(text or "")
    b.close()
    return b.root.children


# --------------------------------------------------------------------------- JSX 极简解析
_JSX_NAME_RE = re.compile(r"[A-Za-z_$][\w$.:-]*")


def _read_braces(src, pos):
    depth, i, n = 0, pos, len(src)
    while i < n:
        c = src[i]
        if c in "'\"`":
            q = c
            i += 1
            while i < n:
                if src[i] == "\\":
                    i += 2
                    continue
                if src[i] == q:
                    break
                i += 1
            i += 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return src[pos + 1:i], i + 1
        i += 1
    _fail("JSX 里的 {} 表达式未闭合")


def _strip_parens(s):
    s = s.strip()
    while s.startswith("(") and s.endswith(")"):
        depth, ok = 0, True
        for i, c in enumerate(s):
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0 and i != len(s) - 1:
                    ok = False
                    break
        if not ok:
            break
        s = s[1:-1].strip()
    return s


def parse_jsx(src, pos=0):
    """从 src[pos:] 解析一个 JSX 元素，返回 (El, 结束位置)。"""
    n = len(src)
    while pos < n and src[pos].isspace():
        pos += 1
    if pos >= n or src[pos] != "<" or src.startswith("</", pos):
        _fail("JSX 片段应以 < 开头：%r" % src[pos:pos + 30])
    if src.startswith("<>", pos):
        tag = "template"
        pos += 2
    else:
        m = _JSX_NAME_RE.match(src, pos + 1)
        if not m:
            _fail("JSX 标签名不合法：%r" % src[pos:pos + 30])
        tag = m.group(0)
        pos = m.end()
    attrs = []
    closed_self = False
    while pos < n:
        while pos < n and src[pos].isspace():
            pos += 1
        if src.startswith("/>", pos):
            pos += 2
            closed_self = True
            break
        if pos < n and src[pos] == ">":
            pos += 1
            break
        if src[pos] == "{":
            code, pos = _read_braces(src, pos)
            if code.strip().startswith("..."):
                _fail("JSX 展开属性 {…} 不支持静态化：{%s}（改用 blocks）" % code.strip()[:30])
            _fail("JSX 属性位置的 {...} 不支持：%r" % code[:30])
        m = re.match(r"[A-Za-z_:@][\w:.-]*", src[pos:])
        if not m:
            _fail("JSX 属性解析失败：%r" % src[pos:pos + 30])
        name = m.group(0)
        pos += len(name)
        while pos < n and src[pos].isspace():
            pos += 1
        val = ""
        if pos < n and src[pos] == "=":
            pos += 1
            while pos < n and src[pos].isspace():
                pos += 1
            if pos < n and src[pos] in "'\"":
                q = src[pos]
                end = src.find(q, pos + 1)
                if end < 0:
                    _fail("JSX 属性字符串未闭合：%s" % name)
                val = src[pos + 1:end]
                pos = end + 1
            elif pos < n and src[pos] == "{":
                code, pos = _read_braces(src, pos)
                val = ExprNode(code)
            else:
                _fail("JSX 属性值写法不支持：%r" % src[pos:pos + 20])
        attrs.append((name, val))
    children = []
    if not closed_self:
        while pos < n:
            if src.startswith("</", pos):
                m = re.match(r"</\s*([\w$.:-]*)\s*>", src[pos:])
                if not m:
                    _fail("JSX 闭合标签不合法：%r" % src[pos:pos + 30])
                close_tag = m.group(1) or "template"
                if close_tag != tag:
                    _fail("JSX 标签未配对：<%s> 与 </%s>" % (tag, close_tag))
                pos += m.end()
                break
            if src[pos] == "<":
                child, pos = parse_jsx(src, pos)
                children.append(child)
            elif src[pos] == "{":
                code, pos = _read_braces(src, pos)
                children.append(ExprNode(code))
            else:
                j = pos
                while j < n and src[j] not in "<{":
                    j += 1
                chunk = src[pos:j]
                if chunk:
                    children.append(chunk)
                pos = j
        else:
            _fail("JSX 元素 <%s> 没有闭合" % tag)
    return El(tag, attrs, children), pos


def extract_jsx_source(text):
    """从 .jsx/.tsx 源码里取出页面 JSX 主体（return (...) 或箭头直接返回）。"""
    starts = []
    for m in re.finditer(r"\breturn\s*\(", text):
        starts.append(m.end() - 1)
    for m in re.finditer(r"=>\s*(\(|\{)", text):
        starts.append(m.end())
    for m in re.finditer(r"\bexport\s+default\s+function\b[^{]*\{", text):
        starts.append(m.end())
    for pos in starts:
        # 在起始位置之后找第一个 '<'（跳过空行/括号）
        depth, i, n = 0, pos, len(text)
        while i < n:
            c = text[i]
            if c in "'\"`":
                q = c
                i += 1
                while i < n and text[i] != q:
                    i += 2 if text[i] == "\\" else 1
                i += 1
                continue
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            if c == "<" and i + 1 < n and (text[i + 1].isalpha() or text[i + 1] in ">"):
                try:
                    el, _end = parse_jsx(text, i)
                    return el
                except SourceHtmlError:
                    break
            if c == ";" and depth <= 0:
                break
            i += 1
    _fail("从 JSX 源码里没找到可静态化的 JSX 返回块（改用 blocks 声明式补全）")


def _split_top(code, sep):
    """按顶层分隔符切分（忽略括号/引号内部）。找不到返回 None。"""
    depth, i, n = 0, 0, len(code)
    while i < n:
        c = code[i]
        if c in "'\"`":
            q = c
            i += 1
            while i < n:
                if code[i] == "\\":
                    i += 2
                    continue
                if code[i] == q:
                    break
                i += 1
            i += 1
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and code.startswith(sep, i):
            return code[:i], code[i + len(sep):]
        i += 1
    return None


# --------------------------------------------------------------------------- CSS / 属性工具
_CSS_TAG_MAP = {"view": "div", "text": "span", "navigator": "div", "scroll-view": "div",
                "swiper": "div", "swiper-item": "div", "image": "img", "icon": "span",
                "label": "span", "rich-text": "div", "picker": "div", "block": "div"}
_CSS_TAG_RE = re.compile(r'(?<![\w.#:\-"\'\[\]])(?:' + "|".join(
    sorted(_CSS_TAG_MAP, key=len, reverse=True)) + r')(?![\w-])')


def convert_rpx(text, vp_w):
    """把内联样式里的 rpx 统一换算成 px（750rpx = 视口宽）。"""
    return re.sub(r"(?i)(\d+(?:\.\d+)?)rpx\b",
                  lambda m: "%.2fpx" % (float(m.group(1)) * vp_w / 750.0), str(text or ""))


def sanitize_css(css, vp_w, platform=None):
    css = re.sub(r"(?is)/\*.*?\*/", "", css or "")
    css = re.sub(r"(?i)@import\b[^;]*;", "", css)
    css = re.sub(r"(?is)@font-face\s*\{.*?\}", "", css)
    css = re.sub(r"(?i)url\(\s*[\"']?(?!data:)[^)]*\)", "none", css)
    css = convert_rpx(css, vp_w)

    def _root_sel(m):
        sel = m.group(1)
        sel = re.sub(r"(^|,)\s*(?:html|body|#app|\.app|page)\b",
                     lambda x: x.group(1) + ".src-page", sel)
        if platform == "miniprogram":
            # WXML 标签被映射成 div/span/img 后，WXSS 里的 view/text/image 元素选择器要同步改名，
            # 否则 `.row image{width:40rpx}` 之类的规则全失效（尺寸/定位丢失 → 页面严重失真）
            sel = _CSS_TAG_RE.sub(lambda x: _CSS_TAG_MAP[x.group(0)], sel)
        return sel + "{"

    return re.sub(r"([^{}@]+)\{", _root_sel, css).strip()


# --------------------------------------------------------------------------- 图片资源（本地图内联成 data URI）
_IMG_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
             ".svg": "image/svg+xml", ".webp": "image/webp", ".bmp": "image/bmp"}
_MAX_ASSET_BYTES = 400 * 1024
_BLANK_GIF = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
_ASSET_INDEX_CACHE = {}


def _asset_index(root):
    key = str(Path(root).resolve())
    if key in _ASSET_INDEX_CACHE:
        return _ASSET_INDEX_CACHE[key]
    roots = [Path(key)]
    parent = Path(key).parent
    if (parent / "app.json").is_file() or (parent / "project.config.json").is_file():
        roots.append(parent)
    idx = {}
    for base in roots:
        for dp, dn, fn in os.walk(base):
            dn[:] = [d for d in dn if d not in ("node_modules", ".git", "miniprogram_npm", "dist", "build")]
            for f in fn:
                if os.path.splitext(f)[1].lower() in _IMG_MIME:
                    path = os.path.join(dp, f)
                    slot = idx.setdefault(f, [])
                    if path not in slot:
                        slot.append(path)
    _ASSET_INDEX_CACHE[key] = idx
    return idx


def _read_data_uri(path):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if not data or len(data) > _MAX_ASSET_BYTES:
        return None
    mime = _IMG_MIME.get(os.path.splitext(path)[1].lower())
    if not mime:
        return None
    return "data:%s;base64,%s" % (mime, base64.b64encode(data).decode("ascii"))


def _class_str(v):
    if not v:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return " ".join(_class_str(x) for x in v if x)
    if isinstance(v, dict):
        return " ".join(str(k) for k, ok in v.items() if ok)
    return str(v)


def _style_str(v):
    if not v:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        parts = []
        for k, val in v.items():
            prop = re.sub(r"[A-Z]", lambda m: "-" + m.group(0).lower(), str(k))
            if isinstance(val, (int, float)) and not isinstance(val, bool) and prop not in UNITLESS_STYLE_PROPS:
                val = "%spx" % val
            parts.append("%s:%s" % (prop, val))
        return ";".join(parts)
    return str(v)


# --------------------------------------------------------------------------- 渲染器
class Renderer:
    def __init__(self, ctx, root, vp_w, platform, where="", base_rel=""):
        self.ctx = ctx
        self.root = Path(root) if root else Path(".")
        self.vp_w = vp_w
        self.platform = platform
        self.where = where
        self.base_rel = base_rel or ""
        self.extra_css = []

    # ---- 文案登记：静态段与插值段分开登记，复合文案天然可核对
    def interp(self, raw, scope, where, register=True, escape=True):
        parts = re.split(r"\{\{(.*?)\}\}", str(raw or ""), flags=re.S)
        out = []
        for i, p in enumerate(parts):
            if i % 2 == 0:
                if register and p.strip():
                    self.ctx.T(p, where)
                out.append(_esc(p) if escape else p)
            else:
                val = eval_expr(p, scope, where)
                s = _val_str(val)
                if register and s.strip():
                    self.ctx.T(s, where + ".data")
                out.append(_esc(s) if escape else s)
        return "".join(out)

    def _interp_plain(self, raw, scope, where="", tolerant=False):
        """属性值插值（不转义、不登记可见文案），用于 class/style/src 等。

        tolerant=True 用于 src 等资源地址：页面 data 里没抽到的变量按 WXML 运行时语义当作空值，
        不因缺一个图片域名变量就整页报错（图片退化为占位块）。
        """
        if not tolerant:
            return self.interp(raw, scope, where, register=False, escape=False)
        parts = re.split(r"\{\{(.*?)\}\}", str(raw or ""), flags=re.S)
        out = []
        for i, p in enumerate(parts):
            if i % 2 == 0:
                out.append(p)
            else:
                try:
                    out.append(_val_str(eval_expr(p, scope, where)))
                except SourceHtmlError:
                    out.append("")
        return "".join(out)

    # ---- 图片：本地已有资源内联成 data URI；远程缺失时保留占位图但保留 class/style
    def _resolve_image(self, src):
        s = (src or "").strip()
        if not s:
            return None
        if s.startswith("data:"):
            return s
        path_part = s.split("?", 1)[0].split("#", 1)[0]
        if not re.match(r"^(?:[a-z][a-z0-9+.-]*:|//)", path_part, re.I) and self.base_rel:
            cand = os.path.normpath(os.path.join(str(self.root), os.path.dirname(self.base_rel), path_part))
            if os.path.isfile(cand):
                return _read_data_uri(cand)
        if path_part.startswith("/") and not path_part.startswith("//"):
            for base in (self.root, self.root.parent):
                cand = os.path.normpath(os.path.join(str(base), path_part.lstrip("/")))
                if os.path.isfile(cand):
                    return _read_data_uri(cand)
        name = os.path.basename(path_part)
        if name and os.path.splitext(name)[1].lower() in _IMG_MIME:
            cands = list(_asset_index(self.root).get(name) or [])
            if len(cands) > 1:
                top = self.base_rel.split("/")[0] if "/" in self.base_rel else ""
                if top:
                    same = [c for c in cands if ("%s%s%s" % (os.sep, top, os.sep)) in c.replace("/", os.sep)]
                    if len(same) == 1:
                        cands = same
                if len(cands) > 1:
                    rootp = str(self.root.resolve()) + os.sep
                    cands = [c for c in cands if c.startswith(rootp)]
            if len(cands) == 1:
                return _read_data_uri(cands[0])
        return None

    def render_text(self, raw, scope, where="text"):
        return self.interp(raw, scope, where, register=True)

    # ---- 条件 / 循环
    @staticmethod
    def _attr(el, name):
        for k, v in el.attrs:
            if str(k).lower() == name:
                return v
        return None

    def _cond_of(self, el):
        v = self._attr(el, "v-if")
        if v is not None:
            return ("if", v)
        v = self._attr(el, "wx:if")
        if v is not None:
            return ("if", self._strip_mustache(v))
        v = self._attr(el, "v-else-if")
        if v is not None:
            return ("else-if", v)
        v = self._attr(el, "wx:elif")
        if v is not None:
            return ("else-if", self._strip_mustache(v))
        if self._attr(el, "v-else") is not None or self._attr(el, "wx:else") is not None:
            return ("else", None)
        return None

    @staticmethod
    def _strip_mustache(v):
        s = str(v or "").strip()
        m = re.match(r"^\{\{(.*)\}\}$", s, re.S)
        return m.group(1).strip() if m else s

    def _cond_ok(self, cond, scope):
        kind, expr = cond
        if kind == "else":
            return True
        return bool(eval_expr(expr, scope, "条件"))

    def render_nodes(self, nodes, scope):
        out = []
        i, n = 0, len(nodes)
        while i < n:
            node = nodes[i]
            if isinstance(node, str):
                if node.strip():
                    out.append(self.render_text(node, scope))
                elif out and False:
                    pass
                i += 1
                continue
            if isinstance(node, ExprNode):
                out.append(self.render_expr_child(node, scope))
                i += 1
                continue
            if node.tag in ("script", "style", "head", "noscript"):
                i += 1
                continue
            cond = self._cond_of(node)
            # WXML 同一元素上 wx:for 优先于 wx:if：条件表达式里可以用循环变量（item/index），
            # 必须在循环展开后的子作用域里判条件，不能在外层提前求值
            if cond is None or cond[0] != "if" or self._attr(node, "wx:for") is not None \
                    or self._attr(node, "v-for") is not None:
                out.append(self.render_el(node, scope))
                i += 1
                continue
            # 条件链：v-if / v-else-if / v-else（分支之间允许空白文本）
            branches = [node]
            j = i + 1
            while j < n:
                nxt = nodes[j]
                if isinstance(nxt, str):
                    if not nxt.strip():
                        j += 1
                        continue
                    break
                if isinstance(nxt, ExprNode) or not isinstance(nxt, El):
                    break
                c2 = self._cond_of(nxt)
                if c2 and c2[0] in ("else-if", "else"):
                    branches.append(nxt)
                    j += 1
                else:
                    break
            chosen = None
            for b in branches:
                c = self._cond_of(b)
                if c[0] == "else" or self._cond_ok(c, scope):
                    chosen = b
                    break
            if chosen is not None:
                out.append(self.render_el(chosen, scope, skip_cond=True))
            i = j
        return "".join(out)

    def render_el(self, el, scope, skip_cond=False):
        tag = el.tag
        if tag in ("script", "style", "head", "noscript"):
            return ""
        for_spec = self._attr(el, "v-for")
        wx_for = self._attr(el, "wx:for")
        if for_spec is not None or wx_for is not None:
            return self._render_for(el, scope, for_spec if for_spec is not None else wx_for,
                                    is_wx=wx_for is not None)
        if not skip_cond:
            cond = self._cond_of(el)
            if cond is not None and not self._cond_ok(cond, scope):
                return ""
        hidden = self._attr(el, "hidden")
        if hidden is not None:
            h = str(hidden).strip()
            if h == "":
                return ""
            expr = self._strip_mustache(h)
            if expr in ("true", "false"):
                hv = expr == "true"
            else:
                hv = bool(eval_expr(expr, scope, "hidden"))
            if hv:
                return ""
        if self._attr(el, "v-show") is not None:
            if not eval_expr(self._attr(el, "v-show"), scope, "v-show"):
                return ""
        if el.tag == "swiper":
            # 轮播只渲染第一张，避免所有 swiper-item 竖排堆叠
            kept, seen = [], False
            for c in el.children:
                if isinstance(c, El) and c.tag == "swiper-item":
                    if seen:
                        continue
                    seen = True
                kept.append(c)
            el = El(el.tag, el.attrs, kept)
        return self._render_el_once(el, scope)

    def _render_for(self, el, scope, spec, is_wx=False):
        if is_wx:
            item_name = self._attr(el, "wx:for-item") or "item"
            idx_name = self._attr(el, "wx:for-index") or "index"
            expr = self._strip_mustache(spec)
        else:
            m = re.match(r"^\s*(?:\(\s*([\w$]+)\s*(?:,\s*([\w$]+)\s*)?\)|([\w$]+))\s+(?:in|of)\s+(.+)$",
                         str(spec), re.S)
            if not m:
                _fail("v-for 写法不支持：%r（改用 data 预计算或 blocks）" % spec)
            item_name = m.group(1) or m.group(3)
            idx_name = m.group(2) or "index"
            expr = m.group(4)
        seq = eval_expr(expr, scope, "循环")
        if seq is None:
            seq = []
        if isinstance(seq, int) and not isinstance(seq, bool):
            seq = list(range(min(max(seq, 0), 50)))  # wx:for="{{5}}" 直接按次数展开
        if isinstance(seq, dict):
            seq = list(seq.values())
        if not isinstance(seq, (list, tuple, str)):
            _fail("v-for/wx:for 的列表表达式不是数组：%r" % expr)
        out = []
        for i, item in enumerate(seq):
            child = dict(scope)
            child[item_name] = item
            child[idx_name] = i
            cond = self._cond_of(el)
            if cond is not None and not self._cond_ok(cond, child):
                continue
            out.append(self._render_el_once(el, child, strip_for=True))
        return "".join(out)

    def _map_tag(self, tag):
        if tag in UNWRAP_TAGS:
            return None
        if self.platform == "miniprogram":
            tag = WXML_TAG_MAP.get(tag, tag)
            if tag in UNWRAP_TAGS:
                return None
        if tag == "img":
            return "img"
        if "-" in tag or (tag[:1].isupper()):
            return "div"
        return tag

    def _attrs(self, el, scope):
        out, classes, styles = [], [], []
        for raw_name, val in el.attrs:
            name = str(raw_name).lower()
            is_expr = isinstance(val, ExprNode)
            if name in ("v-for", "wx:for", "wx:for-item", "wx:for-index", "v-if", "wx:if",
                        "v-else", "wx:else", "v-else-if", "wx:elif", "v-show", "v-cloak", "v-pre",
                        "v-once", "v-html", "key", "ref", "slot", "scoped"):
                continue
            if name.startswith("@") or name.startswith("v-on") or name.startswith("bind") \
                    or name.startswith("catch") or name.startswith("wx:") or name.startswith("data-"):
                continue
            if name.startswith("on") and len(name) > 2 and name[2:].isalpha():
                continue
            if name in ("v-model",) or name.startswith("v-model:"):
                v = eval_expr(val.code, scope, "v-model") if is_expr else eval_expr(val, scope, "v-model")
                out.append(("value", _val_str(v)))
                continue
            if name.startswith(":") or name.startswith("v-bind:"):
                real = name.split(":", 1)[1]
                v = eval_expr(val.code if is_expr else val, scope, "绑定 " + real)
                if real == "class":
                    classes.append(_class_str(v))
                elif real == "style":
                    styles.append(_style_str(v))
                elif real in ("innerhtml", "textcontent", "key", "ref"):
                    continue
                elif real.startswith("on"):
                    continue
                else:
                    out.append((real, _val_str(v)))
                continue
            if name.startswith("v-"):
                continue
            if name == "classname":
                name = "class"
            elif name == "htmlfor":
                name = "for"
            if name == "class":
                if is_expr:
                    classes.append(_class_str(eval_expr(val.code, scope, "class")))
                else:
                    raw_cls = str(val or "")
                    if "{{" in raw_cls:
                        classes.append(self._interp_plain(raw_cls, scope, "class"))
                    else:
                        classes.append(_class_str(raw_cls))
                continue
            if name == "style":
                if is_expr:
                    styles.append(_style_str(eval_expr(val.code, scope, "style")))
                else:
                    styles.append(self.interp(val or "", scope, "style", register=False))
                continue
            if name in ("src", "srcset", "href", "action", "poster"):
                # 图片/链接资源不内联外部文件：链接只留文字，图片走占位块
                continue
            if is_expr:
                v = _val_str(eval_expr(val.code, scope, "属性 " + name))
                if name in VISIBLE_ATTRS and v.strip():
                    self.ctx.T(v, self.where + ".attr")
                out.append((name, v))
            else:
                v = self.interp(val or "", scope, "属性 " + name, register=name in VISIBLE_ATTRS)
                out.append((name, v))
        return out, classes, styles

    def _render_el_once(self, el, scope, strip_for=False):
        tag = self._map_tag(el.tag)
        is_img = el.tag in ("image", "img") or tag == "img"
        out_attrs, classes, styles = self._attrs(el, scope)
        if is_img:
            raw_src = self._attr(el, "src")
            src_val = "" if raw_src is None else self._interp_plain(raw_src, scope, "src", tolerant=True)
            uri = self._resolve_image(src_val)
            mode = self._attr(el, "mode")
            if mode:
                out_attrs.append(("data-mode", mode))
            if uri:
                out_attrs.insert(0, ("src", uri))
            else:
                classes = ["src-img"] + classes
                out_attrs.insert(0, ("src", _BLANK_GIF))
            attr_html = ""
            if classes:
                attr_html += ' class="%s"' % _esc(" ".join(c for c in classes if c))
            if styles:
                attr_html += ' style="%s"' % _esc(";".join(convert_rpx(s, self.vp_w) for s in styles if s))
            for k, v in out_attrs:
                attr_html += ' %s="%s"' % (k, _esc(v))
            return "<img%s>" % attr_html
        if tag is None:
            return self.render_nodes(el.children, scope)
        if "-" in el.tag or el.tag[:1].isupper():
            classes.append(el.tag.replace(".", "-"))
        # v-text 简化：有 v-text 就只渲染该表达式文本
        vtext = self._attr(el, "v-text")
        if vtext is not None:
            txt = self.interp("{{%s}}" % vtext, scope, "v-text", register=True)
            inner = txt
        else:
            inner = self.render_nodes(el.children, scope)
        attr_html = ""
        if classes:
            attr_html += ' class="%s"' % _esc(" ".join(c for c in classes if c))
        if styles:
            attr_html += ' style="%s"' % _esc(";".join(convert_rpx(s, self.vp_w) for s in styles if s))
        for k, v in out_attrs:
            attr_html += ' %s="%s"' % (k, _esc(v))
        return "<%s%s>%s</%s>" % (tag, attr_html, inner, tag)

    # ---- JSX 里的 {} 子节点
    def render_expr_child(self, node, scope):
        code = node.code.strip()
        if not code or code.startswith("/*"):
            return ""
        if "<" not in code:
            v = eval_expr(code, scope, "JSX 文本")
            s = _val_str(v)
            if s.strip():
                self.ctx.T(s, self.where + ".jsx")
            return _esc(s)
        # arr.map((item, i) => <JSX/>)
        mi = code.rfind(".map(")
        if mi != -1:
            base = code[:mi].strip()
            rest = code[mi + 5:].strip()
            if rest.endswith(")"):
                rest = rest[:-1]
            arrow = _split_top(rest, "=>")
            if arrow:
                params, body = arrow
                params = _strip_parens(params)
                names = [p.strip().split("=")[0].strip() for p in params.split(",") if p.strip()]
                item_name = names[0] if names else "item"
                idx_name = names[1] if len(names) > 1 else "index"
                seq = eval_expr(base, scope, "JSX map")
                if seq is None:
                    seq = []
                if not isinstance(seq, (list, tuple)):
                    _fail("JSX .map() 的数据不是数组：%r" % base)
                out = []
                for i, item in enumerate(seq):
                    child = dict(scope)
                    child[item_name] = item
                    child[idx_name] = i
                    out.append(self._render_jsx_expr_body(body, child))
                return "".join(out)
        # cond && <JSX/>
        sp = _split_top(code, "&&")
        if sp and "<" in sp[1]:
            if eval_expr(sp[0], scope, "JSX 条件"):
                return self._render_jsx_expr_body(sp[1], scope)
            return ""
        # cond ? <A/> : <B/>
        sp = _split_top(code, "?")
        if sp:
            colon = _split_top(sp[1], ":")
            if colon:
                picked = colon[0] if eval_expr(sp[0], scope, "JSX 三元") else colon[1]
                return self._render_jsx_expr_body(picked, scope)
        _fail("JSX 里的 {%s} 无法静态化（改用 data 预计算或 blocks）" % code[:60])

    def _render_jsx_expr_body(self, body, scope):
        body = _strip_parens(str(body).strip())
        if body.startswith("{"):
            body = body[1:-1]
        if "<" in body:
            el, pos = parse_jsx(body, 0)
            return self.render_el(el, scope)
        v = eval_expr(body, scope, "JSX")
        return _esc(_val_str(v))


# --------------------------------------------------------------------------- 源码读取与部件抽取
def _line_count(path):
    text = Path(path).read_bytes().decode("utf-8", errors="replace")
    lines = text.split("\n")
    return len(lines) - (1 if lines and lines[-1] == "" else 0)


def _parse_lines(spec, total, label):
    if spec in (None, ""):
        return 1, total
    m = re.match(r"^\s*(\d+)\s*(?:[-–~]\s*(\d+))?\s*$", str(spec))
    if not m:
        _fail("source_html 行号格式不对：%s（%s），应写 12 或 12-40" % (spec, label))
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    if a < 1 or b < a or (total and b > total):
        _fail("source_html 行号越界：%s %s（文件共 %d 行）" % (label, spec, total))
    return a, b


def _read_file(root, rel, what="源码"):
    path = Path(rel) if os.path.isabs(str(rel)) else (Path(root) / str(rel))
    if not path.is_file():
        _fail("%s文件不存在：%s" % (what, path))
    return path, path.read_bytes().decode("utf-8", errors="replace")


def _extract_vue(text, where, ignore_style=False):
    m = re.search(r"(?is)<template\b[^>]*>(.*)</template\s*>", text)
    if not m:
        _fail("Vue 文件里没找到 <template>：%s" % where)
    template = m.group(1)
    styles = []
    if ignore_style:
        return template, styles
    for sm in re.finditer(r"(?is)<style\b([^>]*)>(.*?)</style\s*>", text):
        attrs, body = sm.group(1), sm.group(2)
        lang = re.search(r"""lang\s*=\s*["']([^"']+)""", attrs)
        if lang and lang.group(1).lower() not in ("css", ""):
            _fail("Vue <style lang=%s> 不能直接内联：%s（请把编译后的 CSS 写进 css_from，或加 \"ignore_style\": true）"
                  % (lang.group(1), where))
        styles.append(body)
    return template, styles


def _extract_html(text, root, rel):
    tm = re.search(r"(?is)<title\b[^>]*>(.*?)</title\s*>", text)
    title = " ".join(tm.group(1).split()) if tm else ""
    body_m = re.search(r"(?is)<body\b[^>]*>(.*)</body\s*>", text)
    body = body_m.group(1) if body_m else text
    body = re.sub(r"(?is)<title\b[^>]*>.*?</title\s*>", "", body)
    styles = []
    for sm in re.finditer(r"(?is)<style\b[^>]*>(.*?)</style\s*>", text):
        styles.append(sm.group(1))
    base_dir = os.path.dirname(str(rel))
    for lm in re.finditer(r"""(?is)<link\b[^>]*rel\s*=\s*["']stylesheet["'][^>]*>""", text):
        hm = re.search(r"""href\s*=\s*["']([^"'?#]+)["']""", lm.group(0))
        if not hm:
            continue
        href = hm.group(1)
        if "://" in href or href.startswith("//"):
            continue
        cand = os.path.normpath(os.path.join(base_dir, href)).replace(os.sep, "/")
        if cand.startswith(".."):
            continue
        try:
            _p, css_text = _read_file(root, cand, "样式")
            styles.append(css_text)
        except SourceHtmlError:
            continue
    # body 里原本的 <style> 已收集，删掉避免重复
    body = re.sub(r"(?is)<style\b[^>]*>.*?</style\s*>", "", body)
    return body, styles, title


def render_block(block, ctx, root, vp_w, platform):
    """渲染 source_html 块：返回 HTML 片段；CSS 追加进 ctx.extra_css，来源部件记进 ctx.source_parts。"""
    if not isinstance(block, dict):
        _fail("source_html 块必须是对象")
    rel = block.get("file")
    if not rel:
        _fail("source_html 块缺 file（填页面源码相对路径）")
    path, full = _read_file(root, rel, "source_html 源码")
    n_lines = len(full.split("\n")) - (1 if full.endswith("\n") else 0)
    a, b = _parse_lines(block.get("lines"), n_lines, str(rel))
    text = "\n".join(full.split("\n")[a - 1:b])
    data = block.get("data") or {}
    if not isinstance(data, dict):
        _fail("[%s] source_html.data 必须是对象" % rel)
    ext = os.path.splitext(str(rel))[1].lower()
    part = block.get("part") or ("template" if ext in (".vue", ".wxml", ".jsx", ".tsx") else "body")
    ignore_style = bool(block.get("ignore_style"))
    css_list = []
    title = ""
    where = "%s:%d-%d" % (rel, a, b)
    if ext == ".vue":
        template, styles = _extract_vue(text, where, ignore_style=ignore_style)
        css_list = styles
    elif ext == ".wxml":
        template = text
        if not ignore_style:
            stem = os.path.splitext(str(rel))[0]
            sib = stem + ".wxss"
            if (Path(root) / sib).is_file():
                _p, wxss = _read_file(root, sib, "WXSS 样式")
                css_list.append(wxss)
    elif ext in (".html", ".htm"):
        template, styles, title = _extract_html(text, root, rel)
        css_list = styles
        part = "body"
    elif ext in (".jsx", ".tsx"):
        template = None
    else:
        _fail("source_html 暂不支持这种源码：%s（支持 .vue/.wxml/.html/.htm/.jsx/.tsx）" % rel)

    for css_rel in block.get("css_from") or []:
        if ignore_style:
            break
        _p, css_txt = _read_file(root, css_rel, "CSS")
        css_list.append(css_txt)

    renderer = Renderer(ctx, root, vp_w, platform, where=where, base_rel=str(rel))
    if ext in (".jsx", ".tsx"):
        el = extract_jsx_source(text)
        frag = renderer.render_el(el, data)
    else:
        nodes = parse_html_fragment(template)
        frag = renderer.render_nodes(nodes, data)

    if css_list and not ignore_style:
        css = "\n".join(c for c in (sanitize_css(x, vp_w, platform) for x in css_list) if c)
        if css:
            ctx.extra_css.append(css)
    ctx.source_parts.append({"file": str(rel), "lines": "%d-%d" % (a, b), "part": part,
                             "kind": ext.lstrip("."), "title": title,
                             "css": bool(css_list) and not ignore_style})
    cls = "src-page src-" + platform
    return '<div class="%s">%s</div>' % (cls, frag)