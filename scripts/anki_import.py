#!/usr/bin/env python3
"""把 .apkg 直接导入本机 Anki（AnkiConnect，127.0.0.1:8765）。

用法：
  python3 anki_import.py --ping                          # 检查 Anki 是否在跑、插件是否就绪
  python3 anki_import.py --install-addon [--launch]      # 安装 AnkiConnect（需用户同意后再跑）
  python3 anki_import.py --import deck.apkg [--deck "主题::子牌组"] [--expect 10]

退出码：0 成功 / 2 连接不上（Anki 未启动或插件未装）/ 3 导入失败 / 4 校验不符。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

URL = "http://127.0.0.1:8765"
ADDON_ID = "2055492159"
ADDON_SRC = "https://codeload.github.com/FooSoft/AnkiConnect/zip/refs/heads/master"


def addon_dir():
    return os.path.expanduser("~/Library/Application Support/Anki2/addons21/%s" % ADDON_ID)


def addon_installed():
    return os.path.isfile(os.path.join(addon_dir(), "__init__.py"))


def call(action, timeout=30, **params):
    body = json.dumps({"action": action, "version": 6, "params": params}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    if data.get("error"):
        raise RuntimeError("%s: %s" % (action, data["error"]))
    return data.get("result")


def ping():
    try:
        ver = call("version", timeout=3)
        return {"ok": True, "api_version": ver, "addon_installed": addon_installed(),
                "addon_dir": addon_dir()}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e), "addon_installed": addon_installed(),
                "addon_dir": addon_dir(),
                "hint": ("Anki 没开：先 open -a Anki 再重试" if addon_installed()
                         else "插件未装：征得用户同意后跑 --install-addon")}


def install_addon():
    work = tempfile.mkdtemp(prefix="ankiconnect-")
    zpath = os.path.join(work, "ac.zip")
    urllib.request.urlretrieve(ADDON_SRC, zpath)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(work)
    src = os.path.join(work, "anki-connect-master", "plugin")
    if not os.path.isdir(src):
        raise SystemExit("下载包里没有 plugin/ 目录，检查上游结构")
    dst = addon_dir()
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    shutil.rmtree(work, ignore_errors=True)
    return {"installed": True, "dir": dst, "next": "重启 Anki（可加 --launch 自动重启）"}


def launch_and_wait(timeout=60):
    subprocess.run(["osascript", "-e", 'quit app "Anki"'], check=False, capture_output=True)
    time.sleep(3)
    subprocess.run(["open", "-a", "Anki"], check=False)
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(2)
        try:
            if call("version", timeout=2) >= 6:
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def deck_stats(deck):
    stats = call("getDeckStats", decks=[deck]) or {}
    for v in stats.values():
        return v
    return {}


def verify(deck, expect=None):
    out = {"deck": deck}
    if not deck:
        out["decks_total"] = len(call("deckNames") or [])
        return out
    st = deck_stats(deck)
    out["deck_total"] = st.get("total_in_deck")
    out["new"] = st.get("new_count")
    out["name"] = st.get("name")
    if out["deck_total"] is None:
        leaf = deck.split("::")[-1]
        cards = call("findCards", query='deck:"%s"' % leaf) or []
        out["deck_total"] = len(cards)
    if expect is not None and out.get("deck_total") != expect:
        out["mismatch"] = "期望 %s 张，实际 %s 张" % (expect, out.get("deck_total"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ping", action="store_true")
    ap.add_argument("--install-addon", action="store_true")
    ap.add_argument("--launch", action="store_true", help="安装后自动重启 Anki 并等端口")
    ap.add_argument("--import", dest="apkg")
    ap.add_argument("--deck", default=None)
    ap.add_argument("--expect", type=int, default=None)
    args = ap.parse_args()

    if args.ping:
        r = ping()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(0 if r["ok"] else 2)

    if args.install_addon:
        r = install_addon()
        if args.launch:
            r["ready"] = launch_and_wait()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(0 if (not args.launch or r.get("ready")) else 2)

    if args.apkg:
        apkg = os.path.abspath(os.path.expanduser(args.apkg))
        if not os.path.isfile(apkg):
            raise SystemExit("apkg 不存在：%s" % apkg)
        p = ping()
        if not p["ok"]:
            print(json.dumps(p, ensure_ascii=False, indent=2))
            sys.exit(2)
        try:
            ok = call("importPackage", timeout=120, path=apkg)
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2))
            sys.exit(3)
        out = {"ok": bool(ok), "apkg": apkg}
        if args.deck:
            out["verify"] = verify(args.deck, args.expect)
            if out["verify"].get("mismatch"):
                print(json.dumps(out, ensure_ascii=False, indent=2))
                sys.exit(4)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        sys.exit(0 if out["ok"] else 3)

    ap.print_help()


if __name__ == "__main__":
    main()
