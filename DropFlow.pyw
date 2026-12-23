#!/usr/bin/env python3
"""DropFlow 4: local file conversion and PDF tools with a PySide6 interface."""
import os
import sys

if sys.version_info < (3, 10):
    raise SystemExit("DropFlow needs Python 3.10 or newer.")
# pythonw.exe has no console streams; some libraries expect them.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from dropflow_ui.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
