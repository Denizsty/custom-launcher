import os
import stat
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import ROOT  # noqa: F401  (sys.path)

from launcher.core import deepscan
from launcher.core.deepscan import combine_by_name, parse_lnk
from launcher.core.models import DriveSpec
from launcher.core.scanner import Candidate, profile_key


def make_lnk(target: str, args: str = "", workdir: str = "") -> bytes:
    """Asgari MS-SHLLINK: LinkInfo (LocalBasePath, ANSI) + Unicode WORKING_DIR / ARGUMENTS."""
    flags = 0x02 | 0x80  # HasLinkInfo | IsUnicode
    if workdir:
        flags |= 0x10
    if args:
        flags |= 0x20
    header = bytearray(0x4C)
    struct.pack_into("<I", header, 0, 0x4C)
    struct.pack_into("<I", header, 0x14, flags)
    base = target.encode("cp1252") + b"\x00"
    info_header = 0x1C
    vol_off = info_header
    volume = struct.pack("<IIII", 0x10, 3, 0, 0x10)  # en küçük VolumeID
    base_off = vol_off + len(volume)
    suffix_off = base_off + len(base)
    body = volume + base + b"\x00"
    info = struct.pack("<IIIIIII", info_header + len(body), info_header, 0x01, vol_off, base_off, 0, suffix_off) + body
    out = bytes(header) + info
    for s, bit in ((workdir, 0x10), (args, 0x20)):
        if flags & bit:
            out += struct.pack("<H", len(s)) + s.encode("utf-16-le")
    return out


class LnkTests(unittest.TestCase):
    def test_parse(self):
        info = parse_lnk(make_lnk(r"C:\Program Files\Steam\steam.exe", "-silent", r"C:\Program Files\Steam"))
        self.assertEqual(info, {"target": r"C:\Program Files\Steam\steam.exe", "args": "-silent",
                                "workdir": r"C:\Program Files\Steam"})

    def test_garbage(self):
        self.assertIsNone(parse_lnk(b"not a shortcut"))
        self.assertIsNone(parse_lnk(b"\x4c\x00\x00\x00" + b"\x00" * 10))


class MountedWindowsTests(unittest.TestCase):
    def setUp(self):
        self.win = Path(tempfile.mkdtemp()) / "WIN"
        (self.win / "Windows" / "System32").mkdir(parents=True)
        steam = self.win / "Program Files (x86)" / "Steam"
        steam.mkdir(parents=True)
        (steam / "steam.exe").write_bytes(b"MZ" * 50)
        (steam / "uninstall.exe").write_bytes(b"MZ")
        obs = self.win / "Program Files" / "obs-studio" / "bin" / "64bit"
        obs.mkdir(parents=True)
        (obs / "obs64.exe").write_bytes(b"MZ" * 80)
        menu = self.win / "ProgramData/Microsoft/Windows/Start Menu/Programs"
        menu.mkdir(parents=True)
        (menu / "Steam.lnk").write_bytes(make_lnk(r"C:\Program Files (x86)\Steam\steam.exe"))
        (menu / "Uninstall Steam.lnk").write_bytes(make_lnk(r"C:\Program Files (x86)\Steam\uninstall.exe"))
        (menu / "Gone.lnk").write_bytes(make_lnk(r"C:\Removed\gone.exe"))  # kaldırılmış program
        self.drives = {"WIN_C": DriveSpec("WIN_C", linux=str(self.win), windows="C:\\")}

    def test_shortcuts_and_folders(self):
        cands = deepscan._dedupe(deepscan.scan_mounted_windows(self.drives))
        by_name = {c.name: c for c in cands}
        self.assertEqual(by_name["Steam"].profile["target"], "${WIN_C}/Program Files (x86)/Steam/steam.exe")
        self.assertEqual(by_name["Steam"].os_name, "windows")
        self.assertTrue(by_name["Uninstall Steam"].hidden)
        self.assertNotIn("Gone", by_name)
        # OBS kısayolsuz: klasör taramasıyla bulunur
        self.assertEqual(by_name["obs-studio"].profile["target"], "${WIN_C}/Program Files/obs-studio/bin/64bit/obs64.exe")
        # Steam klasörü kısayolla aynı exe → tekrar listelenmez
        self.assertEqual(sum(1 for c in cands if c.profile["target"].endswith("steam.exe")), 1)


class WineAppImageTests(unittest.TestCase):
    def test_wine_prefix_and_appimage(self):
        home = Path(tempfile.mkdtemp())
        game = home / ".wine-oyun" / "drive_c" / "Program Files" / "Oyun"
        game.mkdir(parents=True)
        (game / "Oyun.exe").write_bytes(b"MZ")
        menu = home / ".wine-oyun/drive_c/users/ben/AppData/Roaming/Microsoft/Windows/Start Menu/Programs"
        menu.mkdir(parents=True)
        (menu / "Harika Oyun.lnk").write_bytes(make_lnk(r"C:\Program Files\Oyun\Oyun.exe"))
        apps = home / "Applications"
        apps.mkdir()
        app = apps / "Krita-5.2.1-x86_64.AppImage"
        app.write_text("x")
        app.chmod(app.stat().st_mode | stat.S_IXUSR)
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            wine = deepscan._dedupe(deepscan.scan_wine(home))
            images = deepscan.scan_appimages(home)
        self.assertEqual([c.name for c in wine], ["Harika Oyun"])
        self.assertEqual(wine[0].profile["runner"], "wine")
        self.assertEqual(wine[0].profile["wine_prefix"], "${HOME}/.wine-oyun")
        self.assertTrue(wine[0].profile["target"].startswith("${HOME}/.wine-oyun/drive_c/"))
        self.assertEqual([c.name for c in images], ["Krita"])


class DedupeCombineTests(unittest.TestCase):
    def cand(self, name, os_name, target, source="desktop", hidden=False):
        c = Candidate(name, "Araç", source, os_name, {"type": "executable", "target": target}, hidden=hidden)
        c.key = profile_key(c.profile)
        return c

    def test_same_name_same_os_once_and_os_aware(self):
        cands = [self.cand("Discord", "windows", "C:/a/Discord.exe", "windows-disk"),
                 self.cand("Discord", "windows", "C:/b/Update.exe", "windows-disk"),
                 self.cand("Discord", "linux", "/usr/bin/discord"),
                 self.cand("Roblox", "linux", "/w/RobloxStudioBeta.exe", "wine"),
                 self.cand("Roblox Studio", "windows", "C:/r/RobloxStudioBeta.exe", "windows-disk")]
        out = deepscan._dedupe(cands)
        self.assertEqual(sorted((c.os_name, c.name) for c in out),
                         [("linux", "Discord"), ("linux", "Roblox"), ("windows", "Discord"), ("windows", "Roblox Studio")])

    def test_combine_two_os(self):
        items = combine_by_name([self.cand("Discord", "linux", "discord"), self.cand("discord", "windows", "C:/D.exe")])
        self.assertEqual(len(items), 1)
        self.assertEqual(sorted(items[0]["profiles"]), ["linux", "windows"])


if __name__ == "__main__":
    unittest.main()
