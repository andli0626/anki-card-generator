# -*- coding: utf-8 -*-
"""update_skill.py 安全自更新器单元测试（全离线：mock 网络/git，真实文件系统验证 staging/快照/回滚）。"""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import update_skill as U  # noqa: E402


def _build_zip(path, files, top_dir=None):
    path = Path(path)
    with zipfile.ZipFile(str(path), "w", compression=zipfile.ZIP_DEFLATED) as z:
        for rel, content in files.items():
            arc = (top_dir + "/" + rel) if top_dir else rel
            z.writestr(arc, content)
    return path


def _pkg_files(ver="1.1.0", extra=None):
    files = {
        "VERSION": ver + "\n",
        "SKILL.md": "# skill v%s\n" % ver,
        "config.json": '{"repo_default": true}\n',
        "scripts/new_in_pkg.py": "VALUE = 1\n",
    }
    if extra:
        files.update(extra)
    return files


class PickReleaseTests(unittest.TestCase):
    def test_prefers_named_zip_and_extracts_sha256_digest(self):
        sha = "a" * 64
        payload = {
            "tag_name": "v1.2.3", "html_url": "https://github.com/x/y/releases/tag/v1.2.3",
            "assets": [
                {"name": "other.zip", "browser_download_url": "https://dl/other.zip"},
                {"name": "anki-card-generator-v1.2.3.zip",
                 "browser_download_url": "https://dl/anki.zip", "size": 12345,
                 "digest": "sha256:" + sha},
            ],
        }
        with mock.patch.object(U, "http_json", return_value=payload):
            rel = U.pick_release("andli0626/anki-card-generator", "stable", None)
        self.assertEqual(rel["version"], "1.2.3")
        self.assertEqual(rel["zip_name"], "anki-card-generator-v1.2.3.zip")
        self.assertEqual(rel["digest"], sha)
        self.assertFalse(rel["source_zip"])

    def test_source_zip_fallback_has_no_digest(self):
        payload = {"tag_name": "v1.2.3", "assets": [],
                   "zipball_url": "https://api.github.com/repos/x/y/zipball/v1.2.3"}
        with mock.patch.object(U, "http_json", return_value=payload):
            rel = U.pick_release("x/y")
        self.assertTrue(rel["source_zip"])
        self.assertIsNone(rel["digest"])


class ExtractZipTests(unittest.TestCase):
    def test_rejects_zip_slip_and_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            bad = _build_zip(tmp / "bad.zip", {"../escape.txt": "x"}, top_dir="pkg")
            with self.assertRaises(U.UpdateError):
                U.extract_zip(bad, tmp / "out")
            self.assertFalse((tmp / "escape.txt").exists())

            corrupt = tmp / "corrupt.zip"
            corrupt.write_bytes(b"not a zip")
            with self.assertRaises(zipfile.BadZipFile):
                # zipfile.BadZipFile 在打开时抛出，main 层负责兜底为非 0
                with zipfile.ZipFile(str(corrupt)):
                    pass

    def test_main_handles_bad_zip_with_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            dest = tmp / "dest"
            dest.mkdir()
            (dest / "VERSION").write_text("1.0.0\n")
            (dest / "SKILL.md").write_text("old")
            bad_zip = tmp / "corrupt.zip"
            bad_zip.write_bytes(b"not-a-zip-bytes-at-all")
            rel = {"tag": "v1.1.0", "version": "1.1.0", "zip_url": "https://x/z.zip",
                   "zip_name": "pkg.zip", "html_url": "", "digest": None, "size": None, "source_zip": False}
            out = io.StringIO()
            with mock.patch.object(U, "pick_release", return_value=rel), \
                    mock.patch.object(U, "download", side_effect=lambda url, p, t: Path(p).write_bytes(bad_zip.read_bytes()) or 24):
                with redirect_stdout(out):
                    rc = U.main(["--dir", str(dest), "--json"])
            self.assertEqual(rc, 2)
            self.assertEqual(json.loads(out.getvalue())["status"], "error")
            self.assertEqual((dest / "VERSION").read_text(), "1.0.0\n")


class ReleaseUpdateFlowTests(unittest.TestCase):
    def _setup_dest(self, tmp, ver="1.0.0"):
        dest = Path(tmp) / "dest"
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "VERSION").write_text(ver + "\n", encoding="utf-8")
        (dest / "SKILL.md").write_text("old skill %s" % ver, encoding="utf-8")
        (dest / "config.json").write_text('{"user_style": "custom"}', encoding="utf-8")
        (dest / ".task/twitter").mkdir(parents=True)
        (dest / ".task/twitter/keep.md").write_text("用户专题产物", encoding="utf-8")
        (dest / "scripts").mkdir(exist_ok=True)
        (dest / "scripts/user_own.py").write_text("# mine\n", encoding="utf-8")
        return dest

    def _run_update(self, dest, ver="1.1.0", files=None, digest=True, extra_args=None):
        tmp = Path(dest).parent
        zp = _build_zip(tmp / ("pkg-%s.zip" % ver), files or _pkg_files(ver))
        sha = U.sha256_file(zp)
        rel = {"tag": "v" + ver, "version": ver, "zip_url": "https://dl/pkg.zip",
               "zip_name": zp.name, "html_url": "https://example/r", "digest": sha if digest else None,
               "size": zp.stat().st_size, "source_zip": False}

        def fake_download(url, out_p, token=None):
            Path(out_p).write_bytes(zp.read_bytes())
            return len(zp.read_bytes())

        out = io.StringIO()
        argv = ["--dir", str(dest), "--json"] + list(extra_args or [])
        with mock.patch.object(U, "pick_release", return_value=rel), \
                mock.patch.object(U, "download", side_effect=fake_download):
            with redirect_stdout(out):
                rc = U.main(argv)
        return rc, json.loads(out.getvalue())

    def test_success_preserves_config_user_files_and_keeps_backup_external(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            dest = self._setup_dest(tmp)
            rc, res = self._run_update(dest, extra_args=["--force"])  # 用 force 验证幂等同版语义之外，先用 1.1.0
            self.assertEqual(rc, 0, res)
            self.assertEqual(res["status"], "updated")
            self.assertEqual(res["version"], "1.1.0")
            self.assertEqual((dest / "VERSION").read_text(), "1.1.0\n")
            self.assertEqual(json.loads((dest / "config.json").read_text()), {"user_style": "custom"})
            self.assertEqual((dest / ".task/twitter/keep.md").read_text(), "用户专题产物")
            self.assertEqual((dest / "scripts/user_own.py").read_text(), "# mine\n")
            self.assertTrue((dest / "scripts/new_in_pkg.py").is_file())

            # 备份在外部兄弟目录，dest 内不产生 .update-backup，也不残留 staging 工作目录
            bak_root = tmp / ".anki-card-generator-backups"
            self.assertTrue(bak_root.is_dir())
            self.assertFalse((dest / ".update-backup").exists())
            self.assertFalse(list(tmp.glob(".anki-skill-update-*")))
            self.assertEqual(Path(res["backup"]).resolve().parent, bak_root.resolve())

    def test_sha256_mismatch_hard_aborts_zero_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)
            zp = _build_zip(Path(tmp) / "p.zip", _pkg_files("1.1.0"))
            rel = {"tag": "v1.1.0", "version": "1.1.0", "zip_url": "https://dl/p.zip",
                   "zip_name": "p.zip", "html_url": "", "digest": "0" * 64, "size": None, "source_zip": False}

            def fake_download(url, out_p, token=None):
                data = zp.read_bytes()
                Path(out_p).write_bytes(data)
                return len(data)

            out = io.StringIO()
            with mock.patch.object(U, "pick_release", return_value=rel), \
                    mock.patch.object(U, "download", side_effect=fake_download):
                with redirect_stdout(out):
                    rc = U.main(["--dir", str(dest), "--json"])
            self.assertEqual(rc, 2)
            self.assertIn("sha256", json.loads(out.getvalue())["error"])
            self.assertEqual((dest / "VERSION").read_text(), "1.0.0\n")
            self.assertFalse((dest / "scripts/new_in_pkg.py").exists())
            self.assertFalse((Path(tmp) / ".anki-card-generator-backups").exists())

    def test_version_mismatch_missing_version_or_skill_or_syntax_error_aborts(self):
        cases = [
            ("bad version", _pkg_files("9.9.9"), "VERSION"),
            ("missing VERSION", {k: v for k, v in _pkg_files("1.1.0").items() if k != "VERSION"}, "VERSION"),
            ("missing SKILL.md", {k: v for k, v in _pkg_files("1.1.0").items() if k != "SKILL.md"}, "SKILL.md"),
            ("syntax error", _pkg_files("1.1.0", {"scripts/broken.py": "def f(:\n"}), "语法"),
        ]
        for label, files, needle in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                dest = self._setup_dest(tmp)
                rc, res = self._run_update(dest, files=files)
                self.assertEqual(rc, 2, res)
                self.assertEqual(res["status"], "error")
                self.assertIn(needle, res["error"])
                self.assertEqual((dest / "VERSION").read_text(), "1.0.0\n")
                self.assertFalse((dest / "scripts/new_in_pkg.py").exists())

    def test_rollback_exact_removes_created_files_and_restores_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)
            rc, res = self._run_update(dest)
            self.assertEqual(rc, 0)
            self.assertTrue((dest / "scripts/new_in_pkg.py").is_file())

            out = io.StringIO()
            with redirect_stdout(out):
                rc_rb = U.main(["--dir", str(dest), "--rollback", "--json"])
            self.assertEqual(rc_rb, 0, out.getvalue())
            rb_json = json.loads(out.getvalue())
            self.assertEqual(rb_json["status"], "rolled-back")
            self.assertEqual(rb_json["version"], "1.0.0")
            self.assertEqual((dest / "VERSION").read_text(), "1.0.0\n")
            self.assertEqual((dest / "SKILL.md").read_text(), "old skill 1.0.0")
            self.assertFalse((dest / "scripts/new_in_pkg.py").exists(), "回滚必须删除本次新增文件")
            self.assertEqual((dest / ".task/twitter/keep.md").read_text(), "用户专题产物")
            self.assertEqual(json.loads((dest / "config.json").read_text()), {"user_style": "custom"})

    def test_rollback_legacy_internal_snapshot_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)
            legacy = dest / ".update-backup/20261201-120000-before"
            legacy.mkdir(parents=True)
            (legacy / "VERSION").write_text("0.9.0\n")
            (legacy / "SKILL.md").write_text("legacy old")
            (dest / ".update-backup/latest.txt").write_text("20261201-120000-before\n")
            out = io.StringIO()
            with redirect_stdout(out):
                rc = U.main(["--dir", str(dest), "--rollback", "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual((dest / "VERSION").read_text(), "0.9.0\n")
            self.assertEqual((dest / "SKILL.md").read_text(), "legacy old")
            self.assertTrue((dest / "scripts/user_own.py").is_file())

    def test_apply_failure_auto_restores_pre_update_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)
            with mock.patch.object(U, "_finalize_snapshot_meta", side_effect=RuntimeError("disk full")):
                rc, res = self._run_update(dest)
            self.assertEqual(rc, 2, res)
            self.assertIn("已自动用快照还原", res["error"])
            self.assertEqual((dest / "VERSION").read_text(), "1.0.0\n")
            self.assertEqual((dest / "SKILL.md").read_text(), "old skill 1.0.0")
            self.assertFalse((dest / "scripts/new_in_pkg.py").exists())

    def test_crash_mid_sync_removes_half_written_new_files(self):
        """模拟 sync_tree 写了部分文件（含新文件）后直接抛 OSError，尚未 finalize meta。"""
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)

            def partial_sync(src, dst, **kw):
                dst = Path(dst)
                (dst / "VERSION").write_text("1.1.0\n")
                (dst / "scripts/new_in_pkg.py").write_text("VALUE = 1\n")
                (dst / "SKILL.md").write_text("half-overwritten")
                raise OSError("simulated power loss")

            with mock.patch.object(U, "sync_tree", side_effect=partial_sync):
                rc, res = self._run_update(dest)
            self.assertEqual(rc, 2, res)
            self.assertEqual((dest / "VERSION").read_text(), "1.0.0\n")
            self.assertEqual((dest / "SKILL.md").read_text(), "old skill 1.0.0")
            self.assertFalse((dest / "scripts/new_in_pkg.py").exists())

    def test_check_codes_and_dry_run_write_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)
            rel = {"tag": "v1.1.0", "version": "1.1.0", "zip_url": "https://dl/p.zip",
                   "zip_name": "p.zip", "html_url": "", "digest": None, "size": None, "source_zip": False}
            with mock.patch.object(U, "pick_release", return_value=rel):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(U.main(["--dir", str(dest), "--check"]), 10)
                with mock.patch.object(U, "download") as dl, redirect_stdout(io.StringIO()):
                    self.assertEqual(U.main(["--dir", str(dest), "--dry-run"]), 0)
                    dl.assert_not_called()
                self.assertEqual((dest / "VERSION").read_text(), "1.0.0\n")
            # 已最新：check 返回 11，普通返回 0
            (dest / "VERSION").write_text("1.1.0\n")
            with mock.patch.object(U, "pick_release", return_value=rel), redirect_stdout(io.StringIO()):
                self.assertEqual(U.main(["--dir", str(dest), "--check"]), 11)
                self.assertEqual(U.main(["--dir", str(dest)]), 0)

    def test_prune_only_removes_previous_managed_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)
            extra = {"scripts/remove_next.py": "X = 1\n"}
            rc, _ = self._run_update(dest, ver="1.1.0", files=_pkg_files("1.1.0", extra))
            self.assertEqual(rc, 0)
            self.assertTrue((dest / "scripts/remove_next.py").is_file())

            # 不加 --prune：保留；加 --prune：只删清单里的 remove_next.py，不碰 user_own.py 和 .task
            rc, _ = self._run_update(dest, ver="1.2.0", files=_pkg_files("1.2.0"), extra_args=["--prune"])
            self.assertEqual(rc, 0)
            # 上一版托管清单包含 remove_next.py（因为 1.1.0 的 _write_managed_manifest 记录了它）
            # 注意第一次更新时也记录了 remove_next.py，所以这次 --prune 应当删掉它
            self.assertFalse((dest / "scripts/remove_next.py").exists())
            self.assertTrue((dest / "scripts/user_own.py").is_file())
            self.assertTrue((dest / ".task/twitter/keep.md").is_file())
            self.assertEqual(json.loads((dest / "config.json").read_text()), {"user_style": "custom"})

    def test_reset_config_overwrites_but_snapshot_restores_on_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)
            rc, _ = self._run_update(dest, extra_args=["--reset-config"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads((dest / "config.json").read_text()), {"repo_default": True})
            with redirect_stdout(io.StringIO()):
                self.assertEqual(U.main(["--dir", str(dest), "--rollback"]), 0)
            self.assertEqual(json.loads((dest / "config.json").read_text()), {"user_style": "custom"})

    def test_does_not_copy_git_from_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)
            files = _pkg_files("1.1.0", {".git/config": "[core]\n", ".git/HEAD": "ref: refs/heads/evil\n"})
            # copytree ignore 会过滤 .git，即使 stage 阶段也应无 .git
            rc, _ = self._run_update(dest, files=files)
            self.assertEqual(rc, 0)
            self.assertFalse((dest / ".git").exists())


class GitModeTests(unittest.TestCase):
    def test_git_update_uses_canonical_url_and_peeled_commit_sha(self):
        tag_obj = "1" * 40
        commit_sha = "2" * 40
        calls = []

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            (dest / "VERSION").write_text("1.0.0\n")

            def fake_run(cmd, **kw):
                calls.append(list(cmd))
                if cmd[0] == "git" and cmd[1] == "ls-remote":
                    return mock.Mock(returncode=0, stdout="%s\trefs/tags/v1.1.0\n%s\trefs/tags/v1.1.0^{}\n" % (tag_obj, commit_sha), stderr="")
                if "fetch" in cmd:
                    self.assertNotIn("origin", cmd)
                    self.assertIn("https://github.com/andli0626/anki-card-generator.git", cmd)
                    return mock.Mock(returncode=0, stdout="", stderr="")
                if "FETCH_HEAD^{commit}" in cmd:
                    return mock.Mock(returncode=0, stdout=commit_sha + "\n", stderr="")
                if "merge" in cmd:
                    self.assertEqual(cmd[-1], commit_sha)
                    (dest / "VERSION").write_text("1.1.0\n")
                    return mock.Mock(returncode=0, stdout="", stderr="")
                if cmd[-1] == "HEAD":
                    return mock.Mock(returncode=0, stdout=commit_sha + "\n", stderr="")
                raise AssertionError("unexpected git call: %r" % cmd)

            with mock.patch.object(U.subprocess, "run", side_effect=fake_run):
                ok, msg = U.git_update(dest, "v1.1.0", "1.1.0")
            self.assertTrue(ok, msg)
            self.assertTrue(all("origin" not in c or "fetch" not in c for c in calls))

    def test_git_update_rejects_fetched_sha_mismatch_before_merge(self):
        def fake_run(cmd, **kw):
            if cmd[1] == "ls-remote":
                return mock.Mock(returncode=0, stdout="%s\trefs/tags/v1.1.0\n" % ("a" * 40), stderr="")
            if cmd[-2:] == ["rev-parse", "HEAD"]:
                return mock.Mock(returncode=0, stdout="c" * 40, stderr="")
            if "fetch" in cmd:
                return mock.Mock(returncode=0, stdout="", stderr="")
            if "FETCH_HEAD^{commit}" in cmd:
                return mock.Mock(returncode=0, stdout="b" * 40, stderr="")
            raise AssertionError("merge must not run on sha mismatch: %r" % cmd)

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(U.subprocess, "run", side_effect=fake_run):
            ok, msg = U.git_update(tmp, "v1.1.0", "1.1.0")
        self.assertFalse(ok)
        self.assertIn("不一致", msg)


class UpdateLockAndStagingTests(unittest.TestCase):
    def _setup_dest(self, tmp, ver="1.0.0"):
        dest = Path(tmp) / "dest"
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "VERSION").write_text(ver + "\n", encoding="utf-8")
        (dest / "SKILL.md").write_text("old skill %s" % ver, encoding="utf-8")
        (dest / "config.json").write_text('{"user_style": "custom"}', encoding="utf-8")
        return dest

    def _run_update(self, dest, ver="1.1.0", files=None, extra_args=None):
        tmp = Path(dest).parent
        zp = _build_zip(tmp / ("lock-pkg-%s.zip" % ver), files or _pkg_files(ver))
        rel = {"tag": "v" + ver, "version": ver, "zip_url": "https://dl/pkg.zip",
               "zip_name": zp.name, "html_url": "https://example/r", "digest": U.sha256_file(zp),
               "size": zp.stat().st_size, "source_zip": False}

        def fake_download(url, out_p, token=None):
            Path(out_p).write_bytes(zp.read_bytes())
            return len(zp.read_bytes())

        out = io.StringIO()
        with mock.patch.object(U, "pick_release", return_value=rel), \
                mock.patch.object(U, "download", side_effect=fake_download):
            with redirect_stdout(out):
                rc = U.main(["--dir", str(dest), "--json"] + list(extra_args or []))
        return rc, json.loads(out.getvalue())

    def _lock_path(self, dest):
        return Path(dest).parent / U.LOCK_FILENAME

    def test_live_owner_lock_blocks_update_and_rollback_and_keeps_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            dest = self._setup_dest(tmp)
            legacy = dest / ".update-backup/20261201-120000-before"
            legacy.mkdir(parents=True)
            (legacy / "VERSION").write_text("0.9.0\n")
            (legacy / "SKILL.md").write_text("legacy")
            (dest / ".update-backup/latest.txt").write_text("20261201-120000-before\n")

            lp = self._lock_path(dest)
            payload = json.dumps({"pid": os.getpid(), "token": "other-live-owner"}).encode()
            lp.write_bytes(payload)

            rc, res = self._run_update(dest)
            self.assertEqual(rc, 2, res)
            self.assertIn("另一更新", res["error"])
            self.assertEqual((dest / "VERSION").read_text(), "1.0.0\n")
            self.assertEqual(lp.read_bytes(), payload, "失败方绝不能删除活进程持有的锁")

            out = io.StringIO()
            with redirect_stdout(out):
                rc_rb = U.main(["--dir", str(dest), "--rollback", "--json"])
            self.assertEqual(rc_rb, 2)
            self.assertIn("另一更新", json.loads(out.getvalue())["error"])
            self.assertEqual((dest / "SKILL.md").read_text(), "old skill 1.0.0")
            self.assertEqual(lp.read_bytes(), payload)

    def test_dead_pid_lock_reclaimed_and_lock_released_on_success_failure_and_orphans(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            dest = self._setup_dest(tmp)
            # 起一个立即退出的真实子进程，拿到一个确定已退出（非 os.getpid 复用风险）的 PID
            proc = subprocess.Popen([sys.executable, "-c", "pass"])
            proc.wait(timeout=10)
            lp = self._lock_path(dest)
            lp.write_text(json.dumps({"pid": proc.pid, "token": "dead-owner"}), encoding="utf-8")

            # 造一个超过 24h 的孤儿 staging，更新持锁时应一并清理
            orphan = tmp / (U.STAGING_PREFIX + "stale-from-crash")
            (orphan / "stage").mkdir(parents=True)
            (orphan / "stage/x.py").write_text("X=1\n")
            old_ts = time.time() - U.STAGING_ORPHAN_SECONDS - 60
            os.utime(orphan / "stage/x.py", (old_ts, old_ts))
            os.utime(orphan / "stage", (old_ts, old_ts))
            os.utime(orphan, (old_ts, old_ts))

            rc, res = self._run_update(dest)
            self.assertEqual(rc, 0, res)
            self.assertEqual((dest / "VERSION").read_text(), "1.1.0\n")
            self.assertFalse(lp.exists(), "正常完成后锁文件必须释放")
            self.assertFalse(orphan.exists(), "持锁后超过时限的孤儿 staging 应被清理")

            # 校验失败（exit 2）路径也必须在 finally 释放锁，不阻塞下一次重试
            rc_bad, _res_bad = self._run_update(dest, ver="1.2.0", files=_pkg_files("9.9.9"))
            self.assertEqual(rc_bad, 2)
            self.assertFalse(lp.exists(), "失败路径同样必须释放锁")
            rc_retry, res_retry = self._run_update(dest, ver="1.2.0")
            self.assertEqual(rc_retry, 0, res_retry)
            self.assertFalse(lp.exists())
            self.assertFalse(list(tmp.glob(U.STAGING_PREFIX + "*")), "结束后不应残留新 staging")

    def test_unparseable_fresh_lock_kept_expired_reclaimed_and_symlink_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            dest = self._setup_dest(tmp)
            lp = self._lock_path(dest)
            lp.write_bytes(b"")  # 模拟刚 O_EXCL 创建、尚未写完 JSON 的瞬间
            rc, res = self._run_update(dest)
            self.assertEqual(rc, 2, res)
            self.assertTrue(lp.exists(), "刚创建的空锁还在宽限期内，不能当作陈旧锁删除")

            old_ts = time.time() - U.LOCK_STALE_SECONDS - 10
            os.utime(lp, (old_ts, old_ts))
            self.assertTrue(U._try_reclaim_stale_lock(lp), "超过宽限期的空/损坏锁可回收")
            self.assertFalse(lp.exists())

            victim = tmp / "victim.txt"
            victim.write_text("do not touch")
            lp.symlink_to(victim)
            with self.assertRaises(U.UpdateError):
                with U.update_lock(dest):
                    self.fail("软链锁路径不应被正常获取")
            self.assertTrue(lp.is_symlink())
            self.assertEqual(victim.read_text(), "do not touch")

    def test_lock_mutual_exclusion_and_token_guard_on_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = self._setup_dest(tmp)
            lp = self._lock_path(dest)
            with U.update_lock(dest):
                self.assertTrue(lp.exists())
                with self.assertRaises(U.UpdateError):
                    with U.update_lock(dest):
                        self.fail("持锁期间第二次获取必须失败")
                # 模拟锁在持有期间被外部替换为新持有者的锁文件
                lp.write_text(json.dumps({"pid": os.getpid(), "token": "new-owner-token"}), encoding="utf-8")
            self.assertTrue(lp.exists(), "token 不匹配说明锁已易主，绝不能删")
            self.assertEqual(json.loads(lp.read_text())["token"], "new-owner-token")
            lp.unlink()
            with U.update_lock(dest):
                self.assertTrue(lp.exists())
            self.assertFalse(lp.exists())

    def test_cleanup_orphan_staging_never_touches_fresh_nested_or_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            dest = self._setup_dest(tmp)
            now = time.time()
            old_ts = now - U.STAGING_ORPHAN_SECONDS - 3600

            old_dir = tmp / (U.STAGING_PREFIX + "old")
            (old_dir / "x/stage").mkdir(parents=True)
            (old_dir / "x/stage/a.txt").write_text("old")
            for p in (old_dir / "x/stage/a.txt", old_dir / "x/stage", old_dir / "x", old_dir):
                os.utime(p, (old_ts, old_ts))

            fresh_dir = tmp / (U.STAGING_PREFIX + "fresh")
            fresh_dir.mkdir()
            os.utime(fresh_dir, (now - 3600, now - 3600))

            # 根目录 mtime 很旧但内部文件刚写过：说明仍可能有写入活动，不能删
            active_dir = tmp / (U.STAGING_PREFIX + "old-root-recent-file")
            active_dir.mkdir()
            (active_dir / "recent.bin").write_bytes(b"busy")
            os.utime(active_dir / "recent.bin", (now, now))
            os.utime(active_dir, (old_ts, old_ts))

            victim = tmp / "victim-dir"
            victim.mkdir()
            (victim / "keep.txt").write_text("important")
            link = tmp / (U.STAGING_PREFIX + "symlink")
            link.symlink_to(victim, target_is_directory=True)
            os.utime(link, (old_ts, old_ts), follow_symlinks=False)

            other = tmp / "unrelated-old-dir"
            other.mkdir()
            os.utime(other, (old_ts, old_ts))

            removed = U.cleanup_orphan_staging(dest, now=now)
            self.assertEqual(removed, [str(old_dir)])
            self.assertFalse(old_dir.exists())
            self.assertTrue(fresh_dir.exists())
            self.assertTrue((active_dir / "recent.bin").exists())
            self.assertTrue(link.is_symlink())
            self.assertEqual((victim / "keep.txt").read_text(), "important")
            self.assertTrue(other.exists())


if __name__ == "__main__":
    unittest.main()
