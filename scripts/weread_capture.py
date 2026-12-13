#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信读书（macOS 桌面版）逐屏截图：Quartz 翻页 + 窗口截图 + 黑边裁剪。

为什么不用 osascript / 后台按键：
  - osascript System Events 常被自动化权限拦截（-10004）；
  - 后台 pid 投递的 HID 事件会被丢弃，截图核对页码不变；
  - 只有「NSWorkspace 前置应用 + CGEventPost(kCGHIDEventTap)」稳定可靠。

用法：
  # 从第 54 页开始（双页并排，屏 54/55），向前截 16 屏
  python3 weread_capture.py --start 54 --screens 16 --out ./微信读书-第三章/pages

  # 先回翻 8 屏回到章节扉页，再向前截；显式指定窗口 id 与裁剪框
  python3 weread_capture.py --rewind 8 --start 54 --end 84 --out ... \\
      --window-id 14763 --crop 41,41,1868,2622

输出：
  <out>/page_054-055.png …  （文件名中的页码为「预期页码」，须由 weread_pipeline.py 的
                            page-numbers 子命令用 OCR 复核，禁止只看拼图缩略图判断）
  <out>/capture.json        本次截图的参数、窗口、裁剪框与文件清单
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime

KEY_LEFT = 123
KEY_RIGHT = 124


def _deps_dir():
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Caches", "anki-card-generator", "pydeps")
    return os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.join(home, ".cache")),
                        "anki-card-generator", "pydeps")


def load_quartz():
    # 依赖和 build_apkg / weread_cover 共用一份缓存目录
    target = _deps_dir()
    if target not in sys.path:
        sys.path.insert(0, target)
    try:
        import Quartz  # noqa: F401
        from AppKit import NSWorkspace  # noqa: F401
        return Quartz, NSWorkspace
    except ImportError as exc:
        sys.stderr.write(
            "缺少 pyobjc。先跑一次依赖安装：\n"
            "  python3 weread_cover.py --install-deps\n"
            "（等价于 pip install --target ~/Library/Caches/anki-card-generator/pydeps "
            "pyobjc-framework-Quartz pyobjc-framework-Cocoa）\n"
            "原始错误：%s\n" % exc
        )
        raise SystemExit(2)


def find_window(Quartz, app_name, explicit_id=None):
    """按窗口标题栏 ownerName 找微信读书窗口；不传 id 时取可见面积最大的那个。"""
    if explicit_id is not None:
        return int(explicit_id)
    candidates = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly
        | Quartz.kCGWindowListExcludeDesktopElements,
        Quartz.kCGNullWindowID,
    )
    best, best_area = None, 0
    for w in candidates or []:
        owner = str(w.get("kCGWindowOwnerName") or "")
        name = str(w.get("kCGWindowName") or "")
        if app_name not in owner and app_name not in name:
            continue
        if int(w.get("kCGWindowLayer") or 0) != 0:
            continue
        bounds = w.get("kCGWindowBounds") or {}
        area = float(bounds.get("Width") or 0) * float(bounds.get("Height") or 0)
        if area > best_area:
            best, best_area = int(w.get("kCGWindowNumber")), area
    return best


def activate(NSWorkspace, app_name):
    ws = NSWorkspace.sharedWorkspace()
    apps = [a for a in ws.runningApplications() if str(a.localizedName()) == app_name]
    if not apps:
        raise SystemExit("未找到运行中的「%s」，请先打开。" % app_name)
    apps[0].activateWithOptions_(1 << 1)  # ignoring other apps
    time.sleep(0.8)
    return apps[0]


def key(Quartz, code):
    Quartz.CGEventPost(
        Quartz.kCGHIDEventTap,
        Quartz.CGEventCreateKeyboardEvent(None, code, True),
    )
    Quartz.CGEventPost(
        Quartz.kCGHIDEventTap,
        Quartz.CGEventCreateKeyboardEvent(None, code, False),
    )


def _ahash(path, size=8):
    """平均哈希：用于检测「翻页没生效、两屏一模一样」。"""
    from PIL import Image
    im = Image.open(path).convert("L").resize((size, size), Image.BOX)
    vals = list(im.tobytes())
    avg = sum(vals) / float(len(vals))
    bits = "".join("1" if v >= avg else "0" for v in vals)
    return "%016x" % int(bits, 2)


def detect_content_box(path):
    """检测截图四周黑边，返回 (x, y, w, h)；检测失败返回 None。"""
    from PIL import Image

    im = Image.open(path).convert("L")
    scale = 4
    small = im.resize((max(1, im.width // scale), max(1, im.height // scale)))
    px = small.load()
    w, h = small.size

    def row_has(y):
        return sum(1 for x in range(w) if px[x, y] > 32) > max(3, w * 0.02)

    def col_has(x):
        return sum(1 for y in range(h) if px[x, y] > 32) > max(3, h * 0.02)

    top, bottom = 0, h - 1
    while top < h and not row_has(top):
        top += 1
    while bottom > top and not row_has(bottom):
        bottom -= 1
    left, right = 0, w - 1
    while left < w and not col_has(left):
        left += 1
    while right > left and not col_has(right):
        right -= 1

    x = left * scale
    y = top * scale
    cw = min(im.width, (right + 1) * scale) - x
    ch = min(im.height, (bottom + 1) * scale) - y
    if cw < im.width * 0.5 or ch < im.height * 0.5:
        return None  # 深色主题等场景检测不可靠，交给用户显式 --crop
    return x, y, cw, ch


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app-name", default="微信读书")
    ap.add_argument("--window-id", type=int, default=None,
                    help="窗口 ID；缺省自动探测（取面积最大的可见窗口）")
    ap.add_argument("--start", type=int, required=True,
                    help="起始左页码，如 54 表示双页屏 54/55；单页模式传当前页码")
    ap.add_argument("--screens", type=int, default=None, help="要截的屏数")
    ap.add_argument("--end", type=int, default=None,
                    help="截到该左页码为止（含），与 --screens 二选一")
    ap.add_argument("--rewind", type=int, default=0,
                    help="开始前先回翻 N 屏（用于从当前位置回到章节扉页）")
    ap.add_argument("--mode", choices=["double", "single"], default="double",
                    help="double=双页并排（默认）；single=单页/滚动模式")
    ap.add_argument("--resume", action="store_true",
                    help="已存在的截图不重截（只继续翻页补齐）；要求窗口仍停在 --start 那一屏")
    ap.add_argument("--out", required=True, help="截图输出目录")
    ap.add_argument("--crop", default="auto",
                    help="裁剪框 x,y,w,h；auto=自动检测黑边；none=不裁剪")
    ap.add_argument("--pad", type=int, default=3, help="文件名页码补零位数，默认 3")
    ap.add_argument("--delay", type=float, default=0.55, help="翻页后等待秒数，默认 0.55")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不操作 GUI")
    args = ap.parse_args()

    if args.screens is None and args.end is None:
        ap.error("必须给 --screens 或 --end")
    step = 2 if args.mode == "double" else 1
    screens = args.screens if args.screens is not None else (args.end - args.start) // step + 1
    if screens < 1:
        ap.error("屏数必须 >= 1")

    pages = []
    for i in range(screens):
        left = args.start + step * i
        pages.append((left, left + 1) if args.mode == "double" else (left, None))

    def fname(left, right):
        if right is None:
            return "page_%0*d.png" % (args.pad, left)
        return "page_%0*d-%0*d.png" % (args.pad, left, args.pad, right)

    if args.dry_run:
        print("将截取 %d 屏（%s 模式）：%s … %s" % (
            screens, args.mode, fname(*pages[0]), fname(*pages[-1])))
        return

    Quartz, NSWorkspace = load_quartz()
    window_id = find_window(Quartz, args.app_name, args.window_id)
    if not window_id:
        raise SystemExit("未找到「%s」窗口；可用 --window-id 显式指定。" % args.app_name)
    activate(NSWorkspace, args.app_name)

    os.makedirs(args.out, exist_ok=True)
    from PIL import Image

    for _ in range(args.rewind):
        key(Quartz, KEY_LEFT)
        time.sleep(args.delay)

    # 注意：macOS 的 screencapture 无法写入含中文的路径（静默失败，退出码仍为 0）。
    # 因此原始截图先落到 /tmp 的纯 ASCII 路径，再用 PIL 处理并保存到 --out。
    import tempfile
    tmp_raw = os.path.join(tempfile.gettempdir(), "weread_raw_capture.png")

    crop_boxes, files, hashes, warnings = [], [], [], []
    prev_hash = None
    for left, right in pages:
        out = os.path.join(args.out, fname(left, right))
        if args.resume and os.path.exists(out) and os.path.getsize(out) > 0:
            files.append(os.path.basename(out))
            print("skip %s（--resume）" % out)
        else:
            subprocess.run(["screencapture", "-l", str(window_id), "-x", tmp_raw], check=True)
            if not os.path.exists(tmp_raw) or os.path.getsize(tmp_raw) == 0:
                raise SystemExit("screencapture 未生成有效截图：%s" % tmp_raw)

            box = None
            if args.crop == "auto":
                box = detect_content_box(tmp_raw)
            elif args.crop != "none":
                try:
                    x, y, w, h = (int(v) for v in args.crop.split(","))
                    box = (x, y, w, h)
                except ValueError:
                    ap.error("--crop 格式应为 x,y,w,h，如 41,41,1868,2622")

            im = Image.open(tmp_raw)
            if box:
                im = im.crop((box[0], box[1], box[0] + box[2], box[1] + box[3]))
                crop_boxes.append(list(box))
            im.save(out)
            os.remove(tmp_raw)
            files.append(os.path.basename(out))
            h = _ahash(out)
            hashes.append({"file": os.path.basename(out), "ahash": h})
            if prev_hash and h == prev_hash:
                warnings.append("%s 与上一屏画面完全相同：翻页可能没生效（窗口未前置/按键被丢弃）"
                                % os.path.basename(out))
            prev_hash = h
            print("captured %s" % out)
        if (left, right) != pages[-1]:
            key(Quartz, KEY_RIGHT)
            time.sleep(args.delay)

    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "app": args.app_name,
        "window_id": window_id,
        "mode": args.mode,
        "start": args.start,
        "screens": screens,
        "rewind": args.rewind,
        "resume": bool(args.resume),
        "crop": args.crop,
        "crop_boxes": crop_boxes,
        "files": files,
        "hashes": hashes,
        "warnings": warnings,
        "note": "文件名为预期页码，须用 weread_pipeline.py page-numbers 复核",
    }
    with open(os.path.join(args.out, "capture.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("manifest: %s" % os.path.join(args.out, "capture.json"))


if __name__ == "__main__":
    main()
