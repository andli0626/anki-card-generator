#!/usr/bin/env python3
"""确保 genanki 可用（装到缓存目录，不动系统 Python）。

本机实测：`pip install --user` 会报 "User site-packages are disabled"；
`pip install --target <dir>` 可用。统一用 --target 然后注入 sys.path。

用法：
  python3 ensure_genanki.py           # 缺则装，打印依赖目录
  python3 ensure_genanki.py --check   # 只检查，不安装
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_apkg import deps_dir, ensure_genanki  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    target = deps_dir()
    if args.check:
        sys.path.insert(0, target)
        try:
            import genanki
            payload = {"ok": True, "deps": target,
                       "version": getattr(genanki, "__version__", "unknown")}
        except ImportError:
            payload = {"ok": False, "deps": target}
        print(json.dumps(payload, ensure_ascii=False))
        sys.exit(0 if payload["ok"] else 1)

    ensure_genanki()
    import genanki
    print(json.dumps({"ok": True, "deps": target,
                      "version": getattr(genanki, "__version__", "unknown")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
