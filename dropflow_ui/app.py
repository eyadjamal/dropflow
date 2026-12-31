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
from .mini import MiniWindow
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
    update_checked = Signal(object, str)
    update_progress = Signal(int)
    update_downloaded = Signal(str, str)

    def __init__(self, qt):
        super().__init__()
        self.qt = qt
        self.cfg = engine.load_config()
        i18n.set_language(self.cfg.get("language", "en"))
        self.window = self.tray = self.hotkey = self.mini = None
        self.quitting = self.hinted = False
        self.update, self.update_state, self.update_dismissed = None, "", ""
        self.checking = False
        # The simplified drawing stays readable in the tray and taskbar.
        self.picture = QIcon()
        for name in ("dropflow-small.png", "dropflow.png"):
            self.picture.addFile(str(Path(__file__).resolve().parents[1] / name))
        qt.setWindowIcon(self.picture)
        self.hotkey_pressed.connect(self.toggle)
        self.update_checked.connect(self._update_checked)
        self.update_progress.connect(self._update_progress)
        self.update_downloaded.connect(self._update_downloaded)
        self.update_timer = QTimer(self, interval=60 * 60 * 1000)  # DropFlow can stay in the tray for weeks
        self.update_timer.timeout.connect(self.check_updates)

    def save(self):
        engine.save_config(self.cfg)

    # ----- window --------------------------------------------------------- #
    def make_window(self):
        self.qt.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
        self.window = MainWindow(self)
        self.window.show_update()
        if self.mini:
            self.mini.restyle()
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

    # ----- mini mode ------------------------------------------------------ #
    def enter_mini(self):
        self.cfg["mini"] = True
        self.save()
        self.hide_window()

    def leave_mini(self):
        self.cfg["mini"] = False
        self.save()
        self.show_window()

    def show_mini(self):
        if self.mini is None:
            self.mini = MiniWindow(self)
        if self.window.job is None:
            self.mini.set_state("idle")
        self.mini.place()
        self.mini.show()

    def job_progress(self, part):
        if self.mini:
            self.mini.set_state("running", part)

    def show_window(self):
        window = self.window
        if self.mini:
            self.mini.hide()
        window.setWindowState(window.windowState() & ~Qt.WindowMinimized)
        window.show()
        window.dress()
        window.raise_()
        window.activateWindow()

    def hide_window(self):
        self.window.remember_place()
        if self.cfg.get("mini"):
            self.window.hide()
            self.show_mini()
        elif self.tray and self.tray.isVisible():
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
        self.window.remember_place()
        if self.cfg.get("mini"):
            QTimer.singleShot(0, self.hide_window)
            return False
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
        self.window.remember_place()
        self.quitting = True
        if self.mini:
            self.mini.hide()
        self.window.phone.share.stop()
        if self.hotkey:
            self.hotkey.stop()
        if self.tray:
            self.tray.hide()
        self.save()
        self.qt.quit()

    def job_finished(self, failed):
        if self.mini:
            stopped = all(i.status == "Cancelled" for i in self.window.items)
            self.mini.set_state("failed" if failed else "idle" if stopped else "done")
            if self.mini.isVisible():
                return
        if self.tray and self.tray.isVisible() and not self.window.isActiveWindow():
            self.tray.showMessage("DropFlow", tr("Some files need attention" if failed else "All done"), self.picture, 4000)

    def scan_finished(self, photos, folder):
        self.show_window()
        return self.window.open_scan(photos, folder)

    def files_received(self, count):
        if count == 1 and self.tray and self.tray.isVisible() and not self.window.isActiveWindow():
            self.tray.showMessage("DropFlow", tr("Files are arriving from your phone."), self.picture, 4000)

    # ----- system --------------------------------------------------------- #
    def start_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.picture, self)
        self.tray.setToolTip("DropFlow")
        self.tray.messageClicked.connect(self.show_window)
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
        self.menu.addAction(tr("Mini mode"), self.enter_mini)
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

    def check_updates(self, asked=False):
        """Daily by itself, or at once when the user asks."""
        now = time.time()
        due = self.cfg.get("check_updates") and app_update.should_check(self.cfg.get("last_update_check", 0), now)
        if self.checking or self.update_state == "downloading" or not (asked or due):
            return
        self.checking = True

        def work():
            try:
                info, error = app_update.check_latest(engine.APP_VERSION), ""
            except Exception:
                engine.log.info("Update check unavailable")
                info, error = None, "offline"
            self.update_checked.emit(info, error)
        threading.Thread(target=work, daemon=True).start()

    def _update_checked(self, info, error):
        self.checking = False
        if error:
            self.window.settings.show_check("Could not check for updates. Try again later.")
            return
        self.cfg["last_update_check"] = time.time()
        self.save()
        self.window.settings.show_check("" if info else "You have the latest version.")
        if info:
            fresh = self.update is None or self.update.version != info.version
            self.update, self.update_state = info, ""
            self.window.show_update()
            if fresh and self.tray and self.tray.isVisible() and not self.window.isActiveWindow():
                self.tray.showMessage("DropFlow", tr("Version {v} is available").replace("{v}", info.version), self.picture, 8000)

    def can_install_update(self):
        return bool(self.update and self.update.installer and app_update.can_install())

    def install_update(self):
        if not self.can_install_update():
            engine.open_url(self.update.url)  # portable and source copies are replaced by hand
            return
        if self.window.job is not None:
            self.window.tell(tr("Finish or cancel the current job first."))
            return
        if self.update_state == "downloading":
            return
        info, self.update_state = self.update, "downloading"
        self.window.show_update()

        def work():
            try:
                path, error = str(app_update.download(info, self.update_progress.emit)), ""
            except Exception as exc:
                engine.log.exception("Update download failed")
                path, error = "", str(exc) or type(exc).__name__
            self.update_downloaded.emit(path, error)
        threading.Thread(target=work, daemon=True).start()

    def _update_progress(self, percent):
        self.window.update_bar.setValue(percent)

    def _update_downloaded(self, path, error):
        self.update_state = "failed" if error else "ready"
        if not error and self.window.job is None:
            try:
                app_update.start_installer(path, self.update)
                self.quit()
                return
            except Exception as exc:
                engine.log.exception("Update could not start: %s", exc)
                self.update_state = "failed"
        elif not error:
            self.update_state = ""  # a job started meanwhile; ask again later
        self.window.show_update()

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
    app.make_window().restore_place()
    app.start_tray()
    app.start_hotkey()
    if "--minimized" not in args or not app.tray:
        app.show_window()
    elif app.cfg.get("mini"):
        app.show_mini()
    if request["paths"]:
        app.window.open_paths(request["paths"])
    app_update.clean_downloads()
    app.update_timer.start()
    QTimer.singleShot(3000, app.check_updates)
    return qt.exec()
