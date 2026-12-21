#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anki_import 自动同步回归：mock AnkiConnect + 临时 SQLite 模拟 collection。"""

import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "..", "scripts"))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import anki_import  # noqa: E402

DECKS = {"父": 1, "父::章一": 2, "父::章二": 3, "其它": 4}


def make_db(path, ls=1700000000000, notes=(), cards=()):
    con = sqlite3.connect(path)
    con.executescript("""
        create table col (ls integer, usn integer);
        create table notes (id integer primary key, usn integer);
        create table cards (id integer primary key, nid integer, did integer);
    """)
    con.execute("insert into col values (?, 0)", (ls,))
    con.executemany("insert into notes values (?, ?)", list(notes))
    con.executemany("insert into cards values (?, ?, ?)", list(cards))
    con.commit()
    con.close()


def do_sync(path):
    con = sqlite3.connect(path)
    con.execute("update notes set usn = 7 where usn = -1")
    con.execute("update col set ls = ?", (1700000099000,))
    con.commit()
    con.close()


class SyncStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "collection.anki2")
        make_db(self.db, notes=[
            (100, -1), (101, -1), (102, 7), (103, -1),
        ], cards=[
            (1, 100, 2), (2, 101, 3), (3, 102, 2), (4, 103, 4),
        ])

    def tearDown(self):
        self.tmp.cleanup()

    def test_parent_deck_includes_subdecks_and_excludes_others(self):
        with mock.patch.object(anki_import, "call", return_value=DECKS):
            state = anki_import.read_sync_state("父", self.db)
        self.assertEqual(state["pending_notes"], 2)
        self.assertEqual(state["last_sync_ms"], 1700000000000)
        self.assertIsNotNone(state["last_sync"])

    def test_collection_wide_counts_all_pending_notes(self):
        state = anki_import.read_sync_state(None, self.db)
        self.assertEqual(state["pending_notes"], 3)

    def test_unknown_deck_reports_error(self):
        with mock.patch.object(anki_import, "call", return_value=DECKS):
            state = anki_import.read_sync_state("不存在", self.db)
        self.assertIn("找不到牌组", state["error"])

    def test_missing_db_reports_error(self):
        state = anki_import.read_sync_state(None, os.path.join(self.tmp.name, "nope.anki2"))
        self.assertIn("找不到 collection.anki2", state["error"])

    def test_reads_live_wal_changes_while_connection_open(self):
        path = os.path.join(self.tmp.name, "wal.anki2")
        writer = sqlite3.connect(path)
        try:
            writer.execute("pragma journal_mode=wal")
            writer.executescript("""
                create table col (ls integer, usn integer);
                create table notes (id integer primary key, usn integer);
                insert into col values (1700000000000, 0);
                insert into notes values (1, -1);
            """)
            writer.commit()
            self.assertEqual(anki_import.read_sync_state(None, path)["pending_notes"], 1)
            writer.execute("update notes set usn = 9 where id = 1")
            writer.commit()
            self.assertEqual(anki_import.read_sync_state(None, path)["pending_notes"], 0)
        finally:
            writer.close()

    def test_profile_db_path_from_media_dir(self):
        media = os.path.join(self.tmp.name, "collection.media")
        with mock.patch.object(anki_import, "call", return_value=media):
            self.assertEqual(anki_import.profile_db_path(), self.db)


class SyncServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "collection.anki2")
        make_db(self.db, notes=[(100, -1), (101, -1), (102, 7)],
                cards=[(1, 100, 2), (2, 101, 3), (3, 102, 4)])
        self.actions = []

    def tearDown(self):
        self.tmp.cleanup()

    def fake_call(self, action, timeout=30, **params):
        self.actions.append(action)
        if action == "deckNamesAndIds":
            return DECKS
        if action == "sync":
            do_sync(self.db)
            return None
        raise AssertionError("unexpected action: %s" % action)

    def test_success_requires_pending_notes_zero(self):
        with mock.patch.object(anki_import, "call", side_effect=self.fake_call):
            out = anki_import.sync_server("父", db_path=self.db)
        self.assertTrue(out["ok"])
        self.assertTrue(out["synced"])
        self.assertTrue(out["verified"])
        self.assertEqual(out["before"]["pending_notes"], 2)
        self.assertEqual(out["after"]["pending_notes"], 0)
        self.assertIn("sync", self.actions)

    def test_sync_returns_but_notes_still_pending_is_failure(self):
        def stale_call(action, timeout=30, **params):
            self.actions.append(action)
            if action == "deckNamesAndIds":
                return DECKS
            if action == "sync":
                return None  # 模拟「调用成功但服务端没收到」
            raise AssertionError(action)

        with mock.patch.object(anki_import, "call", side_effect=stale_call):
            out = anki_import.sync_server("父", db_path=self.db)
        self.assertFalse(out["ok"])
        self.assertFalse(out["verified"])
        self.assertTrue(out["problems"])
        self.assertIn("usn=-1", out["problems"][0])

    def test_auth_error_has_actionable_hint(self):
        def failing_call(action, timeout=30, **params):
            self.actions.append(action)
            if action == "sync":
                raise RuntimeError("sync: authenticationRequired: sync: auth not configured")
            raise AssertionError(action)

        with mock.patch.object(anki_import, "call", side_effect=failing_call):
            out = anki_import.sync_server(None, db_path=self.db)
        self.assertFalse(out["ok"])
        self.assertFalse(out["synced"])
        self.assertIn("登录", out["hint"])
        self.assertIn("sync", self.actions)

    def test_dry_run_does_not_invoke_sync(self):
        with mock.patch.object(anki_import, "call", side_effect=self.fake_call):
            out = anki_import.sync_server("父", dry_run=True, db_path=self.db)
        self.assertTrue(out["ok"])
        self.assertTrue(out["dry_run"])
        self.assertTrue(out["would_sync"])
        self.assertEqual(out["before"]["pending_notes"], 2)
        self.assertNotIn("sync", self.actions)

    def test_error_hints(self):
        cases = {
            "collection file too large": "300MB",
            "请使用检查数据库功能，然后再同步": "检查数据库",
            "Anki requires a full sync": "全量同步",
            "timed out": "超时",
            "some network error": "检查网络",
        }
        for message, expected in cases.items():
            self.assertIn(expected, anki_import.sync_error_hint(message), message)


class SyncCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "collection.anki2")
        make_db(self.db, notes=[(100, -1)], cards=[(1, 100, 2)])
        self.actions = []
        self.apkg = os.path.join(self.tmp.name, "demo.apkg")
        with open(self.apkg, "w", encoding="utf-8") as f:
            f.write("dummy")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv, fake_call):
        buf = io.StringIO()
        with mock.patch.object(sys, "argv", ["anki_import.py"] + argv), \
                mock.patch.object(anki_import, "call", side_effect=fake_call), \
                mock.patch.object(anki_import, "ping", return_value={"ok": True}), \
                mock.patch.object(anki_import, "profile_db_path", return_value=self.db), \
                mock.patch.object(anki_import, "verify_apkg") as vp, \
                mock.patch.object(anki_import, "verify", return_value={"deck_total": 1}), \
                mock.patch.object(anki_import, "content_check", return_value={"ok": True}), \
                contextlib.redirect_stdout(buf):
            vp.verify.return_value = {"ok": True, "problems": []}
            with self.assertRaises(SystemExit) as cm:
                anki_import.main()
        return cm.exception.code, json.loads(buf.getvalue())

    def test_sync_only_success_exit_0(self):
        def fake_call(action, timeout=30, **params):
            self.actions.append(action)
            if action == "deckNamesAndIds":
                return DECKS
            if action == "sync":
                do_sync(self.db)
                return None
            raise AssertionError(action)

        code, out = self.run_cli(["--sync-only", "--deck", "父"], fake_call)
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertIn("sync", self.actions)

    def test_sync_only_failure_exit_6(self):
        def fake_call(action, timeout=30, **params):
            self.actions.append(action)
            if action == "deckNamesAndIds":
                return DECKS
            if action == "sync":
                raise RuntimeError("sync: auth not configured")
            raise AssertionError(action)

        code, out = self.run_cli(["--sync-only", "--deck", "父"], fake_call)
        self.assertEqual(code, 6)
        self.assertFalse(out["ok"])
        self.assertIn("hint", out)

    def test_import_auto_syncs_by_default(self):
        def fake_call(action, timeout=30, **params):
            self.actions.append(action)
            if action == "importPackage":
                return True
            if action == "deckNamesAndIds":
                return DECKS
            if action == "sync":
                do_sync(self.db)
                return None
            raise AssertionError(action)

        code, out = self.run_cli(["--import", self.apkg, "--deck", "父"], fake_call)
        self.assertEqual(code, 0, out)
        self.assertTrue(out["sync"]["ok"])
        self.assertIn("sync", self.actions)

    def test_import_no_sync_skips_sync(self):
        def fake_call(action, timeout=30, **params):
            self.actions.append(action)
            if action == "importPackage":
                return True
            raise AssertionError("unexpected action: %s" % action)

        code, out = self.run_cli(["--import", self.apkg, "--deck", "父", "--no-sync"], fake_call)
        self.assertEqual(code, 0, out)
        self.assertTrue(out["sync"]["skipped"])
        self.assertNotIn("sync", self.actions)


if __name__ == "__main__":
    unittest.main()