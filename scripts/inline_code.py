#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识卡里的示例代码维护工具：统计 / 结果并入代码 / 批量补代码。

适用场景：技术类精读（Java、Python、前端语法、命令手册、正则表），
卡是「判据 + 一段手写 `<pre class="code">`」，不是 `type=code` 的源码摘抄。
这类代码没有 `code`/`code_ref` 字段，check_cards 的 code_snippet_* 覆盖不到，
用本脚本做三件事（都在 cards.json 上原地改，先备份再跑）：

  1) --stats        统计有代码的卡、注释率、结果率、最长行（判断手机端是否吃力）
  2) --normalize    把 `<pre class="out">` 运行结果框并进代码块，写成 `// 输出：…`
                     （手机上两个框会让人反复横滑；并进代码后只有一个框）
  3) --inject <库>  按 front 精确匹配，把外部代码库里的示例代码灌进没有代码的卡
                     库可以是 .py（BANK 字典）或 .json（嵌套/扁平都行），幂等

代码库格式（两种都支持）：

    # 按页分组（脚本 SDK 里最常见）
    BANK = {"01": {"变量为什么要声明类型？": {"code": "int n = 10;  // 注释"}}}
    # 扁平（只按 front 匹配）
    {"变量为什么要声明类型？": "int n = 10;  // 注释"}
    # 需要替换旧代码时加 replace: true
    {"变量为什么要声明类型？": {"code": "...", "replace": True}}

运行（技能根目录下）：

    python3 scripts/inline_code.py --cards $OUT/gen/cards.json --stats
    python3 scripts/inline_code.py --cards $OUT/gen/cards.json --normalize
    python3 scripts/inline_code.py --cards $OUT/gen/cards.json --inject plan/codebank
"""

import argparse
import html
import importlib.util
import json
import os
import re
import sys

CODE_BLOCK_RE = re.compile(r'(?is)<pre\s+class="code"[^>]*>(.*?)</pre>')
OUT_BLOCK_RE = re.compile(r'(?is)<pre\s+class=["\']out["\'][^>]*>(.*?)</pre>')
COMMENT_RE = re.compile(r"(//|#|/\*|<!--|--\s)")
PRINT_RE = re.compile(r"(System\.out\.print|console\.log|print\(|fmt\.Print|echo )")
OUTPUT_RE = re.compile(r"(输出|OUTPUT)[\s:：]")
FIELDS = ("front", "back", "extra", "text")


# ---------------------------------------------------------------- 工具函数


def strip_tags(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or ""))


def block_lines(block):
    body = re.sub(r"(?is)<code[^>]*>|</code>", "", block or "")
    body = html.unescape(re.sub(r"(?i)<br\s*/?>", "\n", body))
    return [ln.rstrip() for ln in body.split("\n") if ln.strip()]


def format_output(raw):
    """把运行结果原文排成代码注释：多行用 `//      ` 对齐续行。"""
    rows = [r.rstrip() for r in strip_tags(raw).split("\n")]
    while rows and not rows[0].strip():
        rows.pop(0)
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        return ""
    first = "// 输出：" + rows[0].strip()
    rest = ["//      " + r.strip() for r in rows[1:]]
    return "\n".join([first] + rest)


def merge_out_blocks(text):
    """把同一个字段里的 `<pre class="out">` 并进它前面最近的代码块，返回 (新文本, 合并数)。"""
    if not text:
        return text, 0
    n = 0
    while True:
        m = OUT_BLOCK_RE.search(text)
        if not m:
            return text, n
        before = text[:m.start()]
        codes = list(CODE_BLOCK_RE.finditer(before))
        if not codes:  # 没有代码块可并，删掉结果框避免出现裸框
            text = text[:m.start()] + text[m.end():]
            n += 1
            continue
        cb = codes[-1]
        note = format_output(m.group(1))
        inner = cb.group(1).rstrip()
        new_block = '<pre class="code">' + inner + ("\n" + note if note else "") + "</pre>"
        text = text[:cb.start()] + new_block + text[cb.end():]
        # 结果框在原位置（代码块之后），重新定位后再删
        m2 = OUT_BLOCK_RE.search(text, len(text[:cb.start()]) + len(new_block))
        if m2:
            text = text[:m2.start()] + text[m2.end():]
        n += 1


# ---------------------------------------------------------------- 代码库加载


def _load_py(path):
    spec = importlib.util.spec_from_file_location("codebank_mod", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "BANK", None)


def load_bank(target):
    """读代码库目录或单文件，返回扁平字典 {front: {code, replace}}。"""
    paths = []
    if os.path.isdir(target):
        for name in sorted(os.listdir(target)):
            if name.endswith((".py", ".json")):
                paths.append(os.path.join(target, name))
    else:
        paths.append(target)
    flat, dup = {}, []
    for p in paths:
        data = _load_py(p) if p.endswith(".py") else json.load(open(p, encoding="utf-8"))
        if not isinstance(data, dict):
            raise SystemExit("%s 里没有字典（.py 需要 BANK = {...}）" % p)
        # 嵌套（页 → front → spec）或扁平（front → spec/字符串）都摊平
        nested = (bool(data)
                  and all(isinstance(v, dict) for v in data.values())
                  and not any("code" in v for v in data.values()))
        entries = {}
        if nested:
            for page, sub in data.items():
                for front, spec in sub.items():
                    entries[front] = spec
        else:
            entries = data
        for front, spec in entries.items():
            spec = {"code": spec} if isinstance(spec, str) else dict(spec or {})
            if not str(spec.get("code") or "").strip():
                continue
            if front in flat:
                dup.append(front)
            flat[front] = spec
    return flat, paths, dup


# ---------------------------------------------------------------- 三类动作


def stats(cards):
    rows, with_anno, with_out, worst = [], 0, 0, ("", 0)
    for c in cards:
        text = "\n".join(str(c.get(k) or "") for k in FIELDS)
        blocks = CODE_BLOCK_RE.findall(text)
        if not blocks:
            rows.append(c)
            continue
        first = blocks[0]
        lines = block_lines(first)
        if COMMENT_RE.search(first):
            with_anno += 1
        if PRINT_RE.search(first) and (
                OUTPUT_RE.search(first)
                or re.search(r"(输出|结果|打印)", strip_tags(c.get("back") or "") + strip_tags(c.get("extra") or ""))):
            with_out += 1
        for ln in lines:
            if len(ln) > worst[1]:
                worst = (ln, len(ln))
    total = len(cards)
    return {
        "cards": total,
        "with_code": total - len(rows),
        "no_code": len(rows),
        "coverage": round(100.0 * (total - len(rows)) / max(1, total), 1),
        "annotation_rate": round(100.0 * with_anno / max(1, total - len(rows)), 1),
        "output_rate": round(100.0 * with_out / max(1, total - len(rows)), 1),
        "max_line": worst[1],
        "max_line_sample": worst[0][:70],
        "no_code_samples": [str(c.get("front") or c.get("text") or "")[:40] for c in rows[:8]],
    }


def normalize(cards):
    changed, merged = [], 0
    for c in cards:
        for k in FIELDS:
            if k not in c:
                continue
            new, n = merge_out_blocks(str(c.get(k) or ""))
            if n:
                c[k] = new
                merged += n
                changed.append(c.get("guid") or c.get("front") or "")
    return {"merged_blocks": merged, "cards_changed": len(set(changed))}


def inject(cards, bank):
    """按 front（cloze 用 text）匹配，给没有代码的卡补示例代码。"""
    hit, skipped, missed = [], [], []
    used = set()
    for c in cards:
        key = str(c.get("front") or c.get("text") or "")
        spec = bank.get(key)
        if not spec:
            continue
        used.add(key)
        code = str(spec["code"]).strip("\n")
        block = '<pre class="code">' + code + "</pre>"
        is_cloze = str(c.get("type") or "") == "cloze"
        # 填空卡的挖空在 text 里，代码只能放 Extra（答案面）
        store = "extra" if is_cloze else "back"
        cur = str(c.get(store) or "")
        if CODE_BLOCK_RE.search(cur):
            if not spec.get("replace"):
                skipped.append(key)
                continue
            new, _ = merge_out_blocks(CODE_BLOCK_RE.sub(block, cur))
            c[store] = new
            hit.append(key)
            continue
        c[store] = (cur.rstrip() + "\n" + block).strip() if cur.strip() else block
        hit.append(key)
    for key in bank:
        if key not in used:
            missed.append(key)
    return {"injected": len(hit), "skipped": len(skipped), "unmatched_bank_entries": len(missed),
            "unmatched_samples": missed[:5]}


def main():
    ap = argparse.ArgumentParser(description="知识卡示例代码：统计 / 结果并入 / 批量补代码")
    ap.add_argument("--cards", required=True, help="cards.json（merge 的产物）")
    ap.add_argument("--stats", action="store_true", help="只统计，不改文件")
    ap.add_argument("--normalize", action="store_true", help="把 <pre class=\"out\"> 并进代码块")
    ap.add_argument("--inject", metavar="BANK", help="代码库目录或单文件（.py/.json）")
    ap.add_argument("--out", help="另存路径；不给就原地改（会自动留 .bak）")
    ap.add_argument("--dry-run", action="store_true", help="只报告，不写文件")
    args = ap.parse_args()

    path = os.path.abspath(os.path.expanduser(args.cards))
    cfg = json.load(open(path, encoding="utf-8"))
    cards = cfg["cards"] if isinstance(cfg, dict) and "cards" in cfg else cfg
    report = {}

    if args.stats or not (args.normalize or args.inject):
        report["stats"] = stats(cards)
    if args.normalize:
        report["normalize"] = normalize(cards)
    if args.inject:
        bank, files, dup = load_bank(os.path.abspath(os.path.expanduser(args.inject)))
        report["bank"] = {"entries": len(bank), "files": [os.path.basename(f) for f in files],
                          "duplicate_fronts": len(dup)}
        report["inject"] = inject(cards, bank)

    if report.get("normalize") or report.get("inject"):
        if args.dry_run:
            report["written"] = None
        else:
            out = os.path.abspath(os.path.expanduser(args.out)) if args.out else path
            if out == path and os.path.isfile(path + ".bak") is False:
                os.replace(path, path + ".bak")
            with open(out, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=1)
            report["written"] = out
            report["stats_after"] = stats(cards)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
