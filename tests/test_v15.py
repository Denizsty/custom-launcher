import json
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path

from tests.helpers import ROOT, item, make_root

from launcher.core import saves
from launcher.core.config import ConfigManager
from launcher.core.covers import steam_appid_of
from launcher.core.games import scan_epic
from launcher.core.models import AppItem, DriveSpec, Settings
from launcher.core.platform import PathResolver
from launcher.core.runner import build_plan
from launcher.core.system import DetectedDrive, merge_detected, same_volume
from launcher.core.textutil import ansi_to_html, fuzzy_score, strip_ansi


class FuzzyTests(unittest.TestCase):
    def test_ranking_and_typos(self):
        self.assertIsNotNone(fuzzy_score("steem", "Steam"))            # yazım hatası
        self.assertIsNotNone(fuzzy_score("vsc", "VS Code"))            # baş harfler
        self.assertIsNotNone(fuzzy_score("coken", "Çöken Uygulama"))   # Türkçe karakter
        self.assertIsNone(fuzzy_score("xyzq", "Steam"))
        self.assertGreater(fuzzy_score("dis", "Discord"), fuzzy_score("dis", "Kingdom Discord Remix"))
        self.assertIsNotNone(fuzzy_score("ide", "VS Code", "ide geliştirme"))  # etiket


class AnsiTests(unittest.TestCase):
    def test_colors_and_escape(self):
        html = ansi_to_html("\x1b[1;31mHATA\x1b[0m <b>")
        self.assertIn("color:#ef4444", html)
        self.assertIn("font-weight:700", html)
        self.assertIn("&lt;b&gt;", html)
        self.assertEqual(strip_ansi("\x1b[32mok\x1b[0m\x1b[2K"), "ok")


class UndoBulkTests(unittest.TestCase):
    def test_undo_and_bulk(self):
        root = make_root([item("a"), item("b"), item("c")])
        cm = ConfigManager(root)
        cm.load_apps()
        cm.bulk_update({"a", "b"}, lambda r: r.setdefault("tags", []).append("x"), "tag")
        self.assertEqual([i.tags for i in cm.load_apps().items], [["x"], ["x"], []])
        cm.delete_items({"c"})
        self.assertEqual(len(cm.load_apps().items), 2)
        self.assertEqual(cm.undo(), "delete")
        self.assertEqual(len(cm.load_apps().items), 3)
        self.assertEqual(cm.undo(), "tag")
        self.assertEqual([i.tags for i in cm.load_apps().items], [[], [], []])
        self.assertIsNone(cm.undo())


class RunnerWrapperTests(unittest.TestCase):
    def plan(self, profile):
        it = AppItem.from_dict({"id": "g", "name": "G", "category": "Oyun", "profiles": {"linux": profile}})
        return build_plan(it, PathResolver({}, "linux", ROOT), Settings())

    def test_wine_prefix_and_wrappers(self):
        p = self.plan({"type": "executable", "target": "/x/game.exe", "runner": "wine", "wine_prefix": "/tmp/pfx",
                       "wrappers": ["gamemoderun", "gamescope -f"]})
        self.assertEqual(p.main.argv[:6], ["gamemoderun", "gamescope", "-f", "--", "wine", "/x/game.exe"])
        self.assertEqual(p.env["WINEPREFIX"], "/tmp/pfx")

    def test_proton_env_defaults(self):
        p = self.plan({"type": "executable", "target": "/x/game.exe", "runner": "proton", "proton_path": "/opt/Proton"})
        self.assertEqual(p.main.argv[:2], ["/opt/Proton/proton", "run"])
        self.assertTrue(p.env["STEAM_COMPAT_DATA_PATH"].endswith("prefixes/g"))

    def test_command_wrapped(self):
        p = self.plan({"type": "command", "target": "echo hi", "wrappers": ["mangohud"]})
        self.assertTrue(p.main.display.startswith("mangohud echo hi"))


class SavesTests(unittest.TestCase):
    def test_backup_restore_roundtrip(self):
        tmp = Path(tempfile.mkdtemp())
        save_dir = tmp / "saves"
        (save_dir / "sub").mkdir(parents=True)
        (save_dir / "slot1.sav").write_text("v1")
        (save_dir / "sub" / "x.dat").write_text("data")
        it = AppItem.from_dict({"id": "g", "name": "G", "category": "Oyun", "saves": [str(save_dir)],
                                "profiles": {"linux": {"type": "command", "target": "true"}}})
        res = PathResolver({}, "linux", ROOT)
        backup = saves.backup_saves(it, res, tmp / "data")
        (save_dir / "slot1.sav").write_text("bozuldu")
        n = saves.restore_saves(it, res, tmp / "data", backup)
        self.assertEqual(n, 2)
        self.assertEqual((save_dir / "slot1.sav").read_text(), "v1")
        self.assertEqual(len(saves.list_save_backups("g", tmp / "data")), 2)  # + geri yükleme öncesi yedek

    def test_zip_slip_blocked(self):
        tmp = Path(tempfile.mkdtemp())
        save_dir = tmp / "saves"
        save_dir.mkdir()
        evil = tmp / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("0/.source", str(save_dir))
            zf.writestr("0/../../kacak.txt", "x")
        it = AppItem.from_dict({"id": "g", "name": "G", "category": "Oyun", "saves": [str(save_dir)],
                                "profiles": {"linux": {"type": "command", "target": "true"}}})
        saves.restore_saves(it, PathResolver({}, "linux", ROOT), tmp / "data", evil)
        self.assertFalse((tmp.parent / "kacak.txt").exists())

    def test_due_actions(self):
        it = AppItem.from_dict({"id": "s", "name": "S", "category": "Sunucu", "profiles": {"linux": {"type": "command", "target": "true"}},
                                "schedule": [{"time": "08:30", "action": "start", "days": [0, 1, 2, 3, 4]},
                                             {"time": "23:00", "action": "stop"}]})
        monday_0830 = datetime(2026, 12, 7, 8, 30)
        saturday_0830 = datetime(2026, 12, 12, 8, 30)
        self.assertEqual(saves.due_actions([it], monday_0830), [("s", "start")])
        self.assertEqual(saves.due_actions([it], saturday_0830), [])
        self.assertEqual(saves.due_actions([it], datetime(2026, 12, 12, 23, 0)), [("s", "stop")])


class DriveMatchTests(unittest.TestCase):
    def test_same_volume_cross_os(self):
        self.assertTrue(same_volume("1A2B3C4D5E6F7788", "5E6F7788"))   # NTFS: Linux 16 hane, Windows 8
        self.assertTrue(same_volume("AB12-CD34", "AB12CD34"))          # exFAT
        self.assertFalse(same_volume("AB12-CD34", "12345678"))

    def test_merge_fills_other_os_path(self):
        existing = {"_not": "yorum", "WIN_C": {"label": "Windows (C:)", "windows": "C:\\", "uuid": "5E6F7788"}}
        detected = [DetectedDrive("WIN_C_2", "Windows", "/run/media/u/1A2B", "ntfs", "1A2B3C4D5E6F7788",
                                  "/dev/disk/by-uuid/1A2B3C4D5E6F7788", "300G", True)]
        merged = merge_detected(existing, detected, "linux")
        self.assertEqual(list(merged), ["_not", "WIN_C"])
        self.assertEqual(merged["WIN_C"]["linux"], "/run/media/u/1A2B")
        self.assertEqual(merged["WIN_C"]["windows"], "C:\\")


    def test_merge_into_uuidless_example_win_c(self):
        existing = {"WIN_C": {"label": "Windows (C:)", "linux": "/mnt/windows", "windows": "C:\\"}}
        detected = [DetectedDrive("WINDOWS", "Windows", "/run/media/u/1A2B", "ntfs", "1A2B3C4D5E6F7788", None, "", True)]
        merged = merge_detected(existing, detected, "linux")
        self.assertEqual(list(merged), ["WIN_C"])
        self.assertEqual(merged["WIN_C"]["linux"], "/run/media/u/1A2B")


class StoreScanTests(unittest.TestCase):
    def test_epic_from_mounted_windows_disk(self):
        win = Path(tempfile.mkdtemp()) / "WIN"
        (win / "Windows" / "System32").mkdir(parents=True)
        man = win / "ProgramData" / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
        man.mkdir(parents=True)
        (man / "a.item").write_text(json.dumps({"DisplayName": "Fortnite", "AppName": "Fortnite",
                                                "CatalogNamespace": "fn", "CatalogItemId": "4fe",
                                                "InstallLocation": "C:\\Program Files\\Epic Games\\Fortnite"}))
        games = scan_epic("linux", {"WIN_C": DriveSpec("WIN_C", linux=str(win))})
        self.assertEqual(games[0].name, "Fortnite")
        self.assertEqual(games[0].os_name, "windows")
        self.assertIn("fn%3A4fe%3AFortnite", games[0].profile["target"])
        self.assertEqual(games[0].profile["check_path"], "${WIN_C}/Program Files/Epic Games/Fortnite")

    def test_steam_appid(self):
        self.assertEqual(steam_appid_of("steam://rungameid/427520"), "427520")
        self.assertIsNone(steam_appid_of("https://x"))


if __name__ == "__main__":
    unittest.main()
