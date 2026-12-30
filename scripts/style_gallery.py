#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「技能笔记样式总览」单文件 HTML：直观看到技能当前支持的样式、默认样式与同步状态。

用法：
  python3 scripts/style_gallery.py                 # 生成 docs/样式总览.html
  python3 scripts/style_gallery.py --open          # 生成后用系统浏览器打开
  python3 scripts/style_gallery.py --out /tmp/x.html --no-live
  python3 scripts/style_gallery.py --exporter /path/to/style_export

内容：
  - 头部：技能版本、默认样式、与 AnkiHub 默认样式（含微调）是否同步到位的实时判定；
  - 样式列表：config.json 的 styles（出包主题）+ styles/ 下其它皮肤（如 margin-note）；
  - 每套样式用真实 `card_render` 管线渲染 4 种题型示例（问答题 / 单选题 / 代码题 / 填空题），
    预览图是自包含 iframe（srcdoc），不依赖网络或外部文件；
  - 样式名 / 视觉 / 适用 / 正面分类 取自 styles/README.md 的表格，缺失时留空不编造。

退出码：0 成功；1 生成失败。不修改 `styles/` 样式文件、`config.json` 或 Anki 笔记；仅写出输出 HTML（默认 `docs/样式总览.html`，存在则覆盖同名输出）。
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import card_render  # noqa: E402
import card_format  # noqa: E402
from sync_from_ankihub import style_digest  # noqa: E402

STYLES_DIR = ROOT / "styles"
CONFIG_PATH = ROOT / "config.json"
VERSION_PATH = ROOT / "VERSION"
STATE_PATH = SCRIPTS / "style_sync_state.json"
README_STYLES = STYLES_DIR / "README.md"
DEFAULT_OUT = ROOT / "docs" / "样式总览.html"

# AnkiHub 样式导出器候选位置（按顺序探测；也可用 --exporter 或 ANKIHUB_STYLE_EXPORTER 指定）
EXPORTER_CANDIDATES = (
    "/Volumes/SanDis1TB/WK/WK-Tools/tools-anki-help/anki-deck-manager/src-tauri/target/debug/style_export",
    "/Volumes/SanDis1TB/WK/WK-Tools/tools-anki-help/anki-deck-manager/src-tauri/target/release/style_export",
)

SAMPLE_GENERATED_AT = "2026-12-27 20:30"
# 示例题型顺序（与 sample_config() 的 cards 顺序一致）
SAMPLE_TYPES = (("qa", "问答题"), ("mcq", "单选题"), ("code", "代码题"), ("cloze", "填空题"))


def sample_config():
    """示例卡片：走真实 card_render.prepare / render，覆盖常用题型与排版元素。"""
    cards = [
        {
            "type": "qa",
            "category": "质量概念",
            "source": "08_软件项目质量计划.md §第8章 软件项目质量计划 > 软件质量概述",
            "front": "软件质量的定义是什么，度量质量的基础是什么？",
            "back": ("软件质量可以从“满足需求”与“满足程度”两个层面理解："
                     "<ul><li>质量是产品或者服务满足明确和隐含需求能力的性能特性的总体</li>"
                     "<li>软件需求是度量软件质量的基础，不满足需求的软件就不具备质量</li>"
                     "<li>只满足明确定义的需求而忽略隐含需求，质量也得不到保证</li></ul>"
                     '<div class="extra"><b>要点：</b>软件需求是度量软件质量的基础；同时满足明确与隐含需求，才能形成完整质量。</div>'),
            "summary": "软件需求是度量软件质量的基础。",
        },
        {
            "type": "mcq",
            "category": "HTTP 基础",
            "source": "notes/http.md §状态码",
            "front": "以下哪种 HTTP 状态码表示“资源未找到”？\nA. 200 OK\nB. 301 Moved Permanently\nC. 404 Not Found\nD. 500 Internal Server Error",
            "back": "答案：C<br>404 表示服务器找不到请求的资源；200 成功、301 永久重定向、500 服务器内部错误。",
        },
        {
            "type": "code",
            "category": "代码解读",
            "source": "src/styles/apply.rs §写入样式与重试（file:12-17）",
            "front": "下面 Rust 代码中，写入样式失败后最多重试几次？",
            "code_lang": "Rust",
            "code_ref": "apply.rs:12-17",
            "code": ("for attempt in 0..2 {\n"
                     "    match update_model_css(&p.name, &css).await {\n"
                     "        Ok(()) => break,\n"
                     "        Err(e) => last_err = e,\n"
                     "    }\n"
                     "}"),
            "code_notes": [
                {"line": 13, "text": "每次尝试都会整段重写该模型的 CSS，而不是增量修改。"},
                {"line": 16, "text": "失败时保留错误并进入下一轮：循环最多跑 2 次（首次 + 1 次重试）。"},
            ],
            "code_result": "第 1 次写入成功，直接 break；最坏情况共调用 update_model_css 2 次。",
            "back": "共尝试 <b>2</b> 次（首次 + 1 次重试，重试前等待 250ms）。",
        },
        {
            "type": "cloze",
            "category": "Anki 同步",
            "source": "anki-db.md §集合字段",
            "text": "Anki 中用于强制全量同步的字段是 {{c1::scm::集合字段}}，它代表 schema modification time。",
            "extra": "scm 变化时，客户端会判定本地集合结构已变，要求全量同步。",
        },
    ]
    return {
        "deck": "样式总览示例",
        "generated_at": SAMPLE_GENERATED_AT,
        "model": {"fields": ["正面", "背面"]},
        "cards": cards,
    }


# ---------------------------------------------------------------- 采集


def read_text(path):
    return Path(path).read_text(encoding="utf-8")


def parse_readme_styles(path):
    """从 styles/README.md 的表格解析：| `key` | 名称 | 视觉 | 适用 | 正面是否显示分类 |。"""
    out = {}
    if not Path(path).exists():
        return out
    for line in read_text(path).splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 7:
            continue
        key = cells[1].strip("` ")
        if not key or key == "key" or " " in key:
            continue
        out[key] = {"name": cells[2], "visual": cells[3], "apply": cells[4], "front": cells[5]}
    return out


def short_name(name):
    """过长的中文名去掉括号补充说明，完整内容放 title。"""
    if not name:
        return ""
    base = name.split("（")[0].strip()
    return base or name


def load_config(root=ROOT):
    try:
        cfg = json.loads(read_text(root / "config.json"))
        if not isinstance(cfg, dict):
            cfg = {}
    except Exception:
        cfg = {}
    styles = [s for s in cfg.get("styles") or [] if isinstance(s, str)]
    default_style = card_format.default_style()
    if default_style not in styles:
        styles = list(styles) + ([default_style] if default_style else [])
    return {"defaultStyle": default_style, "styles": styles}


def build_preview_doc(css, bodies):
    """把 CSS 与若干卡面拼成自包含 iframe 文档（每个卡面用 section.card 包裹，与 Anki 渲染一致）。"""
    sep = '<div style="height:14px;background:#dfe4ea"></div>'
    sections = sep.join('<section class="card">%s</section>' % b for b in bodies)
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<style>%s</style></head><body style="margin:0;background:#dfe4ea">%s</body></html>'
        % (css, sections)
    )


def render_samples(style_key, sample_cfg):
    """用真实模板渲染示例卡：返回 ([{type,label,doc}...], 错误说明或 None)，每题型一个独立预览文档。"""
    try:
        prepared, _, _, _ = card_render.prepare(
            sample_cfg, ROOT, with_source=True, with_media=False, stamp_time=True
        )
        css, pairs = card_render.render(sample_cfg, prepared, style_key)
    except Exception as e:  # 非出包主题（如 margin-note）或渲染异常：保留说明，不编造预览
        return [], str(e)
    samples = []
    for idx, (typ, label) in enumerate(SAMPLE_TYPES):
        if idx >= len(pairs):
            break
        back = pairs[idx][1]  # 背面面包含 {{FrontSide}}，即「题干 + 答案」完整卡面
        samples.append({"type": typ, "label": label, "doc": build_preview_doc(css, [back])})
    return samples, None


def collect_style(root, key, config_styles, readme_table, is_default):
    d = root / "styles" / key
    css_path = d / "style.css"
    if not css_path.exists():
        return None
    css = read_text(css_path)
    digest = style_digest(css)
    files = ["style.css"]
    for name in ("qfmt.html", "afmt.html"):
        if (d / name).exists():
            files.append(name)
    meta = {}
    sj = d / "style.json"
    if sj.exists():
        try:
            meta = json.loads(read_text(sj)) or {}
        except Exception:
            meta = {}
    row = readme_table.get(key, {})
    name = meta.get("name") or row.get("name") or key
    templates_ok = None
    if (d / "qfmt.html").exists() or (d / "afmt.html").exists():
        q = read_text(d / "qfmt.html") if (d / "qfmt.html").exists() else ""
        a = read_text(d / "afmt.html") if (d / "afmt.html").exists() else ""
        templates_ok = ("__Q__" in q) and ("__A__" in a)
    return {
        "key": key,
        "name": name,
        "nameShort": short_name(name),
        "isDefault": is_default,
        "inConfig": key in config_styles,
        "visual": row.get("visual", ""),
        "apply": row.get("apply", ""),
        "frontCategory": row.get("front", ""),
        "files": files,
        "hasTemplates": templates_ok,
        "digest": digest,
        "samples": [],
        "previewError": None,
    }


def find_exporter(explicit=None):
    cand = []
    if explicit:
        cand.append(explicit)
    env = os.environ.get("ANKIHUB_STYLE_EXPORTER")
    if env:
        cand.append(env)
    cand.extend(EXPORTER_CANDIDATES)
    which = shutil.which("style_export")
    if which:
        cand.append(which)
    for p in cand:
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def live_from_exporter(exporter):
    """运行 style_export，实时读取 AnkiHub 当前默认资产 + 已保存微调后的有效样式。"""
    tmp = tempfile.mkdtemp(prefix="style-gallery-")
    out = os.path.join(tmp, "bundle.json")
    try:
        proc = subprocess.run([exporter, "--out", out], capture_output=True, text=True, timeout=30)
        if proc.returncode != 0 or not os.path.exists(out):
            return None, (proc.stderr or proc.stdout or "style_export 执行失败").strip()[:300]
        bundle = json.loads(read_text(out))
        eff = bundle.get("effective") or {}
        css = eff.get("css") or ""
        if not eff.get("md5") and css:
            eff["md5"] = style_digest(css)["md5"]
        asset = bundle.get("asset") or {}
        return {
            "available": True,
            "assetId": bundle.get("assetId"),
            "assetName": asset.get("name") or "",
            "assetVersion": asset.get("version") or "",
            "manifestMd5": asset.get("manifestMd5") or (bundle.get("base") or {}).get("md5"),
            "effectiveMd5": eff.get("md5"),
            "effectiveSha1_8": eff.get("sha1_8"),
            "effectiveChars": eff.get("chars"),
            "effectiveLines": eff.get("lines"),
            "tweakCount": len(bundle.get("tweakParams") or {}),
            "tweakParams": bundle.get("tweakParams") or {},
            "tweakUpdatedAt": bundle.get("tweakUpdatedAt") or "",
            "settingsPath": bundle.get("settingsPath") or "",
            "exporter": exporter,
        }, None
    except Exception as e:
        return None, str(e)[:300]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def load_state(root=ROOT):
    try:
        st = json.loads(read_text(root / "scripts" / "style_sync_state.json"))
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def build_report(root=ROOT, live="auto", exporter=None, now=None, with_preview=True):
    """汇总报告：config + 样式文件 + README 描述 + 同步判定 + 示例预览。"""
    root = Path(root)
    cfg = load_config(root)
    readme_table = parse_readme_styles(root / "styles" / "README.md")
    version = read_text(root / "VERSION").strip() if (root / "VERSION").exists() else ""

    style_dirs = sorted(p.name for p in (root / "styles").iterdir() if p.is_dir() and (p / "style.css").exists())
    order = [k for k in cfg["styles"] if k in style_dirs]
    order += [k for k in style_dirs if k not in order]  # 其余为皮肤（如 margin-note）

    sample_cfg = sample_config()
    styles = []
    for key in order:
        info = collect_style(root, key, cfg["styles"], readme_table, key == cfg["defaultStyle"])
        if not info:
            continue
        if with_preview and info["inConfig"]:
            info["samples"], info["previewError"] = render_samples(key, sample_cfg)
        elif not info["inConfig"]:
            info["previewError"] = "非出包主题（皮肤），不生成示例预览"
        styles.append(info)

    paper = next((s for s in styles if s["key"] == "paper"), None)
    paper_md5 = paper["digest"]["md5"] if paper else None
    state = load_state(root)

    live_error = None
    live_info = None
    if isinstance(live, dict):
        live_info = live
    elif live == "auto":
        ex = find_exporter(exporter)
        if ex:
            live_info, live_error = live_from_exporter(ex)
        else:
            live_error = "未找到 AnkiHub 样式导出器（style_export）"

    if live_info:
        target_md5 = live_info.get("effectiveMd5")
        target = {
            "source": "live",
            "label": "实时导出（AnkiHub style_export）",
            "assetId": live_info.get("assetId") or state.get("assetId") or "",
            "assetName": live_info.get("assetName") or state.get("assetName") or "",
            "assetVersion": live_info.get("assetVersion") or state.get("assetVersion") or "",
            "manifestMd5": live_info.get("manifestMd5") or state.get("manifestMd5") or "",
            "effectiveMd5": target_md5 or "",
            "effectiveSha1_8": live_info.get("effectiveSha1_8") or "",
            "effectiveChars": live_info.get("effectiveChars"),
            "effectiveLines": live_info.get("effectiveLines"),
            "tweakCount": live_info.get("tweakCount"),
            "tweakUpdatedAt": live_info.get("tweakUpdatedAt") or "",
            "exporter": live_info.get("exporter") or "",
        }
    else:
        target = {
            "source": "state",
            "label": "同步记录（scripts/style_sync_state.json）",
            "assetId": state.get("assetId") or "",
            "assetName": state.get("assetName") or "",
            "assetVersion": state.get("assetVersion") or "",
            "manifestMd5": state.get("manifestMd5") or "",
            "effectiveMd5": state.get("effectiveMd5") or "",
            "effectiveSha1_8": state.get("effectiveSha1_8") or "",
            "effectiveChars": state.get("effectiveChars"),
            "effectiveLines": state.get("effectiveLines"),
            "tweakCount": state.get("tweakParamCount"),
            "tweakUpdatedAt": state.get("tweakUpdatedAt") or "",
            "exporter": "",
        }

    in_sync = bool(paper_md5 and target["effectiveMd5"] and paper_md5 == target["effectiveMd5"])
    asset_switched = bool(target["assetId"] and state.get("assetId") and target["assetId"] != state.get("assetId"))
    reasons = []
    if not in_sync:
        reasons.append("技能 styles/paper/style.css 与 AnkiHub 当前默认样式不一致")
    if asset_switched:
        reasons.append("AnkiHub 默认资产已切换到 %s（技能已同步的是 %s）" % (target["assetId"], state.get("assetId")))
    if paper and paper.get("hasTemplates") is False:
        reasons.append("paper 模板 qfmt.html / afmt.html 缺少 __Q__ / __A__ 占位")
    if state.get("effectiveMd5") and target["effectiveMd5"] and state.get("effectiveMd5") != target["effectiveMd5"]:
        if live_info:
            reasons.append("同步记录已过期（AnkiHub 微调或资产在最近一次同步后有变化）")
    if state.get("tweakUpdatedAt") and target.get("tweakUpdatedAt") and state["tweakUpdatedAt"] != target["tweakUpdatedAt"]:
        if live_info:
            reasons.append("AnkiHub 微调更新于 %s，晚于同步记录 %s" % (target["tweakUpdatedAt"], state["tweakUpdatedAt"]))

    sync_ok = in_sync and not reasons
    pending = None
    if not sync_ok:
        pending = {"reasons": list(reasons), "paramDiff": [], "bump": "", "bumpReason": "",
                   "nextVersion": version, "currentVersion": version, "error": None}
        try:
            import sync_from_ankihub as _sync_mod
            old_css = read_text(root / "styles" / "paper" / "style.css")
            old_params, _ = _sync_mod.parse_override_params(old_css)
            new_params = (live_info or {}).get("tweakParams") or {}
            pd = _sync_mod.diff_params(old_params, new_params or {})
            kind, reason = _sync_mod.auto_bump(state, {
                "assetId": target.get("assetId"),
                "asset": {"version": target.get("assetVersion") or "",
                          "manifestMd5": target.get("manifestMd5") or ""},
                "base": {},
            })
            pending.update(
                paramDiff=[{"key": k, "old": o, "new": n} for k, o, n in pd],
                bump=kind, bumpReason=reason,
                nextVersion=_sync_mod.bump_version(version, kind) if version else "")
        except Exception as e:  # noqa: BLE001
            pending["error"] = str(e)[:200]

    sync = {
        "inSync": sync_ok,
        "reasons": reasons,
        "pending": pending,
        "skillVersion": version,
        "mode": "live" if live_info else "state",
        "label": target["label"],
        "liveError": live_error,
        "target": target,
        "paperMd5": paper_md5,
        "paperTemplates": (paper.get("hasTemplates") if paper else None),
        "paperSha1_8": paper["digest"]["sha1_8"] if paper else "",
        "paperChars": paper["digest"]["chars"] if paper else None,
        "paperLines": paper["digest"]["lines"] if paper else None,
        "state": {
            "skillVersion": state.get("skillVersion") or "",
            "syncedAt": state.get("syncedAt") or "",
            "manifestMd5": state.get("manifestMd5") or "",
            "effectiveMd5": state.get("effectiveMd5") or "",
            "tweakParamCount": state.get("tweakParamCount"),
            "tweakUpdatedAt": state.get("tweakUpdatedAt") or "",
        },
    }
    return {
        "skillVersion": version,
        "generatedAt": (now or datetime.now()).strftime("%Y-%m-%d %H:%M"),
        "defaultStyle": cfg["defaultStyle"],
        "configStyles": cfg["styles"],
        "styles": styles,
        "sync": sync,
    }


# ---------------------------------------------------------------- 渲染


def e(x):
    return html.escape("" if x is None else str(x), quote=True)


def fmt_num(n):
    return "—" if n is None else f"{int(n):,}"


def md_inline(text):
    """README 表格单元格的轻量 Markdown：**粗体** 与 `行内代码`，先转义再加标签。"""
    out = e(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"`([^`]+?)`", r"<code>\1</code>", out)
    out = out.replace("**", "")
    return out


def badge(text, kind):
    return '<span class="badge %s">%s</span>' % (kind, e(text))


def render_sync(sync):
    ok = sync["inSync"]
    t = sync["target"]
    st = sync["state"]
    pending = sync.get("pending") or {}
    cur_ver = sync.get("skillVersion") or ""
    rec_ver = st.get("skillVersion") or ""
    cls = "ok" if ok else "warn"
    if ok:
        title = "已同步到位"
        line = ("技能 <code>styles/paper/style.css</code> 与 AnkiHub 当前默认样式"
                "（基础 CSS + 已保存微调）逐字节一致，md5 相同。")
        ver_note = ""
        if cur_ver and rec_ver and cur_ver != rec_ver:
            ver_note = ("（技能当前功能版本 v%s 高于最近一次样式同步记录 v%s；样式本身已一致，属功能版本升级）"
                        % (e(cur_ver), e(rec_ver)))
        elif cur_ver:
            ver_note = "（技能版本 v%s 与同步记录一致）" % e(cur_ver)
    else:
        title = "有未发布改动（等待你手动发布）"
        line = ("客户端（AnkiHub）保存的改动只是本机草稿：技能仓库未改动、版本未变、运行副本未更新。"
                "原因：" + "；".join(sync["reasons"]))
        ver_note = ""
    cells = [
        ("AnkiHub 默认资产", e(t.get("assetName") or "—"),
         "%s · v%s · 清单 md5 %s" % (e(t.get("assetId") or "—"), e(t.get("assetVersion") or "—"),
                                   e((t.get("manifestMd5") or "")[:8] + "…"))),
        ("AnkiHub 有效样式", "<code>md5 %s…</code> · <code>sha1 %s</code>" % (
            e((t.get("effectiveMd5") or "")[:8]), e(t.get("effectiveSha1_8") or "—")),
         "%s 字符 / %s 行 · 微调 %s 项 · 更新于 %s" % (
             fmt_num(t.get("effectiveChars")), fmt_num(t.get("effectiveLines")),
             e(t.get("tweakCount") if t.get("tweakCount") is not None else "—"),
             e(t.get("tweakUpdatedAt") or "—"))),
        ("技能 paper 样式", "<code>md5 %s…</code> · <code>sha1 %s</code>" % (
            e((sync.get("paperMd5") or "")[:8]), e(sync.get("paperSha1_8") or "—")),
         "%s 字符 / %s 行 · 模板 qfmt/afmt %s" % (
             fmt_num(sync.get("paperChars")), fmt_num(sync.get("paperLines")),
             ("✓" if sync.get("paperTemplates") else ("—" if sync.get("paperTemplates") is None else "✗")))),
        ("最近同步记录", "v%s · %s" % (e(rec_ver or "—"), e(st.get("syncedAt") or "—")),
         "记录 md5 %s…" % e((st.get("effectiveMd5") or "")[:8])),
    ]
    kv = "".join(
        '<div class="kv-item"><span>%s</span><b>%s</b><i>%s</i></div>' % (e(k), v, sub)
        for k, v, sub in cells
    )
    extra = ""
    if not ok:
        pd = pending.get("paramDiff") or []
        diff_rows = "".join(
            '<li><code>%s</code>：<b>%s</b> → <b>%s</b></li>' % (
                e(d["key"]), e("∅（未设置）" if d["old"] is None else d["old"]),
                e("∅（移除）" if d["new"] is None else d["new"]))
            for d in pd
        )
        diff_html = ('<ul class="pending-diff">%s</ul>' % diff_rows if diff_rows
                     else '<div class="pending-none">无微调参数差异（由资产/基础 CSS 变化触发）</div>')
        bump = pending.get("bump") or ""
        next_v = pending.get("nextVersion") or ""
        if bump and next_v and cur_ver:
            ver_line = ("预计版本：<b>v%s → v%s</b>（<code>%s</code>：%s）"
                        % (e(cur_ver), e(next_v), e(bump), e(pending.get("bumpReason") or "")))
        else:
            ver_line = "预计版本：发布时按改动类型自动判断（仅微调→patch，资产/基础 CSS 变化→minor）"
        last = ("上次同步：v%s · %s%s" % (
            e(rec_ver or "—"), e(st.get("syncedAt") or "—"),
            ("；技能当前版本 v%s" % e(cur_ver)) if cur_ver else ""))
        err = ('<div class="pending-none">差异计算提示：%s</div>' % e(pending["error"])) if pending.get("error") else ""
        extra = (
            '<div class="pending-box">'
            '<div class="pending-title">累积变更（截至本次生成，尚未发布到技能）</div>'
            '<div class="pending-line">%s</div>%s'
            '<div class="pending-line">%s</div>%s'
            '<div class="pending-line">%s</div>'
            '<div class="sync-cmd">仅由你手动发布：在 AnkiHub「笔记样式 → 技能发布」点「同步并发布技能…」并确认，'
            '或在终端执行<br>'
            '<code>python3 scripts/sync_from_ankihub.py --release --yes</code>（仅本地发布）<br>'
            '<code>python3 scripts/sync_from_ankihub.py --release --yes --push --yes --remotes github,origin</code>'
            '（本地 + 推 GitHub/Gitee 并等 Release）<br>'
            '保存微调 / 切默认资产 / 一键替换都不会自动同步或发版；发布后用 <code>python3 scripts/style_gallery.py</code> 重新生成本页。</div>'
            '</div>' % (ver_line, diff_html, last, err, "")
        )
    src = '<div class="sync-src">判定依据：%s' % e(sync["label"])
    if sync.get("liveError") and sync["mode"] == "state":
        src += ' · 未取到实时导出：%s' % e(sync["liveError"])
    src += "</div>"
    if ok and ver_note:
        extra = '<div class="sync-cmd sync-cmd-ok">%s</div>' % ver_note
    return (
        '<section class="sync-card %s">'
        '<div class="sync-head"><span class="sync-dot"></span><h2>同步状态：%s</h2>%s</div>'
        '<p class="sync-line">%s</p><div class="kv">%s</div>%s</section>'
        % (cls, e(title), src, line, kv, extra)
    )


def render_style_card(s, sync):
    key = s["key"]
    d = s["digest"]
    badges = []
    if s["isDefault"]:
        badges.append(badge("默认样式", "default"))
    if key == "paper":
        badges.append(badge("已同步 AnkiHub" if sync["inSync"] else "未同步 AnkiHub",
                            "sync-ok" if sync["inSync"] else "sync-bad"))
    if not s["inConfig"]:
        badges.append(badge("皮肤 · 非出包主题", "skin"))
    if s.get("hasTemplates"):
        badges.append(badge("自定义模板 qfmt/afmt", "plain"))
    rows = []
    if s.get("visual"):
        rows.append(("视觉", md_inline(s["visual"])))
    if s.get("apply"):
        rows.append(("适用", md_inline(s["apply"])))
    if s.get("frontCategory"):
        rows.append(("正面分类", md_inline(s["frontCategory"])))
    rows.append(("文件", " · ".join("<code>%s</code>" % e(f) for f in s["files"])))
    rows.append(("指纹", "<code>md5 %s…</code> · <code>sha1 %s</code><br>%s 字符 / %s 行" % (
        e(d["md5"][:8]), e(d["sha1_8"]), fmt_num(d["chars"]), fmt_num(d["lines"]))))
    dl = "".join("<dt>%s</dt><dd>%s</dd>" % (k, v) for k, v in rows)

    samples = s.get("samples") or []
    if samples:
        tabs = "".join(
            '<button type="button" data-idx="%d"%s>%s</button>' % (i, ' class="on"' if i == 0 else "", e(x["label"]))
            for i, x in enumerate(samples)
        )
        preview = (
            '<div class="preview-head">示例效果 · 真实模板渲染（<span>切换题型看对应卡面，卡内可滚动</span>）</div>'
            '<div class="preview-tabs" data-style="%s" role="tablist">%s</div>'
            '<div class="preview-scroll"><iframe sandbox="allow-scripts" data-style="%s" title="%s 样式示例" '
            'srcdoc="%s"></iframe></div>' % (e(key), tabs, e(key), e(key), e(samples[0]["doc"]))
        )
    else:
        preview = '<div class="preview-empty">%s</div>' % e(s.get("previewError") or "暂无示例预览")

    return (
        '<article class="style-card%s" id="style-%s">'
        '<div class="style-info">'
        '<div class="style-title"><h2>%s</h2>%s</div>'
        '%s'
        '<dl>%s</dl></div>'
        '<div class="style-preview">%s</div>'
        '</article>'
        % (" is-default" if s["isDefault"] else "", e(key), e(key), "".join(badges),
           ('<p class="style-name" title="%s">%s</p>' % (e(s["name"]), e(s["nameShort"]))
            if s["nameShort"] and s["nameShort"].lower() != key.lower() else ""),
           dl, preview)
    )


def docs_json(report):
    """内联给前端切换题型用的预览文档表（JSON，转义 </ 防提前闭合 script）。"""
    docs = {s["key"]: [x["doc"] for x in (s.get("samples") or [])] for s in report["styles"]}
    return json.dumps(docs, ensure_ascii=False).replace("</", "<\\/")


def render_html(report):
    styles = report["styles"]
    default_key = report["defaultStyle"]
    default_style = next((s for s in styles if s["key"] == default_key), None)
    default_label = default_style["nameShort"] if default_style else default_key
    n_cfg = sum(1 for s in styles if s["inConfig"])
    n_skin = len(styles) - n_cfg

    nav = "".join(
        '<a href="#style-%s"%s>%s%s</a>' % (
            e(s["key"]), ' class="on"' if s["isDefault"] else "",
            e(s["key"]), ' <em>默认</em>' if s["isDefault"] else "")
        for s in styles
    )
    cards = "".join(render_style_card(s, report["sync"]) for s in styles)

    return """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>anki-card-generator · 笔记样式总览</title>
<style>
:root{--bg:#f3f5f8;--panel:#fff;--line:#e2e7ee;--text:#17212f;--text-2:#4b5b70;--text-3:#7b8a9c;--brand:#1f5fa8;--gold:#a4661a;--gold-bg:#fdf3dd;--ok:#177245;--ok-bg:#e7f5ed;--bad:#b3261e;--bad-bg:#fdecea}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;line-height:1.55}
code{font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace;font-size:.92em;background:#eef2f7;border-radius:4px;padding:1px 5px}
.hero{max-width:1480px;margin:0 auto;padding:26px 28px 6px}
.hero-top{display:flex;justify-content:space-between;gap:18px;align-items:flex-end;flex-wrap:wrap}
h1{margin:0 0 6px;font-size:24px;letter-spacing:.2px}
.sub{margin:0;color:var(--text-2);font-size:14px}
.sub b{color:var(--text)}
.hero-meta{font-size:12.5px;color:var(--text-3);text-align:right;white-space:nowrap}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600;line-height:1.6;vertical-align:middle}
.badge.default{background:var(--gold-bg);color:var(--gold);border:1px solid #e6c88a}
.badge.sync-ok{background:var(--ok-bg);color:var(--ok);border:1px solid #b6dfc7}
.badge.sync-bad{background:var(--bad-bg);color:var(--bad);border:1px solid #f0b8b3}
.badge.skin{background:#eef1f6;color:var(--text-2);border:1px solid #d5dce6}
.badge.plain{background:#eef4fc;color:var(--brand);border:1px solid #c4d8f2}
.sync-card{margin:16px 0 14px;padding:16px 18px;border-radius:14px;background:var(--panel);border:1px solid var(--line);border-left:5px solid var(--ok);box-shadow:0 8px 26px -22px rgba(0,20,50,.45)}
.sync-card.warn{border-left-color:var(--bad)}
.sync-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.sync-head h2{margin:0;font-size:17px}
.sync-dot{width:11px;height:11px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 4px var(--ok-bg)}
.sync-card.warn .sync-dot{background:var(--bad);box-shadow:0 0 0 4px var(--bad-bg)}
.sync-src{margin-left:auto;font-size:12px;color:var(--text-3)}
.sync-line{margin:8px 0 12px;color:var(--text-2);font-size:14px}
.kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px}
.kv-item{border:1px solid var(--line);border-radius:10px;padding:9px 12px;background:#fafbfd}
.kv-item span{display:block;font-size:12px;color:var(--text-3)}
.kv-item b{display:block;font-size:13.5px;margin:2px 0;font-weight:600}
.kv-item i{display:block;font-style:normal;font-size:12px;color:var(--text-2)}
.sync-cmd{margin-top:12px;padding:9px 12px;border-radius:9px;background:var(--bad-bg);color:var(--bad);font-size:13px;line-height:1.9}
.sync-cmd-ok{background:var(--ok-bg);color:var(--ok)}
.sync-cmd code{background:#fff8;color:inherit}
.pending-box{margin-top:12px;border:1px solid #f0c9c5;border-radius:10px;padding:10px 12px;background:#fff9f8}
.pending-title{font-size:13px;font-weight:700;color:var(--bad);margin-bottom:6px}
.pending-line{font-size:13px;color:var(--text-2);margin:3px 0}
.pending-diff{margin:4px 0 6px;padding-left:18px;font-size:13px;color:var(--text-2)}
.pending-none{font-size:12.5px;color:var(--text-3);margin:4px 0}
.jump{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:4px}
.jump a{text-decoration:none;color:var(--text-2);background:var(--panel);border:1px solid var(--line);border-radius:999px;padding:4px 12px;font-size:13px}
.jump a.on{color:var(--gold);border-color:#e6c88a;background:var(--gold-bg);font-weight:600}
.jump a em{font-style:normal;font-size:11px;margin-left:2px}
.view-toggle{margin-left:auto;display:flex;align-items:center;gap:6px;font-size:12.5px;color:var(--text-3)}
.view-toggle button{border:1px solid var(--line);background:var(--panel);color:var(--text-2);border-radius:8px;padding:3px 10px;font-size:12.5px;cursor:pointer}
.view-toggle button.on{background:var(--brand);border-color:var(--brand);color:#fff}
main{max-width:1480px;margin:0 auto;padding:8px 28px 60px}
.style-card{display:grid;grid-template-columns:minmax(280px,340px) 1fr;gap:18px;background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:18px;margin-top:16px;scroll-margin-top:14px}
.style-card.is-default{border-color:#e2c27f;box-shadow:0 0 0 2px var(--gold-bg) inset}
.style-info{min-width:0}
.style-title{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.style-title h2{margin:0;font-size:19px;font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace}
.style-name{margin:4px 0 10px;font-size:14px;color:var(--text-2);font-weight:600}
dl{margin:0;display:grid;grid-template-columns:64px 1fr;gap:6px 10px;font-size:13px}
dt{color:var(--text-3)}
dd{margin:0;color:var(--text-2);min-width:0;overflow-wrap:anywhere}
.style-preview{min-width:0;display:flex;flex-direction:column;gap:8px}
.preview-head{font-size:12.5px;color:var(--text-3)}
.preview-head span{color:var(--text-3)}
.preview-tabs{display:flex;gap:6px;flex-wrap:wrap}
.preview-tabs button{border:1px solid var(--line);background:#fafbfd;color:var(--text-2);border-radius:8px;padding:3px 12px;font-size:12.5px;cursor:pointer}
.preview-tabs button.on{background:var(--brand);border-color:var(--brand);color:#fff;font-weight:600}
.preview-scroll{overflow:auto;background:#dfe4ea;border-radius:12px;padding:12px;border:1px solid var(--line)}
.preview-scroll iframe{display:block;width:390px;height:640px;border:0;border-radius:10px;background:#fff;box-shadow:0 10px 28px -18px rgba(0,20,50,.5)}
body[data-vw="wide"] .preview-scroll iframe{width:760px;height:760px}
.preview-empty{display:flex;align-items:center;justify-content:center;min-height:120px;border:1px dashed var(--line);border-radius:12px;color:var(--text-3);font-size:13px;background:#fafbfd;padding:16px;text-align:center}
footer{max-width:1480px;margin:0 auto;padding:0 28px 34px;color:var(--text-3);font-size:12.5px}
footer code{background:#e7ecf2}
@media (max-width:960px){.style-card{grid-template-columns:1fr}.hero,main,footer{padding-left:14px;padding-right:14px}.sync-src{margin-left:0}}
</style>
</head>
<body data-vw="phone">
<header class="hero">
  <div class="hero-top">
    <div>
      <h1>anki-card-generator · 笔记样式总览</h1>
      <p class="sub">技能当前支持 <b>__N_CFG__</b> 套出包样式__SKIN_TEXT__ · 默认样式 <span class="badge default">__DEFAULT__</span></p>
    </div>
    <div class="hero-meta">技能版本 v__VERSION__<br>生成于 __GENERATED__</div>
  </div>
  __SYNC__
  <nav class="jump" aria-label="样式跳转">
    __NAV__
    <div class="view-toggle"><span>预览宽度</span><button type="button" data-vw="phone" class="on">手机 390</button><button type="button" data-vw="wide">宽屏 760</button></div>
  </nav>
</header>
<main>
__CARDS__
</main>
<footer>本页由 <code>python3 scripts/style_gallery.py</code> 从技能仓库实时生成：样式说明取自 <code>styles/README.md</code>，示例用 <code>card_render</code> 真实模板渲染；不修改任何样式文件。同步判定对比 <code>styles/paper/style.css</code> 与 AnkiHub 当前默认样式（基础 CSS + 已保存微调）。</footer>
<script>
window.__GALLERY_DOCS__ = __GALLERY_DOCS_JSON__;
document.querySelectorAll('.view-toggle button').forEach(function (b) {
  b.addEventListener('click', function () {
    document.body.dataset.vw = b.dataset.vw;
    document.querySelectorAll('.view-toggle button').forEach(function (x) { x.classList.toggle('on', x === b); });
  });
});
document.querySelectorAll('.preview-tabs').forEach(function (tabs) {
  var key = tabs.dataset.style;
  var frame = document.querySelector('iframe[data-style="' + key + '"]');
  tabs.addEventListener('click', function (ev) {
    var btn = ev.target.closest('button[data-idx]');
    if (!btn || !frame) return;
    tabs.querySelectorAll('button').forEach(function (x) { x.classList.toggle('on', x === btn); });
    var list = (window.__GALLERY_DOCS__ || {})[key] || [];
    var doc = list[Number(btn.dataset.idx)];
    if (doc != null) frame.srcdoc = doc;
  });
});
</script>
</body>
</html>
""".replace("__N_CFG__", str(n_cfg)) \
   .replace("__SKIN_TEXT__", (" ＋ %d 套皮肤（非出包）" % n_skin) if n_skin else "") \
   .replace("__DEFAULT__", e(default_label)) \
   .replace("__VERSION__", e(report["skillVersion"])) \
   .replace("__GENERATED__", e(report["generatedAt"])) \
   .replace("__SYNC__", render_sync(report["sync"])) \
   .replace("__NAV__", nav) \
   .replace("__CARDS__", cards) \
   .replace("__GALLERY_DOCS_JSON__", docs_json(report))


# ---------------------------------------------------------------- CLI


def main(argv=None):
    ap = argparse.ArgumentParser(description="生成技能笔记样式总览 HTML（样式 / 默认 / 同步状态 / 示例效果）")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="输出 HTML 路径（默认 docs/样式总览.html）")
    ap.add_argument("--open", action="store_true", help="生成后用系统浏览器打开")
    ap.add_argument("--no-live", action="store_true", help="不调用 AnkiHub style_export，按同步记录判定")
    ap.add_argument("--exporter", default=None, help="指定 AnkiHub style_export 可执行文件路径")
    ap.add_argument("--no-preview", action="store_true", help="不渲染示例预览（快速生成，仅清单与状态）")
    ap.add_argument("--json", action="store_true", help="额外把报告摘要 JSON 打到标准输出")
    args = ap.parse_args(argv)

    try:
        report = build_report(
            ROOT,
            live=None if args.no_live else "auto",
            exporter=args.exporter,
            with_preview=not args.no_preview,
        )
        page = render_html(report)
        out = Path(args.out).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page, encoding="utf-8")
    except Exception as ex:
        print("生成样式总览失败：%s" % ex, file=sys.stderr)
        return 1

    sync = report["sync"]
    print("样式总览已生成：%s" % out)
    print("技能版本：v%s · 默认样式：%s · 出包样式 %d 套 / 皮肤 %d 套" % (
        report["skillVersion"], report["defaultStyle"],
        sum(1 for s in report["styles"] if s["inConfig"]),
        sum(1 for s in report["styles"] if not s["inConfig"])))
    for s in report["styles"]:
        marks = []
        if s["isDefault"]:
            marks.append("默认")
        if not s["inConfig"]:
            marks.append("皮肤/非出包")
        if s["isDefault"] or s["key"] == "paper":
            marks.append("md5 " + s["digest"]["md5"][:8])
        marks.append("示例 %d 种题型" % len(s.get("samples") or []) if s.get("samples") else "无示例")
        print("  - %-12s %s" % (s["key"], " · ".join(marks)))
    print("同步状态：%s（依据：%s）" % ("已同步到位" if sync["inSync"] else "未同步", sync["label"]))
    for r in sync["reasons"]:
        print("  ! " + r)
    if args.json:
        slim = {
            "skillVersion": report["skillVersion"],
            "defaultStyle": report["defaultStyle"],
            "styles": [{"key": s["key"], "isDefault": s["isDefault"], "inConfig": s["inConfig"],
                        "md5": s["digest"]["md5"], "samples": [x["type"] for x in (s.get("samples") or [])]} for s in report["styles"]],
            "sync": sync,
        }
        print(json.dumps(slim, ensure_ascii=False, indent=2))
    if args.open:
        webbrowser.open(out.as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())