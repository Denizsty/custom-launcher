"""Komut satırı argümanlarını işler; GUI veya CLI modunu başlatır."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from launcher import __version__
from launcher.logging_setup import setup_logging
from launcher.paths import APP_DIR, bootstrap, resolve_root


def _ensure_std_streams() -> None:
    """Konsolsuz (windowed) exe'de sys.stdout/stderr None olur; print ve logging çökmesin."""
    import os

    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115


def main() -> int:
    _ensure_std_streams()
    parser = argparse.ArgumentParser(description="Custom Launcher — dual-boot uygulama başlatıcı")
    parser.add_argument("--dry-run", action="store_true", help="Sadece ne çalışacağını göster, çalıştırma")
    parser.add_argument("--check", action="store_true", help="Yapılandırmayı ve yolları doğrula")
    parser.add_argument("--list", action="store_true", help="Öğeleri listele")
    parser.add_argument("--run", metavar="ID", help="Belirtilen öğeyi terminalden çalıştır")
    parser.add_argument("--yes", action="store_true", help="Tehlikeli komut onayını atla (--run ile)")
    parser.add_argument("--where", action="store_true", help="Yapılandırma dizinini yazdır")
    parser.add_argument("--root", type=Path, default=None,
                        help="Yapılandırma kök dizini (config/ ve data/ burada). Varsayılan: kullanıcı dizini")
    parser.add_argument("-v", "--verbose", action="store_true", help="Ayrıntılı konsol logu")
    parser.add_argument("--version", action="version", version=f"Custom Launcher {__version__}")
    args = parser.parse_args()

    root = resolve_root(args.root)
    notes = bootstrap(root)
    setup_logging(root / "data", verbose=args.verbose)
    for note in notes:
        print(note, file=sys.stderr)

    if args.where:
        print(root)
        return 0
    if args.check or args.list or args.run:
        from launcher import cli

        if args.check:
            return cli.cmd_check(root, APP_DIR)
        if args.list:
            return cli.cmd_list(root, APP_DIR)
        return cli.cmd_run(root, APP_DIR, args.run, args.dry_run, args.yes)

    try:
        from launcher.ui.app import run_gui
    except ImportError as exc:
        print(
            f"Arayüz başlatılamadı: PySide6 bulunamadı ({exc}).\n"
            "Kurulum: pip install PySide6   (veya install.sh / install.ps1)",
            file=sys.stderr,
        )
        return 1
    return run_gui(root, APP_DIR, dry_run=args.dry_run)

