#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/ 写死本机路径断言（P1-4）：

`/Volumes/`、`/Users/` 字面量只允许出现在白名单脚本的"有覆盖机制"的默认值/注释里。
新脚本引入本机路径字面量且不在白名单 → 直接失败；白名单条目的出现次数变化或
声明的覆盖参数/环境变量不存在 → 失败。新增覆盖机制后更新 WHITELIST 并保持次数准确。
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# file -> (允许的字面量出现次数, 必须存在的覆盖标记字符串列表)
WHITELIST = {
    "anki_import.py": (1, []),                     # 正则模式串（检测绝对路径泄漏用），非路径默认值
    "anki_optimize.py": (1, ["anki-备份"]),         # 写死但有 ~/anki-备份 回退
    "anki_repair_v1_templates.py": (1, ["--backup-db"]),
    "id_alloc.py": (1, []),                        # docstring 用法示例
    "local_image_backend.py": (2, ["ANKI_LOCAL_IMAGE_ROOT"]),
    "media_webp.py": (1, ["--backup-root", "ANKI_WEBP_BACKUP_ROOTS"]),
    "style_gallery.py": (2, ["--exporter"]),
    "sync_from_ankihub.py": (4, ["--ankihub-repo", "--runtime-dir", "--backup-root",
                                 "ANKI_SYNC_BACKUP_ROOT"]),
}

LITERAL_RE = re.compile(r"/Volumes/|/Users/")


class NoHardcodedPathsTest(unittest.TestCase):
    def test_hardcoded_path_literals_have_override(self):
        offenders = []
        for p in sorted((ROOT / "scripts").glob("*.py")):
            text = p.read_text(encoding="utf-8", errors="replace")
            count = len(LITERAL_RE.findall(text))
            if count == 0:
                continue
            entry = WHITELIST.get(p.name)
            if entry is None:
                offenders.append("%s: %d 处本机路径字面量且无覆盖登记（加 --flag/环境变量覆盖并登记白名单）"
                                 % (p.name, count))
                continue
            allowed, must_have = entry
            if count > allowed:
                offenders.append("%s: 字面量 %d 处 > 白名单允许 %d 处" % (p.name, count, allowed))
            for marker in must_have:
                if marker not in text:
                    offenders.append("%s: 白名单声明覆盖标记 %r 不存在" % (p.name, marker))
        stale = sorted(set(WHITELIST) - {p.name for p in (ROOT / "scripts").glob("*.py")})
        if stale:
            offenders.append("白名单条目已无对应脚本（清理 WHITELIST）: %s" % stale)
        self.assertEqual(offenders, [], "写死路径断言失败:\n" + "\n".join(offenders))


if __name__ == "__main__":
    unittest.main()
