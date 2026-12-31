"""The chosen files as pictures: drag to reorder, × to remove."""
from pathlib import Path
import threading

from PIL import Image, ImageOps
from PySide6.QtCore import QEvent, QObject, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QListView, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate

import engine
from i18n import tr
from pdf_lock import PDF_LOCK

CARD, PICTURE = QSize(132, 146), QSize(112, 84)
TINTS = {"pdf": "#e5484d", "docx": "#2b6de8", "xlsx": "#1f9d61", "xls": "#1f9d61", "csv": "#1f9d61", "pptx": "#e2622b", "ppt": "#e2622b",
         "zip": "#b7791f", "rar": "#b7791f", "mp4": "#8b5cf6", "mkv": "#8b5cf6", "mov": "#8b5cf6"}


def pil_image(image):
    image = image.convert("RGBA")
    return QImage(image.tobytes(), image.width, image.height, image.width * 4, QImage.Format_RGBA8888).copy()


def load_picture(path):
    """(picture or None, pages) for one file."""
    path, suffix = Path(path), Path(path).suffix.lower()
    if suffix == ".pdf":
        with PDF_LOCK, engine.fitz.open(path) as document:
            if document.needs_pass:
                return None, 0
            page = document[0]
            scale = min(PICTURE.width() * 2 / max(1, page.rect.width), PICTURE.height() * 2 / max(1, page.rect.height))
            pix = page.get_pixmap(matrix=engine.fitz.Matrix(scale, scale), colorspace=engine.fitz.csRGB, alpha=False)
            return QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy(), len(document)
    if suffix in engine.IMG_EXTS:
        with Image.open(path) as image:
            image.draft("RGB", (PICTURE.width() * 2, PICTURE.height() * 2))
            image = ImageOps.exif_transpose(image)
            image.thumbnail((PICTURE.width() * 2, PICTURE.height() * 2))
            return pil_image(image), 0
    return None, 0


class Loader(QObject):
    """Loads pictures one by one, newest request first."""
    ready = Signal(str, object, int)

    def __init__(self):
        super().__init__()
        self.waiting, self.closed, self.wake = [], False, threading.Condition()
        self.thread = threading.Thread(target=self._run, name="DropFlowPictures", daemon=True)
        self.thread.start()

    def ask(self, path):
        with self.wake:
            self.waiting.append(str(path))
            self.wake.notify()

    def close(self):
        with self.wake:
            self.closed = True
            self.waiting.clear()
            self.wake.notify()

    def _run(self):
        while True:
            with self.wake:
                while not self.waiting and not self.closed:
                    self.wake.wait()
                if self.closed:
                    return
                path = self.waiting.pop()
            try:
                picture, pages = load_picture(path)
            except Exception:
                picture, pages = None, 0
            try:
                self.ready.emit(path, picture, pages)
            except RuntimeError:
                return  # the page was closed


class CardPainter(QStyledItemDelegate):
    def __init__(self, strip):
        super().__init__(strip)
        self.strip = strip

    def sizeHint(self, option, index):
        return CARD

    @staticmethod
    def cross(area):
        return QRect(area.right() - 26, area.top() + 6, 20, 20)

    def paint(self, painter, option, index):
        strip, tokens = self.strip, self.strip.tokens
        path = Path(index.data(Qt.UserRole))
        area = option.rect.adjusted(3, 3, -3, -3)
        picked, hover = bool(option.state & QStyle.State_Selected), bool(option.state & QStyle.State_MouseOver)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        back = QColor(tokens["hover" if hover or picked else "surface"])
        back.setAlpha(190)
        painter.setPen(QPen(QColor(tokens["accent"] if picked and strip.hasFocus() else tokens["hover"]), 1))
        painter.setBrush(back)
        painter.drawRoundedRect(QRectF(area).adjusted(.5, .5, -.5, -.5), 10, 10)
        frame = QRect(area.left() + (area.width() - PICTURE.width()) // 2, area.top() + 8, PICTURE.width(), PICTURE.height())
        picture = strip.pictures.get(str(path))
        if picture:
            size = (picture.size() / 2).scaled(PICTURE, Qt.KeepAspectRatio)
            spot = QRect(frame.center().x() - size.width() // 2, frame.center().y() - size.height() // 2, size.width(), size.height())
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(spot), 4, 4)
            painter.setClipPath(clip)
            painter.drawPixmap(spot, picture)
            painter.setClipping(False)
        else:
            name = tr("Folder") if path.is_dir() else (path.suffix[1:].upper()[:5] or "?")
            tint = QColor(TINTS.get(path.suffix[1:].lower(), tokens["subtle"]))
            sheet = QRectF(frame.center().x() - 27, frame.top() + 6, 54, 70)
            painter.setPen(Qt.NoPen)
            painter.setBrush(tint)
            painter.drawRoundedRect(sheet, 7, 7)
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(13)
            painter.setFont(font)
            painter.setPen(Qt.white)
            painter.drawText(sheet, Qt.AlignCenter, name)
        font = strip.font()
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(QColor(tokens["fg"]))
        line = QRect(area.left() + 7, frame.bottom() + 6, area.width() - 14, 17)
        painter.drawText(line, Qt.AlignCenter, QFontMetrics(font).elidedText(path.name, Qt.ElideMiddle, line.width()))
        painter.setPen(QColor(tokens["subtle"]))
        font.setPixelSize(11)
        painter.setFont(font)
        painter.drawText(line.translated(0, 16), Qt.AlignCenter, strip.detail(path))
        if hover or picked:
            spot = self.cross(area)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(20, 22, 34, 200))
            painter.drawEllipse(spot)
            painter.setPen(QPen(Qt.white, 1.8, Qt.SolidLine, Qt.RoundCap))
            inner = spot.adjusted(6, 6, -6, -6)
            painter.drawLine(inner.topLeft(), inner.bottomRight())
            painter.drawLine(inner.topRight(), inner.bottomLeft())
        painter.restore()

    def editorEvent(self, event, model, option, index):
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton \
                and self.cross(option.rect.adjusted(3, 3, -3, -3)).contains(event.position().toPoint()):
            row = index.row()
            self.strip.removing = row
            return True
        if event.type() == QEvent.MouseButtonRelease and self.strip.removing == index.row():
            self.strip.removing = -1
            self.strip.remove(index.row())
            return True
        return False


class FilesStrip(QListWidget):
    changed = Signal(list, bool)  # paths, whether a file was removed

    def __init__(self, tokens, paths, pictures=None, pages=None):
        super().__init__()
        self.tokens, self.paths = tokens, [Path(p) for p in paths]
        self.pictures = {} if pictures is None else pictures  # shared, so a new page need not load them again
        self.pages = {} if pages is None else pages
        self.sizes, self.asked, self.removing = {}, set(self.pictures), -1
        self.setObjectName("strip")
        self.setViewMode(QListView.IconMode)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(False)
        self.setUniformItemSizes(True)
        self.setGridSize(CARD)
        self.setMouseTracking(True)
        self.setDragDropMode(QAbstractItemView.InternalMove if len(paths) > 1 else QAbstractItemView.NoDragDrop)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedHeight(CARD.height() + 16)
        self.setAccessibleName(tr("Chosen files"))
        self.setItemDelegate(CardPainter(self))
        self.loader = Loader()
        self.loader.ready.connect(self._ready)
        self.horizontalScrollBar().valueChanged.connect(lambda _: self._load_visible())
        self.fill()

    def detail(self, path):
        if path not in self.sizes:
            try:
                self.sizes[path] = "" if path.is_dir() else engine.fmt_size(path.stat().st_size)
            except OSError:
                self.sizes[path] = "—"
        pages = self.pages.get(str(path), 0)
        count = tr("1 page") if pages == 1 else tr("{n} pages").replace("{n}", str(pages)) if pages else ""
        return " · ".join(part for part in (count, self.sizes[path] and f"\u2066{self.sizes[path]}\u2069") if part)

    def fill(self, select=-1):
        self.clear()
        for path in self.paths:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, str(path))
            item.setData(Qt.AccessibleTextRole, path.name)
            item.setToolTip(str(path))
            self.addItem(item)
        if 0 <= select < len(self.paths):
            self.setCurrentRow(select)
        self._load_visible()

    def _load_visible(self):
        near = self.viewport().rect().adjusted(-200, 0, 400, 0)
        for index in range(self.count()):
            path = self.item(index).data(Qt.UserRole)
            if path not in self.asked and self.visualItemRect(self.item(index)).intersects(near):
                self.asked.add(path)
                self.loader.ask(path)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._load_visible()

    def _ready(self, path, picture, pages):
        if picture is not None:
            self.pictures[path] = QPixmap.fromImage(picture)
        if pages:
            self.pages[path] = pages
        self.viewport().update()

    def move(self, start, end):
        if start != end and 0 <= start < len(self.paths) and 0 <= end < len(self.paths):
            self.paths.insert(end, self.paths.pop(start))
            self.fill(end)
            self.changed.emit(list(self.paths), False)

    def remove(self, row):
        if 0 <= row < len(self.paths):
            self.paths.pop(row)
            self.fill(min(row, len(self.paths) - 1))
            self.changed.emit(list(self.paths), True)

    def dropEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return
        start, point = self.currentRow(), event.position().toPoint()
        centers = [self.visualItemRect(self.item(i)).center().x() for i in range(self.count())]
        end = min(range(len(centers)), key=lambda i: abs(centers[i] - point.x()))
        event.setDropAction(Qt.IgnoreAction)
        event.accept()
        self.move(start, end)

    def wheelEvent(self, event):
        bar = self.horizontalScrollBar()
        delta = event.angleDelta()
        bar.setValue(bar.value() - (delta.y() or delta.x()))
        event.accept()

    def keyPressEvent(self, event):
        row, step = self.currentRow(), {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(event.key(), 0)
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.remove(row)
        elif step and event.modifiers() & Qt.ControlModifier:
            self.move(row, row + (-step if self.isRightToLeft() else step))
        else:
            super().keyPressEvent(event)

    def dispose(self):
        self.loader.close()
