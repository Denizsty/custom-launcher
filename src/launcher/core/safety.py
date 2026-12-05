"""Tehlikeli / yıkıcı kabuk komutlarının tespiti.

Bu bir güvenlik sınırı DEĞİLDİR; kullanıcının kendi yazdığı yapılandırmadaki
yanlışlıkları yakalayıp onay istemek için basit bir uyarı katmanıdır.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    phase: str      # pre | main | post
    command: str
    reason: str

    def __str__(self) -> str:
        return f"[{PHASE_LABELS.get(self.phase, self.phase)}] {self.reason}\n    → {self.command}"


PHASE_LABELS = {"pre": "Önce", "main": "Ana", "post": "Sonra"}

_I = re.IGNORECASE
DANGEROUS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Linux / POSIX
    (re.compile(r"\brm\s+(-[a-z]*\s+)*-[a-z]*r[a-z]*\b|\brm\s+(-[a-z]*\s+)*--recursive", _I),
     "Özyinelemeli silme (rm -r): klasörleri geri dönüşümsüz siler"),
    (re.compile(r"\brm\s+[^|;&]*\s/(\s|$|\*)"), "Kök dizin (/) üzerinde silme"),
    (re.compile(r"\bmkfs(\.\w+)?\b"), "Dosya sistemi biçimlendirme (mkfs)"),
    (re.compile(r"\bdd\b[^|;&]*\bof=/dev/"), "Bir diske doğrudan yazma (dd of=/dev/…)"),
    (re.compile(r">\s*/dev/(sd|nvme|hd|vd|mmcblk)"), "Disk aygıtının üzerine yazma"),
    (re.compile(r"\b(wipefs|shred|sgdisk|fdisk|parted|blkdiscard)\b"), "Disk bölümleme / silme aracı"),
    (re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}"), "Fork bombası"),
    (re.compile(r"\bchmod\s+(-[a-zA-Z]*R[a-zA-Z]*\s+)?[0-7]*777\s+/(\s|$)"), "Kök dizinde izinleri açma"),
    (re.compile(r"\bch(own|mod)\s+-[a-zA-Z]*R"), "Özyinelemeli izin / sahiplik değişikliği"),
    (re.compile(r"\b(shutdown|poweroff|reboot|halt)\b|\bsystemctl\s+(poweroff|reboot|halt)"),
     "Sistemi kapatma / yeniden başlatma"),
    (re.compile(r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba|z|da)?sh\b"),
     "İnternetten indirilen betiği doğrudan çalıştırma"),
    (re.compile(r"\bsudo\b"), "Yönetici (sudo) yetkisiyle komut"),
    (re.compile(r"\bmv\s+[^|;&]*\s/dev/null\b"), "Dosyayı /dev/null'a taşıma"),
    (re.compile(r"\bgit\s+(clean\s+-[a-z]*f|reset\s+--hard|push\s+[^|;&]*--force)", _I),
     "Geri alınamaz git işlemi"),
    # Windows
    (re.compile(r"\bformat\s+[a-z]:", _I), "Sürücü biçimlendirme (format)"),
    (re.compile(r"\b(del|erase)\b[^|&]*\s/[sq]\b", _I), "Toplu dosya silme (del /s /q)"),
    (re.compile(r"\b(rd|rmdir)\b[^|&]*\s/s\b", _I), "Klasör ağacını silme (rd /s)"),
    (re.compile(r"\bRemove-Item\b[^|;]*-Recurse", _I), "Özyinelemeli silme (Remove-Item -Recurse)"),
    (re.compile(r"\b(diskpart|bcdedit|bootrec)\b", _I), "Disk / önyükleme yapılandırması (çift önyüklemeyi bozabilir)"),
    (re.compile(r"\breg\s+delete\b", _I), "Kayıt defterinden silme"),
    (re.compile(r"\b(iwr|Invoke-WebRequest|irm|Invoke-RestMethod)\b[^|]*\|\s*(iex|Invoke-Expression)\b", _I),
     "İnternetten indirilen betiği doğrudan çalıştırma"),
    (re.compile(r"\bStop-Computer\b|\bRestart-Computer\b", _I), "Sistemi kapatma / yeniden başlatma"),
]


def scan_command(command: str, phase: str = "main") -> list[Finding]:
    """Tek bir komut metnindeki tehlikeli kalıpları bulur."""
    findings: list[Finding] = []
    seen: set[str] = set()
    for pattern, reason in DANGEROUS_PATTERNS:
        if pattern.search(command) and reason not in seen:
            seen.add(reason)
            findings.append(Finding(phase, command, reason))
    return findings
