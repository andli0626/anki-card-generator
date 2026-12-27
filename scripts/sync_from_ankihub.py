#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sync_from_ankihub.py —— 把 AnkiHub 当前默认笔记样式（基础资产 + 已保存微调）同步进技能并发布新版本。

真源：AnkiHub 仓库（默认 /Volumes/SanDis1TB/WK/WK-Tools/tools-anki-help/anki-deck-manager）的
  内置样式资产 + manifest + tweak.rs 渲染规则 + 本机 settings.json 的 style_tweaks。
本脚本通过 AnkiHub 的 style_export dev bin（复用 tweak::render，字节确定性）拿 bundle，
再比对 / 写入技能默认 styles/paper/style.css，并联动指纹、版本号、升级说明、文档索引与运行副本。

用法（默认只读 --check，写操作必须显式传参）：
  python3 scripts/sync_from_ankihub.py --check
  python3 scripts/sync_from_ankihub.py --sync --dry-run
  python3 scripts/sync_from_ankihub.py --sync
  python3 scripts/sync_from_ankihub.py --sync --release
  python3 scripts/sync_from_ankihub.py --push                 # 可选：推远端 + 等 GitHub Release
  python3 scripts/sync_from_ankihub.py --check --bundle-file /tmp/style-bundle.json

退出码：0 一致/成功；10 有差异需同步（--check）；2 错误。
"""
import argparse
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
BACKUP_ROOT = "/Volumes/SanDis1TB/Soft/autodev/backups/runtime"
DEFAULT_ASSET = "paper-sheet-v2"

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


def marker_body(bundle, version, params):
    eff = bundle["effective"]
    a = bundle.get("asset", {})
    count = len(params)
    tweak = f"{count} 项微调覆盖层" if count else "无微调（纯基础 CSS）"
    updated = bundle.get("tweakUpdatedAt") or "—"
    return ("> 样式同步状态（`scripts/sync_from_ankihub.py` 自动维护，请勿手改）："
            f"v{version} · `{bundle['assetId']}`（{a.get('name', '')}，v{a.get('version', '')}）"
            f"＋{tweak} · {eff['chars']:,} 字符 / {eff['bytes']:,} 字节 / {eff['lines']} 行 · "
            f"md5 `{eff['md5'][:8]}…`、sha1[:8] `{eff['sha1_8']}`（PAPER_SHA）· "
            f"AnkiHub 微调更新于 {updated}")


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


def render_upgrade_doc(bundle, root, old_ver, new_ver, param_diff, gates=None, changed_files=None):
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
    tweak_part = f"＋已保存微调覆盖层（{len(params)} 项）" if params else "（无微调，纯基础 CSS）"
    lines.append(f"- 主题：同步 AnkiHub 默认资产 `{bundle['assetId']}`（{a.get('name', '')} v{a.get('version', '')}）"
                 f"{tweak_part}到 `styles/paper/style.css`")
    lines.append("- 生成方式：`scripts/sync_from_ankihub.py --sync --release` 自动生成，请勿手改指纹数字")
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


def apply_sync(bundle, root, bump="minor", dry_run=False, changed_files_out=None):
    """把 bundle 写入技能仓库。返回摘要；幂等：无差异时不写、不涨版本。"""
    root = Path(root)
    report = check_report(bundle, root, explicit_asset=True)
    if report["template_issues"]:
        raise SyncError("模板与样式资产不兼容，未写入：\n- " + "\n- ".join(report["template_issues"]))
    if not report["changed"]:
        ver = read_text(root / VERSION).strip()
        doc_rel = "docs/技能升级说明-%s-v%s-同步AnkiHub默认样式.md" % (today_str(), ver)
        return {"changed": False, "wrote": [], "old_version": None,
                "new_version": ver,
                "param_diff": [], "warnings": [], "message": "已是最新，无需同步",
                "doc_rel": doc_rel if (Path(root) / doc_rel).exists() else None}

    old_ver = read_text(root / VERSION).strip()
    new_ver = bump_version(old_ver, bump)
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
                                        changed_files=[f for f in changed_files if f != doc_rel])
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
        "param_diff": param_diff,
        "warnings": warnings,
        "doc_rel": doc_rel,
        "gates": None,
    }


# ------------------------------------------------------------------ 门禁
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
                cwd=root, timeout=600)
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
    # 4) 可选 style_matrix（Playwright 环境）
    pw = Path("/tmp/pw-venv/bin/python")
    if pw.exists():
        p = run_cmd([str(pw), str(root / "scripts/style_matrix.py"), "--themes", "paper"],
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
        results.append(("样式矩阵（可选）", "/tmp/pw-venv/bin/python scripts/style_matrix.py --themes paper",
                        ("通过：" + detail) if ok else ("失败：" + detail)))
        if not ok:
            return results, False
    else:
        results.append(("样式矩阵（可选）", "scripts/style_matrix.py --themes paper",
                        "未执行（/tmp/pw-venv 不存在）"))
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


def sync_runtime(root, bundle, version, runtime_dir=None, dry_run=False):
    eff = bundle["effective"]
    out = []
    dirs = [Path(d).expanduser() for d in (runtime_dir or [DEFAULT_RUNTIME]) if Path(d).expanduser().exists()]
    for rt in dirs:
        if dry_run:
            out.append({"dir": str(rt), "action": "would-rsync"})
            continue
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = None
        if Path(BACKUP_ROOT).exists():
            backup = Path(BACKUP_ROOT) / f"runtime-before-v{version}-{ts}"
            shutil.copytree(rt, backup)
        cmd = ["rsync", "-a", "--delete", "--exclude", ".git", "--exclude", "__pycache__",
               "--exclude", "*.apkg", "--exclude", "config.json", "--exclude", ".update-backup",
               "--exclude", ".sync-backup", f"{root}/", f"{rt}/"]
        p = run_cmd(cmd, timeout=180)
        if p.returncode != 0:
            out.append({"dir": str(rt), "ok": False, "error": (p.stderr or p.stdout).strip()[:300], "backup": str(backup) if backup else None})
            continue
        rt_ver = read_text(rt / VERSION).strip()
        rt_css = read_text(rt / STYLE_CSS)
        rt_md5 = md5_hex(rt_css)
        rt_sha = get_paper_sha(read_text(rt / RESTYLE))
        ok = rt_ver == version and rt_md5 == eff["md5"] and rt_sha == eff["sha1_8"]
        out.append({"dir": str(rt), "ok": ok, "version": rt_ver, "md5": rt_md5, "sha": rt_sha,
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

    # 若之前已发布过同版本（幂等重复执行），不重复 commit / tag
    already_tagged = run_cmd(["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}"], cwd=root, timeout=30).returncode == 0
    tooling = ["scripts/sync_from_ankihub.py", "tests/cards/test_style_sync.py",
               "docs/样式同步发布SOP.md", "docs/新手从0到1开发指南.md", "AGENTS.md"]
    extra_docs = {doc_rel} if doc_rel else set()
    files_to_add = sorted(set(entries) | set(sync["wrote"]) | {STATE} | extra_docs
                          | {p for p in tooling if (root / p).exists()})
    # 发布过同一版本后再次 --release 修正：若 tag 仍指向当前 HEAD，则 amend 提交并移动 tag
    tag_commit = None
    if already_tagged:
        tag_commit = run_cmd(["git", "rev-parse", f"refs/tags/{tag}^{{commit}}"], cwd=root, timeout=30).stdout.strip()
    amend_mode = already_tagged and tag_commit == pre_commit
    if entries:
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
            if amend_mode:
                cm = run_cmd(["git", "commit", "--amend", "--no-edit"], cwd=root, timeout=120)
                if cm.returncode == 0:
                    run_cmd(["git", "tag", "-f", tag], cwd=root, timeout=60)
                    print(f"已在 {tag} 原提交上 amend（tag 仍指向最新提交）")
            else:
                cm = run_cmd(["git", "commit", "-m", msg], cwd=root, timeout=120)
            if cm.returncode != 0:
                raise SyncError("git commit 失败：" + (cm.stderr or cm.stdout).strip())
    if not already_tagged:
        tg = run_cmd(["git", "tag", tag], cwd=root, timeout=60)
        if tg.returncode != 0:
            raise SyncError("git tag 失败：" + (tg.stderr or tg.stdout).strip())

    rt_results = sync_runtime(root, bundle, new_ver, runtime_dir=args.runtime_dir)
    print("\n运行副本同步：")
    for r in rt_results:
        print("  -", r)
    rt_ok = all(r.get("ok") for r in rt_results) if rt_results else True
    if not rt_results:
        print("  （未发现运行副本目录，跳过）")

    print(f"\n本地发布完成：{tag}（发版前 HEAD {pre_commit[:8]}）")
    print(f"回滚：git reset --hard {pre_commit} && git tag -d {tag}")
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
    ap.add_argument("--sync", action="store_true", help="写入样式/指纹/版本/文档/状态")
    ap.add_argument("--release", action="store_true", help="同步 + 门禁 + 本地提交打标 + 更新运行副本")
    ap.add_argument("--push", action="store_true", help="推远端并等 GitHub Release（best-effort）")
    ap.add_argument("--dry-run", action="store_true", help="不写任何文件，只打印将发生的变化")
    ap.add_argument("--ankihub-repo", default=os.environ.get("ANKIHUB_REPO", DEFAULT_ANKIHUB))
    ap.add_argument("--settings", default=None, help="settings.json 路径（默认 AnkiHub 本机配置）")
    ap.add_argument("--asset", default=None, help="要同步的资产 id（默认 settings 的默认资产）")
    ap.add_argument("--bundle-file", default=None, help="离线 bundle JSON（跳过 cargo 导出）")
    ap.add_argument("--no-tweak", action="store_true", help="忽略已保存微调，仅同步基础 CSS")
    ap.add_argument("--bump", choices=("minor", "patch", "major"), default="minor")
    ap.add_argument("--remotes", default="local,github", help="--push 使用的远端，逗号分隔（默认 local,github）")
    ap.add_argument("--runtime-dir", action="append", default=None, help="运行副本目录，可重复传")
    ap.add_argument("--python", default=PY, help="跑门禁用的 python（默认当前解释器）")
    return ap


ARGS = None


def print_check(report, bundle):
    eff = bundle["effective"]
    a = bundle.get("asset", {})
    print(f"资产：{bundle['assetId']} · {a.get('name', '')} v{a.get('version', '')}（来源 {bundle.get('assetSource', '?')}）")
    print(f"AnkiHub 有效样式：md5 {eff['md5']} / sha1 {eff['sha1_8']} / {eff['chars']} 字符 / {eff['lines']} 行"
          f"（微调 {len(bundle.get('tweakParams') or {})} 项，updatedAt {bundle.get('tweakUpdatedAt') or '—'}）")
    print(f"技能当前 style.css：md5 {report['current']['md5']} / sha1 {report['current_sha']} / {report['current']['chars']} 字符 / {report['current']['lines']} 行")
    if report["param_diff"]:
        print("微调参数差异：")
        for k, old, new in report["param_diff"]:
            o = "∅" if old is None else format_num(old)
            n = "∅" if new is None else format_num(new)
            print(f"  - {k}: {o} → {n}")
    if report["reasons"]:
        print("结论：需要同步")
        for r in report["reasons"]:
            print("  *", r)
    else:
        print("结论：已一致，无需同步")
    for w in report.get("errors", []):
        if w != report.get("asset_warning"):
            print("错误：", w)
    if report.get("asset_warning"):
        print("警告：", report["asset_warning"])


def main(argv=None):
    global ARGS
    ap = build_parser()
    args = ap.parse_args(argv)
    ARGS = args
    root = Path(os.environ.get("SYNC_SKILL_ROOT", str(ROOT)))
    try:
        bundle = load_bundle(args)
        report = check_report(bundle, root, explicit_asset=bool(args.asset) or args.bundle_file is not None)

        if args.push:
            ver = read_text(root / VERSION).strip()
            remotes = [x.strip() for x in args.remotes.split(",") if x.strip()]
            res = push_remotes(root, ver, remotes)
            print("远端推送结果（best-effort）：")
            for r in res:
                print("  -", r)
            gh_pushed = any(r.get("remote") == "github" and r.get("tag") for r in res)
            if gh_pushed:
                gh = wait_github_release(ver)
            else:
                gh = {"ok": False, "reason": "github 未推送成功，跳过等待 Release"}
            print("GitHub Release：", gh)
            if not any(r.get("tag") for r in res):
                print("补推命令示例：git push local main && git push local v" + ver)
            return 0

        if args.release:
            if report.get("asset_warning"):
                raise SyncError(report["asset_warning"])
            if report.get("errors"):
                raise SyncError("存在错误，未执行：\n- " + "\n- ".join(report["errors"]))
            print_check(report, bundle)
            rel = release(bundle, root, args)
            if rel.get("dry_run"):
                return 0
            post = check_report(bundle, root, explicit_asset=True)
            if post["changed"]:
                raise SyncError("发布后复核仍显示有差异：" + "；".join(post["reasons"]))
            print("发布后复核：--check 一致（幂等）")
            return 0

        if args.sync:
            if report.get("asset_warning"):
                raise SyncError(report["asset_warning"])
            if report.get("errors"):
                raise SyncError("存在错误，未执行：\n- " + "\n- ".join(report["errors"]))
            print_check(report, bundle)
            res = apply_sync(bundle, root, bump=args.bump, dry_run=args.dry_run)
            if not res["changed"]:
                print(res["message"])
                return 0
            print(("将写入：\n  - " if args.dry_run else "已写入：\n  - ") + "\n  - ".join(res["wrote"]))
            print(f"版本：{res['old_version']} → {res['new_version']}")
            for w in res["warnings"]:
                print("提示：", w)
            if args.dry_run:
                return 0
            post = check_report(bundle, root, explicit_asset=True)
            if post["changed"]:
                raise SyncError("写入后复核仍有差异：" + "；".join(post["reasons"]))
            print("写入后复核：--check 一致")
            print("下一步：python3 scripts/sync_from_ankihub.py --release（门禁 + 本地发布）")
            return 0

        # 默认：--check
        print_check(report, bundle)
        if report.get("asset_warning"):
            return 2
        if report.get("errors"):
            return 2
        return 10 if report["changed"] else 0
    except SyncError as e:
        print("sync_from_ankihub 错误：" + str(e), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 2


if __name__ == "__main__":
    sys.exit(main())