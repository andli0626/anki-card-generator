# -*- coding: utf-8 -*-
"""anki_repair_v1_templates.py 默认 dry-run 与写前备份安全门禁测试。"""
import contextlib
import hashlib
import io
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import anki_repair_v1_templates as repair  # noqa: E402
from anki_slim_notes import pb_get, pb_replace  # noqa: E402


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _make_db(path, tpl_blob, css_blob):
    conn = sqlite3.connect(str(path))
    conn.executescript("""
        create table templates (ntid integer primary key, config blob, usn integer default 0, mtime_secs integer default 0);
        create table notetypes (id integer primary key, config blob, usn integer default 0, mtime_secs integer default 0);
        create table col (id integer primary key, scm integer, mod integer);
        insert into col (id, scm, mod) values (1, 1000, 1);
    """)
    conn.execute("insert into templates (ntid, config) values (?, ?)", (101, tpl_blob))
    conn.execute("insert into notetypes (id, config) values (?, ?)", (101, css_blob))
    conn.commit()
    conn.close()
    return Path(path)


class RepairV1SafetyTests(unittest.TestCase):
    def _fixture(self, tmp):
        tmp = Path(tmp)
        tpl = pb_replace(pb_replace(b"", 1, b'<div class="oldcls">Q</div>'), 2, b'<div class="oldcls">A</div>')
        css = pb_replace(b"", 3, b".oldcls { color: red; }")
        bak_db = _make_db(tmp / "bak.anki2", tpl, css)
        target_db = _make_db(tmp / "target.anki2", b"bad-envelope-tpl", b"bad-envelope-css")
        plan = types.SimpleNamespace(mid=101, name="测试类型", prefix="",
                                     renames={"oldcls": "newcls"}, base_renames={})
        return bak_db, target_db, plan

    def _quiet(self, fn, *args, **kwargs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = fn(*args, **kwargs)
        return rc

    def test_default_dry_run_never_touches_original_or_closes_anki_even_on_real_db_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            bak_db, target_db, plan = self._fixture(tmp)
            before_sha = _sha(target_db)
            before_mtime = target_db.stat().st_mtime_ns
            with mock.patch.object(repair, "DB_PATH", str(target_db)), \
                    mock.patch.object(repair, "build_plan", return_value=[(plan, [], [], {})]), \
                    mock.patch.object(repair, "close_anki", side_effect=AssertionError("dry-run 不得关 Anki")), \
                    mock.patch.object(repair, "fold_wal", side_effect=AssertionError("dry-run 不得 fold_wal")):
                rc = self._quiet(repair.main, ["--collection", str(target_db), "--backup-db", str(bak_db)])
            self.assertEqual(rc, 0)
            self.assertEqual(_sha(target_db), before_sha, "dry-run 后目标库字节必须完全不变")
            self.assertEqual(target_db.stat().st_mtime_ns, before_mtime)
            self.assertFalse(Path(str(target_db) + "-wal").exists())

    def test_yes_writes_with_pre_backup_and_only_closes_anki_for_real_db(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            bak_db, target_db, plan = self._fixture(tmp)
            bak_root = tmp / "baks"
            with mock.patch.object(repair, "build_plan", return_value=[(plan, [], [], {})]), \
                    mock.patch.object(repair, "close_anki", return_value=(True, "closed")) as close_mock:
                # 1) 非默认库路径：不需要关 Anki，但仍写前备份并写入
                rc = self._quiet(repair.main, ["--collection", str(target_db), "--backup-db", str(bak_db),
                                               "--yes", "--backup-root", str(bak_root)])
                self.assertEqual(rc, 0)
                close_mock.assert_not_called()
                baks = list(bak_root.rglob("collection.anki2"))
                self.assertTrue(baks, "--yes 写库前必须生成全量备份")

                conn = sqlite3.connect(str(target_db))
                nb = conn.execute("select config from templates where ntid=101").fetchone()[0]
                ncss = conn.execute("select config from notetypes where id=101").fetchone()[0]
                scm = conn.execute("select scm from col where id=1").fetchone()[0]
                conn.close()
                self.assertEqual(pb_get(nb, 1), b'<div class="newcls">Q</div>')
                self.assertEqual(pb_get(ncss, 3), b".newcls { color: red; }")
                self.assertGreater(scm, 1000)

            # 2) 目标等于 DB_PATH 时 --yes 会先关 Anki
            (tmp / "case2").mkdir()
            bak2_db, target2_db, plan2 = self._fixture(tmp / "case2")
            with mock.patch.object(repair, "DB_PATH", str(target2_db)), \
                    mock.patch.object(repair, "build_plan", return_value=[(plan2, [], [], {})]), \
                    mock.patch.object(repair, "close_anki", return_value=(True, "closed")) as close2:
                rc = self._quiet(repair.main, ["--collection", str(target2_db), "--backup-db", str(bak2_db),
                                               "--yes", "--backup-root", str(tmp / "baks2")])
                self.assertEqual(rc, 0)
                close2.assert_called_once()

    def test_missing_backup_or_target_returns_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            bak_db, target_db, _ = self._fixture(tmp)
            rc = self._quiet(repair.main, ["--collection", str(target_db), "--backup-db", str(Path(tmp) / "none.anki2")])
            self.assertEqual(rc, 1)
            rc2 = self._quiet(repair.main, ["--collection", str(Path(tmp) / "none2.anki2"), "--backup-db", str(bak_db)])
            self.assertEqual(rc2, 1)


if __name__ == "__main__":
    unittest.main()
