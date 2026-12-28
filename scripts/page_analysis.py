#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""前端页面静态解剖：从页面源码提取组件结构、数据字段、事件→handler 链路、生命周期、路由与接口。

只做静态文本解析（不执行 JS、不装依赖、不联网），所有记录带 file:line 证据；
解析不了的内容写进 unresolved，禁止猜测。

用法：
  python3 page_analysis.py scan --root <工程根> --pages plan/pages.json --out plan/page-analysis.json
  python3 page_analysis.py report --pages plan/pages.json --analysis plan/page-analysis.json --out 解读笔记/页面解剖总览.md
  python3 page_analysis.py check --pages plan/pages.json --analysis plan/page-analysis.json
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

SCHEMA = "page-analysis/v1"
ASPECTS = ("appearance", "component", "data", "interaction", "lifecycle", "gap", "contract")
LIFECYCLE_WXML = ("onLoad", "onShow", "onReady", "onHide", "onUnload", "onPullDownRefresh",
                  "onReachBottom", "onShareAppMessage", "onShareTimeline", "onTabItemTap", "onPageScroll")
LIFECYCLE_VUE = ("created", "mounted", "updated", "activated", "deactivated", "beforeDestroy", "beforeUnmount", "unmounted")
LIFECYCLE_REACT = ("useEffect", "useLayoutEffect", "componentDidMount", "componentDidUpdate", "componentWillUnmount")
PAGE_SOURCE_EXT = (".wxml", ".vue", ".jsx", ".tsx", ".html", ".htm")
SCRIPT_EXT = (".js", ".ts")


class AnalysisError(Exception):
    pass


def _fail(msg):
    raise AnalysisError(msg)


def _read(path):
    return Path(path).read_text(encoding="utf-8", errors="replace")


def _line_index(text):
    starts = [0]
    for m in re.finditer("\n", text):
        starts.append(m.end())
    return starts


def _line_of(starts, offset):
    import bisect
    return bisect.bisect_right(starts, offset)


def _clip(s, n=80):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- 括号匹配 / 注释字符串遮罩
def _mask_js(text):
    """把 JS 字符串/注释/模板字符串内容替换成空格（保留换行与长度），便于括号匹配与关键字搜索。"""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in ("'", '"', "`"):
            q = c
            i += 1
            while i < n:
                if text[i] == "\\":
                    out[i] = " "
                    if i + 1 < n:
                        out[i + 1] = " "
                    i += 2
                    continue
                if text[i] == q:
                    break
                if text[i] != "\n":
                    out[i] = " "
                i += 1
            i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                out[i] = " "
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            out[i] = out[i + 1] = " "
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] != "\n":
                    out[i] = " "
                i += 1
            if i + 1 < n:
                out[i] = out[i + 1] = " "
                i += 2
            continue
        i += 1
    return "".join(out)


def _match_brace(masked, open_pos, op="{", cl="}"):
    """从 open_pos（指向开括号）找匹配闭括号；返回闭括号下标，失败返回 -1。"""
    depth = 0
    i = open_pos
    n = len(masked)
    while i < n:
        c = masked[i]
        if c == op:
            depth += 1
        elif c == cl:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _top_level_keys(masked, open_pos, close_pos):
    """解析对象字面量顶层键：返回 [(key, value_start, value_end)]。"""
    res = []
    i = open_pos + 1
    depth = 0
    seg_start = i
    segments = []
    while i < close_pos:
        c = masked[i]
        if c in "{[(":
            depth += 1
        elif c in "}])":
            depth -= 1
        elif c == "," and depth == 0:
            segments.append((seg_start, i))
            seg_start = i + 1
        i += 1
    segments.append((seg_start, close_pos))
    for a, b in segments:
        raw = masked[a:b]
        m = re.match(r"\s*(?:async\s+)?['\"]?([A-Za-z_$][\w$-]*)['\"]?\s*:", raw)
        if not m:
            continue
        key = m.group(1)
        vstart = a + m.end()
        while vstart < b and masked[vstart].isspace():
            vstart += 1
        res.append((key, vstart, b))
    return res


def _find_fn_body(text, masked, name, starts):
    """在 JS 文本中定位函数/方法定义体，返回 (start_line, end_line, body_start, body_end) 或 None。"""
    esc = re.escape(name)
    patterns = [
        r"(?m)^[ \t]*(?:async[ \t]+)?%s[ \t]*\([^)]*\)[ \t]*\{" % esc,
        r"(?m)^[ \t]*%s[ \t]*:[ \t]*(?:async[ \t]+)?function[ \t]*\([^)]*\)[ \t]*\{" % esc,
        r"(?m)^[ \t]*%s[ \t]*:[ \t]*(?:async[ \t]*)?\([^)]*\)[ \t]*=>[ \t]*\{" % esc,
        r"(?m)^[ \t]*%s[ \t]*=[ \t]*(?:async[ \t]*)?(?:function[ \t]*)?\([^)]*\)[ \t]*=>[ \t]*\{" % esc,
        r"(?m)^[ \t]*(?:async[ \t]+)?%s[ \t]*\([^)]*\)[ \t]*=>[ \t]*\{" % esc,
    ]
    for pat in patterns:
        m = re.search(pat, masked)
        if not m:
            continue
        brace = masked.find("{", m.start(), m.end())
        if brace < 0:
            continue
        end = _match_brace(masked, brace)
        if end < 0:
            continue
        return (_line_of(starts, m.start()), _line_of(starts, end), m.start(), end)
    return None


# --------------------------------------------------------------------------- 模板解析（WXML / HTML / Vue template）
class _TemplateParser(HTMLParser):
    def __init__(self, base_line=1, platform="miniprogram"):
        super().__init__(convert_charrefs=True)
        self.base_line = base_line
        self.platform = platform
        self.nodes = []          # 组件/节点树
        self.stack = []
        self.events = []         # 模板事件绑定
        self.bindings = []       # {{ }} 表达式
        self.texts = []

    def _line(self):
        ln, _col = self.getpos()
        return ln + self.base_line - 1

    def _attrs(self, attrs):
        return dict(attrs)

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, self_closing=False)

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, self_closing=True)

    def _start(self, tag, attrs, self_closing):
        tag_l = tag.lower() if self.platform != "jsx" else tag
        attr_map = {k: (v if v is not None else "") for k, v in attrs}
        cls = attr_map.get("class") or attr_map.get("className") or ""
        node = {
            "tag": tag,
            "class": _clip(cls, 80),
            "id": attr_map.get("id", ""),
            "line": self._line(),
            "depth": len(self.stack),
            "parent": self.stack[-1]["class"] or self.stack[-1]["tag"] if self.stack else "",
            "repeat": "",
            "conditional": "",
            "event_attrs": [],
            "children_count": 0,
        }
        for k, v in attr_map.items():
            kl = k.lower()
            if kl in ("wx:for", "v-for"):
                node["repeat"] = _clip(k + "=" + v, 80)
            if kl in ("wx:if", "wx:elif", "wx:else", "v-if", "v-else-if", "v-else", "v-show", "hidden"):
                node["conditional"] = (node["conditional"] + " " + k + "=" + v).strip()
            ev = self._event_of(kl, v, node)
            if ev:
                self.events.append(ev)
                node["event_attrs"].append(ev["event"] + ":" + ev["handler"])
            for m in re.finditer(r"\{\{(.*?)\}\}", v, re.S):
                self.bindings.append({"expr": _clip(m.group(1), 120), "attr": k, "tag": tag, "line": self._line()})
            if self.platform == "vue" and kl == "v-model":
                self.bindings.append({"expr": _clip(v, 120), "attr": "model", "tag": tag, "line": self._line()})
        if self.stack:
            self.stack[-1]["children_count"] += 1
        self.nodes.append(node)
        if not self_closing and tag_l not in ("img", "image", "input", "br", "hr", "meta", "link", "source", "area", "base", "col", "embed", "param", "track", "wbr"):
            self.stack.append(node)

    def _event_of(self, k, v, node):
        # WXML: bindtap / bind:tap / catchtap / capture-bind:tap
        if self.platform == "miniprogram":
            m = re.match(r"^(?:capture-)?(?:bind|catch|mut-bind)[:\-]?([a-z]+)$", k)
            if m:
                return {"event": m.group(1), "handler": _clip(v, 60), "tag": node["tag"],
                        "element": _selector(node["tag"], node["class"]), "line": node["line"]}
            return None
        # Vue: @click / v-on:click / v-model
        if self.platform == "vue":
            if k.startswith("@") or k.startswith("v-on:"):
                ev = k[1:] if k.startswith("@") else k.split(":", 1)[1]
                return {"event": ev.split(".")[0], "handler": _clip(v, 60), "tag": node["tag"],
                        "element": _selector(node["tag"], node["class"]), "line": node["line"]}
            if k == "v-model":
                return {"event": "model", "handler": _clip(v, 60), "tag": node["tag"],
                        "element": _selector(node["tag"], node["class"]), "line": node["line"]}
            return None
        # 静态 HTML / JSX: onclick / onClick / onChange
        if k.startswith("on") and len(k) > 2:
            return {"event": k.lower(), "handler": _clip(v, 60), "tag": node["tag"],
                    "element": _selector(node["tag"], node["class"]), "line": node["line"]}
        return None

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1]["tag"].lower() == tag.lower():
            self.stack.pop()

    def handle_data(self, data):
        t = data.strip()
        if not t:
            return
        for m in re.finditer(r"\{\{(.*?)\}\}", data, re.S):
            self.bindings.append({"expr": _clip(m.group(1), 120), "attr": "text", "tag": self.stack[-1]["tag"] if self.stack else "",
                                  "line": self._line()})
        if len(t) <= 120:
            self.texts.append(t)


def _selector(tag, cls):
    c = (cls or "").split()
    return tag + (("." + ".".join(c[:2])) if c else "")


def _parse_template(text, platform, base_line=1):
    p = _TemplateParser(base_line=base_line, platform=platform)
    try:
        p.feed(text)
        p.close()
    except Exception:
        pass
    return p


def _extract_vue_parts(src):
    """返回 (template_text, template_base_line, script_text, script_base_line)。"""
    m = re.search(r"(?is)<template[^>]*>(.*)</template>", src)
    tpl, tpl_line = ("", 1)
    if m:
        tpl = m.group(1)
        tpl_line = src[:m.start(1)].count("\n") + 1
    sm = re.search(r"(?is)<script[^>]*>(.*?)</script>", src)
    script, sline = ("", 1)
    if sm:
        script = sm.group(1)
        sline = src[:sm.start(1)].count("\n") + 1
    return tpl, tpl_line, script, sline


# --------------------------------------------------------------------------- 各平台脚本分析
def _extract_data_block(script, masked, starts, style):
    """提取页面 data 字段 [{name, default, line}]。"""
    keys = []
    patterns = []
    if style == "wxml":
        patterns = [r"(?m)^[ \t]*data[ \t]*:[ \t]*\{", r"(?m)^[ \t]*properties[ \t]*:[ \t]*\{"]
    elif style == "vue":
        patterns = [r"(?m)^[ \t]*data[ \t]*\([ \t]*\)[ \t]*\{", r"(?m)^[ \t]*data[ \t]*:[ \t]*function[ \t]*\([ \t]*\)[ \t]*\{"]
    else:
        patterns = [r"(?m)^[ \t]*const[ \t]+[A-Za-z_$][\w$]*[ \t]*=[ \t]*\{", r"(?m)^[ \t]*data[ \t]*:[ \t]*\{"]
    for pat in patterns:
        m = re.search(pat, masked)
        if not m:
            continue
        brace = masked.find("{", m.start(), m.end())
        if brace < 0:
            continue
        # Vue data(){ return { ... } }：取 return 后的对象
        if style == "vue" and "(" in m.group(0):
            r = re.search(r"return[ \t]*\{", masked[brace:])
            if r:
                brace = brace + r.end() - 1
        end = _match_brace(masked, brace)
        if end < 0:
            continue
        # 判断是否嵌套在 Page({ data.. })；顶层 data 即页面数据
        for key, vs, ve in _top_level_keys(masked, brace, end):
            default = _clip(script[vs:ve], 60)
            keys.append({"name": key, "default": default, "line": _line_of(starts, vs)})
        if keys:
            break
    # 过滤函数定义误入（Vue methods 不在 data 中，无需额外处理）
    return keys


def _extract_effects(script, masked, body_start, body_end, starts, deps):
    body = masked[body_start:body_end + 1]
    real = script[body_start:body_end + 1]
    effects = {}
    # setData 键
    set_keys = []
    for m in re.finditer(r"setData\s*\(\s*\{", masked[body_start:body_end + 1]):
        abs_p = body_start + m.end() - 1  # 指向 setData({ 的左花括号
        close = _match_brace(masked, abs_p)
        if close < 0 or close > body_end:
            continue
        for k, _a, _b in _top_level_keys(masked, abs_p, close):
            set_keys.append(k)
    if set_keys:
        effects["set_data"] = list(dict.fromkeys(set_keys))
    # 导航
    nav = []
    navpat = (r"(?:wx|uni)\.(navigateTo|redirectTo|switchTab|reLaunch|navigateBack)\s*\(\s*\{?([^)]{0,160})"
              r"|(?:this\.)?\$router\.(push|replace|go)\s*\(([^)]{0,160})")
    for m in re.finditer(navpat, real):
        api_name = m.group(1) or ("vue-router." + m.group(3))
        seg = m.group(2) if m.group(2) is not None else m.group(4)
        u = re.search(r"url\s*[=:]\s*['\"`]([^'\"`]+)", seg) or re.search(r"['\"`]([^'\"`]*(?:/|\.\.)[^'\"`]*)['\"`]", seg)
        target = u.group(1) if u else _clip(seg, 80)
        nav.append({"api": api_name, "target": target, "line": _line_of(starts, body_start + m.start())})
    if nav:
        effects["navigate"] = nav
    # 接口
    apis = []
    for m in re.finditer(r"(?:(wx|uni)\.request|request\s*\(|axios\.(get|post|put|delete)|fetch\s*\(|\.post\s*\(|\.get\s*\()", masked[body_start:body_end + 1]):
        seg = real[m.start():min(len(real), m.end() + 260)]
        url = re.search(r"url\s*:\s*['\"`]([^'\"`]+)", seg) or re.search(r"['\"`](/[^'\"`\s]+)['\"`]", seg)
        meth = re.search(r"method\s*:\s*['\"`](\w+)", seg)
        apis.append({"api": m.group(1) or m.group(2) or "request",
                     "method": (meth.group(1).upper() if meth else ("POST" if ".post" in m.group(0) else "GET")),
                     "url": _clip(url.group(1) if url else "（动态或封装调用）", 100),
                     "line": _line_of(starts, body_start + m.start())})
    if apis:
        effects["api"] = apis
    # 界面反馈
    fb = sorted(set(re.findall(r"(wx\.(?:showToast|showModal|showLoading|hideLoading|showActionSheet))", real)))
    if fb:
        effects["feedback"] = fb
    # 调用的内部方法
    calls = sorted(set(re.findall(r"this\.([A-Za-z_$][\w$]*)\s*\(", real)))
    calls = [c for c in calls if c not in ("setData",)]
    if calls:
        effects["calls"] = calls
    # 分支守卫（尽量保守：只取 if 条件行）
    guards = []
    for m in re.finditer(r"\bif\s*\(([^)]{1,100})\)", real):
        guards.append(_clip(m.group(1), 90))
    if guards:
        effects["guards"] = guards[:8]
    return effects


def _find_called_fns(script, masked, starts, names):
    out = []
    for n in names:
        info = _find_fn_body(script, masked, n, starts)
        out.append({"name": n, "defined": bool(info),
                    "lines": ("%d-%d" % (info[0], info[1])) if info else ""})
    return out


def _scan_wxml_json(page_file):
    jp = Path(str(page_file)).with_suffix(".json")
    if not jp.is_file():
        return {}
    try:
        cfg = json.loads(_read(jp))
    except ValueError:
        return {}
    return cfg if isinstance(cfg, dict) else {}


def _global_using_components(root):
    """小程序全局 app.json 的 usingComponents（页面根可能是主包子目录，向上最多找两级）。"""
    cur = Path(root).resolve()
    for d in (cur, cur.parent, cur.parent.parent):
        ap = d / "app.json"
        if not ap.is_file():
            continue
        try:
            cfg = json.loads(_read(ap))
        except ValueError:
            continue
        using = cfg.get("usingComponents")
        if isinstance(using, dict):
            return using
    return {}


def analyze_page(page, root):
    name = page.get("name") or "?"
    sources = page.get("sources") or []
    page_file = None
    for s in sources:
        f = str(s.get("file") or "")
        if f.lower().endswith(PAGE_SOURCE_EXT):
            page_file = f
            break
    if not page_file:
        _fail("[%s] 没有找到可分析的页面源码文件（支持 %s）" % (name, "/".join(PAGE_SOURCE_EXT)))
    src_path = Path(root) / page_file
    if not src_path.is_file():
        _fail("[%s] 页面源码不存在：%s" % (name, src_path))
    src = _read(src_path)
    ext = src_path.suffix.lower()
    platform = page.get("platform") or "web"
    unresolved = []
    evidence = []
    for s in sources:
        f = str(s.get("file") or "")
        if not f:
            continue
        fp = Path(root) / f
        if fp.is_file():
            evidence.append({"file": f, "lines": str(s.get("lines") or ""), "sha256": _sha256(fp)})

    # 模板与脚本
    if ext == ".wxml":
        style = "wxml"
        tpl, tpl_line = src, 1
        js_path = src_path.with_suffix(".js")
        if not js_path.is_file():
            js_path = src_path.with_suffix(".ts")
        script = _read(js_path) if js_path.is_file() else ""
        script_file = str(Path(page_file).with_suffix(js_path.suffix))
        if js_path.is_file() and not any(e["file"] == script_file for e in evidence):
            evidence.append({"file": script_file, "lines": "1-%d" % max(1, len(script.splitlines())),
                             "sha256": _sha256(js_path)})
        script_base_line = 1
    elif ext == ".vue":
        style = "vue"
        tpl, tpl_line, script, script_base_line = _extract_vue_parts(src)
        script_file = page_file
    elif ext in (".jsx", ".tsx"):
        style = "jsx"
        tpl, tpl_line, script, script_base_line = src, 1, src, 1
        script_file = page_file
    else:
        style = "html"
        tpl, tpl_line, script, script_base_line = src, 1, src, 1
        script_file = page_file

    parser = _parse_template(tpl, "miniprogram" if style == "wxml" else ("vue" if style == "vue" else "web"), base_line=tpl_line)
    masked = _mask_js(script)
    starts = _line_index(script)

    # 数据字段
    data_fields = _extract_data_block(script, masked, starts, style)
    if style == "vue":
        # Vue data 在组件内部，可能缩进：回退用非锚点匹配
        if not data_fields:
            m = re.search(r"\bdata\s*\([ \t]*\)[ \t]*\{[^}]*?return[ \t]*\{", masked, re.S)
            if m:
                brace = m.end() - 1
                end = _match_brace(masked, brace)
                if end > 0:
                    for key, vs, ve in _top_level_keys(masked, brace, end):
                        data_fields.append({"name": key, "default": _clip(script[vs:ve], 60),
                                            "line": _line_of(starts, vs)})
    if style == "jsx":
        for m in re.finditer(r"(?:const|let)\s*\[\s*([A-Za-z_$][\w$]*)\s*,\s*([A-Za-z_$][\w$]*)\s*\]\s*=\s*(?:useState|React\.useState)\s*\(", script):
            data_fields.append({"name": m.group(1), "default": _clip(m.group(0), 60),
                                "line": _line_of(starts, m.start())})
        for m in re.finditer(r"this\.state\s*=\s*\{", script):
            brace = m.end() - 1
            end = _match_brace(masked, brace)
            if end > 0:
                for key, vs, ve in _top_level_keys(masked, brace, end):
                    data_fields.append({"name": key, "default": _clip(script[vs:ve], 60),
                                        "line": _line_of(starts, vs)})
    # 模板绑定的字段
    bound_words = {}
    for b in parser.bindings:
        for w in re.findall(r"[A-Za-z_$][\w$]*", b["expr"]):
            bound_words.setdefault(w, set()).add(b["attr"])
    # JS 中 this.data.xxx / setData 引用
    for m in re.finditer(r"(?:this\.data|state)\.([A-Za-z_$][\w$]*)", script):
        bound_words.setdefault(m.group(1), set()).add("script")
    for f in data_fields:
        w = bound_words.get(f["name"], set())
        f["bindings"] = sorted(w)

    # 事件 → handler
    script_lines = script_base_line
    js_for_fn = script
    mjs = masked
    starts_for_fn = _line_index(script)
    events = []
    for ev in parser.events:
        handler_raw = ev["handler"]
        # Vue/JSX 表达式：取函数名或方法调用；动画/内联表达式只记录原文
        hm = re.match(r"([A-Za-z_$][\w$]*)(?:\.[\w$]+)*", handler_raw.strip())
        hname = hm.group(1) if hm else ""
        if handler_raw.strip().startswith("$emit"):
            hname = "$emit"
        info = _find_fn_body(js_for_fn, mjs, hname, starts_for_fn) if hname and style != "html" else None
        if not info and hname and style == "jsx":
            # JSX 内部箭头函数（onClick={() => ...}）不做完整解析
            info = None
        effects = {}
        if info:
            effects = _extract_effects(js_for_fn, mjs, info[2], info[3], starts_for_fn, data_fields)
            chain = []
            for cname in (effects.get("calls") or [])[:8]:
                ci = _find_fn_body(js_for_fn, mjs, cname, starts_for_fn)
                if not ci:
                    continue
                ce = _extract_effects(js_for_fn, mjs, ci[2], ci[3], starts_for_fn, data_fields)
                item = {"name": cname, "lines": "%d-%d" % (ci[0] + script_lines - 1, ci[1] + script_lines - 1)}
                for k in ("api", "navigate", "set_data"):
                    if ce.get(k):
                        item[k] = ce[k]
                if len(item) > 2:
                    chain.append(item)
            if chain:
                effects["call_chain"] = chain
        if not info and hname and not hname.startswith("$") and handler_raw.strip() not in ("true", "false"):
            unresolved.append("事件 %s 的 handler `%s` 未在脚本中静态定位（可能为内联表达式/组件事件/第三方封装）"
                              % (ev["event"], handler_raw))
        entry = {
            "event": ev["event"], "handler": hname or _clip(handler_raw, 60), "raw": _clip(handler_raw, 100),
            "element": ev["element"], "tag": ev["tag"], "template_line": ev["line"],
            "handler_file": script_file if info else "",
            "handler_lines": ("%d-%d" % (info[0] + script_lines - 1, info[1] + script_lines - 1)) if info else "",
            "effects": effects,
            "must_cover": bool(effects.get("api") or effects.get("navigate") or effects.get("set_data")),
        }
        events.append(entry)

    # 生命周期
    hooks = LIFECYCLE_WXML if style == "wxml" else (LIFECYCLE_VUE if style == "vue" else LIFECYCLE_REACT)
    lifecycle = []
    for hk in hooks:
        if style == "react":
            for m in re.finditer(r"\b%s\s*\(" % re.escape(hk), masked):
                lifecycle.append({"hook": hk, "lines": str(_line_of(starts, m.start()) + script_base_line - 1),
                                  "calls": []})
            continue
        info = _find_fn_body(script, masked, hk, starts)
        if info:
            body = script[info[2]:info[3] + 1]
            calls = sorted(set(re.findall(r"(?:this\.|wx\.)?([A-Za-z_$][\w$]*)\s*\(", body)))
            calls = [c for c in calls if c not in ("if", "for", "while", "switch", "return", "function", "setData", "catch", hk)]
            lifecycle.append({"hook": hk, "lines": "%d-%d" % (info[0] + script_base_line - 1, info[1] + script_base_line - 1),
                              "calls": calls[:10]})
    # 路由（全脚本）
    routes = []
    for m in re.finditer(r"(?:wx\.|uni\.)(navigateTo|redirectTo|switchTab|reLaunch|navigateBack)\s*\(\s*\{?([^)]{0,160})", script):
        seg = m.group(2)
        u = re.search(r"url\s*[=:]\s*['\"`]([^'\"`]+)", seg) or re.search(r"['\"`]([^'\"`]*/.*?)['\"`]", seg)
        routes.append({"api": m.group(1), "target": _clip(u.group(1) if u else seg, 100),
                       "line": _line_of(starts, m.start()) + script_base_line - 1})
    for m in re.finditer(r"\$(?:router|route)\.(push|replace|go)\s*\(([^)]{0,120})\)", script):
        routes.append({"api": "vue-router." + m.group(1), "target": _clip(m.group(2), 100),
                       "line": _line_of(starts, m.start()) + script_base_line - 1})
    for m in re.finditer(r"useNavigate\s*\(|navigate\s*\(([^)]{0,100})\)", script):
        routes.append({"api": "router", "target": _clip(m.group(1) or "useNavigate()", 100),
                       "line": _line_of(starts, m.start()) + script_base_line - 1})
    # 接口调用（全脚本）
    api_calls = []
    for m in re.finditer(r"(?:(wx|uni)\.request|request\s*\(|axios\.(get|post|put|delete)|fetch\s*\(|\.post\s*\(|\.get\s*\()", script):
        seg = script[m.start():min(len(script), m.end() + 240)]
        url = re.search(r"url\s*:\s*['\"`]([^'\"`]+)", seg) or re.search(r"['\"`](/[^'\"`\s]+)['\"`]", seg)
        meth = re.search(r"method\s*:\s*['\"`](\w+)", seg)
        api_calls.append({"api": m.group(1) or m.group(2) or "request",
                          "method": (meth.group(1).upper() if meth else ("POST" if ".post" in m.group(0) else "GET")),
                          "url": _clip(url.group(1) if url else "（动态或封装调用）", 120),
                          "line": _line_of(starts, m.start()) + script_base_line - 1})

    # 自定义组件
    custom = []
    if style == "wxml":
        cfg = _scan_wxml_json(src_path)
        using = dict(_global_using_components(root))
        if isinstance(cfg.get("usingComponents"), dict):
            using.update(cfg["usingComponents"])
        tag_map = {}
        for node in parser.nodes:
            if node["tag"] in using:
                tag_map.setdefault(node["tag"], []).append(node)
        for tag, nodes in tag_map.items():
            custom.append({"name": tag, "source": using.get(tag), "props": [],
                           "lines": ",".join(str(n["line"]) for n in nodes[:5])})
        # 模板里出现的未注册自定义组件（含 '-' 且不在内置标签）
        builtin = {"view", "text", "image", "button", "input", "block", "navigator", "swiper", "swiper-item", "icon",
                   "scroll-view", "rich-text", "picker", "picker-view", "label", "form", "textarea", "canvas", "video",
                   "map", "web-view", "template", "page-container", "navigation-bar", "page-meta", "root-portal",
                   "match-media", "share-element", "grid-view", "list-view", "sticky", "sticky-header", "sticky-section",
                   "cover-view", "cover-image", "ad", "audio", "camera", "live-player", "open-data"}
        used = {n["tag"] for n in parser.nodes if ("-" in n["tag"] or n["tag"][:1].isupper()) and n["tag"] not in builtin}
        for tag in sorted(used - set(tag_map)):
            nodes = [n for n in parser.nodes if n["tag"] == tag]
            custom.append({"name": tag, "source": "（模板使用但页面/全局 usingComponents 均未声明）", "props": [],
                           "lines": ",".join(str(n["line"]) for n in nodes[:5]),
                           "unresolved": True})
    elif style == "vue":
        for m in re.finditer(r"(?m)^\s*import\s+([A-Z][A-Za-z0-9_]*)\s+from\s+['\"]([^'\"]+)['\"]", script):
            tag = m.group(1)
            nodes = [n for n in parser.nodes if n["tag"] == tag or n["tag"] == (_kebab(tag))]
            if nodes:
                custom.append({"name": tag, "source": m.group(2),
                               "lines": ",".join(str(n["line"]) for n in nodes[:5])})
    elif style in ("jsx", "html") and style == "html":
        builtin_html = {"div", "span", "a", "p", "ul", "li", "ol", "img", "input", "button", "form", "table", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "section", "header", "footer", "nav", "main", "label", "select", "option", "textarea", "br", "hr", "style", "script"}
        for tag in sorted({n["tag"] for n in parser.nodes if "-" in n["tag"] and n["tag"] not in builtin_html}):
            nodes = [n for n in parser.nodes if n["tag"] == tag]
            custom.append({"name": tag, "source": "（自定义元素，未静态解析实现）", "props": [],
                           "lines": ",".join(str(n["line"]) for n in nodes[:5]), "unresolved": True})

    # 页面配置（小程序 json 标题等）
    page_config = _scan_wxml_json(src_path) if style == "wxml" else {}

    components = []
    for n in parser.nodes:
        # 保留有结构意义的节点：有 class/id/事件/循环/条件/自定义组件/顶层容器
        if n["class"] or n["id"] or n["event_attrs"] or n["repeat"] or n["conditional"] or n["depth"] <= 2 or n["tag"] in (c["name"] for c in custom):
            components.append({
                "tag": n["tag"], "class": n["class"], "id": n["id"], "line": n["line"], "depth": n["depth"],
                "parent": n["parent"], "repeat": n["repeat"], "conditional": n["conditional"],
                "events": n["event_attrs"], "children_count": n["children_count"],
            })
    return {
        "name": name,
        "title": page.get("title") or "",
        "platform": platform,
        "page_file": page_file,
        "script_file": script_file,
        "style": style,
        "analysis_depth": page.get("analysis_depth") or "overview",
        "required_aspects": page.get("analysis_required_aspects") or [],
        "component_count": len(parser.nodes),
        "components": components[:240],
        "custom_components": custom,
        "data_fields": data_fields,
        "events": events,
        "lifecycle": lifecycle,
        "routes": routes,
        "api_calls": api_calls,
        "ui_gaps": [],
        "unresolved": unresolved,
        "page_config": {k: page_config.get(k) for k in ("navigationBarTitleText", "navigationStyle", "usingComponents") if k in page_config},
        "evidence": evidence,
    }


def _kebab(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def load_pages(pages_path):
    pages_path = Path(pages_path).expanduser().resolve()
    try:
        data = json.loads(_read(pages_path))
    except ValueError as e:
        _fail("页面清单不是合法 JSON：%s（%s）" % (pages_path, e))
    pages = data.get("pages") if isinstance(data, dict) else None
    if not isinstance(pages, list):
        _fail("页面清单缺 pages 数组：%s" % pages_path)
    root = data.get("root")
    if root:
        rp = Path(os.path.expanduser(str(root)))
        root_dir = rp if rp.is_absolute() else (pages_path.parent / rp)
        root_dir = Path(os.path.normpath(str(root_dir)))
    else:
        root_dir = pages_path.parent.parent
    return pages_path, data, pages, root_dir


def _resolve_root(args_root, pages_path, pages_data):
    if args_root:
        return Path(args_root).expanduser().resolve()
    root = pages_data.get("root")
    if root:
        rp = Path(os.path.expanduser(str(root)))
        return (rp if rp.is_absolute() else (Path(pages_path).parent / rp)).resolve()
    return Path(pages_path).parent.parent.resolve()


def cmd_scan(args):
    pages_path, pdata, pages, _ = load_pages(args.pages)
    root = _resolve_root(args.root, pages_path, pdata)
    selected = pages if args.all else [p for p in pages if isinstance(p, dict) and p.get("selected")]
    out = []
    for p in selected:
        try:
            out.append(analyze_page(p, root))
        except AnalysisError as e:
            if args.all:
                out.append({"name": p.get("name") or "?", "error": str(e), "unresolved": [str(e)]})
            else:
                raise
    result = {
        "schema": SCHEMA, "project": pdata.get("project") or root.name,
        "root": str(root), "generated_at": time.strftime("%Y-%m-%d %H:%M"),
        "pages_file": os.path.relpath(str(pages_path), str(_common_parent(pages_path, root))),
        "counts": {
            "pages": len(out),
            "deep": sum(1 for x in out if x.get("analysis_depth") == "deep"),
            "events": sum(len(x.get("events") or []) for x in out),
            "unresolved_pages": sum(1 for x in out if x.get("unresolved")),
        },
        "pages": out,
    }
    outp = Path(args.out).expanduser().resolve()
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(outp), "counts": result["counts"]}, ensure_ascii=False))
    return 0


def _common_parent(a, b):
    parts = list(Path(a).resolve().parts)
    bparts = list(Path(b).resolve().parts)
    i = 0
    while i < min(len(parts), len(bparts)) and parts[i] == bparts[i]:
        i += 1
    return Path(*parts[:max(1, i)]) if i else Path("/")


def _md_cell(s):
    return _clip(str(s or ""), 120).replace("|", "\\|").replace("\n", " ")


def render_report(analysis, pages_data=None):
    lines = ["# 页面解剖总览", "",
             "> 由 `page_analysis.py` 依据页面源码静态提取（不执行 JS、不联网）；每条要点以源码 `file:line` 为准，"
             "未解析项单列，写卡时需人工复核。", ""]
    counts = analysis.get("counts") or {}
    lines += ["- 页面：%d（deep %d） · 事件：%d · 含未解析项页面：%d · 生成：%s" % (
        counts.get("pages", len(analysis.get("pages") or [])), counts.get("deep", 0), counts.get("events", 0),
        counts.get("unresolved_pages", 0), analysis.get("generated_at") or ""), ""]
    for pg in analysis.get("pages") or []:
        if pg.get("error"):
            lines += ["## %s（解析失败）" % pg.get("name"), "", "- %s" % pg["error"], ""]
            continue
        lines += ["## %s · %s" % (pg.get("name"), pg.get("title") or ""), "",
                  "- 页面源码：`%s` · 脚本：`%s` · platform=%s · analysis_depth=%s · 节点=%d" % (
                      pg.get("page_file"), pg.get("script_file"), pg.get("platform"),
                      pg.get("analysis_depth"), pg.get("component_count", 0)), ""]
        comps = pg.get("components") or []
        if comps:
            lines += ["### 组件结构（节选）", "", "| 深度 | 标签/类 | 行 | 循环/条件 | 事件 |", "|---|---|---|---|---|"]
            for c in comps[:25]:
                sel = c["tag"] + (("." + c["class"].replace(" ", ".")) if c.get("class") else "")
                cond = " ".join(x for x in (c.get("repeat"), c.get("conditional")) if x)
                lines.append("| %s | `%s` | %s | %s | %s |" % (
                    c.get("depth"), _md_cell(sel), c.get("line"), _md_cell(cond), _md_cell(" ".join(c.get("events") or []))))
            lines.append("")
        if pg.get("custom_components"):
            lines += ["**自定义组件**：" + "；".join(
                "`%s`（%s，行 %s）" % (c["name"], c.get("source") or "", c.get("lines") or "") for c in pg["custom_components"]), ""]
        if pg.get("data_fields"):
            lines += ["### 数据字段", "", "| 字段 | 默认值 | 模板绑定 | 行 |", "|---|---|---|---|"]
            for f in pg["data_fields"]:
                lines.append("| `%s` | `%s` | %s | %s |" % (_md_cell(f["name"]), _md_cell(f.get("default")), _md_cell(", ".join(f.get("bindings") or [])), f.get("line")))
            lines.append("")
        if pg.get("events"):
            lines += ["### 交互事件", "", "| 事件 | 元素 | 模板行 | handler | handler 行 | 效果 |", "|---|---|---|---|---|---|"]
            for e in pg["events"]:
                ef = e.get("effects") or {}
                parts = []
                if ef.get("set_data"):
                    parts.append("setData: " + ",".join(ef["set_data"]))
                if ef.get("api"):
                    parts.append("API: " + ",".join((a.get("method", "") + " " + a.get("url", "")).strip() for a in ef["api"]))
                if ef.get("navigate"):
                    parts.append("跳转: " + ",".join(a.get("api", "") + " " + a.get("target", "") for a in ef["navigate"]))
                if ef.get("calls"):
                    parts.append("调用: " + ",".join(ef["calls"]))
                for ch in ef.get("call_chain") or []:
                    sub = []
                    if ch.get("api"):
                        sub.append("API " + ",".join((a.get("method", "") + " " + a.get("url", "")).strip() for a in ch["api"]))
                    if ch.get("navigate"):
                        sub.append("跳转 " + ",".join(a.get("target", "") for a in ch["navigate"]))
                    if ch.get("set_data"):
                        sub.append("setData " + ",".join(ch["set_data"]))
                    if sub:
                        parts.append("调用链 %s(行%s): %s" % (ch["name"], ch.get("lines"), "；".join(sub)))
                if ef.get("feedback"):
                    parts.append("提示: " + ",".join(ef["feedback"]))
                if ef.get("guards"):
                    parts.append("校验: " + " / ".join(ef["guards"][:4]))
                lines.append("| %s | `%s` | %s | `%s` | %s | %s |" % (
                    e.get("event"), _md_cell(e.get("element")), e.get("template_line"), e.get("handler"),
                    e.get("handler_lines") or "—", _md_cell("；".join(parts) or "—")))
            lines.append("")
        if pg.get("lifecycle"):
            lines += ["### 生命周期", ""]
            for h in pg["lifecycle"]:
                lines.append("- `%s`（%s）：%s" % (h["hook"], h.get("lines"), "、".join(h.get("calls") or []) or "—"))
            lines.append("")
        if pg.get("routes"):
            lines += ["### 路由跳转", ""]
            for r in pg["routes"]:
                lines.append("- `%s` → `%s`（行 %s）" % (r.get("api"), r.get("target"), r.get("line")))
            lines.append("")
        if pg.get("api_calls"):
            lines += ["### 接口调用", ""]
            for a in pg["api_calls"]:
                lines.append("- %s `%s`（行 %s）" % (a.get("method"), a.get("url"), a.get("line")))
            lines.append("")
        if pg.get("unresolved"):
            lines += ["### 未解析/待人工复核", ""] + ["- " + u for u in pg["unresolved"]] + [""]
    return "\n".join(lines).rstrip() + "\n"


def cmd_report(args):
    pages_path, pdata, _pages, _ = load_pages(args.pages)
    analysis = json.loads(_read(Path(args.analysis).expanduser()))
    md = render_report(analysis, pdata)
    outp = Path(args.out).expanduser().resolve()
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(md, encoding="utf-8")
    print(json.dumps({"out": str(outp), "pages": len(analysis.get("pages") or [])}, ensure_ascii=False))
    return 0


def check_analysis(pages_data, pages, analysis, root):
    """返回 (problems, warnings, stats)。供 CLI check 与 check_cards 复用。"""
    problems, warnings = [], []
    root = Path(root)
    if not isinstance(analysis, dict) or analysis.get("schema") != SCHEMA:
        problems.append(("page_analysis_invalid", "页面解剖分析不是 %s：请重跑 page_analysis.py scan" % SCHEMA))
        return problems, warnings, {"pages": 0}
    by_name = {p.get("name"): p for p in (analysis.get("pages") or []) if isinstance(p, dict)}
    selected = [p for p in pages if isinstance(p, dict) and p.get("selected")]
    stats = {"selected": len(selected), "covered": 0, "deep": 0, "missing": [], "stale": []}
    for p in selected:
        name = p.get("name") or "?"
        rec = by_name.get(name)
        if not rec:
            stats["missing"].append(name)
            problems.append(("page_analysis_missing_page", name,
                             "选中页面 %s 不在 plan/page-analysis.json 中：重跑 page_analysis.py scan" % name))
            continue
        stats["covered"] += 1
        for ev in rec.get("evidence") or []:
            f = ev.get("file")
            h = ev.get("sha256")
            if not f or not h:
                continue
            fp = Path(f) if os.path.isabs(f) else root / f
            if fp.is_file() and _sha256(fp) != h:
                stats["stale"].append(name)
                warnings.append(("page_analysis_stale", name,
                                 "页面解剖分析里的源码 %s 在分析后改过（sha256 变了），请重跑 page_analysis.py scan" % f))
                break
        if (p.get("analysis_depth") or "overview") == "deep":
            stats["deep"] += 1
    return problems, warnings, stats


def cmd_check(args):
    pages_path, pdata, pages, _ = load_pages(args.pages)
    root = _resolve_root(args.root, pages_path, pdata)
    try:
        analysis = json.loads(_read(Path(args.analysis).expanduser()))
    except (OSError, ValueError) as e:
        _fail("读取页面解剖分析失败：%s（%s）" % (args.analysis, e))
    problems, warnings, stats = check_analysis(pdata, pages, analysis, root)
    print(json.dumps({"ok": not problems, "stats": stats,
                      "problems": [{"code": c, "page": n, "msg": m} for c, n, m in problems],
                      "warnings": [{"code": c, "page": n, "msg": m} for c, n, m in warnings]},
                     ensure_ascii=False))
    return 0 if not problems else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="前端页面静态解剖：组件/数据/事件/生命周期/路由/接口（只读源码，不执行 JS）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("scan", help="按 plan/pages.json 静态扫描选中页面并输出 plan/page-analysis.json")
    p1.add_argument("--root", default=None, help="工程根目录（默认取 pages.json 的 root）")
    p1.add_argument("--pages", required=True, help="plan/pages.json")
    p1.add_argument("--out", required=True, help="输出 plan/page-analysis.json")
    p1.add_argument("--all", action="store_true", help="扫描清单中全部页面（默认只扫 selected=true）")
    p2 = sub.add_parser("report", help="根据 page-analysis.json 生成 Markdown 页面解剖总览")
    p2.add_argument("--pages", required=True)
    p2.add_argument("--analysis", required=True)
    p2.add_argument("--out", required=True)
    p3 = sub.add_parser("check", help="校验页面解剖分析覆盖与证据哈希")
    p3.add_argument("--root", default=None)
    p3.add_argument("--pages", required=True)
    p3.add_argument("--analysis", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "scan":
            return cmd_scan(args)
        if args.cmd == "report":
            return cmd_report(args)
        return cmd_check(args)
    except AnalysisError as e:
        print("page_analysis: " + str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())