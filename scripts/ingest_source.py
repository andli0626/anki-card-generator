#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一个文档或一个文件夹摄取成可复现的 chunks.json。

产物（--out 下 ingest/）：
  manifest.json  文件清单与状态
  chunks.json    按标题栈切好的语义块（带行号/页码/图片引用）
  report.md      人读摘要：块数、失败项、扫描件、重复块、超长块

设计：只读源文件，绝不写回；同一份输入两次运行结果一致（自然序排序 + 内容哈希去重）。
支持的格式与回退策略见 references/ingest-formats.md。
"""

import argparse
from pathlib import Path
import csv
import glob
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MD_EXTS = {".md", ".markdown", ".txt"}
HTML_EXTS = {".html", ".htm"}
DOC_EXTS = {".docx", ".doc", ".rtf"}
PPT_EXTS = {".pptx"}
PDF_EXTS = {".pdf"}
SHEET_EXTS = {".csv", ".tsv"}
SKIP_EXTS = {".xlsx", ".xls", ".numbers", ".pages", ".key", ".png", ".jpg", ".jpeg",
             ".gif", ".webp", ".svg", ".zip", ".tar", ".gz", ".mp3", ".mp4", ".mov"}
SUPPORTED = MD_EXTS | HTML_EXTS | DOC_EXTS | PPT_EXTS | PDF_EXTS | SHEET_EXTS

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".obsidian", ".idea", ".vscode",
             ".Trash", "images/img", "venv", ".venv", "dist", "build"}
MAX_BYTES = 20 * 1024 * 1024

META_KEYS = ("原文地址", "所属平台", "导出时间", "更新时间", "文档版本", "作者")
IMG_MD = re.compile(r"!\[[^\]]*\]\(([^)\s]+)")
IMG_TAG = re.compile(r"""(?is)<img\b[^>]*src\s*=\s*("[^"]*"|'[^']*')""")
HEAD_MD = re.compile(r"^(#{1,4})\s+(.*)$")
FENCE = re.compile(r"^(```+|~~~+)")
TABLE_ROW = re.compile(r"^\s*\|")
PAGE_NO = re.compile(r"^\s*(?:[-—–]\s*)?(?:第\s*)?\d{1,4}(?:\s*页)?\s*(?:/?\s*\d+)?\s*$")
TOC = re.compile(r"^\s*(?:[-*+]|\d+\.)?\s*[\u4e00-\u9fa5A-Za-z0-9_]+.*\.{4,}\s*\d+\s*$")


def sha1(text):
    return hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()


def read_text(path, encoding=None):
    """编码探测：utf-8 → utf-8-sig → gb18030。"""
    raw = Path(path).read_bytes()
    if len(raw) > MAX_BYTES:
        raise ValueError("file_too_large")
    candidates = [encoding] if encoding else []
    candidates += ["utf-8-sig", "utf-8", "gb18030"]
    for enc in candidates:
        if not enc:
            continue
        try:
            text = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        if text.count("\ufffd") <= max(3, len(text) // 1000):
            return text, enc
    raise ValueError("encoding")


class _HTMLText(HTMLParser):
    """极简正文抽取：h1–h4 转成 markdown 标题行，其余按段换行。"""

    BLOCK = {"p", "div", "section", "article", "li", "tr", "br", "hr", "blockquote"}
    DROP = {"script", "style", "nav", "footer", "header", "noscript"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.drop = 0
        self.pre = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.DROP:
            self.drop += 1
        if tag == "pre":
            self.pre += 1
            self.out.append("```\n")
        if tag in self.BLOCK:
            self.out.append("\n")
        if re.match(r"h[1-4]", tag):
            self.out.append("\n" + "#" * int(tag[1]) + " ")

    def handle_endtag(self, tag):
        if tag in self.DROP and self.drop:
            self.drop -= 1
        if tag == "pre":
            self.pre = max(0, self.pre - 1)
            self.out.append("\n```\n")
        if tag in self.BLOCK or re.match(r"h[1-4]", tag):
            self.out.append("\n")

    def handle_data(self, data):
        if self.drop:
            return
        self.out.append(data if self.pre else re.sub(r"\s+", " ", data))


def from_html(path, encoding=None):
    text = Path(path).read_bytes().decode(encoding or "utf-8", "ignore")
    p = _HTMLText()
    p.feed(text)
    out = "".join(p.out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out, "html"


def from_doc(path):
    """macOS textutil 转纯文本；失败抛 convert_failed。"""
    with tempfile.TemporaryDirectory() as td:
        dst = os.path.join(td, "out.txt")
        cmd = ["textutil", "-convert", "txt", "-encoding", "UTF-8", "-output", dst, path]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(dst):
            raise ValueError("convert_failed: " + (r.stderr or "").strip()[:120])
        return open(dst, encoding="utf-8", errors="ignore").read(), "textutil"


def from_pptx(path):
    """按 slide 抽文本，slide 首个非空行作标题。"""
    out = []
    with zipfile.ZipFile(path) as z:
        slides = sorted([n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml", n)],
                        key=lambda n: int(re.findall(r"\d+", n)[0]))
        for i, name in enumerate(slides, 1):
            xml = z.read(name).decode("utf-8", "ignore")
            texts = [html.unescape(t) for t in re.findall(r"<a:t>(.*?)</a:t>", xml, re.S)]
            texts = [re.sub(r"<[^>]+>", "", t).strip() for t in texts]
            texts = [t for t in texts if t]
            if not texts:
                continue
            title = texts[0]
            out.append("## 第 %d 页 · %s" % (i, title))
            out += [t for t in texts[1:]]
            out.append("")
    return "\n".join(out), "pptx"


def from_pdf(path):
    """pypdf：装到技能依赖缓存，装不上就报 pdf_dep。"""
    try:
        from build_apkg import deps_dir
        target = deps_dir()
    except Exception:
        target = os.path.expanduser("~/.cache/anki-skill-deps")
    if os.path.isdir(target) and target not in sys.path:
        sys.path.insert(0, target)
    try:
        import pypdf
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet",
                        "--target", target, "pypdf"], capture_output=True)
        sys.path.insert(0, target)
        try:
            import pypdf
        except ImportError:
            raise ValueError("pdf_dep: 无法安装 pypdf，请改用 pdf 技能或提供文本")
    reader = pypdf.PdfReader(path)
    out, empty = [], 0
    for i, page in enumerate(reader.pages, 1):
        txt = (page.extract_text() or "").strip()
        if len(txt) < 100:
            empty += 1
            continue
        out.append("## 第 %d 页" % i)
        out.append(txt)
        out.append("")
    if not out:
        raise ValueError("scanned: PDF 无可用文本层（%.0f 页无文本）" % len(reader.pages))
    if empty and empty >= len(reader.pages) * 0.6:
        raise ValueError("scanned: %d/%d 页无文本层" % (empty, len(reader.pages)))
    return "\n".join(out), "pypdf"


def from_sheet(path):
    with open(path, encoding="utf-8-sig", errors="ignore", newline="") as f:
        rows = list(csv.reader(f, delimiter="\t" if path.lower().endswith(".tsv") else ","))
    lines = []
    for r in rows:
        lines.append("| " + " | ".join(c.strip() for c in r) + " |")
        if len(lines) == 1:
            lines.append("| " + " | ".join("---" for _ in r) + " |")
    return "\n".join(lines), "csv"


def split_meta(text):
    """抽文件头 `> 原文地址：…` 一类元信息，返回 (meta, rest_text)。"""
    meta, lines = {}, text.split("\n")
    keep = []
    for ln in lines:
        s = ln.strip().lstrip(">").strip()
        hit = None
        for k in META_KEYS:
            if s.startswith(k) and "：" in s:
                hit = (k, s.split("：", 1)[1].strip())
                break
        if hit and len(keep) < 30:
            meta[hit[0]] = hit[1]
            continue
        keep.append(ln)
    return meta, "\n".join(keep)


def extract_images(text):
    refs = [m.group(1).strip().strip('"\'') for m in IMG_MD.finditer(text)]
    refs += [m.group(1)[1:-1].strip() for m in IMG_TAG.finditer(text)]
    return [r for r in refs if r and not r.startswith(("http", "data:"))]


MEDIA_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"}
SKIP_MEDIA_EXTS = {".emf", ".wmf", ".tif", ".tiff"}


def _safe_media_name(name):
    name = os.path.basename(name)
    name = re.sub(r"[^\w\u4e00-\u9fa5.\-]+", "_", name)
    return name or "image"


def save_media_bytes(data, filename, media_dir, key, seen_hashes):
    """写一张图到 ingest/media，按内容哈希去重；返回绝对路径或 None。"""
    h = hashlib.sha1(data).hexdigest()[:10]
    if h in seen_hashes:
        return seen_hashes[h]
    name = "%s-%s" % (key, _safe_media_name(filename))
    target = os.path.join(media_dir, name)
    base, ext = os.path.splitext(target)
    n = 2
    while os.path.exists(target):
        target = "%s-%d%s" % (base, n, ext)
        n += 1
    with open(target, "wb") as f:
        f.write(data)
    seen_hashes[h] = target
    return target


def extract_embedded_media(path, media_dir, key, seen_hashes, text=""):
    """抽出文件里的图片（docx/pptx/pdf 内嵌 + md/html 本地引用），落到 ingest/media。

    返回绝对路径列表。命名带文档 key 前缀，跨文档同名图不会互相覆盖。
    """
    ext = os.path.splitext(path)[1].lower()
    saved = []
    os.makedirs(media_dir, exist_ok=True)

    if ext in (".docx", ".pptx"):
        prefix = "word/media/" if ext == ".docx" else "ppt/media/"
        try:
            with zipfile.ZipFile(path) as z:
                for name in z.namelist():
                    if not name.startswith(prefix):
                        continue
                    e = os.path.splitext(name)[1].lower()
                    if e in SKIP_MEDIA_EXTS or e not in MEDIA_EXTS:
                        continue
                    p = save_media_bytes(z.read(name), os.path.basename(name), media_dir, key, seen_hashes)
                    if p:
                        saved.append(p)
        except Exception:
            pass
        return saved

    if ext in PDF_EXTS:
        try:
            from pypdf import PdfReader
            reader = PdfReader(path)
            for pno, page in enumerate(reader.pages, 1):
                for i, img in enumerate(getattr(page, "images", []) or [], 1):
                    name = getattr(img, "name", "p%d-%d.png" % (pno, i))
                    e = os.path.splitext(name)[1].lower() or ".png"
                    if e in SKIP_MEDIA_EXTS or e not in MEDIA_EXTS:
                        continue
                    p = save_media_bytes(img.data, "p%d-%d%s" % (pno, i, e), media_dir, key, seen_hashes)
                    if p:
                        saved.append(p)
        except Exception:
            pass
        return saved

    if ext in MD_EXTS or ext in HTML_EXTS:
        base = os.path.dirname(os.path.abspath(path))
        for ref in extract_images(text):
            local = ref if os.path.isabs(ref) else os.path.normpath(os.path.join(base, ref))
            if not os.path.isfile(local):
                continue
            e = os.path.splitext(local)[1].lower()
            if e in SKIP_MEDIA_EXTS or e not in MEDIA_EXTS:
                continue
            try:
                data = Path(local).read_bytes()
            except Exception:
                continue
            p = save_media_bytes(data, os.path.basename(local), media_dir, key, seen_hashes)
            if p:
                saved.append(p)
    return saved


def tidy(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    lines, out = text.split("\n"), []
    for ln in lines:
        if TOC.match(ln) or PAGE_NO.match(ln):
            continue
        out.append(ln.rstrip())
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text)


def split_sentences(text):
    parts = re.split(r"(?<=[。！？；;！？!?])\s*", text)
    return [p for p in parts if p.strip()]


def merge_paragraphs(paras, max_chars):
    """同标题下的小段合并到大段；返回 [(text, start_line, end_line)]。"""
    chunks, buf, start, end = [], [], None, None
    for text, ln in paras:
        n = len(text)
        if not buf:
            buf, start, end = [text], ln, ln
            continue
        if sum(len(b) for b in buf) + n <= max_chars:
            buf.append(text)
            end = ln
        else:
            chunks.append(("\n\n".join(buf), start, end))
            buf, start, end = [text], ln, ln
    if buf:
        chunks.append(("\n\n".join(buf), start, end))
    return chunks


def split_long(text, max_chars):
    """超长按句切，保留 1 句重叠。"""
    sents = split_sentences(text)
    out, buf = [], []
    for s in sents:
        if buf and sum(len(b) for b in buf) + len(s) > max_chars:
            out.append("".join(buf))
            buf = [buf[-1]] if len(buf[-1]) < max_chars / 2 else []
        buf.append(s)
    if buf:
        out.append("".join(buf))
    return [o for o in out if o.strip()]


def parse_markdown(text, max_chars, min_chars, doc_key):
    """按标题栈 + 代码块 + 表格切块。返回 chunk 字典列表（不含文件级字段）。"""
    lines = text.split("\n")
    stack = []          # [(level, title)]
    chunks = []
    buf, buf_start = [], None
    fence_buf, fence_start, in_fence = [], None, False
    table_buf, table_start = [], None
    table_end = 1
    last_line = 1

    def heading_path():
        return [t for _, t in stack] if stack else []

    def flush_para(force=False):
        nonlocal buf, buf_start
        if not buf:
            return
        body = "\n".join(buf).strip()
        start = buf_start
        buf, buf_start = [], None
        if not body:
            return
        if len(body) < min_chars and not force and chunks and chunks[-1]["kind"] == "text" \
                and chunks[-1].get("heading") == heading_path():
            chunks[-1]["text"] += "\n\n" + body
            chunks[-1]["line_end"] = last_line
            return
        if len(body) <= max_chars:
            pieces = [body]
        else:
            pieces = split_long(body, max_chars)
        for piece in pieces:
            chunks.append({"kind": "text", "heading": heading_path(), "text": piece,
                           "line_start": start, "line_end": last_line})

    def flush_table():
        nonlocal table_buf
        if not table_buf:
            return
        body = "\n".join(table_buf).strip()
        table_buf = []
        if not body:
            return
        if len(body) <= max_chars:
            chunks.append({"kind": "table", "heading": heading_path(), "text": body,
                           "line_start": table_start, "line_end": table_end})
            return
        # 宽表按行分组切，而不是整张截断：截断会丢掉后半部分的行
        lines = body.split("\n")
        head = lines[:2] if len(lines) > 2 else []
        rows = lines[len(head):]
        buf, start = [], table_start
        for r in rows:
            if buf and sum(len(x) for x in buf) + len(r) > max_chars:
                chunks.append({"kind": "table", "heading": heading_path(),
                               "text": "\n".join(head + buf), "line_start": start,
                               "line_end": last_line})
                buf, start = [], last_line
            buf.append(r)
        if buf:
            chunks.append({"kind": "table", "heading": heading_path(),
                           "text": "\n".join(head + buf), "line_start": start,
                           "line_end": last_line})

    for i, ln in enumerate(lines, 1):
        last_line = i
        if FENCE.match(ln):
            if not in_fence:
                flush_para()
                flush_table()
                in_fence, fence_buf, fence_start = True, [ln], i
            else:
                fence_buf.append(ln)
                chunks.append({"kind": "code", "heading": heading_path(),
                               "text": "\n".join(fence_buf), "line_start": fence_start, "line_end": i})
                in_fence, fence_buf = False, []
            continue
        if in_fence:
            fence_buf.append(ln)
            continue
        m = HEAD_MD.match(ln)
        if m:
            flush_para(force=True)
            flush_table()
            level = len(m.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, m.group(2).strip()))
            continue
        if TABLE_ROW.match(ln):
            flush_para(force=bool(buf))
            if not table_buf:
                table_start = i
            table_buf.append(ln)
            table_end = i
            continue
        if table_buf:
            flush_table()
        if not ln.strip():
            flush_para()
            continue
        if not buf:
            buf_start = i
        buf.append(ln)
        if not chunks and len(buf) == 1 and not heading_path():
            pass
    # 文件以表格结尾时，table_buf 还没落盘；这里补一次，否则最后一张表整张丢失
    flush_table()
    flush_para(force=True)

    for c in chunks:
        c["text"] = c["text"].strip()
    chunks = [c for c in chunks if c["text"]]

    # 短引导句（如「常见的内存相关环境变量：」）并入紧随其后的表格，避免 20 字的孤立块
    merged = []
    i = 0
    while i < len(chunks):
        cur = chunks[i]
        nxt = chunks[i + 1] if i + 1 < len(chunks) else None
        if (nxt and cur["kind"] == "text" and nxt["kind"] == "table"
                and len(cur["text"]) < 80 and cur["heading"] == nxt["heading"]):
            nxt["text"] = cur["text"] + "\n\n" + nxt["text"]
            nxt["line_start"] = cur.get("line_start", nxt.get("line_start"))
            merged.append(nxt)
            i += 2
            continue
        merged.append(cur)
        i += 1

    def is_meta_table(body):
        head = body.strip().split("\n")[0]
        cells = [x.strip() for x in head.strip().strip("|").split("|")]
        return "时间" in cells and ("作者" in cells or "备注" in cells)

    # 极短碎块（多为单独一行图片或小节标签）并入上一块，避免出现 20 字的无效块
    final = []
    for c in merged:
        if c["kind"] == "text" and len(c["text"]) < 60 and final and final[-1]["kind"] == "text" \
                and c["heading"] == final[-1].get("heading"):
            final[-1]["text"] += "\n\n" + c["text"]
            final[-1]["line_end"] = c.get("line_end", final[-1]["line_end"])
            continue
        if c["kind"] == "table" and is_meta_table(c["text"]):
            continue
        final.append(c)

    def is_meta_table(body):
        head = body.strip().split("\n")[0]
        cells = [x.strip() for x in head.strip().strip("|").split("|")]
        return "时间" in cells and ("作者" in cells or "备注" in cells)
    return final


def walk_inputs(paths):
    files = []
    for p in paths:
        p = os.path.expanduser(p)
        if os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
                for n in sorted(names):
                    ext = os.path.splitext(n)[1].lower()
                    if n.startswith(".") or ext not in SUPPORTED:
                        continue
                    files.append(os.path.join(root, n))
        elif os.path.isfile(p):
            files.append(p)
        else:
            raise SystemExit("输入不存在：%s" % p)
    return sorted(files, key=lambda x: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", x)])


def doc_key(rel):
    stem = os.path.splitext(os.path.basename(rel))[0]
    key = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5]+", "-", stem).strip("-")[:14] or "doc"
    return key.upper()


def ingest_one(path, root_list, max_chars, min_chars, encoding, want_images, media_dir=None, seen_media=None, unique_rel=None):
    ext = os.path.splitext(path)[1].lower()
    rel = os.path.basename(path) if os.path.isfile(path) else path
    for r in root_list:
        if os.path.isdir(r):
            try:
                rel = os.path.relpath(path, os.path.abspath(r))
                break
            except ValueError:
                pass
    if rel.startswith(".."):
        rel = os.path.abspath(path)
    if unique_rel:
        rel = unique_rel
    rec = {"path": os.path.abspath(path), "rel": rel, "chars": 0, "format": ext.lstrip("."),
           "status": "ok", "reason": ""}
    try:
        if ext in MD_EXTS:
            text, how = read_text(path, encoding)
        elif ext in HTML_EXTS:
            text, how = from_html(path, encoding)
        elif ext in DOC_EXTS:
            text, how = from_doc(path)
        elif ext in PPT_EXTS:
            text, how = from_pptx(path)
        elif ext in PDF_EXTS:
            text, how = from_pdf(path)
        elif ext in SHEET_EXTS:
            text, how = from_sheet(path)
        elif ext in SKIP_EXTS:
            rec["status"] = "skipped"
            rec["reason"] = "unsupported: 请先转 md/txt（xlsx 走 sheet 技能，图片走 OCR）"
            return rec, []
        else:
            rec["status"] = "skipped"
            rec["reason"] = "unsupported ext"
            return rec, []
        text = tidy(text)
        if len(text.strip()) < 50:
            rec["status"] = "skipped"
            rec["reason"] = "low_text: 正文过短（可能是扫描件或空文档）"
            rec["chars"] = len(text)
            return rec, []
        rec["chars"] = len(text)
        rec["how"] = how
    except ValueError as e:
        code = str(e).split(":")[0]
        rec["status"] = "failed"
        rec["reason"] = str(e)
        return rec, []

    meta, body = split_meta(text)
    rec["meta"] = meta
    key = doc_key(rel) + ("-" + sha1(rel)[:10] if unique_rel else "")
    rec["media"] = []
    if want_images and media_dir:
        rec["media"] = extract_embedded_media(path, media_dir, key, seen_media if seen_media is not None else {}, body)
    raw_chunks = parse_markdown(body, max_chars, min_chars, key)
    out, seen = [], set()
    for idx, c in enumerate(raw_chunks, 1):
        t = c["text"]
        h = sha1(t)
        identity = (h, tuple(c.get("heading") or []))
        if identity in seen:
            continue
        seen.add(identity)
        imgs = extract_images(t) if want_images else []
        out.append({
            "id": "%s-%04d" % (key, idx),
            "file": os.path.abspath(path),
            "rel": rel,
            "kind": c["kind"],
            "heading": c.get("heading") or [],
            "loc": {"line_start": c.get("line_start", 0), "line_end": c.get("line_end", 0)},
            "chars": len(t),
            "text": t,
            "images": imgs,
            "sha1": h,
        })
    return rec, out


def main(argv=None):
    ap = argparse.ArgumentParser(description="文档/文件夹 → chunks.json")
    ap.add_argument("--in", dest="inputs", action="append", required=True,
                    help="文件或文件夹，可多次给（--in a --in b）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-chars", type=int, default=800)
    ap.add_argument("--min-chars", type=int, default=200)
    ap.add_argument("--encoding", default=None, help="强制编码，如 gb18030")
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--report", action="store_true", default=True)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    # --out 既可以是目录（写 <dir>/chunks.json），也可以直接是 .json 文件。
    # 旧版无论给什么都再拼一层 "ingest"，导致 ingest/ingest/chunks.json，白跑。
    _out = os.path.abspath(args.out)
    if _out.lower().endswith(".json"):
        out_dir = os.path.dirname(_out) or "."
        chunks_path = _out
    else:
        out_dir = _out
        chunks_path = os.path.join(_out, "chunks.json")
    os.makedirs(out_dir, exist_ok=True)

    from collections import Counter
    roots = {os.path.realpath(os.path.expanduser(p)) for p in args.inputs}
    excluded = {os.path.realpath(out_dir)} - roots
    if os.path.basename(out_dir) == "ingest":
        # 排除有明确生成标志的输出目录，不能因名字叫 notes 或 plan 就漏读用户原文。
        for name, markers in {"plan": ["split-index.json", "knowledge-points.json"],
                              "review": ["merge.json"], "gen": ["cards.json"],
                              "delivery": ["cards.apkg"], "notes/康奈尔": ["../../gen/deck.json"],
                              "obsidian": ["index.snippet.md"]}.items():
            d = os.path.realpath(os.path.join(out_dir, "..", name))
            if d not in roots and any(os.path.isfile(os.path.join(d, m)) for m in markers):
                excluded.add(d)
    files = [p for p in dict.fromkeys(map(os.path.realpath, walk_inputs(args.inputs)))
             if not any(p.startswith(d + os.sep) for d in excluded)
             and p != os.path.realpath(os.path.join(out_dir, "report.md"))]
    common = os.path.commonpath([os.path.dirname(p) for p in files]) if files else out_dir
    counts = Counter(map(doc_key, files))
    if len(files) > 200:
        raise SystemExit("一次最多 200 个文件，请分批：%d" % len(files))

    records, chunks, dup = [], [], []
    seen_files = {}
    media_dir = os.path.join(out_dir, "media")
    seen_media = {}
    for f in files:
        try:
            with open(f, "rb") as raw:
                hasher = hashlib.sha256()
                for block in iter(lambda: raw.read(1048576), b""):
                    hasher.update(block)
                fh = hasher.hexdigest()
        except Exception:
            fh = ""
        if fh and fh in seen_files:
            dup.append({"file": f, "same_as": seen_files[fh]})
            continue
        if fh:
            seen_files[fh] = f
        rec, cs = ingest_one(f, args.inputs, args.max_chars, args.min_chars,
                             args.encoding, not args.no_images,
                             media_dir=media_dir, seen_media=seen_media,
                             unique_rel=os.path.relpath(f, common) if counts[doc_key(f)] > 1 else None)
        records.append(rec)
        chunks.extend(cs)

    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    manifest = {
        "generated_at": gen_at,
        "inputs": [os.path.abspath(os.path.expanduser(p)) for p in args.inputs],
        "files": records,
        "stats": {
            "files_total": len(files),
            "files_ok": sum(1 for r in records if r["status"] == "ok"),
            "files_failed": sum(1 for r in records if r["status"] == "failed"),
            "files_skipped": sum(1 for r in records if r["status"] == "skipped"),
            "chunks": len(chunks),
            "chars": sum(c["chars"] for c in chunks),
            "duplicates": dup,
            "media": sum(len(r.get("media") or []) for r in records),
        },
    }
    Path(out_dir, "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(chunks_path, "w", encoding="utf-8") as stream:
        json.dump({"version": 1, "generated_at": gen_at, "files": records, "chunks": chunks},
                  stream, ensure_ascii=False, indent=2)

    # 人读报告
    long_chunks = [c for c in chunks if c["chars"] > args.max_chars * 1.5]
    no_head = [c for c in chunks if not c["heading"]]
    by_kind = {}
    for c in chunks:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
    bad = [r for r in manifest["files"] if r["status"] != "ok"]
    lines = ["# 摄取报告", "",
             "- 生成时间：%s" % gen_at,
             "- 输入：%d 个（成功 %d / 跳过 %d / 失败 %d）" % (
                 len(files), manifest["stats"]["files_ok"],
                 manifest["stats"]["files_skipped"], manifest["stats"]["files_failed"]),
             "- 切块：%d 块（文本 %d / 代码 %d / 表格 %d），共 %d 字符" % (
                 len(chunks), by_kind.get("text", 0), by_kind.get("code", 0),
                 by_kind.get("table", 0), manifest["stats"]["chars"]),
             "- 平均块长：%d 字符" % (manifest["stats"]["chars"] // max(1, len(chunks))),
             "- 可配图：%d 张（`ingest/media/`，按需引用）" % manifest["stats"]["media"], ""]
    if bad:
        lines += ["## 未成功的文件", ""]
        for r in bad:
            lines.append("- `%s` — %s：%s" % (r["rel"], r["status"], r["reason"]))
        lines.append("")
    if long_chunks:
        lines += ["## 超长块（>%.0f 字，需人工确认是否再切）" % (args.max_chars * 1.5), ""]
        for c in long_chunks[:20]:
            lines.append("- `%s` %s（%d 字）" % (c["id"], " > ".join(c["heading"]) or "无标题", c["chars"]))
        lines.append("")
    if no_head:
        lines += ["## 无标题块（出处只能落到文件级）", "",
                  "- 共 %d 块，例如：%s" % (len(no_head), ", ".join(c["id"] for c in no_head[:8])), ""]
    if dup:
        lines += ["## 重复文件（按内容哈希跳过）", ""] + ["- `%s` = `%s`" % (d["file"], d["same_as"]) for d in dup]
    Path(out_dir, "report.md").write_text("\n".join(lines), encoding="utf-8")

    result = {"out": out_dir, "chunks_path": chunks_path,
              "chunks": len(chunks), "chars": manifest["stats"]["chars"],
              "files_ok": manifest["stats"]["files_ok"], "files_failed": manifest["stats"]["files_failed"],
              "files_skipped": manifest["stats"]["files_skipped"], "kinds": by_kind,
              "generated_at": gen_at,
              "report": os.path.join(out_dir, "report.md")}
    if not args.quiet:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
