"""Arayüzdeki sabit metinler (Türkçe, İngilizce).

Kullanım: `from .. import strings as T` → `T.BTN_START` aktif dilde metni döndürür
(modül düzeyinde __getattr__ ile tembel çözülür; dil açılışta seçildiği için güvenli).
"""

from __future__ import annotations

from .i18n import _

_STRINGS: dict[str, tuple[str, str]] = {
    "WINDOW_TITLE": ("Custom Launcher", "Custom Launcher"),
    "SEARCH_PLACEHOLDER": ("Ara: ad, açıklama, etiket…  (Ctrl+F)", "Search: name, description, tag…  (Ctrl+F)"),
    "FAVORITES_ONLY": ("★ Favoriler", "★ Favorites"),
    "DRY_RUN": ("Dry-run", "Dry-run"),
    "DRY_RUN_TIP": ("Açıkken hiçbir şey çalıştırılmaz; yalnızca çalışacak komutlar gösterilir.",
                    "When on, nothing is executed; only the commands that would run are shown."),
    "DRY_RUN_BANNER": ("DRY-RUN modu açık — Başlat yalnızca önizleme gösterir, hiçbir şey çalıştırılmaz.",
                       "DRY-RUN mode is on — Launch only shows a preview; nothing is executed."),
    "RELOAD": ("⟳ Yenile", "⟳ Reload"),
    "RELOAD_TIP": ("Yapılandırmayı yeniden yükle ve tüm yolları kontrol et (F5)",
                   "Reload the configuration and re-check all paths (F5)"),
    "OPEN_CONFIG": ("apps.json", "apps.json"),
    "OPEN_CONFIG_TIP": ("Uygulama listesini düzenleyicide aç", "Open the app list in your editor"),
    "OPEN_SETTINGS": ("Ayarlar", "Settings"),
    "OPEN_SETTINGS_TIP": ("settings.json (sürücüler, zaman aşımları) dosyasını aç",
                          "Open settings.json (drives, timeouts)"),
    "LOG_TOGGLE": ("Log Paneli", "Log Panel"),
    "HIDDEN_BTN": ("{n} gizli", "{n} hidden"),
    "HIDDEN_BTN_SHOWN": ("{n} gizli öğe gösteriliyor", "showing {n} hidden"),
    "HIDDEN_TIP": ("Bu işletim sisteminde profili olmayan {n} öğe gizli. Göstermek için tıklayın.",
                   "{n} items without a profile for this OS are hidden. Click to show them."),
    "LANG_TIP": ("Arayüz dili", "Interface language"),
    "LANG_RESTART": ("Dil değiştirildi. Launcher yeniden başlatılıyor…", "Language changed. Restarting the launcher…"),
    "OS_PROFILE": ("{o} profili", "{o} profile"),
    "OS_PROFILE_TIP": ("Kartlar bu işletim sisteminin profiliyle çalıştırılır (os_override ile değiştirilebilir).",
                       "Cards run with this OS's profile (can be changed with os_override)."),
    "SUBTITLE": ("{n} öğe · {f} favori · {r} çalışıyor", "{n} items · {f} favorites · {r} running"),
    "ITEMS_COUNT": ("{n} öğe", "{n} items"),

    "CATEGORIES_TITLE": ("KATEGORİLER", "CATEGORIES"),
    "TAGS_TITLE": ("ETİKETLER", "TAGS"),
    "ALL": ("Tümü", "All"),
    "FAVORITES_TITLE": ("★ Favoriler", "★ Favorites"),
    "RECENT": ("Son kullanılanlar:", "Recent:"),
    "RECENT_TIP": ("{n} kez çalıştırıldı — tıklayınca başlatır", "Launched {n} times — click to launch"),
    "NO_RESULTS": ("Filtreyle eşleşen öğe yok.", "No items match the filter."),
    "NO_ITEMS": ("Henüz öğe yok. 'apps.json' butonuyla yapılandırmayı açıp ekleyin.",
                 "No items yet. Open the configuration with the 'apps.json' button and add some."),

    "BTN_START": ("▶ Başlat", "▶ Launch"),
    "BTN_PREVIEW": ("👁 Önizle", "👁 Preview"),
    "BTN_STOP": ("■ Durdur", "■ Stop"),
    "BTN_MOUNT": ("⏏ Sürücüyü Bağla", "⏏ Mount Drive"),
    "BTN_LOG": ("Log", "Log"),
    "BTN_CONFIG": ("⚙", "⚙"),
    "BTN_CONFIG_TIP": ("Yapılandırmayı aç (apps.json içinde bu öğe)", "Open configuration (this item in apps.json)"),
    "FAV_TIP": ("Favorilere ekle / çıkar", "Add to / remove from favorites"),
    "FAV_ADD": ("Favorilere ekle", "Add to favorites"),
    "FAV_REMOVE": ("Favorilerden çıkar", "Remove from favorites"),
    "OPEN_ITEM_CONFIG": ("Yapılandırmayı aç", "Open configuration"),
    "ID_TIP": ("Kimlik: {i}", "ID: {i}"),

    "MENU_PREVIEW": ("Önizle (dry-run)", "Preview (dry-run)"),
    "MENU_OPEN_FOLDER": ("Hedef klasörünü aç", "Open target folder"),

    "STATS_NEVER": ("Henüz çalıştırılmadı", "Never launched"),
    "STATS_COUNT": ("{n} kez", "{n}×"),
    "STATS_STARTUP": ("açılış ~{s:.1f} sn", "startup ~{s:.1f} s"),
    "STATS_TOTAL": ("toplam {d}", "total {d}"),
    "STATS_TIP": ("Kullanım sayısı: {c}\nSon çalıştırma: {l}\nSon açılış süresi: {m:.0f} ms\n"
                  "Toplam çalışma süresi: {t}\nSon çıkış kodu: {e}\nBaşarısız çalıştırma: {f}",
                  "Launches: {c}\nLast launch: {l}\nLast startup time: {m:.0f} ms\n"
                  "Total run time: {t}\nLast exit code: {e}\nFailed runs: {f}"),
    "AGO_NEVER": ("hiç", "never"),
    "AGO_NOW": ("az önce", "just now"),
    "AGO_MIN": ("{n} dk önce", "{n} min ago"),
    "AGO_HOUR": ("{n} sa önce", "{n} h ago"),
    "AGO_DAY": ("{n} gün önce", "{n} d ago"),
    "DUR_SEC": ("{n} sn", "{n} s"),
    "DUR_MIN": ("{m} dk", "{m} min"),
    "DUR_HOUR": ("{h} sa {m} dk", "{h} h {m} min"),

    "LOG_TITLE": ("● LOG", "● LOG"),
    "LOG_ALL": ("Tüm kayıtlar", "All entries"),
    "LOG_SYSTEM": ("Sistem", "System"),
    "LOG_CLEAR": ("Temizle", "Clear"),
    "LOG_OPEN_FILE": ("launcher.log", "launcher.log"),
    "LOG_OPEN_DIR": ("Log klasörü", "Log folder"),
    "LOG_AUTOSCROLL": ("Otomatik kaydır", "Auto-scroll"),
    "LOG_ERR_TAG": ("ERR ", "ERR "),
    "LOG_ERROR_TAG": ("HATA ", "ERROR "),

    "DLG_DANGER_TITLE": ("Tehlikeli komut onayı", "Dangerous command confirmation"),
    "DLG_DANGER_TEXT": ("<b>{name}</b> geri alınamaz veya sistemi etkileyebilecek komutlar içeriyor:",
                        "<b>{name}</b> contains commands that may be irreversible or affect your system:"),
    "DLG_DANGER_INFO": ("Komutların tam listesi için 'Ayrıntıları Göster'e tıklayın.",
                        "Click 'Show Details' for the full list of commands."),
    "DLG_DANGER_RUN": ("Yine de Çalıştır", "Run Anyway"),
    "DLG_CANCEL": ("İptal", "Cancel"),
    "DLG_CLOSE": ("Kapat", "Close"),
    "DLG_COPY": ("Kopyala", "Copy"),
    "DLG_RUN_NOW": ("Şimdi Çalıştır", "Run Now"),
    "DLG_PREVIEW_TITLE": ("Önizleme — {name}", "Preview — {name}"),
    "DLG_PREVIEW_HEAD": ("<b>Dry-run önizlemesi</b> — aşağıdaki adımlar <u>çalıştırılmadı</u>.",
                         "<b>Dry-run preview</b> — the steps below were <u>not</u> executed."),
    "DLG_ERROR_TITLE": ("Başlatma hatası — {name}", "Launch error — {name}"),
    "DLG_HINT": ("Öneri:", "Hint:"),
    "DLG_SHOW_LOG": ("Logu Gör", "View Log"),
    "DLG_CANNOT_START": ("{name} başlatılamıyor", "{name} cannot be launched"),
    "DLG_STATUS_LINE": ("Durum: {s}\n{m}", "Status: {s}\n{m}"),
    "DLG_NOT_STARTABLE_NOTE": ("Şu an başlatılamaz — {s}: {m}", "Cannot be launched right now — {s}: {m}"),
    "DLG_MOUNT_TITLE": ("Sürücüyü bağla", "Mount drive"),
    "DLG_MOUNT_TEXT": ("<b>{drive}</b> sürücüsü bağlı değil.<br>Şu komutla bağlansın mı?<br><code>{cmd}</code>",
                       "Drive <b>{drive}</b> is not mounted.<br>Mount it with this command?<br><code>{cmd}</code>"),
    "DLG_MOUNT_MANUAL": ("Bu sürücü otomatik bağlanamıyor. Dosya yöneticisinden bağlayın.",
                         "This drive cannot be mounted automatically. Mount it from your file manager."),
    "DLG_CONFIG_PROBLEMS": ("Yapılandırma sorunları", "Configuration problems"),
    "DLG_ERRORS": ("HATALAR", "ERRORS"),
    "DLG_WARNINGS": ("UYARILAR", "WARNINGS"),
    "DLG_NO_PROBLEMS": ("Sorun yok.", "No problems."),
    "DLG_QUIT_TITLE": ("Çalışan uygulamalar var", "Applications are still running"),
    "DLG_QUIT_TEXT": ("{n} uygulama hâlâ çalışıyor:\n{names}\n\nNe yapılsın?",
                      "{n} application(s) are still running:\n{names}\n\nWhat should happen?"),
    "DLG_QUIT_INFO": ("Açık bırakılan uygulamaların çıktısı data/logs/ altına yazılmaya devam eder.",
                      "Applications left running keep writing their output to data/logs/."),
    "DLG_QUIT_STOP": ("Hepsini Durdur ve Çık", "Stop All and Quit"),
    "DLG_QUIT_LEAVE": ("Açık Bırak ve Çık", "Leave Running and Quit"),
    "DLG_EDITOR_FAIL": ("Düzenleyici açılamadı", "Could not open the editor"),
    "DLG_EDITOR_HINT": ("settings.json'daki 'editor' ayarını kontrol edin.", "Check the 'editor' setting in settings.json."),
    "DLG_MOUNT_FAILED": ("Sürücü bağlanamadı", "Could not mount the drive"),
    "DLG_MOUNT_FAILED_HINT": (
        "NTFS bölümü Windows hızlı başlatma/hazırda bekletme nedeniyle kilitli olabilir: "
        "Windows'u tamamen kapatın veya Windows'ta 'powercfg /h off' çalıştırın.",
        "The NTFS partition may be locked by Windows Fast Startup/hibernation: "
        "shut Windows down fully or run 'powercfg /h off' in Windows."),

    "HINT_MISSING": ("Yolu apps.json'da düzeltin veya dosyanın gerçekten var olduğundan emin olun.",
                     "Fix the path in apps.json or make sure the file really exists."),
    "HINT_UNMOUNTED": ("Diğer işletim sisteminin diskini bağlayın (dosya yöneticisinde sürücüye tıklamak yeterli) "
                       "veya karttaki '⏏ Sürücüyü Bağla' butonunu kullanın.",
                       "Mount the other OS's disk (clicking it in the file manager is enough) "
                       "or use the card's '⏏ Mount Drive' button."),
    "HINT_NO_PROFILE": ("apps.json'da bu öğeye aktif işletim sistemi için bir profil ekleyin.",
                        "Add a profile for the active OS to this item in apps.json."),
    "HINT_ERROR": ("apps.json'daki ilgili alanları kontrol edin.", "Check the related fields in apps.json."),

    "ALERT_DETAILS": ("Ayrıntılar", "Details"),
    "ALERT_MORE": (" (+{n} sorun daha)", " (+{n} more)"),
    "DRIVE_NOT_MOUNTED": ("⏏ {d}: bağlı değil", "⏏ {d}: not mounted"),
    "DRIVE_READ_ONLY": ("● {d}: salt-okunur", "● {d}: read-only"),

    "MSG_STARTED": ("Launcher başlatıldı. Aktif işletim sistemi: {o}.", "Launcher started. Active OS: {o}."),
    "MSG_ALREADY_RUNNING": ("{n} zaten çalışıyor.", "{n} is already running."),
    "MSG_STOPPING": ("{n} durduruluyor…", "Stopping {n}…"),
    "MSG_MOUNTED": ("{d} bağlandı.", "{d} mounted."),
    "MSG_PREVIEW_SHOWN": ("👁 Dry-run önizlemesi gösterildi (hiçbir şey çalıştırılmadı).",
                          "👁 Dry-run preview shown (nothing was executed)."),
    "MSG_DANGER_DECLINED": ("Tehlikeli komut onayı verilmedi; başlatma iptal edildi.",
                            "Dangerous command not confirmed; launch cancelled."),
    "MSG_NO_FOLDER": ("Bu öğe için açılabilecek bir klasör bulunamadı.", "No folder to open for this item."),
    "MSG_OPEN_FAILED": ("Açılamadı: {p} ({e})", "Could not open: {p} ({e})"),
    "MSG_CONFIG_OPENED": ("apps.json açıldı ({h}), satır {l}. Kaydettiğinizde otomatik yeniden yüklenir.",
                          "apps.json opened ({h}), line {l}. It reloads automatically when you save."),
    "MSG_DRY_ON": ("Dry-run modu AÇIK: hiçbir şey çalıştırılmayacak.", "Dry-run mode ON: nothing will be executed."),
    "MSG_DRY_OFF": ("Dry-run modu kapalı.", "Dry-run mode off."),
    "MSG_CONFIG_CHANGED": ("Yapılandırma dosyası değişti, yeniden yükleniyor…", "Configuration file changed, reloading…"),
    "STATUS_CONFIG_RELOADED": ("Yapılandırma yeniden yüklendi: {n} öğe", "Configuration reloaded: {n} items"),
    "STATUS_FAVORITE_ERROR": ("Favori kaydedilemedi: {err}", "Could not save favorite: {err}"),
    "STATUS_LINE": ("{n}: {s} — {m}", "{n}: {s} — {m}"),
}


def __getattr__(name: str) -> str:
    try:
        tr, en = _STRINGS[name]
    except KeyError:
        raise AttributeError(name) from None
    return _(tr, en)
