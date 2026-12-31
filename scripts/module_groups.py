#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/ 模块分组与依赖方向口径（纯数据，零第三方与本地依赖）。

分组职责与允许依赖方向见 docs/模块边界与依赖方向.md；由 tests/test_module_boundaries.py 强制校验。
新增 `scripts/*.py` 必须在这里显式登记分组，不允许隐式落入 core。
"""
from pathlib import Path

GROUPS = {
    "primitive": [
        "code_highlight",
    ],
    "core": [
        "anki_import", "anki_profile", "append_chapter", "article_init", "article_ocr",
        "browser_shot", "build_apkg", "build_preview", "card_format", "card_quality",
        "card_render", "check_cards", "deck_align", "delivery", "dep_doctor", "ensure_genanki",
        "fetch_docsite", "fetch_web", "id_alloc", "id_policy", "ingest_source",
        "inline_code", "media_util", "media_webp", "mobile_check", "module_groups",
        "package_release", "plan_cards", "publish_files", "skill_scan", "style_gallery",
        "style_matrix", "sync_from_ankihub", "token_report", "update_skill", "verify_apkg",
        "weread_capture", "weread_cover", "weread_figures", "weread_intro", "weread_map",
        "weread_notes", "weread_ocr", "weread_pipeline",
    ],
    # 注意：build_codewalk / validate_codewalk 属于轨道 B（历史五字段代码精讲，见 references/track-legacy.md、
    # references/repo-mode.md），不是轨道 D（references/code-interpretation.md）的一环；这里按「代码相关工具」
    # 归组只为依赖方向可控，轨道 D 的文档与流程不要引用它们。
    "code-reading": [
        "build_codewalk", "code_audit", "code_diagram", "code_figure", "code_pack",
        "code_profile", "code_scan", "code_shots", "interpret_init", "page_analysis",
        "page_replica", "page_shots", "page_source_html", "page_ui_kit",
        "ui_component_docs", "ui_snapshot", "validate_codewalk",
    ],
    "illustration": [
        "card_illustration", "concept_diagram", "diagram_render", "local_image_backend",
        "topic_poster", "tree_diagram",
    ],
    "maintenance": [
        "anki_optimize", "anki_repair_v1_templates", "anki_restyle", "anki_slim_notes",
        "anki_slim_phase2",
    ],
}

# 允许从 core 调用 code-reading 的窄入口（其余 core -> code-reading import 一律拦截）
ALLOWED_CORE_TO_CODE_READING = {
    ("check_cards", "page_analysis"),
    ("delivery", "code_audit"),
}

# 卡检阶段禁止 import 的生成/实时探测模块（P1-7 去实时 probe 口径的结构性保障）
CHECK_CARDS_FORBIDDEN_IMPORTS = ("card_illustration", "local_image_backend", "topic_poster")

# 纯底层叶子：不得 import 任何 scripts/ 内其他模块
LEAF_MODULES = ("code_highlight", "local_image_backend", "module_groups")


def group_of(module_name):
    for group, names in GROUPS.items():
        if module_name in names:
            return group
    return None


def scripts_dir():
    return Path(__file__).resolve().parent
