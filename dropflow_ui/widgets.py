"""Small shared widgets."""
from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from . import theme


def label(text, kind="", wrap=False):
    item = QLabel(text)
    item.setObjectName(kind)
    item.setWordWrap(wrap)
    item.setTextFormat(Qt.PlainText)
    return item


def button(text, slot, kind=""):
    item = QPushButton(text)
    item.setObjectName(kind)
    item.setCursor(Qt.PointingHandCursor)
    item.setFocusPolicy(Qt.TabFocus)
    item.clicked.connect(lambda _=False: slot())
    return item


def row(*items, spacing=8, stretch=True):
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    if stretch and None not in items:
        layout.addStretch(1)
    return layout


def grow(layout, index):
    """Give one item in a row all the spare width."""
    last = layout.itemAt(layout.count() - 1)
    if last.spacerItem() and index != layout.count() - 1:
        layout.takeAt(layout.count() - 1)
    layout.setStretch(index, 1)


def card(*items, spacing=10):
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(spacing)
    for item in items:
        layout.addWidget(item) if isinstance(item, QWidget) else layout.addLayout(item)
    return frame


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


class Elided(QLabel):
    """One-line label that shortens file names in the middle."""
    def __init__(self, text="", kind=""):
        super().__init__()
        self.setObjectName(kind)
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.full = ""
        self.set_full(text)

    def set_full(self, text):
        self.full = text
        self.setToolTip(text)
        self._fit()

    def _fit(self):
        self.setText(QFontMetrics(self.font()).elidedText(self.full, Qt.ElideMiddle, max(20, self.width() - 2)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.FontChange:
            self._fit()


class Scroll(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.inner = QWidget()
        self.body = QVBoxLayout(self.inner)
        self.body.setContentsMargins(0, 0, 8, 8)
        self.body.setSpacing(10)
        self.setWidget(self.inner)


class DropArea(QFrame):
    """The large dashed target. The window receives the drop; this only reacts."""
    def __init__(self, tokens, title, hint, buttons):
        super().__init__()
        self.tokens, self.hot = tokens, False
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.addStretch(1)
        mark = QLabel()
        mark.setPixmap(theme.pixmap("drop", tokens["accent"], 46))
        for item in (mark, label(title, "h1"), label(hint, "muted", True)):
            item.setAlignment(Qt.AlignCenter)
            layout.addWidget(item)
        layout.addSpacing(16)
        layout.addLayout(row(None, *buttons, None, spacing=10))
        layout.addStretch(1)

    def set_hot(self, hot):
        self.hot = hot
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        accent = QColor(self.tokens["accent"])
        edge = QColor(accent if self.hot else QColor(self.tokens["subtle"]))
        edge.setAlpha(255 if self.hot else 120)
        accent.setAlpha(46 if self.hot else 10)
        painter.setPen(QPen(edge, 2, Qt.DashLine, Qt.RoundCap))
        painter.setBrush(accent)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 18, 18)


class ActionCard(QPushButton):
    starred = Signal()

    def __init__(self, title, hint, tokens, favorite, star_tip):
        super().__init__()
        self.setObjectName("action")
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(title)
        self.setAccessibleDescription(hint)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(66)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        text = QVBoxLayout()
        text.setSpacing(1)
        name, sub = Elided(title), Elided(hint, "small")
        name.setStyleSheet("font-weight:600")
        for item in (name, sub):
            item.setAttribute(Qt.WA_TransparentForMouseEvents)
            text.addWidget(item)
        layout.addLayout(text, 1)
        star = QToolButton()
        star.setIcon(theme.icon("star_on" if favorite else "star", tokens["accent"] if favorite else tokens["subtle"], 18))
        star.setIconSize(QSize(18, 18))
        star.setToolTip(star_tip)
        star.setAccessibleName(f"{star_tip}: {title}")
        star.clicked.connect(self.starred)
        layout.addWidget(star)


class QrCode(QWidget):
    """Always dark on white so every phone camera can read it."""
    def __init__(self):
        super().__init__()
        self.matrix = []

    def set_text(self, text):
        import segno
        self.matrix = [list(line) for line in segno.make(text, error="m", micro=False).matrix_iter(border=4)]
        cells = len(self.matrix)
        side = cells * max(4, round(260 / cells))
        self.setFixedSize(side, side)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(Qt.white)
        painter.drawRoundedRect(self.rect(), 12, 12)
        if not self.matrix:
            return
        painter.setRenderHint(QPainter.Antialiasing, False)
        ratio = self.devicePixelRatioF()
        cell = int(self.width() * ratio / len(self.matrix)) / ratio  # whole pixels stay sharp
        offset = (self.width() - cell * len(self.matrix)) / 2
        for y, line in enumerate(self.matrix):
            for x, dark in enumerate(line):
                if dark:
                    painter.fillRect(QRectF(offset + x * cell, offset + y * cell, cell, cell), Qt.black)


def two_columns(cards):
    grid = QGridLayout()
    grid.setSpacing(10)
    for index, item in enumerate(cards):
        grid.addWidget(item, index // 2, index % 2)
    grid.setColumnStretch(0, 1)
    grid.setColumnStretch(1, 1)
    return grid
