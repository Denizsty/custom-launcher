import unittest

from tests.helpers import ROOT, item, make_root

from launcher import strings as T
from launcher.core.config import ConfigManager
from launcher.core.errors import explain_exit_code
from launcher.core.models import AppItem, Status, category_label
from launcher.core.platform import PathResolver, check_item
from launcher.core.safety import scan_command
from launcher.core.schema import ITEM_SCHEMA, validate
from launcher.i18n import _, detect_system_language, get_language, set_language


class EnglishTests(unittest.TestCase):
    def setUp(self):
        set_language("en")

    def tearDown(self):
        set_language("tr")

    def test_basic_switch(self):
        self.assertEqual(_("Merhaba", "Hello"), "Hello")
        self.assertEqual(T.BTN_START, "▶ Launch")
        self.assertEqual(Status.UNMOUNTED.label, "Drive Not Mounted")
        set_language("tr")
        self.assertEqual(T.BTN_START, "▶ Başlat")

    def test_schema_messages(self):
        bad = item()
        bad["category"] = "Games!"
        bad["profiles"]["linux"]["targt"] = "x"
        msgs = " ".join(str(e) for e in validate(bad, ITEM_SCHEMA))
        self.assertIn("invalid value 'Games!'", msgs)
        self.assertIn("unknown field(s): targt", msgs)

    def test_english_category_names_accepted(self):
        it = item("eng")
        it["category"] = "Game"
        self.assertEqual(validate(it, ITEM_SCHEMA), [])
        parsed = AppItem.from_dict(it)
        self.assertEqual(parsed.category, "Oyun")  # içeride tek isim
        self.assertEqual(category_label(parsed.category), "Game")

    def test_check_and_exit_codes(self):
        it = AppItem.from_dict({"id": "x", "name": "X", "category": "Tool",
                                "profiles": {"linux": {"type": "executable", "target": "/no/such/file"}}})
        res = check_item(it, PathResolver({}, "linux", ROOT))
        self.assertIn("Target not found", res.message)
        self.assertIn("command not found", explain_exit_code(127, "linux"))

    def test_config_errors(self):
        root = make_root(raw_apps='{"items": [ {"id": "a",} ]}')
        res = ConfigManager(root).load_apps()
        self.assertIn("is not valid JSON", res.errors[0])
        self.assertIn("line 1", res.errors[0])

    def test_safety_reason(self):
        self.assertEqual(scan_command("rm -rf /tmp/x")[0].reason.split(" (")[0], "Recursive delete")

    def test_all_ui_strings_resolve(self):
        from launcher.strings import _STRINGS
        for key, (tr, en) in _STRINGS.items():
            self.assertTrue(tr and en, key)
            self.assertEqual(getattr(T, key), en)


class DetectTests(unittest.TestCase):
    def test_detect_from_env(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"LC_ALL": "tr_TR.UTF-8"}):
            self.assertEqual(detect_system_language(), "tr")
        with mock.patch.dict(os.environ, {"LC_ALL": "de_DE.UTF-8"}):
            self.assertEqual(detect_system_language(), "en")
        self.assertIn(get_language(), ("tr", "en"))


if __name__ == "__main__":
    unittest.main()
