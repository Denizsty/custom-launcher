import os
import tempfile
import unittest
from pathlib import Path

from tests.helpers import ROOT

from launcher.core.errors import LauncherError
from launcher.core.models import AppItem, DriveSpec, Status
from launcher.core.platform import PathResolver, check_item, drive_status


def make_item(**profile) -> AppItem:
    prof = {"type": "executable", "target": "sh"}
    prof.update(profile)
    return AppItem.from_dict({"id": "x", "name": "X", "category": "Araç", "profiles": {"linux": prof}})


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.drives = {"WIN_C": DriveSpec("WIN_C", "Windows", linux="/run/media/u/WIN", windows="C:\\")}

    def test_expand_linux(self):
        r = PathResolver(self.drives, "linux", ROOT)
        self.assertEqual(r.expand_path("${WIN_C}/Games/a.exe"), "/run/media/u/WIN/Games/a.exe")

    def test_expand_windows(self):
        r = PathResolver(self.drives, "windows", ROOT)
        self.assertEqual(r.expand_text("${WIN_C}/Games/a.exe"), "C:/Games/a.exe")

    def test_unknown_placeholder(self):
        r = PathResolver(self.drives, "linux", ROOT)
        with self.assertRaises(LauncherError):
            r.expand_text("${YOK_BOYLE_BIR_SEY_123}/x")

    def test_drive_without_root_for_os(self):
        drives = {"LNX": DriveSpec("LNX", linux="/home", windows=None)}
        with self.assertRaises(LauncherError) as ctx:
            PathResolver(drives, "windows", ROOT).expand_text("${LNX}/x")
        self.assertIn("tanımlı değil", ctx.exception.title)


class CheckTests(unittest.TestCase):
    def test_no_profile_for_os(self):
        it = AppItem.from_dict({"id": "x", "name": "X", "category": "Oyun",
                                "profiles": {"windows": {"type": "executable", "target": "a.exe"}}})
        res = check_item(it, PathResolver({}, "linux", ROOT))
        self.assertEqual(res.status, Status.NO_PROFILE)

    def test_missing_target(self):
        res = check_item(make_item(target="/yok/boyle/dosya"), PathResolver({}, "linux", ROOT))
        self.assertEqual(res.status, Status.MISSING)

    def test_unmounted_drive(self):
        tmp = tempfile.mkdtemp()
        empty_mountpoint = os.path.join(tmp, "WIN")
        os.mkdir(empty_mountpoint)  # boş klasör = bağlı değil
        drives = {"WIN_C": DriveSpec("WIN_C", "Windows", linux=empty_mountpoint)}
        res = check_item(make_item(target="${WIN_C}/oyun.exe"), PathResolver(drives, "linux", ROOT))
        self.assertEqual(res.status, Status.UNMOUNTED)
        self.assertEqual(res.unmounted_drive.name, "WIN_C")

    def test_require_mount_by_alias(self):
        drives = {"USB": DriveSpec("USB", linux="/kesinlikle/yok")}
        res = check_item(make_item(require_mount="USB"), PathResolver(drives, "linux", ROOT))
        self.assertEqual(res.status, Status.UNMOUNTED)

    def test_mounted_drive_ok(self):
        tmp = tempfile.mkdtemp()
        Path(tmp, "oyun.sh").write_text("#!/bin/sh\n")
        os.chmod(Path(tmp, "oyun.sh"), 0o755)
        drives = {"D": DriveSpec("D", linux=tmp)}
        res = check_item(make_item(target="${D}/oyun.sh"), PathResolver(drives, "linux", ROOT))
        self.assertEqual(res.status, Status.READY, res.message)
        self.assertTrue(drive_status(drives["D"], "linux").mounted)

    def test_not_executable(self):
        tmp = tempfile.mkdtemp()
        f = Path(tmp, "a.bin")
        f.write_text("x")
        os.chmod(f, 0o644)
        res = check_item(make_item(target=str(f)), PathResolver({}, "linux", ROOT))
        self.assertEqual(res.status, Status.ERROR)
        self.assertIn("chmod +x", res.message)

    def test_missing_working_dir(self):
        res = check_item(make_item(working_dir="/yok/klasor"), PathResolver({}, "linux", ROOT))
        self.assertEqual(res.status, Status.MISSING)

    def test_bad_url(self):
        it = make_item(type="url", target="localhost:8000")
        res = check_item(it, PathResolver({}, "linux", ROOT))
        self.assertEqual(res.status, Status.ERROR)


if __name__ == "__main__":
    unittest.main()
