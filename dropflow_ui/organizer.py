"""Visual PDF page organizer."""
from functools import partial
from pathlib import Path
import queue
import threading

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QKeySequence, QPixmap, QShortcut, QTransform
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QListView, QListWidget, QListWidgetItem,
                               QMessageBox, QVBoxLayout, QWidget)

from i18n import tr
from pdf_lock import PDF_LOCK
from pdf_organizer import PageModel, read_pages
from .widgets import button, label, row

THUMB = QSize(132, 172)


class ThumbWorker(QObject):
    ready = Signal(str, int, QImage)

    def __init__(self):
        super().__init__()
        self.jobs = queue.Queue()
        threading.Thread(target=self._run, name="DropFlowPages", daemon=True).start()

    def _run(self):
        import pymupdf
        source, document = None, None
        while True:
            job = self.jobs.get()
            if job is None:
                break
            try:
                with PDF_LOCK:
                    if job[0] != source:
                        if document:
                            document.close()
                        source, document = job[0], pymupdf.open(job[0])
                    page = document[job[1]]
                    scale = min(THUMB.width() * 2 / max(1, page.rect.width), THUMB.height() * 2 / max(1, page.rect.height))
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
                    image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
                    del page, pix
                self.ready.emit(job[0], job[1], image)
            except RuntimeError:
                break  # the window was closed
            except Exception:
                source, document = None, None
        if document:
            with PDF_LOCK:
                document.close()


class PageList(QListWidget):
    moved = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setIconSize(THUMB)
        self.setGridSize(QSize(THUMB.width() + 30, THUMB.height() + 46))
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setDropIndicatorShown(True)

    def dropEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return
        start, point = self.currentRow(), event.position().toPoint()
        target = self.indexAt(point)
        if target.isValid():
            end = target.row()
        else:
            # Between cards or after the last one: use the nearest card.
            distance = lambda i: (self.visualItemRect(self.item(i)).center() - point).manhattanLength()
            end = min(range(self.count()), key=distance)
        event.setDropAction(Qt.IgnoreAction)
        event.accept()
        if start >= 0 and start != end:
            self.moved.emit(start, end)


class OrganizerPage(QWidget):
    def __init__(self, window, action, paths):
        super().__init__()
        self.window_, self.action, self.sources = window, action, [Path(p) for p in paths]
        with PDF_LOCK:
            self.model = PageModel(read_pages(paths))
        self.images = {}
        self.worker = ThumbWorker()
        self.worker.ready.connect(self._thumb)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(label(tr("Organize pages"), "h1"))
        layout.addWidget(label(tr("Drag pages to change their order.") + " " + tr("Your originals are never changed."), "muted", True))
        self.count = label("", "muted")
        self.undo_button = button(tr("Undo"), self.undo, "quiet")
        self.page_buttons = [button(tr("Rotate left"), partial(self.rotate, 270)), button(tr("Rotate right"), partial(self.rotate, 90)),
                             button(tr("Remove"), self.remove)]
        layout.addLayout(row(*self.page_buttons, button(tr("Add PDF"), self.add), self.undo_button, None, self.count))
        self.list = PageList()
        self.list.moved.connect(self.move)
        self.list.currentRowChanged.connect(lambda _: self._state())
        layout.addWidget(self.list, 1)
        self.next = button(tr("Continue"), self.finish, "primary")
        layout.addLayout(row(button(tr("Back"), window.back_to_actions, "quiet"), None, self.next))
        QShortcut(QKeySequence.Undo, self, self.undo, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence.Delete, self, self.remove, context=Qt.WidgetWithChildrenShortcut)
        self._request(self.model.pages)
        self.refresh(0)
        self.list.setFocus()

    def _request(self, pages):
        for page in pages:
            if (page.source, page.number) not in self.images:
                self.worker.jobs.put((page.source, page.number))

    def _icon(self, page):
        image = self.images.get((page.source, page.number))
        if image is None:
            blank = QPixmap(THUMB)
            blank.fill(Qt.white)
            return self._plain(blank)
        if page.rotation:
            image = image.transformed(QTransform().rotate(page.rotation))
        image = image.scaled(THUMB * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        image.setDevicePixelRatio(2)
        return self._plain(QPixmap.fromImage(image))

    @staticmethod
    def _plain(picture):
        """Keep the page colors when the card is selected."""
        icon = QIcon(picture)
        icon.addPixmap(picture, QIcon.Selected)
        return icon

    def _thumb(self, source, number, image):
        self.images[(source, number)] = image
        for index, page in enumerate(self.model.pages):
            if (page.source, page.number) == (source, number) and self.list.item(index):
                self.list.item(index).setIcon(self._icon(page))

    def refresh(self, select=None):
        select = self.list.currentRow() if select is None else select
        self.list.clear()
        for index, page in enumerate(self.model.pages):
            item = QListWidgetItem(self._icon(page), str(index + 1))
            item.setTextAlignment(Qt.AlignHCenter)
            item.setToolTip(f"{Path(page.source).name} · {page.number + 1}")
            self.list.addItem(item)
        if self.model.pages:
            self.list.setCurrentRow(max(0, min(select, len(self.model.pages) - 1)))
        self._state()

    def _state(self):
        picked = self.list.currentRow() >= 0
        for item in self.page_buttons:
            item.setEnabled(picked)
        self.undo_button.setEnabled(bool(self.model.history))
        self.next.setEnabled(bool(self.model.pages))
        self.count.setText(f"{len(self.model.pages)} {tr('pages')}")

    def _uid(self):
        index = self.list.currentRow()
        return self.model.pages[index].uid if 0 <= index < len(self.model.pages) else None

    def move(self, start, end):
        self.model.move(self.model.pages[start].uid, end)
        self.refresh(end)

    def rotate(self, degrees):
        if self._uid():
            self.model.rotate(self._uid(), degrees)
            self.refresh()

    def remove(self):
        if self._uid():
            self.model.remove(self._uid())
            self.refresh()

    def undo(self):
        self.model.undo()
        self.refresh()

    def add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Add PDF"), str(self.sources[0].parent), "PDF (*.pdf)")
        self.add_paths(paths)

    def add_paths(self, paths):
        paths = [Path(p) for p in paths if Path(p).suffix.lower() == ".pdf"]
        if not paths:
            return
        try:
            with PDF_LOCK:
                pages = read_pages(paths)
        except Exception as exc:
            QMessageBox.warning(self, "DropFlow", str(exc))
            return
        known = {str(p.resolve()) for p in self.sources}
        self.sources += [p for p in paths if str(p.resolve()) not in known]
        self.model.append(pages)
        self._request(pages)
        self.refresh(len(self.model.pages) - 1)

    def finish(self):
        self.window_.paths = list(self.sources)
        self.window_.show_options(self.action, {"_pdf_plan": self.model.plan()})

    def dispose(self):
        with self.worker.jobs.mutex:
            self.worker.jobs.queue.clear()
        self.worker.jobs.put(None)
