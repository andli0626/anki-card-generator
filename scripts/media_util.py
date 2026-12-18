"""媒体引用处理：把卡片 HTML 里的本地图片/音频收集起来、改成 Anki 认的媒体文件名。

Anki 只认「collection.media 里的文件名」，不认本地路径；所以出包时必须：
1) 从字段里把 src / markdown / [sound:] 的引用抠出来；
2) 解析相对路径（相对 cards.json 所在目录）或绝对路径，确认文件存在；
3) 拷贝成带哈希前缀的唯一文件名，避免同名覆盖；
4) 把字段里的原始引用重写成该文件名；
5) 交给 genanki 的 Package(media_files=[...]) 打进 .apkg。
"""

import hashlib
import os
import re
import shutil
import urllib.parse

EXTERNAL = re.compile(r"(?i)^(?:https?:|data:|file:|//)")
IMG_TAG = re.compile(r"(?is)<img\b[^>]*>")
SRC_ATTR = re.compile(r"""(?is)src\s*=\s*("[^"]*"|'[^']*')""")
MD_IMG = re.compile(r"!\[([^\]]*)\]\(\s*([^)\s]+)\s*\)")
SOUND = re.compile(r"\[sound:([^\]]+)\]")
ABS_PATH = re.compile(r"""(?is)<img\b[^>]*src\s*=\s*("|')(?:/|~|(?:[A-Za-z]:\\)|\\)""")

MEDIA_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp",
    ".mp3", ".ogg", ".wav", ".m4a", ".flac", ".mp4", ".webm",
}


def scan_refs(text):
    """从一段字段 HTML 里取出所有媒体引用（原样字符串）。"""
    if not text:
        return []
    refs = []
    for tag in IMG_TAG.findall(text):
        m = SRC_ATTR.search(tag)
        if m:
            refs.append(m.group(1)[1:-1].strip())
    refs += [m.group(2).strip() for m in MD_IMG.finditer(text)]
    refs += [m.group(1).strip() for m in SOUND.finditer(text)]
    return [r for r in refs if r]


def _content_digest(path):
    """文件内容哈希（分块读，避免大视频占内存）。"""
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:8]


def media_name(abs_path):
    """稳定且唯一的媒体文件名：内容哈希前缀 + 去掉空格与非法字符的原名。

    用内容哈希而不是路径哈希，项目目录整体搬家后文件名不变，
    卡片 guid 与媒体指针都不会漂移；同内容不同目录共用一份，同名不同内容不会互相覆盖。
    """
    base = os.path.basename(abs_path)
    base = re.sub(r"[\s]+", "_", base)
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", base)
    name = base.strip("._") or "media"
    return "%s-%s" % (_content_digest(abs_path), name)


def build_media_map(refs, base_dir, extra_paths=()):
    """建立 原始引用 → 媒体文件名 的映射，并返回来源文件与缺失清单。

    返回 (mapping, sources, missing)
      mapping: {"素材/示例图.png": "ab12cd34-示例图.png", ...}
      sources: {"ab12cd34-示例图.png": "/abs/path/素材/示例图.png"}
      missing: ["xxx.png", ...]  # 本地找不到、外链、或非媒体扩展名
    """
    mapping, sources, missing = {}, {}, []

    def add(raw, allow_external_skip=True):
        if not raw or raw in mapping or raw in missing:
            return
        p = raw.strip().strip("<>")
        if EXTERNAL.match(p):
            if allow_external_skip:
                return  # 外链交给 Anki 自己联网取，不打包
            missing.append(raw)
            return
        p = urllib.parse.unquote(p)
        # 引用可能是相对 cards.json 的，也可能是相对任务根目录的
        # （weread_figures / concept_diagram 写回的就是 figs/xxx.png）。
        roots = [""] if os.path.isabs(p) else ["", os.pardir]
        candidate = ""
        for r in roots:
            # 相对引用一律相对 cards.json 目录解析，不能用进程 cwd
            # （否则从仓库根调用脚本时，figs/xxx.png 会被误判成缺图）。
            c = os.path.abspath(os.path.expanduser(os.path.join(base_dir, r, p)))
            if os.path.isfile(c):
                candidate = c
                break
        if not candidate:
            missing.append(raw)
            return
        abs_path = os.path.abspath(candidate)
        name = media_name(abs_path)
        mapping[raw] = name
        sources[name] = abs_path

    for raw in refs:
        add(raw)
    for p in extra_paths:
        add(p, allow_external_skip=False)
    return mapping, sources, missing


def stage_media(sources, stage_dir):
    """把来源文件拷贝到暂存目录，返回可传给 genanki 的绝对路径列表。"""
    os.makedirs(stage_dir, exist_ok=True)
    paths = []
    for name in sorted(sources):
        dst = os.path.join(stage_dir, name)
        shutil.copy2(sources[name], dst)
        paths.append(dst)
    return paths


def rewrite(text, mapping):
    """把字段里的媒体引用重写成包内文件名；映射里没有的原样保留。"""
    if not text or not mapping:
        return text

    def md_sub(m):
        alt, raw = m.group(1), m.group(2).strip()
        name = mapping.get(raw)
        if not name:
            return m.group(0)
        return '<img src="%s" alt="%s">' % (name, alt) if alt else '<img src="%s">' % name

    text = MD_IMG.sub(md_sub, text)

    def tag_sub(mo):
        tag = mo.group(0)
        m = SRC_ATTR.search(tag)
        if not m:
            return tag
        quoted = m.group(1)
        raw = quoted[1:-1].strip()
        name = mapping.get(raw)
        if not name:
            return tag
        start, end = m.start(1), m.end(1)
        return tag[:start] + '"' + name + '"' + tag[end:]

    text = IMG_TAG.sub(tag_sub, text)

    def sound_sub(m):
        name = mapping.get(m.group(1).strip())
        return "[sound:%s]" % name if name else m.group(0)

    return SOUND.sub(sound_sub, text)


def collect(cards, base_dir, extra_paths=()):
    """扫一遍全部卡片，返回 (mapping, sources, missing)。"""
    refs = []
    for c in cards:
        for key in ("front", "back"):
            refs.extend(scan_refs(c.get(key, "")))
    return build_media_map(refs, base_dir, extra_paths)


def find_absolute_refs(text):
    """字段里是否还残留本地绝对路径（导入后必然不显示）。"""
    return bool(ABS_PATH.search(text or ""))
