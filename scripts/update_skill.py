#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki-card-generator 安全原子自更新：从 GitHub Release 校验并升级已安装技能。

用法（脚本就在技能目录里，装到哪都能自更新）：

    python3 scripts/update_skill.py            # 检查，有新版就装
    python3 scripts/update_skill.py --check    # 只检查，不动文件（有新版退出码 10，已最新 11）
    python3 scripts/update_skill.py --force    # 忽略版本比较，强制重装同一版本
    python3 scripts/update_skill.py --dry-run  # 打印将要做什么，不落盘
    python3 scripts/update_skill.py --rollback # 回滚到上一次更新前的快照
    python3 scripts/update_skill.py --channel prerelease
    python3 scripts/update_skill.py --mirror https://ghfast.top

安全口径（P0 硬约束）：
- 版本号唯一来源：包内 `VERSION` 必须等于 Release tag 去掉前导 v 后的字符串，不一致硬中止（不降级为警告）。
- Release 资产若带 GitHub `digest`（sha256:...）或传入 `--asset-sha256`，下载后必须 sha256 匹配才解压。
- git 模式只拉规范远端 `https://github.com/<repo>.git` 的指定 tag，并核对 commit SHA（不盲目信任本地 origin 配置）。
- 资产模式先在 `<dest.parent>` 同文件系统 staging 目录完整解压并校验（SKILL.md、VERSION、全部 .py 语法编译），
  通过后才对 `dest` 做「临时文件 + os.replace」原子写入；任何一步异常自动用快照恢复。
- 快照存放在 `dest` 外部兄弟目录 `<dest.parent>/.anki-card-generator-backups/`（防递归、不随覆盖被删）；
  回滚精确恢复所有旧文件并删除本次新增的文件，同时兼容旧版 `<dest>/.update-backup/` 快照。
- 默认不删除 `dest` 里上游没有的文件（保护 `.task/` 等用户产物）；`--prune` 也只清理「上次受控清单里有、
  本次包里没有」的受控文件，绝不删除未知用户文件；`config.json` 默认保留；绝不把 `.git` 复制进 zip 安装目录。
- 写操作（更新与回滚）持有外部跨进程锁 `<dest.parent>/.anki-card-generator-update.lock`（`O_CREAT|O_EXCL` + token
  校验释放）：活进程持有的锁绝不强抢；仅当持有 PID 已退出，或锁无有效 PID 且超过 `LOCK_STALE_SECONDS` 才回收。
- 仅在持锁后清理 `dest.parent` 下超过 `STAGING_ORPHAN_SECONDS`（默认 24 小时）的孤儿 `.anki-skill-update-*`
  目录；绝不跟随或删除符号链接、绝不删除新 staging 或 `dest` 本身。

退出码：0 成功 / 2 出错 / 10 有新版本（仅 --check）/ 11 已是最新（仅 --check）
"""

import argparse
import contextlib
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

DEFAULT_REPO = "andli0626/anki-card-generator"
SKILL_NAME = "anki-card-generator"
UA = "anki-card-generator-updater/2.0 (+https://github.com/%s)" % DEFAULT_REPO
BACKUP_DIRNAME = ".anki-card-generator-backups"
LOCK_FILENAME = ".anki-card-generator-update.lock"
STAGING_PREFIX = ".anki-skill-update-"
LOCK_STALE_SECONDS = 3600
STAGING_ORPHAN_SECONDS = 24 * 3600

# 覆盖安装与快照都不触碰 / 不打包的目录
KEEP_DIRS = {".git", "__pycache__", ".update-backup", BACKUP_DIRNAME, ".idea", ".vscode"}
KEEP_GLOBS = ("*.pyc", "*.apkg", "*.tsv", "*.log")


class UpdateError(Exception):
    """业务/校验/网络错误：由 main 统一转成退出码 2 与可选 JSON 错误输出。"""


def log(msg=""):
    print(msg, flush=True)


def parse_version(text):
    """'v1.0.0' / '1.0.0' → (1, 0, 0)。非数字段忽略。"""
    nums = re.findall(r"\d+", str(text or "").strip())
    return tuple(int(n) for n in nums) if nums else (0,)


def norm_ver(text):
    s = str(text or "").strip()
    if s[:1] in ("v", "V"):
        s = s[1:]
    return s.strip()


def cmp_version(a, b):
    a, b = parse_version(a), parse_version(b)
    n = max(len(a), len(b))
    a = a + (0,) * (n - len(a))
    b = b + (0,) * (n - len(b))
    return (a > b) - (a < b)


def read_version(root):
    p = Path(root) / "VERSION"
    if p.exists():
        return (p.read_text(encoding="utf-8").strip().splitlines() or [""])[0].strip()
    skill = Path(root) / "SKILL.md"
    if skill.exists():
        m = re.search(r"^version:\s*(\S+)", skill.read_text(encoding="utf-8", errors="ignore"), re.M)
        if m:
            return m.group(1).strip()
    return "0"


def sha256_file(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def http_json(url, token=None, timeout=20, retries=2):
    last = None
    for i in range(retries + 1):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "application/vnd.github+json",
        })
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")[:300]
            if e.code == 404:
                return None
            if e.code in (403, 429):
                raise UpdateError("GitHub API 限流或被拒（%s）。%s" % (e.code, body))
            last = "HTTP %s %s" % (e.code, body)
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, e)
        if i < retries:
            time.sleep(2)
    raise UpdateError("访问 GitHub 失败：%s\n可以试试 --mirror https://ghfast.top 或稍后再跑。" % last)


def download(url, dest, token=None, timeout=60, retries=2):
    last = None
    for i in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        if token and "api.github.com" in url:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
                done = 0
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
            if done == 0:
                raise IOError("下载内容为空")
            return done
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise UpdateError("下载地址不存在（404）：%s" % url)
            last = "HTTP %s" % e.code
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, e)
        if i < retries:
            time.sleep(3)
    raise UpdateError("下载失败：%s（%s）" % (last, url))


def pick_release(repo, channel="stable", token=None):
    """返回 dict(tag, version, zip_url, zip_name, html_url, digest, size, source_zip)。"""
    base = "https://api.github.com/repos/%s" % repo
    rel = http_json(base + "/releases/latest", token)
    if not rel and channel == "stable":
        rel_list = http_json(base + "/releases?per_page=10", token) or []
        rel = next((r for r in rel_list if not r.get("draft") and not r.get("prerelease")), None)
    if channel == "prerelease":
        rel_list = http_json(base + "/releases?per_page=10", token) or []
        cand = [r for r in rel_list if not r.get("draft")]
        if cand:
            rel = cand[0]
    if not rel:
        return None
    tag = rel.get("tag_name") or ""
    ver = norm_ver(tag)
    assets = rel.get("assets") or []
    want_name = "%s-%s.zip" % (SKILL_NAME, tag)
    zip_asset = next((a for a in assets if a.get("name") == want_name), None)
    if zip_asset is None:
        zip_asset = next((a for a in assets if (a.get("name") or "").endswith(".zip")), None)
    digest = None
    if zip_asset:
        zip_url = zip_asset.get("browser_download_url")
        zip_name = zip_asset.get("name")
        size = zip_asset.get("size")
        raw_d = zip_asset.get("digest") or ""
        if isinstance(raw_d, str) and raw_d.lower().startswith("sha256:"):
            cand = raw_d.split(":", 1)[1].strip().lower()
            if re.fullmatch(r"[0-9a-f]{64}", cand):
                digest = cand
        source_zip = False
    else:
        zip_url = rel.get("zipball_url") or "https://codeload.github.com/%s/zip/refs/tags/%s" % (repo, tag)
        zip_name = "%s-%s.zip" % (SKILL_NAME, tag)
        size = None
        source_zip = True
    return {"tag": tag, "version": ver, "zip_url": zip_url, "zip_name": zip_name,
            "html_url": rel.get("html_url"), "digest": digest, "size": size, "source_zip": source_zip}


def _safe_zip_member(name):
    norm = name.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return False
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    return bool(parts) and ".." not in parts


def extract_zip(zip_path, out_dir):
    try:
        with zipfile.ZipFile(str(zip_path)) as z:
            bad = z.testzip()
            if bad:
                raise UpdateError("压缩包损坏：%s" % bad)
            for info in z.infolist():
                if not _safe_zip_member(info.filename):
                    raise UpdateError("压缩包含越界或不安全路径，已中止：%s" % info.filename)
                # 拒绝符号链接条目（data filter 也会处理，双保险）
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise UpdateError("压缩包含符号链接条目，已中止：%s" % info.filename)
            try:
                z.extractall(str(out_dir), filter="data")
            except TypeError:  # Python < 3.12 无 filter 参数（前面已逐项校验路径）
                z.extractall(str(out_dir))
    except UpdateError:
        raise
    except (zipfile.BadZipFile, OSError, EOFError, ValueError) as exc:
        raise UpdateError("压缩包无法读取或解压失败：%s" % exc)
    entries = [p for p in Path(out_dir).iterdir() if p.name != "__MACOSX"]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return Path(out_dir)


# ------------------------------------------------------------------ 外部快照与回滚
def external_backup_root(dest):
    return Path(dest).parent / BACKUP_DIRNAME


def _snapshot_excluded(rel_path):
    parts = Path(rel_path).parts
    if any(p in KEEP_DIRS for p in parts):
        return True
    name = parts[-1]
    return any(fnmatch.fnmatch(name, g) for g in KEEP_GLOBS)


def _list_files(base):
    out = []
    for p in Path(base).rglob("*"):
        if p.is_file() and not p.is_symlink():
            rel = p.relative_to(base).as_posix()
            if not _snapshot_excluded(rel):
                out.append(rel)
    return sorted(out)


def _is_safe_rel(rel):
    if not isinstance(rel, str) or not rel or "\\" in rel or rel.startswith("/"):
        return False
    parts = rel.split("/")
    return all(p not in ("", ".", "..") for p in parts) and parts[0] != ".git"


def _atomic_copy_bytes(src_file, dst_file):
    dst_file = Path(dst_file)
    dst_file.parent.mkdir(parents=True, exist_ok=True)
    data = Path(src_file).read_bytes()
    fd, tmp = tempfile.mkstemp(prefix=".upd-tmp-", dir=str(dst_file.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, 0o755 if (src_file.stat().st_mode & 0o111) else 0o644)
        os.replace(tmp, dst_file)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _write_meta_atomic(bak, meta):
    meta_p = Path(bak) / "meta.json"
    tmp = meta_p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, meta_p)


def snapshot(dest, label="before", version_after=None, method="release", git_head_before=None,
             planned_files=None):
    """在 dest 外部的兄弟目录做完整快照（不复制 .git/缓存），返回快照目录。

    planned_files（staging 里的全部相对路径）若提供，会在写入 dest 之前就把
    「本次计划新增的文件 = planned_files - pre_files」原子写入 meta.json——
    即使 sync_tree 中途断电/崩溃，恢复函数也知道该删掉哪些半写入的新文件。
    """
    dest = Path(dest)
    bak_root = external_backup_root(dest)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = "%s-%s" % (stamp, label)
    bak = bak_root / name
    n = 1
    while bak.exists():
        n += 1
        bak = bak_root / ("%s-%d" % (name, n))
    tree = bak / "tree"
    tree.mkdir(parents=True)
    for rel in _list_files(dest):
        src_p = dest / rel
        dst_p = tree / rel
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_p, dst_p)
    pre_files = sorted(str(p.relative_to(tree).as_posix()) for p in tree.rglob("*") if p.is_file())
    pre_set = set(pre_files)
    created = sorted(set(planned_files or []) - pre_set) if planned_files is not None else []
    meta = {"version_before": read_version(dest), "version_after": version_after,
            "method": method, "git_head_before": git_head_before,
            "pre_files": pre_files, "post_files": None, "created_files": created}
    _write_meta_atomic(bak, meta)
    tmp_latest = bak_root / ("latest.%s.tmp" % os.getpid())
    tmp_latest.write_text(bak.name + "\n", encoding="utf-8")
    os.replace(tmp_latest, bak_root / "latest.txt")
    return bak


def _finalize_snapshot_meta(bak, dest):
    meta_p = Path(bak) / "meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    post_files = _list_files(dest)
    meta["post_files"] = post_files
    meta["created_files"] = sorted(set(meta.get("created_files") or []) | (set(post_files) - set(meta.get("pre_files") or [])))
    _write_meta_atomic(bak, meta)


def _restore_snapshot(bak_dir, dest, legacy=False):
    bak_dir, dest = Path(bak_dir), Path(dest)
    tree = bak_dir if legacy else (bak_dir / "tree")
    meta_p = bak_dir / "meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if (meta_p.is_file() and not legacy) else {}
    pre_set = set(meta.get("pre_files") or [])
    # 优先删「本次新建」的文件；post_files 存在时以 post_files - pre_files 兜底
    to_del = set(meta.get("created_files") or [])
    for rel in meta.get("post_files") or []:
        if rel not in pre_set:
            to_del.add(rel)
    for rel in sorted(to_del):
        if _is_safe_rel(rel):
            p = dest / rel
            if p.is_file() and not p.is_symlink():
                p.unlink()
    restored = 0
    for p in tree.rglob("*"):
        if p.is_file():
            rel = p.relative_to(tree).as_posix()
            if not _is_safe_rel(rel):
                continue
            _atomic_copy_bytes(p, dest / rel)
            restored += 1
    return restored


def _find_latest_snapshot(dest):
    dest = Path(dest)
    ext_root = external_backup_root(dest)
    ext_latest = ext_root / "latest.txt"
    if ext_latest.is_file():
        name = ext_latest.read_text(encoding="utf-8").strip()
        cand = ext_root / name
        if name and (cand / "tree").is_dir():
            return cand, False
    # 兼容旧版更新器留在 <dest>/.update-backup/ 里的快照
    legacy_root = dest / ".update-backup"
    legacy_latest = legacy_root / "latest.txt"
    if legacy_latest.is_file():
        name = legacy_latest.read_text(encoding="utf-8").strip()
        cand = legacy_root / name
        if name and cand.is_dir() and not cand.is_symlink():
            return cand, True
    return None, False


def cmd_rollback(dest, dry_run=False, quiet=False):
    dest = Path(dest)
    target, legacy = _find_latest_snapshot(dest)
    if target is None:
        if (dest / ".git").exists():
            raise UpdateError("没有找到快照。若是 git 模式更新，可执行：\n"
                              "  git -C \"%s\" reset --keep <上一个提交>" % dest)
        raise UpdateError("没有可回滚的快照（外部备份目录 %s 与旧目录均不存在）" % external_backup_root(dest))
    if not quiet:
        log("回滚到 %s" % target)
    if dry_run:
        if not quiet:
            log("[dry-run] 将用该快照精确还原 %s" % dest)
        return 0
    restored = _restore_snapshot(target, dest, legacy=legacy)
    if not quiet:
        log("已回滚（还原 %d 个文件）。当前 VERSION = %s" % (restored, read_version(dest)))
    return 0


# ------------------------------------------------------------------ 受控同步与托管清单
def _is_kept(rel_path, reset_config):
    rel_str = Path(rel_path).as_posix()
    if _snapshot_excluded(rel_str):
        return True
    name = Path(rel_str).name
    if not reset_config and rel_str == "config.json":
        return True
    return False


def _managed_manifest_path(dest):
    return external_backup_root(dest) / "managed-manifest.json"


def _load_managed_manifest(dest):
    mp = _managed_manifest_path(dest)
    if not mp.is_file():
        return []
    try:
        data = json.loads(mp.read_text(encoding="utf-8"))
        files = data.get("files") if isinstance(data, dict) else None
        return [r for r in files if _is_safe_rel(r)] if isinstance(files, list) else []
    except (ValueError, OSError):
        return []


def _write_managed_manifest(dest, src):
    # config.json 属用户配置，不写入托管清单以免 prune 触碰
    files = sorted(r for r in _list_files(src) if r != "config.json")
    mp = _managed_manifest_path(dest)
    mp.parent.mkdir(parents=True, exist_ok=True)
    tmp = mp.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"files": sorted(files)}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, mp)


def sync_tree(src, dest, reset_config=False, dry_run=False, keep_extra=True, prune_files=None):
    """把已验证的 staging 目录 src 原子写入 dest（不调用 rsync，跨平台一致）。

    - 永不复制/覆盖 .git；config.json 在 reset_config=False 时保留目标原值。
    - keep_extra=True 时不删除任何目标多余文件；keep_extra=False 时也只删 prune_files
      （由调用方按托管清单计算），绝不删除未知用户文件（如 .task/ 产物）。
    """
    src, dest = Path(src), Path(dest)
    changed = {"added": 0, "updated": 0, "removed": 0, "removed_files": []}
    src_files = {}
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        rel_posix = rel.as_posix()
        if any(part in KEEP_DIRS for part in rel.parts) or p.is_symlink():
            continue
        if p.is_file() and not _is_kept(rel_posix, reset_config):
            src_files[rel_posix] = p

    for rel, sp in sorted(src_files.items()):
        dp = dest / rel
        if dp.is_symlink() or (dp.exists() and dp.is_dir()):
            raise UpdateError("目标路径被非普通文件占用，拒绝覆盖：%s" % dp)
        if dp.is_file() and dp.read_bytes() == sp.read_bytes():
            continue
        if not dry_run:
            _atomic_copy_bytes(sp, dp)
        changed["updated" if dp.exists() else "added"] += 1

    if not keep_extra and prune_files:
        for rel in sorted(set(prune_files)):
            if not _is_safe_rel(rel) or rel == "config.json" or rel in src_files:
                continue
            dp = dest / rel
            if dp.is_file() and not dp.is_symlink():
                if not dry_run:
                    dp.unlink()
                changed["removed"] += 1
                changed["removed_files"].append(rel)
    return changed


def _verify_staged_tree(src, expected_version):
    src = Path(src)
    if not (src / "SKILL.md").is_file():
        raise UpdateError("包结构不对：缺少 SKILL.md，已中止（未改动任何文件）。")
    ver_file = src / "VERSION"
    if not ver_file.is_file():
        raise UpdateError("包结构不对：缺少 VERSION 文件，已中止（未改动任何文件）。")
    ver_in_pkg = ver_file.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    if norm_ver(ver_in_pkg) != norm_ver(expected_version):
        raise UpdateError("包内 VERSION=%s 与 Release tag 版本 %s 不一致，硬中止（未改动任何文件）。"
                          % (ver_in_pkg, expected_version))
    py_checked = 0
    for py in src.rglob("*.py"):
        rel = py.relative_to(src).as_posix()
        if any(part in KEEP_DIRS for part in rel.split("/")):
            continue
        try:
            compile(py.read_text(encoding="utf-8"), rel, "exec")
            py_checked += 1
        except SyntaxError as exc:
            raise UpdateError("包内 Python 文件语法错误（%s:%s），已中止：%s" % (rel, exc.lineno, exc.msg))
    return py_checked


# ------------------------------------------------------------------ git 增量模式
def is_git_repo(dest):
    return (Path(dest) / ".git").exists() and shutil.which("git") is not None


def git_clean(dest):
    try:
        out = subprocess.run(["git", "-C", str(dest), "status", "--porcelain"],
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=30)
        return out.returncode == 0 and not out.stdout.strip()
    except Exception:
        return False


def git_update(dest, tag, remote_ver, repo=DEFAULT_REPO, dry_run=False):
    """固定规范 GitHub 远端 fetch 指定 tag，并核对 peeled commit SHA 后才 --ff-only。

    不读取也不修改本地 origin 配置（避免从 Gitee/localhost 镜像拉到同名旧 tag）。
    """
    url = "https://github.com/%s.git" % repo

    def run(*args):
        return subprocess.run(["git", "-C", str(dest)] + list(args),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=180)

    if dry_run:
        return True, "会从规范远端 %s fetch %s 并核对 commit SHA 后 git merge --ff-only" % (url, tag)

    ls = subprocess.run(["git", "ls-remote", url, "refs/tags/" + tag, "refs/tags/" + tag + "^{}"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if ls.returncode != 0:
        return False, "git ls-remote 失败：%s" % (ls.stderr or "").strip()[:200]
    refs = {}
    for line in (ls.stdout or "").splitlines():
        parts = line.strip().split()
        if len(parts) == 2:
            refs[parts[1]] = parts[0]
    expected_sha = refs.get("refs/tags/" + tag + "^{}") or refs.get("refs/tags/" + tag)
    if not expected_sha:
        return False, "远端没有 tag %s" % tag

    pre_head_r = run("rev-parse", "HEAD")
    pre_head = pre_head_r.stdout.strip() if pre_head_r.returncode == 0 else None

    r = run("fetch", "--no-tags", url, "refs/tags/" + tag)
    if r.returncode != 0:
        return False, "git fetch 失败：%s" % (r.stderr or "").strip()[:200]
    fetched_r = run("rev-parse", "FETCH_HEAD^{commit}")
    fetched_sha = fetched_r.stdout.strip() if fetched_r.returncode == 0 else ""
    if fetched_sha != expected_sha:
        return False, "拉到的 tag 提交 %s 与 ls-remote 校验值 %s 不一致" % (fetched_sha[:12], expected_sha[:12])
    r = run("merge", "--ff-only", expected_sha)
    if r.returncode != 0:
        return False, "当前分支无法快进到 %s（有本地提交或分叉）" % tag
    head_after = run("rev-parse", "HEAD").stdout.strip()
    ver_after = read_version(dest)
    if head_after != expected_sha or norm_ver(ver_after) != norm_ver(remote_ver):
        if pre_head:
            run("reset", "--keep", pre_head)
        return False, "快进后 HEAD 或 VERSION 与目标不一致（VERSION=%s），已回退" % ver_after
    return True, "已快进到 %s（commit %s，git 增量更新）" % (tag, expected_sha[:12])


def _repo_git_head(dest):
    try:
        out = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"],
                             capture_output=True, text=True, encoding="utf-8", timeout=15)
        return out.stdout.strip() if out.returncode == 0 else None
    except Exception:
        return None


# ------------------------------------------------------------------ 跨进程锁与孤儿 staging 清理
def _pid_alive(pid):
    """PID 是否仍存活（权限不足按存活保守处理，绝不因探测异常误判死锁）。"""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True
    return True


def _lock_state(lock_path, now=None):
    """返回 (is_stale, pid_or_none, raw_bytes_or_None)；不跟随软链，异常一律保守按不陈旧处理。"""
    now = time.time() if now is None else now
    try:
        st = os.lstat(str(lock_path))
    except OSError:
        return False, None, None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return False, None, None
    try:
        raw = Path(lock_path).read_bytes()
    except OSError:
        return False, None, None
    try:
        info = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        info = None
    pid = info.get("pid") if isinstance(info, dict) else None
    if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
        # 有明确属主 PID：只有进程已退出才回收，活进程持有的锁永不过期强抢
        return (not _pid_alive(pid)), pid, raw
    # 无有效 PID（空文件/损坏 JSON）：仅在超过宽限期后回收，避免误删刚创建尚未写完的锁
    return (max(0.0, now - st.st_mtime) > LOCK_STALE_SECONDS), None, raw


def _try_reclaim_stale_lock(lock_path, now=None):
    stale, _pid, raw = _lock_state(lock_path, now=now)
    if not stale or raw is None:
        return False
    try:
        # 删除前复核内容未变化，缩小「判定陈旧后被新进程替换」的竞态窗口
        if Path(lock_path).read_bytes() != raw:
            return False
        os.unlink(str(lock_path))
        return True
    except OSError:
        return False


def _release_owned_lock(lock_path, token):
    """只释放仍由自己持有（token 匹配且非软链）的锁，防止删掉已被接管的新锁。"""
    try:
        st = os.lstat(str(lock_path))
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            return
        cur = json.loads(Path(lock_path).read_text(encoding="utf-8"))
        if isinstance(cur, dict) and cur.get("token") == token:
            os.unlink(str(lock_path))
    except (OSError, ValueError, UnicodeDecodeError):
        pass


@contextlib.contextmanager
def update_lock(dest):
    """对 dest 的跨进程互斥锁（位于 dest 外部父目录，O_CREAT|O_EXCL 原子创建）。"""
    dest = Path(dest).resolve()
    lock_path = dest.parent / LOCK_FILENAME
    token = uuid.uuid4().hex
    acquired = False
    for _ in range(3):
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            if _try_reclaim_stale_lock(lock_path):
                continue
            _stale, pid, _raw = _lock_state(lock_path)
            holder = ("PID=%s" % pid) if pid else "属主未知"
            raise UpdateError(
                "另一更新/回滚进程正在运行（%s，锁文件 %s），本次中止未改动任何文件。"
                "请等待其结束；若确认对应 PID 已退出但仍被占用，请稍后重试。" % (holder, lock_path))
        try:
            payload = json.dumps({"pid": os.getpid(), "token": token,
                                  "dest": str(dest), "created_at": time.time()},
                                 ensure_ascii=False).encode("utf-8")
            with os.fdopen(fd, "wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
        except Exception:
            try:
                os.unlink(str(lock_path))
            except OSError:
                pass
            raise
        acquired = True
        break
    if not acquired:
        raise UpdateError("无法获取更新锁：%s" % lock_path)
    try:
        yield lock_path
    finally:
        _release_owned_lock(lock_path, token)


def cleanup_orphan_staging(dest, max_age_seconds=STAGING_ORPHAN_SECONDS, now=None):
    """清理 dest.parent 下超时的孤儿 staging 目录，返回已清理路径列表（失败静默跳过，不阻断更新）。

    安全边界：只处理 STAGING_PREFIX 开头、非软链的真实目录；目录树内最新 mtime 未超阈值、
    或解析后等于 dest 本身的候选一律保留。仅应在持有 update_lock 后调用。
    """
    dest = Path(dest)
    now = time.time() if now is None else now
    removed = []
    try:
        candidates = sorted(dest.parent.glob(STAGING_PREFIX + "*"))
    except OSError:
        return removed
    dest_real = dest.resolve()
    for entry in candidates:
        try:
            st = os.lstat(str(entry))
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
                continue
            if entry.resolve() == dest_real:
                continue
            latest_mtime = st.st_mtime
            for root, dirs, files in os.walk(str(entry), followlinks=False):
                for name in dirs + files:
                    try:
                        latest_mtime = max(latest_mtime, os.lstat(os.path.join(root, name)).st_mtime)
                    except OSError:
                        pass
            if now - latest_mtime < max_age_seconds:
                continue
            st2 = os.lstat(str(entry))
            if stat.S_ISLNK(st2.st_mode) or not stat.S_ISDIR(st2.st_mode):
                continue
            shutil.rmtree(str(entry))
            removed.append(str(entry))
        except OSError:
            continue
    return removed


# ------------------------------------------------------------------ CLI 主流程
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="anki-card-generator 自更新（GitHub Release）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="例：python3 scripts/update_skill.py --check")
    ap.add_argument("--repo", default=os.environ.get("ANKI_SKILL_REPO", DEFAULT_REPO),
                    help="GitHub 仓库 owner/name，默认 %s" % DEFAULT_REPO)
    ap.add_argument("--dir", default=os.environ.get("ANKI_SKILL_DIR"),
                    help="技能安装目录，默认=脚本所在技能根目录")
    ap.add_argument("--check", action="store_true", help="只报告，不改文件")
    ap.add_argument("--force", action="store_true", help="同版本也重新安装")
    ap.add_argument("--dry-run", action="store_true", help="演练，不落盘")
    ap.add_argument("--rollback", action="store_true", help="回滚到上次更新前的快照")
    ap.add_argument("--reset-config", action="store_true", help="连 config.json 一起覆盖为仓库默认")
    ap.add_argument("--prune", action="store_true",
                    help="按上次托管清单清理上游已删除的受控文件（默认全部保留，绝不删未知用户文件）")
    ap.add_argument("--asset-sha256", default=os.environ.get("ANKI_SKILL_ASSET_SHA256", ""),
                    help="显式指定资产 zip 的 sha256（16 进制 64 位），优先级高于 API digest")
    ap.add_argument("--channel", choices=["stable", "prerelease"], default="stable")
    ap.add_argument("--mirror", default=os.environ.get("ANKI_SKILL_MIRROR", ""),
                    help="下载加速前缀，如 https://ghfast.top（sha256 仍按 GitHub API digest 校验）")
    ap.add_argument("--token", default=os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"),
                    help="GitHub token（可选，避免 API 限流）")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    ap.add_argument("--quiet", action="store_true", help="只输出结论")
    args = ap.parse_args(argv)
    if args.json:
        args.quiet = True

    try:
        expected_sha = args.asset_sha256.strip().lower() or None
        if expected_sha and not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
            raise UpdateError("--asset-sha256 必须是 64 位十六进制字符串")

        dest = Path(args.dir or Path(__file__).resolve().parent.parent).resolve()
        if not (dest / "SKILL.md").is_file():
            raise UpdateError("目标目录不像技能根目录（缺 SKILL.md）：%s" % dest)

        if args.rollback:
            if args.dry_run:
                rc = cmd_rollback(dest, True, quiet=args.quiet)
            else:
                with update_lock(dest):
                    cleanup_orphan_staging(dest)
                    rc = cmd_rollback(dest, False, quiet=args.quiet)
            if args.json:
                log(json.dumps({"status": "rolled-back" if not args.dry_run else "dry-run-rollback",
                                "dir": str(dest), "version": read_version(dest)}, ensure_ascii=False))
            return rc

        local = read_version(dest)
        if not args.quiet:
            log("技能目录：%s" % dest)
            log("本地版本：%s" % local)

        rel = pick_release(args.repo, args.channel, args.token)
        if not rel:
            raise UpdateError("仓库 %s 还没有发布版本。先在规范 GitHub 远端打 tag 并推（v<版本号>），"
                              "由 .github/workflows/release.yml 自动发布。" % args.repo)
        tag, remote_ver, zip_url, html_url = rel["tag"], rel["version"], rel["zip_url"], rel["html_url"]
        expected_sha = expected_sha or rel["digest"]
        if not args.quiet:
            log("远端版本：%s（%s）" % (remote_ver, html_url or tag))
            if expected_sha:
                log("资产 sha256：%s" % expected_sha)

        newer = cmp_version(remote_ver, local) > 0
        if not newer and not args.force:
            if args.json:
                log(json.dumps({"status": "up-to-date", "local": local, "remote": remote_ver,
                                "dir": str(dest)}, ensure_ascii=False))
            else:
                log("已是最新版本，无需更新。")
            return 11 if args.check else 0

        if args.check:
            if args.json:
                log(json.dumps({"status": "update-available", "local": local, "remote": remote_ver,
                                "tag": tag, "url": html_url, "asset": zip_url,
                                "sha256": expected_sha}, ensure_ascii=False))
            else:
                log("有新版本 %s（当前 %s）。升级：python3 scripts/update_skill.py" % (remote_ver, local))
            return 10

        plan = "git" if (is_git_repo(dest) and git_clean(dest)) else "release"
        if args.dry_run and not args.quiet:
            log("[dry-run] 更新方式：%s" % ("git 增量" if plan == "git" else "下载 Release 资产覆盖"))
            log("[dry-run] 资产：%s" % zip_url)
            log("[dry-run] 快照目录（外部）：%s" % external_backup_root(dest))
        if args.dry_run:
            if args.json:
                log(json.dumps({"status": "dry-run", "method": plan, "from": local, "to": remote_ver,
                                "asset": zip_url, "sha256": expected_sha, "dir": str(dest)},
                               ensure_ascii=False))
            return 0

        with update_lock(dest):
            # 等锁期间其他进程可能已完成同版本更新：非 force 且版本已到位时直接幂等返回
            current_now = read_version(dest)
            if not args.force and current_now != local and cmp_version(remote_ver, current_now) <= 0:
                if args.json:
                    log(json.dumps({"status": "up-to-date", "local": current_now, "remote": remote_ver,
                                    "dir": str(dest)}, ensure_ascii=False))
                else:
                    log("另一进程已完成更新到 %s，无需重复写入。" % current_now)
                return 0
            removed_orphans = cleanup_orphan_staging(dest)
            if removed_orphans and not args.quiet:
                log("已清理 %d 个超时孤儿 staging 目录" % len(removed_orphans))

            result = {"status": "updated", "from": local, "to": remote_ver, "method": plan,
                      "dir": str(dest), "backup": None, "changed": {}}

            if plan == "git":
                ok, msg = git_update(dest, tag, remote_ver, repo=args.repo, dry_run=False)
                if ok:
                    if not args.quiet:
                        log(msg)
                    result["changed"] = {"note": "git", "version": read_version(dest)}
                else:
                    if not args.quiet:
                        log("git 更新不可用（%s），改用经校验的 Release 资产。" % msg)
                    plan = "release"
                    result["method"] = "release"

            if plan == "release":
                # staging 与快照都放在 dest 同级（同文件系统、且不进 dest 内部防递归）
                work = Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=str(dest.parent)))
                try:
                    zp = work / rel["zip_name"]
                    url = (args.mirror.rstrip("/") + "/" + zip_url) if args.mirror else zip_url
                    if not args.quiet:
                        log("下载：%s" % url)
                    size = download(url, zp, args.token)
                    if rel["size"] and abs(size - int(rel["size"])) > 0:
                        # size 字段在经代理重打包或源码 zip 时可能不一致，仅记录不硬判；sha256 才是硬依据
                        pass
                    if expected_sha:
                        actual_sha = sha256_file(zp)
                        if actual_sha != expected_sha:
                            raise UpdateError("下载包 sha256 校验失败：期望 %s，实际 %s（已中止，未改动任何文件）"
                                              % (expected_sha, actual_sha))
                        result["sha256"] = actual_sha
                    else:
                        result["sha256"] = sha256_file(zp)
                        if not args.quiet:
                            log("提示：上游资产未提供 sha256 digest，已记录实测 sha256=%s" % result["sha256"])

                    extracted = extract_zip(zp, work / "x")
                    # 在 staging 完整组装目标内容并验证（config.json 也先备好）
                    stage = work / "stage"
                    shutil.copytree(extracted, stage, ignore=shutil.ignore_patterns(*KEEP_DIRS, "*.pyc", "*.apkg"))
                    py_count = _verify_staged_tree(stage, remote_ver)
                    if not args.reset_config and (dest / "config.json").is_file():
                        shutil.copy2(dest / "config.json", stage / "config.json")
                    if not args.quiet:
                        log("staging 校验通过（%d 个 Python 文件语法 OK，VERSION=%s）" % (py_count, remote_ver))

                    stage_files = [p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()]
                    bak = snapshot(dest, label="v%s-before-v%s" % (local, remote_ver),
                                   version_after=remote_ver, method="release",
                                   planned_files=stage_files)
                    result["backup"] = str(bak)
                    if not args.quiet:
                        log("已在外部目录备份快照：%s" % bak)

                    try:
                        old_managed = _load_managed_manifest(dest)
                        changed = sync_tree(stage, dest, reset_config=args.reset_config,
                                            dry_run=False, keep_extra=not args.prune,
                                            prune_files=old_managed)
                        _write_managed_manifest(dest, stage)
                        after_now = read_version(dest)
                        if norm_ver(after_now) != norm_ver(remote_ver) or not (dest / "SKILL.md").is_file():
                            raise UpdateError("写入后版本校验失败（VERSION=%s）" % after_now)
                        _finalize_snapshot_meta(bak, dest)
                    except UpdateError:
                        _restore_snapshot(bak, dest, legacy=False)
                        raise
                    except Exception as exc:
                        _restore_snapshot(bak, dest, legacy=False)
                        raise UpdateError("更新过程出错，已自动用快照还原：%s" % exc)
                    result["changed"] = changed
                    if not args.quiet:
                        log("已更新：新增 %d / 覆盖 %d / 删除 %d 个文件"
                            % (changed.get("added", 0), changed.get("updated", 0), changed.get("removed", 0)))
                finally:
                    shutil.rmtree(work, ignore_errors=True)

            after = read_version(dest)
            if norm_ver(after) != norm_ver(remote_ver):
                raise UpdateError("更新结束后版本号异常：期望 %s，实际 %s" % (remote_ver, after))
            result["version"] = after
            if args.json:
                log(json.dumps(result, ensure_ascii=False))
            else:
                log("完成：%s → %s" % (local, after))
                if plan == "release":
                    log("回滚：python3 scripts/update_skill.py --rollback")
            return 0

    except UpdateError as e:
        if args.json:
            log(json.dumps({"status": "error", "error": str(e), "dir": args.dir or ""}, ensure_ascii=False))
        else:
            print("错误：%s" % e, file=sys.stderr, flush=True)
        return 2
    except Exception as e:  # 兜底：任何意外异常都不抛裸 traceback，统一退出码 2
        msg = "未预期的内部错误：%s: %s" % (type(e).__name__, e)
        if args.json:
            log(json.dumps({"status": "error", "error": msg, "dir": args.dir or ""}, ensure_ascii=False))
        else:
            print("错误：%s" % msg, file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main())
