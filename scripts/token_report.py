#!/usr/bin/env python3
"""确定性的文本 token 估算（纯标准库、只读），用于量化比较任务包/审核包的上下文开销。

口径说明（工程对比用，非模型账单精确值，不同分词器数值会有偏差）：
- 非 ASCII 字符（中文正文与中文标点）：每字符计 1 token；
- ASCII 字母数字标识符连续段：按每 3.5 字符 1 token 估算（至少 1）；
- 换行计 0.5 token，空白序列计 0.2 token，其余 ASCII 标点每字符计 1 token。
"""
import argparse
import json
from pathlib import Path

def estimate_tokens(text):
    """返回文本的确定性估算 token 数（口径见模块 docstring）。"""
    return round(_scan(text))


def _scan(text):
    total, i, n = 0.0, 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            j = i
            while j < n and text[j].isspace():
                j += 1
            ws = text[i:j]
            total += ws.count("\n") * 0.5 + (len(ws) - ws.count("\n")) * 0.2
            i = j
        elif ord(ch) >= 128:
            total += 1.0
            i += 1
        elif ch.isalnum() or ch == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_") and ord(text[j]) < 128:
                j += 1
            total += max(1.0, (j - i) / 3.5)
            i = j
        else:
            total += 1.0
            i += 1
    return total


def measure_file(path):
    text = Path(path).read_text(encoding="utf-8")
    return {"path": str(path), "chars": len(text),
            "utf8_bytes": len(text.encode("utf-8")),
            "est_tokens": round(_scan(text))}


def measure_files(paths):
    rows = [measure_file(p) for p in paths]
    total = {"chars": sum(r["chars"] for r in rows),
             "utf8_bytes": sum(r["utf8_bytes"] for r in rows),
             "est_tokens": sum(r["est_tokens"] for r in rows)}
    return {"files": rows, "total": total}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("paths", nargs="+", help="要测量的文本/JSON/Markdown 文件路径")
    args = ap.parse_args(argv)
    print(json.dumps(measure_files(args.paths), ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
