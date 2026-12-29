"""Settings: look, shortcut, startup and helper programs."""
from functools import partial
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QComboBox, QGridLayout, QKeySequenceEdit, QLineEdit, QVBoxLayout, QWidget
from PySide6.QtGui import QKeySequence

import app_update
import engine
import i18n
from i18n import tr
from . import theme
from .widgets import Scroll, button, card, label, row

KEYS = {"meta": "win", "pgup": "pageup", "pgdown": "pagedown", "ins": "insert", "del": "delete", "return": "enter",
        ",": "comma", ".": "period", "/": "slash", "\\": "backslash", ";": "semicolon", "'": "quote",
        "[": "bracketleft", "]": "bracketright", "`": "grave", "-": "minus", "=": "equal"}


def to_hotkey(sequence):
    text = sequence.toString(QKeySequence.PortableText).split(", ")[0]
    if text.endswith("++"):
        text = text[:-1] + "plus"
    return "+".join(KEYS.get(part.lower(), part.lower()) for part in text.split("+") if part)


def from_hotkey(text):
    back = {v: k for k, v in KEYS.items() if v != "win"} | {"win": "Meta", "plus": "+"}
    return QKeySequence("+".join(back.get(p, p).title() if len(back.get(p, p)) > 1 else back.get(p, p).upper() for p in text.split("+")))


def swatch(name):
    _, t = theme.resolve(name)
    image = QPixmap(88, 56)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QColor(t["hover"]))
    painter.setBrush(QColor(t["bg"]))
    painter.drawRoundedRect(1, 1, 86, 54, 10, 10)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(t["surface"]))
    painter.drawRoundedRect(10, 10, 68, 18, 5, 5)
    painter.setBrush(QColor(t["accent"]))
    painter.drawRoundedRect(10, 34, 32, 12, 5, 5)
    painter.end()
    image.setDevicePixelRatio(2)
    return QIcon(image)


class Helpers(QObject):
    found = Signal(str, bool)
    languages = Signal(str)


class SettingsPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_, self.app, self.cfg = window, window.app, window.cfg
        self.checked = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(label(tr("Settings"), "h1"))
        scroll = Scroll()
        layout.addWidget(scroll, 1)

        # Look
        grid, group = QGridLayout(), QButtonGroup(self)
        grid.setSpacing(8)
        current = theme.LEGACY.get(self.cfg.get("theme"), self.cfg.get("theme"))
        for index, (key, name) in enumerate(theme.CHOICES):
            item = button(tr(name), partial(self.set_theme, key), "choice")
            item.setCheckable(True)
            item.setChecked(key == current)
            item.setIcon(swatch(key))
            item.setIconSize(swatch(key).actualSize(item.iconSize() * 3))
            group.addButton(item)
            grid.addWidget(item, index // 3, index % 3)
        language = QComboBox()
        for code, name in i18n.LANGUAGES.items():
            language.addItem(name, code)
        language.setCurrentIndex(language.findData(i18n.get_language()))
        language.activated.connect(lambda i: self.set_language(language.itemData(i)))
        scroll.body.addWidget(card(label(tr("Look"), "h2"), grid, row(label(tr("Language")), language, spacing=14)))

        # General
        self.cfg["explorer_menu"] = engine.explorer_menu_enabled(bool(self.cfg.get("explorer_menu")))
        self.message = label("", "muted", True)
        self.message.hide()
        keys = QKeySequenceEdit(from_hotkey(self.cfg["hotkey"]))
        keys.setMaximumSequenceLength(1)
        keys.editingFinished.connect(lambda: self.set_hotkey(keys))
        self.keys = keys
        scroll.body.addWidget(card(
            label(tr("General"), "h2"), row(label(tr("Open DropFlow with")), keys, spacing=14), self.message,
            self._check("Keep DropFlow on top of other windows", "stay_on_top", window.set_on_top),
            self._check("Start with the computer", "autostart", engine.set_autostart),
            self._check("Show “Send to DropFlow” when I right-click a file", "explorer_menu", engine.set_explorer_menu),
            self._check("Remember recent jobs on this computer", "remember_recent"),
            self._check("Tell me about new versions", "check_updates"), spacing=8))

        # Helper programs
        self.status = {}
        rows = []
        for key, name, why in (("soffice", "LibreOffice", "Best quality for Word, Excel and PowerPoint"),
                               ("tesseract", "Tesseract OCR", "Needed to read text from scans"),
                               ("ffmpeg", "FFmpeg", "Needed for video and audio"), ("rar", "7-Zip / UnRAR", "Needed for RAR files")):
            text = QVBoxLayout()
            text.setSpacing(0)
            text.addWidget(label(name))
            text.addWidget(label(tr(why), "small"))
            self.status[key] = label(tr("Checking…"), "muted")
            rows.append(row(text, None, self.status[key]))
        langs = QLineEdit(self.cfg.get("ocr_langs", "ara+eng"))
        langs.setLayoutDirection(Qt.LeftToRight)
        langs.setMaximumWidth(200)
        langs.editingFinished.connect(lambda: self._save("ocr_langs", langs.text().strip() or "ara+eng"))
        scroll.body.addWidget(card(label(tr("Helper programs"), "h2"), *rows, row(label(tr("Text recognition languages")), langs, spacing=14)))
        self.update_note = label("", "muted")
        self.check_now = button(tr("Check for updates"), self._check_now)
        self.install = button(tr("Update now" if app_update.can_install() else "Download"), self.app.install_update, "primary")
        self.install.hide()
        scroll.body.addWidget(card(row(label(f"DropFlow {engine.APP_VERSION}", "h2"), self.update_note, None, self.check_now, self.install, spacing=14)))
        scroll.body.addWidget(label("AGPL-3.0", "small"))
        scroll.body.addStretch(1)

    def showEvent(self, event):
        super().showEvent(event)
        if self.checked:
            return
        self.checked = True
        helpers = self.helpers = Helpers()
        helpers.found.connect(self._found)

        def work():
            for key, find in (("soffice", engine._find_soffice), ("tesseract", engine._find_tesseract),
                              ("ffmpeg", engine._find_ffmpeg), ("rar", engine._find_rar_tool)):
                try:
                    ok = bool(find())
                except Exception:
                    ok = False
                try:
                    helpers.found.emit(key, ok)
                except RuntimeError:
                    return
        threading.Thread(target=work, daemon=True).start()

    def _found(self, key, ok):
        item = self.status[key]
        item.setText(tr("ready") if ok else tr("not installed"))
        item.setObjectName("good" if ok else "muted")
        item.style().unpolish(item)
        item.style().polish(item)

    def _save(self, key, value):
        self.cfg[key] = value
        self.app.save()

    def _check(self, text, key, apply=None):
        box = QCheckBox(tr(text))
        box.setChecked(bool(self.cfg.get(key)))

        def changed(on):
            try:
                if apply:
                    apply(on)
                self._save(key, on)
            except Exception as exc:
                engine.log.exception("Setting failed: %s", key)
                box.blockSignals(True)
                box.setChecked(not on)
                box.blockSignals(False)
                self.window_.tell(str(exc))
        box.toggled.connect(changed)
        return box

    def set_hotkey(self, keys):
        wanted = to_hotkey(keys.keySequence())
        if wanted == self.cfg["hotkey"]:
            return
        ok, message = self.app.set_hotkey(wanted) if wanted else (False, "")
        if ok:
            self._save("hotkey", wanted)
        else:
            self.app.set_hotkey(self.cfg["hotkey"])
            keys.setKeySequence(from_hotkey(self.cfg["hotkey"]))
        text = tr("Shortcut saved") if ok else tr(message)
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def set_theme(self, key):
        self.cfg["theme"] = key
        self.app.save()
        self.app.rebuild()

    def set_language(self, code):
        self.cfg["language"] = code
        i18n.set_language(code)
        self.app.save()
        self.app.rebuild()

    def _check_now(self):
        self.show_check("Checking…")
        self.app.check_updates(asked=True)

    def show_check(self, text):
        self.update_note.setText(tr(text) if text else "")

    def show_available(self, version):
        self.update_note.setText(tr("Version {v} is available").replace("{v}", version))
        self.check_now.hide()
        self.install.show()
