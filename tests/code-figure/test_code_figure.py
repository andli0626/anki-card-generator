#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""轨道 D 工程图统一入口 code_figure.py（drawio / archify / graphviz 按需路由）的回归测试。

覆盖：
  - spec 方言判定与 --type 归一（flow→workflow、state→lifecycle、er→erd）
  - 紧凑「设计图 spec」→ drawio Diagram IR（kind 别名、group→分层容器、source→provenance、note→properties）
  - 错误契约：渲染失败 / 方言认不出 / 不支持的组合 → stderr JSON + exit 1，不静默降级、不落半成品、不改 cards.json
  - 挂卡：图注前缀、image_origin=code、越界不写；>3 张卡告警；--image 只挂已有图
  - doctor JSON 键齐
  - 真机渲染（缺工具自动 skip）：drawio 设计图（同指纹 keep / --force 重渲）、archify workflow（legend:false 隐藏图例）、
    graphviz flow（写 .diagram.json）
  - fit_png_width 只缩不放

运行：
  python3 -m unittest discover -s tests -p "test_*.py"
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(SKILL, "scripts")
SPECS = os.path.join(HERE, "specs")
sys.path.insert(0, SCRIPTS)

import code_figure as cf  # noqa: E402
import diagram_render as dr  # noqa: E402

HAS_DRAWIO = bool(dr.which_drawio() and dr.find_drawio_skill())
HAS_ARCHIFY = bool(dr.find_archify() and shutil.which("node") and dr.which_chrome())
HAS_DOT = bool(dr.which_graphviz())
HAS_PIL = dr._has_pil()

DESIGN_SPEC = os.path.join(SPECS, "architecture.design.json")
IR_SPEC = os.path.join(SPECS, "architecture.ir.json")
WORKFLOW_SPEC = os.path.join(SPECS, "workflow.archify.json")
FLOW_SPEC = os.path.join(SPECS, "flow.graphviz.json")


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = cf.main(argv)
    return rc, out.getvalue(), err.getvalue()


def load_spec(name):
    with open(os.path.join(SPECS, name), encoding="utf-8") as f:
        return json.load(f)


def make_cards(path, n=5):
    data = {"cards": [{"front": "Q%d" % i, "back": "A%d" % i} for i in range(1, n + 1)]}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return data


# ---------------------------------------------------------------- 方言判定与类型

class DialectTests(unittest.TestCase):
    def test_type_alias(self):
        self.assertEqual(cf.normalize_type("flow"), "workflow")
        self.assertEqual(cf.normalize_type("state"), "lifecycle")
        self.assertEqual(cf.normalize_type("er"), "erd")
        self.assertEqual(cf.normalize_type("Architecture"), "architecture")
        with self.assertRaises(ValueError):
            cf.normalize_type("mindmap")
        with self.assertRaises(ValueError):
            cf.normalize_type("")

    def test_detect_dialects(self):
        self.assertEqual(cf.detect_spec_tool(load_spec("architecture.design.json")), "drawio")
        self.assertEqual(cf.detect_spec_tool(load_spec("architecture.ir.json")), "drawio")
        self.assertEqual(cf.detect_spec_tool(load_spec("workflow.archify.json")), "archify")
        self.assertEqual(cf.detect_spec_tool(load_spec("flow.graphviz.json")), "graphviz")
        # archify 完整 candidate（schema_version + diagram_type）
        self.assertEqual(cf.detect_spec_tool({"schema_version": 1, "diagram_type": "erd", "meta": {}}), "archify")
        # archify 紧凑架构 / 生命周期 / 时序
        self.assertEqual(cf.detect_spec_tool({"components": [{"id": "a"}], "connections": []}), "archify")
        self.assertEqual(cf.detect_spec_tool({"participants": [], "messages": []}), "archify")
        self.assertEqual(cf.detect_spec_tool({"states": [{"id": "s", "type": "start"}], "transitions": []}), "archify")
        # code_diagram 六类里的 architecture(layers) / state(kind) / class / er
        self.assertEqual(cf.detect_spec_tool({"layers": [], "flows": []}), "graphviz")
        self.assertEqual(cf.detect_spec_tool({"classes": [], "relations": []}), "graphviz")
        self.assertEqual(cf.detect_spec_tool({"entities": [], "relations": []}), "graphviz")
        self.assertEqual(cf.detect_spec_tool({"states": [{"id": "a", "kind": "start"}], "transitions": []}), "graphviz")
        self.assertIsNone(cf.detect_spec_tool({"title": "啥也不是"}))

    def test_resolve_tool(self):
        self.assertEqual(cf.resolve_tool("drawio", None), "drawio")
        self.assertEqual(cf.resolve_tool("auto", None, has_source=True), "drawio")
        self.assertEqual(cf.resolve_tool("auto", load_spec("workflow.archify.json")), "archify")
        with self.assertRaises(ValueError) as ctx:
            cf.resolve_tool("auto", {"title": "x"})
        self.assertIn("无法从 spec 方言判断", str(ctx.exception))
        with self.assertRaises(ValueError):
            cf.resolve_tool("mermaid", {})


# ---------------------------------------------------------------- 设计图 spec → IR

class DesignIrTests(unittest.TestCase):
    def test_valid_design_spec(self):
        ir, warnings = cf.build_design_ir(load_spec("architecture.design.json"))
        self.assertEqual(warnings, [])
        self.assertEqual(ir["schema"], cf.IR_SCHEMA)
        self.assertEqual(ir["metadata"]["title"], "订单模块设计图")
        by_id = {n["id"]: n for n in ir["nodes"]}
        self.assertEqual(len(by_id), 6)
        # kind 别名归到 drawio-skill 已知类型
        self.assertEqual(by_id["h5"]["kind"], "service")        # frontend → service
        self.assertEqual(by_id["ctrl"]["kind"], "service")      # controller → service
        self.assertEqual(by_id["api"]["kind"], "gateway")
        self.assertEqual(by_id["db"]["kind"], "database")
        # group → 顶层 group/groupLabel 用中文名（分组容器标题）
        self.assertEqual(by_id["h5"]["group"], "接入层")
        self.assertEqual(by_id["h5"]["groupLabel"], "接入层")
        self.assertEqual(by_id["svc"]["group"], "业务层")
        # source → provenance（path + line）
        self.assertEqual(by_id["h5"]["provenance"], {"path": "web/src/order/list.js", "line": 12})
        self.assertEqual(by_id["mapper"]["provenance"], {"path": "dao/OrderMapper.java", "line": 20})
        self.assertNotIn("provenance", by_id["ctrl"])
        # note → properties.note
        self.assertEqual(by_id["svc"]["properties"]["note"], "下单/取消/查询")
        # 边
        e = ir["edges"][0]
        self.assertEqual((e["source"], e["target"], e["label"]), ("h5", "api", "HTTPS"))
        self.assertEqual(ir["edges"][-1]["kind"], "data")
        self.assertEqual([e["id"] for e in ir["edges"]], ["e1", "e2", "e3", "e4", "e5"])

    def test_unknown_kind_warns_and_falls_back(self):
        ir, warnings = cf.build_design_ir({
            "title": "t", "nodes": [{"id": "a", "label": "A", "kind": "weird_thing"}], "edges": []})
        self.assertEqual(ir["nodes"][0]["kind"], "service")
        self.assertEqual(len(warnings), 1)
        self.assertIn("weird_thing", warnings[0])

    def test_rejects_bad_specs(self):
        bad_cases = [
            ({}, "非空 nodes"),
            ({"nodes": []}, "非空 nodes"),
            ({"nodes": [{"id": "a"}]}, "缺少 id 或 label"),
            ({"nodes": [{"id": "0", "label": "A"}]}, "保留值 0 / 1"),
            ({"nodes": [{"id": "a", "label": "A"}, {"id": "a", "label": "B"}]}, "id 重复"),
            ({"nodes": [{"id": "a", "label": "A"}], "edges": [{"from": "a", "to": "zz"}]}, "不是已声明的节点"),
            ({"nodes": [{"id": "a", "label": "A"}], "edges": [{"to": "a"}]}, "缺少 from / to"),
        ]
        for spec, expect in bad_cases:
            with self.subTest(expect=expect):
                with self.assertRaises(ValueError) as ctx:
                    cf.build_design_ir(spec)
                self.assertIn(expect, str(ctx.exception))

    def test_parse_source(self):
        self.assertEqual(cf._parse_source("a/b.py:12"), {"path": "a/b.py", "line": 12})
        self.assertEqual(cf._parse_source("a/b.py:12-20"), {"path": "a/b.py", "line": 12})
        self.assertEqual(cf._parse_source("a/b.py"), {"path": "a/b.py"})
        self.assertIsNone(cf._parse_source(""))
        self.assertIsNone(cf._parse_source(None))


# ---------------------------------------------------------------- 挂卡

class AttachTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cf_attach_")
        self.cards = os.path.join(self.tmp, "cards.json")
        make_cards(self.cards, 5)
        self.png = os.path.join(self.tmp, "图.png")
        with open(self.png, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _cards(self):
        with open(self.cards, encoding="utf-8") as f:
            return json.load(f)["cards"]

    def test_attach_prefix_and_origin(self):
        res = cf.attach_cards(self.cards, "图.png", [2, 4], "看清下单主流程")
        self.assertEqual(res["attached"], 2)
        self.assertEqual(res["caption"], "代码图：看清下单主流程")
        self.assertAlmostEqual(res["image_ratio"], 0.4)
        cards = self._cards()
        self.assertEqual(cards[1]["image"], "图.png")
        self.assertEqual(cards[1]["image_origin"], "code")
        self.assertEqual(cards[1]["image_caption"], "代码图：看清下单主流程")
        self.assertEqual(cards[3]["image"], "图.png")
        self.assertNotIn("image", cards[0])
        self.assertNotIn("image", cards[2])

    def test_attach_keeps_explicit_prefix(self):
        res = cf.attach_cards(self.cards, "图.png", [1], "架构图：三层调用")
        self.assertEqual(res["caption"], "架构图：三层调用")
        self.assertEqual(self._cards()[0]["image_caption"], "架构图：三层调用")

    def test_attach_out_of_range_does_not_write(self):
        with open(self.cards, encoding="utf-8") as f:
            before = f.read()
        with self.assertRaises(ValueError) as ctx:
            cf.attach_cards(self.cards, "图.png", [2, 9], "x")
        self.assertIn("卡号越界", str(ctx.exception))
        with open(self.cards, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_attach_only_with_existing_image(self):
        rc, out, err = run_cli(["render", "--attach", self.cards, "--image", self.png,
                                "--cards", "1,3", "--caption", "流程图：主链路"])
        self.assertEqual(rc, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["status"], "attached")
        self.assertEqual(rep["attached"], 2)
        cards = self._cards()
        self.assertEqual(cards[0]["image"], "图.png")
        self.assertEqual(cards[0]["image_caption"], "流程图：主链路")
        self.assertEqual(cards[2]["image_origin"], "code")

    def test_attach_only_bad_index_json_error(self):
        rc, out, err = run_cli(["render", "--attach", self.cards, "--image", self.png, "--cards", "7"])
        self.assertEqual(rc, 1)
        self.assertIn("卡号越界", json.loads(err)["error"])


# ---------------------------------------------------------------- doctor 与错误契约

class ContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cf_contract_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_doctor_json_keys(self):
        rc, out, err = run_cli(["doctor", "--json"])
        self.assertEqual(rc, 0, err)
        info = json.loads(out)
        for key in ("drawio", "drawio_skill", "graphviz", "archify", "node", "chrome", "pillow"):
            self.assertIn(key, info)

    def test_render_failure_no_fallback_no_half_product(self):
        cards = os.path.join(self.tmp, "cards.json")
        make_cards(cards, 5)
        with open(cards, encoding="utf-8") as f:
            before = f.read()
        out_png = os.path.join(self.tmp, "figs", "设计.png")
        with mock.patch.object(cf.dr, "render_drawio_ir", side_effect=RuntimeError("drawio_unavailable: 未找到 draw.io CLI")):
            rc, out, err = run_cli(["render", "--type", "architecture", "--tool", "drawio", "--spec", DESIGN_SPEC,
                                    "--out", out_png, "--attach", cards, "--cards", "2", "--caption", "x"])
        self.assertEqual(rc, 1)
        rep = json.loads(err)
        self.assertFalse(rep["ok"])
        self.assertIn("drawio_unavailable", rep["error"])
        self.assertFalse(os.path.exists(out_png))
        self.assertFalse(os.path.exists(os.path.splitext(out_png)[0] + ".figure.json"))
        with open(cards, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_unsupported_graphviz_type(self):
        rc, out, err = run_cli(["render", "--type", "dataflow", "--tool", "graphviz",
                                "--spec", WORKFLOW_SPEC, "--out", os.path.join(self.tmp, "x.png")])
        self.assertEqual(rc, 1)
        self.assertIn("graphviz 不支持", json.loads(err)["error"])

    def test_auto_without_dialect(self):
        spec = os.path.join(self.tmp, "empty.json")
        with open(spec, "w", encoding="utf-8") as f:
            json.dump({"title": "x"}, f)
        rc, out, err = run_cli(["render", "--type", "workflow", "--spec", spec,
                                "--out", os.path.join(self.tmp, "x.png")])
        self.assertEqual(rc, 1)
        self.assertIn("无法从 spec 方言判断", json.loads(err)["error"])

    def test_drawio_skill_missing(self):
        with mock.patch.object(dr, "find_drawio_skill", return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                dr.render_drawio_ir({"schema": cf.IR_SCHEMA, "nodes": [], "edges": []},
                                    os.path.join(self.tmp, "x.png"), drawio_bin="/bin/echo")
        self.assertIn("drawio_skill_unavailable", str(ctx.exception))


# ---------------------------------------------------------------- 真机渲染（缺工具自动 skip）

class FitPngTests(unittest.TestCase):
    @unittest.skipUnless(HAS_PIL, "需要 Pillow")
    def test_fit_png_width_shrinks_only(self):
        from PIL import Image
        tmp = tempfile.mkdtemp(prefix="cf_fit_")
        try:
            big = os.path.join(tmp, "big.png")
            Image.new("RGB", (2000, 100), "white").save(big)
            self.assertEqual(dr.fit_png_width(big, 1440), (1440, 72))
            with Image.open(big) as im:
                self.assertEqual(im.size, (1440, 72))
            small = os.path.join(tmp, "small.png")
            Image.new("RGB", (100, 50), "white").save(small)
            self.assertEqual(dr.fit_png_width(small, 1440), (100, 50))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class LayoutWarnAndProcessTests(unittest.TestCase):
    """drawio 大图密度告警 + 子进程超时回收整组（防 archify/node/Chrome 孙进程残留）。"""

    def test_drawio_layout_warn_on_many_nodes(self):
        spec = {"nodes": [{"id": "n%d" % i, "label": "N%d" % i} for i in range(13)],
                "groups": [{"id": "g", "label": "层"}]}
        warnings = []
        cf._drawio_layout_warnings(spec, {"width": 1440, "height": 400}, warnings)
        self.assertEqual(len(warnings), 1)
        self.assertIn("自动布局", warnings[0])
        # 9 节点 / 4 分组小图不告警（实测 1440×428 可读）
        small = {"nodes": [{"id": "n%d" % i, "label": "N%d" % i} for i in range(9)],
                 "groups": [{"id": "g%d" % i, "label": "G%d" % i} for i in range(4)]}
        warnings = []
        cf._drawio_layout_warnings(small, {"width": 1440, "height": 428}, warnings)
        self.assertEqual(warnings, [])
        # 11 节点且过扁（宽高比 ≥3.2）也告警
        wide = {"nodes": [{"id": "n%d" % i, "label": "N%d" % i} for i in range(11)]}
        warnings = []
        cf._drawio_layout_warnings(wide, {"width": 1440, "height": 380}, warnings)
        self.assertEqual(len(warnings), 1)
        # --from 源码建图（spec 为 None）不告警
        warnings = []
        cf._drawio_layout_warnings(None, {"width": 1440, "height": 36}, warnings)
        self.assertEqual(warnings, [])

    def test_run_cmd_normal_returns_completed(self):
        proc = dr.run_cmd([sys.executable, "-c", "print('ok')"], timeout=10)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), "ok")

    def test_run_cmd_kills_process_group_on_timeout(self):
        import time
        tmp = tempfile.mkdtemp(prefix="cf_pg_")
        try:
            pidfile = os.path.join(tmp, "child.pid")
            code = (
                "import subprocess,sys,time\n"
                "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'])\n"
                "open(sys.argv[1],'w').write(str(p.pid))\n"
                "time.sleep(30)\n"
            )
            with self.assertRaises(dr.subprocess.TimeoutExpired):
                dr.run_cmd([sys.executable, "-c", code, pidfile], timeout=1.0)
            with open(pidfile, encoding="utf-8") as f:
                child = int(f.read().strip())
            deadline = time.time() + 3
            alive = True
            while time.time() < deadline:
                try:
                    os.kill(child, 0)
                except ProcessLookupError:
                    alive = False
                    break
                time.sleep(0.1)
            self.assertFalse(alive, "超时后孙进程仍存活：未清理整个进程组")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_archify_timeout_default_and_env_override(self):
        self.assertGreaterEqual(dr.ARCHIFY_TIMEOUT, 60)
        self.assertEqual(dr._env_timeout("ANKI_ARCHIFY_TIMEOUT_TEST_NOPE", 90), 90)
        with mock.patch.dict(os.environ, {"ANKI_ARCHIFY_TIMEOUT_TEST_NOPE": "123"}):
            self.assertEqual(dr._env_timeout("ANKI_ARCHIFY_TIMEOUT_TEST_NOPE", 90), 123)
        with mock.patch.dict(os.environ, {"ANKI_ARCHIFY_TIMEOUT_TEST_NOPE": "abc"}):
            self.assertEqual(dr._env_timeout("ANKI_ARCHIFY_TIMEOUT_TEST_NOPE", 90), 90)


class RealRenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cf_real_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _figure(self, png):
        with open(os.path.splitext(png)[0] + ".figure.json", encoding="utf-8") as f:
            return json.load(f)

    @unittest.skipUnless(HAS_DRAWIO, "需要 drawio-skill + draw.io CLI")
    def test_drawio_design_render_validate_and_keep(self):
        png = os.path.join(self.tmp, "设计.png")
        rc, out, err = run_cli(["render", "--type", "architecture", "--spec", DESIGN_SPEC, "--out", png])
        self.assertEqual(rc, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["tool"], "drawio")
        self.assertEqual(rep["status"], "rendered")
        self.assertTrue(os.path.isfile(png))
        stem = os.path.splitext(png)[0]
        self.assertTrue(os.path.isfile(stem + ".drawio"))
        self.assertTrue(os.path.isfile(stem + ".ir.json"))
        fig = self._figure(png)
        self.assertEqual(fig["validation"]["errors"], 0)
        self.assertGreater(fig["size"]["w"], 0)
        with open(stem + ".ir.json", encoding="utf-8") as f:
            ir = json.load(f)
        self.assertEqual(ir["nodes"][0]["group"], "接入层")
        # 同指纹再跑 → keep（不重复导出）
        rc2, out2, err2 = run_cli(["render", "--type", "architecture", "--spec", DESIGN_SPEC, "--out", png])
        self.assertEqual(rc2, 0, err2)
        self.assertEqual(json.loads(out2)["status"], "keep")
        # --force → 重渲
        rc3, out3, err3 = run_cli(["render", "--type", "architecture", "--spec", DESIGN_SPEC, "--out", png, "--force"])
        self.assertEqual(rc3, 0, err3)
        self.assertEqual(json.loads(out3)["status"], "rendered")

    @unittest.skipUnless(HAS_DRAWIO, "需要 drawio-skill + draw.io CLI")
    def test_drawio_ir_spec_render(self):
        png = os.path.join(self.tmp, "ir.png")
        rc, out, err = run_cli(["render", "--type", "architecture", "--spec", IR_SPEC, "--out", png])
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["tool"], "drawio")
        self.assertTrue(os.path.isfile(png))

    @unittest.skipUnless(HAS_ARCHIFY, "需要 archify + node + Chrome")
    def test_archify_workflow_render(self):
        png = os.path.join(self.tmp, "流程.png")
        rc, out, err = run_cli(["render", "--type", "workflow", "--spec", WORKFLOW_SPEC, "--out", png])
        self.assertEqual(rc, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["tool"], "archify")
        self.assertTrue(os.path.isfile(png))
        fig = self._figure(png)
        self.assertTrue(fig["validation"]["ok"])
        self.assertGreater(fig["size"]["w"], 400)
        with open(os.path.join(self.tmp, "流程.archify", "candidate.json"), encoding="utf-8") as f:
            cand = json.load(f)
        self.assertEqual(cand["meta"]["legend"], {"mode": "hidden"})

    @unittest.skipUnless(HAS_ARCHIFY, "需要 archify + node")
    def test_archify_validate_rejects_bad_candidate(self):
        bad = os.path.join(self.tmp, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"schema_version": 1, "diagram_type": "workflow", "meta": {"title": "空"}, "nodes": []}, f)
        with self.assertRaises(RuntimeError) as ctx:
            dr.archify_validate("workflow", bad)
        self.assertIn("archify_invalid", str(ctx.exception))
        self.assertIn("required property", str(ctx.exception))

    @unittest.skipUnless(HAS_DOT, "需要 graphviz dot")
    def test_graphviz_flow_render(self):
        png = os.path.join(self.tmp, "流程gv.png")
        rc, out, err = run_cli(["render", "--type", "workflow", "--spec", FLOW_SPEC, "--out", png])
        self.assertEqual(rc, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["tool"], "graphviz")
        self.assertTrue(os.path.isfile(png))
        self.assertTrue(os.path.isfile(os.path.splitext(png)[0] + ".diagram.json"))
        fig = self._figure(png)
        self.assertEqual(fig["tool"], "graphviz")
        self.assertNotIn("..", fig["source"]["dot"])  # 路径已归一，不带 ../..

    @unittest.skipUnless(HAS_DOT, "需要 graphviz dot")
    def test_graphviz_render_with_attach(self):
        cards = os.path.join(self.tmp, "gen", "cards.json")
        os.makedirs(os.path.dirname(cards), exist_ok=True)
        make_cards(cards, 5)
        png = os.path.join(self.tmp, "gen", "图.png")
        rc, out, err = run_cli(["render", "--type", "workflow", "--spec", FLOW_SPEC, "--out", png,
                                "--attach", cards, "--cards", "1,2", "--caption", "看登录校验分支"])
        self.assertEqual(rc, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["attach"]["attached"], 2)
        with open(cards, encoding="utf-8") as f:
            cards_data = json.load(f)["cards"]
        self.assertEqual(cards_data[0]["image"], "图.png")
        self.assertEqual(cards_data[0]["image_origin"], "code")
        self.assertEqual(cards_data[1]["image_caption"], "代码图：看登录校验分支")
        self.assertEqual(self._figure(png)["attached_cards"], [1, 2])


if __name__ == "__main__":
    unittest.main()