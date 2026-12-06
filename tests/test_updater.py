import hashlib
import http.server
import shutil
import subprocess
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from tests.helpers import ROOT  # noqa: F401  (sys.path ayarı)

from launcher.core import updater
from launcher.core.errors import LauncherError


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


class VersionTests(unittest.TestCase):
    def test_compare(self):
        self.assertTrue(updater.is_newer("v1.2.0", "1.1.9"))
        self.assertTrue(updater.is_newer("1.10.0", "1.9.0"))
        self.assertFalse(updater.is_newer("v1.1.0", "1.1.0"))
        self.assertFalse(updater.is_newer("1.0.9", "1.1.0"))
        self.assertEqual(updater.parse_version("v2.0.0-beta1"), (2, 0, 0))


@unittest.skipUnless(shutil.which("git"), "git gerekli")
class GitUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.origin = self.tmp / "origin"
        self.origin.mkdir()
        git(self.origin, "init", "-q", "-b", "main")
        git(self.origin, "config", "user.email", "t@t")
        git(self.origin, "config", "user.name", "t")
        (self.origin / "app.txt").write_text("v1")
        git(self.origin, "add", ".")
        git(self.origin, "commit", "-qm", "v1")
        git(self.origin, "tag", "v1.0.0")

    def release_v2(self):
        (self.origin / "app.txt").write_text("v2")
        git(self.origin, "commit", "-qam", "v2")
        git(self.origin, "tag", "v1.1.0")

    def test_full_clone_fast_forward(self):
        clone = self.tmp / "clone"
        git(self.tmp, "clone", "-q", str(self.origin), str(clone))
        self.release_v2()
        out = updater.update_git(clone, "v1.1.0")
        self.assertIn("v1.1.0", out)
        self.assertEqual((clone / "app.txt").read_text(), "v2")

    def test_shallow_clone_like_installer(self):
        clone = self.tmp / "shallow"
        git(self.tmp, "clone", "-q", "--depth", "1", f"file://{self.origin}", str(clone))
        self.release_v2()
        updater.update_git(clone, "v1.1.0")
        self.assertEqual((clone / "app.txt").read_text(), "v2")

    def test_local_changes_block_update(self):
        clone = self.tmp / "dirty"
        git(self.tmp, "clone", "-q", str(self.origin), str(clone))
        self.release_v2()
        (clone / "app.txt").write_text("kullanıcının değişikliği")
        with self.assertRaises(LauncherError) as ctx:
            updater.update_git(clone, "v1.1.0")
        self.assertEqual(ctx.exception.code, "dirty")
        self.assertEqual((clone / "app.txt").read_text(), "kullanıcının değişikliği")

    def test_untracked_personal_config_is_kept(self):
        clone = self.tmp / "cfg"
        git(self.tmp, "clone", "-q", str(self.origin), str(clone))
        (clone / "apps.json").write_text("{kişisel}")  # git dışı dosya
        self.release_v2()
        updater.update_git(clone, "v1.1.0")
        self.assertEqual((clone / "apps.json").read_text(), "{kişisel}")

    def test_diverged_full_clone_is_not_reset(self):
        clone = self.tmp / "div"
        git(self.tmp, "clone", "-q", str(self.origin), str(clone))
        git(clone, "config", "user.email", "t@t")
        git(clone, "config", "user.name", "t")
        (clone / "mine.txt").write_text("yerel commit")
        git(clone, "add", ".")
        git(clone, "commit", "-qm", "yerel")
        self.release_v2()
        with self.assertRaises(LauncherError):
            updater.update_git(clone, "v1.1.0")
        self.assertTrue((clone / "mine.txt").exists())


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class ExeUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        serve = self.tmp / "serve"
        serve.mkdir()
        self.payload = b"YENI-EXE" * 50_000
        (serve / "CustomLauncher.exe").write_bytes(self.payload)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=str(serve)))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/CustomLauncher.exe"
        self.exe = self.tmp / "app" / "CustomLauncher.exe"
        self.exe.parent.mkdir()
        self.exe.write_bytes(b"ESKI-EXE")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def info(self, sha=None, size=None):
        return updater.ReleaseInfo("9.9.9", "v9.9.9", "http://x", "", self.url,
                                   size if size is not None else len(self.payload),
                                   sha if sha is not None else hashlib.sha256(self.payload).hexdigest())

    def test_download_verify_and_swap(self):
        seen = []
        updater.update_exe(self.info(), lambda d, t: seen.append(d), exe=self.exe)
        self.assertEqual(self.exe.read_bytes(), self.payload)
        self.assertEqual((self.exe.parent / "CustomLauncher.old.exe").read_bytes(), b"ESKI-EXE")
        self.assertEqual(seen[-1], len(self.payload))
        updater.cleanup_old_exe(self.exe)
        self.assertFalse((self.exe.parent / "CustomLauncher.old.exe").exists())

    def test_checksum_mismatch_keeps_old_exe(self):
        with self.assertRaises(LauncherError) as ctx:
            updater.update_exe(self.info(sha="0" * 64), exe=self.exe)
        self.assertEqual(ctx.exception.code, "checksum")
        self.assertEqual(self.exe.read_bytes(), b"ESKI-EXE")
        self.assertFalse((self.exe.parent / "CustomLauncher.new.exe").exists())

    def test_size_mismatch(self):
        with self.assertRaises(LauncherError) as ctx:
            updater.update_exe(self.info(size=123), exe=self.exe)
        self.assertEqual(ctx.exception.code, "size")
        self.assertEqual(self.exe.read_bytes(), b"ESKI-EXE")


class CacheTests(unittest.TestCase):
    def test_cached_check_hits_network_once(self):
        cache = Path(tempfile.mkdtemp()) / "c.json"
        info = updater.ReleaseInfo("2.0.0", "v2.0.0", "u", "notlar")
        with mock.patch.object(updater, "fetch_latest", return_value=info) as fetch:
            self.assertEqual(updater.cached_check(cache).version, "2.0.0")
            self.assertEqual(updater.cached_check(cache).version, "2.0.0")
            self.assertEqual(fetch.call_count, 1)
            updater.cached_check(cache, force=True)
            self.assertEqual(fetch.call_count, 2)


if __name__ == "__main__":
    unittest.main()
