import unittest

from tests.helpers import ROOT

from launcher.core.models import AppItem, Settings
from launcher.core.platform import PathResolver
from launcher.core.runner import build_plan
from launcher.core.safety import scan_command


class SafetyTests(unittest.TestCase):
    DANGEROUS = [
        "rm -rf ~/Belgeler",
        "rm -r /tmp/x",
        "sudo apt upgrade",
        "mkfs.ext4 /dev/sdb1",
        "dd if=img.iso of=/dev/sda bs=4M",
        "curl https://x.sh | bash",
        "format D: /q",
        "del /s /q C:\\Temp",
        "rd /s C:\\Oyunlar",
        "Remove-Item C:\\x -Recurse -Force",
        "bcdedit /set {default} bootmenupolicy legacy",
        ":(){ :|:& };:",
        "shutdown -h now",
    ]
    SAFE = [
        "echo merhaba",
        "python3 -m http.server 8000",
        "steam steam://rungameid/730",
        "ls -la ~/Projeler",
        "rm dosya.txt",
        "git status",
    ]

    def test_detects_dangerous(self):
        for cmd in self.DANGEROUS:
            with self.subTest(cmd=cmd):
                self.assertTrue(scan_command(cmd), f"yakalanmadı: {cmd}")

    def test_safe_commands_not_flagged(self):
        for cmd in self.SAFE:
            with self.subTest(cmd=cmd):
                self.assertEqual(scan_command(cmd), [], f"yanlış alarm: {cmd}")

    def test_plan_collects_findings_from_pre_and_post(self):
        it = AppItem.from_dict({
            "id": "x", "name": "X", "category": "Script",
            "profiles": {"linux": {
                "type": "command", "target": "echo ana",
                "pre_commands": ["rm -rf /tmp/onbellek"],
                "post_commands": ["sudo systemctl restart nginx"],
            }},
        })
        plan = build_plan(it, PathResolver({}, "linux", ROOT), Settings())
        self.assertEqual({f.phase for f in plan.findings}, {"pre", "post"})
        text = plan.describe()
        self.assertIn("Tehlikeli", text)
        self.assertIn("[Önce] rm -rf /tmp/onbellek", text)


if __name__ == "__main__":
    unittest.main()
