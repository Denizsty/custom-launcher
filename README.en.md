# Custom Launcher

🇹🇷 [Türkçe](README.md) · 🇬🇧 English

A dark-themed, card-based app launcher for dual-boot (Linux + Windows) systems.
Manage your games, development tools, local servers, scripts and web tools from one place.
Each item has separate `linux` / `windows` profiles, and the active OS is detected automatically at startup.

![Screenshot](docs/screenshot-en.png)

- **UI:** Python 3.10+ and PySide6 (Qt 6). Runs natively on Wayland, X11 and Windows.
- **Core:** Standard library only. The config, process engine and CLI also work without PySide6.
- **Languages:** English and Turkish. Switch from the 🌐 button in the top bar, with `--lang en`, or with `"language"` in `settings.json`.

---

## 1. Installation

### Linux (one command)
```bash
curl -fsSL https://raw.githubusercontent.com/Sashimiiiiiii/custom-launcher/main/install.sh | bash
```
Requirements: `git`, Python 3.10+ and `python3-venv`. If anything is missing, the script prints the right install command for your distro.
The app is installed to `~/.local/share/custom-launcher`, and you get a **Custom Launcher** menu entry and a `custom-launcher` terminal command.
Run the same command again to update. To uninstall:
```bash
curl -fsSL https://raw.githubusercontent.com/Sashimiiiiiii/custom-launcher/main/install.sh | bash -s -- --uninstall
```

### Windows
Download **CustomLauncher.exe** from the [Releases](https://github.com/Sashimiiiiiii/custom-launcher/releases/latest) page and run it. No installation and no Python needed.
The exe is unsigned, so SmartScreen may warn on first launch: **More info → Run anyway**.

### From source (developers)
```bash
git clone https://github.com/Sashimiiiiiii/custom-launcher.git && cd custom-launcher
python3 -m pip install -r requirements.txt
python3 launcher.py
```

### Updating
When a new version is out, the version button in the top bar turns into a green **⬆ Update** button; click it and choose **Update Now**.
- **Linux (install script / git):** The program is fast-forwarded to the new release tag with `git`. If tracked files have local changes, the update is skipped so your code is never lost.
- **Windows (exe):** The new `CustomLauncher.exe` is downloaded, its size and SHA-256 digest are verified, and it replaces the old exe. Keep the exe in a folder you can write to (e.g. Documents).
- Your `apps.json`, `settings.json` and usage history are not touched by updates.
- From a terminal: `custom-launcher --update`. To turn off automatic checks, set `"check_updates": false` in `settings.json`.

At most every 6 hours the launcher asks only the GitHub API (`api.github.com`) for the latest release; no personal data is sent.

### Where is the configuration?
| System | Location |
|---|---|
| Linux | `~/.config/custom-launcher/` (`config/apps.json`, `config/settings.json`, `data/`) |
| Windows | `%APPDATA%\CustomLauncher\` |
| Portable | If `config/apps.json` exists in the program folder, that folder is used |

An example configuration is created on first run (in English if your system language isn't Turkish). `custom-launcher --where` prints the location; the `CUSTOM_LAUNCHER_HOME` environment variable changes it.
To share one list between both operating systems, put the configuration on a shared NTFS/exFAT disk and point `CUSTOM_LAUNCHER_HOME` at it.

## 2. Usage

| Command | Description |
|---|---|
| `custom-launcher` | Opens the UI (`CustomLauncher.exe` on Windows) |
| `custom-launcher --dry-run` | Opens the UI in dry-run mode: Launch only shows a preview |
| `custom-launcher --check` | Validates config, drives and paths without the UI (exit code 1 on errors) |
| `custom-launcher --list` | Lists items |
| `custom-launcher --run steam` | Runs one item from the terminal (works with `--dry-run` and `--yes`) |
| `custom-launcher --where` | Prints the configuration directory |
| `custom-launcher --lang en` | Forces the interface language (`tr` / `en`) |
| `custom-launcher --update` | Checks for and installs a new version |

**Shortcuts:** `Ctrl+F` search · `Esc` clear search · `F5` reload · `Ctrl+L` log panel.
Right-click a card for: Preview (dry-run), open target folder, favorite, log.

### Card states
| State | Meaning |
|---|---|
| 🟢 Ready | All checks passed. If there's a ⚠, hover the badge to see the warning. |
| 🔵 Running | The process is tracked; the button becomes **Stop** |
| 🟠 Path Not Found | The target, `check_path` or `working_dir` doesn't exist |
| 🟠 Drive Not Mounted | A required disk isn't mounted. If `device` is set, a **⏏ Mount Drive** button appears. |
| ⚪ No Profile | No profile for this OS (hidden by default, see `hide_unsupported`) |
| 🔴 Error | Configuration error, or the last run exited with an error. Use the **Log** button for details. |

## 3. Adding a new app

The **⚙** menu in the top bar opens `apps.json` in your editor; a card's ⚙ button jumps straight to that item's line.
The launcher reloads and validates the file as soon as you save it.

```jsonc
{
  "id": "minecraft",                 // unique; lowercase letters, digits, - and _
  "name": "Minecraft",
  "description": "via Prism Launcher",
  "category": "Game",                // Game | Tool | Project | Server | Script | Web  (Turkish names also work)
  "tags": ["java", "survival"],
  "favorite": false,
  "os_override": "auto",             // auto | linux | windows → which profile to use
  "icon": "⛏",                       // optional emoji
  "profiles": {
    "linux": {
      "type": "executable",          // executable | command | script | url
      "target": "prismlauncher",     // path, command on PATH, shell command, script or URL
      "args": ["--launch", "Survival"],
      "working_dir": "${HOME}/Games",
      "env": { "MESA_GL_VERSION_OVERRIDE": "4.5" },
      "pre_commands": ["echo preparing"],      // run in order; if one fails the launch is cancelled
      "post_commands": ["echo done"],          // run after the process exits
      "require_mount": "WIN_C",                // drive alias or mount point path
      "check_path": "${WIN_C}/Games/Minecraft",// must exist before launching
      "interpreter": null,                     // e.g. "wine", "python3", "pwsh -File"
      "timeout": null                          // seconds; the process is terminated when exceeded
    },
    "windows": {
      "type": "executable",
      "target": "${PROGRAMFILES}/Prism Launcher/prismlauncher.exe"
    }
  }
}
```

**Types:**
- `executable`: Runs the target directly, without a shell; `args` are given separately. On Windows, `.cmd`/`.bat` files are run through `cmd /c` automatically.
- `command`: A shell command (`settings.shell_linux` on Linux, bash by default; cmd on Windows). Pipes, `&&` and variables work.
- `script`: A script file. Relative paths are resolved from the program folder. The interpreter is picked from the extension (`.sh`→bash, `.py`→python3/py, `.ps1`→pwsh/powershell, `.bat`→cmd, `.js`→node); override it with `interpreter`.
- `url`: Opens in the default browser (`http`, `https`, `file`, `steam://`…).

**Tips:**
- In JSON, use `/` instead of `\` in Windows paths (`C:/Games/x.exe`), or write `\\`. A single `\` is a JSON error, and the launcher explains it.
- Fields starting with `_` (`"_note": "..."`) are treated as comments and ignored.
- A broken item is skipped and the rest still load. The **Details** button on the error bar shows exactly which line and field is wrong.
- Every process gets the `LAUNCHER_ITEM_ID`, `LAUNCHER_OS` and `LAUNCHER_LANG` environment variables.

## 4. Configuring dual-boot drive paths

In `config/settings.json` → `drives`, define each disk's root path as seen from both operating systems:

```json
"drives": {
  "WIN_C": {
    "label": "Windows (C:)",
    "linux": "/run/media/user/XXXXXXXXXXXXXXXX",
    "windows": "C:\\",
    "device": "/dev/disk/by-uuid/XXXXXXXXXXXXXXXX"
  }
}
```

Writing `${WIN_C}/Program Files (x86)/Steam/...` in `apps.json` resolves under the mount point on Linux and to `C:\Program Files (x86)\Steam\...` on Windows.
You can also use `${HOME}`, `${LAUNCHER}` (program folder) and any environment variable (`${USERPROFILE}`, `${LOCALAPPDATA}`, `${PROGRAMFILES}`…).

**To add a new disk:**
1. On Linux, find the mount point and UUID:
   ```bash
   lsblk -f -o NAME,FSTYPE,LABEL,UUID,MOUNTPOINTS
   ```
2. Add an alias under `drives`. Put the mount point in `linux` and the drive letter in `windows`. Set `device` to `/dev/disk/by-uuid/<UUID>`; device names like `sdb1` can change between boots, the UUID doesn't. When `device` is set and the disk isn't mounted, the card shows a **⏏ Mount Drive** button (`udisksctl`).
3. On Windows, check the drive letter in File Explorer.
4. Run `custom-launcher --check` to verify. The status bar (bottom right) also shows each drive live.

**Permanent mounting (optional):** udisks only mounts a disk when you click it in the file manager. To mount it at boot, add a line like this to `/etc/fstab` and change the `linux` path to `/mnt/windows`:
```
UUID=XXXXXXXXXXXXXXXX  /mnt/windows  ntfs3  uid=1000,gid=1000,nofail,noatime  0 0
```

**Windows Fast Startup warning:** If Windows shuts down with Fast Startup or hibernation, Linux mounts the NTFS disk read-only or not at all. The launcher shows this in the drive status and as a card warning. To fix it permanently, run `powercfg /h off` as administrator in Windows.

## 5. Safety and resilience

- **Schema validation:** Every field is validated with readable messages, and unknown fields (typos) are caught.
- **Backups:** Every error-free `apps.json` is saved as `apps.json.bak`. If the file breaks, the launcher opens from the backup and the config becomes **read-only**, so your broken file is never overwritten. If there's no backup, `apps.example.json` is used.
- **Atomic writes:** Favorite changes are written to a temp file and moved into place with `os.replace`, so there are never half-written files.
- **Dangerous command confirmation:** Pre, main and post commands are scanned for patterns like `rm -r`, `sudo`, `mkfs`, `dd of=/dev`, `curl | sh`, `format`, `del /s`, `rd /s`, `Remove-Item -Recurse`, `diskpart` and `bcdedit`. If one is found, you're asked to confirm before anything runs (`confirm_dangerous`). This is a warning layer to catch mistakes, not a sandbox.
- **Dry-run:** Turn it on with the checkbox in the top bar, the `--dry-run` flag or `settings.dry_run`. Nothing runs; you see the resolved paths, environment variables and steps.

## 6. Logs and statistics

| File | Contents |
|---|---|
| `data/launcher.log` | All events and process output (rotating, 2 MB × 5) |
| `data/logs/<id>.out.log` / `.err.log` | stdout/stderr of each item's last run |
| `data/history.json` | Launch count, last launch, startup time, total run time, last exit code |

Process output is written to files instead of pipes and followed live, so apps you leave running keep working after the launcher closes.
For Steam games, the tracked process is the `steam` command, not the game itself. Steam starts the game in its own process, so the card goes back to **Ready** shortly after.

## 7. Settings (`config/settings.json`)

| Key | Default | Description |
|---|---|---|
| `drives` | `{}` | Dual-boot drive aliases (see section 4) |
| `command_timeout` | `60` | Timeout for pre/post commands (s) |
| `stop_grace_seconds` | `5` | Time to wait between SIGTERM and SIGKILL on Stop |
| `confirm_dangerous` | `true` | Ask before running dangerous commands |
| `dry_run` | `false` | Start the launcher in dry-run mode |
| `recent_limit` | `8` | Number of items in the recent bar |
| `editor` | `""` | e.g. `"kate --line {line} {file}"`. If empty, VS Code is used, or the system default app if VS Code isn't installed |
| `log_max_lines` | `5000` | Lines kept in the log panel |
| `status_refresh_seconds` | `5` | How often path and drive states are refreshed |
| `shell_linux` | `/bin/bash` | Shell for the `command` type and pre/post commands |
| `hide_unsupported` | `true` | Hide cards with no profile for the active OS. The "N hidden" button shows them temporarily. |
| `language` | `"auto"` | `auto` (system language), `tr` or `en` |
| `check_updates` | `true` | Check for a new version at startup (at most every 6 hours) |

## 8. Project layout

```
custom-launcher/
├── install.sh               Linux one-command install / update / uninstall
├── launcher.py              entry point when running from source
├── src/launcher/
│   ├── core/                Qt-free core: models, schema, config, platform, runner, safety, errors, history
│   ├── ui/                  PySide6: main_window, card, log_panel, dialogs, bridge, flow_layout, theme
│   ├── i18n.py              Turkish / English text selection
│   ├── strings.py           UI strings in both languages
│   ├── main.py              arguments, language, GUI/CLI selection
│   ├── paths.py             program directory / user directory split
│   ├── context.py           app context shared by the GUI and CLI
│   └── cli.py               --check / --list / --run
├── config/                  example configs in Turkish and English (personal files are git-ignored)
├── scripts/                 in-place install/run (sh, ps1, bat) + example scripts
├── packaging/               PyInstaller spec (Windows exe)
├── .github/workflows/       tests + a Windows exe release on every v* tag
├── assets/                  icons/, themes/dark.qss
└── tests/                   unittest tests
```

## 9. Tests and releases

```bash
python3 -m unittest discover -s tests -t .
```
New release: `git tag v1.2.1 && git push --tags`. GitHub Actions runs the tests, builds `CustomLauncher.exe` on Windows and attaches it to the Releases page.

## License

MIT — see [LICENSE](LICENSE).
