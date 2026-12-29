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


# --------------------------------------------------------------------------- SCSS/Less 轻量子集编译与 CSS 作用域
_AT_RULE_KEEP = {"media", "supports", "keyframes", "font-face", "layer", "container", "document", "page", "charset"}


def _strip_css_comments(text):
    """去掉 /* */ 注释，以及引号外的 // 行注释（避免误删 http:// 或 data:image/svg+xml）。"""
    s = re.sub(r"(?s)/\*.*?\*/", "", str(text or ""))
    out, i, n, quote = [], 0, len(s), None
    while i < n:
        c = s[i]
        if quote:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(s[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            i += 1
            continue
        if c in "'\"":
            quote = c
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and s[i + 1] == "/" and not s[max(0, i - 5):i].lower().endswith(("http:", "https:")):
            while i < n and s[i] not in "\r\n":
                i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _matching_brace(text, open_idx):
    depth, i, n, quote = 0, open_idx, len(text), None
    while i < n:
        c = text[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _split_all_top(code, sep=","):
    """按顶层分隔符切分为列表（忽略引号与 ()/[]/{} 内部），找不到分隔符时返回单元素列表。"""
    s = str(code or "").strip()
    if not s:
        return []
    parts, buf, depth, i, n, quote = [], [], 0, 0, len(s), None
    while i < n:
        c = s[i]
        if quote:
            buf.append(c)
            if c == "\\" and i + 1 < n:
                buf.append(s[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            i += 1
            continue
        if c in "'\"":
            quote = c
            buf.append(c)
            i += 1
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth = max(0, depth - 1)
        if depth == 0 and s.startswith(sep, i):
            parts.append("".join(buf).strip())
            buf = []
            i += len(sep)
            continue
        buf.append(c)
        i += 1
    tail = "".join(buf).strip()
    if tail or parts:
        parts.append(tail)
    return parts


def _replace_mixin_calls(text, mixins, depth=0):
    if depth > 8 or not mixins or not text:
        return text or ""
    pat = re.compile(r"@include\s+([\w-]+)\s*(\(([^)]*)\))?\s*;")
    out, pos = [], 0
    for m in pat.finditer(text):
        out.append(text[pos:m.start()])
        pos = m.end()
        spec = mixins.get(m.group(1))
        if not spec:
            continue
        params_s, body = spec
        params = _split_all_top(params_s, ",") if params_s else []
        args = _split_all_top(m.group(3) or "", ",")
        sub = dict(zip([re.sub(r"^[$@]", "", p.split(":")[0].strip()) for p in params], args))
        # 参数名统一按去掉 $/@ 前缀映射，方便把 $x 与 @x 都替换掉
        named = {}
        for p in params:
            nm = p.split(":")[0].strip().lstrip("$@")
            if ":" in p:
                named[nm] = p.split(":", 1)[1].strip()
        for k, v in zip(list(named.keys()), args):
            named[k] = v
        body2 = body
        for nm, default in named.items():
            val = sub.get(nm, default)
            if val is not None:
                body2 = re.sub(r"(?<![\w-])[$@]" + re.escape(nm) + r"(?![\w-])", val, body2)
        out.append(_replace_mixin_calls(body2, mixins, depth + 1))
    out.append(text[pos:])
    return "".join(out)


def _parse_style_nodes(text):
    """把 CSS/SCSS 解析为 [(header, children_or_None)]；header 为 None 表示单条声明。"""
    nodes, buf, i, n = [], [], 0, len(text)
    while i < n:
        c = text[i]
        if c in "'\"":
            q = c
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == q:
                    break
                j += 1
            buf.append(text[i:min(n, j + 1)])
            i = min(n, j + 1)
            continue
        if c == "{":
            header = "".join(buf).strip()
            end = _matching_brace(text, i)
            if end < 0:
                # 花括号不配对：跳过余下文本，避免整页崩溃
                break
            inner = _parse_style_nodes(text[i + 1:end])
            if header:
                nodes.append((header, inner))
            buf = []
            i = end + 1
            continue
        if c == "}":
            tail = "".join(buf).strip()
            if tail:
                nodes.append((None, tail))
            buf = []
            i += 1
            continue
        if c == ";":
            stmt = "".join(buf).strip()
            if stmt:
                nodes.append((None, stmt))
            buf = []
            i += 1
            continue
        buf.append(c)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        nodes.append((None, tail))
    return nodes


def _combine_selectors(parents, child_spec):
    parts = [s.strip() for s in _split_all_top(child_spec, ",") if s.strip()]
    if not parents:
        return parts
    out = []
    for p in parents:
        for c in parts:
            if "&" in c:
                out.append(c.replace("&", p))
            else:
                out.append((p + " " + c).strip())
    return out


def compile_style_subset(text, warnings=None):
    """把 SCSS/Less 常见子集（变量、嵌套、&、@mixin/@include、@media）展开为纯 CSS。

    无法静态化的复杂片段只跳过对应规则并记入 warnings，不整页报错。
    """
    warnings = warnings if warnings is not None else []
    src = _strip_css_comments(text)
    mixins = {}
    # 提取 SCSS @mixin（花括号配对）
    while True:
        mm = re.search(r"@mixin\s+([\w-]+)\s*(\([^)]*\))?\s*\{", src)
        if not mm:
            break
        close = _matching_brace(src, mm.end() - 1)
        if close < 0:
            warnings.append("mixin 花括号未闭合：%s" % mm.group(1))
            src = src[:mm.start()]
            break
        mixins[mm.group(1)] = ((mm.group(2) or "").strip()[1:-1], src[mm.end():close])
        src = src[:mm.start()] + src[close + 1:]

    # 提取 $var / @var 变量声明（仅常规赋值语句）
    variables = {}
    var_pat = re.compile(r"(?:^|[;\n{}])\s*([$@])([\w-]+)\s*:\s*([^;{}]+?)\s*;")

    def _take_var(m):
        nm, val = m.group(2), m.group(3).strip()
        val = re.sub(r"\s*!default\s*$", "", val)
        variables[nm] = val
        return m.group(0)[0] if m.group(0).startswith(("{", "}")) else ";"

    src = var_pat.sub(_take_var, src)
    src = _replace_mixin_calls(src, mixins)

    # 二次替换变量值里的其它变量引用，再做插值与普通替换
    for _ in range(4):
        changed = False
        for k, v in list(variables.items()):
            nv = re.sub(r"(?<![\w-])[$@]([\w-]+)",
                        lambda m: variables[m.group(1)] if m.group(1) in variables else m.group(0), v)
            if nv != v:
                variables[k] = nv
                changed = True
        if not changed:
            break

    def _interp_hash(m):
        inner = m.group(1).strip()
        inner = re.sub(r"([$@])([\w-]+)", lambda x: variables.get(x.group(2), ""), inner)
        return inner

    src = re.sub(r"#\{([^}]*)\}", _interp_hash, src)
    src = re.sub(r"(?<![\w-])[$@]([\w-]+)",
                 lambda m: variables.get(m.group(1), m.group(0)), src)
    # 仍残留未定义的 $var / @var 变量（排除 @media 等 at-rule）：对应声明可能失效，由浏览器忽略

    out = []

    def _render_rule(pairs, selectors, sink):
        hdr, body = pairs[0]
        h = hdr.strip()
        low = h.lower()
        if low.startswith("@media") or low.startswith("@supports") or low.startswith("@container"):
            sub = []
            _render_children(body, selectors, sub)
            inner = "".join(sub)
            if inner.strip():
                sink.append("%s{%s}" % (h, inner))
            return
        if low.startswith("@keyframes") or low.startswith("@-webkit-keyframes") or low.startswith("@-moz-keyframes"):
            frames = []
            for fh, fb in body:
                if fh is not None:
                    fd = [str(b).rstrip(";") for hh, b in fb if hh is None and ":" in str(b)]
                    frames.append("%s{%s}" % (fh, ";".join(fd)))
            if frames:
                sink.append("%s{%s}" % (h, "".join(frames)))
            return
        if low.startswith("@"):
            return
        try:
            sels = _combine_selectors(selectors, h)
        except Exception as e:  # noqa: BLE001
            warnings.append("选择器展开失败 %s：%s" % (h[:40], e))
            return
        decls = []
        for ch_hdr, ch_body in body:
            if ch_hdr is None:
                s = str(ch_body).strip().rstrip(";")
                if s.startswith("@include"):
                    continue
                if ":" in s and not s.startswith("@"):
                    decls.append(s)
        child_pairs = [(ch_hdr, ch_body) for ch_hdr, ch_body in body if ch_hdr is not None]
        if decls and sels:
            sink.append("%s{%s}" % (", ".join(sels), ";".join(decls)))
        _render_children(child_pairs, sels, sink)

    def _render_children(nodes, selectors, sink):
        for hdr, body in nodes:
            if hdr is not None:
                _render_rule([(hdr, body)], selectors, sink)

    _render_children(_parse_style_nodes(src), [], out)
    return "".join(out)


def _clean_selector(sel, platform=None):
    s = sel.strip()
    s = re.sub(r"::?v-deep\s*", "", s)
    s = re.sub(r":deep\(([^)]*)\)", r"\1", s)
    s = s.replace(">>>", " ").replace("/deep/", " ")
    s = re.sub(r"\[data-v-[0-9a-fA-F]+\]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if platform == "miniprogram":
        s = _CSS_TAG_RE.sub(lambda x: _CSS_TAG_MAP[x.group(0)], s)
    return s


def _scope_selector_list(sel_text, platform=None):
    out = []
    for raw in _split_all_top(sel_text, ","):
        s = _clean_selector(raw, platform)
        if not s:
            continue
        if s == ":root" or s.startswith(":root"):
            s = ".src-page" + s[len(":root"):]
        m = re.match(r"^(html|body|#app|\.app|page)(?![\w-])(.*)$", s)
        if m:
            rest = m.group(2)
            if rest.startswith(".") or rest.startswith(":") or rest.startswith("["):
                s = ".src-page" + rest
            else:
                s = ".src-page" + rest
        elif s.startswith(".src-page"):
            pass
        else:
            s = ".src-page " + s
        if s and s not in out:
            out.append(s)
    return ", ".join(out)


def _scope_flat_css(css, platform=None):
    """对已扁平化的 CSS 做作用域隔离（支持 @media/@supports 递归与 @keyframes 保护）。"""
    out, buf, i, n = [], [], 0, len(css)
    while i < n:
        c = css[i]
        if c in "'\"":
            q = c
            j = i + 1
            while j < n and css[j] != q:
                j += 2 if css[j] == "\\" else 1
            buf.append(css[i:min(n, j + 1)])
            i = min(n, j + 1)
            continue
        if c == "{":
            header = "".join(buf).strip()
            end = _matching_brace(css, i)
            if end < 0:
                break
            body = css[i + 1:end]
            low = header.lower()
            if low.startswith("@media") or low.startswith("@supports") or low.startswith("@container") or low.startswith("@layer"):
                inner = _scope_flat_css(body, platform)
                if inner:
                    out.append("%s{%s}" % (header, inner))
            elif low.startswith("@keyframes") or low.startswith("@-webkit-keyframes") or low.startswith("@-moz-keyframes"):
                out.append("%s{%s}" % (header, body))
            elif not header.startswith("@"):
                scoped = _scope_selector_list(header, platform)
                if scoped and body.strip():
                    out.append("%s{%s}" % (scoped, body.strip()))
            buf = []
            i = end + 1
            continue
        if c == "}":
            i += 1
            buf = []
            continue
        buf.append(c)
        i += 1
    return "".join(out)


def sanitize_css(css, vp_w, platform=None, url_resolver=None):
    """清洗并扁平化页面样式：编译 SCSS/Less 子集、剔除 @import/@font-face/外链 url，统一限定到 .src-page 作用域。

    url_resolver(url_str) -> data URI 或 None：传入时本地存在的背景图会内联成 data URI，其余外链仍为 none。
    """
    raw = str(css or "")
    try:
        css = compile_style_subset(raw)
    except Exception:  # noqa: BLE001 —— 子集编译兜底失败时退回朴素扁平处理
        css = _strip_css_comments(raw)
    css = re.sub(r"(?i)@import\b[^;]*;", "", css)
    css = re.sub(r"(?is)@font-face\s*\{[^{}]*\}", "", css)

    def _url_sub(m):
        u = (m.group(1) or "").strip()
        if u.lower().startswith("data:"):
            return "url(%s)" % u
        if url_resolver is not None:
            try:
                resolved = url_resolver(u)
            except Exception:  # noqa: BLE001
                resolved = None
            if resolved:
                return "url(%s)" % resolved
        return "none"

    css = re.sub(r"url\(\s*['\"]?([^)'\"]*)['\"]?\s*\)", _url_sub, css)
    css = convert_rpx(css, vp_w)
    return _scope_flat_css(css, platform)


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
        self._uik_count = 0
        self.comp_map = {}        # tag.lower() / 原名 → {"type": "vue", "file": rel} 或 JSX 组件名
        self.jsx_funcs = {}       # JSX 本地函数组件名 → (params_str, El_ast)
        self._vue_cache = {}      # rel → {template_nodes, styles, props, state, css_added}
        self._child_css_added = set()
        self._child_depth = 0
        self._child_count = 0
        self._child_stack = []
        self._slot_stack = []
        self._jsx_child_html = []  # 栈顶保存 JSX 父级 children 渲染结果 HTML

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
    def _resolve_image(self, src, base_rel=None):
        s = (src or "").strip()
        if not s:
            return None
        if s.startswith("data:"):
            return s
        base_rel = self.base_rel if base_rel is None else base_rel
        path_part = s.split("?", 1)[0].split("#", 1)[0]
        if not re.match(r"^(?:[a-z][a-z0-9+.-]*:|//)", path_part, re.I) and base_rel:
            cand = os.path.normpath(os.path.join(str(self.root), os.path.dirname(base_rel), path_part))
            if os.path.isfile(cand):
                uri = _read_data_uri(cand)
                if uri:
                    return uri
        if path_part.startswith("/") and not path_part.startswith("//"):
            for base in (self.root, self.root.parent):
                cand = os.path.normpath(os.path.join(str(base), path_part.lstrip("/")))
                if os.path.isfile(cand):
                    uri = _read_data_uri(cand)
                    if uri:
                        return uri
        name = os.path.basename(path_part)
        if name and os.path.splitext(name)[1].lower() in _IMG_MIME:
            cands = list(_asset_index(self.root).get(name) or [])
            if len(cands) > 1 and base_rel:
                top = str(base_rel).split("/")[0] if "/" in str(base_rel) else ""
                if top:
                    same = [c for c in cands if ("%s%s%s" % (os.sep, top, os.sep)) in c.replace("/", os.sep)]
                    if len(same) == 1:
                        cands = same
            if len(cands) > 1:
                rootp = str(self.root.resolve()) + os.sep
                cands = [c for c in cands if c.startswith(rootp)]
            if len(cands) == 1:
                uri = _read_data_uri(cands[0])
                if uri:
                    return uri
        return None

    def _css_url_resolver(self, css_rel):
        def _res(u):
            uri = self._resolve_image(u, base_rel=css_rel)
            if uri:
                self.ctx.local_bg_images_inlined += 1
            return uri
        return _res

    def _add_style_list(self, css_texts, base_rel):
        u = _ensure_ctx(self.ctx)
        for c in css_texts:
            css = sanitize_css(c, self.vp_w, self.platform, url_resolver=self._css_url_resolver(base_rel))
            if css:
                self.ctx.extra_css.append(css)

    def _note_unresolved(self, name, reason):
        u = _ensure_ctx(self.ctx)
        item = {"name": str(name), "reason": str(reason), "where": self.where}
        if item not in u.unresolved_components and len(u.unresolved_components) < 80:
            u.unresolved_components.append(item)

    # ---- UI 组件库与子组件展开入口
    def _render_ui_or_child(self, el, scope):
        """返回渲染好的 HTML，或 None 表示交回默认渲染。"""
        tag_low = str(el.tag).lower()
        # 1) <slot> 占位回填（有插槽内容用父级插槽，否则用子组件默认内容）
        if tag_low == "slot":
            if not self._slot_stack:
                return self.render_nodes(el.children, scope)
            slot_nodes, slot_scope = self._slot_stack[-1]
            sname = self._attr(el, "name") or "default"
            picked = []
            if sname == "default":
                default_tpl = []
                for n in slot_nodes:
                    if not isinstance(n, El):
                        continue
                    if n.tag == "template":
                        has_default_dir = any(str(k).lower() in ("#default", "v-slot:default", "v-slot") for k, _ in n.attrs)
                        if has_default_dir:
                            default_tpl.extend(n.children)
                            continue
                    is_named = self._attr(n, "slot") or any(str(k).startswith(("v-slot", "#")) and str(k).lower() not in ("#default", "v-slot:default") for k, _ in n.attrs)
                    if not is_named:
                        picked.append(n)
                picked.extend(default_tpl)
            else:
                for n in slot_nodes:
                    if not isinstance(n, El):
                        continue
                    nm = self._attr(n, "slot") or ""
                    for k, v in n.attrs:
                        ks = str(k)
                        if ks in ("#" + sname, "v-slot:" + sname):
                            nm = sname
                    if nm == sname:
                        if n.tag == "template":
                            picked.extend(n.children)
                        else:
                            picked.append(n)
            if not picked:
                return self.render_nodes(el.children, scope)
            # 父级插槽文案与当前子组件作用域无关，用父作用域渲染
            saved_base, saved_where = self.base_rel, self.where
            self.base_rel, self.where = slot_scope.get("__base_rel__", self.base_rel), slot_scope.get("__where__", self.where)
            try:
                return self.render_nodes(picked, {k: v for k, v in slot_scope.items() if not k.startswith("__")})
            finally:
                self.base_rel, self.where = saved_base, saved_where

        # 2) 本地 Vue 子组件（按 comp_map 匹配标签名）
        entry = self.comp_map.get(tag_low)
        if entry is not None and isinstance(entry, dict) and entry.get("type") == "vue":
            return self._render_vue_child(el, scope, entry)

        # 3) JSX 同文件函数组件（大小写敏感，如 <StatCard />）
        if el.tag in self.jsx_funcs:
            return self._render_jsx_child_func(el, scope, self.jsx_funcs[el.tag])

        # 4) UI 组件库标签（el-*/van-*/a-*/u-* 或常见 JSX 大写组件名）
        import page_ui_kit
        sp = page_ui_kit.split_ui_tag(el.tag)
        if sp:
            html = page_ui_kit.render_ui_kit(self, el, scope, sp[0], sp[1])
            if html is not None:
                self._inject_uik_css(page_ui_kit.UI_KIT_CSS)
                self.ctx.ui_stats["ui_components_rendered"] += 1
                return html
            return None
        short = page_ui_kit.JSX_SHORT_COMPONENTS.get(str(el.tag))
        if short and ("-" in el.tag or el.tag[:1].isupper()):
            lib = "el" if el.tag[:1].isupper() or self.platform in ("web", "h5") else "van"
            html = page_ui_kit.render_ui_kit(self, el, scope, lib, short)
            if html is not None:
                self._inject_uik_css(page_ui_kit.UI_KIT_CSS)
                self.ctx.ui_stats["ui_components_rendered"] += 1
                return html
        return None

    def _inject_uik_css(self, css_text):
        if not getattr(self.ctx, "_uik_css_injected", False):
            self.ctx.extra_css.append(css_text)
            setattr(self.ctx, "_uik_css_injected", True)

    def _load_vue_info(self, rel):
        if rel in self._vue_cache:
            return self._vue_cache[rel]
        _p, full = _read_file(self.root, rel, "子组件源码")
        u = _ensure_ctx(self.ctx)
        warns_before = len(u.style_warnings)
        tpl, styles = _extract_vue(full, rel, ignore_style=False, warnings=u.style_warnings)
        info = {
            "text": full,
            "template_nodes": parse_html_fragment(tpl),
            "styles": styles,
            "props": _parse_vue_prop_defaults(full),
            "state": _extract_vue_local_state(full),
            "comp_map": _build_vue_comp_map(full, rel, self.root),
            "tpl_lines": (1, max(1, full.count("\n"))),
        }
        self._vue_cache[rel] = info
        return info

    def _render_vue_child(self, el, scope, entry):
        rel = entry["file"]
        tag_name = el.tag
        if self._child_depth >= 4 or self._child_count >= 200:
            self._note_unresolved(tag_name, "超过子组件展开深度(4)/实例上限(200)，已保留插槽内容")
            return self.render_nodes(el.children, scope)
        if rel in self._child_stack:
            self._note_unresolved(tag_name, "子组件循环引用已截断")
            return self.render_nodes(el.children, scope)

        try:
            info = self._load_vue_info(rel)
        except SourceHtmlError as e:
            self._note_unresolved(tag_name, "读取子组件失败：%s" % e)
            return self.render_nodes(el.children, scope)

        # 登记子组件源码到证据列表（去重）
        extra_sources = getattr(self.ctx, "extra_sources", None)
        if extra_sources is None:
            extra_sources = []
            setattr(self.ctx, "extra_sources", extra_sources)
        if not any(s.get("file") == rel for s in extra_sources):
            n_lines = max(1, len(info["text"].splitlines()))
            extra_sources.append({"file": rel, "lines": "1-%d" % n_lines, "role": "component"})
            self.ctx.source_parts.append({"file": rel, "lines": "1-%d" % n_lines, "part": "component",
                                          "kind": "vue", "title": tag_name, "css": bool(info["styles"])})

        if rel not in self._child_css_added:
            self._add_style_list(info["styles"], rel)
            self._child_css_added.add(rel)

        child_scope = dict(info["state"])
        for pk, pv in info["props"].items():
            child_scope[pk] = pv
        parent_cls, parent_sty = self._fill_props_from_attrs(el, scope, child_scope, extra_skip=("class", "style"))

        self._child_depth += 1
        self._child_count += 1
        self._child_stack.append(rel)
        self._slot_stack.append((el.children, dict(scope, __base_rel__=self.base_rel, __where__=self.where)))
        saved_base, saved_where = self.base_rel, self.where
        saved_comp_map = self.comp_map
        self.comp_map = info.get("comp_map") or {}
        self.base_rel = rel
        self.where = "%s (child of %s)" % (rel, saved_where)
        try:
            frag = self.render_nodes(info["template_nodes"], child_scope)
            if parent_cls or parent_sty:
                frag = '<div class="src-child %s" style="%s">%s</div>' % (
                    _esc(parent_cls), _esc(convert_rpx(parent_sty, self.vp_w)), frag)
            u = _ensure_ctx(self.ctx)
            u.ui_stats["child_components_expanded"] += 1
            return frag
        except SourceHtmlError as e:
            self._note_unresolved(tag_name, "子组件含无法静态化表达式（可在 data 预计算或改用 blocks）：%s" % str(e)[:120])
            return self.render_nodes(el.children, scope)
        finally:
            self.comp_map = saved_comp_map
            self.base_rel, self.where = saved_base, saved_where
            self._slot_stack.pop()
            self._child_stack.pop()
            self._child_depth -= 1

    def _fill_props_from_attrs(self, el, scope, target_scope, extra_skip=()):
        extra_skip_l = {s.lower() for s in extra_skip}
        parent_cls, parent_sty = "", ""
        for k, v in el.attrs:
            ks = str(k).lower()
            if ks in extra_skip_l:
                if ks == "class":
                    if isinstance(v, ExprNode):
                        parent_cls = _class_str(eval_expr(v.code, scope, "class"))
                    else:
                        parent_cls = self._interp_plain(v or "", scope, "class", tolerant=True) if "{{" in str(v) else str(v or "")
                elif ks == "style":
                    if isinstance(v, ExprNode):
                        parent_sty = _style_str(eval_expr(v.code, scope, "style"))
                    else:
                        parent_sty = self.interp(v or "", scope, "style", register=False)
                continue
            if ks.startswith(("v-if", "v-else", "v-show", "v-for", "v-on", "@", "v-cloak", "v-once", "ref", "key", "slot", "#")):
                continue
            if ks == "v-model" or ks.startswith("v-model:"):
                real = "value" if ks == "v-model" else ks.split(":", 1)[1]
                val = self._attr_val(scope, real, v, bound=True)
                self._set_prop_key(target_scope, real, val)
                continue
            if ks.startswith("v-bind:") or ks.startswith(":"):
                real = ks.split(":", 1)[1]
                val = self._attr_val(scope, real, v, bound=True)
                self._set_prop_key(target_scope, real, val)
                continue
            if ks.startswith("v-"):
                continue
            val = self._attr_val(scope, ks, v)
            self._set_prop_key(target_scope, ks, val)
        return parent_cls, parent_sty

    def _attr_val(self, scope, name, raw, bound=False):
        """求值属性值。bound=True（:prop / v-bind / v-model）时即使 parser 给的是 str 也按 JS 表达式求值。"""
        if isinstance(raw, ExprNode):
            return eval_expr(raw.code, scope, "prop:" + name)
        s = "" if raw is None else str(raw)
        if bound:
            code = s.strip()
            if "{{" in code and code.startswith("{{"):
                code = self._strip_mustache(code)
            try:
                return eval_expr(code, scope, "prop:" + name)
            except SourceHtmlError:
                pass
        if "{{" in s:
            return self._interp_plain(s, scope, name, tolerant=True)
        return s

    def _set_prop_key(self, target_scope, prop_name, val):
        target_scope[prop_name] = val
        camel = prop_name.split("-")[0] + "".join(p[:1].upper() + p[1:] for p in prop_name.split("-")[1:] if p)
        target_scope[camel] = val
        norm = "".join(ch for ch in prop_name.lower() if ch.isalnum())
        target_scope.setdefault("__norm__" + norm, val)
        # 若目标作用域已有同规范化键名（如子组件 props 声明了驼峰名），同步更新该键
        for existing in list(target_scope.keys()):
            if not existing.startswith("__") and "".join(ch for ch in existing.lower() if ch.isalnum()) == norm:
                target_scope[existing] = val

    def _render_jsx_child_func(self, el, scope, spec):
        if self._child_depth >= 4 or self._child_count >= 200:
            self._note_unresolved(el.tag, "JSX 子组件超过展开深度/实例上限")
            return self.render_nodes(el.children, scope)
        params_s, body_el = spec
        props = {}
        for k, v in el.attrs:
            ks = str(k)
            if ks in ("key", "ref"):
                continue
            if ks.startswith("on"):
                continue
            props[ks] = eval_expr(v.code, scope, "JSX prop") if isinstance(v, ExprNode) else _val_str(v)
        children_html = self.render_nodes(el.children, scope)
        child_scope = dict(scope)
        props_names = [p.strip() for p in _split_all_top(_strip_parens(params_s), ",") if p.strip()]
        if props_names and not props_names[0].startswith("{"):
            pname = props_names[0].split("=")[0].strip()
            props_d = dict(props)
            props_d["children"] = HtmlRaw(children_html)
            child_scope[pname] = props_d
        else:
            # 解构参数 ({ title, count = 0 }) 或 { title, count = 0 }
            inner_p = _strip_parens(params_s).strip()
            if inner_p.startswith("{") and inner_p.endswith("}"):
                inner_p = inner_p[1:-1]
            for item_s in _split_all_top(inner_p, ","):
                item_s = item_s.strip()
                if not item_s:
                    continue
                key = item_s.split("=")[0].strip()
                dv = None
                if "=" in item_s:
                    default_code = item_s.split("=", 1)[1].strip()
                    try:
                        dv = eval_expr(default_code, scope, "JSX 默认参数")
                    except SourceHtmlError:
                        dv = default_code.strip("'\"")
                if ":" in item_s and not item_s.startswith("..."):
                    alias = item_s.split(":")[-1].split("=")[0].strip()
                    child_scope[alias] = props.get(key) if props.get(key) is not None else dv
                elif key and not key.startswith("..."):
                    child_scope[key] = props.get(key) if props.get(key) is not None else dv
        child_scope["children"] = HtmlRaw(children_html)
        child_scope["__children_html__"] = HtmlRaw(children_html)
        self._child_depth += 1
        self._child_count += 1
        try:
            return self.render_el(body_el, child_scope)
        except SourceHtmlError as e:
            self._note_unresolved(el.tag, "JSX 子组件无法完全静态化：%s" % str(e)[:100])
            return children_html
        finally:
            self._child_depth -= 1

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
        if not is_img and el.tag not in UNWRAP_TAGS:
            custom = self._render_ui_or_child(el, scope)
            if custom is not None:
                return custom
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
            if isinstance(v, HtmlRaw):
                return str(v)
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


def _extract_vue_script(full):
    m = re.search(r"(?is)<script\b([^>]*)>(.*?)</script\s*>", full or "")
    return m.group(2) if m else ""


def _parse_js_literal(expr):
    """把简单 JS 字面量（字符串/数字/布尔/null/数组/纯字面量对象）转成 Python 值。"""
    s = str(expr or "").strip().rstrip(",").strip()
    if not s:
        return ""
    s = re.sub(r"\bundefined\b", "null", s)
    s = re.sub(r"([{,])\s*([A-Za-z_$][\w-]*)\s*:", r"\1 '\2':", s)
    return ast.literal_eval(_to_py(s))


def _parse_vue_prop_defaults(script_text):
    """读取 props 声明里的默认值与已声明 prop 名（对象形式或数组形式）。"""
    defaults = {}
    m = re.search(r"(?:props\s*:\s*|defineProps\s*\(\s*)\{", script_text or "")
    if m:
        end = _matching_brace(script_text, m.end() - 1)
        if end > m.end():
            body = script_text[m.end():end]
            # 顶层逗号切分每个 prop 项
            for item in _split_all_top(body, ","):
                if ":" not in item:
                    continue
                key, spec = item.split(":", 1)
                key = key.strip().strip("'\"").lstrip("_")
                spec = spec.strip()
                if not key:
                    continue
                val = ""
                dm = re.search(r"\bdefault\s*:\s*(.+)$", spec, re.S)
                raw_def = dm.group(1).strip() if dm else None
                if raw_def is None and re.match(r"^(?:String|Number|Boolean|Array|Object)$", spec):
                    val = False if spec == "Boolean" else ("0" if spec == "Number" and False else "")
                    if spec in ("Number", "String"):
                        val = ""  # 默认空字符串，避免布尔数字混淆
                    elif spec == "Array":
                        val = []
                    elif spec == "Object":
                        val = {}
                if raw_def is not None:
                    raw_def = raw_def.strip().rstrip(",").strip()
                    if raw_def in ("true", "false"):
                        val = raw_def == "true"
                    else:
                        try:
                            val = _parse_js_literal(raw_def)
                        except Exception:  # noqa: BLE001
                            val = ""
                defaults[key] = val
            return defaults
    ma = re.search(r"(?:props\s*:\s*|defineProps\s*\(\s*)\[([^\]]*)\]", script_text or "")
    if ma:
        for k in re.findall(r"['\"]([^'\"]+)['\"]", ma.group(1)):
            defaults[k] = ""
    return defaults


def _extract_vue_local_state(full_text):
    """提取子组件自身 data() 与 script setup 里 ref/reactive/常量字面量初值，避免子组件内部变量缺失。"""
    script = _extract_vue_script(full_text)
    state = {}
    # Options API: data() { return { ... } } 或 data: { ... }
    m = re.search(r"\bdata\s*\(\s*\)\s*\{\s*(?:[\w\s]+:\s*[^;]+;\s*)*return\s*\{", script) or \
        re.search(r"\bdata\s*:\s*\{", script)
    if m:
        open_idx = m.end() - 1
        end = _matching_brace(script, open_idx)
        if end > open_idx:
            body = script[open_idx + 1:end]
            for item in _split_all_top(body, ","):
                if ":" not in item:
                    continue
                k, v = item.split(":", 1)
                k = k.strip().strip("'\"")
                v = v.strip()
                if not re.match(r"^[A-Za-z_$][\w$]*$", k):
                    continue
                try:
                    state[k] = _parse_js_literal(v)
                except Exception:  # noqa: BLE001 —— 函数/复杂表达式留给未解析兜底
                    continue
    # script setup / 普通 <script>: const x = ref(...) / reactive(...) / 字面量
    for cm in re.finditer(r"\bconst\s+([A-Za-z_$][\w$]*)\s*=\s*(?:ref|shallowRef)\s*\((.*?)\)\s*;?", script, re.S):
        try:
            state[cm.group(1)] = _parse_js_literal(cm.group(2))
        except Exception:  # noqa: BLE001
            continue
    for cm in re.finditer(r"\bconst\s+([A-Za-z_$][\w$]*)\s*=\s*reactive\s*\((\{.*?\})\s*\)\s*;?", script, re.S):
        try:
            state[cm.group(1)] = _parse_js_literal(cm.group(2))
        except Exception:  # noqa: BLE001
            continue
    for cm in re.finditer(r"\bconst\s+([A-Za-z_$][\w$]*)\s*=\s*(\[[^\n;]*\]|\{[^{};]*\}|'[^'\n]*'|\"[^\"\n]*\"|\d+(?:\.\d+)?|true|false|null)\s*(?:;|$|\n)", script):
        k, v = cm.group(1), cm.group(2).strip()
        if k in ("props", "emit") or v.startswith("{") and "=>" in v:
            continue
        try:
            state.setdefault(k, _parse_js_literal(v))
        except Exception:  # noqa: BLE001
            continue
    return state


def _to_kebab(name):
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1-\2", str(name or ""))
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", s)
    return s.replace("_", "-").lower()


def _resolve_module_file(root, base_rel, spec):
    s = (spec or "").strip()
    if not s or s.startswith(("http://", "https://", "//")):
        return None
    root = Path(root)
    cands = []
    if s.startswith("@/") or s.startswith("~@/"):
        rest = s.split("@/", 1)[1]
        cands.extend(["src/" + rest, rest])
    elif s.startswith("~/"):
        cands.append(s[2:])
    elif s.startswith("./") or s.startswith("../"):
        base_dir = os.path.dirname(str(base_rel))
        cands.append(os.path.normpath(os.path.join(base_dir, s)).replace(os.sep, "/"))
    else:
        # 裸导入只考虑指向 src/ 内部的别名目录（如 @views/ 或 components/），其余视为第三方包跳过
        if s.startswith(("src/", "components/", "views/", "pages/")):
            cands.append(s)
    exts = [".vue", ".jsx", ".tsx", ".js", ".ts"] if not os.path.splitext(cands[0])[1] else [""] if cands else []
    for c in cands:
        for ext in exts:
            rel = c + ext
            if (root / rel).is_file():
                return rel
            idx_rel = (c.rstrip("/") + "/index" + ext)
            if ext in (".vue", ".jsx", ".tsx") and (root / idx_rel).is_file():
                return idx_rel
    return None


def _build_vue_comp_map(full_text, current_rel, root):
    script = _extract_vue_script(full_text)
    imports = {}
    for m in re.finditer(r"\bimport\s+([A-Za-z_$][\w$]*)\s+from\s+['\"]([^'\"]+)['\"]", script or ""):
        local_name, spec = m.group(1), m.group(2)
        if local_name in ("Vue", "React"):
            continue
        rel = _resolve_module_file(root, current_rel, spec)
        if rel and rel.endswith(".vue"):
            imports[local_name] = rel
    cmap = {}
    for local_name, rel in imports.items():
        for key in (local_name.lower(), _to_kebab(local_name)):
            cmap.setdefault(key, {"type": "vue", "file": rel, "name": local_name})
    # components: { Foo, Bar: FooBar } 注册名覆盖/补充
    cm = re.search(r"\bcomponents\s*:\s*\{([^}]*)\}", script or "")
    if cm:
        for item in _split_all_top(cm.group(1), ","):
            if not item:
                continue
            parts = item.split(":")
            key_name = parts[0].strip().strip("'\"")
            local_name = parts[-1].strip()
            if local_name in imports and key_name:
                cmap[key_name.lower()] = {"type": "vue", "file": imports[local_name], "name": local_name}
                cmap[_to_kebab(key_name)] = {"type": "vue", "file": imports[local_name], "name": local_name}
    # script setup 无需 components 声明，上面的 import 映射已直接生效
    return cmap


def _extract_page_jsx(text, full_text, a, b, jsx_funcs):
    """定位页面 JSX：优先默认导出组件的 JSX，避免多组件文件抓到首个子组件的 return。"""
    ft = full_text or ""
    m_def = re.search(r"\bexport\s+default\s+(?:function\s+)?([A-Z][\w$]*)", ft)
    if m_def:
        nm = m_def.group(1)
        # export default function Name 的起点行在选区内，或 export default Name 的函数定义在选区内
        pos = m_def.start()
        fm = re.search(r"(?:function\s+%s\b|const\s+%s\s*=)" % (re.escape(nm), re.escape(nm)), ft)
        if fm:
            pos = fm.start()
        line_no = ft.count("\n", 0, pos) + 1
        if a <= line_no <= b and nm in jsx_funcs:
            return jsx_funcs[nm][1]
    return extract_jsx_source(text)


def _extract_jsx_local_funcs(text):
    """提取同文件函数组件：function Foo(props){ return (<JSX/>); } 或 const Foo = (...) => (<JSX/>)。"""
    funcs = {}
    for m in re.finditer(r"\bfunction\s+([A-Z][\w$]*)\s*\(([^)]*)\)\s*\{", text or ""):
        name, params = m.group(1), m.group(2)
        tail = text[m.end():m.end() + 4000]
        rm = re.search(r"\breturn\s*\(?\s*(<)", tail)
        if rm:
            lt = m.end() + rm.start(1)
            try:
                el, _end = parse_jsx(text, lt)
                funcs[name] = (params, el)
            except Exception:  # noqa: BLE001
                continue
    for m in re.finditer(r"\bconst\s+([A-Z][\w$]*)\s*=\s*(?:function\s*)?\(([^)]*)\)\s*=>\s*\(?(?=\s*<)", text or ""):
        name, params = m.group(1), m.group(2)
        lt = text.find("<", m.end(), m.end() + 60)
        if lt < 0:
            continue
        try:
            el, _end = parse_jsx(text, lt)
            funcs.setdefault(name, (params, el))
        except Exception:  # noqa: BLE001
            continue
    return funcs


class HtmlRaw(str):
    """标记已经渲染好的 HTML 字符串，在 JSX {} 子节点里直接输出不再转义。"""


def _ensure_ctx(ctx):
    """给 page_replica.Ctx 或测试里的自定义 ctx 补齐保真统计字段。"""
    if not hasattr(ctx, "unresolved_components") or ctx.unresolved_components is None:
        ctx.unresolved_components = []
    if not hasattr(ctx, "style_warnings") or ctx.style_warnings is None:
        ctx.style_warnings = []
    if not hasattr(ctx, "local_bg_images_inlined"):
        ctx.local_bg_images_inlined = 0
    if not hasattr(ctx, "ui_stats") or ctx.ui_stats is None:
        ctx.ui_stats = {"ui_components_rendered": 0, "child_components_expanded": 0}
    if not hasattr(ctx, "extra_sources") or ctx.extra_sources is None:
        ctx.extra_sources = []
    return ctx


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


def _extract_vue(text, where, ignore_style=False, warnings=None):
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
        lname = (lang.group(1).lower() if lang else "")
        if lname in ("scss", "less"):
            body = compile_style_subset(body, warnings=warnings)
        elif lname in ("sass", "stylus"):
            # 缩进式预处理器无法直接展开：跳过该样式块并记录告警，不拖垮整页
            if warnings is not None:
                warnings.append("%s 的 <style lang=%s> 为缩进语法未展开，建议补 css_from 或局部 blocks" % (where, lname))
            continue
        elif lname not in ("css", ""):
            body = compile_style_subset(body, warnings=warnings)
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
    u = _ensure_ctx(ctx)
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
    # [(css_text, base_rel_for_url)]
    css_list = []
    title = ""
    where = "%s:%d-%d" % (rel, a, b)
    if ext == ".vue":
        template, styles = _extract_vue(text, where, ignore_style=ignore_style, warnings=ctx.style_warnings)
        css_list = [(s, str(rel)) for s in styles]
    elif ext == ".wxml":
        template = text
        if not ignore_style:
            stem = os.path.splitext(str(rel))[0]
            sib = stem + ".wxss"
            if (Path(root) / sib).is_file():
                _p, wxss = _read_file(root, sib, "WXSS 样式")
                css_list.append((wxss, sib))
    elif ext in (".html", ".htm"):
        template, styles, title = _extract_html(text, root, rel)
        css_list = [(s, str(rel)) for s in styles]
        part = "body"
    elif ext in (".jsx", ".tsx"):
        template = None
    else:
        _fail("source_html 暂不支持这种源码：%s（支持 .vue/.wxml/.html/.htm/.jsx/.tsx）" % rel)

    for css_rel in block.get("css_from") or []:
        css_rel = str(css_rel)
        # ignore_style 只忽略页面自带样式，显式指定的 css_from 仍然加载
        p_css = Path(css_rel) if os.path.isabs(css_rel) else (Path(root) / css_rel)
        if p_css.is_file() and p_css.stat().st_size > 1_500_000:
            u.style_warnings.append("css_from 文件超过 1.5MB 已跳过：%s" % css_rel)
            continue
        _p, css_txt = _read_file(root, css_rel, "CSS")
        css_list.append((css_txt, css_rel))

    renderer = Renderer(ctx, root, vp_w, platform, where=where, base_rel=str(rel))
    if ext == ".vue":
        script_full = _extract_vue_script(full)
        renderer.comp_map = _build_vue_comp_map(full, str(rel), root)
        # 若父页面 scope 有 props 之外的对象，也能通过 data 预计算传入子组件
    if ext in (".jsx", ".tsx"):
        renderer.jsx_funcs = _extract_jsx_local_funcs(full)
        el = _extract_page_jsx(text, full, a, b, renderer.jsx_funcs)
        frag = renderer.render_el(el, data)
    else:
        nodes = parse_html_fragment(template)
        frag = renderer.render_nodes(nodes, data)

    # 页面 CSS 放在内置 UI 组件样式之前：页面自定义规则可覆盖默认外观
    if css_list and (not ignore_style or block.get("css_from")):
        page_css = []
        for txt, base_rel in css_list:
            css = sanitize_css(txt, vp_w, platform, url_resolver=renderer._css_url_resolver(base_rel))
            if css:
                page_css.append(css)
        if page_css:
            ctx.extra_css.extend(page_css)
    if getattr(ctx, "_uik_css_injected", False):
        # UI_KIT_CSS 原本在渲染中途被 append 到 extra_css 末尾；这里将其挪到页面 CSS 之前，让页面样式优先生效
        import page_ui_kit
        try:
            ctx.extra_css.remove(page_ui_kit.UI_KIT_CSS)
        except ValueError:
            pass
        ctx.extra_css.insert(0, page_ui_kit.UI_KIT_CSS)
    ctx.source_parts.append({"file": str(rel), "lines": "%d-%d" % (a, b), "part": part,
                             "kind": ext.lstrip("."), "title": title,
                             "css": bool(css_list) and not ignore_style})
    cls = "src-page src-" + platform
    return '<div class="%s">%s</div>' % (cls, frag)