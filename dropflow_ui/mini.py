"""Mini mode: a small square above other windows that takes dropped files."""
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QMenu, QWidget

from i18n import tr
from . import theme

SIZE = 148


class MiniWindow(QWidget):
    def __init__(self, app):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.app, self.state, self.part, self.hot, self.held, self.moved = app, "idle", 0.0, False, None, False
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAcceptDrops(True)
        self.setFixedSize(SIZE, SIZE)
        self.setWindowTitle("DropFlow")
        self.setCursor(Qt.PointingHandCursor)
        self.restyle()

    def restyle(self):
        self.name, self.tokens = theme.resolve(self.app.cfg.get("theme", "midnight"), self.app.cfg.get("accent", ""))
        self.setStyleSheet(theme.stylesheet(self.name, self.tokens))
        self.setToolTip(tr("Drop files here. Double-click to open DropFlow."))
        self.setAccessibleName(tr("Drop files here"))
        self.update()

    # ----- place ---------------------------------------------------------- #
    def place(self):
        """The last spot, if a screen still shows it; otherwise bottom corner."""
        x, y = self.app.cfg.get("mini_x"), self.app.cfg.get("mini_y")
        if type(x) is int and type(y) is int:
            middle = QPoint(x + SIZE // 2, y + SIZE // 2)
            if any(s.availableGeometry().contains(middle) for s in QGuiApplication.screens()):
                self.move(x, y)
                return
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - SIZE - 28, area.bottom() - SIZE - 28)

    def set_state(self, state, part=0.0):
        self.state, self.part = state, part
        self.update()

    # ----- mouse and keys -------------------------------------------------- #
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.held, self.moved = event.globalPosition().toPoint() - self.pos(), False

    def mouseMoveEvent(self, event):
        if self.held is not None:
            target = event.globalPosition().toPoint() - self.held
            if self.moved or (target - self.pos()).manhattanLength() > 5:
                self.moved = True
                self.move(target)

    def mouseReleaseEvent(self, event):
        if self.held is not None and self.moved:
            self.app.cfg["mini_x"], self.app.cfg["mini_y"] = self.x(), self.y()
            self.app.save()
        elif self.held is not None and self.state in ("done", "failed"):
            self.app.show_window()
        self.held = None

    def mouseDoubleClickEvent(self, event):
        self.held = None
        self.app.show_window()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.app.show_window()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction(tr("Open DropFlow"), self.app.show_window)
        menu.addAction(tr("Choose files"), lambda: self.app.window.pick_files(self.offer))
        menu.addSeparator()
        menu.addAction(tr("Close mini mode"), self.app.leave_mini)
        menu.addAction(tr("Quit"), self.app.quit)
        menu.exec(event.globalPos())

    # ----- dropping -------------------------------------------------------- #
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.setDropAction(Qt.CopyAction)
            event.accept()
            self.hot = True
            self.update()

    def dragMoveEvent(self, event):
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.hot = False
        self.update()

    def dropEvent(self, event):
        self.hot = False
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        event.setDropAction(Qt.CopyAction)
        event.accept()
        self.update()
        QTimer.singleShot(0, lambda: self.offer(paths))

    def offer(self, paths):
        """A short menu right here; most jobs then run without the big window."""
        window = self.app.window
        if window.job is not None:
            self.setToolTip(tr("Finish or cancel the current job first."))
            return
        if hasattr(window.flow, "add_paths"):  # unfinished pages: add to them, never lose them
            window.open_paths(paths)
            self.app.show_window()
            return
        self.set_state("idle")
        window.start_over()
        window.open_paths(paths)
        if not window.paths:
            return
        self.menu = menu = QMenu(self)
        for action, quick in window.quick_actions():
            menu.addAction(tr(window.name_of(action)) + ("" if quick else "…"), lambda a=action, q=quick: self.pick(a, q))
        menu.addSeparator()
        menu.addAction(tr("All actions…"), self.app.show_window)
        area = self.screen().availableGeometry()
        spot = self.mapToGlobal(QPoint(0, SIZE + 4))
        height = menu.sizeHint().height()
        if spot.y() + height > area.bottom():
            spot.setY(max(area.top(), self.y() - height - 4))
        self.activateWindow()  # so a click elsewhere closes the menu
        menu.popup(spot)

    def pick(self, action, quick):
        window = self.app.window
        window.choose(action)
        if quick:
            window.flow.run()
        if not quick or window.job is None:
            self.app.show_window()

    # ----- drawing --------------------------------------------------------- #
    def paintEvent(self, event):
        painter, t = QPainter(self), self.tokens
        painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        if self.name == "glass":
            back = QLinearGradient(area.topLeft(), area.bottomRight())
            back.setColorAt(0, QColor(46, 56, 122, 235))
            back.setColorAt(1, QColor(28, 24, 58, 235))
            painter.setBrush(back)
        else:
            painter.setBrush(QColor(t["bg"]))
        accent, edge = QColor(t["accent"]), QColor(t["subtle"])
        edge.setAlpha(110)
        painter.setPen(QPen(edge, 1))
        painter.drawRoundedRect(area, 24, 24)
        if self.state == "idle":
            dash = QColor(accent if self.hot else edge)
            painter.setPen(QPen(dash, 2, Qt.DashLine, Qt.RoundCap))
            glow = QColor(accent)
            glow.setAlpha(60 if self.hot else 0)
            painter.setBrush(glow)
            painter.drawRoundedRect(area.adjusted(9, 9, -9, -9), 17, 17)
        middle = QPointF(area.center().x(), area.center().y() - 12)
        text = {"idle": "Drop files here", "running": "Working…", "done": "Done", "failed": "Needs attention"}[self.state]
        if self.state == "running":
            ring = QRectF(middle.x() - 28, middle.y() - 28, 56, 56)
            track = QColor(edge)
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(track, 6))
            painter.drawEllipse(ring)
            painter.setPen(QPen(accent, 6, Qt.SolidLine, Qt.RoundCap))
            painter.drawArc(ring, 90 * 16, -round(360 * 16 * max(.04, self.part)))
            if self.part:
                text = f"{round(self.part * 100)}%"
        elif self.state == "idle":
            painter.drawPixmap(QPointF(middle.x() - 21, middle.y() - 21), theme.pixmap("drop", t["accent"], 42))
        else:
            color = t["green"] if self.state == "done" else t["red"]
            painter.setPen(QPen(QColor(color), 4))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(middle, 27, 27)
            painter.drawPixmap(QPointF(middle.x() - 17, middle.y() - 17), theme.pixmap("check" if self.state == "done" else "alert", color, 34))
        font = self.font()
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(t["fg"]))
        painter.drawText(QRectF(area.left() + 8, middle.y() + 34, area.width() - 16, 24), Qt.AlignCenter, tr(text))
