# DropFlow on Linux

Version 4.0.0 is packaged for Windows only. On Linux you can run it from source. The packaged Linux app is still available in the [3.4.0 release](https://github.com/eyadjamal/dropflow/releases/tag/v3.4.0).

You need a graphical desktop and Python 3.10 or newer. On Debian or Ubuntu:

```bash
sudo apt install python3-venv libxcb-cursor0 libegl1 xdg-utils
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python DropFlow.pyw
```

- **Shortcut:** on X11, install `pynput` in the same environment for the global shortcut. On Wayland, set a shortcut in your desktop settings that runs `DropFlow.pyw --toggle`.
- **Tray:** depends on your desktop. Without one, closing the window quits DropFlow.
- **Optional helpers:** `libreoffice`, `tesseract-ocr` (plus `tesseract-ocr-ara` for Arabic) and `7zip`.

The automated tests run on Ubuntu. Version 4 has not been tried on every desktop, so please report problems.
