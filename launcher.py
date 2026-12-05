#!/usr/bin/env python3
"""Custom Launcher giriş noktası (kaynak koddan çalıştırma).

  python launcher.py            arayüzü aç
  python launcher.py --help     tüm seçenekler (--check, --list, --run ID, --dry-run, --where)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from launcher.main import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
