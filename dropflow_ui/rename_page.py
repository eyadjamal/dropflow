"""Bulk rename: see every new name before anything changes."""
from pathlib import Path
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QHeaderView, QLineEdit, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

import engine
from i18n import tr
from rename_files import make_plan, taken_date
from .widgets import button, card, grow, label, row


class Dates(QObject):
    ready = Signal(dict)


class RenamePage(QWidget):
    def __init__(self, window, action, paths):
        super().__init__()
        self.window_, self.action = window, action
        self.paths, self.plan, self.dates = [Path(p) for p in paths], [], {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(label(tr("Rename files"), "h1"))
        layout.addWidget(label(tr("Check the new names first. You can undo this afterwards."), "muted", True))
        self.modes = QButtonGroup(self)
        self.number, self.swap = button(tr("Name and number"), lambda: self._mode(), "choice"), button(tr("Replace a word"), lambda: self._mode(), "choice")
        for item in (self.number, self.swap):
            item.setCheckable(True)
            self.modes.addButton(item)
        self.number.setChecked(True)
        self.name, self.find, self.replace = QLineEdit(), QLineEdit(), QLineEdit()
        self.name.setPlaceholderText(tr("New name, for example: Site visit"))
        self.find.setPlaceholderText(tr("Find"))
        self.replace.setPlaceholderText(tr("Replace with"))
        self.start = QSpinBox()
        self.start.setRange(0, 999999)
        self.start.setValue(1)
        self.date = QCheckBox(tr("Add the date"))
        self.date.setToolTip(tr("Photos use the day they were taken."))
        self.order = QComboBox()
        for text, value in (("Current order", ""), ("By name", "name"), ("By date", "date")):
            self.order.addItem(tr(text), value)
        self.first, self.second = QWidget(), QWidget()
        for holder, items in ((self.first, (self.name, label(tr("Start at"), "muted"), self.start, self.date)),
                              (self.second, (self.find, label("←" if window.isRightToLeft() else "→", "muted"), self.replace))):
            line = row(*items, spacing=12)
            line.setContentsMargins(0, 0, 0, 0)
            grow(line, 0)
            holder.setLayout(line)
        self.second.layout().setStretch(2, 1)
        choose = row(self.number, self.swap, None, label(tr("Order"), "muted"), self.order, spacing=10)
        layout.addWidget(card(choose, self.first, self.second, spacing=12))
        self.table = QTableWidget(0, 2)
        self.table.setObjectName("plan")
        self.table.setHorizontalHeaderLabels([tr("Now"), tr("After")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        self.table.horizontalHeader().setFixedHeight(38)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        layout.addWidget(self.table, 1)
        self.note = label("", "muted", True)
        self.go = button(tr("Rename"), self.finish, "primary")
        line = row(button(tr("Back"), window.back_to_actions, "quiet"), self.note, self.go, spacing=14)
        grow(line, 1)
        layout.addLayout(line)
        self.timer = QTimer(self, singleShot=True, interval=120)
        self.timer.timeout.connect(self.refresh)
        for signal in (self.name.textChanged, self.find.textChanged, self.replace.textChanged, self.start.valueChanged):
            signal.connect(lambda _: self.timer.start())
        self.date.toggled.connect(lambda _: self._need_dates())
        self.order.activated.connect(lambda _: self._need_dates())
        self.name.returnPressed.connect(self.finish)
        self.replace.returnPressed.connect(self.finish)
        self.worker = Dates()
        self.worker.ready.connect(self._got_dates)
        self._mode()
        self.name.setFocus()

    def _mode(self):
        self.first.setVisible(self.number.isChecked())
        self.second.setVisible(self.swap.isChecked())
        self.refresh()

    def _need_dates(self):
        """Reading photo dates can take a moment for hundreds of files."""
        missing = [p for p in self.paths if p not in self.dates]
        if (self.date.isChecked() or self.order.currentData() == "date") and missing:
            worker = self.worker
            self.note.setText(tr("Reading dates…"))
            self.go.setEnabled(False)

            def work():
                found = {}
                for path in missing:
                    try:
                        found[path] = taken_date(path)
                    except OSError:
                        found[path] = ""
                try:
                    worker.ready.emit(found)
                except RuntimeError:
                    pass
            threading.Thread(target=work, daemon=True).start()
        else:
            self.refresh()

    def _got_dates(self, found):
        self.dates.update(found)
        self.refresh()

    def ordered(self):
        by = self.order.currentData()
        if by == "name":
            return sorted(self.paths, key=engine.natural_key)
        if by == "date":
            return sorted(self.paths, key=lambda p: (self.dates.get(p, ""), engine.natural_key(p)))
        return list(self.paths)

    def refresh(self):
        self.timer.stop()
        if self.number.isChecked():
            self.plan = make_plan(self.ordered(), "number", self.name.text(), self.start.value(), self.date.isChecked(), dates=self.dates)
        else:
            self.plan = make_plan(self.ordered(), "replace", find=self.find.text(), replace=self.replace.text())
        shown = self.plan[:1000]
        self.table.setRowCount(len(shown))
        bad = QColor(self.window_.tokens["red"])
        for index, (old, new, problem) in enumerate(shown):
            for column, text in enumerate((old.name, new.name)):
                item = QTableWidgetItem(f"\u2066{text}\u2069")  # keeps "01.jpg" readable beside Arabic
                if column and problem:
                    item.setForeground(bad)
                    item.setToolTip(tr(problem))
                elif column and old != new:
                    item.setForeground(QColor(self.window_.tokens["green"]))
                self.table.setItem(index, column, item)
        problems = [p for _, _, p in self.plan if p]
        changes = sum(old != new for old, new, _ in self.plan)
        self.note.setObjectName("bad" if problems else "muted")
        self.note.style().polish(self.note)
        self.note.setText(tr(problems[0]) if problems else tr("{n} files will be renamed").replace("{n}", str(changes)) if changes else "")
        self.go.setEnabled(bool(changes) and not problems)

    def add_paths(self, paths):
        known = set(self.paths)
        self.paths += [Path(p) for p in paths if Path(p).is_file() and Path(p) not in known]
        self._need_dates()

    def finish(self):
        self.refresh()
        if self.go.isEnabled():
            self.window_.paths = [old for old, _, _ in self.plan]
            self.window_.start(self.action, {"_rename": [(str(old), str(new)) for old, new, _ in self.plan if old != new]})
