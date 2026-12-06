"""v1.8: oyun kolu yön çözümü, Discord IPC, eklentiler, şablonlar (Qt gerektirmez)."""

from __future__ import annotations

import json
import os
import socket
import struct
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from launcher.core import gamepad, schema  # noqa: E402
from launcher.core.discord_rpc import OP_FRAME, OP_HANDSHAKE, DiscordPresence, activity_payload, encode  # noqa: E402
from launcher.core.plugins import PluginHost, PluginManager  # noqa: E402
from launcher.core.templates import load_templates, slug  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class GamepadTests(unittest.TestCase):
    def test_axes_to_dirs(self):
        self.assertEqual(gamepad._axes_to_dirs({0: -0.9, 1: 0.0}), {"left"})
        self.assertEqual(gamepad._axes_to_dirs({0: 0.2, 1: 0.9}), {"down"})
        self.assertEqual(gamepad._axes_to_dirs({6: 1.0, 7: -1.0}), {"right", "up"})
        self.assertEqual(gamepad._axes_to_dirs({0: 0.3, 1: -0.3}), set())

    def test_direction_repeat(self):
        events = []
        r = gamepad.GamepadReader(events.append)
        held: dict[str, float] = {}
        r._directions({"down"}, held)
        r._directions({"down"}, held)  # gecikme dolmadan tekrar yok
        self.assertEqual(events, ["down"])
        held["down"] = 0  # süre doldu
        r._directions({"down"}, held)
        self.assertEqual(events, ["down", "down"])
        r._directions(set(), held)
        self.assertEqual(held, {})


@unittest.skipIf(sys.platform.startswith("win"), "Unix soketi")
class DiscordTests(unittest.TestCase):
    def test_encode(self):
        data = encode(OP_HANDSHAKE, {"v": 1})
        op, length = struct.unpack("<II", data[:8])
        self.assertEqual((op, json.loads(data[8:])), (0, {"v": 1}))
        self.assertEqual(length, len(data) - 8)
        self.assertIsNone(activity_payload("", None)["args"]["activity"])
        self.assertEqual(activity_payload("Oyun", 100.0)["args"]["activity"]["timestamps"]["start"], 100)

    def test_handshake_and_activity_with_fake_discord(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "discord-ipc-0")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(path)
        srv.listen(1)
        got: list[tuple[int, dict]] = []
        done = threading.Event()

        def read(conn, n):
            buf = b""
            while len(buf) < n:
                chunk = conn.recv(n - len(buf))
                if not chunk:
                    raise ConnectionError
                buf += chunk
            return buf

        def serve():
            conn, _ = srv.accept()
            try:
                while True:
                    op, ln = struct.unpack("<II", read(conn, 8))
                    payload = json.loads(read(conn, ln))
                    got.append((op, payload))
                    reply = {"evt": "READY"} if op == OP_HANDSHAKE else {"cmd": "SET_ACTIVITY", "evt": None}
                    conn.sendall(encode(OP_FRAME, reply))
                    if op == OP_FRAME:
                        done.set()
            except (ConnectionError, OSError):
                pass

        threading.Thread(target=serve, daemon=True).start()
        old = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = tmp
        try:
            p = DiscordPresence("123456")
            p.set("Test Oyunu", 1000.0)
            self.assertTrue(done.wait(5))
            p.close()
        finally:
            if old is None:
                os.environ.pop("XDG_RUNTIME_DIR", None)
            else:
                os.environ["XDG_RUNTIME_DIR"] = old
            srv.close()
        self.assertEqual(got[0], (OP_HANDSHAKE, {"v": 1, "client_id": "123456"}))
        self.assertEqual(got[1][1]["args"]["activity"]["details"], "Test Oyunu")

    def test_no_discord_is_silent(self):
        old = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()
        try:
            p = DiscordPresence("1")
            p.set("x")
            p.close()
            p._thread.join(3)
            self.assertFalse(p._thread.is_alive())
        finally:
            if old is None:
                os.environ.pop("XDG_RUNTIME_DIR", None)
            else:
                os.environ["XDG_RUNTIME_DIR"] = old


class PluginTests(unittest.TestCase):
    def _host(self, logs):
        return PluginHost(log=logs.append, items=lambda: ["a"], launch=lambda i: logs.append(f"launch {i}"),
                          stop=lambda i: None, is_running=lambda i: False)

    def test_load_emit_and_isolate_errors(self):
        d = Path(tempfile.mkdtemp())
        (d / "iyi.py").write_text(
            "def setup(api):\n"
            "    api.log('hazır')\n"
            "    api.on('started', lambda item: api.launch(item))\n"
            "    api.on('started', lambda item: 1 / 0)\n"
            "    api.add_action('Selam', lambda: api.log('selam'))\n", encoding="utf-8")
        (d / "bozuk.py").write_text("def setup(api):\n    raise RuntimeError('olmadı')\n", encoding="utf-8")
        (d / "setupsiz.py").write_text("x = 1\n", encoding="utf-8")
        (d / "_gizli.py").write_text("raise SystemExit\n", encoding="utf-8")
        logs: list[str] = []
        pm = PluginManager(d, d / "data", self._host(logs))
        infos = {i.name: i for i in pm.load_all()}
        self.assertEqual(set(infos), {"iyi", "bozuk", "setupsiz"})
        self.assertTrue(infos["iyi"].ok)
        self.assertIn("olmadı", infos["bozuk"].error)
        self.assertFalse(infos["setupsiz"].ok)
        pm.emit("started", "oyun")
        self.assertIn("launch oyun", logs)
        self.assertTrue(any("ZeroDivisionError" in m for m in logs))  # hata yutuldu, günlüğe yazıldı
        pm.run_action(0)
        self.assertIn("[iyi] selam", logs)

    def test_ensure_dir_writes_example(self):
        d = Path(tempfile.mkdtemp()) / "plugins"
        pm = PluginManager(d, d, self._host([]))
        pm.ensure_dir()
        self.assertTrue((d / "ornek_eklenti.py.example").exists())
        self.assertEqual(pm.load_all(), [])  # .example yüklenmez


class TemplateTests(unittest.TestCase):
    def test_all_shipped_templates_are_valid_items(self):
        templates = load_templates(ROOT / "assets" / "templates")
        self.assertGreaterEqual(len(templates), 8)
        for t in templates:
            item = t.render({})
            errors = schema.validate(item, schema.ITEM_SCHEMA, "item")
            self.assertEqual(errors, [], f"{t.id}: {errors}")
            self.assertNotIn("{{", json.dumps(item), t.id)

    def test_render_substitutes_and_slugs(self):
        t = next(t for t in load_templates(ROOT / "assets" / "templates") if t.id == "systemd-user")
        item = t.render({"unit": "Şarkı Sunucusu.service"})
        self.assertEqual(item["profiles"]["linux"]["target"], "Şarkı Sunucusu.service")
        self.assertEqual(item["id"], "svc-sarki-sunucusu-service")
        self.assertEqual(slug("  !!  "), "oge")

    def test_user_templates_override_and_bad_files_skipped(self):
        d = Path(tempfile.mkdtemp())
        (d / "ssh.json").write_text(json.dumps({"name": "Benim SSH", "item": {"id": "x", "name": "x",
                                    "category": "Sunucu", "profiles": {}}}), encoding="utf-8")
        (d / "bozuk.json").write_text("{", encoding="utf-8")
        ts = {t.id: t for t in load_templates(ROOT / "assets" / "templates", d)}
        self.assertEqual(ts["ssh"].name, "Benim SSH")
        self.assertNotIn("bozuk", ts)


class SandboxAndUpdaterTests(unittest.TestCase):
    def test_outside_flatpak_nothing_is_wrapped(self):
        from launcher.core import sandbox

        sandbox.in_flatpak.cache_clear()
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FLATPAK_ID", None)
            sandbox.in_flatpak.cache_clear()
            self.assertEqual(sandbox.wrap_argv(["ls"], "/tmp", {"A": "1"}), ["ls"])
            self.assertEqual(sandbox.wrap_shell("echo hi", None, None), ("echo hi", True))
        sandbox.in_flatpak.cache_clear()

    def test_inside_flatpak_commands_go_to_host(self):
        from launcher.core import sandbox

        with unittest.mock.patch.object(sandbox, "in_flatpak", return_value=True):
            argv = sandbox.wrap_argv(["steam"], "/home/u", {"LAUNCHER_ITEM_ID": "x", "SECRET": "no"})
            self.assertEqual(argv[:3], ["flatpak-spawn", "--host", "--watch-bus"])
            self.assertIn("--directory=/home/u", argv)
            self.assertIn("--env=LAUNCHER_ITEM_ID=x", argv)
            self.assertNotIn("--env=SECRET=no", argv)
            self.assertEqual(argv[-1], "steam")
            cmd, shell = sandbox.wrap_shell("echo hi", None, None)
            self.assertFalse(shell)
            self.assertEqual(cmd[-3:], ["/bin/sh", "-c", "echo hi"])

    def test_appimage_update_targets_outer_file(self):
        from launcher.core import updater

        tmp = Path(tempfile.mkdtemp()) / "CustomLauncher-x86_64.AppImage"
        tmp.write_bytes(b"x")
        with unittest.mock.patch.dict(os.environ, {"APPIMAGE": str(tmp)}), \
                unittest.mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(updater.asset_name(), updater.APPIMAGE_ASSET)
            self.assertEqual(updater.self_binary(), tmp)
            self.assertEqual(updater.install_mode(tmp.parent), "exe")
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("APPIMAGE", None)
            with unittest.mock.patch.object(sys, "frozen", True, create=True):
                expected = "exe" if os.name == "nt" else "manual"
                self.assertEqual(updater.install_mode(tmp.parent), expected)
                self.assertEqual(updater.asset_name(), updater.EXE_ASSET)


if __name__ == "__main__":
    unittest.main()
