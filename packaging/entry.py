"""PyInstaller giriş noktası (launcher.py ile paket adı çakışmasın diye ayrı dosya)."""

import sys

from launcher.main import main

if __name__ == "__main__":
    sys.exit(main())
