#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sync_from_ankihub.py —— 把 AnkiHub 当前默认笔记样式（基础资产 + 已保存微调）同步进技能并发布新版本。

真源：AnkiHub 仓库（默认 /Volumes/SanDis1TB/WK/WK-Tools/tools-anki-help/anki-deck-manager）的
  内置样式资产 + manifest + tweak.rs 渲染规则 + 本机 settings.json 的 style_tweaks。
本脚本通过 AnkiHub 的 style_export dev bin（复用 tweak::render，字节确定性）拿 bundle，
再比对 / 写入技能默认 styles/paper/style.css，并联动指纹、版本号、升级说明、文档索引与运行副本。

触发原则（重要）：
  客户端（AnkiHub）改样式/微调只是本机草稿，不会自动同步或发布技能；
  写操作必须由用户主动触发并显式确认（交互终端 y/N，非交互必须带 --yes）。

用法（默认只读 --check）：
  python3 scripts/sync_from_ankihub.py --check                 # 只读比对 + 累积变更摘要（退出码 10=有差异）
  python3 scripts/sync_from_ankihub.py --check --json          # 机器可读状态（供 AnkiHub 技能发布区）
  python3 scripts/sync_from_ankihub.py --sync --dry-run        # 预览将写入什么（不写文件）
  python3 scripts/sync_from_ankihub.py --sync --yes            # 写入工作树草稿（不提交不发版）
  python3 scripts/sync_from_ankihub.py --release --yes         # 同步 + 门禁 + commit/tag + 运行副本
  python3 scripts/sync_from_ankihub.py --release --yes --push --yes --remotes github,origin
  python3 scripts/sync_from_ankihub.py --push --yes            # 推送已发布版本 + 等 GitHub Release
  python3 scripts/sync_from_ankihub.py --check --bundle-file /tmp/style-bundle.json

版本号：--bump auto（默认）仅微调变化→patch，资产/基础 CSS/版本变化或首次→minor；可 --bump minor|patch|major 覆盖。
退出码：0 一致/成功；10 有差异需同步（--check）；2 错误/未确认。
"""
import argparse
import contextlib
import datetime
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable or "/opt/homebrew/bin/python3.14"

DEFAULT_ANKIHUB = "/Volumes/SanDis1TB/WK/WK-Tools/tools-anki-help/anki-deck-manager"
DEFAULT_RUNTIME = ("/Users/lilin/Library/Application Support/DoubaoWork/Default/.doubaowork/"
                   "agent_mode/workspace/.user_skills/anki-card-generator")
BACKUP_ROOT = os.environ.get("ANKI_SYNC_BACKUP_ROOT",
                             "/Volumes/SanDis1TB/Soft/autodev/backups/runtime")
DEFAULT_ASSET = "paper-sheet-v2"
MANIFEST_NAME = ".skill-managed-manifest.json"
# 运行副本里永不覆盖/永不删除、也绝不跟随同步的本地产物与用户文件
RUNTIME_PROTECTED_FILES = {"config.json", MANIFEST_NAME}
RUNTIME_SKIP_DIRS = {".git", "__pycache__", ".task", ".code-review-graph", ".update-backup",
                     ".sync-backup", ".workbuddy-ai", ".workbuddy", ".idea", ".vscode", "node_modules"}
RUNTIME_SKIP_GLOBS = ("*.pyc", "*.apkg", ".DS_Store", "*.miora", "*.zip")

MARK_START = "<!-- STYLE-SYNC:START -->"
MARK_END = "<!-- STYLE-SYNC:END -->"
MARK_BLOCK = f"{MARK_START}\n{{body}}\n{MARK_END}"
MARKED_DOCS = ("styles/README.md", "SKILL.md", "references/delivery.md", "README.md")

STYLE_CSS = "styles/paper/style.css"
QFMT = "styles/paper/qfmt.html"
AFMT = "styles/paper/afmt.html"
RESTYLE = "scripts/anki_restyle.py"
MATRIX = "scripts/style_matrix.py"
STATE = "scripts/style_sync_state.json"
VERSION = "VERSION"
DOCS_INDEX = "docs/README.md"

# 发布时允许出现的改动白名单（相对技能根）
ALLOWED_RELEASE_FILES = {
    STYLE_CSS, RESTYLE, MATRIX, STATE, VERSION, DOCS_INDEX,
    "scripts/sync_from_ankihub.py",
    "tests/cards/test_style_sync.py",
    "docs/样式同步发布SOP.md",
    "docs/新手从0到1开发指南.md",
    "AGENTS.md",
    ".gitignore",
    *MARKED_DOCS,
}
ALLOWED_RELEASE_PREFIXES = ("docs/技能升级说明-",)


class SyncError(RuntimeError):
    pass


# ------------------------------------------------------------------ 基础工具
def sha1_8(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def md5_hex(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def size_info(css):
    return len(css), len(css.encode("utf-8")), len(css.splitlines())


def read_text(path):
    return Path(path).read_text(encoding="utf-8")


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def format_num(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        if float(v).is_integer():
            return str(int(v))
        return ("%.4f" % float(v)).rstrip("0").rstrip(".")
    return str(v)


def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return datetime.datetime.now().strftime("%Y-%m-%d")


def run_cmd(cmd, cwd=None, timeout=300, env=None):
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, timeout=timeout,
                          capture_output=True, text=True, env=env)


# ------------------------------------------------------------------ bundle 获取
def exporter_cmd(ankihub_repo, out_path, asset=None, settings=None, no_tweak=False):
    manifest = Path(ankihub_repo) / "src-tauri" / "Cargo.toml"
    if not manifest.exists():
        raise SyncError(f"找不到 AnkiHub 工程：{manifest}")
    cmd = ["cargo", "run", "--quiet", "--manifest-path", str(manifest), "--bin", "style_export", "--",
           "--out", str(out_path)]
    if asset:
        cmd += ["--asset", asset]
    if settings:
        cmd += ["--settings", str(Path(settings).expanduser())]
    if no_tweak:
        cmd += ["--no-tweak"]
    return cmd


def export_bundle(ankihub_repo, asset=None, settings=None, no_tweak=False):
    tmp = Path(tempfile.mkdtemp(prefix="ankihub-style-export-")) / "bundle.json"
    cmd = exporter_cmd(ankihub_repo, tmp, asset, settings, no_tweak)
    try:
        p = run_cmd(cmd, cwd=Path(ankihub_repo) / "src-tauri", timeout=600)
    except FileNotFoundError as e:
        raise SyncError(f"无法执行 cargo：{e}（可改用 --bundle-file 消费已导出的 bundle）")
    except subprocess.TimeoutExpired:
        raise SyncError("style_export 导出超时（600s）")
    if p.returncode != 0 or not tmp.exists():
        tail = (p.stderr or p.stdout or "").strip().splitlines()[-8:]
        raise SyncError("style_export 导出失败：\n" + "\n".join(tail))
    return json.loads(tmp.read_text(encoding="utf-8"))


def load_bundle(args):
    if args.bundle_file:
        data = json.loads(read_text(Path(args.bundle_file).expanduser()))
        if "effective" not in data or "css" not in data["effective"]:
            raise SyncError(f"bundle 文件格式不正确：{args.bundle_file}")
        return data
    return export_bundle(args.ankihub_repo, asset=args.asset, settings=args.settings,
                         no_tweak=args.no_tweak)


# ------------------------------------------------------------------ 样式与指纹解析
PARAMS_RE = re.compile(r"/\* params: (\{[^\n]*\}) \*/")


def parse_override_params(css):
    """解析 style.css 里 AnkiHub 微调覆盖层头部的 params JSON；没有覆盖层返回 {}。"""
    m = PARAMS_RE.search(css)
    if not m:
        return {}, False
    try:
        return json.loads(m.group(1)), True
    except ValueError as e:
        raise SyncError(f"style.css 覆盖层 params 行不是合法 JSON：{e}")


def style_digest(css):
    chars, nbytes, lines = size_info(css)
    return {"md5": md5_hex(css), "sha1_8": sha1_8(css), "chars": chars,
            "bytes": nbytes, "lines": lines}


def get_paper_sha(restyle_text):
    m = re.search(r'PAPER_SHA = "([0-9a-f]{8})"', restyle_text)
    if not m:
        raise SyncError("scripts/anki_restyle.py 找不到 PAPER_SHA")
    return m.group(1)


def diff_params(old, new):
    keys = sorted(set(old) | set(new))
    out = []
    for k in keys:
        a, b = old.get(k), new.get(k)
        if a != b:
            out.append((k, a, b))
    return out


def summarize_params(params, changed_keys=None):
    order = ["fontQuestion", "qLineHeight", "aLineHeight", "codeLineHeight", "metaFontPx",
             "cardRadius", "cardGapPx", "cardPadding", "cardPaddingY", "pagePaddingPx",
             "contentGapScale"]
    keys = list(changed_keys or [])
    if not keys:
        keys = [k for k in order if k in params]
    keys = keys[:6]
    if not keys:
        return "无微调"
    return "、".join(f"{k}={format_num(params.get(k))}" for k in keys)


def tweak_params_sha1(params):
    canonical = json.dumps(params, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(canonical.encode("utf-8")).hexdigest()


def template_issues(bundle, root):
    issues = []
    qfmt = read_text(Path(root) / QFMT) if (Path(root) / QFMT).exists() else ""
    afmt = read_text(Path(root) / AFMT) if (Path(root) / AFMT).exists() else ""
    req = bundle.get("asset", {}).get("requiresTemplate") or ""
    for cls in re.findall(r'class="([^"]+)"', req):
        if f'class="{cls}"' not in qfmt and f"class='{cls}'" not in qfmt:
            issues.append(f"{QFMT} 缺少 requiresTemplate 要求的 class=\"{cls}\"")
        if f'class="{cls}"' not in afmt and f"class='{cls}'" not in afmt:
            issues.append(f"{AFMT} 缺少 requiresTemplate 要求的 class=\"{cls}\"")
    if "divider" not in afmt:
        issues.append(f"{AFMT} 缺少答案分隔线 .divider（基础资产与覆盖层依赖它）")
    return issues


def read_state(root):
    p = Path(root) / STATE
    if not p.exists():
        return {}
    try:
        return json.loads(read_text(p))
    except ValueError:
        return {}


# ------------------------------------------------------------------ 只读比对
def check_report(bundle, root, explicit_asset=False):
    root = Path(root)
    css_path = root / STYLE_CSS
    reasons = []
    if not css_path.exists():
        raise SyncError(f"缺少 {STYLE_CSS}")
    cur_css = read_text(css_path)
    cur = style_digest(cur_css)
    eff = bundle["effective"]
    target = {"md5": eff["md5"], "sha1_8": eff["sha1_8"], "chars": eff["chars"],
              "bytes": eff["bytes"], "lines": eff["lines"]}
    same_css = (cur["md5"] == target["md5"])
    if not same_css:
        reasons.append(f"style.css 与 AnkiHub 当前有效样式不一致（{cur['md5'][:8]} → {target['md5'][:8]}）")
    old_params, had_override = parse_override_params(cur_css)
    new_params = bundle.get("tweakParams") or {}
    pdiff = diff_params(old_params, new_params)
    if pdiff:
        reasons.append("微调参数变化：" + "，".join(
            f"{k} {format_num(a) if a is not None else '∅'} → {format_num(b) if b is not None else '∅'}"
            for k, a, b in pdiff))

    restyle_text = read_text(root / RESTYLE)
    cur_sha = get_paper_sha(restyle_text)
    if cur_sha != eff["sha1_8"]:
        reasons.append(f"PAPER_SHA 不一致（{cur_sha} → {eff['sha1_8']}）")

    state = read_state(root)
    if not state:
        reasons.append(f"{STATE} 不存在（首次建立同步状态）")
    elif state.get("effectiveMd5") != eff["md5"]:
        reasons.append(f"同步状态 md5 过期（{str(state.get('effectiveMd5'))[:8]} → {eff['md5'][:8]}）")

    errors = []
    issues = template_issues(bundle, root)
    errors += issues

    asset_id = bundle.get("assetId")
    expected_asset = state.get("assetId") or DEFAULT_ASSET
    asset_warning = None
    if asset_id != expected_asset and not explicit_asset:
        asset_warning = (f"AnkiHub 当前默认资产是 {asset_id}（技能已同步的是 {expected_asset}）。"
                         f"如确认要把技能 paper 样式切到 {asset_id}，请显式加 --asset {asset_id}；"
                         "否则请在 AnkiHub 里把默认资产切回，或加 --asset 指定要同步的资产。")
        errors.append(asset_warning)

    return {
        "same_css": same_css,
        "changed": bool(reasons),
        "reasons": reasons,
        "param_diff": pdiff,
        "old_params": old_params,
        "had_override": had_override,
        "current": cur,
        "target": target,
        "current_sha": cur_sha,
        "template_issues": issues,
        "errors": errors,
        "state": state,
        "asset_id": asset_id,
        "asset_warning": asset_warning,
    }


# ------------------------------------------------------------------ 写入与联动
def bump_version(version, kind="minor"):
    parts = [int(x) for x in str(version).strip().split(".")]
    while len(parts) < 3:
        parts.append(0)
    major, minor, patch = parts[:3]
    if kind == "major":
        return f"{major + 1}.0.0"
    if kind == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def auto_bump(state, bundle):
    """按改动类型自动决定版本号：仅微调变化→patch；资产/基础 CSS/版本变化或首次→minor。

    返回 (kind, reason)。state 为同步前的 style_sync_state.json（无记录视为首次）。
    """
    state = state or {}
    a = (bundle or {}).get("asset") or {}
    base = (bundle or {}).get("base") or {}
    base_md5 = a.get("manifestMd5") or base.get("md5") or ""
    old_base = state.get("manifestMd5") or ""
    if not state.get("effectiveMd5"):
        return "minor", "首次同步（无历史同步记录）"
    if state.get("assetId") != bundle.get("assetId"):
        return "minor", f"默认资产变化（{state.get('assetId') or '∅'} → {bundle.get('assetId')}）"
    if old_base and base_md5 and old_base != base_md5:
        return "minor", "基础资产 CSS 变化（manifest md5 不同）"
    if state.get("assetVersion") and a.get("version") and state.get("assetVersion") != a.get("version"):
        return "minor", f"资产版本变化（{state.get('assetVersion')} → {a.get('version')}）"
    return "patch", "仅微调参数变化（基础资产与资产版本未变）"


def confirm_write(action, summary, yes=False, stdin=None, stdout=None):
    """写操作确认闸门：--yes 直接通过；交互终端 y/N（默认 N）；非交互直接拒绝（防误触/防自动触发）。"""
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    if yes:
        return True
    if summary:
        print(summary, file=stdout)
    try:
        interactive = bool(stdin.isatty())
    except Exception:  # noqa: BLE001
        interactive = False
    if not interactive:
        print("已拒绝：写操作必须由用户显式触发并确认（非交互环境请加 --yes，例如 --release --yes）。"
              "本次未做任何修改。", file=stdout)
        return False
    print("确认执行？[y/N] ", end="", file=stdout)
    try:
        stdout.flush()
        line = stdin.readline()
    except (EOFError, KeyboardInterrupt):
        return False
    return line.strip().lower() in ("y", "yes")


def push_precheck(root):
    """--push 前置校验：本地必须已发布（v<VERSION> tag 指向 HEAD）且工作树干净。"""
    root = Path(root)

    def git(*a):
        return run_cmd(["git", *a], cwd=root, timeout=30)

    if git("rev-parse", "--is-inside-work-tree").returncode != 0:
        return {"ok": False, "error": "技能目录不是 git 仓库，无法推送"}
    ver = read_text(root / VERSION).strip()
    tag = f"v{ver}"
    p = git("rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}")
    if p.returncode != 0:
        return {"ok": False, "error": f"本地尚未发布 {tag}：请先由你手动执行 --release --yes"}
    tag_commit = (p.stdout or "").strip()
    head = (git("rev-parse", "HEAD").stdout or "").strip()
    if tag_commit != head:
        return {"ok": False,
                "error": f"{tag} 未指向当前 HEAD（{tag_commit[:8]} ≠ {head[:8]}）：请先执行 --release --yes"}
    entries = git_status_entries(root)
    if entries:
        return {"ok": False, "error": "工作树有未提交改动：请先提交或清理后再推送（不会自动提交）"}
    return {"ok": True, "version": ver, "tag": tag}


def is_noop_release(report, entries, tag_at_head):
    """样式已一致 + 工作树干净 + 当前版本 tag 指向 HEAD → 真 no-op（不跑门禁/不提交/不动运行副本）。"""
    return (not report.get("changed")) and (not entries) and bool(tag_at_head)


def release_precheck(root, report):
    """--release 的只读预检：给出是否 no-op、当前版本/tag 状态。"""
    root = Path(root)

    def git(*a):
        return run_cmd(["git", *a], cwd=root, timeout=30)

    ver = read_text(root / VERSION).strip()
    tag = f"v{ver}"
    if git("rev-parse", "--is-inside-work-tree").returncode != 0:
        return {"noop": False, "version": ver, "tag": tag, "entries": [], "tagAtHead": False}
    entries = git_status_entries(root)
    p = git("rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}")
    tag_commit = (p.stdout or "").strip() if p.returncode == 0 else ""
    head = (git("rev-parse", "HEAD").stdout or "").strip()
    tag_at_head = bool(tag_commit) and tag_commit == head
    return {"noop": is_noop_release(report, entries, tag_at_head),
            "version": ver, "tag": tag, "entries": entries, "tagAtHead": tag_at_head,
            "tagCommit": tag_commit, "head": head}


def marker_body(bundle, version, params):
    eff = bundle["effective"]
    a = bundle.get("asset", {})
    count = len(params)
    tweak = f"{count} 项微调" if count else "无微调"
    # 保持单行短格式（SKILL.md 有 10KB 预算门禁）；字符数/行数/更新时间等细节在 scripts/style_sync_state.json。
    return ("> 样式同步：v{v} · `{a}` v{av}＋{tw} · md5 `{md}`（PAPER_SHA）"
            " · sync_from_ankihub.py 自动维护勿手改，详见 style_sync_state.json").format(
                v=version, a=bundle['assetId'], av=a.get('version', ''), tw=tweak, md=eff['md5'][:8])


def upsert_marker(text, body):
    block = MARK_BLOCK.format(body=body)
    if MARK_START in text and MARK_END in text:
        start = text.index(MARK_START)
        end = text.index(MARK_END, start) + len(MARK_END)
        return text[:start] + block + text[end:]
    # 首次插入：frontmatter 之后 / 标题行之后 / 文件开头
    insert_at = 0
    if text.startswith("---\n"):
        second = text.find("\n---\n", 4)
        if second != -1:
            insert_at = second + len("\n---\n")
    if insert_at == 0 and text.startswith("#"):
        nl = text.find("\n")
        insert_at = nl + 1 if nl != -1 else len(text)
    before = text[:insert_at].rstrip("\n")
    after = text[insert_at:].lstrip("\n")
    parts = [x for x in (before, block, after) if x]
    return "\n\n".join(parts) + "\n"


def update_restyle(restyle_text, sha, asset_name, version, params_summary):
    line = (f'PAPER_SHA = "{sha}"  # {asset_name} + AnkiHub 微调覆盖层'
            f'（v{version}：{params_summary}）。')
    new, n = re.subn(r'PAPER_SHA = "[0-9a-f]{8}"[^\n]*', lambda m: line, restyle_text)
    if n != 1:
        raise SyncError("scripts/anki_restyle.py 中 PAPER_SHA 行替换失败")
    return new


def update_matrix_threshold(text, params):
    """metaFontPx 比当前 DIAG 中的小字阈值更小时自动下调阈值；返回 (text, old, new)。"""
    m = re.search(r"(\.src,\.date,\.hint,\.typetag'\)&&parseFloat\(getComputedStyle\(el\)\.fontSize\)<)(\d+(?:\.\d+)?)(\))", text)
    if not m:
        return text, None, None
    cur = m.group(2)
    meta = params.get("metaFontPx")
    if meta is None:
        return text, cur, cur
    new_val = format_num(meta)
    if float(new_val) < float(cur):
        text = text[:m.start(2)] + new_val + text[m.end(2):]
        return text, cur, new_val
    return text, cur, cur


def update_docs_index(text, filename, version, bundle):
    if filename in text:
        return text, False
    a = bundle.get("asset", {})
    line = (f"- [{Path(filename).stem}]({filename})：v{version} 默认 paper 样式同步 AnkiHub 资产 "
            f"`{bundle['assetId']}`（{a.get('name', '')} v{a.get('version', '')}，md5 `{bundle['effective']['md5'][:8]}`）"
            f"与已保存微调覆盖层（{len(bundle.get('tweakParams') or {})} 项）。")
    if text and not text.endswith("\n"):
        text += "\n"
    return text + line + "\n", True


def render_upgrade_doc(bundle, root, old_ver, new_ver, param_diff, gates=None, changed_files=None,
                       bump_kind=None, bump_reason=""):
    root = Path(root)
    eff = bundle["effective"]
    a = bundle.get("asset", {})
    params = bundle.get("tweakParams") or {}
    date = today_str()
    old_params, _ = parse_override_params(read_text(root / STYLE_CSS))
    lines = []
    lines.append(f"# 技能升级说明：v{new_ver} 默认 paper 样式同步 AnkiHub 当前样式")
    lines.append("")
    lines.append(f"- 日期：{date}")
    lines.append(f"- 版本：v{old_ver} → v{new_ver}")
    if bump_kind:
        lines.append(f"- 版本规则：`--bump {bump_kind}`（{bump_reason or '规则判定'}）")
    tweak_part = f"＋已保存微调覆盖层（{len(params)} 项）" if params else "（无微调，纯基础 CSS）"
    lines.append(f"- 主题：同步 AnkiHub 默认资产 `{bundle['assetId']}`（{a.get('name', '')} v{a.get('version', '')}）"
                 f"{tweak_part}到 `styles/paper/style.css`")
    lines.append("- 生成方式：由用户主动触发的 `scripts/sync_from_ankihub.py --release --yes` 生成，请勿手改指纹数字")
    lines.append("")
    lines.append("## 一、来源与指纹")
    lines.append("")
    lines.append("| 项目 | 数值 |")
    lines.append("| --- | --- |")
    lines.append(f"| 来源资产 | `{bundle['assetId']}` · {a.get('name', '')} v{a.get('version', '')}（updatedAt {a.get('updatedAt', '?')}） |")
    lines.append(f"| 基础资产 | {a.get('file', '')} · {a.get('manifestChars', '?')} 字符 / manifest md5 `{a.get('manifestMd5', '?')}` / sha1[:8] `{a.get('manifest_sha1_8', '?')}` |")
    lines.append(f"| 微调来源 | `{bundle.get('settingsPath') or '—'}` · updatedAt `{bundle.get('tweakUpdatedAt') or '—'}` · {len(params)} 项参数 |")
    lines.append(f"| 覆盖层 | {'有' if eff.get('overridden') else '无'} · {eff.get('overrideChars', 0):,} 字符 · 基础段零改动 |")
    lines.append(f"| 整文件 | {eff['chars']:,} 字符 / {eff['bytes']:,} 字节 / {eff['lines']} 行 |")
    lines.append(f"| MD5 | `{eff['md5']}` |")
    lines.append(f"| SHA-1[:8] / `PAPER_SHA` | `{eff['sha1_8']}` |")
    lines.append("")
    lines.append("## 二、微调参数变化（相对同步前 style.css 覆盖层）")
    lines.append("")
    if param_diff:
        lines.append("| 参数 | 旧值 | 新值 |")
        lines.append("| --- | --- | --- |")
        for k, old, new in param_diff:
            o = "∅（未设置）" if old is None else f"`{format_num(old)}`"
            n = "∅（移除）" if new is None else f"`{format_num(new)}`"
            lines.append(f"| `{k}` | {o} | {n} |")
    else:
        lines.append("无参数差异（仅基础资产 CSS 或指纹状态变化）。")
    lines.append("")
    lines.append("当前生效参数（稀疏）：")
    lines.append("")
    if params:
        lines.append("`" + ", ".join(f"{k}={format_num(v)}" for k, v in sorted(params.items())) + "`")
    else:
        lines.append("无（基础 CSS 原样使用）。")
    lines.append("")
    lines.append("## 三、改动文件")
    lines.append("")
    for f in (changed_files or []):
        lines.append(f"- `{f}`")
    lines.append("")
    lines.append("## 四、验证记录")
    lines.append("")
    if gates:
        lines.append("| 检查 | 命令 | 结果 |")
        lines.append("| --- | --- | --- |")
        for name, cmd, result in gates:
            lines.append(f"| {name} | `{cmd}` | {result} |")
    else:
        lines.append("（待门禁执行后回填）")
    lines.append("")
    lines.append("## 五、升级方式")
    lines.append("")
    lines.append(f"1. 技能仓库已打 tag `v{new_ver}`；运行副本由脚本同步并复核 `VERSION={new_ver}`、"
                 f"`styles/paper/style.css` md5 `{eff['md5'][:8]}`、`PAPER_SHA {eff['sha1_8']}`。")
    lines.append("2. 已生成过的旧 Anki 包不会自动变样式；需要统一时在 AnkiHub 执行「一键替换」或使用 "
                 "`anki_restyle.py apply --execute` + `verify`。")
    lines.append("3. 回滚：`git reset --hard <发版前提交> && git tag -d v" + new_ver + "`；"
                 "style.css 备份在技能目录 `.sync-backup/<时间戳>/`；运行副本备份在 "
                 f"`{BACKUP_ROOT}/`。")
    lines.append("")
    return "\n".join(lines)


def apply_sync(bundle, root, bump="auto", dry_run=False, changed_files_out=None):
    """把 bundle 写入技能仓库。返回摘要；幂等：无差异时不写、不涨版本。

    bump="auto"（默认）：仅微调变化→patch；资产/基础 CSS/版本变化或首次→minor。
    """
    root = Path(root)
    old_state = read_state(root) or {}
    report = check_report(bundle, root, explicit_asset=True)
    if report["template_issues"]:
        raise SyncError("模板与样式资产不兼容，未写入：\n- " + "\n- ".join(report["template_issues"]))
    if not report["changed"]:
        ver = read_text(root / VERSION).strip()
        doc_rel = "docs/技能升级说明-%s-v%s-同步AnkiHub默认样式.md" % (today_str(), ver)
        return {"changed": False, "wrote": [], "old_version": None,
                "new_version": ver, "bump": None, "bump_reason": "",
                "param_diff": [], "warnings": [], "message": "已是最新，无需同步",
                "doc_rel": doc_rel if (Path(root) / doc_rel).exists() else None}

    old_ver = read_text(root / VERSION).strip()
    if bump == "auto":
        bump_kind, bump_reason = auto_bump(old_state, bundle)
    else:
        bump_kind, bump_reason = bump, f"显式指定 --bump {bump}"
    new_ver = bump_version(old_ver, bump_kind)
    eff = bundle["effective"]
    params = bundle.get("tweakParams") or {}
    param_diff = report["param_diff"]
    asset = bundle.get("asset", {})
    asset_name = asset.get("name", bundle["assetId"])
    changed_keys = [k for k, _, _ in param_diff]
    summary = summarize_params(params, changed_keys=changed_keys)
    changed_files = [
        STYLE_CSS, RESTYLE, VERSION, STATE, DOCS_INDEX,
        "docs/技能升级说明-%s-v%s-同步AnkiHub默认样式.md" % (today_str(), new_ver),
        *MARKED_DOCS,
    ]

    # 计算新文件内容
    cur_css = read_text(root / STYLE_CSS)
    new_css = eff["css"]
    if not new_css.endswith("\n"):
        new_css += "\n"
    # 校验写入后指纹与 bundle 一致（避免尾换行等差异）
    d = style_digest(new_css)
    if d["md5"] != eff["md5"]:
        # bundle 的 css 本身按原样落盘才可能字节一致；不补换行
        new_css = eff["css"]
        d = style_digest(new_css)
        if d["md5"] != eff["md5"]:
            raise SyncError("bundle CSS 落盘后 md5 与 bundle 不一致（内部错误）")

    files = {}
    files[STYLE_CSS] = new_css
    files[RESTYLE] = update_restyle(read_text(root / RESTYLE), eff["sha1_8"], asset_name,
                                    new_ver, summary)
    matrix_text, m_old, m_new = update_matrix_threshold(read_text(root / MATRIX), params)
    if m_new is not None and m_old != m_new:
        files[MATRIX] = matrix_text
        changed_files.append(MATRIX)
    files[VERSION] = new_ver + "\n"
    body = marker_body(bundle, new_ver, params)
    for rel in MARKED_DOCS:
        p = root / rel
        if p.exists():
            old_text = read_text(p)
            new_text = upsert_marker(old_text, body)
            if new_text != old_text:
                files[rel] = new_text
    doc_rel = "docs/技能升级说明-%s-v%s-同步AnkiHub默认样式.md" % (today_str(), new_ver)
    files[doc_rel] = render_upgrade_doc(bundle, root, old_ver, new_ver, param_diff, gates=None,
                                        changed_files=[f for f in changed_files if f != doc_rel],
                                        bump_kind=(f"auto → {bump_kind}" if bump == "auto" else bump_kind),
                                        bump_reason=bump_reason)
    idx_text, added = update_docs_index(read_text(root / DOCS_INDEX), Path(doc_rel).name, new_ver, bundle)
    if added:
        files[DOCS_INDEX] = idx_text
    state = {
        "schema": 1,
        "assetId": bundle["assetId"],
        "assetName": asset.get("name", ""),
        "assetVersion": asset.get("version", ""),
        "manifestMd5": asset.get("manifestMd5", ""),
        "tweakUpdatedAt": bundle.get("tweakUpdatedAt"),
        "tweakParamCount": len(params),
        "tweakParamsSha1": tweak_params_sha1(params),
        "effectiveMd5": eff["md5"],
        "effectiveSha1_8": eff["sha1_8"],
        "effectiveChars": eff["chars"],
        "effectiveBytes": eff["bytes"],
        "effectiveLines": eff["lines"],
        "skillVersion": new_ver,
        "syncedAt": now_str(),
    }
    files[STATE] = json.dumps(state, ensure_ascii=False, indent=2) + "\n"

    warnings = []
    if not params:
        warnings.append("当前没有已保存微调（仅基础 CSS）")
    if m_old is not None and m_old == m_new and params.get("metaFontPx") is not None:
        if float(params["metaFontPx"]) > float(m_old):
            warnings.append(f"metaFontPx={format_num(params['metaFontPx'])} 高于 style_matrix 当前阈值 {m_old}，如需更严格可人工调整 DIAG")
    warnings.append("以上文档的标记块已自动更新；正文里的手写描述（如字体/行距措辞）如与新参数不符，请人工复核："
                    + "、".join(MARKED_DOCS))

    wrote = []
    if dry_run:
        wrote = list(files.keys())
    else:
        # 备份当前 style.css
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_dir = root / ".sync-backup" / ts
        backup_dir.mkdir(parents=True, exist_ok=True)
        (backup_dir / "style.css").write_text(cur_css, encoding="utf-8")
        for rel, content in files.items():
            write_text(root / rel, content)
            wrote.append(rel)

    if changed_files_out is not None:
        changed_files_out.clear()
        changed_files_out.extend(sorted(files.keys()))
    return {
        "changed": True,
        "wrote": sorted(wrote),
        "old_version": old_ver,
        "new_version": new_ver,
        "bump": bump_kind,
        "bump_reason": bump_reason,
        "param_diff": param_diff,
        "warnings": warnings,
        "doc_rel": doc_rel,
        "gates": None,
    }


# ------------------------------------------------------------------ 门禁
def find_playwright_python(python=None):
    """探测能 import playwright.sync_api 的解释器（优先当前门禁 python，不再只认 /tmp/pw-venv）。"""
    candidates = [python, sys.executable, PY, "/tmp/pw-venv/bin/python"]
    seen = []
    for c in candidates:
        if not c or c in seen:
            continue
        seen.append(c)
        if not Path(c).exists() and shutil.which(str(c)) is None:
            continue
        p = run_cmd([str(c), "-c", "import playwright.sync_api"], timeout=20)
        if p.returncode == 0:
            return str(c)
    return None


def run_gates(root, python=PY, extra_files=None):
    root = Path(root)
    results = []
    # 1) py_compile
    scripts = sorted(str(p) for p in (root / "scripts").glob("*.py"))
    p = run_cmd([python, "-m", "py_compile", *scripts], cwd=root, timeout=180)
    results.append(("脚本语法", "python -m py_compile scripts/*.py",
                    "通过" if p.returncode == 0 else "失败：" + ((p.stderr or p.stdout).strip().splitlines() or ["?"])[-1]))
    if p.returncode != 0:
        return results, False
    # 2) unittest
    p = run_cmd([python, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
                cwd=root, timeout=1200)
    combined = ((p.stderr or "") + "\n" + (p.stdout or "")).strip()
    ran = re.search(r"Ran (\d+) tests?", combined)
    lines = [x.strip() for x in combined.splitlines() if x.strip()]
    verdict = next((x for x in lines if x.startswith("OK") or x.startswith("FAILED")),
                   lines[-1] if lines else "?")
    detail = (f"{ran.group(1)} 项，{verdict}" if ran else verdict)
    results.append(("单元测试", "python -m unittest discover -s tests -p 'test_*.py'",
                    ("通过（" + detail + "）") if p.returncode == 0 else ("失败：" + detail)))
    if p.returncode != 0:
        return results, False
    # 3) smoke
    p = run_cmd([python, str(root / "tests/smoke/run_smoke.py")], cwd=root, timeout=300)
    ok = p.returncode == 0 and "SMOKE OK" in (p.stdout or "")
    results.append(("端到端冒烟", "python tests/smoke/run_smoke.py",
                    "SMOKE OK" if ok else "失败：" + ((p.stderr or p.stdout).strip().splitlines() or ["?"])[-1]))
    if not ok:
        return results, False
    # 4) 可选 style_matrix（自动探测带 Playwright 的解释器，不再硬编码 /tmp/pw-venv）
    pw_py = find_playwright_python(python)
    if pw_py:
        p = run_cmd([pw_py, str(root / "scripts/style_matrix.py"), "--themes", "paper"],
                    cwd=root, timeout=600)
        ok = p.returncode == 0
        detail = None
        txt = p.stdout or ""
        if "{" in txt:
            try:
                sm = json.loads(txt[txt.index("{"):])
                detail = (f"{sm.get('combinations')} 组合 / {sm.get('faces_including_night')} 卡面 / "
                          f"失败组 {sm.get('failed_groups')}，最小正文对比度 {sm.get('min_normal_contrast')}")
            except ValueError:
                detail = None
        if detail is None:
            tail = [x for x in txt.strip().splitlines() if x.strip() and x.strip() not in ("{", "}")]
            detail = tail[-1] if tail else ((p.stderr or "?").strip().splitlines() or ["?"])[-1]
        results.append(("样式矩阵（可选）", f"{pw_py} scripts/style_matrix.py --themes paper",
                        ("通过：" + detail) if ok else ("失败：" + detail)))
        if not ok:
            return results, False
    else:
        results.append(("样式矩阵（可选）", "scripts/style_matrix.py --themes paper",
                        "未执行（未找到可 import playwright 的解释器）"))
    return results, True


# ------------------------------------------------------------------ 发布（本地事务）
def git_status_entries(root):
    p = run_cmd(["git", "-c", "core.quotepath=false", "status", "--porcelain"], cwd=root, timeout=60)
    if p.returncode != 0:
        raise SyncError("git status 失败：" + (p.stderr or "").strip())
    entries = []
    for line in p.stdout.splitlines():
        if not line.strip():
            continue
        path = line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        entries.append(path.strip('"'))
    return entries


def is_allowed_release_file(path):
    if path in ALLOWED_RELEASE_FILES:
        return True
    return any(path.startswith(pref) and path.endswith(".md") for pref in ALLOWED_RELEASE_PREFIXES)


def unexpected_changes(paths):
    return [p for p in paths
            if not is_allowed_release_file(p)
            and p != MANIFEST_NAME
            and not p.startswith(".sync-backup/")
            and not p.startswith(".update-backup/")]


def update_doc_gates(doc_path, gates):
    text = read_text(doc_path)
    block = ["| 检查 | 命令 | 结果 |", "| --- | --- | --- |"]
    for name, cmd, result in gates:
        block.append(f"| {name} | `{cmd}` | {result} |")
    new_block = "\n".join(block)
    if "## 四、验证记录\n\n" not in text:
        return
    start = text.index("## 四、验证记录\n\n") + len("## 四、验证记录\n\n")
    end = text.index("\n## 五、升级方式", start)
    text = text[:start] + new_block + "\n" + text[end:]
    write_text(doc_path, text)


def runtime_dirs(args):
    dirs = list(args.runtime_dir or [])
    if not dirs:
        dirs = [DEFAULT_RUNTIME]
    return [Path(d).expanduser() for d in dirs if Path(d).expanduser().exists()]


def _is_safe_rel(rel):
    """只接受不含 .. / 反斜杠 / 绝对路径的普通相对路径。"""
    if not isinstance(rel, str) or not rel or "\\" in rel or rel.startswith("/"):
        return False
    from pathlib import PurePosixPath
    parts = PurePosixPath(rel).parts
    return bool(parts) and all(p not in ("", ".", "..") for p in parts)


def _is_syncable_rel(rel):
    if not _is_safe_rel(rel):
        return False
    parts = Path(rel).parts
    if any(p in RUNTIME_SKIP_DIRS for p in parts):
        return False
    if rel in RUNTIME_PROTECTED_FILES or parts[-1] == ".DS_Store":
        return False
    return not any(fnmatch.fnmatch(parts[-1], g) for g in RUNTIME_SKIP_GLOBS)


def runtime_package_files(root):
    """受控程序文件清单：git 仓库取 `git ls-files`（不混入本地产物），否则按白名单规则遍历。"""
    root = Path(root)
    files = None
    if (root / ".git").exists() and shutil.which("git"):
        p = run_cmd(["git", "-C", str(root), "ls-files", "-z", "--cached"], cwd=root, timeout=60)
        if p.returncode == 0:
            files = [x for x in (p.stdout or "").split("\x00") if x]
    if files is None:
        files = []
        for dirpath, dirnames, filenames in os.walk(str(root)):
            dirnames[:] = sorted(d for d in dirnames if d not in RUNTIME_SKIP_DIRS)
            for fn in sorted(filenames):
                rel = Path(dirpath, fn).relative_to(root).as_posix()
                files.append(rel)
    return sorted(rel for rel in files if _is_syncable_rel(rel))


def _file_sha256(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_old_manifest_files(rt):
    mp = Path(rt) / MANIFEST_NAME
    if not mp.is_file() or mp.is_symlink():
        return []
    try:
        data = json.loads(read_text(mp))
    except (ValueError, OSError):
        return []
    raw = data.get("files") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    return [r for r in raw if _is_syncable_rel(r)]


def _write_manifest(rt, files, version):
    rt = Path(rt)
    mp = rt / MANIFEST_NAME
    payload = json.dumps({"version": version, "files": list(files)}, ensure_ascii=False, indent=2) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".skill-manifest-", dir=str(rt))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(tmp, mp)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def sync_runtime(root, bundle, version, runtime_dir=None, dry_run=False, backup_root=None):
    """按「受控清单」同步运行副本：只覆盖/新增包内文件，只删除「上次清单有、本次没有」的受控文件。

    彻底取代旧的 `rsync -a --delete`：
    - 从不删除 `.task/`、`.code-review-graph/`、用户自加脚本/笔记、`.git`、软链等任何非受控路径；
    - 从不覆盖/删除 `config.json`；
    - 首次同步（无旧清单）不删除任何已有文件，只写清单并认领包内文件；
    - 备份只含本次会被覆盖/删除的文件原貌（小、快、不复制 `.task` 和 `.git`）。
    """
    eff = bundle["effective"]
    root = Path(root)
    src_files = runtime_package_files(root)
    src_set = set(src_files)
    out = []
    dirs = [Path(d).expanduser() for d in (runtime_dir or [DEFAULT_RUNTIME]) if Path(d).expanduser().exists()]
    for rt in dirs:
        old_files = _load_old_manifest_files(rt)
        added, updated, to_remove, skipped_symlinks = [], [], [], []
        for rel in src_files:
            dst = rt / rel
            if dst.is_symlink():
                skipped_symlinks.append(rel)
                continue
            sp = root / rel
            if not dst.exists():
                added.append(rel)
            elif dst.is_file() and _file_sha256(sp) != _file_sha256(dst):
                updated.append(rel)
        old_set = set(old_files)
        for rel in old_files:
            if rel not in src_set and _is_syncable_rel(rel):
                dst = rt / rel
                if dst.is_symlink() or not dst.is_file():
                    continue
                to_remove.append(rel)

        config_p = rt / "config.json"
        cfg_before = _file_sha256(config_p) if config_p.is_file() else None

        if dry_run:
            out.append({"dir": str(rt), "action": "would-sync-managed", "added": len(added),
                        "updated": len(updated), "removed": len(to_remove),
                        "removed_files": to_remove, "config_preserved": True})
            continue

        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = None
        b_root = Path(backup_root) if backup_root is not None else Path(BACKUP_ROOT)
        changed_paths = sorted(set(updated) | set(to_remove))
        try:
            if b_root.exists() and changed_paths:
                backup = b_root / f"runtime-before-v{version}-{ts}"
                suffix = 1
                while backup.exists():
                    suffix += 1
                    backup = b_root / f"runtime-before-v{version}-{ts}-{suffix}"
                for rel in changed_paths:
                    dst = rt / rel
                    if dst.is_file():
                        bp = backup / rel
                        bp.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(dst, bp)
                write_text(backup / "_backup-meta.json", json.dumps(
                    {"dir": str(rt), "version": version, "changed_files": changed_paths},
                    ensure_ascii=False, indent=2) + "\n")

            for rel in added + updated:
                sp, dst = root / rel, rt / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sp, dst)
            for rel in to_remove:
                dst = rt / rel
                if dst.is_file() and not dst.is_symlink():
                    dst.unlink()
            _write_manifest(rt, src_files, version)

            rt_ver = read_text(rt / VERSION).strip()
            rt_css = read_text(rt / STYLE_CSS)
            rt_md5 = md5_hex(rt_css)
            rt_sha = get_paper_sha(read_text(rt / RESTYLE))
            cfg_after = _file_sha256(config_p) if config_p.is_file() else None
            cfg_ok = cfg_before == cfg_after
            ok = (rt_ver == version and rt_md5 == eff["md5"] and rt_sha == eff["sha1_8"]
                  and cfg_ok and not skipped_symlinks)
            item = {"dir": str(rt), "ok": ok, "version": rt_ver, "md5": rt_md5, "sha": rt_sha,
                    "added": len(added), "updated": len(updated), "removed": len(to_remove),
                    "removed_files": to_remove, "config_preserved": cfg_ok,
                    "backup": str(backup) if backup else None}
            if skipped_symlinks:
                item["skipped_symlinks"] = skipped_symlinks[:10]
            out.append(item)
        except OSError as exc:
            out.append({"dir": str(rt), "ok": False, "error": str(exc)[:300],
                        "backup": str(backup) if backup else None})
    return out


def release(bundle, root, args):
    root = Path(root)
    sync = apply_sync(bundle, root, bump=args.bump, dry_run=args.dry_run)
    if args.dry_run:
        print("[dry-run] 将写入：", ", ".join(sync["wrote"]) if sync["changed"] else "（无变化）")
        return {"ok": True, "dry_run": True, "sync": sync}

    gates, ok = run_gates(root, python=args.python)
    print("\n门禁结果：")
    for name, cmd, result in gates:
        print(f"  - {name}: {result}")
    if not ok:
        raise SyncError("门禁未通过：已中止，未 commit / tag / 更新运行副本")
    doc_rel = sync.get("doc_rel")
    if doc_rel and (root / doc_rel).exists():
        update_doc_gates(root / doc_rel, gates)

    entries = git_status_entries(root)
    bad = unexpected_changes(entries)
    if bad:
        raise SyncError("工作树存在白名单外的改动，已中止发布：\n  " + "\n  ".join(bad))

    pre_commit = run_cmd(["git", "rev-parse", "HEAD"], cwd=root, timeout=30).stdout.strip()
    new_ver = sync["new_version"] if sync["changed"] else read_text(root / VERSION).strip()
    tag = f"v{new_ver}"

    # 已存在的 tag 一律不可变：不 amend、不 tag -f。若 tag 指向非当前 HEAD 或还有未提交改动，直接中止要求 bump 版本。
    already_tagged = run_cmd(["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}"], cwd=root, timeout=30).returncode == 0
    tag_commit = None
    if already_tagged:
        tag_commit = run_cmd(["git", "rev-parse", f"refs/tags/{tag}^{{commit}}"], cwd=root, timeout=30).stdout.strip()
        if entries or tag_commit != pre_commit:
            raise SyncError(
                f"tag {tag} 已存在（指向 {tag_commit[:8]}，当前 HEAD {pre_commit[:8]}，工作树未提交项 {len(entries)} 个）。"
                "已发布版本不可 --amend 或 tag -f 移动；请用 --bump patch/minor 递增版本号后重新发布。")

    tooling = ["scripts/sync_from_ankihub.py", "tests/cards/test_style_sync.py",
               "docs/样式同步发布SOP.md", "docs/新手从0到1开发指南.md", "AGENTS.md"]
    extra_docs = {doc_rel} if doc_rel else set()
    files_to_add = sorted(set(entries) | set(sync["wrote"]) | {STATE} | extra_docs
                          | {p for p in tooling if (root / p).exists()})
    if entries and not already_tagged:
        ex = run_cmd(["git", "add", "-f", "--", *files_to_add], cwd=root, timeout=60)
        if ex.returncode != 0:
            raise SyncError("git add 失败：" + (ex.stderr or ex.stdout).strip())
        still = git_status_entries(root)
        bad2 = unexpected_changes(still)
        if bad2:
            raise SyncError("暂存后仍有白名单外改动：" + ", ".join(bad2))
        staged = run_cmd(["git", "diff", "--cached", "--name-only"], cwd=root, timeout=60).stdout.strip()
        if staged:
            msg = f"release: {tag} 同步 AnkiHub 默认样式（{bundle['assetId']} {bundle.get('asset', {}).get('version', '')}）"
            cm = run_cmd(["git", "commit", "-m", msg], cwd=root, timeout=120)
            if cm.returncode != 0:
                raise SyncError("git commit 失败：" + (cm.stderr or cm.stdout).strip())
    if not already_tagged:
        tg = run_cmd(["git", "tag", tag], cwd=root, timeout=60)
        if tg.returncode != 0:
            raise SyncError("git tag 失败：" + (tg.stderr or tg.stdout).strip())

    rt_results = sync_runtime(root, bundle, new_ver, runtime_dir=args.runtime_dir,
                              backup_root=args.backup_root)
    print("\n运行副本同步：")
    for r in rt_results:
        print("  -", r)
    rt_ok = all(r.get("ok") for r in rt_results) if rt_results else True
    if not rt_results:
        print("  （未发现运行副本目录，跳过）")

    print(f"\n本地发布完成：{tag}（发版前 HEAD {pre_commit[:8]}）")
    print(f"回滚（未推远端且工作树干净时）：git reset --keep {pre_commit} && git tag -d {tag}")
    if not rt_ok:
        raise SyncError("运行副本复核未通过，请查看上面的输出")
    return {"ok": True, "tag": tag, "pre_commit": pre_commit, "sync": sync, "gates": gates,
            "runtime": rt_results}


def push_remotes(root, version, remotes):
    root = Path(root)
    tag = f"v{version}"
    results = []
    for remote in remotes:
        r = {"remote": remote, "branch": None, "tag": None}
        try:
            p = run_cmd(["git", "push", remote, "main"], cwd=root, timeout=90)
            r["branch"] = p.returncode == 0
            if p.returncode != 0:
                r["branch_err"] = (p.stderr or p.stdout).strip().splitlines()[-1] if (p.stderr or p.stdout).strip() else "?"
            p = run_cmd(["git", "push", remote, tag], cwd=root, timeout=90)
            r["tag"] = p.returncode == 0
            if p.returncode != 0:
                r["tag_err"] = (p.stderr or p.stdout).strip().splitlines()[-1] if (p.stderr or p.stdout).strip() else "?"
        except Exception as e:  # noqa: BLE001
            r["error"] = str(e)
        results.append(r)
    return results


def wait_github_release(version, repo="andli0626/anki-card-generator", timeout=180):
    tag = f"v{version}"
    gh = shutil.which("gh")
    if not gh:
        return {"ok": False, "reason": "gh CLI 不存在；请在 GitHub Actions 查看 Release 是否生成"}
    deadline = time.time() + timeout
    while time.time() < deadline:
        p = run_cmd([gh, "release", "view", tag, "--repo", repo], timeout=40)
        if p.returncode == 0:
            return {"ok": True, "tag": tag}
        time.sleep(10)
    return {"ok": False, "reason": f"等待 {timeout}s 仍未看到 GitHub Release {tag}"}


# ------------------------------------------------------------------ CLI
def build_parser():
    ap = argparse.ArgumentParser(description="同步 AnkiHub 默认笔记样式到 anki-card-generator 并发布新版本")
    ap.add_argument("--check", action="store_true", help="只读比对（默认动作）；有差异退出码 10")
    ap.add_argument("--sync", action="store_true", help="写入样式/指纹/版本/文档/状态（需 --yes）")
    ap.add_argument("--release", action="store_true", help="同步 + 门禁 + 本地提交打标 + 更新运行副本（需 --yes）")
    ap.add_argument("--push", action="store_true", help="推远端并等 GitHub Release（需 --yes，可单独用或配合 --release）")
    ap.add_argument("--yes", "-y", action="store_true",
                    help="显式确认写操作（非交互环境必须；不传则交互 y/N 或直接拒绝）")
    ap.add_argument("--dry-run", action="store_true", help="不写任何文件，只打印将发生的变化")
    ap.add_argument("--json", action="store_true",
                    help="机器可读输出：--check 输出状态 JSON；--release/--push 输出结果 JSON（日志走 stderr）")
    ap.add_argument("--ankihub-repo", default=os.environ.get("ANKIHUB_REPO", DEFAULT_ANKIHUB))
    ap.add_argument("--settings", default=None, help="settings.json 路径（默认 AnkiHub 本机配置）")
    ap.add_argument("--asset", default=None, help="要同步的资产 id（默认 settings 的默认资产）")
    ap.add_argument("--bundle-file", default=None, help="离线 bundle JSON（跳过 cargo 导出）")
    ap.add_argument("--no-tweak", action="store_true", help="忽略已保存微调，仅同步基础 CSS")
    ap.add_argument("--bump", choices=("auto", "minor", "patch", "major"), default="auto",
                    help="版本号策略：auto（默认，仅微调→patch，资产/基础 CSS/版本变化或首次→minor）或强制 minor/patch/major")
    ap.add_argument("--remotes", default="github,origin",
                    help="--push 使用的远端，逗号分隔（默认 github,origin；可传 local,github 等）")
    ap.add_argument("--runtime-dir", action="append", default=None, help="运行副本目录，可重复传")
    ap.add_argument("--backup-root", default=None,
                    help="运行副本升级前的备份根目录（默认 ANKI_SYNC_BACKUP_ROOT 环境变量或内置默认）")
    ap.add_argument("--python", default=PY, help="跑门禁用的 python（默认当前解释器）")
    return ap


ARGS = None


def status_payload(report, bundle, root):
    """只读状态载荷（--check --json），供 AnkiHub「技能发布」区消费。"""
    root = Path(root)
    state = report.get("state") or {}
    skill_ver = read_text(root / VERSION).strip() if (root / VERSION).exists() else ""
    bump_kind, bump_reason = auto_bump(state, bundle)
    a = bundle.get("asset") or {}
    changed = bool(report["changed"])
    return {
        "schema": 1,
        "inSync": not changed,
        "changed": changed,
        "reasons": list(report.get("reasons") or []),
        "paramDiff": [{"key": k, "old": o, "new": n} for k, o, n in report.get("param_diff") or []],
        "currentMd5": report["current"]["md5"],
        "targetMd5": report["target"]["md5"],
        "currentSha1_8": report["current_sha"],
        "targetSha1_8": report["target"]["sha1_8"],
        "currentChars": report["current"]["chars"],
        "targetChars": report["target"]["chars"],
        "assetId": bundle.get("assetId"),
        "assetName": a.get("name", ""),
        "assetVersion": a.get("version", ""),
        "manifestMd5": a.get("manifestMd5", ""),
        "tweakUpdatedAt": bundle.get("tweakUpdatedAt"),
        "tweakParamCount": len(bundle.get("tweakParams") or {}),
        "tweakParams": bundle.get("tweakParams") or {},
        "skillVersion": skill_ver,
        "lastSynced": {
            "skillVersion": state.get("skillVersion", ""),
            "syncedAt": state.get("syncedAt", ""),
            "effectiveMd5": state.get("effectiveMd5", ""),
            "tweakUpdatedAt": state.get("tweakUpdatedAt", ""),
        },
        "autoBump": bump_kind,
        "autoBumpReason": bump_reason,
        "nextVersion": bump_version(skill_ver, bump_kind) if changed else skill_ver,
        "assetWarning": report.get("asset_warning"),
        "errors": [e for e in report.get("errors", []) if e != report.get("asset_warning")],
        "manualOnly": True,
    }


def print_check(report, bundle, root=None, state=None):
    eff = bundle["effective"]
    a = bundle.get("asset", {})
    print(f"资产：{bundle['assetId']} · {a.get('name', '')} v{a.get('version', '')}（来源 {bundle.get('assetSource', '?')}）")
    print(f"AnkiHub 有效样式：md5 {eff['md5']} / sha1 {eff['sha1_8']} / {eff['chars']} 字符 / {eff['lines']} 行"
          f"（微调 {len(bundle.get('tweakParams') or {})} 项，updatedAt {bundle.get('tweakUpdatedAt') or '—'}）")
    print(f"技能当前 style.css：md5 {report['current']['md5']} / sha1 {report['current_sha']} / {report['current']['chars']} 字符 / {report['current']['lines']} 行")
    if report["param_diff"]:
        print("累积微调参数差异（客户端已保存、尚未发布）：")
        for k, old, new in report["param_diff"]:
            o = "∅" if old is None else format_num(old)
            n = "∅" if new is None else format_num(new)
            print(f"  - {k}: {o} → {n}")
    if report["reasons"]:
        print("结论：有未发布改动（等待你手动触发发布）")
        for r in report["reasons"]:
            print("  *", r)
        st = state if state is not None else (report.get("state") or {})
        kind, reason = auto_bump(st, bundle)
        ver_txt = ""
        if root is not None and (Path(root) / VERSION).exists():
            cur = read_text(Path(root) / VERSION).strip()
            ver_txt = f"v{cur} → v{bump_version(cur, kind)}（{kind}：{reason}）"
        else:
            ver_txt = f"{kind}：{reason}"
        print(f"预计版本：{ver_txt}")
        print("说明：仅检查，不会自动同步/发布。确认要发布时由你手动执行：")
        print("  python3 scripts/sync_from_ankihub.py --release --yes    # 本地发布；再加 --push --yes 推远端")
    else:
        print("结论：已一致，无需同步")
    for w in report.get("errors", []):
        if w != report.get("asset_warning"):
            print("错误：", w)
    if report.get("asset_warning"):
        print("警告：", report["asset_warning"])


def do_push(root, version, remotes):
    """推送已发布版本的 main + tag 到远端并等 GitHub Release；返回 (code, payload)。"""
    res = push_remotes(root, version, remotes)
    print("远端推送结果（best-effort）：")
    for r in res:
        print("  -", r)
    tag_ok = any(r.get("tag") for r in res)
    gh_pushed = any(r.get("remote") == "github" and r.get("tag") for r in res)
    if gh_pushed:
        gh = wait_github_release(version)
    else:
        gh = {"ok": False, "reason": "github 未推送成功，跳过等待 Release"}
    print("GitHub Release：", gh)
    if not tag_ok:
        print("补推命令示例：git push origin main && git push origin v" + version)
    payload = {"ok": bool(tag_ok), "action": "push", "version": version, "tag": "v" + version,
               "remotes": res, "githubRelease": gh}
    return 0, payload


def _validate_report(report):
    if report.get("asset_warning"):
        raise SyncError(report["asset_warning"])
    if report.get("errors"):
        raise SyncError("存在错误，未执行：\n- " + "\n- ".join(report["errors"]))


def _run(args, root):
    """执行 CLI 动作，返回 (exit_code, json_payload 或 None)。写操作一律经过确认闸门。"""
    remotes = [x.strip() for x in args.remotes.split(",") if x.strip()]

    # 单独 --push：不需要导出 bundle，只校验本地已发布
    if args.push and not args.release and not args.sync and not args.check:
        pre = push_precheck(root)
        if not pre["ok"]:
            raise SyncError(pre["error"])
        summary = (f"即将推送已发布版本 {pre['tag']}：远端 {','.join(remotes)}（push main 与 tag，"
                   f"github 成功后等待 Release）。")
        if not args.dry_run and not confirm_write("push", summary, yes=args.yes):
            return 2, {"ok": False, "action": "push", "refused": True,
                       "error": "需要用户显式确认（--yes）"}
        if args.dry_run:
            print("[dry-run] " + summary)
            return 0, {"ok": True, "action": "push", "dry_run": True, "version": pre["version"]}
        return do_push(root, pre["version"], remotes)

    bundle = load_bundle(args)
    report = check_report(bundle, root, explicit_asset=bool(args.asset) or args.bundle_file is not None)

    if args.release:
        _validate_report(report)
        print_check(report, bundle, root=root)
        pre = release_precheck(root, report)
        if pre["noop"] and not args.dry_run:
            msg = (f"已一致，无待发布改动：样式无差异、工作树干净、{pre['tag']} 已指向当前 HEAD；"
                   "未做任何提交/打标/改版本，也未动运行副本。")
            print(msg)
            payload = {"ok": True, "action": "release", "noop": True, "version": pre["version"],
                       "tag": pre["tag"], "bump": None, "pushed": False,
                       "message": msg, "manualOnly": True}
            return 0, payload
        kind, reason = auto_bump(report.get("state") or {}, bundle)
        cur_ver = read_text(root / VERSION).strip()
        new_ver = bump_version(cur_ver, kind) if report["changed"] else cur_ver
        summary = (f"即将由你手动发布技能：v{cur_ver} → v{new_ver}（{kind}：{reason}）\n"
                   f"  动作：写入样式与文档 → 跑门禁 → git commit + tag v{new_ver} → 备份并更新运行副本\n"
                   + (f"  并在本地发布完成后推送到远端 {','.join(remotes)} 并等待 GitHub Release"
                      if args.push else "  仅本地发布，不推送远端"))
        if not args.dry_run and not confirm_write("release", summary, yes=args.yes):
            return 2, {"ok": False, "action": "release", "refused": True,
                       "error": "需要用户显式确认（--yes）"}
        rel = release(bundle, root, args)
        if rel.get("dry_run"):
            return 0, {"ok": True, "action": "release", "dry_run": True, "sync": {
                "changed": rel["sync"].get("changed"), "new_version": rel["sync"].get("new_version"),
                "bump": rel["sync"].get("bump"), "bumpReason": rel["sync"].get("bump_reason"),
                "wrote": rel["sync"].get("wrote")}}
        post = check_report(bundle, root, explicit_asset=True)
        if post["changed"]:
            raise SyncError("发布后复核仍显示有差异：" + "；".join(post["reasons"]))
        print("发布后复核：--check 一致（幂等）")
        ver = rel["sync"].get("new_version") or read_text(root / VERSION).strip()
        payload = {
            "ok": True, "action": "release", "noop": False, "version": ver, "tag": f"v{ver}",
            "previousVersion": cur_ver, "bump": rel["sync"].get("bump"),
            "bumpReason": rel["sync"].get("bump_reason"),
            "paramDiff": [{"key": k, "old": o, "new": n} for k, o, n in rel["sync"].get("param_diff") or []],
            "changedFiles": rel["sync"].get("wrote") or [],
            "gates": [{"name": n, "cmd": c, "result": r} for n, c, r in (rel.get("gates") or [])],
            "runtime": rel.get("runtime") or [],
            "pushed": False, "manualOnly": True,
        }
        code = 0
        if args.push:
            push_pre = push_precheck(root)
            if not push_pre["ok"]:
                raise SyncError(push_pre["error"])
            code, push_payload = do_push(root, ver, remotes)
            payload["pushed"] = True
            payload["push"] = push_payload
        return code, payload

    if args.sync:
        _validate_report(report)
        print_check(report, bundle, root=root)
        kind, reason = auto_bump(report.get("state") or {}, bundle)
        cur_ver = read_text(root / VERSION).strip()
        if not args.dry_run and report["changed"]:
            summary = (f"即将写入技能工作树草稿：v{cur_ver} → v{bump_version(cur_ver, kind)}（{kind}：{reason}），"
                       "只改文件不提交/不打标/不动运行副本。")
            if not confirm_write("sync", summary, yes=args.yes):
                return 2, {"ok": False, "action": "sync", "refused": True,
                           "error": "需要用户显式确认（--yes）"}
        res = apply_sync(bundle, root, bump=args.bump, dry_run=args.dry_run)
        if not res["changed"]:
            print(res["message"])
            return 0, {"ok": True, "action": "sync", "changed": False,
                       "version": read_text(root / VERSION).strip()}
        print(("将写入：\n  - " if args.dry_run else "已写入：\n  - ") + "\n  - ".join(res["wrote"]))
        print(f"版本：{res['old_version']} → {res['new_version']}（{res['bump']}：{res['bump_reason']}）")
        for w in res["warnings"]:
            print("提示：", w)
        payload = {"ok": True, "action": "sync", "changed": True, "dryRun": bool(args.dry_run),
                   "previousVersion": res["old_version"], "version": res["new_version"],
                   "bump": res["bump"], "bumpReason": res["bump_reason"], "wrote": res["wrote"]}
        if args.dry_run:
            return 0, payload
        post = check_report(bundle, root, explicit_asset=True)
        if post["changed"]:
            raise SyncError("写入后复核仍有差异：" + "；".join(post["reasons"]))
        print("写入后复核：--check 一致")
        print("下一步（需由你手动执行）：python3 scripts/sync_from_ankihub.py --release --yes（门禁 + 本地发布）")
        return 0, payload

    # 默认：--check（只读，永不写文件）
    print_check(report, bundle, root=root)
    payload = status_payload(report, bundle, root)
    if report.get("asset_warning") or report.get("errors"):
        return 2, payload
    return (10 if report["changed"] else 0), payload


def main(argv=None):
    global ARGS
    ap = build_parser()
    args = ap.parse_args(argv)
    ARGS = args
    root = Path(os.environ.get("SYNC_SKILL_ROOT", str(ROOT)))
    json_mode = bool(getattr(args, "json", False))
    real_stdout = sys.stdout
    try:
        if json_mode:
            with contextlib.redirect_stdout(sys.stderr):
                code, payload = _run(args, root)
            if payload is not None:
                print(json.dumps(payload, ensure_ascii=False, indent=2), file=real_stdout)
            return code
        code, _ = _run(args, root)
        return code
    except SyncError as e:
        if json_mode:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=real_stdout)
        print("sync_from_ankihub 错误：" + str(e), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 2


if __name__ == "__main__":
    sys.exit(main())
