#!/usr/bin/env python3
"""UI 效果截图：把文档里的示例代码（form-create / Vue / 组件库 demo）在本地渲染成
真实 UI，用宿主浏览器截图落盘，供卡片「逐卡主题配图」使用。

为什么需要它：
- 技术文档站（form-create、ant-design-vue 等）的示例多数只有代码块没有效果图，
  或效果图是别的 UI 框架的（如 form-create 文档挂 element-ui 图例）；
- 卡片配一张「代码对应的真实 UI」截图，看图回忆规则的含义，比纯文字直观；
- 用宿主 CLI 的浏览器（paw browser-action）渲染截图：无需装 playwright/puppeteer，
  也不额外占技能体积；file:// 本地页可直接打开。

用法（二选一）：
  # 给 form-create rule JSON，自动生成 demo 页并截图
  python3 scripts/ui_snapshot.py --rule rule.json --out ./media --name demo-install

  # 给写好的 HTML demo，直接截图
  python3 scripts/ui_snapshot.py --html ./demo.html --out ./media --name demo-x

产出：
  OUT/<name>.png         截图（自动裁白边、宽 >1080 缩放、>900KB 重编码 JPEG）
  OUT/<name>.html        自动生成的 demo 页（--rule 模式；供复查与重截）

失败显式报错（退出码 2）：脚本没加载 / #app 没挂载 / 截图文件为空，
绝不产出一张空白图冒充 UI 效果——空白图进 apkg 比没图更误导。
"""

import argparse
import json
import os
import subprocess
import sys
import urllib.parse
from datetime import datetime

MAX_W = 1080          # 技能手机端优先：图宽 ≤1080px
MAX_KB = 900
WAIT_MS = 3500        # CDN 加载 + Vue 挂载的兜底等待

# antd UMD 依赖的 dayjs 插件全局（缺任何一个 UMD 工厂执行失败，全局名都注册不上）
DAYJS_PLUGINS = ["advancedFormat", "customParseFormat", "localeData",
                 "quarterOfYear", "weekOfYear", "weekYear", "weekday",
                 "isSameOrBefore", "isSameOrAfter"]

DEMO_TPL = """<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<title>__TITLE__</title>
<link href="https://unpkg.com/ant-design-vue@3/dist/antd.min.css" rel="stylesheet">
<script src="https://unpkg.com/vue@3"></script>
<script src="https://unpkg.com/dayjs"></script>
__PLUGINS__
<script src="https://unpkg.com/ant-design-vue@3/dist/antd.min.js"></script>
<script src="https://unpkg.com/@form-create/ant-design-vue@^3/dist/form-create.min.js"></script>
<style>
  body { padding: 24px 32px; background: #fff; font-size: 14px; }
  #app { max-width: 720px; margin: 0 auto; }
</style>
</head>
<body>
<div id="app"></div>
<script>
const rule = __RULE__;
const option = __OPTION__;
const app = Vue.createApp({
  data() { return { rule, option } },
  template: '<form-create :rule="rule" :option="option"></form-create>'
});
const _antd = window.antd || window.Antd || window.AntDesignVue;
if (typeof Vue === 'undefined') throw new Error('Vue CDN 加载失败');
if (typeof formCreate === 'undefined') throw new Error('form-create CDN 加载失败');
if (typeof _antd === 'undefined') throw new Error('ant-design-vue UMD 注册失败（检查 dayjs 插件）');
app.use(formCreate.default || formCreate);
app.use(_antd.default || _antd);
app.mount('#app');
</script>
</body>
</html>
"""


def cli():
    return os.environ.get("CATPAW_CLI_COMMAND", "paw")


def browser(actions):
    """批量执行 browser-action，返回每步 result 列表；任何一步失败抛 RuntimeError。"""
    cmd = [cli(), "browser-action", json.dumps(actions, ensure_ascii=False)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    out = (p.stdout or "") + (p.stderr or "")
    m = None
    try:
        m = json.loads(out)
    except Exception:
        pass
    results = (m or {}).get("results") or ([m] if m else [])
    for r in results:
        if r and r.get("success") is False:
            raise RuntimeError("browser-action %s 失败: %s"
                               % (r.get("action"), json.dumps(r.get("error") or r, ensure_ascii=False)[:300]))
    if p.returncode != 0 and not results:
        raise RuntimeError("browser-action 调用失败: %s" % out[:300])
    return results


def file_url(path):
    return "file://" + urllib.parse.quote(os.path.abspath(path))


def crop_and_shrink(path):
    """裁掉白边 + 缩放宽幅 + 控体积；返回 (说明, 最终宽高)。Pillow 缺失时原样返回。"""
    try:
        from PIL import Image, ImageChops
    except Exception:
        return "（Pillow 缺失，未裁剪）", (0, 0)
    im = Image.open(path)
    note = []
    bg = Image.new("RGB", im.size, (255, 255, 255))
    diff = ImageChops.difference(im.convert("RGB"), bg)
    bbox = diff.getbbox()
    if bbox:
        pad = 12
        box = (max(0, bbox[0] - pad), max(0, bbox[1] - pad),
               min(im.width, bbox[2] + pad), min(im.height, bbox[3] + pad))
        if box[2] - box[0] < im.width - 20 or box[3] - box[1] < im.height - 20:
            im = im.crop(box)
            note.append("裁白边")
    if im.width > MAX_W:
        im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
        note.append("缩到%dpx" % MAX_W)
    im.save(path, "PNG", optimize=True)
    if os.path.getsize(path) / 1024.0 > MAX_KB:
        jpg = os.path.splitext(path)[0] + ".jpg"
        im.convert("RGB").save(jpg, "JPEG", quality=82, optimize=True)
        os.remove(path)
        path = jpg
        note.append("转JPEG")
    return "｜".join(note) or "原样", (im.width, im.height)


def build_demo(rule, option, title, out_dir, name):
    tpl = DEMO_TPL.replace("__PLUGINS__", "\n".join(
        '<script src="https://unpkg.com/dayjs/plugin/%s.js"></script>' % p
        for p in DAYJS_PLUGINS))
    html = (tpl.replace("__RULE__", json.dumps(rule, ensure_ascii=False))
               .replace("__OPTION__", json.dumps(option or {}, ensure_ascii=False))
               .replace("__TITLE__", title))
    path = os.path.join(out_dir, name + ".html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rule", help="form-create rule JSON 文件（数组，可含 option 字段）")
    ap.add_argument("--html", help="已写好的 demo HTML")
    ap.add_argument("--out", required=True, help="截图输出目录（卡片 media 目录）")
    ap.add_argument("--name", required=True, help="截图文件名（不含扩展名）")
    ap.add_argument("--title", default="UI 示例", help="demo 页标题")
    ap.add_argument("--wait-ms", type=int, default=WAIT_MS)
    args = ap.parse_args()

    if bool(args.rule) == bool(args.html):
        print("错误：--rule 与 --html 必须二选一", file=sys.stderr)
        raise SystemExit(2)
    os.makedirs(args.out, exist_ok=True)
    # browser-action 按它自己的 cwd 解析相对路径，这里一律转绝对路径
    shot = os.path.abspath(os.path.join(args.out, args.name + ".png"))

    if args.rule:
        data = json.load(open(args.rule, encoding="utf-8"))
        if isinstance(data, dict) and "rule" in data:
            rule, option = data["rule"], data.get("option")
        else:
            rule, option = data, None
        demo_path = build_demo(rule, option, args.title, args.out, args.name)
    else:
        demo_path = args.html

    url = file_url(demo_path)
    browser([{"action": "navigate", "url": url},
             {"action": "wait", "ms": args.wait_ms}])

    # 挂载自检：#app 没渲染出内容就别截图——空白图进 apkg 比没图更误导
    res = browser([{"action": "evaluate",
                    "script": "document.getElementById('app').innerHTML.length"}])
    try:
        mounted = int((res[-1].get("data") or {}).get("result") or 0)
    except Exception:
        mounted = 0
    if mounted <= 0:
        print("渲染失败：%s 未挂载出内容（CDN/依赖问题），不产出空白截图" % url,
              file=sys.stderr)
        raise SystemExit(2)

    browser([{"action": "screenshot", "path": shot}])
    if not os.path.exists(shot) or os.path.getsize(shot) < 3000:
        print("截图失败：%s 不存在或过小" % shot, file=sys.stderr)
        raise SystemExit(2)
    note, (w, h) = crop_and_shrink(shot)
    final = shot if os.path.exists(shot) else os.path.splitext(shot)[0] + ".jpg"
    print("saved: %s" % final)
    print("size: %dx%d, %dKB" % (w, h, os.path.getsize(final) // 1024))
    print("treat: %s" % note)
    print("mounted_chars: %d" % mounted)


if __name__ == "__main__":
    main()
