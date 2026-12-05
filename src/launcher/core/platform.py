"""İşletim sistemi algılama, dual-boot yol çözümü ve sürücü/yol doğrulama."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from .errors import LauncherError
from .models import OS_LABELS, AppItem, DriveSpec, Profile, Status

PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def current_os() -> str:
    """Aktif işletim sistemini 'linux' veya 'windows' olarak döndürür."""
    return "windows" if sys.platform.startswith("win") else "linux"


# --------------------------------------------------------------------------- #
# Yol çözümü
# --------------------------------------------------------------------------- #
class PathResolver:
    """`${WIN_C}/Games/x.exe` gibi yer tutucuları aktif OS'e göre çözer.

    Öncelik: settings.json'daki sürücü takma adları → HOME / LAUNCHER →
    ortam değişkenleri. Sonra `~` genişletilir.
    """

    def __init__(self, drives: dict[str, DriveSpec], os_name: str, launcher_root: Path):
        self.drives = drives
        self.os_name = os_name
        self.launcher_root = launcher_root

    def referenced_drives(self, text: str | None) -> list[DriveSpec]:
        if not text:
            return []
        return [self.drives[n] for n in PLACEHOLDER_RE.findall(text) if n in self.drives]

    def expand_text(self, text: str) -> str:
        """Yer tutucuları çözer; yol ayırıcılarına dokunmaz (komut ve argümanlar için)."""

        def repl(m: re.Match[str]) -> str:
            name = m.group(1)
            if name in self.drives:
                root = self.drives[name].root_for(self.os_name)
                if not root:
                    raise LauncherError(
                        f"'{name}' sürücüsünün {OS_LABELS[self.os_name]} yolu tanımlı değil",
                        f"settings.json → drives.{name}.{self.os_name} alanı boş.",
                        "Bu sürücünün bu işletim sisteminden görünen kök yolunu settings.json'a ekleyin.",
                        code="drive_undefined",
                    )
                return root.rstrip("/\\")
            if name == "HOME":
                return str(Path.home())
            if name == "LAUNCHER":
                return str(self.launcher_root)
            if name in os.environ:
                return os.environ[name]
            raise LauncherError(
                f"Bilinmeyen yer tutucu: ${{{name}}}",
                "Ne bir sürücü takma adı ne de bir ortam değişkeni.",
                "settings.json'daki 'drives' bölümüne ekleyin veya yazımı kontrol edin.",
                code="unknown_placeholder",
            )

        expanded = PLACEHOLDER_RE.sub(repl, text)
        if expanded.startswith("~"):
            expanded = os.path.expanduser(expanded)
        return expanded

    def expand_path(self, text: str) -> str:
        """Yer tutucuları çözer ve yolu aktif OS'e göre normalleştirir."""
        expanded = self.expand_text(text)
        if self.os_name == "windows":
            expanded = expanded.replace("/", "\\")
        return os.path.normpath(expanded)


# --------------------------------------------------------------------------- #
# Sürücü durumu
# --------------------------------------------------------------------------- #
@dataclass
class DriveStatus:
    spec: DriveSpec
    root: str | None
    mounted: bool
    read_only: bool = False
    hibernated: bool = False

    @property
    def message(self) -> str:
        name = self.spec.display
        if self.root is None:
            return f"{name}: bu işletim sistemi için yol tanımlı değil"
        if not self.mounted:
            return f"{name}: bağlı değil ({self.root})"
        if self.hibernated:
            return (
                f"{name}: salt-okunur bağlı — Windows hızlı başlatma/hazırda bekletme açık "
                "(Windows'ta 'powercfg /h off' ile kapatabilirsiniz)"
            )
        if self.read_only:
            return f"{name}: salt-okunur bağlı ({self.root})"
        return f"{name}: bağlı ({self.root})"


def _linux_mount_options(path: str) -> set[str]:
    """Verilen yolu içeren bağlama noktasının seçeneklerini /proc/mounts'tan okur."""
    best, opts = "", set()
    try:
        with open("/proc/mounts", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) < 4:
                    continue
                mnt = parts[1].replace("\\040", " ")
                if (path == mnt or path.startswith(mnt.rstrip("/") + "/")) and len(mnt) > len(best):
                    best, opts = mnt, set(parts[3].split(","))
    except OSError:
        pass
    return opts


def drive_status(spec: DriveSpec, os_name: str) -> DriveStatus:
    root = spec.root_for(os_name)
    if not root:
        return DriveStatus(spec, None, mounted=False)
    p = Path(root)
    if os_name == "linux":
        # Bağlı olmayan bağlama noktası klasörü genelde ya yoktur ya da boştur.
        mounted = False
        if p.is_dir():
            if os.path.ismount(root):
                mounted = True
            else:
                try:
                    mounted = any(p.iterdir())
                except OSError:
                    mounted = False
        read_only = mounted and "ro" in _linux_mount_options(str(p.resolve()))
    else:
        mounted = p.exists()
        read_only = mounted and not os.access(root, os.W_OK)
    hibernated = read_only and (p / "hiberfil.sys").exists()
    return DriveStatus(spec, root, mounted, read_only, hibernated)


def mount_command(spec: DriveSpec, os_name: str) -> list[str] | None:
    """Sürücüyü bağlamak için çalıştırılacak komut (yalnızca Linux + udisksctl)."""
    if os_name != "linux" or not spec.device or not shutil.which("udisksctl"):
        return None
    return ["udisksctl", "mount", "-b", spec.device]


# --------------------------------------------------------------------------- #
# Öğe doğrulama
# --------------------------------------------------------------------------- #
@dataclass
class CheckResult:
    status: Status
    message: str = ""
    warnings: list[str] = field(default_factory=list)
    unmounted_drive: DriveSpec | None = None

    @property
    def ok(self) -> bool:
        return self.status == Status.READY


def resolve_executable(path_or_name: str, os_name: str) -> str | None:
    """Tam yol ise var olup olmadığını, sadece isim ise PATH'te olup olmadığını kontrol eder."""
    has_sep = "/" in path_or_name or (os_name == "windows" and "\\" in path_or_name)
    if has_sep or os.path.isabs(path_or_name):
        return path_or_name if os.path.exists(path_or_name) else None
    return shutil.which(path_or_name)


def check_item(item: AppItem, resolver: PathResolver) -> CheckResult:
    """Bir öğenin aktif OS'te başlatılabilir olup olmadığını kontrol eder."""
    os_name = resolver.os_name
    profile = item.profile_for(os_name)
    if profile is None:
        eff = item.effective_os(os_name)
        return CheckResult(
            Status.NO_PROFILE,
            f"Bu öğe için {OS_LABELS.get(eff, eff)} profili tanımlı değil.",
        )
    try:
        return _check_profile(profile, resolver)
    except LauncherError as exc:
        return CheckResult(Status.ERROR, exc.full_text())


def _check_profile(profile: Profile, resolver: PathResolver) -> CheckResult:
    os_name = resolver.os_name
    warnings: list[str] = []

    # 1) Referans verilen tüm sürücüler bağlı mı?
    texts = [profile.target, profile.working_dir, profile.check_path, *profile.args]
    drives: list[DriveSpec] = []
    for t in texts:
        drives.extend(resolver.referenced_drives(t))
    if profile.require_mount:
        if profile.require_mount in resolver.drives:
            drives.append(resolver.drives[profile.require_mount])
        else:
            mp = resolver.expand_path(profile.require_mount)
            if not (os.path.ismount(mp) if os_name == "linux" else os.path.exists(mp)):
                return CheckResult(
                    Status.UNMOUNTED,
                    f"Gerekli bağlama noktası bağlı değil: {mp}",
                )
    seen: set[str] = set()
    for spec in drives:
        if spec.name in seen:
            continue
        seen.add(spec.name)
        ds = drive_status(spec, os_name)
        if not ds.mounted:
            return CheckResult(
                Status.UNMOUNTED,
                f"'{spec.display}' sürücüsü bağlı değil veya erişilemiyor.\n"
                f"Beklenen konum: {ds.root or '(tanımsız)'}",
                unmounted_drive=spec,
            )
        if ds.hibernated:
            warnings.append(ds.message)

    # 2) Ek kontrol yolu
    if profile.check_path:
        cp = resolver.expand_path(profile.check_path)
        if not os.path.exists(cp):
            return CheckResult(Status.MISSING, f"Kontrol yolu bulunamadı:\n{cp}", warnings)

    # 3) Çalışma dizini
    if profile.working_dir:
        wd = resolver.expand_path(profile.working_dir)
        if not os.path.isdir(wd):
            return CheckResult(Status.MISSING, f"Çalışma dizini bulunamadı:\n{wd}", warnings)

    # 4) Hedef
    if profile.type == "url":
        url = resolver.expand_text(profile.target)
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https", "file", "steam", "mailto") or (
            parsed.scheme in ("http", "https") and not parsed.netloc
        ):
            return CheckResult(Status.ERROR, f"Geçersiz URL: {url}", warnings)
    elif profile.type in ("executable", "script"):
        target = resolver.expand_path(profile.target) if _looks_like_path(profile.target) else profile.target
        resolved = resolve_executable(target, os_name)
        if resolved is None:
            return CheckResult(Status.MISSING, f"Hedef bulunamadı:\n{target}", warnings)
        if os.path.isdir(resolved):
            return CheckResult(Status.ERROR, f"Hedef bir klasör, dosya olmalı:\n{resolved}", warnings)
        if os_name == "linux" and profile.type == "executable":
            if resolved.lower().endswith((".exe", ".msi", ".bat")):
                warnings.append(
                    "Windows dosyası Linux'ta doğrudan çalışmayabilir; wine/Proton ile 'command' türü önerilir."
                )
            elif not os.access(resolved, os.X_OK):
                return CheckResult(
                    Status.ERROR,
                    f"Dosyanın çalıştırma izni yok:\n{resolved}\nÇözüm: chmod +x \"{resolved}\"",
                    warnings,
                )
        if profile.interpreter:
            interp = _split(profile.interpreter, os_name)[0]
            if resolve_executable(interp, os_name) is None:
                return CheckResult(Status.MISSING, f"Yorumlayıcı bulunamadı: {interp}", warnings)
    elif profile.type == "command":
        try:
            first = _split(resolver.expand_text(profile.target), os_name)[0]
        except (ValueError, IndexError):
            return CheckResult(Status.ERROR, "Komut ayrıştırılamadı (kapanmamış tırnak?)", warnings)
        if not _is_shell_word(first) and resolve_executable(first, os_name) is None:
            warnings.append(f"'{first}' PATH üzerinde bulunamadı (kabuk komutu/alias değilse başlatma başarısız olur).")

    return CheckResult(Status.READY, "Başlatmaya hazır.", warnings)


_SHELL_WORDS = {
    "cd", "echo", "export", "set", "source", ".", "exec", "if", "for", "while",
    "start", "call", "cmd", "true", "false", "test", "[", "pushd", "popd",
}


def _is_shell_word(word: str) -> bool:
    return word in _SHELL_WORDS or "=" in word


def _looks_like_path(text: str) -> bool:
    return any(c in text for c in "/\\") or text.startswith(("~", "${"))


def _split(text: str, os_name: str) -> list[str]:
    parts = shlex.split(text, posix=os_name != "windows")
    if os_name == "windows":
        parts = [p.strip('"') for p in parts]
    return parts


# --------------------------------------------------------------------------- #
# Dosya / klasör açma (Qt'den bağımsız)
# --------------------------------------------------------------------------- #
def open_path(path: str, os_name: str) -> None:
    """Dosya veya klasörü sistemin varsayılan uygulamasıyla açar."""
    if os_name == "windows":
        os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)


def open_in_editor(path: Path, line: int, editor: str, os_name: str) -> str:
    """Dosyayı (mümkünse ilgili satırda) düzenleyicide açar; kullanılan yöntemi döndürür.

    editor ayarı örn. "kate --line {line} {file}" veya "code -g {file}:{line}".
    """
    file = str(path)
    if editor:
        cmd = editor.replace("{file}", f'"{file}"').replace("{line}", str(line))
        if os_name == "windows":
            subprocess.Popen(cmd, shell=True)  # noqa: S602 — kullanıcının kendi ayarı
        else:
            subprocess.Popen(shlex.split(cmd), start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return cmd
    code = shutil.which("code")
    if code:
        argv = [code, "-g", f"{file}:{line}"]
        if os_name == "windows":
            subprocess.Popen(subprocess.list2cmdline(argv), shell=True)  # noqa: S602
        else:
            subprocess.Popen(argv, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "VS Code"
    open_path(file, os_name)
    return "varsayılan uygulama"
