#!/usr/bin/env bash
# Custom Launcher'ı başlatır. Tüm argümanlar launcher.py'ye aktarılır (ör. --dry-run, --check).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -x "$ROOT/.venv/bin/python" ]]; then
    exec "$ROOT/.venv/bin/python" "$ROOT/launcher.py" "$@"
fi
exec python3 "$ROOT/launcher.py" "$@"
