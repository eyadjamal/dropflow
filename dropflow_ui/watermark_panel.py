"""Watermark settings with a live preview of the first page."""
from pathlib import Path
import threading

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

import engine
import watermark
from pdf_lock import PDF_LOCK
from .files_strip import pil_image


class Page(QObject):
    ready = Signal(object, float, float, bool)


class WatermarkPreview(QWidget):
    def __init__(self, tokens, paths, read):
        super().__init__()
        self.tokens, self.read, self.picture = tokens, read, None
        self.page_width, self.page_height, self.dark = 595.0, 842.0, False
        self.setMinimumHeight(300)
        self.page = Page()
        self.page.ready.connect(self._ready)
        page, path = self.page, next((Path(p) for p in paths if Path(p).suffix.lower() == ".pdf" or Path(p).suffix.lower() in engine.IMG_EXTS), None)

        def work():
            try:
                if path.suffix.lower() == ".pdf":
                    with PDF_LOCK, engine._open_pdf(path) as document:
                        sheet = document[0]
                        width, height, dark = sheet.rect.width, sheet.rect.height, watermark._dark(sheet)
                        scale = min(900 / max(1, width), 900 / max(1, height))
                        pix = sheet.get_pixmap(matrix=engine.fitz.Matrix(scale, scale), colorspace=engine.fitz.csRGB, alpha=False)
                        image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
                else:
                    photo = engine.load_image(path)
                    width, height = photo.size
                    photo = photo.convert("RGBA")
                    photo.thumbnail((900, 900))
                    tiny = photo.convert("L").resize((16, 16))
                    dark, image = sum(tiny.tobytes()) / 256 < 105, pil_image(photo)
                page.ready.emit(image, float(width), float(height), dark)
            except Exception:
                engine.log.info("No watermark preview", exc_info=True)
        if path:
            threading.Thread(target=work, daemon=True).start()

    def _ready(self, image, width, height, dark):
        self.picture, self.page_width, self.page_height, self.dark = QPixmap.fromImage(image), width, height, dark
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        scale = min((self.width() - 8) / self.page_width, (self.height() - 8) / self.page_height)
        size = QPointF(self.page_width * scale, self.page_height * scale)
        area = QRectF((self.width() - size.x()) / 2, (self.height() - size.y()) / 2, size.x(), size.y())
        if self.picture:
            painter.drawPixmap(area, self.picture, QRectF(self.picture.rect()))
        else:
            painter.fillRect(area, Qt.white)
        options = self.read()
        try:
            path = watermark.layout(watermark.text_path(options["text"]), self.page_width, self.page_height, options["position"], options["size"])
        except ValueError:
            return
        path.setFillRule(Qt.WindingFill)
        color = QColor(*watermark._rgb(options["color"], self.dark))
        color.setAlphaF(options["opacity"] / 100)
        painter.setClipRect(area)
        painter.translate(area.topLeft())
        painter.scale(scale, scale)
        painter.fillPath(path, color)
