"""APKG、交互预览和移动端验收共用的字段与模板。"""
import html
import json
import os
import re
from pathlib import Path
from datetime import datetime

import card_format
import card_quality as quality
import media_util

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLES_DIR = os.path.join(SKILL_DIR, "styles")

DEFAULT_CSS = """
.card{font-family:"PingFang SC","Microsoft YaHei",sans-serif;font-size:19px;line-height:1.75;color:#1b2a41;text-align:left;background:#fff;padding:16px 20px;}
hr#answer{border:none;border-top:1px solid #dfe6ef;margin:14px 0;}
b{color:#1f4e8c;}
img{max-width:100%;height:auto;display:block;margin:8px 0;}
.meta{display:flex;flex-wrap:wrap;gap:6px 12px;margin-top:16px;padding-top:8px;border-top:1px dashed #cfd8e3;font-size:12px;color:#6b7787;}
"""

SOURCE_SUFFIX = ("<br><span style='color:#8a97a8;font-size:13px'>出处：{source}</span>")

TYPE_CHIP = {"qa": "问答题", "cloze": "填空题", "judge": "判断题",
             "mcq": "单选题", "code": "代码题", "img": "看图题"}
VALID_TYPES = {"qa", "cloze", "judge", "mcq", "code", "img", "basic", "vocab"}

ZOOM_SCRIPT = """<script>
(function(){
  if (window.__ankiImgZoom) { window.__ankiImgZoom(); return; }
  window.__ankiImgZoom = bind;
  function getMask(){
    var m = document.getElementById('imgzoom-mask');
    if (!m) {
      m = document.createElement('div');
      m.id = 'imgzoom-mask';
      document.body.appendChild(m);
      m.addEventListener('click', function(){ closeZoom(); });
    }
    return m;
  }
  function closeZoom(){
    var z = document.querySelector('.card img.zoomed');
    if (z) { z.classList.remove('zoomed'); z.style.maxWidth = ''; z.style.maxHeight = ''; }
    var m = document.getElementById('imgzoom-mask');
    if (m) { m.classList.remove('on'); }
    document.removeEventListener('keydown', onKey);
  }
  function onKey(e){ if (e.key === 'Escape') { closeZoom(); } }
  function openZoom(img){
    getMask().classList.add('on');
    img.style.maxWidth = Math.round(window.innerWidth * 0.96) + 'px';
    img.style.maxHeight = Math.round(window.innerHeight * 0.92) + 'px';
    img.classList.add('zoomed');
    document.addEventListener('keydown', onKey);
  }
  function bind(container){
    var scope = container && container.querySelectorAll ? container : document;
    var imgs = scope.querySelectorAll('.card img');
    for (var i = 0; i < imgs.length; i++) {
      (function(img){
        if (img.getAttribute('data-zoom')) { return; }
        img.setAttribute('data-zoom', '1');
        img.classList.add('zoomable');
        img.addEventListener('click', function(ev){
          ev.stopPropagation();
          if (img.classList.contains('zoomed')) { closeZoom(); } else { openZoom(img); }
        });
      })(imgs[i]);
    }
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bind);
  } else { bind(); }
})();
</script>
"""


def load_style(key):
    """读 styles/<key>/。返回 (css, qfmt, afmt, meta)。模板里的 __Q__/__A__ 由调用方替换。"""
    if key not in card_format.skill_config().get("styles", ["classic", "paper", "cornell", "dark", "code"]):
        raise ValueError("未知主题 %s" % key)
    d = os.path.join(STYLES_DIR, key)
    if not os.path.isdir(d):
        raise ValueError("主题目录缺失 " + d)
    css = DEFAULT_CSS
    css_path = os.path.join(d, "style.css")
    if os.path.exists(css_path):
        css = Path(css_path).read_text(encoding="utf-8")
    qfmt = afmt = None
    for name, attr in (("qfmt.html", "q"), ("afmt.html", "a")):
        p = os.path.join(d, name)
        if os.path.exists(p):
            val = Path(p).read_text(encoding="utf-8").strip()
            if attr == "q":
                qfmt = val
            else:
                afmt = val
    meta = {"key": os.path.basename(d)}
    sj = os.path.join(d, "style.json")
    if os.path.exists(sj):
        try:
            meta.update(json.load(open(sj, encoding="utf-8")))
        except ValueError:
            pass
    # 拼共享排版规范 + 代码呈现叠加层（_align.css → _code.css，后者权威覆盖代码样式）
    return card_format.with_code_css(card_format.with_align_css(css), key), qfmt, afmt, meta


LAYER_LABEL = {"source": "原文", "read": "转述", "mine": "我的判断"}


def meta_html(card, stamp_at, with_source=True):
    """统一信息条：分类 / 生成时间 / 来源（+ 解读分层）。前三段都在，样式只换配色。

    layer 只在卡上有值时输出。来源直接输出一行文本：不再包空的 <details>——
    空 details 的折叠箭头点开没有内容，且 .source 类与旧版页脚样式冲突会被画出独立分隔线。
    """
    parts = []
    cat = (card.get("category") or "").strip()
    if cat:
        parts.append('<span class="cat">分类：%s</span>' % html.escape(cat))
    if stamp_at:
        parts.append('<span class="date">生成：%s</span>' % html.escape(stamp_at))
    src = (card.get("source") or "").strip()
    if with_source and src:
        parts.append('<span class="src">来源：%s</span>' % html.escape(src))
    layer = (card.get("layer") or "").strip()
    if layer in LAYER_LABEL:
        parts.append('<span class="layer">%s</span>' % LAYER_LABEL[layer])
    if not parts:
        return ""
    return '<div class="meta">' + "".join(parts) + "</div>"


def templates(cfg, style):
    css, qfmt, afmt, meta = load_style(style)
    fields = cfg.get("model", {}).get("fields", ["正面", "背面"])
    question = qfmt or "__Q__"
    answer = afmt or '{{FrontSide}}<div class="divider"><span>答案</span></div>__A__'
    qa = (question.replace("__Q__", "{{%s}}" % fields[0]),
          answer.replace("__A__", "{{%s}}" % fields[1]))
    cloze_q = question.replace("__Q__", "{{cloze:Text}}")
    cloze = (cloze_q, answer.replace("{{FrontSide}}", cloze_q).replace("__A__", "{{Extra}}"))
    return css, qa, cloze, meta


def prepare(cfg, base_dir, with_source=True, with_media=True, stamp_time=True):
    cards = cfg["cards"]
    stamp_at = (cfg.get("generated_at") or datetime.now().strftime("%Y-%m-%d %H:%M")) if stamp_time else ""
    # ---- 逐卡预处理：题型标签、看图注图、信息条 ----
    prepared = []
    for c in cards:
        defect = quality.shape(c)
        if defect:
            raise ValueError(defect)
        raw_typ = c.get("type") or "qa"
        if raw_typ not in VALID_TYPES:
            raise SystemExit("未知题型：%s（允许 %s）" % (raw_typ, sorted(VALID_TYPES)))
        # 历史数据兼容：basic/vocab 归一成 qa；编号答案拆成一行一条
        typ, c2 = card_format.normalize_card(c)
        c2["_explicit_guid"] = c.get("guid")  # 旧包沿用原 guid，重导是更新不是新增
        # 字段里手写的 <pre class="code">…</pre>（示例代码卡）统一做离线语法高亮（幂等）
        for key in ("front", "back", "text", "extra"):
            if isinstance(c2.get(key), str) and "<pre" in c2.get(key).lower():
                c2[key] = card_format.highlight_pre_blocks(c2[key])[0]
        slot = str(c2.get("image_slot") or "front").strip().lower()
        if slot not in ("front", "back"):
            raise ValueError("image_slot 只能是 front / back：%s" % slot)
        c2["_image_slot"] = "back" if (typ == "cloze" or slot == "back") else "front"
        chip = TYPE_CHIP.get(typ)
        stamp = (c.get("generated_at") or stamp_at) if stamp_at else ""
        summary = ('<aside class="summary"><strong>总结</strong><div>%s</div></aside>'
                   % c2["summary"] if c2.get("summary") else "")
        footer = summary + meta_html(c2, stamp, with_source)
        c2["_footer"] = footer
        if typ == "cloze":
            text = c2.get("text", "")
            if not quality.valid_cloze(text):
                raise SystemExit("填空卡缺少 {{c1::}} 挖空：%s" % text[:40])
            if c2.get("image"):
                c2["_image"] = c2["image"]   # 填空卡也支持配图（渲染到 Extra 答案面）
            c2["text"] = '<div class="typetag type-cloze">%s</div><div class="q">%s</div>' % (chip, text)
            c2["extra"] = '<div class="a">%s</div>' % card_format.normalize_answer(c2.get("extra", ""))
            guid = text
        else:
            front = card_format.normalize_front(c2.get("front", ""))
            back_src = c2.get("back", "")
            # 代码示例卡：真实源码片段进正面、逐行注释进背面（渲染函数与预览共用）
            if not quality.visible(front) or not (quality.visible(back_src) or "<img" in back_src):
                raise ValueError("问答卡正面或背面为空")
            if typ == "mcq":
                front = re.sub(r"\r?\n(?=\s*[A-DＡ-Ｄ][.、．:：)])", "<br>", front)
            if typ in ("judge", "mcq"):
                back_src = re.sub(r"(答案\s*[:：]?\s*(?:正确|错误|对|错|[A-DＡ-Ｄ]))",
                                  r'<strong class="verdict">\1</strong>', back_src, count=1)
            if typ == "code" and c2.get("code_result") is not None:
                back_src = card_format.render_code_result(c2["code_result"]) + back_src
            front, back_src = card_format.with_code_block(c2, front, back_src)
            if c2.get("image"):
                if typ == "img":
                    front = front + "<br>"
                c2["_image"] = c2["image"]
            c2["front"] = '<div class="typetag type-%s">%s</div><div class="q">%s</div>' % (typ, chip, front)
            c2["back"] = '<div class="a">%s</div>' % card_format.normalize_answer(back_src)
            # guid 必须用「原始 front」：旧包就是这么算的，改成包装后的 HTML
            # 会让整章重导变成 59 张重复卡
            guid = c.get("front") or c2.get("front", "")
        c2["_guid"] = guid
        # 台账冻结的本地媒体仅在渲染副本中改写，原始题干继续作为 GUID 基准。
        assets = c.get("media_snapshot") or {}
        if assets:
            for key in (("text", "extra") if typ == "cloze" else ("front", "back")):
                c2[key] = media_util.rewrite(c2[key], assets)
            if c2.get("_image"):
                c2["_image"] = assets.get(c2["_image"], c2["_image"])
        prepared.append(c2)

    # ---- 媒体：先扫引用、再改写字段，保证进包的字段只含包内文件名 ----
    mapping, sources, missing = {}, {}, []
    if with_media:
        extra = list(cfg.get("media") or [])
        refs = []
        for c in prepared:
            if (c.get("type") or "qa") == "cloze":
                refs += media_util.scan_refs(c.get("text", "")) + media_util.scan_refs(c.get("extra", ""))
            else:
                refs += media_util.scan_refs(c.get("front", "")) + media_util.scan_refs(c.get("back", ""))
            if c.get("_image"):
                extra.append(c["_image"])
        mapping, sources, missing = media_util.build_media_map(refs, base_dir, extra)
    if not with_media or missing:
        # 显式纯文本/允许缺图时也不能发布带悬空本地引用的包。
        for c in prepared:
            for key in (("text", "extra") if c["type"] == "cloze" else ("front", "back")):
                def keep(m):
                    return m[0] if with_media and not set(media_util.scan_refs(m[0])).intersection(missing) else ""
                for pattern in (media_util.IMG_TAG, media_util.MD_IMG, media_util.SOUND):
                    c[key] = pattern.sub(keep, c[key])

    def figure_html(c, name):
        cap = html.escape(c.get("image_caption") or "")
        cls = "figure code-shot" if c.get("image_origin") == "code_shot" else "figure"
        if c.get("image_origin") == "code_shot" and str(c.get("image_fit") or "").lower() == "scroll":
            cls += " wide"
        default_hint = "代码截图 · 点图放大" if cls != "figure" else "点图放大 · 再点还原"
        return ('<div class="%s"><img src="%s"%s><span class="hint">%s</span></div>'
                % (cls, name, ' alt="%s"' % cap if cap else "", cap or default_hint))

    for c in prepared:
        footer = c.get("_footer") or ""
        if (c.get("type") or "qa") == "cloze":
            c["text"] = media_util.rewrite(c["text"], mapping)
            c["extra"] = media_util.rewrite(c["extra"], mapping)
            if c.get("_image") and mapping.get(c["_image"]):
                # 填空卡的图放答案面（Extra），不干扰挖空题干
                c["extra"] += figure_html(c, mapping[c["_image"]])
            c["extra"] += footer
        else:
            c["front"] = media_util.rewrite(c["front"], mapping)
            c["back"] = media_util.rewrite(c["back"], mapping)
            if c.get("_image") and mapping.get(c["_image"]):
                fig = figure_html(c, mapping[c["_image"]])
                if c.get("_image_slot") == "back":
                    c["back"] += fig
                else:
                    c["front"] += fig
            c["back"] += footer

    return prepared, sources, missing, stamp_at


def field_pair(card):
    return ((card["text"], card["extra"]) if card["type"] == "cloze" else
            (card["front"], card["back"]))


def faces(pair, templates, fields, cloze=False):
    """只展开本技能使用的字段指令。填空答案始终从 Text 展开。"""
    first, second = pair
    qfmt, afmt = (s.replace(ZOOM_SCRIPT, "") for s in templates)
    def fill(template, answer):
        if cloze:
            def blank(m):
                value, _, hint = m[1].partition("::")
                return '<span class="cloze">%s</span>' % (value if answer else '[' + (hint or '…') + ']')
            return template.replace("{{cloze:Text}}", quality.CLOZE.sub(blank, first)).replace("{{Extra}}", second)
        return template.replace("{{%s}}" % fields[0], first).replace("{{%s}}" % fields[1], second)
    q = fill(qfmt, False)
    return q, fill(afmt.replace("{{FrontSide}}", q), True)


def render(cfg, prepared, style):
    css, qa, cloze, _ = templates(cfg, style)
    fields = cfg.get("model", {}).get("fields", ["正面", "背面"])
    return css, [faces(field_pair(c), cloze if c["type"] == "cloze" else qa, fields, c["type"] == "cloze")
                 for c in prepared]
