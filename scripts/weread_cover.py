#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信读书「封面 / 详情页截图」入口：认书 + 探测客户端 + 给出采集路线。

用户只丢来一张封面截图（或详情页截图），没说页码、没说章节时，先跑这个：

    python3 weread_cover.py --image cover.png                 # 认书（人读）
    python3 weread_cover.py --image cover.png --json           # 给下游脚本用
    python3 weread_cover.py --image cover.png --probe          # 认书 + 判断本机能否操作客户端
    python3 weread_cover.py --image cover.png --open-client     # 以上 + 把微信读书唤到前台
    python3 weread_cover.py --probe-only                        # 只探测环境

它做四件事：

1. Vision OCR 截图（走 weread_ocr.py 同一套 Swift 工具，无需额外安装）；
2. 从 OCR 行里认「书名 / 作者 / 字数 / 推荐值 / 阅读进度」——书名靠字号 + 后缀词
   （实战/之道/指南…）+ 位置综合打分，不依赖某一本书的版式；
3. 探测 macOS 上的微信读书客户端：装在不在、跑没跑、有没有可截图的窗口、
   「屏幕录制」与「辅助功能」权限给没给（微信读书 Mac 版多为 App Store 包装形态，
   bundle id 恒为 com.tencent.weread，进程名 WeRead）；
4. 给出一条路线：能用客户端就 `weread_capture.py` 逐屏截图 → OCR，否则回落
   「笔记导出 / 截图包 / PDF」三种入口，并说明缺哪一步。

输出里 `--json` 的 client.usable=true 才代表「OCR + 截图取正文」这条路能走；
false 时不要硬试 GUI，按 plan.fallback 走。
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OCR_BIN_CACHE = os.path.expanduser("~/.cache/anki-card-generator/weread_ocr")
OCR_SWIFT = os.path.join(HERE, "weread_ocr.swift")

APP_PATHS = [
    "/Applications/微信读书.app",
    "/Applications/WeRead.app",
    os.path.expanduser("~/Applications/微信读书.app"),
    os.path.expanduser("~/Applications/WeRead.app"),
]
OWNER_NAMES = {"微信读书", "WeRead", "WeRead.app"}
BUNDLE_ID = "com.tencent.weread"

# 书名常见的收尾词：命中加分，不是硬性要求
TITLE_SUFFIX = (
    "之道", "实战", "指南", "手册", "大全", "入门", "进阶", "原理", "实践",
    "图解", "教程", "精要", "心法", "方法论", "笔记", "讲义", "全书", "详解",
)
# 这些行一定不是书名
BAD_SUBSTR = (
    "微信读书", "推荐值", "字数", "万字", "在读", "人点评", "会员", "付费",
    "已读", "进度", "书评", "点评", "简介", "内容简介", "目录", "作者简介",
    "划线", "想法", "笔记", "书架", "搜索", "阅读", "翻译", "目录",
)
AUTHOR_TAIL = ("著", "编著", "主编", "译", "等")

CJK = re.compile(r"[\u4e00-\u9fa5]")


def deps_dir():
    """和 build_apkg.py 共用依赖缓存，避免每个脚本各装一份 pyobjc。"""
    if os.environ.get("ANKI_SKILL_DEPS"):
        return os.environ["ANKI_SKILL_DEPS"]
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Caches", "anki-card-generator", "pydeps")
    return os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.join(home, ".cache")),
                        "anki-card-generator", "pydeps")


def ensure_gui_deps(auto_install=True):
    """确保 Quartz / AppKit 可导入；缺了就装到共享缓存目录（只装一次）。"""
    target = deps_dir()
    if target not in sys.path:
        sys.path.insert(0, target)
    try:
        import Quartz  # noqa: F401
        from AppKit import NSWorkspace  # noqa: F401
        return True
    except ImportError:
        if not auto_install:
            return False
    os.makedirs(target, exist_ok=True)
    sys.stderr.write("首次使用：安装 pyobjc（Quartz + Cocoa）到 %s …\n" % target)
    proc = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet", "--target", target,
         "pyobjc-framework-Quartz", "pyobjc-framework-Cocoa"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        sys.stderr.write((proc.stderr or "")[-400:] + "\n")
        return False
    import importlib
    importlib.invalidate_caches()
    try:
        import Quartz  # noqa: F401
        from AppKit import NSWorkspace  # noqa: F401
        return True
    except ImportError:
        return False


def cjk_len(text):
    return len(CJK.findall(text or ""))


def run_ocr(image):
    """调 Vision OCR，返回 [{text,x,y,w,h}]（y 为归一化底边，原点左下）。"""
    if not os.path.exists(OCR_SWIFT):
        raise SystemExit("找不到 OCR 源码：%s" % OCR_SWIFT)
    binary = OCR_BIN_CACHE
    if not (os.path.exists(binary) and os.path.getmtime(binary) >= os.path.getmtime(OCR_SWIFT)):
        os.makedirs(os.path.dirname(binary), exist_ok=True)
        proc = subprocess.run(["swiftc", "-O", OCR_SWIFT, "-o", binary],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr)
            raise SystemExit("Swift 编译失败；确认 swiftc 可用（需 Xcode 命令行工具）。")
    proc = subprocess.run([binary, image, "--json"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise SystemExit("OCR 失败：%s" % (proc.stderr or proc.stdout).strip())
    try:
        return json.loads(proc.stdout)["boxes"]
    except (ValueError, KeyError):
        raise SystemExit("OCR 输出无法解析：%s" % proc.stdout[:200])


def parse_cover(boxes):
    """从 OCR 文本框里认书。纯函数，方便单测。"""
    lines = []
    for b in boxes:
        text = (b.get("text") or "").strip()
        if not text:
            continue
        lines.append({"text": text, "x": b.get("x", 0), "y": b.get("y", 0),
                      "w": b.get("w", 0), "h": b.get("h", 0)})
    heights = [ln["h"] for ln in lines] or [1.0]
    max_h = max(heights) or 1.0
    joined = "\n".join(ln["text"] for ln in lines)

    # 书名候选打分
    # 详情页的书名行紧贴在一行「•作者」小字上面——这是最可靠的锚点
    bullet_authors = [ln for ln in lines if re.match(r"^[•·]\s*\S{2,10}$", ln["text"])]

    scored = []
    for ln in lines:
        t = ln["text"]
        if cjk_len(t) < 2 or len(t) > 34:
            continue
        if any(bad in t for bad in BAD_SUBSTR):
            continue
        score = 1.5 * (ln["h"] / max_h)
        if 8 <= len(t) <= 30:
            score += 1.0
        elif 3 <= len(t) <= 24:
            score += 0.5
        if t.endswith(TITLE_SUFFIX):
            score += 0.8
        if "：" in t or ":" in t:
            score += 0.4
        for a in bullet_authors:
            if 0 < a["y"] - ln["y"] < 0.05 and abs(a["x"] - ln["x"]) < 0.12:
                score += 2.0
                break
        if re.match(r"^第.{1,4}[章节]", t):
            score -= 0.6
        if re.search(r"(著|编著|主编|译)$", t):
            score -= 1.5
        scored.append((score, ln))
    scored.sort(key=lambda x: (-x[0], -x[1]["h"]))

    title = ""
    if scored:
        best = scored[0][1]
        title = best["text"]
        # 书名被拆成两三行（封面上的大字）：把紧邻上方/下方、同样是短行的接上
        if len(title) <= 8:
            near = [ln for ln in lines
                    if ln is not best and abs(ln["y"] - best["y"]) < 0.06
                    and 1 <= cjk_len(ln["text"]) and len(ln["text"]) <= 10
                    and not any(bad in ln["text"] for bad in BAD_SUBSTR)
                    and not re.search(r"(著|编著|主编|译)$", ln["text"])]
            near.sort(key=lambda ln: -ln["y"])
            for ln in near[:2]:
                title = (ln["text"] + title) if ln["y"] > best["y"] else (title + ln["text"])
        title = title.strip(" 　|｜·")

    # 作者：优先「XXX 著」这种尾巴
    author = ""
    for ln in sorted(lines, key=lambda l: -l["y"]):
        t = ln["text"].strip().lstrip("•·.、 ")
        m = re.match(r"^(.{1,20}?)\s*(%s)$" % "|".join(AUTHOR_TAIL), t)
        if m and cjk_len(m.group(1)) >= 2:
            author = m.group(1).strip()
            break
    if not author:
        # 详情页书名下方那行「•黄佳」
        for ln in sorted(lines, key=lambda l: -l["y"]):
            t = ln["text"].strip()
            m = re.match(r"^[•·]\s*([\u4e00-\u9fa5A-Za-z·.]{2,10})$", t)
            if m and not any(k in m.group(1) for k in ("微信", "读书", "推荐")):
                author = m.group(1)
                break
    if not author:
        m = re.search(r"作者[:：]\s*([^\s，,。]{2,20})", joined)
        if m:
            author = m.group(1)

    words = ""
    m = re.search(r"([\d.]+)\s*万\s*字?", joined)
    if m:
        words = m.group(1) + "万字"
    else:
        m = re.search(r"([\d.]+)\s*(千|百)\s*字", joined)
        if m:
            words = m.group(1) + m.group(2) + "字"
    rating = ""
    m = re.search(r"([\d.]+)\s*%", joined)
    if m:
        rating = m.group(0).replace(" ", "")
    rating_count = ""
    # 只认「N人点评 / N人评价」，不要把「1348人（在读）」当成点评人数
    m = re.search(r"(\d[\d,]*)\s*人\s*(?:点评|评价)", joined)
    if m:
        rating_count = m.group(1).replace(",", "") + " 人"
    progress = ""
    m = re.search(r"(?:已读|读至|读到)[^\d%]{0,6}([\d.]+)\s*%", joined)
    if m:
        progress = m.group(1) + "%"
    translator = ""
    for ln in sorted(lines, key=lambda l: -l["y"]):
        t = ln["text"].strip()
        m = re.match(r"^(.{1,20}?)\s*译$", t)
        if m and cjk_len(m.group(1)) >= 1:
            translator = m.group(1).strip()
            break
    if not translator:
        m = re.search(r"译者[:：]\s*([^\s，,。]{2,20})", joined)
        if m:
            translator = m.group(1)
    publisher = ""
    m = re.search(r"出版社[:：]\s*([^\s，,。]{2,30})", joined)
    if m:
        publisher = m.group(1)

    # 详情页 vs 纯封面：有字数/推荐值/人点评 → 详情页
    kind = "detail" if re.search(r"万字|推荐值|人点评", joined) else "cover"

    return {
        "title": title,
        "author": author,
        "translator": translator,
        "publisher": publisher,
        "words": words,
        "rating": rating,
        "rating_count": rating_count,
        "progress": progress,
        "kind": kind,
        "lines": [ln["text"] for ln in lines],
    }


def _bundle_plist(app_path):
    for rel in ("Contents/Info.plist", "Wrapper/WeRead.app/Info.plist"):
        p = os.path.join(app_path, rel)
        if os.path.exists(p):
            return p
    return None


def _plist_value(plist, key):
    try:
        out = subprocess.run(["/usr/libexec/PlistBuddy", "-c", "Print :%s" % key, plist],
                             capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        return out.stdout.strip() or ""
    except OSError:
        return ""


def _proc_list():
    out = subprocess.run(["ps", "-Ao", "pid=,command="], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    return [ln.strip() for ln in out.stdout.splitlines() if ln.strip()]


def probe_client(auto_install=True):
    """探测微信读书 macOS 客户端是否可用。"""
    info = {
        "os": "macos" if sys.platform == "darwin" else sys.platform,
        "installed": False,
        "app_path": "",
        "bundle_id": "",
        "running": False,
        "pid": None,
        "window_id": None,
        "window_size": None,
        "screen_capture": None,
        "accessibility": None,
        "usable": False,
        "blockers": [],
    }
    for app in APP_PATHS:
        if os.path.exists(app):
            info["installed"] = True
            info["app_path"] = app
            plist = _bundle_plist(app)
            if plist:
                info["bundle_id"] = _plist_value(plist, "CFBundleIdentifier") or BUNDLE_ID
            break
    if not info["installed"]:
        info["blockers"].append("没装微信读书客户端")
        return info

    for line in _proc_list():
        if "WeRead.app/WeRead" in line or re.search(r"\b微信读书\b", line):
            pid = line.split(None, 1)[0]
            if pid.isdigit():
                info["running"] = True
                info["pid"] = int(pid)
                break
    if not info["running"]:
        info["blockers"].append("客户端没在运行（--open-client 可唤起）")

    if not ensure_gui_deps(auto_install=auto_install):
        info["blockers"].append("缺 pyobjc（Quartz/Cocoa），且自动安装失败；"
                                "可手工：pip install --target %s pyobjc-framework-Quartz "
                                "pyobjc-framework-Cocoa" % deps_dir())
        return info
    import Quartz  # ensure_gui_deps 已把缓存目录塞进 sys.path

    info["screen_capture"] = bool(Quartz.CGPreflightScreenCaptureAccess())
    if not info["screen_capture"]:
        info["blockers"].append("没给「屏幕录制」权限（系统设置 → 隐私与安全性 → 屏幕录制）")
    # 辅助功能权限：直接调系统框架，免得再装 pyobjc-framework-ApplicationServices
    try:
        import ctypes
        lib = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        lib.AXIsProcessTrusted.restype = ctypes.c_bool
        info["accessibility"] = bool(lib.AXIsProcessTrusted())
        if not info["accessibility"]:
            info["blockers"].append("没给「辅助功能」权限（翻页按键需要）")
    except Exception:  # noqa: BLE001
        info["accessibility"] = None

    if info["running"]:
        wins = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID) or []
        best, best_area = None, 0
        for w in wins:
            owner = (w.get(Quartz.kCGWindowOwnerName) or "").strip()
            if owner not in OWNER_NAMES:
                continue
            b = w.get(Quartz.kCGWindowBounds) or {}
            area = float(b.get("Width", 0)) * float(b.get("Height", 0))
            if area > best_area:
                best, best_area = w, area
        if best:
            b = best.get(Quartz.kCGWindowBounds) or {}
            info["window_id"] = int(best.get(Quartz.kCGWindowNumber))
            info["window_size"] = [int(b.get("Width", 0)), int(b.get("Height", 0))]
        else:
            info["blockers"].append("没找到微信读书窗口（切到前台、打开一本书再试）")

    info["usable"] = bool(info["installed"] and info["running"] and info["window_id"]
                          and info["screen_capture"])
    return info


def open_client(app_path=None):
    target = app_path or next((p for p in APP_PATHS if os.path.exists(p)), "")
    if not target:
        return False, "没找到微信读书.app"
    proc = subprocess.run(["open", target], capture_output=True, text=True)
    if proc.returncode != 0:
        proc = subprocess.run(["open", "-b", BUNDLE_ID], capture_output=True, text=True)
    ok = proc.returncode == 0
    return ok, (proc.stderr.strip() if not ok else target)


def build_plan(book, client):
    usable = bool(client and client.get("usable"))
    plan = {
        "recommended": "D-gui-capture" if usable else "A-notes-export",
        "entry_d": {
            "steps": [
                "把微信读书前置，按 Ctrl+F / 点搜索框，输入书名（已复制到剪贴板）",
                "打开书 → 翻到要读的章节扉页（或直接跳到起始页）",
                "记下屏幕上第一屏左侧的印刷页码 P（双页屏写 P/P+1）",
                "python3 weread_capture.py --start <P> --screens <N> --out ./book/pages",
                "python3 weread_ocr.py --batch ./book/pages --enhanced ./book/text2",
                "python3 weread_pipeline.py page-numbers --workdir ./book   # 页码复核 → 章图",
            ],
            "note": "截图是兜底路径：客户端窗口别改大小（改了就整批重截），翻页后两屏 ahash 相同会告警。",
        },
        "fallback": {
            "A": "微信读书「笔记 / 划线」导出 txt → weread_notes.py",
            "B": "自己截好的 pages/ 截图包 → 直接从 weread_ocr.py 开始",
            "C": "自有 PDF / EPUB → ingest_source.py",
        },
    }
    if not usable:
        plan["why"] = (client or {}).get("blockers") or ["客户端不可用"]
    return plan


def main():
    ap = argparse.ArgumentParser(description="微信读书封面截图 → 认书 + 客户端探测 + 采集路线")
    ap.add_argument("--image", help="封面或详情页截图路径")
    ap.add_argument("--probe", action="store_true", help="同时探测微信读书客户端")
    ap.add_argument("--probe-only", action="store_true", help="只探测客户端，不做 OCR")
    ap.add_argument("--open-client", action="store_true", help="把客户端唤到前台（探测前执行）")
    ap.add_argument("--copy-title", action="store_true", help="把认出的书名复制到剪贴板")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--no-install", action="store_true", help="缺 pyobjc 时不自动安装")
    ap.add_argument("--install-deps", action="store_true", help="只装 GUI 依赖并退出")
    args = ap.parse_args()

    if args.install_deps:
        ok = ensure_gui_deps(auto_install=True)
        print("GUI 依赖：%s（%s）" % ("就绪" if ok else "安装失败", deps_dir()))
        return 0 if ok else 2
    if not args.image and not args.probe_only:
        ap.error("给 --image，或用 --probe-only 只探测环境")

    client = None
    if args.open_client:
        ok, msg = open_client()
        if not args.json:
            print("唤起微信读书：%s" % ("成功" if ok else "失败 %s" % msg))
        if ok:
            import time
            time.sleep(1.5)

    if args.probe or args.probe_only or args.open_client:
        client = probe_client(auto_install=not args.no_install)

    book = None
    if args.image:
        if not os.path.exists(args.image):
            raise SystemExit("截图不存在：%s" % args.image)
        book = parse_cover(run_ocr(args.image))

    if client is None and book is not None:
        # 认书时也顺手看一眼环境，让 JSON 能直接决定走不走向 GUI
        client = probe_client(auto_install=not args.no_install)

    plan = build_plan(book or {}, client)

    if args.copy_title and book and book["title"]:
        try:
            subprocess.run(["pbcopy"], input=book["title"].encode("utf-8"), check=False)
        except OSError:
            pass

    if args.json:
        print(json.dumps({"image": args.image, "book": book, "client": client, "plan": plan},
                         ensure_ascii=False, indent=2))
        return 0

    if book:
        print("书名：%s" % (book["title"] or "（没认出来，人工看一眼截图）"))
        if book["author"]:
            print("作者：%s" % book["author"])
        extra = [x for x in (book["words"], book["rating"],
                             ("已读 " + book["progress"]) if book["progress"] else "") if x]
        if extra:
            print("信息：%s　（%s）" % (" · ".join(extra),
                                    "详情页" if book["kind"] == "detail" else "封面"))
    if client:
        state = "可用" if client["usable"] else "不可用"
        print("客户端：%s%s%s" % (
            "已装" if client["installed"] else "未装",
            " · 运行中" if client["running"] else " · 未运行",
            " · 窗口 #%s" % client["window_id"] if client["window_id"] else ""))
        print("采集路线：%s（%s）" % ("D 客户端逐屏截图" if client["usable"] else "回落到笔记导出 / 截图包 / PDF",
                                state))
        for b in client["blockers"]:
            print("  ! %s" % b)
    print("下一步：%s" % plan["recommended"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
