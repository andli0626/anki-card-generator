#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档一致性自动门禁：docs/README 索引完整性、本地 Markdown 相对链接有效、关键 SOP/说明不回归。"""

import re
import subprocess
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _git_tracked_files():
    """返回 git 已跟踪文件集合；不在 git 仓库内时返回 None（调用方跳过）。"""
    try:
        p = subprocess.run(
            ["git", "-c", "core.quotepath=false", "-C", str(ROOT), "ls-files", "-z", "--cached"],
            capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    return set(p.stdout.decode("utf-8", "replace").split("\x00"))


def _untracked_indexed_targets(idx_text, tracked, base_dir=None):
    """docs/README.md 索引目标中未被 git 跟踪的文件集合（相对 ROOT 的路径；纯函数，供负向自证复用）。"""
    base = Path(base_dir) if base_dir else ROOT / "docs"
    untracked = []
    for m in re.finditer(r"\]\(([^)#\s]+\.md)\)", idx_text):
        name = m.group(1)
        if name.startswith(("http://", "https://")):
            continue
        if tracked is None:
            continue
        rel = (base / urllib.parse.unquote(name)).resolve().relative_to(ROOT.resolve()).as_posix()
        if rel not in tracked:
            untracked.append(rel)
    return sorted(set(untracked))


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

    def test_indexed_docs_are_git_tracked(self):
        # 发版打包只取 git ls-files --cached（scripts/package_release.py）：
        # 索引指向未跟踪文件时，发行包内 docs/README.md 会留下断链。
        tracked = _git_tracked_files()
        if tracked is None:
            self.skipTest("不在 git 仓库内，跳过跟踪检查")
        idx = (ROOT / "docs/README.md").read_text(encoding="utf-8")
        untracked = _untracked_indexed_targets(idx, tracked)
        self.assertEqual(
            untracked, [],
            "docs/README.md 已索引但未被 git 跟踪（发版包内会断链，须先 git add）: %s" % untracked)

    def test_untracked_index_target_detector_catches_constructed_case(self):
        # 负向自证：索引已写、文件未跟踪的构造场景必须被 _untracked_indexed_targets 抓到。
        idx = "- [已跟踪文档](tracked-doc.md)\n- [未跟踪文档](untracked-doc.md)\n- [外链](https://example.com/x.md)\n- [跨目录](../references/x.md)\n"
        caught = _untracked_indexed_targets(idx, {"docs/tracked-doc.md", "references/x.md"})
        self.assertEqual(caught, ["docs/untracked-doc.md"],
                         "负向自证失败：检测函数没有抓到未跟踪的索引目标")

    def test_readme_version_table_matches_version_file(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        m = re.search(r"## 近期版本.*?(?=\n## |\Z)", readme, flags=re.S)
        self.assertIsNotNone(m, "README.md 缺少「近期版本」小节")
        versions = re.findall(r"\|\s*\[v(\d+\.\d+\.\d+)\]\(", m.group(0))
        self.assertTrue(versions, "README「近期版本」表内没有任何版本号")
        current = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        max_seen = max(versions, key=lambda s: [int(x) for x in s.split(".")])
        self.assertEqual(
            "v" + max_seen, "v" + current,
            "README 版本表最大版本落后于 VERSION（对外门面不同步），表内最大 v%s vs VERSION %s" % (max_seen, current))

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
