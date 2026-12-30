#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档一致性自动门禁：docs/README 索引完整性、本地 Markdown 相对链接有效、关键 SOP/说明不回归。"""

import re
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _strip_code(text):
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return re.sub(r"`[^`\n]*`", "", text)


def _broken_local_links(md_path):
    text = _strip_code(md_path.read_text(encoding="utf-8"))
    broken = []
    for m in re.finditer(r"!?\[[^\]]*\]\(([^)]+)\)", text):
        raw = m.group(1).strip()
        if not raw:
            continue
        raw = raw.split()[0].strip("<>")
        if raw.startswith(("http://", "https://", "#", "mailto:", "data:")):
            continue
        target = urllib.parse.unquote(raw.split("#")[0])
        if not target:
            continue
        if not (md_path.parent / target).resolve().exists():
            broken.append((str(md_path.relative_to(ROOT)), m.group(0)))
    return broken


class DocsConsistencyTest(unittest.TestCase):
    def test_all_top_level_docs_indexed_in_docs_readme(self):
        idx = (ROOT / "docs/README.md").read_text(encoding="utf-8")
        missing = []
        for p in sorted((ROOT / "docs").glob("*.md")):
            if p.name == "README.md":
                continue
            if f"]({p.name})" not in idx:
                missing.append(p.name)
        self.assertEqual(missing, [], "docs/ 下这些顶层文档未被 docs/README.md 索引: %s" % missing)

    def test_relative_markdown_links_resolve(self):
        paths = [ROOT / n for n in ("README.md", "AGENTS.md", "SKILL.md", "LESSONS.md")]
        paths += sorted((ROOT / "references").glob("*.md"))
        paths += sorted((ROOT / "docs").glob("*.md"))
        broken = []
        for p in paths:
            broken.extend(_broken_local_links(p))
        self.assertEqual(broken, [], "存在断链的本地相对 Markdown 链接: %s" % broken[:20])

    def test_sop_delivery_agents_and_gallery_wording_current(self):
        sop = (ROOT / "docs/样式同步发布SOP.md").read_text(encoding="utf-8")
        self.assertNotIn("--example style_export", sop)
        self.assertIn("--bin style_export", sop)
        self.assertNotIn("rsync 运行副本", sop)
        self.assertIn("受控清单", sop)

        deliv = (ROOT / "references/delivery.md").read_text(encoding="utf-8")
        self.assertNotIn("rsync 同步再复查", deliv)
        self.assertIn("config_overrides", deliv)

        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertNotIn("不改任何文件", agents)

        gallery = (ROOT / "scripts/style_gallery.py").read_text(encoding="utf-8")
        self.assertIn("不修改 `styles/` 样式文件、`config.json` 或 Anki 笔记", gallery)
        self.assertIn("存在则覆盖同名输出", gallery)

    def test_scripts_referenced_in_skill_exist(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        for rel in set(re.findall(r"scripts/([A-Za-z0-9_]+\.py)", skill)):
            self.assertTrue((ROOT / "scripts" / rel).is_file(), "SKILL.md 提到不存在的脚本: " + rel)

    def test_code_reading_split_evaluation_has_clear_conclusion(self):
        doc = (ROOT / "docs/伴随技能拆分评估-anki-code-reading.md").read_text(encoding="utf-8")
        self.assertIn("结论：暂不拆分", doc)
        self.assertIn("module_groups.py", doc)
        self.assertIn("build_codewalk", doc)


if __name__ == "__main__":
    unittest.main()
