"""Diğer işletim sistemine yeniden başlatma (yalnızca bir sonraki açılış için, UEFI).

Linux  : `efibootmgr` ile Windows Boot Manager kaydı bulunur; `pkexec` (parola sorar) ile
         `efibootmgr --bootnext XXXX` + `systemctl reboot` çalıştırılır.
Windows: Yönetici izni (UAC) istenir; `bcdedit /enum firmware` içinden Linux kaydı
         (ubuntu, grub, fedora…) bulunur, `bcdedit /set {fwbootmgr} bootsequence {GUID}`
         ile yalnızca bir sonraki açılış ayarlanır ve bilgisayar yeniden başlatılır.

Kalıcı önyükleme sırası DEĞİŞMEZ; bir sonraki açılıştan sonra her şey eskisi gibi olur.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..i18n import _
from .errors import LauncherError

DEFAULT_LINUX_PATTERN = r"ubuntu|linux|grub|fedora|debian|arch|manjaro|mint|pop|opensuse|endeavour|garuda|nobara|zorin|elementary|shim"
DEFAULT_WINDOWS_PATTERN = r"windows boot manager|windows"


@dataclass
class BootEntry:
    entry_id: str     # Linux: "0000", Windows: "{guid}"
    label: str


def parse_efibootmgr(text: str) -> tuple[str | None, list[BootEntry]]:
    current = None
    entries: list[BootEntry] = []
    for line in text.splitlines():
        m = re.match(r"BootCurrent:\s*([0-9A-Fa-f]{4})", line)
        if m:
            current = m.group(1)
            continue
        m = re.match(r"Boot([0-9A-Fa-f]{4})\*?\s+(.+?)(?:\t|\s{2,}|$)", line)
        if m:
            entries.append(BootEntry(m.group(1), m.group(2).strip()))
    return current, entries


def parse_bcdedit_firmware(text: str) -> list[BootEntry]:
    """`bcdedit /enum firmware` çıktısı (dil bağımsız: GUID ve açıklama satırlarına bakar)."""
    entries: list[BootEntry] = []
    for block in re.split(r"\r?\n\s*\r?\n", text):
        guid = re.search(r"\{[0-9a-fA-F-]{36}\}", block)
        if not guid or "fwbootmgr" in block.lower():
            continue
        desc = ""
        for line in block.splitlines():
            parts = re.split(r"\s{2,}", line.strip(), maxsplit=1)
            if len(parts) == 2 and parts[0].lower() in ("description", "açıklama", "beschreibung", "description:"):
                desc = parts[1]
        entries.append(BootEntry(guid.group(0), desc or block.strip().splitlines()[-1]))
    return entries


def pick(entries: list[BootEntry], pattern: str, exclude: str | None = None) -> BootEntry | None:
    rx = re.compile(pattern, re.I)
    for e in entries:
        if e.entry_id != exclude and rx.search(e.label):
            return e
    return None


# --------------------------------------------------------------------------- #
# Linux → Windows
# --------------------------------------------------------------------------- #
def find_windows_entry(override: str = "") -> BootEntry:
    if not shutil.which("efibootmgr"):
        raise LauncherError(
            _("efibootmgr bulunamadı", "efibootmgr not found"),
            _("Önyükleme kayıtları okunamadı.", "Boot entries could not be read."),
            _("Kurun: sudo apt install efibootmgr (UEFI sistem gerekir)", "Install it: sudo apt install efibootmgr (requires UEFI)"),
            code="no_efibootmgr")
    cp = subprocess.run(["efibootmgr"], capture_output=True, text=True, timeout=10)
    if cp.returncode != 0:
        raise LauncherError(_("Önyükleme kayıtları okunamadı", "Could not read boot entries"),
                            cp.stderr.strip() or cp.stdout.strip(),
                            _("Sistem UEFI ile mi açıldı? (Eski BIOS/Legacy modunda desteklenmez.)",
                              "Was the system booted in UEFI mode? (Legacy BIOS is not supported.)"), code="efi")
    current, entries = parse_efibootmgr(cp.stdout)
    entry = pick(entries, re.escape(override) if override else DEFAULT_WINDOWS_PATTERN, exclude=current)
    if entry is None:
        raise LauncherError(
            _("Windows önyükleme kaydı bulunamadı", "Windows boot entry not found"),
            "\n".join(f"Boot{e.entry_id}: {e.label}" for e in entries),
            _("settings.json → \"reboot_target\" alanına listedeki doğru kaydın adını yazın.",
              "Put the correct entry name from the list into settings.json → \"reboot_target\"."),
            code="no_entry")
    return entry


def linux_reboot_command(entry: BootEntry) -> list[str]:
    return ["pkexec", "sh", "-c", f"efibootmgr --bootnext {entry.entry_id} >/dev/null && systemctl reboot"]


# --------------------------------------------------------------------------- #
# Windows → Linux
# --------------------------------------------------------------------------- #
_PS_TEMPLATE = r"""
$ErrorActionPreference = 'Stop'
$pattern = '__PATTERN__'
$blocks = ((bcdedit /enum firmware) -join "`n") -split "`n\s*`n"
$target = $null
foreach ($b in $blocks) {
  if ($b -match 'fwbootmgr') { continue }
  $g = [regex]::Match($b, '\{[0-9a-fA-F-]{36}\}')
  if ($g.Success -and $b -match $pattern) { $target = $g.Value; break }
}
if (-not $target) { Set-Content -Path '__ERR__' -Value ($blocks -join "`n---`n"); exit 2 }
bcdedit /set '{fwbootmgr}' bootsequence $target | Out-Null
shutdown /r /t 2
"""


def windows_reboot_script(override: str = "") -> tuple[Path, Path]:
    """Yükseltilmiş olarak çalışacak PowerShell betiğini yazar; (betik, hata dosyası) döndürür."""
    tmp = Path(tempfile.mkdtemp(prefix="cl-reboot-"))
    err = tmp / "error.txt"
    pattern = re.escape(override) if override else DEFAULT_LINUX_PATTERN
    script = tmp / "reboot-to-linux.ps1"
    script.write_text(_PS_TEMPLATE.replace("__PATTERN__", pattern.replace("'", "''")).replace("__ERR__", str(err)),
                      encoding="utf-8-sig")
    return script, err


def windows_reboot_command(script: Path) -> list[str]:
    inner = f"-NoProfile -ExecutionPolicy Bypass -File \"{script}\""
    return ["powershell", "-NoProfile", "-Command",
            f"try {{ $p = Start-Process powershell -Verb RunAs -Wait -PassThru -ArgumentList '{inner}'; exit $p.ExitCode }} "
            f"catch {{ exit 1223 }}"]


def explain_windows_result(rc: int, err_file: Path) -> LauncherError | None:
    if rc == 0:
        return None
    if rc == 1223:
        return LauncherError(_("Yönetici izni verilmedi", "Administrator permission was not granted"),
                             _("Yeniden başlatma iptal edildi.", "Reboot cancelled."), code="uac")
    details = err_file.read_text(encoding="utf-8", errors="replace")[:1500] if err_file.exists() else ""
    return LauncherError(
        _("Linux önyükleme kaydı bulunamadı", "Linux boot entry not found"), details,
        _("settings.json → \"reboot_target\" alanına Linux kaydının adını (ör. ubuntu) yazın.",
          "Put the Linux entry name (e.g. ubuntu) into settings.json → \"reboot_target\"."),
        code="no_entry")
