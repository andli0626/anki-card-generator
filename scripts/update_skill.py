#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki-card-generator 自更新：从 GitHub Release 下载并原地升级已安装的技能。

用法（脚本就在技能目录里，装到哪都能自更新）：

    python3 scripts/update_skill.py            # 检查，有新版就装
    python3 scripts/update_skill.py --check    # 只检查，不动文件（有新版退出码 10）
    python3 scripts/update_skill.py --force    # 忽略版本比较，强制重装同一版本
    python3 scripts/update_skill.py --dry-run  # 打印将要做什么，不落盘
    python3 scripts/update_skill.py --rollback # 回滚到上一次更新前的快照
    python3 scripts/update_skill.py --channel prerelease   # 连预发布一起看
    python3 scripts/update_skill.py --mirror https://ghfast.top    # 走加速前缀

设计口径：
- 版本号以仓库根目录的 `VERSION` 为唯一来源；Release tag 必须等于 `v<VERSION>`。
- 优先用 `git`（干净工作区、有 origin 时，增量、最省流量）；否则下载 Release 资产 zip 覆盖安装。
- 覆盖前一定先备份到 `<技能目录>/.update-backup/<时间戳>/`，可用 `--rollback` 还原。
- 用户自己的东西不覆盖：`config.json`（除非 --reset-config）、`.git`、`__pycache__`、`*.pyc`、`*.apkg`、`.update-backup`。
- 只用标准库；网络失败会重试一次并给出可操作的下一步，不静默失败。

退出码：0 成功 / 2 出错 / 10 有新版本（仅 --check）/ 11 已是最新（仅 --check）
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

DEFAULT_REPO = "andli0626/anki-card-generator"
SKILL_NAME = "anki-card-generator"
UA = "anki-card-generator-updater/1.0 (+https://github.com/%s)" % DEFAULT_REPO

# 覆盖安装时保留的本地文件 / 目录
KEEP_DIRS = {".git", "__pycache__", ".update-backup", ".idea", ".vscode"}
KEEP_GLOBS = ("*.pyc", "*.apkg", "*.tsv", "*.log")


def _unescape(name):
    """rsync 会把非打印/多字节字符写成 \\#ooo（八进制），这里还原成可读文本。"""
    def rep(m):
        try:
            return chr(int(m.group(1), 8))
        except ValueError:
            return m.group(0)
    return re.sub(r"\\#(\d{3})", rep, name).encode("latin-1", "ignore").decode("utf-8", "ignore") or name


def log(msg=""):
    print(msg, flush=True)


def parse_version(text):
    """'v1.0.0' / '1.0.0' / '2026.12' → (1, 0, 0)。非数字段按 0 处理。"""
    nums = re.findall(r"\d+", str(text or "").strip())
    return tuple(int(n) for n in nums) if nums else (0,)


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
    # 老版本没有 VERSION 文件：从 SKILL.md frontmatter 兜底
    skill = Path(root) / "SKILL.md"
    if skill.exists():
        m = re.search(r"^version:\s*(\S+)", skill.read_text(encoding="utf-8", errors="ignore"), re.M)
        if m:
            return m.group(1).strip()
    return "0"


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
                raise SystemExit("GitHub API 限流或被拒（%s）。%s" % (e.code, body))
            last = "HTTP %s %s" % (e.code, body)
        except Exception as e:  # 网络抖动
            last = "%s: %s" % (type(e).__name__, e)
        if i < retries:
            time.sleep(2)
    raise SystemExit("访问 GitHub 失败：%s\n可以试试 --mirror https://ghfast.top 或稍后再跑。" % last)


def download(url, dest, token=None, timeout=60, retries=2):
    last = None
    for i in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        if token and "api.github.com" in url:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
                total = r.headers.get("Content-Length")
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
                raise SystemExit("下载地址不存在（404）：%s" % url)
            last = "HTTP %s" % e.code
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, e)
        if i < retries:
            time.sleep(3)
    raise SystemExit("下载失败：%s（%s）" % (last, url))


def pick_release(repo, channel, token):
    """返回 (tag, version, zip_url, html_url)。channel=stable 只看正式版。"""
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
    ver = tag[1:] if tag[:1] in ("v", "V") else tag
    assets = rel.get("assets") or []
    zip_asset = next((a for a in assets if (a.get("name") or "").endswith(".zip")), None)
    if zip_asset:
        zip_url = zip_asset.get("browser_download_url")
    else:
        # 没挂资产就退回源码归档
        zip_url = rel.get("zipball_url") or "https://codeload.github.com/%s/zip/refs/tags/%s" % (repo, tag)
    return tag, ver, zip_url, rel.get("html_url")


def extract_zip(zip_path, out_dir):
    with zipfile.ZipFile(zip_path) as z:
        bad = z.testzip()
        if bad:
            raise SystemExit("压缩包损坏：%s" % bad)
        z.extractall(out_dir)
    entries = [p for p in Path(out_dir).iterdir() if p.name != "__MACOSX"]
    # GitHub 源码归档是「单层目录」，Release 资产一般是根级文件
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return Path(out_dir)


def snapshot(dest, label="before"):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bak_root = Path(dest) / ".update-backup"
    bak = bak_root / ("%s-%s" % (stamp, label))
    bak_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(dest, bak, ignore=shutil.ignore_patterns(
        ".git", "__pycache__", "*.pyc", "*.apkg", ".update-backup"), dirs_exist_ok=False)
    (bak_root / "latest.txt").write_text(bak.name, encoding="utf-8")
    return bak


def _is_kept(rel_path, reset_config):
    parts = Path(rel_path).parts
    if any(p in KEEP_DIRS for p in parts):
        return True
    name = parts[-1]
    if not reset_config and len(parts) == 1 and name == "config.json":
        return True
    import fnmatch
    return any(fnmatch.fnmatch(name, g) for g in KEEP_GLOBS)


def sync_tree(src, dest, reset_config=False, dry_run=False, keep_extra=False):
    """把 src 内容同步到 dest：新增/覆盖；keep_extra=False 时删掉 src 里已不存在的旧文件（保留 KEEP 名单）。"""
    src, dest = Path(src), Path(dest)
    changed = {"added": 0, "updated": 0, "removed": 0, "removed_files": []}
    if shutil.which("rsync"):
        cmd = ["rsync", "-a", "--checksum", "--itemize-changes",
               "--exclude=.git", "--exclude=__pycache__", "--exclude=.update-backup",
               "--exclude=.idea", "--exclude=.vscode",
               "--exclude=*.pyc", "--exclude=*.apkg", "--exclude=*.tsv", "--exclude=*.log"]
        if not keep_extra:
            cmd.append("--delete")
        if not reset_config:
            cmd.append("--exclude=/config.json")
        if dry_run:
            cmd.append("--dry-run")
        cmd += [str(src) + "/", str(dest) + "/"]
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if out.returncode != 0:
            raise SystemExit("rsync 失败：%s" % out.stderr.strip())
        for line in out.stdout.splitlines():
            # rsync 新文件是 >f+++++++++（9 个加号）；macOS 自带的 openrsync 只给
            # 7 个加号，必须按前缀判「新增」，否则新装的脚本会被统计成「覆盖」。
            if re.match(r"^>f\++", line):
                changed["added"] += 1
            elif line.startswith(">f"):
                changed["updated"] += 1
            elif line.startswith("*deleting"):
                changed["removed"] += 1
                changed["removed_files"].append(_unescape(line.split(" ", 1)[-1].strip()))
        return changed

    # 没有 rsync（Windows 常见）：手写同步
    src_files = {}
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        if any(part in KEEP_DIRS for part in rel.parts):
            continue
        if p.is_file() and not _is_kept(rel, reset_config):
            src_files[str(rel)] = p
    for rel, sp in src_files.items():
        dp = dest / rel
        if dp.exists() and dp.read_bytes() == sp.read_bytes():
            continue
        if not dry_run:
            dp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sp, dp)
        changed["updated" if dp.exists() else "added"] += 1
    for p in dest.rglob("*"):
        rel = p.relative_to(dest)
        if p.is_file() and str(rel) not in src_files and not _is_kept(rel, reset_config):
            if not dry_run:
                p.unlink()
            changed["removed"] += 1
    return changed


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


def git_update(dest, tag, dry_run=False):
    """干净仓库走增量更新：fetch tag 后 fast-forward 到该 tag。

    用 --ff-only 而不是 checkout -B：只前进、不覆盖本地分支指针，
    分支有分叉时直接放弃改走 Release 资产，不会把用户自己的提交藏起来。
    """
    def run(*args):
        return subprocess.run(["git", "-C", str(dest)] + list(args),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=180)

    if dry_run:
        return True, "会执行 git fetch --tags && git merge --ff-only %s" % tag
    r = run("fetch", "--tags", "--prune", "origin")
    if r.returncode != 0:
        return False, "git fetch 失败：%s" % r.stderr.strip()
    if run("rev-parse", "--verify", "refs/tags/" + tag).returncode != 0:
        return False, "远端没有 tag %s" % tag
    r = run("merge", "--ff-only", tag)
    if r.returncode != 0:
        return False, "当前分支无法快进到 %s（有本地提交或分叉）" % tag
    return True, "已快进到 %s（git 增量更新）" % tag


def cmd_rollback(dest, dry_run=False):
    bak_root = Path(dest) / ".update-backup"
    latest = bak_root / "latest.txt"
    if not latest.exists():
        if (Path(dest) / ".git").exists():
            raise SystemExit("这次是用 git 更新的，没有文件快照。回滚请用：\n"
                             "  git -C \"%s\" checkout --detach <上一个 tag>" % dest)
        raise SystemExit("没有可回滚的快照（%s 不存在）" % bak_root)
    target = bak_root / latest.read_text(encoding="utf-8").strip()
    if not target.is_dir():
        raise SystemExit("快照目录缺失：%s" % target)
    log("回滚到 %s" % target.name)
    if dry_run:
        log("[dry-run] 会用该快照覆盖 %s" % dest)
        return 0
    # 回滚同样不删目标里多出来的文件，避免把回滚变成又一次误删
    sync_tree(target, dest, reset_config=False, keep_extra=True)
    log("已回滚。当前 VERSION = %s" % read_version(dest))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="anki-card-generator 自更新（GitHub Release）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="例：python3 scripts/update_skill.py --check")
    ap.add_argument("--repo", default=os.environ.get("ANKI_SKILL_REPO", DEFAULT_REPO),
                    help="GitHub 仓库 owner/name，默认 %s" % DEFAULT_REPO)
    ap.add_argument("--dir", default=os.environ.get("ANKI_SKILL_DIR"),
                    help="技能安装目录，默认=脚本所在技能根目录")
    ap.add_argument("--check", action="store_true", help="只检查版本，不改文件")
    ap.add_argument("--force", action="store_true", help="同版本也重新安装")
    ap.add_argument("--dry-run", action="store_true", help="演练，不落盘")
    ap.add_argument("--rollback", action="store_true", help="回滚到上次更新前的快照")
    ap.add_argument("--reset-config", action="store_true", help="连 config.json 一起覆盖为仓库默认")
    ap.add_argument("--prune", action="store_true",
                    help="清理上游已删除的本地文件（默认保留，避免误删你自己加的东西）")
    ap.add_argument("--channel", choices=["stable", "prerelease"], default="stable")
    ap.add_argument("--mirror", default=os.environ.get("ANKI_SKILL_MIRROR", ""),
                    help="下载加速前缀，如 https://ghfast.top")
    ap.add_argument("--token", default=os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"),
                    help="GitHub token（可选，避免 API 限流）")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    ap.add_argument("--quiet", action="store_true", help="只输出结论")
    args = ap.parse_args(argv)
    if args.json:
        args.quiet = True  # JSON 模式只吐一段结构化结果

    dest = Path(args.dir or Path(__file__).resolve().parent.parent).resolve()
    if not (dest / "SKILL.md").exists():
        raise SystemExit("目标目录不像技能根目录（缺 SKILL.md）：%s" % dest)

    if args.rollback:
        return cmd_rollback(dest, args.dry_run)

    local = read_version(dest)
    if not args.quiet:
        log("技能目录：%s" % dest)
        log("本地版本：%s" % local)

    rel = pick_release(args.repo, args.channel, args.token)
    if not rel:
        raise SystemExit("仓库 %s 还没有发布版本。先在本地打 tag 并 push（v<版本号>），"
                         "或用 .github/workflows/release.yml 自动发布。" % args.repo)
    tag, remote_ver, zip_url, html_url = rel
    if not args.quiet:
        log("远端版本：%s（%s）" % (remote_ver, html_url or tag))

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
                            "tag": tag, "url": html_url, "asset": zip_url}, ensure_ascii=False))
        else:
            log("有新版本 %s（当前 %s）。升级：python3 scripts/update_skill.py" % (remote_ver, local))
        return 10

    plan = "git" if (is_git_repo(dest) and git_clean(dest)) else "release"
    if args.dry_run and not args.quiet:
        log("[dry-run] 更新方式：%s" % ("git 增量" if plan == "git" else "下载 Release 资产覆盖"))
        log("[dry-run] 资产：%s" % zip_url)
        return 0

    result = {"status": "updated", "from": local, "to": remote_ver, "method": plan,
              "dir": str(dest), "backup": None, "changed": {}}

    if plan == "git":
        ok, msg = git_update(dest, tag, args.dry_run)
        if ok:
            log(msg)
            result["changed"] = {"note": "git"}
            result["backup"] = None
        else:
            log("git 更新不可用（%s），改用 Release 资产覆盖。" % msg)
            plan = "release"
            result["method"] = "release"

    if plan == "release":
        with tempfile.TemporaryDirectory(prefix="anki-skill-update-") as tmp:
            zp = Path(tmp) / "release.zip"
            url = (args.mirror.rstrip("/") + "/" + zip_url) if args.mirror else zip_url
            log("下载：%s" % url)
            size = download(url, zp, args.token)
            if not args.quiet:
                log("下载完成：%.1f KB" % (size / 1024.0))
            src = extract_zip(zp, Path(tmp) / "x")
            ver_in_zip = read_version(src)
            if cmp_version(ver_in_zip, remote_ver) != 0:
                log("警告：包内 VERSION=%s 与 Release tag=%s 不一致，继续以 tag 为准。" % (ver_in_zip, tag))
            if not (src / "SKILL.md").exists():
                raise SystemExit("包结构不对：缺少 SKILL.md，已中止（未改动任何文件）。")
            bak = snapshot(dest)
            result["backup"] = str(bak)
            log("已备份到：%s" % bak)
            changed = sync_tree(src, dest, reset_config=args.reset_config,
                                keep_extra=not args.prune)
            (dest / "VERSION").write_text(remote_ver + "\n", encoding="utf-8")
            result["changed"] = changed
            log("已更新：新增 %d / 覆盖 %d / 删除 %d 个文件"
                % (changed.get("added", 0), changed.get("updated", 0), changed.get("removed", 0)))
            gone = changed.get("removed_files") or []
            if gone:
                log("被删除的旧文件（上游已不含）：%s%s"
                    % (", ".join(gone[:12]), " …" if len(gone) > 12 else ""))

    after = read_version(dest)
    result["version"] = after
    if args.json:
        log(json.dumps(result, ensure_ascii=False))
    else:
        log("完成：%s → %s" % (local, after))
        if plan == "release":
            log("回滚：python3 scripts/update_skill.py --rollback")
    return 0


if __name__ == "__main__":
    sys.exit(main())
