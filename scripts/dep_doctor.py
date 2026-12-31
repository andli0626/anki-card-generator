#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""依赖体检：一次性报告 Python 包与外部二进制的缺项及安装建议（只读探测，不安装）。

权威清单是仓库根的 requirements.txt（与 .github/workflows/ci.yml 对齐）；本脚本是其运行时探测面。
用法：
    python3 scripts/dep_doctor.py            # 人读报告；有必选缺项时退出码 1
    python3 scripts/dep_doctor.py --json     # 机读 JSON：python_packages / binaries / missing / hints
    python3 scripts/dep_doctor.py --check-only   # 同默认，但静默，仅以退出码表达结果
"""

import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# Python 包：import 名 -> pip 安装名（与 requirements.txt 对齐）
PYTHON_PACKAGES = {
    "genanki": "genanki",
    "PIL": "pillow",
    "pypdf": "pypdf",
    "yaml": "pyyaml",
    "numpy": "numpy",
    "playwright": "playwright",
}

# 可选 Python 包：缺失只提示，不影响退出码
OPTIONAL_PACKAGES = {
    "objc": "pyobjc-framework-Cocoa pyobjc-framework-Quartz",
}


def _is_mac():
    return sys.platform == "darwin"


def _chrome_path():
    if not _is_mac():
        c = shutil.which("google-chrome") or shutil.which("chromium")
        return c
    for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium"):
        if os.path.exists(p):
            return p
    return None


def _drawio_path():
    c = shutil.which("drawio")
    if c:
        return c
    if _is_mac() and os.path.exists("/Applications/draw.io.app"):
        return "/Applications/draw.io.app"
    return None


def binaries():
    """返回 [(名称, 是否必选, 探测函数, 安装建议)]。"""
    return [
        ("dot (graphviz)", True, lambda: shutil.which("dot"),
         "brew install graphviz  |  apt-get install graphviz"),
        ("textutil (macOS 自带)", _is_mac(), lambda: shutil.which("textutil") if _is_mac() else "n/a",
         "仅 macOS；系统自带，缺失说明系统异常"),
        ("cwebp (libwebp)", True, lambda: shutil.which("cwebp"),
         "brew install webp  |  apt-get install webp"),
        ("Google Chrome", True, _chrome_path,
         "安装 Chrome（专题 poster 0 积分链路与页面截图依赖）"),
        ("draw.io", False, _drawio_path,
         "brew install --cask drawio（工程图/纸感图方言之一）"),
        ("node", False, lambda: shutil.which("node"),
         "brew install node（draw.io CLI 与部分渲染用）"),
        ("swiftc (macOS)", False, lambda: shutil.which("swiftc") if _is_mac() else "n/a",
         "brew install swift（weread_ocr.swift 编译用）"),
    ]


def probe_python(packages):
    found, missing = {}, []
    for mod, pip_name in packages.items():
        try:
            importlib.import_module(mod)
            found[pip_name] = True
        except Exception:
            found[pip_name] = False
            missing.append(pip_name)
    return found, missing


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="输出机读 JSON")
    ap.add_argument("--check-only", action="store_true", help="静默，仅用退出码表达结果")
    args = ap.parse_args(argv)

    py_found, py_missing = probe_python(PYTHON_PACKAGES)
    opt_found, opt_missing = probe_python(OPTIONAL_PACKAGES)
    bins = []
    bin_missing = []
    for name, required, probe, hint in binaries():
        ok = bool(probe())
        bins.append({"name": name, "required": required, "ok": ok})
        if required and not ok:
            bin_missing.append({"name": name, "hint": hint})

    required_py_missing = [p for p in py_missing]
    hints = []
    if required_py_missing:
        hints.append("pip install -r requirements.txt  # 缺: " + " ".join(sorted(set(required_py_missing))))
    if _is_mac() and opt_missing:
        hints.append("pip install " + " ".join(opt_missing) + "  # 可选（macOS 截图/OCR）")
    for item in bin_missing:
        hints.append("%s: %s" % (item["name"], item["hint"]))

    missing = bool(required_py_missing or bin_missing)
    result = {
        "python_packages": py_found,
        "optional_python_packages": opt_found,
        "binaries": bins,
        "missing_required": bool(missing),
        "hints": hints,
        "requirements_file": "requirements.txt",
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif not args.check_only:
        print("== Python 包 ==")
        for mod, pip_name in PYTHON_PACKAGES.items():
            print("  [{}] {}".format("OK" if py_found[pip_name] else "缺", pip_name))
        for mod, pip_name in OPTIONAL_PACKAGES.items():
            print("  [{}|可选] {}".format("OK" if opt_found[pip_name] else "缺", pip_name))
        print("== 外部二进制 ==")
        for b in bins:
            print("  [{}{}] {}".format("OK" if b["ok"] else "缺", "" if b["required"] else "|可选", b["name"]))
        print("== 安装建议 ==")
        for h in hints:
            print("  - " + h)
        if not hints:
            print("  - 全部必选依赖已就绪")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
