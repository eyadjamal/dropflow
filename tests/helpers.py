import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Never touch the real user's settings while testing.
HOME = tempfile.mkdtemp(prefix="dropflow-test-")
os.environ["APPDATA"] = os.environ["XDG_CONFIG_HOME"] = HOME
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":  # the offscreen platform does not look for fonts by itself
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts"))

import engine  # noqa: E402
import pymupdf  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QEvent, QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dropflow_ui.app import App  # noqa: E402

qt = QApplication.instance() or QApplication([])
qt.setStyle("Fusion")
qt.setQuitOnLastWindowClosed(False)


def make_pdf(path, pages=3):
    with pymupdf.open() as document:
        for number in range(1, pages + 1):
            page = document.new_page(width=420, height=595)
            page.draw_rect((0, 0, 420, 90), color=None, fill=((number * .27) % 1, .45, .75))
            page.insert_text((40, 58), f"Page {number}", fontsize=30, color=(1, 1, 1))
            for line in range(14):
                page.draw_line((40, 130 + line * 28), (380 - (line % 3) * 60, 130 + line * 28), color=(.75, .78, .84), width=5)
        document.save(path)
    return Path(path)


def make_image(path, color="#4a7ab8", size=(900, 600)):
    Image.effect_noise(size, 60).convert("RGB").save(path) if color is None else Image.new("RGB", size, color).save(path)
    return Path(path)


def spin(until=None, seconds=30):
    end = time.monotonic() + (seconds if until else .15)
    while time.monotonic() < end:
        qt.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        if until and until():
            return True
        time.sleep(.01)
    if until:
        raise AssertionError("Timed out")


def new_app(**settings):
    app = App(qt)
    app.cfg.update(recent_activity=[], favorite_actions=[], action_usage={}, saved_presets=[], output_defaults={},
                   theme="midnight", language="en", check_updates=False)
    app.cfg.update(settings)
    import i18n
    i18n.set_language(app.cfg["language"])
    app.make_window()
    app.window.show()
    spin()
    return app
