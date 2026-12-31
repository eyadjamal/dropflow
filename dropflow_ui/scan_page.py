"""Check scanned pages: corners, look and order, then one PDF."""
from functools import partial
from pathlib import Path
import threading

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QHBoxLayout, QListView, QListWidget, QListWidgetItem, QMessageBox,
                               QVBoxLayout, QWidget)

import engine
import paper_scan
from i18n import tr
from .files_strip import pil_image
from .widgets import button, label, row

SIDE = 900


class Finder(QObject):
    ready = Signal(str, object, object)


class CornerEditor(QWidget):
    changed = Signal()

    def __init__(self, tokens):
        super().__init__()
        self.tokens, self.picture, self.corners, self.held, self.active = tokens, None, None, -1, 0
        self.setMinimumSize(260, 300)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(tr("Drag the four corners to the edges of the paper."))

    def show_page(self, picture, corners):
        self.picture, self.corners = picture, corners
        self.update()

    def area(self):
        size = self.picture.size().scaled(self.size() - QSize(28, 28), Qt.KeepAspectRatio)
        return QRectF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2, size.width(), size.height())

    def points(self):
        area = self.area()
        return [QPointF(area.left() + x * area.width(), area.top() + y * area.height()) for x, y in self.corners]

    def paintEvent(self, event):
        painter = QPainter(self)
        if not self.picture:
            painter.setPen(QColor(self.tokens["subtle"]))
            painter.drawText(self.rect(), Qt.AlignCenter, tr("Loading…"))
            return
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(self.area(), self.picture, QRectF(self.picture.rect()))
        accent = QColor(self.tokens["accent"])
        fill = QColor(accent)
        fill.setAlpha(36)
        painter.setPen(QPen(accent, 2.4))
        painter.setBrush(fill)
        painter.drawPolygon(QPolygonF(self.points()))
        for index, point in enumerate(self.points()):
            painter.setPen(QPen(QColor("#ffffff"), 2.4))
            painter.setBrush(accent)
            painter.drawEllipse(point, 9 if index == self.active and self.hasFocus() else 7.5, 9 if index == self.active and self.hasFocus() else 7.5)

    def mousePressEvent(self, event):
        if self.picture:
            near = [(p - event.position()).manhattanLength() for p in self.points()]
            if min(near) < 44:
                self.held = self.active = near.index(min(near))
                self.update()

    def _put(self, index, x, y):
        corners = list(self.corners)
        corners[index] = (min(1.0, max(0.0, x)), min(1.0, max(0.0, y)))
        turns = [(b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
                 for a, b, c in ((corners[i], corners[(i + 1) % 4], corners[(i + 2) % 4]) for i in range(4))]
        if min(turns) > .004:  # keep a proper four-sided shape
            self.corners = tuple(corners)
            self.update()
            self.changed.emit()

    def mouseMoveEvent(self, event):
        if self.picture and self.held >= 0:
            area = self.area()
            self._put(self.held, (event.position().x() - area.left()) / area.width(), (event.position().y() - area.top()) / area.height())
        elif self.picture:
            near = min((p - event.position()).manhattanLength() for p in self.points())
            self.setCursor(Qt.SizeAllCursor if near < 44 else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event):
        self.held = -1

    def keyPressEvent(self, event):
        step = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}.get(event.key())
        if event.key() == Qt.Key_Space:
            self.active = (self.active + 1) % 4
            self.update()
        elif step and self.corners:
            x, y = self.corners[self.active]
            self._put(self.active, x + step[0] * .004, y + step[1] * .004)
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()


class ScanPage(QWidget):
    def __init__(self, window, action, paths, folder=""):
        super().__init__()
        self.window_, self.action, self.folder = window, action, folder
        self.pages, self.photos, self.style_name = [], {}, "document"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(label(tr("Scan paper"), "h1"))
        layout.addWidget(label(tr("Drag the four corners to the edges of the paper."), "muted", True))
        self.styles = QButtonGroup(self)
        looks = []
        for name, text in (("document", "Clean document"), ("bw", "Black and white"), ("photo", "Original photo")):
            item = button(tr(text), partial(self._look, name), "choice")
            item.setCheckable(True)
            item.setChecked(name == "document")
            self.styles.addButton(item)
            looks.append(item)
        layout.addLayout(row(*looks, None, button(tr("Rotate"), self.rotate), button(tr("Remove"), self.remove)))
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setFlow(QListView.TopToBottom)
        self.list.setWrapping(False)
        self.list.setMovement(QListView.Static)
        self.list.setIconSize(QSize(74, 96))
        self.list.setGridSize(QSize(104, 128))
        self.list.setFixedWidth(126)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(lambda _: self._show())
        self.editor, self.result = CornerEditor(window.tokens), label("")
        self.editor.changed.connect(self._corners)
        self.result.setAlignment(Qt.AlignCenter)
        self.result.setMinimumWidth(220)
        views = QHBoxLayout()
        views.setSpacing(16)
        views.addWidget(self.list)
        views.addWidget(self.editor, 3)
        views.addWidget(self.result, 2)
        layout.addLayout(views, 1)
        self.up, self.down = button(tr("Move up"), partial(self.move, -1), "quiet"), button(tr("Move down"), partial(self.move, 1), "quiet")
        self.go = button(tr("Create PDF"), self.finish, "primary")
        layout.addLayout(row(button(tr("Back"), self.back, "quiet"), self.up, self.down, None, self.go))
        self.timer = QTimer(self, singleShot=True, interval=70)
        self.timer.timeout.connect(self._preview)
        self.finder = Finder()
        self.finder.ready.connect(self._found)
        self.add_paths(paths)

    def add_paths(self, paths):
        paths = [Path(p) for p in paths if Path(p).suffix.lower() in engine.IMG_EXTS]
        for path in paths:
            self.pages.append({"source": str(path), "corners": None, "rotation": 0})
        self._fill(max(0, self.list.currentRow()))
        finder = self.finder

        def work():
            for path in paths:
                try:
                    photo = paper_scan.open_photo(path, SIDE)
                    finder.ready.emit(str(path), photo, paper_scan.find_corners(photo))
                except RuntimeError:
                    return
                except Exception as exc:
                    try:
                        finder.ready.emit(str(path), None, str(exc))
                    except RuntimeError:
                        return
        threading.Thread(target=work, name="DropFlowScan", daemon=True).start()

    def _found(self, path, photo, corners):
        if photo is None:
            self.pages = [p for p in self.pages if p["source"] != path]
            QMessageBox.warning(self, "DropFlow", f"{Path(path).name}: {corners}")
        else:
            self.photos[path] = (photo, QPixmap.fromImage(pil_image(photo)))
            for page in self.pages:
                if page["source"] == path and page["corners"] is None:
                    page["corners"] = corners
        self._fill(max(0, self.list.currentRow()))

    def _fill(self, select):
        self.list.blockSignals(True)
        self.list.clear()
        for index, page in enumerate(self.pages):
            photo = self.photos.get(page["source"])
            picture = QIcon()
            for mode in (QIcon.Normal, QIcon.Selected) if photo else ():  # keep the colors when chosen
                picture.addPixmap(photo[1], mode)
            item = QListWidgetItem(picture, str(index + 1))
            item.setTextAlignment(Qt.AlignHCenter)
            self.list.addItem(item)
        self.list.setCurrentRow(min(select, len(self.pages) - 1))
        self.list.blockSignals(False)
        self._show()

    def current(self):
        index = self.list.currentRow()
        return self.pages[index] if 0 <= index < len(self.pages) else None

    def _show(self):
        page = self.current()
        photo = self.photos.get(page["source"]) if page else None
        self.editor.show_page(photo[1] if photo else None, page["corners"] if photo else None)
        index = self.list.currentRow()
        self.up.setEnabled(index > 0)
        self.down.setEnabled(0 <= index < len(self.pages) - 1)
        self.go.setEnabled(bool(self.pages) and all(p["corners"] for p in self.pages))
        self.timer.start()

    def _corners(self):
        self.current()["corners"] = self.editor.corners
        self.timer.start()

    def _look(self, name):
        self.style_name = name
        self.timer.start()

    def _preview(self):
        page = self.current()
        photo = self.photos.get(page["source"]) if page else None
        if not photo:
            self.result.clear()
            return
        try:
            image = paper_scan.straighten(photo[0], page["corners"])
            if page["rotation"]:
                image = image.rotate(-page["rotation"], expand=True)
            picture = QPixmap.fromImage(pil_image(paper_scan.clean(image, self.style_name)))
        except ValueError:
            return
        ratio = self.devicePixelRatioF()
        picture = picture.scaled(self.result.size() * ratio, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        picture.setDevicePixelRatio(ratio)
        self.result.setPixmap(picture)

    def rotate(self):
        if self.current():
            self.current()["rotation"] = (self.current()["rotation"] + 90) % 360
            self.timer.start()

    def remove(self):
        index = self.list.currentRow()
        if index >= 0:
            self.pages.pop(index)
            self._fill(min(index, len(self.pages) - 1))

    def move(self, step):
        index = self.list.currentRow()
        if 0 <= index + step < len(self.pages):
            self.pages.insert(index + step, self.pages.pop(index))
            self._fill(index + step)

    def back(self):
        if self.folder:
            self.window_.start_over()
        else:
            self.window_.back_to_actions()

    def finish(self):
        self.window_.paths = list(dict.fromkeys(Path(p["source"]) for p in self.pages))
        options = {"_scan": [dict(p) for p in self.pages], "style": self.style_name}
        if self.folder:
            options["_scan_folder"] = str(self.folder)
        self.window_.start(self.action, options)
