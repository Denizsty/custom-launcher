"""Komut satırı modu: arayüz olmadan doğrulama, listeleme ve çalıştırma."""

from __future__ import annotations

import sys
from pathlib import Path

from .context import AppContext
from .core.errors import LauncherError
from .core.models import CATEGORY_ICONS, OS_LABELS, Status
from .core.runner import RunnerCallbacks

_STATUS_MARK = {
    Status.READY: "✔",
    Status.RUNNING: "▶",
    Status.MISSING: "✘",
    Status.UNMOUNTED: "⏏",
    Status.NO_PROFILE: "–",
    Status.ERROR: "!",
}


def cmd_check(root: Path, app_dir: Path) -> int:
    """Yapılandırmayı doğrular, sürücü ve öğe durumlarını yazdırır."""
    ctx = AppContext(root, app_dir=app_dir)
    report = ctx.last_report
    print(f"Aktif işletim sistemi: {OS_LABELS[ctx.os_name]}")
    print(f"Yapılandırma dizini  : {root / 'config'}")
    print(f"Yapılandırma kaynağı : {report.apps.source}  ({len(ctx.items)} geçerli öğe)\n")
    if ctx.settings.drives:
        print("Sürücüler:")
        for ds in ctx.drive_statuses():
            print(f"  {'✔' if ds.mounted else '✘'} {ds.message}")
        print()
    print("Öğeler:")
    for item in ctx.items:
        res = ctx.check(item)
        icon = CATEGORY_ICONS.get(item.category, "")
        print(f"  {_STATUS_MARK.get(res.status, '?')} {icon} {item.name:<28} [{res.status.label}]")
        if res.status != Status.READY:
            for line in res.message.splitlines():
                print(f"        {line}")
        for w in res.warnings:
            print(f"        ⚠ {w}")
    for w in report.warnings:
        print(f"\n⚠ {w}")
    if report.errors:
        print("\nHatalar:")
        for e in report.errors:
            print(f"  ✘ {e}")
        return 1
    return 0


def cmd_run(root: Path, app_dir: Path, item_id: str, dry_run: bool, assume_yes: bool) -> int:
    """Tek bir öğeyi terminalden çalıştırır, çıktısını canlı yazdırır."""
    exit_holder: dict[str, int | None] = {"rc": None}

    def on_output(_id: str, stream: str, text: str) -> None:
        prefix = {"stderr": "[stderr] ", "error": "[HATA] ", "info": "» "}.get(stream, "")
        print(f"{prefix}{text}", file=sys.stderr if stream in ("stderr", "error") else sys.stdout, flush=True)

    def on_finished(_id: str, rc: int | None, _rt: float) -> None:
        exit_holder["rc"] = rc

    ctx = AppContext(root, RunnerCallbacks(on_output=on_output, on_finished=on_finished),
                     app_dir=app_dir)
    item = ctx.items_by_id.get(item_id)
    if item is None:
        print(f"'{item_id}' kimlikli öğe bulunamadı. Mevcut: {', '.join(ctx.items_by_id) or '-'}", file=sys.stderr)
        return 2
    check = ctx.check(item)
    try:
        plan = ctx.plan(item)
    except LauncherError as exc:
        print(exc.full_text(), file=sys.stderr)
        return 2

    if dry_run or ctx.settings.dry_run:
        print("DRY-RUN — hiçbir şey çalıştırılmayacak.\n")
        print(plan.describe())
        if not check.ok:
            print(f"\nDurum: {check.status.label}\n{check.message}")
        return 0
    if not check.ok:
        print(f"Başlatılamaz — {check.status.label}:\n{check.message}", file=sys.stderr)
        return 3
    if plan.findings and ctx.settings.confirm_dangerous and not assume_yes:
        print(plan.describe())
        if not sys.stdin.isatty():
            print("\nTehlikeli komut içeriyor; onay için --yes kullanın.", file=sys.stderr)
            return 4
        answer = input("\nTehlikeli komutlar var. Yine de çalıştırılsın mı? [e/H] ").strip().lower()
        if answer not in ("e", "evet", "y", "yes"):
            print("İptal edildi.")
            return 4

    thread = ctx.runner.launch(plan)
    try:
        thread.join()
    except KeyboardInterrupt:
        print("\nDurduruluyor…")
        ctx.runner.stop(item_id)
        thread.join()
    rc = exit_holder["rc"]
    return 1 if rc is None else (0 if rc == 0 else 1)


def cmd_list(root: Path, app_dir: Path) -> int:
    ctx = AppContext(root, app_dir=app_dir)
    for item in ctx.items:
        star = "★" if item.favorite else " "
        profiles = "/".join(item.profiles)
        print(f"{star} {item.id:<24} {item.category:<7} {profiles:<14} {item.name}")
    return 0
