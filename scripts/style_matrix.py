#!/usr/bin/env python3
"""离线验收真实 APKG 字段、模板、CSS 与 HTML 预览。只在临时副本应用人工补丁。"""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

import build_apkg
import build_preview
import card_render

ROOT = Path(__file__).resolve().parents[1]
WIDTHS = (320, 375, 390, 430, 768)
THEMES = ("paper", "classic", "cornell", "code", "dark")
SOURCE = "学习笔记 · 检索练习 / " + "间隔安排与反馈时机 / " * 12 + "附录末页"


def fixture():
    table = "<table><tr>" + "".join("<td>第%d组结果</td>" % i for i in range(1, 9)) + "</tr></table>"
    rows = [
        dict(type="qa", front="合上笔记后，怎样练习主动回忆？",
             back="三个动作：①先写出能记住的要点；②打开笔记，逐条对照遗漏与错误；③隔一段时间重新测试。重点是先回忆再核对。",
             summary="先独立检索，再用原文纠错。"),
        dict(type="cloze", text="合上书后尝试复述，称为{{c1::主动回忆::学习方法}}。",
             front="【主动回忆】", extra="尝试从记忆中提取内容。", image="demo.svg", image_caption="回忆与反馈"),
        dict(type="judge", front="判断：重复阅读等同于检索练习。", back="答案：错误<br>应先尝试独立提取，再核对原文。"),
        dict(type="mcq", front="哪一组先做回忆练习？\nA. 甲组\nB. 乙组\nC. 丙组\nD. 丁组",
             back="答案：A<br>甲组先复述。其他三组均先看材料。" + table),
        dict(type="code", front="读取缓存时，未命中会返回什么？", code_lang="Python", code_ref="cache.py:18-19",
             code='def read(cache, key):\n    return cache.get(key, "fallback")  # ' + "cache_key_" * 11,
             code_notes=[{"line": 19, "text": "键不存在时使用默认值。"}], code_result="fallback",
             back="缓存时间可以设为 0.5 秒或 1.5 秒。<br>v1.10.1 · 192.168.0.1"),
        dict(type="img", front="图中的折返点代表哪个动作？", image="demo.svg", image_caption="先尝试，再对照",
             back="箭头指回笔记，表示核对原文。")]
    return {"deck": "阅读练习", "generated_at": "2026-12-18 10:30",
            "cards": [dict(row, category="学习方法", source=SOURCE, layer="read") for row in rows]}


def extract(package, tmp):
    with zipfile.ZipFile(package) as z:
        db = z.extract("collection.anki2", tmp)
    con = sqlite3.connect(db)
    try:
        models = json.loads(con.execute("select models from col").fetchone()[0])
        rows = con.execute("select guid,mid,flds from notes order by id").fetchall()
    finally:
        con.close()
    pairs, ids = [], []
    css = None
    for guid, mid, fields in rows:
        model = models[str(mid)]
        tpl = model["tmpls"][0]
        if model["type"] and "{{cloze:Text}}" not in tpl["afmt"]:
            raise AssertionError("填空背面未显式揭晓")
        pair = card_render.faces(fields.split("\x1f"), (tpl["qfmt"], tpl["afmt"]),
                                 [f["name"] for f in model["flds"]], model["type"] == 1)
        if css is not None and css != model["css"]:
            raise AssertionError("两种模型样式不一致")
        css = model["css"]
        ids.append(guid)
        pairs.append(pair)
    return css, ids, pairs


DIAG = r"""async ([night, source]) => {
  const root = document.body;
  root.classList.toggle('nightMode',night);
  root.querySelectorAll('.card').forEach(card=>card.classList.toggle('nightMode',night));
  await document.fonts.ready;
  await Promise.all(Array.from(document.images, i=>i.decode()));
  const errors=[], width=innerWidth;
  let minContrast=100, codeSize=null;
  const rgb = c=>c.match(/[\d.]+/g).map(Number);
  function lum(col) {
    const a=col.slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
    return a[0]*.2126+a[1]*.7152+a[2]*.0722;
  }
  function contrast(el) {
    const style=getComputedStyle(el), size=parseFloat(style.fontSize);
    let bg=[255,255,255],alpha=1,found=false;
    for(let n=el;n;n=n.parentElement){
      const s=getComputedStyle(n),b=rgb(s.backgroundColor);
      if(!found&&b[3]!==0){bg=b;found=true}
      alpha*=Number(s.opacity);
    }
    const ink=rgb(style.color);alpha*=ink[3]??1;
    const fg=ink.slice(0,3).map((v,i)=>v*alpha+bg[i]*(1-alpha));
    const a=lum(fg),b=lum(bg),ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    const large=size>=24||(size>=18.6667&&Number(style.fontWeight)>=700);
    if(!large)minContrast=Math.min(minContrast,ratio);
    if(ratio<(large?3:4.5))errors.push('对比度 '+el.className+' '+ratio.toFixed(2));
  }
  for(const el of root.querySelectorAll('.card,.card *')){
    if(!el.getClientRects().length)continue;
    if([...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))contrast(el);
    if(el.matches('.card') && el.scrollWidth>el.clientWidth+1)errors.push('卡面溢出');
    // v1.20.0 起 paper 含 AnkiHub 微调层：辅助信息（.src/.date）10px，其余小字（.hint/.typetag）仍 ≥12px。
    if(el.matches('.src,.date,.hint,.typetag')&&parseFloat(getComputedStyle(el).fontSize)<10)errors.push('小字 '+el.className);
    if(el.matches('.codenote')&&parseFloat(getComputedStyle(el).fontSize)<14)errors.push('注释小字');
  }
  if(document.documentElement.scrollWidth>width)errors.push('页面溢出');
  for(const code of root.querySelectorAll('pre.code')) {
    const line=code.querySelector('.lc'),num=code.querySelector('.ln');
    codeSize=parseFloat(getComputedStyle(line).fontSize);
    // v1.19.0 起 paper 全端统一代码字号 13px（PC 宽屏与手机一致，保留块内横滑），不再按宽度升到 14px。
    if(codeSize<13)errors.push('代码小字 '+codeSize);
    const left=num.getBoundingClientRect().left;
    code.scrollLeft=10000;
    if(code.scrollLeft<10||!['auto','scroll'].includes(getComputedStyle(code).overflowX)||
       getComputedStyle(line).whiteSpace!=='pre'||Math.abs(num.getBoundingClientRect().left-left)>2||
       code.querySelector('.cl:last-child .lc').getBoundingClientRect().right>code.getBoundingClientRect().right+1) errors.push('代码裁切或行号滑动 '+JSON.stringify([code.scrollLeft, left, num.getBoundingClientRect().left, code.querySelector('.cl:last-child .lc').getBoundingClientRect().right,code.getBoundingClientRect().right]));
    code.scrollLeft=0;
  }
  for(const table of root.querySelectorAll('table')){
    table.scrollLeft=10000;
    if(table.scrollLeft===0||table.querySelector('td').offsetWidth<92)errors.push('宽表未横滑');
    table.scrollLeft=0;
  }
  for(const item of root.querySelectorAll('details.source')){
    const text=item.querySelector('.src');
    if(text.offsetHeight>parseFloat(getComputedStyle(text).lineHeight)*2+2)errors.push('来源默认过长');
    item.open=true;
    if(!text.innerText.endsWith('附录末页')||text.scrollHeight>text.offsetHeight+2||!text.innerText.includes(source))errors.push('来源未展开');
    item.open=false;
  }
  const faces=[...root.querySelectorAll('.card')];
  const sources=[...root.querySelectorAll('.meta .src')];
  if(sources.length!==6||sources.some(el=>!el.innerText.includes(source)))errors.push('来源缺失');
  if(faces[2].innerText.includes('主动回忆')||faces[2].querySelector('img')||!faces[2].innerText.includes('[学习方法]')||
     !faces[3].querySelector('.cloze')||faces[3].querySelector('.cloze').innerText!=='主动回忆'||!faces[3].querySelector('img'))errors.push('填空显隐');
  if(!faces[1].querySelector('.summary')||faces[1].querySelectorAll('.enum-item').length!==3)errors.push('编号或总结缺失');
  if(!['0.5','1.5','v1.10.1','192.168.0.1'].every(x=>faces[9].innerText.includes(x)))errors.push('数字拆分');
  if(faces[0].querySelector('.cue')){
    const cols=getComputedStyle(faces[0].querySelector('.cue')).gridTemplateColumns.split(' ').length;
    if(cols!==(width>600?2:1))errors.push('康奈尔分栏');
  }
  const question=root.querySelector('.q'),answer=root.querySelector('.a');
  return {errors,codeSize,minContrast:Number(minContrast.toFixed(3)),
    questionFont:question?getComputedStyle(question).fontFamily:null,
    questionSize:question?parseFloat(getComputedStyle(question).fontSize):null,
    answerSize:answer?parseFloat(getComputedStyle(answer).fontSize):null};
}"""


def run(out, channel, themes=THEMES):
    from playwright.sync_api import sync_playwright
    results, baseline = [], None
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        base = Path(tmp)
        browser = pw.chromium.launch(channel=channel, headless=True)
        page = browser.new_page()
        page.route("http://**/*", lambda r: r.abort())
        page.route("https://**/*", lambda r: r.abort())
        (base / "demo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 100">'
            '<rect width="360" height="100" fill="#eff5fe"/><path d="M40 25H275Q340 25 320 65Q310 80 280 80H90L110 66M90 80L110 94" fill="none" stroke="#215688" stroke-width="4"/></svg>')
        for theme in themes:
            cfg = dict(fixture(), style=theme)
            cards = base / "cards.json"
            cards.write_text(json.dumps(cfg), encoding="utf-8")
            package = base / "deck.apkg"
            build_apkg.build(str(cards), str(package))
            css, ids, pairs = extract(package, tmp)
            if len(pairs) != 6 or len(set(ids)) != 6 or (baseline and ids != baseline):
                raise AssertionError("切换主题后 GUID 或数量改变")
            baseline = ids
            with redirect_stdout(io.StringIO()):
                build_preview.main(["--cards", str(cards), "--out", str(base / "preview")])
            if out:
                (out / (theme + '.css')).write_text(css, encoding='utf-8')
                shutil.copy2(base / "preview.html", out / (theme + ".html"))
                for asset in base.glob("*-demo.svg"):
                    shutil.copy2(asset, out / asset.name)
            page.goto((base / "preview.html").as_uri())
            rows = page.evaluate("DATA.map(({q,a})=>[q,a])")
            if rows != list(map(list, pairs)) or css not in page.locator('style').text_content():
                raise AssertionError("预览与包内两面或 CSS 不一致")
            if '主动回忆' in page.locator('.card').nth(1).inner_text():
                raise AssertionError("预览提前揭晓")
            page.locator('.toggle').nth(1).click()
            if page.locator('.card').nth(1).locator('.cloze').inner_text() != '主动回忆':
                raise AssertionError("预览翻面失败")
            # 比较所有六种题型实际翻面后的 DOM，避免仅比较序列化数据。
            page.evaluate("document.querySelectorAll('.toggle[aria-expanded=false]').forEach(b=>b.click())")
            for side in (1, 0):
                if not page.evaluate("""side => [...document.querySelectorAll('article .card')].every((face,i)=>{
                    const expected=document.createElement('div');expected.innerHTML=DATA[i][side?'a':'q'];
                    return face.innerText.trim()===expected.textContent.trim() ||
                      face.textContent===expected.textContent && face.querySelectorAll('img').length===expected.querySelectorAll('img').length;
                })""", side):
                    raise AssertionError("HTML 交互翻面与包不一致")
                if side:
                    page.evaluate("document.querySelectorAll('.toggle').forEach(b=>b.click())")
            doc = '<!doctype html><meta charset="utf-8"><style>body{margin:0}' + css + '</style>'
            doc += ''.join('<section class="card">' + face + '</section>' for pair in pairs for face in pair)
            (base / "matrix.html").write_text(doc + card_render.ZOOM_SCRIPT, encoding="utf-8")
            page.goto((base / "matrix.html").as_uri())
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 880})
                for night in (False, True):
                    stats = page.evaluate(DIAG, [night, SOURCE])
                    results.append(dict(theme=theme, width=width, night=night, **stats))
                    if out and width == 390:
                        for i, kind in ((1, 'qa'), (8, 'code'), (2, 'blank'), (3, 'revealed')):
                            suffix = '-night' if night else ''
                            page.locator('.card').nth(i).screenshot(path=str(out / (theme+'-'+kind+suffix+'.png')))
            pic = page.locator('.card').nth(10).locator('img')
            pic.click()
            if not pic.evaluate("i=>i.classList.contains('zoomed')"):
                raise AssertionError("无法放大图片")
            page.keyboard.press('Escape')
        browser.close()
    failures = [x for x in results if x['errors']]
    summary = {"ok": not failures, "channel": channel, "themes": list(themes),
               "combinations": len(themes)*6*len(WIDTHS),
               "faces_including_night": len(results)*12, "failed_groups": len(failures),
               "min_normal_contrast": min(row['minContrast'] for row in results), "samples": failures[:2]}
    if out:
        labels = dict(zip(THEMES, ("纸张笔记", "清爽学术", "康奈尔", "代码精讲", "夜间聚焦")))
        links = "".join('<a href="%s.html" target="sample">%s</a>' % (theme, labels[theme])
                        for theme in themes)
        (out / 'index.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>五主题复习预览</title>'
            '<style>body{margin:0;background:#e7ecf2;font:15px system-ui;color:#1a3651}nav{display:flex;'
            'gap:16px;overflow:auto;padding:16px;white-space:nowrap}a{color:#174b7b;text-underline-offset:4px}'
            'iframe{width:100%;height:calc(100vh - 58px);border:none}</style><nav><b>复习预览</b>' + links +
            '</nav><iframe title="交互卡面" name="sample" src="%s.html"></iframe></html>' % themes[0], encoding='utf-8')
        (out / 'matrix.json').write_text(json.dumps(dict(summary, results=results), ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    patches = parser.add_mutually_exclusive_group()
    patches.add_argument('--patch', action='store_true', help='在临时副本应用 references/anki-themes.patch')
    patches.add_argument('--patch-file', type=Path, help='只在临时副本应用指定补丁，不改原仓库')
    parser.add_argument('--themes', nargs='+', choices=THEMES, default=list(THEMES))
    parser.add_argument('--out', type=Path, help='可选，保存样图与验收数据')
    parser.add_argument('--channel', default='chrome', choices=('chrome', 'msedge'))
    args = parser.parse_args()
    if args.out:
        args.out = args.out.resolve()
        args.out.mkdir(exist_ok=True, parents=True)
    patch = args.patch_file or (ROOT / 'references/anki-themes.patch' if args.patch else None)
    if patch is None:
        return run(args.out, args.channel, args.themes)
    return run_patch(patch.resolve(), args.out, args.channel, args.themes)


def run_patch(patch, out, channel, themes):
    """只在可丢弃的工程副本中应用补丁，再运行样式回归与浏览器矩阵。"""
    with tempfile.TemporaryDirectory(prefix='anki-style-') as tmp:
        root = Path(tmp)
        for folder in ('scripts', 'styles', 'tests'):
            shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns('__pycache__', '*.apkg'))
        shutil.copy2(ROOT / 'config.json', root)
        subprocess.run(['patch', '-p1', '-s', '-i', str(patch)], cwd=root, check=True)
        subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests/code',
                        '-p', 'test_*code*.py'], cwd=root, check=True)
        command = [sys.executable, str(root / 'scripts/style_matrix.py'), '--channel', channel,
                   '--themes', *themes]
        if out:
            command += ['--out', str(out)]
        return subprocess.run(command).returncode


if __name__ == '__main__':
    sys.exit(main())
