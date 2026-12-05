import json
import unittest

from tests.helpers import item, make_root

from launcher.core.config import ConfigManager
from launcher.core.errors import ConfigError
from launcher.core.schema import ITEM_SCHEMA, validate


class SchemaTests(unittest.TestCase):
    def test_valid_item(self):
        self.assertEqual(validate(item(), ITEM_SCHEMA), [])

    def test_unknown_field_and_bad_enum(self):
        bad = item()
        bad["category"] = "Oyunlar"
        bad["profiles"]["linux"]["targt"] = "x"
        msgs = " ".join(str(e) for e in validate(bad, ITEM_SCHEMA))
        self.assertIn("geçersiz değer 'Oyunlar'", msgs)
        self.assertIn("bilinmeyen alan(lar): targt", msgs)

    def test_comment_keys_allowed(self):
        it = item()
        it["_not"] = "yorum"
        it["profiles"]["linux"]["_aciklama"] = "yorum"
        self.assertEqual(validate(it, ITEM_SCHEMA), [])

    def test_empty_profiles(self):
        it = item()
        it["profiles"] = {}
        self.assertTrue(any("en az bir profil" in str(e) for e in validate(it, ITEM_SCHEMA)))


class ConfigManagerTests(unittest.TestCase):
    def test_loads_and_creates_backup(self):
        root = make_root([item("a"), item("b")])
        cm = ConfigManager(root)
        res = cm.load_apps()
        self.assertEqual([i.id for i in res.items], ["a", "b"])
        self.assertEqual(res.source, "primary")
        self.assertTrue(cm.backup_path.exists())

    def test_invalid_item_skipped_others_loaded(self):
        root = make_root([item("a"), {"id": "B!", "name": "x"}, item("a")])
        res = ConfigManager(root).load_apps()
        self.assertEqual([i.id for i in res.items], ["a"])
        self.assertEqual(len(res.errors), 2)  # şema hatası + tekrar eden kimlik
        self.assertFalse(res.read_only)

    def test_broken_json_falls_back_to_backup_and_is_read_only(self):
        root = make_root([item("a")])
        cm = ConfigManager(root)
        cm.load_apps()  # yedek oluşur
        cm.apps_path.write_text('{"items": [ {"id": "a",} ]}', encoding="utf-8")
        res = cm.load_apps()
        self.assertEqual(res.source, "backup")
        self.assertTrue(res.read_only)
        self.assertEqual([i.id for i in res.items], ["a"])
        self.assertIn("satır 1", res.errors[0])
        with self.assertRaises(ConfigError):
            cm.set_favorite("a", True)
        # Kullanıcının bozuk dosyasına dokunulmamış olmalı
        self.assertIn('"a",}', cm.apps_path.read_text(encoding="utf-8"))

    def test_windows_backslash_error_is_explained(self):
        root = make_root(raw_apps='{"items": [{"id": "x", "path": "C:\\Games"}]}')
        res = ConfigManager(root).load_apps()
        self.assertIn("kaçış karakteri", res.errors[0])

    def test_missing_falls_back_to_example(self):
        root = make_root()
        (root / "config" / "apps.example.json").write_text(json.dumps({"items": [item("ornek")]}))
        res = ConfigManager(root).load_apps()
        self.assertEqual([i.id for i in res.items], ["ornek"])
        self.assertTrue(any("örnek" in w for w in res.warnings))

    def test_set_favorite_preserves_other_fields(self):
        it = item("a")
        it["_not"] = "korunmalı"
        root = make_root([it])
        cm = ConfigManager(root)
        cm.load_apps()
        cm.set_favorite("a", True)
        data = json.loads(cm.apps_path.read_text(encoding="utf-8"))
        self.assertTrue(data["items"][0]["favorite"])
        self.assertEqual(data["items"][0]["_not"], "korunmalı")

    def test_settings_bad_values_partially_ignored(self):
        root = make_root([item()], settings={
            "command_timeout": -5,
            "bilinmeyen": 1,
            "drives": {"OK": {"linux": "/mnt/ok"}, "BAD": {"linux": 5}},
        })
        settings, errors = ConfigManager(root).load_settings()
        self.assertEqual(settings.command_timeout, 60.0)
        self.assertIn("OK", settings.drives)
        self.assertNotIn("BAD", settings.drives)
        self.assertTrue(errors)


if __name__ == "__main__":
    unittest.main()
