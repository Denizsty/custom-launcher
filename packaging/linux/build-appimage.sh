#!/usr/bin/env bash
# CustomLauncher-x86_64.AppImage üretir (GitHub Actions'ta ubuntu-22.04 üzerinde çalışır).
#   bash packaging/linux/build-appimage.sh
# Gerekenler: python3 + pip, PySide6, psutil, pyinstaller; appimagetool (yoksa indirilir).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
VERSION="$(python3 -c 'import sys; sys.path.insert(0, "src"); import launcher; print(launcher.__version__)')"
BUILD="$ROOT/build/appimage"
APPDIR="$BUILD/CustomLauncher.AppDir"
rm -rf "$BUILD"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/scalable/apps"

# 1) PyInstaller: tek klasör (her açılışta /tmp'ye açılmasın diye onefile değil)
python3 -m PyInstaller packaging/entry.py --name custom-launcher --onedir --noconfirm --clean \
    --distpath "$BUILD/dist" --workpath "$BUILD/work" --specpath "$BUILD" \
    --paths src \
    --hidden-import launcher.ui.app --hidden-import launcher.cli --hidden-import PySide6.QtSvg \
    --add-data "$ROOT/assets:assets" \
    --add-data "$ROOT/config/apps.example.json:config" \
    --add-data "$ROOT/config/settings.example.json:config" \
    --add-data "$ROOT/config/apps.example.en.json:config" \
    --add-data "$ROOT/config/settings.example.en.json:config" \
    --add-data "$ROOT/scripts/ornek_hazirlik.sh:scripts" \
    --exclude-module tkinter \
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets \
    --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQuick3D \
    --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtCharts --exclude-module PySide6.QtMultimedia \
    --exclude-module PySide6.QtPdf --exclude-module PySide6.QtDesigner --exclude-module PySide6.QtGraphs
cp -a "$BUILD/dist/custom-launcher" "$APPDIR/usr/lib/custom-launcher"

# 2) AppDir iskeleti
cat > "$APPDIR/AppRun" <<'RUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/custom-launcher/custom-launcher" "$@"
RUN
chmod +x "$APPDIR/AppRun"
install -m644 packaging/linux/io.github.denizsty.CustomLauncher.desktop "$APPDIR/io.github.denizsty.CustomLauncher.desktop"
install -m644 packaging/linux/io.github.denizsty.CustomLauncher.desktop "$APPDIR/usr/share/applications/"
install -m644 assets/icons/app.svg "$APPDIR/io.github.denizsty.CustomLauncher.svg"
install -m644 assets/icons/app.svg "$APPDIR/usr/share/icons/hicolor/scalable/apps/io.github.denizsty.CustomLauncher.svg"
mkdir -p "$APPDIR/usr/share/metainfo"
install -m644 packaging/linux/io.github.denizsty.CustomLauncher.metainfo.xml "$APPDIR/usr/share/metainfo/"

# 3) appimagetool
TOOL="${APPIMAGETOOL:-$BUILD/appimagetool}"
if [[ ! -x "$TOOL" ]]; then
    curl -fsSL -o "$TOOL" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
    chmod +x "$TOOL"
fi
mkdir -p dist
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 VERSION="$VERSION" "$TOOL" --no-appstream "$APPDIR" dist/CustomLauncher-x86_64.AppImage
ls -l dist/CustomLauncher-x86_64.AppImage
