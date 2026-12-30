# -*- coding: utf-8 -*-
"""scripts/ 模块分组与依赖方向自动门禁（AST 静态分析，不导入执行业务代码）。"""
import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import module_groups as MG  # noqa: E402


def local_imports(path, known):
    """返回该 .py 文件 import 的本地 scripts 模块集合（含函数体内延迟 import）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in known:
                    out.add(top)
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            if top in known:
                out.add(top)
    return out


class ModuleBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scripts = sorted(p.stem for p in (ROOT / "scripts").glob("*.py"))
        cls.known = set(cls.scripts)
        cls.deps = {m: local_imports(ROOT / "scripts" / (m + ".py"), cls.known)
                    for m in cls.scripts}
        cls.mod_group = {m: MG.group_of(m) for m in cls.scripts}

    def test_every_script_explicitly_classified_exactly_once(self):
        listed = []
        for names in MG.GROUPS.values():
            listed.extend(names)
        self.assertEqual(len(listed), len(set(listed)), "同一脚本出现在多个分组")
        self.assertEqual(set(listed), self.known,
                         "有 scripts/*.py 未在 module_groups.GROUPS 显式登记（或登记了不存在的模块）")

    def test_maintenance_never_imported_outside_maintenance(self):
        for mod, deps in self.deps.items():
            if self.mod_group[mod] == "maintenance":
                continue
            bad = deps & set(MG.GROUPS["maintenance"])
            self.assertFalse(bad, "%s 属于 %s 却 import 了维护工具 %s" % (mod, self.mod_group[mod], sorted(bad)))

    def test_core_and_illustration_dependency_direction(self):
        core_set = set(MG.GROUPS["core"])
        code_set = set(MG.GROUPS["code-reading"])
        illus_set = set(MG.GROUPS["illustration"])
        for mod, deps in self.deps.items():
            g = self.mod_group[mod]
            if g == "core":
                bad_illus = deps & illus_set
                self.assertFalse(bad_illus, "core/%s 不得 import illustration 模块 %s" % (mod, sorted(bad_illus)))
                unexpected_code = deps & code_set - {d for c, d in MG.ALLOWED_CORE_TO_CODE_READING if c == mod}
                self.assertFalse(unexpected_code,
                                 "core/%s 新增了未登记的 code-reading 依赖 %s" % (mod, sorted(unexpected_code)))
            elif g == "illustration":
                bad_code = deps & code_set
                self.assertFalse(bad_code, "illustration/%s 不得反向依赖 code-reading %s" % (mod, sorted(bad_code)))

    def test_core_to_code_reading_allowlist_matches_reality(self):
        actual = {(m, d) for m, deps in self.deps.items() if self.mod_group[m] == "core"
                  for d in deps if self.mod_group[d] == "code-reading"}
        self.assertEqual(actual, set(MG.ALLOWED_CORE_TO_CODE_READING),
                         "ALLOWED_CORE_TO_CODE_READING 白名单与实际 import 不一致（应收敛而非悄悄放宽）")

    def test_check_cards_has_no_live_generation_or_probe_imports(self):
        bad = self.deps["check_cards"] & set(MG.CHECK_CARDS_FORBIDDEN_IMPORTS)
        self.assertFalse(bad, "check_cards 不得 import 生图/实时探测模块：%s" % sorted(bad))

    def test_leaf_modules_have_zero_local_imports(self):
        for mod in MG.LEAF_MODULES:
            self.assertFalse(self.deps[mod], "底层叶子模块 %s 不应依赖本地模块 %s" % (mod, sorted(self.deps[mod])))


if __name__ == "__main__":
    unittest.main()
