# -*- coding: utf-8 -*-
"""Anki 库维护脚本（anki_optimize / slim_notes / slim_phase2）默认 dry-run 安全门禁测试。"""
import contextlib
import hashlib
import io
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import anki_optimize as opt  # noqa: E402
import anki_slim_notes as slim  # noqa: E402
import anki_slim_phase2 as slim2  # noqa: E402


def _quiet(fn, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = fn(*args, **kwargs)
    return rc, out.getvalue()


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _minimal_opt_db(path):
    conn = sqlite3.connect(str(path))
    conn.execute("create table revlog (id integer)")
    conn.execute("insert into revlog (id) values (1000), (2000), (99999999999999)")
    conn.execute("create table notetypes (id integer, name text)")
    conn.executemany("insert into notetypes values (?, ?)", [(1, "A"), (2, "A"), (3, "B")])
    conn.commit()
    conn.close()
    return Path(path)


class OptimizeDryRunTests(unittest.TestCase):
    def test_compress_without_yes_defaults_to_dry_run_and_never_closes_or_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = _minimal_opt_db(Path(tmp) / "c.anki2")
            before = _sha(db)
            with mock.patch.object(opt, "build_report", return_value={"db_size": 1}), \
                    mock.patch.object(opt, "print_report", return_value=None), \
                    mock.patch.object(opt, "close_anki", side_effect=AssertionError("dry-run 不得关 Anki")), \
                    mock.patch.object(opt, "fold_wal", side_effect=AssertionError("dry-run 不得 fold_wal")):
                rc, out = _quiet(opt.main, ["--compress", "--collection", str(db), "--merge-models"])
            self.assertEqual(rc, 0)
            self.assertEqual(_sha(db), before)
            self.assertIn("dry-run", out)
            self.assertIn("1 组", out)  # notetypes 中仅 A 重名（2 个），B 不重名 → 1 组

    def test_compress_dry_run_flag_with_yes_still_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = _minimal_opt_db(Path(tmp) / "c.anki2")
            before = _sha(db)
            with mock.patch.object(opt, "build_report", return_value={}), \
                    mock.patch.object(opt, "print_report", return_value=None), \
                    mock.patch.object(opt, "close_anki", side_effect=AssertionError("不得关 Anki")):
                rc, _ = _quiet(opt.main, ["--compress", "--yes", "--dry-run", "--collection", str(db)])
            self.assertEqual(rc, 0)
            self.assertEqual(_sha(db), before)

    def test_compress_with_yes_on_non_real_copy_executes_write_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = _minimal_opt_db(Path(tmp) / "copy.anki2")
            fake_res = {"before": db.stat().st_size, "after": db.stat().st_size, "backup": "/tmp/bak"}
            with mock.patch.object(opt, "build_report", return_value={}), \
                    mock.patch.object(opt, "print_report", return_value=None), \
                    mock.patch.object(opt, "compress", return_value=fake_res) as comp:
                rc, _ = _quiet(opt.main, ["--compress", "--yes", "--collection", str(db), "--no-reopen"])
            self.assertEqual(rc, 0)
            self.assertEqual(comp.call_count, 1)
            self.assertFalse(comp.call_args.kwargs["dry_run"])

    def test_dedupe_style_and_media_default_preview_without_yes(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = _minimal_opt_db(Path(tmp) / "c.anki2")
            plan = [{"notes": 5, "rest": ["B"], "samples": ["A"], "zooms": ["100%"]}]
            with mock.patch.object(opt, "preview_style_plan", return_value=(plan, {"before": 2, "after": 1})), \
                    mock.patch.object(opt, "run_style_merge", side_effect=AssertionError("不得写库")), \
                    mock.patch.object(opt, "close_anki", side_effect=AssertionError("不得关 Anki")):
                rc, out = _quiet(opt.main, ["--dedupe-styles", "--collection", str(db)])
            self.assertEqual(rc, 0)
            self.assertIn("默认演练模式", out)

            media_info = {"dup_groups": [{"files": ["a.png", "b.png"]}]}
            with mock.patch.object(opt, "preview_media", return_value=media_info), \
                    mock.patch.object(opt, "print_media_report", return_value=None), \
                    mock.patch.object(opt, "run_media_dedupe", side_effect=AssertionError("不得写库")), \
                    mock.patch.object(opt, "close_anki", side_effect=AssertionError("不得关 Anki")):
                rc, out = _quiet(opt.main, ["--dedupe-media", "--collection", str(db)])
            self.assertEqual(rc, 0)
            self.assertIn("默认演练模式", out)


class SlimDryRunTests(unittest.TestCase):
    def _make_target(self, tmp, name):
        db = Path(tmp) / name
        conn = sqlite3.connect(str(db))
        conn.execute("create table t (x integer)")
        conn.commit()
        conn.close()
        return db

    def test_slim_notes_dry_run_snapshots_and_cleans_workdir_without_closing_anki(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = self._make_target(tmp, "n1.anki2")
            before = _sha(db)
            captured = {}
            real_snap = slim.make_snapshot

            def spy_snap(src, workdir):
                captured["workdir"] = workdir
                return real_snap(src, workdir)

            with mock.patch.object(slim, "DB_PATH", str(db)), \
                    mock.patch.object(slim, "make_snapshot", side_effect=spy_snap), \
                    mock.patch.object(slim, "build_plan", return_value=[]), \
                    mock.patch.object(slim, "print_plan", return_value=None), \
                    mock.patch.object(slim, "run_apply", side_effect=AssertionError("dry-run 不得改库")), \
                    mock.patch.object(slim, "close_anki", side_effect=AssertionError("dry-run 不得关 Anki")):
                rc, _ = _quiet(slim.main, ["--collection", str(db)])
            self.assertEqual(rc, 0)
            self.assertEqual(_sha(db), before)
            self.assertIn("workdir", captured)
            self.assertFalse(Path(captured["workdir"]).exists(), "dry-run 临时快照目录用完后应清理")

    def test_slim_phase2_dry_run_snapshots_and_cleans_workdir_without_closing_anki(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = self._make_target(tmp, "p2.anki2")
            before = _sha(db)
            captured = {}
            real_snap = slim2.make_snapshot

            def spy_snap(src, workdir):
                captured["workdir"] = workdir
                return real_snap(src, workdir)

            with mock.patch.object(slim2, "DB_PATH", str(db)), \
                    mock.patch.object(slim2, "make_snapshot", side_effect=spy_snap), \
                    mock.patch.object(slim2, "build_plan2", return_value=[]), \
                    mock.patch.object(slim2, "collect", return_value=({}, {})), \
                    mock.patch.object(slim2, "print_plans", return_value=None), \
                    mock.patch.object(slim2, "run_apply", side_effect=AssertionError("dry-run 不得改库")), \
                    mock.patch.object(slim2, "close_anki", side_effect=AssertionError("dry-run 不得关 Anki")):
                rc, _ = _quiet(slim2.main, ["--collection", str(db)])
            self.assertEqual(rc, 0)
            self.assertEqual(_sha(db), before)
            self.assertFalse(Path(captured["workdir"]).exists())


if __name__ == "__main__":
    unittest.main()
