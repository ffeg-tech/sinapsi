#!/usr/bin/env python3
"""Avvio di Sinapsi: `python sinapsi.py` apre la dashboard, `python sinapsi.py mcp` il server MCP."""
import sys
from pathlib import Path

if sys.version_info < (3, 8):
    sys.exit("Sinapsi richiede Python 3.8 o successivo. Scaricalo da https://www.python.org/downloads/")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sinapsi.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main()
