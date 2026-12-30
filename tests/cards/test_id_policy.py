#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P1-3 统一 ID 策略（id_policy / id_alloc / plan_cards merge / code_scan）回归测试。"""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1]
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

import id_alloc     # noqa: E402
import id_policy    # noqa: E402
import plan_cards   # noqa: E402
import code_scan    # noqa: E402

PY = sys.executable


class FakeResp:
    def __init__(self, obj):
        self._b = json.dumps(obj).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make_anki_opener(decks=None, models=None, seen_actions=None):
    def opener(req, timeout=None):
        body = json.loads(req.data.decode("utf-8"))
        if seen_actions is not None:
            seen_actions.append(body["action"])
        if body["action"] == "deckNamesAndIds":
            return FakeResp({"result": decks or {}, "error": None})
        if body["action"] == "modelNamesAndIds":
            return FakeResp({"result": models or {}, "error": None})
        raise AssertionError("禁止的 AnkiConnect 动作: %s" % body["action"])
    return opener


def write_fixture(tmp):
    out = Path(tmp) / "topics" / "专题甲"
    (out / "ingest").mkdir(parents=True)
    chunks = {"files": [{"rel": "a.md", "status": "ok"}],
              "chunks": [{"id": "DOC-0001", "rel": "a.md", "heading": ["第一章 基础"],
                          "text": "缓存穿透是指查询不存在的数据。", "chars": 20},
                         {"id": "DOC-0002", "rel": "a.md", "heading": ["第二章 进阶"],
                          "text": "布隆过滤器可以提前拦截不存在的键。", "chars": 20}]}
    (out / "ingest/chunks.json").write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
    atoms = {"atoms": [
        {"point_id": "p1", "chunk_id": "DOC-0001", "type": "qa", "category": "缓存",
         "front": "什么是缓存穿透？", "back": "<ul><li>查询不存在的数据导致打到数据库</li></ul>"},
        {"point_id": "p2", "chunk_id": "DOC-0002", "type": "qa", "category": "缓存",
         "front": "布隆过滤器有什么作用？", "back": "<ul><li>提前拦截不存在的键</li></ul>"},
    ]}
    (out / "plan").mkdir(parents=True, exist_ok=True)
    (out / "plan/part-01.json").write_text(json.dumps(atoms, ensure_ascii=False), encoding="utf-8")
    return out


class IdPolicyResolveTests(unittest.TestCase):
    def test_default_merge_no_hardcoded_deck_201_and_shared_models_kept(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"ANKI_ID_POLICY_OFFLINE": "1"}):
            out = write_fixture(tmp)
            with redirect_stdout(io.StringIO()), mock.patch.object(sys, "stderr", new=io.StringIO()):
                plan_cards.main([
                    "merge", "--chunks", str(out / "ingest/chunks.json"),
                    "--atoms", str(out / "plan/part-01.json"),
                    "--out", str(out), "--deck", "缓存与检索", "--notes", "none",
                ])
            cfg = json.loads((out / "gen/cards.json").read_text(encoding="utf-8"))
            self.assertNotEqual(cfg["deck_id"], 1800000000201)
            self.assertEqual(cfg["deck_id"] % 100, 1)
            self.assertEqual(cfg["model"]["id"], 1800000000200)
            self.assertEqual(cfg["cloze_model"]["id"], 1800000000202)

    def test_rerun_without_ids_reuses_ledger_deck_and_model_ids(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"ANKI_ID_POLICY_OFFLINE": "1"}):
            out = write_fixture(tmp)
            (out / "gen").mkdir(parents=True)
            (out / "gen/deck.json").write_text(json.dumps({
                "deck_id": 1800000000501, "model_id": 1800000000991, "cloze_model_id": 1800000000993
            }), encoding="utf-8")
            with redirect_stdout(io.StringIO()), mock.patch.object(sys, "stderr", new=io.StringIO()):
                plan_cards.main([
                    "merge", "--chunks", str(out / "ingest/chunks.json"),
                    "--atoms", str(out / "plan/part-01.json"),
                    "--out", str(out), "--deck", "缓存与检索", "--notes", "none",
                ])
            cfg = json.loads((out / "gen/cards.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["deck_id"], 1800000000501)
            self.assertEqual(cfg["model"]["id"], 1800000000991)
            self.assertEqual(cfg["cloze_model"]["id"], 1800000000993)

    def test_explicit_deck_id_wins_over_ledger(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"ANKI_ID_POLICY_OFFLINE": "1"}):
            out = write_fixture(tmp)
            (out / "gen").mkdir(parents=True)
            (out / "gen/deck.json").write_text(json.dumps({"deck_id": 1800000000501}), encoding="utf-8")
            r = id_policy.resolve_merge_ids(explicit_deck_id=1800000000701, out_dir=str(out), include_anki=False)
            self.assertEqual(r["deck_id"], 1800000000701)
            self.assertEqual(r["deck_id_source"], "explicit")

    def test_allocation_avoids_sibling_local_cards_json(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"ANKI_ID_POLICY_OFFLINE": "1"}):
            out = write_fixture(tmp)
            sibling = Path(tmp) / "topics" / "专题乙" / "gen"
            sibling.mkdir(parents=True)
            (sibling / "cards.json").write_text(json.dumps({
                "deck": "乙", "deck_id": 1800000000001, "decks": [{"id": 1800000000101, "name": "乙::01"}]
            }), encoding="utf-8")
            r = id_policy.resolve_merge_ids(out_dir=str(out), include_anki=False)
            self.assertEqual(r["deck_id_source"], "allocated")
            self.assertNotIn(r["deck_id"], {1800000000001, 1800000000101, 1800000000201})
            # 兄弟占用 0001 与 0101 后顺延到 0201 段（注意 0201 段若空闲合法，只要不是被占用的号）
            for used in (1800000000001, 1800000000101):
                self.assertNotEqual(r["deck_id"], used)

    def test_anki_model_id_collision_avoided_and_only_read_actions_called(self):
        actions = []
        opener = make_anki_opener(
            decks={"已有牌组": 1800000000001},
            models={"别家模型": 1800000000201, "共用问答": 1800000000200},
            seen_actions=actions,
        )
        with mock.patch.dict(os.environ, {"ANKI_ID_POLICY_OFFLINE": ""}):
            info = id_policy.query_anki_ids(url="http://127.0.0.1:8765", timeout=0.5, urlopen=opener)
        self.assertTrue(info["connected"])
        self.assertEqual(sorted(set(actions)), ["deckNamesAndIds", "modelNamesAndIds"])

        used = id_policy.merge_anki_into_used({}, info)
        parent, child = id_policy.suggest_block(used, 1, id_policy.DEFAULT_PREFIX)
        self.assertNotIn(parent, {1800000000001, 1800000000201, 1800000000200})
        self.assertNotEqual(child, 1800000000201)

    def test_anki_offline_and_disable_env_fallback(self):
        def bad_opener(req, timeout=None):
            raise urllib.error.URLError("connection refused")
        with mock.patch.dict(os.environ, {"ANKI_ID_POLICY_OFFLINE": ""}):
            info = id_policy.query_anki_ids(timeout=0.1, urlopen=bad_opener)
        self.assertFalse(info["connected"])
        self.assertTrue(info["error"])

        with mock.patch.dict(os.environ, {"ANKI_ID_POLICY_OFFLINE": "1"}):
            opener = mock.Mock(side_effect=AssertionError("不应发起网络请求"))
            info2 = id_policy.query_anki_ids(urlopen=opener)
        self.assertTrue(info2["disabled"])
        opener.assert_not_called()


class IdAllocCliAndCodeScanTests(unittest.TestCase):
    def test_id_alloc_base_collision_and_model_id_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gen").mkdir()
            (root / "gen/deck.json").write_text(json.dumps({
                "deck_id": 1800000000301, "subdecks": [{"id": 1800000000401, "name": "X::01"}]
            }), encoding="utf-8")
            r = subprocess.run([PY, str(SCRIPTS / "id_alloc.py"), "--root", str(root),
                                "--no-anki", "--base", "1800000000301"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stderr)
            data = json.loads(r.stdout)
            self.assertFalse(data["ok"])
            self.assertEqual(data["proposed"]["collisions"][0]["id"], 1800000000301)

            # 离线环境下建议出的父 ID 不会撞上本地模型/牌组段
            r2 = subprocess.run([PY, str(SCRIPTS / "id_alloc.py"), "--root", str(root), "--no-anki"],
                                capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0)
            sug = json.loads(r2.stdout)["suggestion"]
            self.assertNotIn(sug["parent_deck_id"], {1800000000301, 1800000000401})

    def test_id_alloc_reports_anki_model_id_collision(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"ANKI_ID_POLICY_OFFLINE": ""}), \
                mock.patch.object(id_policy.urllib.request, "urlopen",
                                  side_effect=make_anki_opener(models={"M": 1800000000501})) , \
                mock.patch.object(sys, "argv", ["id_alloc.py", "--root", tmp, "--base", "1800000000501"]):
            buf = io.StringIO()
            with self.assertRaises(SystemExit) as cm, redirect_stdout(buf):
                id_alloc.main()
            self.assertEqual(cm.exception.code, 1)
            out = json.loads(buf.getvalue())
            self.assertIn("anki:model:M", out["proposed"]["collisions"][0]["used_by"][0])

    def test_code_scan_default_deck_id_is_suggested_not_hardcoded(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"ANKI_ID_POLICY_OFFLINE": "1"}):
            root = Path(tmp) / "proj"
            (root / "src").mkdir(parents=True)
            (root / "src/a.py").write_text("def f():\n    return 1\n" * 30, encoding="utf-8")
            out = root / "anki" / "t" / "gen"
            argv = ["code_scan.py", "--root", str(root), "--out", str(out),
                    "--theme", "t", "--no-profile"]
            with mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
                code_scan.main()
            data = json.loads((out / "code-map.json").read_text(encoding="utf-8"))
            self.assertEqual(data["deck_plan"]["deck_id_source"], "suggested")
            self.assertNotEqual(data["deck_plan"]["deck_id"], 1800000000201)

    def test_model_shared_dead_script_removed_and_alloc_reexports_intact(self):
        self.assertFalse((SCRIPTS / "model_shared.py").exists())
        self.assertIs(id_alloc.walk_ids, id_policy.walk_ids)
        self.assertIs(id_alloc.suggest_block, id_policy.suggest_block)


if __name__ == "__main__":
    unittest.main()
