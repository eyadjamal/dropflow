"""Before/after panel shown while choosing a compression quality."""
from pathlib import Path
import threading

from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QVBoxLayout, QWidget

import engine
from compress_preview import busiest_box, make_sample
from i18n import tr
from .widgets import label, row


def to_pixmap(image):
    data = image.convert("RGB")
    return QPixmap.fromImage(QImage(data.tobytes(), data.width, data.height, data.width * 3, QImage.Format_RGB888).copy())


class Pane(QWidget):
    dragged = Signal(QPoint)

    def __init__(self, tokens):
        super().__init__()
        self.tokens, self.picture, self.offset, self.last, self.dim = tokens, None, QPoint(), None, False
        self.setMinimumHeight(210)
        self.setCursor(Qt.OpenHandCursor)

    def span(self):
        """How far the sample can move inside the pane."""
        if not self.picture:
            return QPoint()
        size = self.picture.size() / self.picture.devicePixelRatio()
        return QPoint(max(0, size.width() - self.width()), max(0, size.height() - self.height()))

    def mousePressEvent(self, event):
        self.last = event.position().toPoint()
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.last is not None:
            point = event.position().toPoint()
            self.dragged.emit(self.last - point)
            self.last = point

    def mouseReleaseEvent(self, event):
        self.last = None
        self.setCursor(Qt.OpenHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(self.tokens["hover"]))
        if self.picture:
            if self.dim:
                painter.setOpacity(.35)
            size = self.picture.size() / self.picture.devicePixelRatio()
            x = -self.offset.x() if size.width() > self.width() else (self.width() - size.width()) // 2
            y = -self.offset.y() if size.height() > self.height() else (self.height() - size.height()) // 2
            painter.drawPixmap(QRect(QPoint(x, y), size), self.picture)


class Worker(QObject):
    """One background thread that always works on the newest request."""
    ready = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self):
        super().__init__()
        self.request, self.closed, self.context = None, False, None
        self.wake = threading.Condition()
        self.thread = threading.Thread(target=self._run, name="DropFlowCompare", daemon=True)
        self.thread.start()

    def ask(self, *request):
        with self.wake:
            self.request = request
            if self.context:
                self.context.cancel()
            self.wake.notify()

    def close(self):
        with self.wake:
            self.closed, self.request = True, None
            if self.context:
                self.context.cancel()
            self.wake.notify()

    def _run(self):
        while True:
            with self.wake:
                self.context = None
                while not self.request and not self.closed:
                    self.wake.wait()
                if self.closed:
                    return
                (token, action, path, quality), self.request = self.request, None
                context = self.context = engine.JobContext(lambda _: None)
            try:
                sample, error = make_sample(action, path, quality, context), ""
            except engine.Cancelled:
                continue
            except Exception as exc:
                sample, error = None, str(exc) or type(exc).__name__
            if context.cancelled:
                continue
            try:
                self.ready.emit(token, sample) if sample else self.failed.emit(token, error)
            except RuntimeError:
                return  # the page was closed


class ComparePanel(QFrame):
    def __init__(self, tokens, action, paths, read_quality):
        super().__init__()
        self.setObjectName("card")
        self.action, self.paths, self.read = action, [Path(p) for p in paths], read_quality
        self.token, self.sample = 0, None
        self.worker = Worker()
        self.worker.ready.connect(self._ready)
        self.worker.failed.connect(self._failed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(10)
        self.files = QComboBox()
        for path in self.paths[:200]:
            self.files.addItem(path.name)
        self.files.setVisible(len(self.paths) > 1)
        self.files.setMaximumWidth(280)
        self.files.activated.connect(lambda _: self.schedule())
        self.saved = label("", "good")
        layout.addLayout(row(label(tr("Preview"), "h2"), self.saved, None, self.files, spacing=14))
        self.before, self.after = label(tr("Before"), "muted"), label(tr("After"), "muted")
        self.panes = [Pane(tokens), Pane(tokens)]
        columns = QHBoxLayout()
        columns.setSpacing(12)
        for text, pane in zip((self.before, self.after), self.panes):
            pane.dragged.connect(self._drag)
            column = QVBoxLayout()
            column.setSpacing(6)
            column.addWidget(text)
            column.addWidget(pane, 1)
            columns.addLayout(column, 1)
        layout.addLayout(columns)
        self.note = label(tr("Drag the picture to look around."), "small", True)
        layout.addWidget(self.note)
        self.timer = QTimer(self, singleShot=True, interval=350)
        self.timer.timeout.connect(self._ask)
        self.schedule()

    def schedule(self):
        self.token += 1
        self.after.setText(tr("After") + " · " + tr("Checking…"))
        self.saved.setText("")
        self.panes[1].dim = True
        self.panes[1].update()
        self.timer.start()

    def _ask(self):
        self.worker.ask(self.token, self.action, self.paths[max(0, self.files.currentIndex())], self.read())

    def _ready(self, token, sample):
        if token != self.token:
            return
        self.sample = sample
        first = self.panes[0].picture is None or self.panes[0].picture.size().width() != sample.left.width
        ratio = self.devicePixelRatioF()
        for pane, image in zip(self.panes, (sample.left, sample.right)):
            pane.picture, pane.dim = to_pixmap(image), False
            pane.picture.setDevicePixelRatio(ratio)
        if first:
            pane = self.panes[0]
            box = busiest_box(sample.left, (round(pane.width() * ratio), round(pane.height() * ratio)))
            self._place(QPoint(round(box[0] / ratio), round(box[1] / ratio)))
        self._place(self.panes[0].offset)
        about = tr("about") + " " if sample.estimated else ""
        self.before.setText(f"{tr('Before')} · {engine.fmt_size(sample.before)}")
        self.after.setText(f"{tr('After')} · {about}{engine.fmt_size(min(sample.after, sample.before))}")
        if sample.unchanged:
            self.saved.setText("")
            self.note.setText(tr("This file won't get smaller at this quality. It will be left as it is."))
        else:
            self.saved.setText(f"{about}{100 - sample.after * 100 / sample.before:.0f}% " + tr("smaller"))
            self.note.setText(tr("Drag the picture to look around."))

    def _failed(self, token, message):
        if token == self.token:
            self.after.setText(tr("After"))
            self.note.setText(tr("No preview for this file.") + " " + tr(message))

    def _drag(self, delta):
        self._place(self.panes[0].offset + delta)

    def _place(self, point):
        span = self.panes[0].span()
        point = QPoint(max(0, min(span.x(), point.x())), max(0, min(span.y(), point.y())))
        for pane in self.panes:
            pane.offset = point
            pane.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self, lambda: self._place(self.panes[0].offset))

    def dispose(self):
        self.timer.stop()
        self.worker.close()
