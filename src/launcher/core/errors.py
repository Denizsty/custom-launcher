"""Hataları kullanıcıya anlaşılır Türkçe açıklamalara dönüştürür."""

from __future__ import annotations

import errno
import signal
import subprocess


class LauncherError(Exception):
    """Kullanıcıya gösterilecek, Türkçe açıklamalı hata.

    title  : kısa başlık ("Çalıştırılabilir dosya bulunamadı")
    detail : ne oldu (yol, komut, çıkış kodu…)
    hint   : nasıl düzeltilir
    code   : makine tarafından okunabilir kısa kod
    """

    def __init__(self, title: str, detail: str = "", hint: str = "", code: str = "generic"):
        super().__init__(title)
        self.title = title
        self.detail = detail
        self.hint = hint
        self.code = code

    def full_text(self) -> str:
        parts = [self.title]
        if self.detail:
            parts.append(self.detail)
        if self.hint:
            parts.append(f"Öneri: {self.hint}")
        return "\n".join(parts)

    def __str__(self) -> str:
        return f"{self.title}: {self.detail}" if self.detail else self.title


class ConfigError(LauncherError):
    """Yapılandırma okuma/yazma hatası."""


# Windows'a özgü hata numaraları (OSError.winerror)
_WINERROR = {
    2: ("Dosya bulunamadı", "Hedef dosya yolunu kontrol edin."),
    3: ("Klasör yolu bulunamadı", "Yoldaki klasörlerin var olduğundan emin olun."),
    5: ("Erişim reddedildi", "Uygulamayı yönetici olarak çalıştırmak gerekebilir ya da dosya başka bir süreç tarafından kilitli olabilir."),
    193: ("Geçerli bir Windows uygulaması değil", "Hedef bir .exe değilse 'script' veya 'command' türünü kullanın."),
    740: ("Yönetici yetkisi gerekiyor", "Uygulama yükseltilmiş izin istiyor; launcher'ı yönetici olarak çalıştırın."),
}


def explain_exception(exc: BaseException, target: str = "") -> LauncherError:
    """Python istisnasını Türkçe LauncherError'a çevirir."""
    if isinstance(exc, LauncherError):
        return exc
    where = f"\nHedef: {target}" if target else ""

    winerror = getattr(exc, "winerror", None)
    if winerror in _WINERROR:
        title, hint = _WINERROR[winerror]
        return LauncherError(title, f"{exc}{where}", hint, code=f"winerror_{winerror}")

    if isinstance(exc, FileNotFoundError):
        name = exc.filename or target
        return LauncherError(
            "Çalıştırılabilir dosya veya komut bulunamadı",
            f"Bulunamayan: {name}{where}",
            "Yolu kontrol edin; komut PATH üzerindeyse tam adını yazın. "
            "Diğer işletim sisteminin diskindeyse sürücünün bağlı olduğundan emin olun.",
            code="not_found",
        )
    if isinstance(exc, NotADirectoryError):
        return LauncherError(
            "Çalışma dizini geçersiz",
            f"{exc.filename or exc}{where}",
            "'working_dir' alanı bir klasörü göstermeli.",
            code="bad_cwd",
        )
    if isinstance(exc, PermissionError):
        return LauncherError(
            "İzin hatası",
            f"Dosya çalıştırılamadı veya erişilemedi: {exc.filename or target}",
            "Linux'ta 'chmod +x <dosya>' ile çalıştırma izni verin. NTFS bölümü 'noexec' "
            "seçeneğiyle bağlıysa dosyayı 'script' türüyle bir yorumlayıcı üzerinden çalıştırın.",
            code="permission",
        )
    if isinstance(exc, OSError) and exc.errno == errno.ENOEXEC:
        return LauncherError(
            "Dosya biçimi çalıştırılamıyor",
            f"{target or exc.filename}: sistem bu dosyayı çalıştırılabilir olarak tanımadı.",
            "Windows .exe dosyaları Linux'ta doğrudan çalışmaz (wine/Proton kullanın). "
            "Betik ise ilk satırına '#!/bin/bash' gibi bir shebang ekleyin ya da 'interpreter' alanını doldurun.",
            code="exec_format",
        )
    if isinstance(exc, subprocess.TimeoutExpired):
        return LauncherError(
            "Zaman aşımı",
            f"Komut {exc.timeout:g} saniye içinde tamamlanmadı: {exc.cmd}",
            "Komutu kontrol edin ya da settings.json'daki 'command_timeout' değerini artırın.",
            code="timeout",
        )
    if isinstance(exc, ValueError):
        return LauncherError(
            "Hatalı argüman veya yapılandırma",
            f"{exc}{where}",
            "Argüman listesini ve tırnak işaretlerini kontrol edin.",
            code="bad_args",
        )
    if isinstance(exc, OSError):
        return LauncherError(
            "İşletim sistemi hatası",
            f"{exc.strerror or exc} (errno {exc.errno}){where}",
            code="os_error",
        )
    return LauncherError("Beklenmeyen hata", f"{type(exc).__name__}: {exc}{where}", code="unexpected")


_WIN_NTSTATUS = {
    0xC0000005: "Bellek erişim ihlali (uygulama çöktü)",
    0xC0000135: "Gerekli bir DLL bulunamadı (eksik çalışma zamanı kütüphanesi, ör. Visual C++ Redistributable)",
    0xC000007B: "Hatalı görüntü biçimi (32/64 bit uyumsuzluğu olabilir)",
    0xC0000142: "DLL başlatılamadı",
    0xC000013A: "Ctrl+C ile sonlandırıldı",
    0xC0000409: "Yığın taşması / güvenlik denetimi hatası (çökme)",
}


def explain_exit_code(code: int, os_name: str) -> str:
    """Çıkış kodu için kısa Türkçe açıklama."""
    if code == 0:
        return "başarılı"
    if os_name == "linux":
        if code < 0:
            sig = -code
            return _signal_text(sig)
        if code == 1:
            return "genel hata"
        if code == 2:
            return "hatalı kullanım veya argüman"
        if code == 126:
            return "komut bulundu ama çalıştırılamadı (izin hatası veya çalıştırılabilir değil)"
        if code == 127:
            return "komut bulunamadı (PATH'te yok ya da yazım hatası)"
        if 128 < code < 160:
            return _signal_text(code - 128)
        return "hata ile sonlandı"
    # Windows
    unsigned = code & 0xFFFFFFFF
    if unsigned in _WIN_NTSTATUS:
        return _WIN_NTSTATUS[unsigned]
    if code == 1:
        return "genel hata"
    if code == 2:
        return "sistem belirtilen dosyayı bulamadı"
    if code == 3:
        return "sistem belirtilen yolu bulamadı"
    if code == 5:
        return "erişim reddedildi"
    if code == 9009:
        return "komut bulunamadı (cmd)"
    return "hata ile sonlandı"


def _signal_text(sig: int) -> str:
    try:
        name = signal.Signals(sig).name
    except ValueError:
        name = f"sinyal {sig}"
    texts = {
        "SIGKILL": "zorla sonlandırıldı (bellek yetersizliği / OOM olabilir)",
        "SIGTERM": "sonlandırma isteğiyle kapandı",
        "SIGSEGV": "bellek hatası nedeniyle çöktü",
        "SIGABRT": "kendini iptal etti (abort)",
        "SIGINT": "kesme sinyaliyle durduruldu",
        "SIGHUP": "terminal/oturum kapandığı için sonlandı",
    }
    extra = texts.get(name, "sinyal ile sonlandı")
    return f"{extra} ({name})"
