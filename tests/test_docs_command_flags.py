#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""权威文档里的脚本命令行参数必须真实存在（防「文档 ↔ 实现」漂移）。

背景：`references/code-interpretation.md` 与 `README.md` 曾写 `page_shots.py ... --cards K-0061`，
而 `page_shots.py` 根本没有 `--cards`（只有 `--attach` + spec 的 `shots[].cards`），照抄会直接退出码 2；
`interpret_init.py` 生成的《使用说明》也曾把 ingest 的 `--out` 写成与后续 `--chunks` 对不上的路径。
`tests/test_docs_consistency.py` 只断言「SKILL.md 提到的脚本文件存在」，不校验参数，本测试补这一层。

口径：
  - 只扫权威文档（SKILL.md / README.md / references/*.md）；`docs/` 下的历史升级说明记录的是当时状态，不参与。
  - 解析 `python3 [...]scripts/X.py [子命令] --flag ...`：先把 `\\` 续行合并；按 `python` 出现位置切成多条命令；
    遇到反引号或未加引号的中文即认为命令结束（避免把同一行正文里别的脚本参数算进来）。
  - 参数是否存在以 `scripts/X.py [子命令] --help` 的实际输出为准；子命令 `--help` 失败时回退顶层 `--help`，
    两者都失败（例：脚本 import 了本平台没有的依赖）则跳过该脚本，不算通过也不算失败。
  - 白名单 `ALLOW` 默认为空；确需例外时写清原因。测试会断言白名单没有过期条目（没被命中的条目直接失败）。
"""

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
FLAG = re.compile(r"^--[a-z0-9][a-z0-9-]*(=.*)?$")
SUB = re.compile(r"^[a-z][a-z0-9_-]*$")

# (文档, 脚本, 参数) -> 必须写清为什么例外
ALLOW = {}

DOCS = ["SKILL.md", "README.md"] + sorted(str(p.relative_to(ROOT)) for p in (ROOT / "references").glob("*.md"))


def _parse_cmd(tail):
    """从脚本路径之后的文本里取出（子命令, 参数集合）；进入正文即停。"""
    tail = tail.lstrip("\"' \t")
    sub, flags = None, set()
    for tok in tail.split():
        if "`" in tok:                       # 反引号收尾 → 命令块结束
            break
        quoted = tok.startswith(('"', "'"))
        if not quoted and CJK.search(tok):   # 未加引号的中文 → 已进入正文
            break
        if FLAG.match(tok):
            flags.add(tok.split("=")[0])
            continue
        if tok.startswith("-"):
            continue
        if sub is None and SUB.match(tok):
            sub = tok
    return sub, flags


class DocsCommandFlagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.help_cache = {}
        cls.env = dict(os.environ, ANKI_LOCAL_IMAGE_DISABLE="1", COLUMNS="200")

    def _flags_of(self, script, sub=None):
        key = (script, sub)
        if key in self.help_cache:
            return self.help_cache[key]
        args = [sys.executable, str(ROOT / "scripts" / script)] + ([sub] if sub else []) + ["--help"]
        try:
            p = subprocess.run(args, capture_output=True, text=True, timeout=120, env=self.env)
        except Exception:
            self.help_cache[key] = (False, set())
            return self.help_cache[key]
        txt = (p.stdout or "") + (p.stderr or "")
        self.help_cache[key] = (p.returncode == 0, set(re.findall(r"--[a-z0-9][a-z0-9-]*", txt)))
        return self.help_cache[key]

    def _supported(self, script, sub):
        ok, flags = self._flags_of(script, sub)
        if not ok and sub:
            ok2, flags2 = self._flags_of(script, None)
            if ok2:
                return True, flags | flags2
        return ok, flags

    def _scan(self, doc, text):
        """扫一份文档正文，返回 violations / checked / unverifiable / used_allow。"""
        out = {"violations": [], "checked": 0, "unverifiable": set(), "used_allow": set()}
        text = re.sub(r"\\\n\s*", " ", text)
        for raw in text.split("\n"):
            if "python" not in raw:
                continue
            for seg in re.split(r"(?=\bpython3?\b)", raw):
                m = re.search(r"scripts/([A-Za-z0-9_]+\.py)\b(.*)$", seg)
                if not m:
                    continue
                script, tail = m.group(1), m.group(2)
                if not (ROOT / "scripts" / script).is_file():
                    continue
                sub, used = _parse_cmd(tail)
                if not used:
                    continue
                out["checked"] += 1
                ok, supported = self._supported(script, sub)
                if not ok:
                    out["unverifiable"].add(script)
                    continue
                for flag in sorted(used - supported):
                    key = (doc, script, flag)
                    if key in ALLOW:
                        out["used_allow"].add(key)
                        continue
                    out["violations"].append("%s: %s %s 文档写了 %s，但 --help 里没有"
                                             % (doc, script, sub or "", flag))
        return out

    def test_documented_flags_exist(self):
        violations, used_allow, checked, unverifiable = [], set(), 0, set()
        for doc in DOCS:
            path = ROOT / doc
            if not path.is_file():
                continue
            r = self._scan(doc, path.read_text(encoding="utf-8", errors="ignore"))
            violations += r["violations"]
            used_allow |= r["used_allow"]
            checked += r["checked"]
            unverifiable |= r["unverifiable"]
        self.assertGreater(checked, 50, "解析到的命令太少，解析器可能坏了（checked=%d）" % checked)
        self.assertEqual(violations, [], "文档里的命令行参数与脚本实际支持不一致：\n  " + "\n  ".join(violations))
        stale = sorted(set(ALLOW) - used_allow)
        self.assertEqual(stale, [], "ALLOW 白名单里有没被命中的过期条目，请删除：%s" % stale)
        if unverifiable:
            sys.stderr.write("[docs-command-flags] 跳过无法核验的脚本（本机 --help 失败）：%s\n"
                             % ",".join(sorted(unverifiable)))

    def test_detects_historical_bad_flag(self):
        """负向自证：把当初那条 `page_shots.py ... --cards K-0061` 原样喂回去，扫描必须报出来。

        没有这一条，上面「全绿」可能只是解析器什么都没抓到（checked 门槛只能防「抓太少」，
        防不住「抓到但不判」）。这条把历史真实缺陷钉成可复现的负样本。
        """
        bad = 'python3 "$SK/scripts/page_shots.py" --attach docs/shots.json --cards K-0061\n'
        r = self._scan("（负向样例）", bad)
        self.assertGreaterEqual(r["checked"], 1, "负向样例没被解析成命令：%r" % r)
        self.assertTrue(any("--cards" in v for v in r["violations"]),
                        "负向样例没被抓到，扫描器已失效：%r" % r["violations"])
        self.assertFalse(any("--attach" in v for v in r["violations"]),
                         "真实存在的 --attach 被误报，扫描器过严：%r" % r["violations"])


if __name__ == "__main__":
    unittest.main()
