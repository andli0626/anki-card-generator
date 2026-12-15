#!/usr/bin/env python3
"""共享笔记类型：一个样式只维护一个「问答」和一个「填空」类型。

以前每本书（每个子牌组）各带一个 `书名::章节·问答` 类型，导入 Anki 时
每章都会新建一个笔记类型。库里的后果：3,369 个类型 ≈ 27 MB 配置 +
15 MB 模板，且每次导入都要重建一份完全重复的 CSS。

这里把「样式 → 类型」固定成一张表：所有 paper 的书共用
`paper·问答` / `paper·填空`，导入时按 id 合并到同一个类型，不再新建。
新增样式只要在 SHARED 里补一行；没登记的样式走稳定哈希 id，同样只建一次。

注意：表里的 id 是库里已经存在的类型 id（合并既有重复类型时留下的），
不要随手改，改了就等于另建一个新类型。
"""

# (style, kind) -> (model_id, model_name)
SHARED = {
    ("paper", "qa"): (1800000100382, "paper·问答"),
    ("paper", "cloze"): (1800000100383, "paper·填空"),
    ("classic", "qa"): (1800000100120, "classic·问答"),
    ("classic", "cloze"): (1800000100102, "classic·填空"),
}

# 未登记样式的 id 段：固定、不与上面四个冲突，重复出包不漂移
FALLBACK_BASE = 1800000099600


def _fallback_id(style, kind):
    off = 0 if kind == "qa" else 2
    return FALLBACK_BASE + (sum(ord(c) for c in style) % 100) * 4 + off


def shared_model(style, kind):
    """返回 (model_id, model_name)。kind 取 "qa" 或 "cloze"。"""
    style = (style or "paper").strip().lower()
    if kind not in ("qa", "cloze"):
        raise ValueError("kind 只能是 qa / cloze")
    pair = SHARED.get((style, kind))
    if pair:
        return pair
    return _fallback_id(style, kind), "%s·%s" % (style, "问答" if kind == "qa" else "填空")


def model_name(style, kind):
    return shared_model(style, kind)[1]


def model_id(style, kind):
    return shared_model(style, kind)[0]
