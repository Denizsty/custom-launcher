#!/usr/bin/env bash
# Custom Launcher — Linux kurulumu
#   scripts/install.sh            → .venv oluşturur, bağımlılıkları kurar
#   scripts/install.sh --desktop  → ayrıca uygulama menüsüne kısayol ekler
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null || { echo "HATA: python3 bulunamadı. Kurun: sudo apt install python3 python3-venv"; exit 1; }

echo "» Sanal ortam: $ROOT/.venv"
if [[ ! -d .venv ]]; then
    # Sistemde kurulu PySide6 (python3-pyside6) varsa yeniden indirmemek için sistem paketlerini görünür yap.
    "$PY" -m venv --system-site-packages .venv
fi

if .venv/bin/python -c "import PySide6" 2>/dev/null; then
    echo "» PySide6 zaten mevcut: $(.venv/bin/python -c 'import PySide6; print(PySide6.__version__)')"
else
    echo "» PySide6 kuruluyor…"
    .venv/bin/python -m pip install --upgrade pip >/dev/null
    .venv/bin/python -m pip install -r requirements.txt
fi

mkdir -p data/logs
chmod +x launcher.py scripts/*.sh

echo "» Yapılandırma doğrulanıyor…"
.venv/bin/python launcher.py --check || echo "⚠ Yapılandırmada sorunlar var (yukarıya bakın); launcher yine de açılır."

if [[ "${1:-}" == "--desktop" ]]; then
    APPS="$HOME/.local/share/applications"
    mkdir -p "$APPS"
    cat > "$APPS/custom-launcher.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Custom Launcher
Comment=Oyunlar, araçlar, sunucular ve scriptler için başlatıcı
Exec="$ROOT/scripts/run.sh"
Icon=$ROOT/assets/icons/app.svg
Terminal=false
Categories=Utility;
StartupWMClass=custom-launcher
EOF
    update-desktop-database "$APPS" 2>/dev/null || true
    echo "» Uygulama menüsüne eklendi: $APPS/custom-launcher.desktop"
fi

echo
echo "✔ Kurulum tamam. Çalıştırmak için: $ROOT/scripts/run.sh"
