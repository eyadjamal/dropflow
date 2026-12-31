"""Phone page: scan the QR code, then download or upload in the phone's browser."""
from pathlib import Path
import socket

from PySide6.QtCore import QObject, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtNetwork import QAbstractSocket, QNetworkInterface
from PySide6.QtWidgets import QApplication, QComboBox, QVBoxLayout, QWidget

import engine
import i18n
from i18n import tr
from phone_share import TEXTS, PhoneShare, readable_size
from platform_runtime import IS_WINDOWS
from .widgets import DropArea, Elided, QrCode, Scroll, button, card, clear, grow, label, row

VIRTUAL = ("virtual", "vethernet", "vmware", "vbox", "hyper-v", "wsl", "docker", "tailscale", "zerotier", "loopback", "tap-", "tun", "br-", "veth")


def local_addresses():
    """Usable LAN addresses, the one that reaches the router first."""
    preferred = ""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # selects a route; sends nothing
            preferred = probe.getsockname()[0]
    except OSError:
        pass
    found = []
    for device in QNetworkInterface.allInterfaces():
        flags, name = device.flags(), device.humanReadableName()
        if not flags & QNetworkInterface.IsUp or not flags & QNetworkInterface.IsRunning or flags & QNetworkInterface.IsLoopBack:
            continue
        for entry in device.addressEntries():
            ip = entry.ip()
            if ip.protocol() != QAbstractSocket.IPv4Protocol or ip.isLinkLocal():
                continue
            virtual = any(word in name.lower() for word in VIRTUAL)
            found.append((virtual, ip.toString() != preferred, ip.toString(), name))
    found.sort()
    real = [item for item in found if not item[0]] or found
    return [(ip, name) for _, _, ip, name in real]


def receive_folder():
    downloads = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or str(Path.home())
    return Path(downloads) / "DropFlow"


class Events(QObject):
    happened = Signal(str, str)


class PhonePage(QWidget):
    IDLE_LIMIT = 15 * 60

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.events = Events()
        self.events.happened.connect(self._event)
        self.share = PhoneShare(self.events.happened.emit)
        self.paths, self.addresses, self.received, self.sheets, self.note = [], [], [], [], ""
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(14)
        self.area = None
        self.timer = QTimer(self, interval=5000)
        self.timer.timeout.connect(self._idle)
        self.show_empty()

    def show_empty(self):
        clear(self.layout_)
        self.layout_.addWidget(label(tr("Phone"), "h1"))
        self.layout_.addWidget(label(tr("Move files by scanning a code with your phone camera. No app or cable needed."), "muted", True))
        self.area = DropArea(self.window_.tokens, tr("Send to phone"), tr("Drop files here, or choose them."),
                             [button(tr("Choose files"), lambda: self.window_.pick_files(self.open), "primary"),
                              button(tr("Choose folder"), lambda: self.window_.pick_folder(self.open))])
        self.layout_.addWidget(self.area, 1)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label(tr("Get files from phone"), "h2"))
        text.addWidget(label(tr("Photos and files arrive in Downloads, ready to convert."), "muted", True))
        line = row(text, button(tr("Show code"), lambda: self.open([])), spacing=14)
        grow(line, 0)
        scan = QVBoxLayout()
        scan.setSpacing(2)
        scan.addWidget(label(tr("Scan paper"), "h2"))
        scan.addWidget(label(tr("Photograph the sheets with your phone and get one clean PDF here."), "muted", True))
        second = row(scan, button(tr("Show code"), lambda: self.open([])), spacing=14)
        grow(second, 0)
        self.layout_.addWidget(card(line, second, spacing=16))
        if self.note:
            self.layout_.addWidget(label(self.note, "bad", True))
            self.note = ""

    def open(self, paths, address=None):
        if not self.share.running:
            self.paths, self.received, self.sheets = [], [], []
        known = {str(p) for p in self.paths}
        self.paths = self.paths + [Path(p) for p in paths if str(p) not in known]
        self.addresses = local_addresses()
        if not self.addresses:
            self.note = tr("No network found. Connect this computer to your router and try again.")
            self.stop()
            return
        available = [ip for ip, _ in self.addresses]
        self.address = address if address in available else available[0]
        self.share.lang = i18n.get_language()
        self.share.receive_dir = receive_folder()
        self.share.scanned = len(self.sheets)
        self.share.texts = {key: tr(text) for key, text in TEXTS.items()}
        try:
            url = self.share.start(self.paths, self.address)
        except (OSError, ValueError) as exc:
            self.note = str(exc)
            self.stop()
            return
        self.timer.start()
        self._show_code(url)

    def _show_code(self, url):
        clear(self.layout_)
        self.area = None
        self.layout_.addWidget(label(tr("Scan with your phone camera"), "h1"))
        self.layout_.addWidget(label(tr("Your phone and this computer must be on the same network."), "muted", True))
        self.qr = QrCode()
        self.qr.set_text(url)
        self.qr.setAccessibleName(url)
        self.status = label(tr("Waiting for your phone…"), "h2", True)
        copy = button(tr("Copy link"), lambda: None)
        copy.clicked.connect(lambda: (QApplication.clipboard().setText(url), copy.setText(tr("Copied"))))
        details = QVBoxLayout()
        details.setSpacing(12)
        details.addWidget(self.status)
        files = Scroll()
        self.arrived = QVBoxLayout()
        self.arrived.setSpacing(8)
        files.body.addLayout(self.arrived)
        if self.paths:
            files.body.addWidget(label(tr("Send to phone"), "h2"))
        for path in self.paths:
            size = "ZIP" if path.is_dir() else readable_size(path.stat().st_size) if path.exists() else "—"
            line = row(Elided(path.name), label(size, "small"))
            grow(line, 0)
            files.body.addLayout(line)
        files.body.addStretch(1)
        details.addWidget(files, 1)
        if len(self.addresses) > 1:
            networks = QComboBox()
            for ip, name in self.addresses:
                networks.addItem(f"{name} · {ip}", ip)
            networks.setCurrentIndex(networks.findData(self.address))
            networks.activated.connect(lambda i: self.open([], networks.itemData(i)))
            line = row(label(tr("Network"), "muted"), networks)
            grow(line, 1)
            details.addLayout(line)
        details.addLayout(row(copy, button(tr("Add files to send"), lambda: self.window_.pick_files(self.open)), None))
        panel = card()
        main = row(self.qr, details, spacing=24, stretch=False)
        main.setStretch(1, 1)
        main.setAlignment(self.qr, Qt.AlignTop)
        panel.layout().addLayout(main)
        self.layout_.addWidget(panel, 1)
        help_text = ("Phone can't open it? Allow DropFlow in Windows Firewall for private networks, then try again." if IS_WINDOWS
                     else "Phone can't open it? Check that a firewall is not blocking DropFlow.")
        self.layout_.addWidget(label(tr(help_text), "small", True))
        self.convert = button(tr("Convert received files"), self._convert, "primary")
        self.folder = button(tr("Open folder"), lambda: engine.reveal(self.received[-1]))
        self.finish_scan = button(tr("Finish scan"), self._scan, "primary")
        self.layout_.addLayout(row(button(tr("Stop sharing"), self.stop, "quiet"), None, self.folder, self.convert, self.finish_scan))
        self._show_received()

    def _show_received(self):
        clear(self.arrived)
        for item in (self.convert, self.folder):
            item.setVisible(bool(self.received))
        self.finish_scan.setVisible(bool(self.sheets))
        if not self.received:
            return
        self.arrived.addWidget(label(tr("Received"), "h2"))
        for path in reversed(self.received):
            line = row(Elided(path.name), label(readable_size(path.stat().st_size) if path.exists() else "—", "small"))
            grow(line, 0)
            self.arrived.addLayout(line)
        self.arrived.addSpacing(10)

    def _scan(self):
        photos = [p for p in self.sheets if p.exists()]
        if photos and self.window_.app.scan_finished(photos, receive_folder()):
            self.sheets, self.share.scanned = [], 0
            if self.share.running:
                self._show_received()

    def _convert(self):
        paths, self.received = [p for p in self.received if p.exists()], []
        self._show_received()
        self.window_.open_paths(paths)

    def _event(self, kind, name):
        if kind == "received":
            self.received.append(Path(name))
            if self.share.running:
                self._show_received()
                self.status.setText(tr("{n} files received").replace("{n}", str(len(self.received))) if len(self.received) > 1
                                    else tr("1 file received"))
                self.window_.app.files_received(len(self.received))
        elif kind == "scanned":
            self.sheets.append(Path(name))
            if self.share.running:
                self._show_received()
                self.status.setText(tr("{n} sheets scanned").replace("{n}", str(len(self.sheets))) if len(self.sheets) > 1 else tr("1 sheet scanned"))
        elif kind == "scan_done":
            self._scan()
        elif self.share.running:
            self.status.setText(tr("Phone connected") if kind == "opened" else tr("Sent: {name}").replace("{name}", name))

    def _idle(self):
        if self.share.running and self.share.idle_seconds() > self.IDLE_LIMIT:
            self.note = tr("Sharing stopped after 15 minutes without activity.")
            self.stop()

    def stop(self):
        self.timer.stop()
        self.share.stop()
        self.paths = []
        self.show_empty()
