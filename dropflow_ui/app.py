"""Application lifetime: one instance, tray, global shortcut, updates."""
import json
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

import app_update
import engine
import i18n
from i18n import tr
from .window import MainWindow

CHANNEL = "DropFlow4-" + (str(Path.home()).encode().hex()[-40:])


def command_line(args):
    paths = args[args.index("--send") + 1:] if "--send" in args else []
    return {"paths": [str(Path(p).resolve()) for p in paths if not p.startswith("--") and Path(p).exists()],
            "toggle": "--toggle" in args}


def forward(message):
    """Hand the request to the running copy."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        link = QLocalSocket()
        link.connectToServer(CHANNEL)
        if link.waitForConnected(300):
            link.write(json.dumps(message).encode() + b"\n")
            link.waitForBytesWritten(1000)
            link.waitForReadyRead(1000)
            return True
        time.sleep(.1)
    return False


class App(QObject):
    hotkey_pressed = Signal()
    update_found = Signal(str)

    def __init__(self, qt):
        super().__init__()
        self.qt = qt
        self.cfg = engine.load_config()
        i18n.set_language(self.cfg.get("language", "en"))
        self.window = self.tray = self.hotkey = None
        self.quitting = self.hinted = False
        self.new_version = ""
        self.picture = QIcon(str(Path(__file__).resolve().parents[1] / "dropflow.png"))
        qt.setWindowIcon(self.picture)
        self.hotkey_pressed.connect(self.toggle)
        self.update_found.connect(self._update_found)

    def save(self):
        engine.save_config(self.cfg)

    # ----- window --------------------------------------------------------- #
    def make_window(self):
        self.qt.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
        self.window = MainWindow(self)
        if self.new_version:
            self.window.settings.show_update(self.new_version)
        return self.window

    def rebuild(self):
        """Apply a new theme or language by recreating the window in place."""
        QTimer.singleShot(0, self._rebuild)

    def _rebuild(self):
        old = self.window
        if old.job is not None or old.phone.share.running:
            # Keep the running work; restyle after it ends.
            QTimer.singleShot(1000, self._rebuild)
            return
        where, page, paths = old.geometry(), next(k for k, v in old.nav.items() if v.isChecked()), old.paths
        window = self.make_window()
        window.setGeometry(where)
        if paths and old.flow is not None:
            window.open_paths(paths)
        window.go(page)
        self.show_window()
        if old.flow and hasattr(old.flow, "dispose"):
            old.flow.dispose()
        old.hide()
        old.deleteLater()
        self._tray_menu()

    def show_window(self):
        window = self.window
        window.setWindowState(window.windowState() & ~Qt.WindowMinimized)
        window.show()
        window.dress()
        window.raise_()
        window.activateWindow()

    def hide_window(self):
        if self.tray and self.tray.isVisible():
            self.window.hide()
        else:
            self.window.showMinimized()

    def toggle(self):
        if self.window.isVisible() and self.window.isActiveWindow():
            self.hide_window()
        else:
            self.show_window()

    def close_requested(self):
        """True when the application may really close."""
        if self.quitting:
            return True
        if self.tray and self.tray.isVisible():
            QTimer.singleShot(0, self.window.hide)
            if not self.hinted:
                self.hinted = True
                self.tray.showMessage(tr("DropFlow is still running"), tr("Find it in the system tray."), self.picture, 4000)
            return False
        self.quit()
        return self.quitting

    def quit(self):
        if self.window.job is not None:
            answer = QMessageBox.question(self.window, "DropFlow", tr("A job is running. Stop it and quit?"))
            if answer != QMessageBox.Yes:
                return
            if self.window.job is not None:
                self.window.job.cancel()
                self.window.worker.join(10)
        self.quitting = True
        self.window.phone.share.stop()
        if self.hotkey:
            self.hotkey.stop()
        if self.tray:
            self.tray.hide()
        self.save()
        self.qt.quit()

    def job_finished(self, failed):
        if self.tray and self.tray.isVisible() and not self.window.isActiveWindow():
            self.tray.showMessage("DropFlow", tr("Some files need attention" if failed else "All done"), self.picture, 4000)

    def files_received(self, count):
        if count == 1 and self.tray and self.tray.isVisible() and not self.window.isActiveWindow():
            self.tray.showMessage("DropFlow", tr("Files are arriving from your phone."), self.picture, 4000)

    # ----- system --------------------------------------------------------- #
    def start_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.picture, self)
        self.tray.setToolTip("DropFlow")
        self.tray.activated.connect(lambda why: self.toggle() if why == QSystemTrayIcon.Trigger else None)
        self._tray_menu()
        self.tray.show()
        self.qt.setQuitOnLastWindowClosed(False)

    def _tray_menu(self):
        if not self.tray:
            return
        self.menu = QMenu()
        self.menu.addAction(tr("Open DropFlow"), self.show_window)
        self.menu.addAction(tr("Phone"), lambda: (self.show_window(), self.window.go("phone")))
        self.menu.addSeparator()
        self.menu.addAction(tr("Quit"), self.quit)
        self.tray.setContextMenu(self.menu)

    def start_hotkey(self):
        self.hotkey = engine.HotkeyManager(self.hotkey_pressed.emit)
        self.hotkey.start()
        ok, message = self.hotkey.register(self.cfg["hotkey"])
        if not ok:
            engine.log.warning("Shortcut unavailable: %s", message)

    def set_hotkey(self, text):
        return self.hotkey.register(text) if self.hotkey else (False, "The hotkey engine is not running.")

    def check_updates(self):
        now = time.time()
        if not self.cfg.get("check_updates") or not app_update.should_check(self.cfg.get("last_update_check", 0), now):
            return
        self.cfg["last_update_check"] = now
        self.save()

        def work():
            try:
                info = app_update.check_latest(engine.APP_VERSION)
                if info:
                    self.update_found.emit(info.version)
            except Exception:
                engine.log.info("Update check unavailable")
        threading.Thread(target=work, daemon=True).start()

    def _update_found(self, version):
        self.new_version = version
        self.window.settings.show_update(version)

    def listen(self):
        QLocalServer.removeServer(CHANNEL)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self._incoming)
        if not self.server.listen(CHANNEL):
            engine.log.error("Could not listen: %s", self.server.errorString())

    def _incoming(self):
        while self.server.hasPendingConnections():
            link = self.server.nextPendingConnection()

            def read(link=link):
                if not link.canReadLine():
                    return
                try:
                    message = json.loads(bytes(link.readLine()).decode())
                    paths, toggle = [str(p) for p in message.get("paths", [])], message.get("toggle")
                except (ValueError, AttributeError, TypeError):
                    link.disconnectFromServer()
                    return
                link.write(b"ok\n")
                link.disconnectFromServer()
                if toggle and not paths:
                    self.toggle()
                    return
                self.show_window()
                if paths:
                    self.window.open_paths(paths)
            link.readyRead.connect(read)
            link.disconnected.connect(link.deleteLater)
            read()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    engine._setup_logging()
    if "--selftest" in args:
        from selftest import run
        return run()
    qt = QApplication([sys.argv[0]])
    qt.setApplicationName("DropFlow")
    qt.setStyle("Fusion")
    if engine.IS_WINDOWS:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EyadJamal.DropFlow")
        qt.setFont(QFont(["Segoe UI Variable Text", "Segoe UI"], 10))
    request = command_line(args)
    engine.DATA_DIR.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(engine.DATA_DIR / "dropflow4.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        if not forward(request):
            QMessageBox.information(None, "DropFlow", "DropFlow is already running.")
        return 0
    app = App(qt)
    app.listen()
    app.make_window()
    app.start_tray()
    app.start_hotkey()
    if "--minimized" not in args or not app.tray:
        app.show_window()
    if request["paths"]:
        app.window.open_paths(request["paths"])
    QTimer.singleShot(3000, app.check_updates)
    return qt.exec()
