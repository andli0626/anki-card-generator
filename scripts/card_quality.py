"""制卡、卡检、交付共用的结构与来源约束。"""
import html
import re
import unicodedata

CLOZE = re.compile(r"\{\{c1::([^{}]+?)\}\}", re.S)
TYPES = {"qa", "judge", "mcq", "code", "img", "cloze"}


def visible(s):
    return html.unescape(re.sub(r"<[^>]*>", "", s or "")).strip()


def question(card):
    if card.get("type") == "cloze":
        text = CLOZE.sub("[…]", card.get("text", ""))
    else:
        text = card.get("front") or ""
    return re.sub(r"\s+", " ", visible(text)).rstrip("？?")


def valid_cloze(text):
    matches = CLOZE.findall(text)
    if len(matches) != 1 or text.count("{{") != 1 or text.count("}}") != 1:
        return False
    answer, _, hint = matches[0].partition("::")
    outside = visible(CLOZE.sub("", text))
    return (bool(visible(answer)) and visible(answer) not in visible(hint)
            and visible(answer) not in outside and "::" not in hint)


def index_chunks(data):
    rows = data["chunks"]
    indexed = {c["id"]: c for c in rows}
    if any(not isinstance(k, str) or not k.strip() for k in indexed) or len(
            {k.upper() for k in indexed}) != len(rows):
        raise ValueError("chunks.json 存在空 ID 或重复 ID，重新摄取后再合并")
    return indexed


def references(card):
    ids = card.get("chunks", [])
    if not isinstance(ids, list) or not all(isinstance(k, str) and k for k in ids):
        raise ValueError("chunks 必须是非空字符串组成的数组")
    first = card.get("chunk_id")
    if first is not None and not isinstance(first, str):
        raise ValueError("chunk_id 需要字符串")
    return list(dict.fromkeys(([first] if first else []) + ids))


def validate_config(cfg):
    ids, names = set(), set()

    def reserve(value):
        if (isinstance(value, bool) or not isinstance(value, (int, str))
                or not str(value).isdigit() or not 1 < int(value) < 2 ** 63 or int(value) in ids):
            raise ValueError("无效或重复的牌组/模型 ID %r" % value)
        ids.add(int(value))

    for key, default, fields in (("model", 1800000000001, ["正面", "背面"]),
                                 ("cloze_model", 1800000000002, ["Text", "Extra"])):
        model = cfg.get(key, {})
        if not isinstance(model, dict):
            raise ValueError("无效模型 " + key)
        reserve(model.get("id", default))
        actual = model.get("fields", fields)
        if (not isinstance(actual, list) or len(actual) != 2
                or any(not isinstance(v, str) or not v.strip() for v in actual)
                or actual[0] == actual[1] or (key == "cloze_model" and actual != fields)):
            raise ValueError("模型字段错误 " + key)
    for d in [{"name": cfg.get("deck"), "id": cfg.get("deck_id", 1800000000003)},
              *(cfg.get("decks") or [])]:
        if not isinstance(d, dict):
            raise ValueError("无效牌组")
        name = d.get("name")
        if (not isinstance(name, str) or name != name.strip() or name == "Default"
                or not all(s.strip() for s in name.split("::")) or name.casefold() in names):
            raise ValueError("无效或重复牌组 %r" % name)
        names.add(name.casefold())
        reserve(d.get("id"))
    return ids


def shape(card):
    if not isinstance(card, dict):
        return "卡片必须是对象"
    for field in ("front", "back", "text", "extra", "category", "deck", "chapter", "summary",
                  "image", "image_caption", "image_slot", "image_fit", "source", "point_id", "concept", "type", "code",
                  "kid", "layer", "kpoint", "code_ref", "code_lang", "image_origin", "image_scope",
                  "page", "page_aspect", "page_analysis_ref",
                  "generated_at"):
        if field in card and not isinstance(card[field], str):
            return field + " 需要字符串"
    if card.get("image_slot") and card["image_slot"].strip().lower() not in ("front", "back"):
        return "image_slot 只能是 front / back"
    if card.get("image_fit") and card["image_fit"].strip().lower() not in ("contain", "scroll"):
        return "image_fit 只能是 contain / scroll"
    for field in ("tags", "links", "code_notes", "refs"):
        if field in card and not isinstance(card[field], list):
            return field + " 需要数组"
    if any(not isinstance(t, str) or not t or re.search(r"\s", t) for t in card.get("tags", [])):
        return "标签为空或含空白"
    if any(not isinstance(link, str) for link in card.get("links", [])):
        return "links 需要文字列表"
    if "guid" in card and not (isinstance(card["guid"], str) and re.fullmatch(r"[!-~]+", card["guid"])):
        return "无效 GUID"
    try:
        references(card)
    except ValueError as e:
        return str(e)
    return ""


# 整个值含小数、比例、版本号与单位。保留数字符号，排除条目序号。
NUMBER = re.compile(r"(?<![a-zA-Z0-9])(?:v(?=\d+\.)|[-+])?\d+(?:[.:]\d+)*(?:\s*(?:%|‰|℃|°C|毫秒|秒|分钟|小时|天|年|月|日|万|亿|元|次|个|人|倍|米|公斤|千克|[KMGT]?B|ms|s|kg|mg|mm|cm|m|Hz))?", re.I)


def numbers(text):
    text = re.sub(r"(^|[\s；;：])\d{1,2}[、.．](?!\d)", r"\1", text)
    text = unicodedata.normalize("NFKC", re.sub("[①-⑳]", "", text))
    return {re.sub(r"\s+", "", n) for n in NUMBER.findall(text)}


def unsupported(card, front, back, src):
    typ = card.get("type")
    if typ == "cloze":
        front = visible(CLOZE.sub(lambda m: m[1].partition("::")[0], card.get("text", "")))
    elif typ == "judge":
        front = ""
    elif typ == "mcq":
        opts = re.split(r"(?m)^\s*([A-D])[.、．:：)]\s*", unicodedata.normalize('NFKC', front))
        key = re.search(r"答案\s*[:：]?\s*([A-D])", unicodedata.normalize('NFKC', back))
        front = opts[0] + "\n" + dict(zip(opts[1::2], opts[2::2])).get(key[1] if key else '', '')
    claim = "\n".join([front, back, visible(card.get("summary")), str(card.get("code_result", ""))])
    return sorted(numbers(claim) - numbers(src))
