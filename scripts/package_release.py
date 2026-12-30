#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""白名单确定性发行打包：只打包技能运行/验证需要的受控文件，产出根级 zip 与 sha256。

口径：
- 只允许顶层白名单文件（SKILL.md/README.md/VERSION/config.json/AGENTS.md/LESSONS.md）
  与白名单目录（scripts/styles/templates/references/docs/tests）；
  绝不含 .git/.github/.workbuddy*/.miora、缓存、apkg 产物、tests/code_diagram/review 本地产物。
- git 仓库内只取 `git ls-files` 已跟踪文件（防止维护者本机未跟踪草稿混入发布包）；
  非 git 源码目录按同一白名单规则遍历。
- zip 内路径为根级相对路径（SKILL.md、VERSION、scripts/...），文件按路径排序、固定时间戳，
  相同内容产出字节级一致的 zip，sha256 稳定可复核。

用法：
    python3 scripts/package_release.py --out anki-card-generator-v1.32.1.zip
"""
import argparse
import fnmatch
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ALLOWED_TOP_FILES = ("SKILL.md", "README.md", "VERSION", "config.json", "AGENTS.md", "LESSONS.md")
ALLOWED_TOP_DIRS = ("scripts", "styles", "templates", "references", "docs", "tests")
EXCLUDED_DIR_PARTS = {"__pycache__", ".git", ".github", ".idea", ".vscode", "node_modules",
                      ".task", ".code-review-graph", ".update-backup", ".sync-backup"}
EXCLUDED_PREFIXES = ("tests/code_diagram/review/",)
EXCLUDED_GLOBS = ("*.pyc", "*.pyo", "*.apkg", "*.miora", ".DS_Store")
FIXED_DATE_TIME = (2026, 1, 1, 0, 0, 0)


def is_allowed_rel(rel):
    if not rel or rel.startswith("/") or "\\" in rel or ".." in rel.split("/"):
        return False
    parts = rel.split("/")
    if any(p in EXCLUDED_DIR_PARTS for p in parts[:-1]):
        return False
    if any(rel.startswith(pref) for pref in EXCLUDED_PREFIXES):
        return False
    if any(fnmatch.fnmatch(parts[-1], g) for g in EXCLUDED_GLOBS):
        return False
    if len(parts) == 1:
        return parts[0] in ALLOWED_TOP_FILES
    return parts[0] in ALLOWED_TOP_DIRS


def collect_release_files(root):
    root = Path(root)
    files = None
    if (root / ".git").exists():
        p = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        if p.returncode == 0:
            files = [x for x in p.stdout.split("\x00") if x]
    if files is None:
        files = []
        for dp, dn, fn in os.walk(str(root)):
            dn[:] = [d for d in dn if d not in EXCLUDED_DIR_PARTS]
            for f in fn:
                files.append(Path(dp, f).relative_to(root).as_posix())
    out = sorted(set(rel for rel in files if is_allowed_rel(rel) and (root / rel).is_file()))
    required = ("SKILL.md", "VERSION", "config.json", "styles/paper/style.css")
    for req in required:
        if req not in out:
            raise SystemExit("发行包缺少必需文件：%s" % req)
    return out


def build_zip(root, out_path):
    root = Path(root)
    out_path = Path(out_path)
    rel_files = collect_release_files(root)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()
    with zipfile.ZipFile(str(out_path), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in rel_files:
            full = root / rel
            mode = 0o755 if (full.stat().st_mode & 0o111) else 0o644
            zi = zipfile.ZipInfo(rel, date_time=FIXED_DATE_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o100000 | mode) << 16
            z.writestr(zi, full.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    data = out_path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    sidecar = out_path.with_suffix(out_path.suffix + ".sha256")
    sidecar.write_text("%s  %s\n" % (sha, out_path.name), encoding="utf-8")
    return {"path": str(out_path), "sha256": sha, "size": len(data), "files": len(rel_files),
            "sha256_file": str(sidecar)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="anki-card-generator 白名单确定性发行打包")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]), help="仓库根目录")
    ap.add_argument("--out", required=True, help="输出 zip 路径")
    args = ap.parse_args(argv)
    res = build_zip(args.root, args.out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
