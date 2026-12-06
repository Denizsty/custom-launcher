"""SteamGridDB'den kapak görseli indirme (#69).

Kullanıcının kendi ücretsiz API anahtarı gerekir: steamgriddb.com → Preferences → API.
Sunucuya yalnızca oyunun adı (arama için) gönderilir.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .. import __version__
from ..i18n import _
from .errors import LauncherError

API = "https://www.steamgriddb.com/api/v2"


def _get(url: str, key: str, timeout: float = 15) -> bytes:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}",
                                               "User-Agent": f"custom-launcher/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — sabit https adresi
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise LauncherError(_("SteamGridDB API anahtarı geçersiz", "Invalid SteamGridDB API key"),
                                f"HTTP {exc.code}",
                                _("Ayarlar → Gelişmiş → SteamGridDB API anahtarını kontrol edin.",
                                  "Check Settings → Advanced → SteamGridDB API key."), code="sgdb_auth") from exc
        raise LauncherError(_("SteamGridDB hatası", "SteamGridDB error"), f"HTTP {exc.code}", code="sgdb") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LauncherError(_("SteamGridDB'ye ulaşılamadı", "Could not reach SteamGridDB"),
                            str(getattr(exc, "reason", exc)), code="network") from exc


def fetch_cover(name: str, key: str, dest_dir: Path, item_id: str, steam_appid: str | None = None) -> Path:
    """Oyunun 600x900 kapağını indirip dest_dir/<item_id>.<uzantı> olarak kaydeder."""
    if not key:
        raise LauncherError(_("SteamGridDB API anahtarı gerekli", "A SteamGridDB API key is required"),
                            _("Ücretsiz anahtar: steamgriddb.com → Preferences → API.",
                              "Free key: steamgriddb.com → Preferences → API."),
                            _("Anahtarı Ayarlar → Gelişmiş bölümüne yapıştırın.", "Paste the key in Settings → Advanced."),
                            code="sgdb_key")
    if steam_appid:
        game_url = f"{API}/grids/steam/{steam_appid}?dimensions=600x900&types=static"
    else:
        found = json.loads(_get(f"{API}/search/autocomplete/{urllib.parse.quote(name)}", key))
        games = found.get("data") or []
        if not games:
            raise LauncherError(_("Kapak bulunamadı", "No cover found"), name, code="sgdb_none")
        game_url = f"{API}/grids/game/{games[0]['id']}?dimensions=600x900&types=static"
    grids = json.loads(_get(game_url, key)).get("data") or []
    if not grids:
        raise LauncherError(_("Kapak bulunamadı", "No cover found"), name, code="sgdb_none")
    image_url = grids[0]["url"]
    ext = Path(urllib.parse.urlparse(image_url).path).suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".png"
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / f"{item_id}{ext}"
    target.write_bytes(_get(image_url, key, timeout=30))
    return target


def steam_appid_of(target: str) -> str | None:
    m = re.search(r"steam://rungameid/(\d+)", target or "")
    return m.group(1) if m else None
