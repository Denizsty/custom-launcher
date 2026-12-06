import http.server
import json
import tempfile
import threading
import unittest
import zipfile
from functools import partial
from pathlib import Path
from unittest import mock

from tests.helpers import item, make_root

from launcher.core import backup
from launcher.core.bootswitch import parse_bcdedit_firmware, parse_efibootmgr, pick, DEFAULT_LINUX_PATTERN, DEFAULT_WINDOWS_PATTERN
from launcher.core.config import ConfigManager, slugify
from launcher.core.errors import ConfigError
from launcher.core.games import parse_vdf, scan_steam, to_alias_path
from launcher.core.history import History
from launcher.core.models import DriveSpec
from launcher.core.monitor import check_health
from launcher.core.scanner import parse_desktop_file


class ScannerTests(unittest.TestCase):
    def write(self, text: str) -> Path:
        p = Path(tempfile.mkdtemp()) / "app.desktop"
        p.write_text(text, encoding="utf-8")
        return p

    def test_parse_desktop(self):
        c = parse_desktop_file(self.write(
            "[Desktop Entry]\nType=Application\nName=Sober\nComment=Roblox\nIcon=org.vinegarhq.Sober\n"
            "Exec=env FOO=1 flatpak run org.vinegarhq.Sober %U\nCategories=Game;\n"))
        self.assertEqual(c.category, "Oyun")
        self.assertEqual(c.profile["target"], "flatpak")
        self.assertEqual(c.profile["args"], ["run", "org.vinegarhq.Sober"])
        self.assertEqual(c.profile["env"], {"FOO": "1"})
        self.assertEqual(c.source, "flatpak")
        self.assertEqual(c.to_item()["id"], "sober")

    def test_hidden_and_settings_skipped(self):
        self.assertIsNone(parse_desktop_file(self.write("[Desktop Entry]\nType=Application\nName=X\nExec=x\nNoDisplay=true\n")))
        self.assertIsNone(parse_desktop_file(self.write("[Desktop Entry]\nType=Application\nName=X\nExec=x\nCategories=Settings;\n")))

    def test_slugify_turkish(self):
        self.assertEqual(slugify("Küçük Resim Önbelleği"), "kucuk-resim-onbellegi")
        self.assertEqual(slugify("Counter-Strike 2"), "counter-strike-2")


class SteamTests(unittest.TestCase):
    def test_vdf_and_scan_with_drive_alias(self):
        tmp = Path(tempfile.mkdtemp())
        win = tmp / "WIN"
        root = win / "Program Files (x86)" / "Steam"
        apps = root / "steamapps"
        (apps / "common" / "Factorio").mkdir(parents=True)
        (apps / "libraryfolders.vdf").write_text('"libraryfolders"\n{\n "0"\n {\n  "path" "%s"\n }\n}\n' % str(root).replace("\\", "\\\\"))
        (apps / "appmanifest_427520.acf").write_text('"AppState"\n{\n "appid" "427520"\n "name" "Factorio"\n "installdir" "Factorio"\n}\n')
        (apps / "appmanifest_1628350.acf").write_text('"AppState"\n{\n "appid" "1628350"\n "name" "Steam Linux Runtime 3.0 (sniper)"\n "installdir" "x"\n}\n')
        drives = {"WIN_C": DriveSpec("WIN_C", linux=str(win))}
        with mock.patch.object(Path, "home", return_value=tmp / "bos-ev"):  # gerçek Steam'i görmesin
            games = scan_steam("linux", drives)
        self.assertEqual([g.name for g in games], ["Factorio"])
        self.assertEqual(games[0].profile["target"], "steam://rungameid/427520")
        self.assertEqual(games[0].profile["check_path"], "${WIN_C}/Program Files (x86)/Steam/steamapps/common/Factorio")

    def test_parse_vdf_nested(self):
        d = parse_vdf('"a"\n{\n "b" "1"\n "c"\n {\n  "d" "x y"\n }\n}')
        self.assertEqual(d, {"a": {"b": "1", "c": {"d": "x y"}}})

    def test_alias_longest_root(self):
        drives = {"A": DriveSpec("A", linux="/mnt"), "B": DriveSpec("B", linux="/mnt/win")}
        self.assertEqual(to_alias_path("/mnt/win/Games/x", drives, "linux"), "${B}/Games/x")
        self.assertEqual(to_alias_path("/home/u/x", drives, "linux"), "/home/u/x")


class BootTests(unittest.TestCase):
    EFI = ("BootCurrent: 0004\nTimeout: 1 seconds\nBootOrder: 0004,0000\n"
           "Boot0000* Windows Boot Manager\tHD(1,GPT,...)/\\EFI\\MICROSOFT\\BOOT\\BOOTMGFW.EFI\n"
           "Boot0004* Ubuntu\tHD(1,GPT,...)/\\EFI\\UBUNTU\\SHIMX64.EFI\n")
    BCD = ("Firmware Boot Manager\n---------------------\nidentifier              {fwbootmgr}\ndisplayorder            {11111111-1111-1111-1111-111111111111}\n\n"
           "Firmware Application (101fffff)\n-------------------------------\nidentifier              {11111111-1111-1111-1111-111111111111}\ndescription             Windows Boot Manager\n\n"
           "Firmware Application (101fffff)\n-------------------------------\ntanımlayıcı             {22222222-2222-2222-2222-222222222222}\naçıklama                ubuntu\n")

    def test_efibootmgr(self):
        current, entries = parse_efibootmgr(self.EFI)
        self.assertEqual(current, "0004")
        self.assertEqual(pick(entries, DEFAULT_WINDOWS_PATTERN, exclude=current).entry_id, "0000")

    def test_bcdedit_turkish_and_english(self):
        entries = parse_bcdedit_firmware(self.BCD)
        self.assertEqual(len(entries), 2)  # fwbootmgr bloğu atlanır
        self.assertEqual(pick(entries, DEFAULT_LINUX_PATTERN).entry_id, "{22222222-2222-2222-2222-222222222222}")


class CrudTests(unittest.TestCase):
    def setUp(self):
        self.root = make_root([item("a"), item("b")])
        self.cm = ConfigManager(self.root)
        self.cm.load_apps()

    def test_add_unique_id_update_delete_move(self):
        ids = self.cm.add_items([item("a"), {**item("x"), "name": "Yeni Öğe", "id": ""}])
        self.assertEqual(ids, ["a-2", "yeni-oge"])
        raw = self.cm.raw_item("b")
        raw["name"] = "Bee"
        raw["_not"] = "korunur"
        self.cm.update_item("b", raw)
        self.cm.move_item("b", "a")
        self.cm.delete_item("a-2")
        data = json.loads(self.cm.apps_path.read_text())
        self.assertEqual([i["id"] for i in data["items"]], ["b", "a", "yeni-oge"])
        self.assertEqual(data["items"][0]["_not"], "korunur")

    def test_invalid_item_rejected(self):
        with self.assertRaises(ConfigError):
            self.cm.add_items([{"id": "z", "name": "Z", "category": "Yok", "profiles": {}}])

    def test_groups_and_rename_propagates(self):
        gid = self.cm.save_group({"name": "Oyun Modu", "items": ["a", "b"]})
        self.assertEqual(gid, "oyun-modu")
        raw = self.cm.raw_item("a")
        raw["id"] = "aa"
        self.cm.update_item("a", raw)
        res = self.cm.load_apps()
        self.assertEqual(res.groups[0].items, ["aa", "b"])
        self.cm.delete_item("b")
        self.assertEqual(self.cm.load_apps().groups[0].items, ["aa"])


class BackupTests(unittest.TestCase):
    def test_snapshot_restore_zip(self):
        root = make_root([item("a")])
        cm = ConfigManager(root)
        cm.load_apps()
        self.assertIsNotNone(backup.snapshot(root))
        self.assertIsNone(backup.snapshot(root))  # değişmediyse yeni kopya yok
        first = backup.list_snapshots(root)[0].path
        cm.add_items([item("b")])
        backup.restore(root, first)
        self.assertEqual([i.id for i in cm.load_apps().items], ["a"])
        z = Path(tempfile.mkdtemp()) / "y.zip"
        self.assertGreaterEqual(backup.export_zip(root, z), 2)
        other = make_root([item("q")])
        backup.import_zip(other, z)
        self.assertEqual([i.id for i in ConfigManager(other).load_apps().items], ["a"])

    def test_import_rejects_bad_zip(self):
        z = Path(tempfile.mkdtemp()) / "bad.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("config/apps.json", "{bozuk")
        with self.assertRaises(ConfigError):
            backup.import_zip(make_root([item("a")]), z)

    def test_move_config_writes_pointer(self):
        root = make_root([item("a")])
        dest = Path(tempfile.mkdtemp()) / "ortak"
        pointer = Path(tempfile.mkdtemp()) / "location.json"
        backup.move_config(root, dest, pointer)
        self.assertTrue((dest / "config" / "apps.json").exists())
        self.assertEqual(json.loads(pointer.read_text())["root"], str(dest))


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class MonitorTests(unittest.TestCase):
    def test_health_http_and_port(self):
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=tempfile.mkdtemp()))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        try:
            self.assertTrue(check_health({"url": f"http://127.0.0.1:{port}/"})[0])
            self.assertTrue(check_health({"port": port})[0])
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertFalse(check_health({"port": port}, timeout=0.5)[0])

    def test_daily_history(self):
        h = History(Path(tempfile.mkdtemp()) / "h.json")
        h.record_start("x", 5)
        h.record_exit("x", 0, 120)
        days = h.daily(3)
        self.assertEqual(len(days), 3)
        self.assertEqual(days[-1][1]["x"], 120)


if __name__ == "__main__":
    unittest.main()
