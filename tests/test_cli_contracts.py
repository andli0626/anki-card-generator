#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主链路/高频工具脚本的 CLI 契约测试（P1-5）：

覆盖此前零测试引用的重点脚本 fetch_web / tree_diagram / build_preview / code_diagram：
--help 退出 0、缺参退出码、fixture 输入产出确定性产物。不依赖网络与外部服务
（graphviz dot 需要本机可用，缺失时相关渲染用例跳过）。
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def run_cli(script, *args):
    return subprocess.run([PY, str(ROOT / "scripts" / script), *args],
                          capture_output=True, text=True, timeout=120)


class CliContractTest(unittest.TestCase):
    def test_help_exits_zero(self):
        for script in ("fetch_web.py", "tree_diagram.py", "build_preview.py", "code_diagram.py"):
            with self.subTest(script=script):
                p = run_cli(script, "--help")
                self.assertEqual(p.returncode, 0, "%s --help 应退出 0: %s" % (script, p.stderr[:200]))
                self.assertIn("usage:", p.stdout)

    def test_missing_required_args_fail(self):
        # argparse 缺必选参数 → 退出码 2；code_diagram 缺 spec/attach 自定义报错 → 退出码 1
        cases = {"fetch_web.py": 2, "build_preview.py": 2, "tree_diagram.py": 2, "code_diagram.py": 1}
        for script, want in cases.items():
            with self.subTest(script=script):
                p = run_cli(script)
                self.assertEqual(p.returncode, want,
                                 "%s 无参运行应退出 %d，实得 %d" % (script, want, p.returncode))


@unittest.skipIf(shutil.which("dot") is None, "graphviz dot 不可用，跳过渲染契约")
class RenderContractTest(unittest.TestCase):
    def test_tree_diagram_spec_renders_deterministic_png_and_meta(self):
        spec = {
            "title": "契约测试",
            "root": {"label": "根"},
            "nodes": [
                {"id": "a", "label": "节点A"},
                {"id": "b", "label": "节点B", "parent": "a"},
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            spec_path = Path(td) / "spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            out = Path(td) / "tree.png"
            p = run_cli("tree_diagram.py", "--spec", str(spec_path), "--out", str(out))
            self.assertEqual(p.returncode, 0, p.stderr[:300])
            self.assertTrue(out.exists(), "未产出 PNG")
            meta = json.loads((Path(td) / "tree.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(meta["nodes"]), ["ROOT", "a", "b"])
            self.assertEqual([list(e) for e in meta["edges"]], [["ROOT", "a"], ["a", "b"]])

    def test_code_diagram_flow_spec_renders(self):
        spec = ROOT / "tests" / "code_diagram" / "specs" / "flow.json"
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "flow.png"
            p = run_cli("code_diagram.py", "--spec", str(spec), "--out", str(out))
            self.assertEqual(p.returncode, 0, p.stderr[:300])
            self.assertTrue(out.exists(), "未产出 PNG")
            meta = json.loads(p.stdout.strip().splitlines()[-1])
            self.assertEqual(meta["type"], "flow")
            self.assertGreater(meta["size"]["w"], 0)

    def test_image_size_works_without_sips(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        try:
            from PIL import Image
            from tree_diagram import image_size
            with tempfile.TemporaryDirectory() as td:
                png = Path(td) / "dim.png"
                Image.new("RGB", (320, 180), "white").save(png)
                with mock.patch.dict("os.environ", {"PATH": ""}):
                    self.assertEqual(image_size(str(png)), (320, 180))
        finally:
            if str(ROOT / "scripts") in sys.path:
                sys.path.remove(str(ROOT / "scripts"))

    def test_build_preview_missing_cards_file_fails_clean(self):
        with tempfile.TemporaryDirectory() as td:
            p = run_cli("build_preview.py", "--cards", str(Path(td) / "nope.json"))
            self.assertNotEqual(p.returncode, 0, "cards 文件不存在时应失败")
            self.assertTrue(p.stderr.strip() or p.stdout.strip(), "失败时应有可读错误输出")


if __name__ == "__main__":
    unittest.main()
