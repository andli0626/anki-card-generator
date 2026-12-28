#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill_scan.py 回归：用最小合成仓库校验包漂移、frontmatter 问题与 CLI 识别。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.abspath(os.path.join(HERE, "..", "..", "scripts", "skill_scan.py"))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def make_repo(root):
    write(os.path.join(root, "README.md"), "# Demo\n")
    write(os.path.join(root, "config", "products.yaml"), """skill_packs:
  common-pack:
    description: "公共"
    default_init: true
    source: "local"
    skills:
      - alpha
      - beta
  mobile-pack:
    description: "移动"
    default_init: false
    source: "local"
    skills:
      - beta
""")
    write(os.path.join(root, "skills", "alpha", "SKILL.md"), """---
name: alpha
description: 处理 alpha 场景
version: 1.0
triggers:
  - 用户说 alpha
---
# alpha
""")
    write(os.path.join(root, "skills", "beta", "SKILL.md"), """---
name: "beta"
description: 这是一段刻意写得非常长的描述，用来验证超过三百字的描述会被标记为 description_too_long。这里继续填充内容，确保长度超过阈值，同时保持中文语义可读，避免无意义重复。再加一些内容：技能描述应该说明何时触发、做什么、不做什么，而不是把完整流程塞进 frontmatter。继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充，继续填充。
---
# beta
""")
    write(os.path.join(root, "skills", "gamma", "SKILL.md"), "没有 frontmatter 的技能\n")
    write(os.path.join(root, "commands", "ep-code.md"), "---\nalwaysApply: false\n---\n# ep-code\n")
    write(os.path.join(root, "agents", "coder.md"), "# coder\n")
    write(os.path.join(root, "rules", "coding.md"), "# rule\n")
    write(os.path.join(root, "scripts", "bin", "eai-zwbg"), """#!/bin/bash
ZWBG_VERSION="9.9.9"
cmd_init() { :; }
case "${1:-help}" in
  init) cmd_init ;;
  status) : ;;
  *) : ;;
esac
""")
    write(os.path.join(root, "scripts", "bin", "_eai-zwbg-impl.ps1"), "# ps\n")
    write(os.path.join(root, "scripts", "install-remote.sh"), "curl -fsSL http://x/y.sh | bash\n")


class SkillScanTest(unittest.TestCase):
    def test_scan(self):
        with tempfile.TemporaryDirectory() as root:
            make_repo(root)
            out = os.path.join(root, "gen")
            subprocess.run([sys.executable, SCRIPT, "--root", root, "--out", out,
                            "--theme", "demo"], check=True, stdout=subprocess.DEVNULL)
            with open(os.path.join(out, "skill-map.json"), encoding="utf-8") as f:
                data = json.load(f)
            s = data["summary"]
            self.assertEqual(s["skills"], 3)
            self.assertEqual(s["packs"], 2)
            self.assertEqual(s["unlisted_skills"], 1)
            self.assertIn("gamma", data["unlisted_skills"])
            self.assertEqual(s["skill_issue_counts"].get("no_frontmatter"), 1)
            self.assertEqual(s["skill_issue_counts"].get("name_quoted"), 1)
            self.assertEqual(s["skill_issue_counts"].get("description_too_long"), 1)
            self.assertEqual(data["cli"]["version"], "9.9.9")
            self.assertIn("init", data["cli"]["commands"])
            codes = {r["code"] for r in data["risks"]}
            self.assertIn("curl_pipe_shell", codes)
            self.assertIn("no_checksum", codes)
            self.assertTrue(os.path.exists(os.path.join(out, "skill-map.md")))


if __name__ == "__main__":
    unittest.main()
