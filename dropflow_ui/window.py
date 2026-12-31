"""Main window: choose files, choose an action, convert, get the result."""
from copy import deepcopy
from functools import partial
from pathlib import Path
import re
import threading

from PySide6.QtCore import QFile, QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QLineEdit, QMainWindow, QMessageBox, QProgressBar, QSlider, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

import engine
import undo
from action_menu import identity, search_actions, sections
from batch_jobs import ItemResult, execute, is_combined
from i18n import is_rtl, tr
from compress_preview import SUPPORTED
from output_policy import render_name
from pdf_lock import PDF_LOCK
from quality_presets import LABELS, VIDEO, values as preset_values
from recent_activity import clean_history, existing_inputs, remember
from saved_presets import clean_output, save_preset
from . import theme
from .compare import ComparePanel
from .files_strip import FilesStrip
from .organizer import OrganizerPage
from .phone_page import PhonePage
from .rename_page import RenamePage
from .scan_page import ScanPage
from .settings_page import SettingsPage
from .strings import description, files_title, title
from .watermark_panel import WatermarkPreview
from .widgets import ActionCard, DropArea, Elided, Scroll, button, card, clear, grow, label, row, two_columns


class Bridge(QObject):
    """Moves worker-thread callbacks onto the interface thread."""
    progress = Signal(str)
    item = Signal()
    finished = Signal(str)
    password = Signal(object)


WATERMARK = {"text": "", "position": "diagonal", "size": 70, "opacity": 20, "color": "auto", "skip_first": False}


def move_to_bin(path):
    done = QFile.moveToTrash(str(path))
    return bool(done[0] if isinstance(done, tuple) else done)


class Page(QWidget):
    def __init__(self):
        super().__init__()
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(14)


class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app, self.cfg = app, app.cfg
        self.theme_name, self.tokens = theme.resolve(self.cfg.get("theme", "midnight"), self.cfg.get("accent", ""))
        self.paths, self.job, self.items, self.action, self.options = [], None, [], None, {}
        self.flow, self.pictures, self.pages = None, {}, {}
        self.undo_record, self.undo_id = None, ""
        self.history = undo.Store(engine.DATA_DIR / "undo")
        self.place_timer = QTimer(self, singleShot=True, interval=700)
        self.place_timer.timeout.connect(self.remember_place)
        self.setWindowTitle("DropFlow")
        self.setAcceptDrops(True)
        self.setMinimumSize(760, 560)
        self.resize(940, 660)
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        if self.theme_name == "glass" and engine.IS_WINDOWS:
            self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(theme.stylesheet(self.theme_name, self.tokens))
        self.root = theme.Backdrop(self.theme_name, self.tokens)
        self.setCentralWidget(self.root)
        outer = QHBoxLayout(self.root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._sidebar())
        self.stack = QStackedWidget()
        holder = QVBoxLayout()
        holder.setContentsMargins(30, 26, 26, 22)
        holder.setSpacing(16)
        holder.addWidget(self._update_banner())
        holder.addWidget(self.stack)
        outer.addLayout(holder, 1)
        self.home, self.recent = self._home(), Page()
        self.phone, self.settings = PhonePage(self), SettingsPage(self)
        for page in (self.home, self.recent, self.phone, self.settings):
            self.stack.addWidget(page)
        QShortcut(QKeySequence.Open, self, self.pick_files)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self._escape)
        self.go("convert")

    # ----- window place --------------------------------------------------- #
    def remember_place(self):
        if not self.isVisible() or self.isMinimized():
            return
        area = self.normalGeometry()
        place = dict(window_x=area.x(), window_y=area.y(), window_width=area.width(), window_height=area.height(),
                     window_maximized=self.isMaximized())
        if area.isValid() and any(self.cfg.get(k) != v for k, v in place.items()):
            self.cfg.update(place)
            self.app.save()

    def restore_place(self):
        """Open where the window was, unless that screen is gone."""
        x, y, width, height = (self.cfg.get("window_" + key) for key in ("x", "y", "width", "height"))
        if None in (x, y, width, height):
            return
        title_bar = QPoint(x + width // 2, y + 10)
        screen = next((s for s in QGuiApplication.screens() if s.availableGeometry().contains(title_bar)), None)
        if screen:
            area = screen.availableGeometry()
            self.setGeometry(x, y, max(self.minimumWidth(), min(width, area.width())), max(self.minimumHeight(), min(height, area.height())))
        if self.cfg.get("window_maximized"):
            self.setWindowState(self.windowState() | Qt.WindowMaximized)

    def moveEvent(self, event):
        super().moveEvent(event)
        self.place_timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.place_timer.start()

    def dress(self):
        dark = theme.appearance._luminance(self.tokens["bg"]) < .3
        self.root.live = theme.dress_window(self, dark, self.theme_name == "glass")
        self.root.update()
        try:
            self.set_on_top(bool(self.cfg.get("stay_on_top")))
        except OSError:
            engine.log.exception("Could not keep the window on top")

    def set_on_top(self, on):
        theme.keep_on_top(self, on)

    # ----- updates -------------------------------------------------------- #
    def _update_banner(self):
        self.update_text, self.update_bar = label("", "h2"), QProgressBar()
        self.update_bar.setTextVisible(False)
        self.update_bar.setMaximumWidth(220)
        self.update_news = button(tr("What's new"), lambda: engine.open_url(self.app.update.url), "quiet")
        self.update_later = button(tr("Later"), self._later, "quiet")
        self.update_go = button("", self.app.install_update, "primary")
        line = row(self.update_text, self.update_bar, self.update_news, self.update_later, self.update_go)
        grow(line, 0)
        self.update_banner = card(line)
        self.update_banner.layout().setContentsMargins(16, 10, 12, 10)
        self.update_banner.hide()
        return self.update_banner

    def _later(self):
        self.app.update_dismissed = self.app.update.version
        self.show_update()

    def show_update(self):
        info, state = self.app.update, self.app.update_state
        self.update_banner.setVisible(bool(info) and info.version != self.app.update_dismissed)
        if not info:
            return
        self.settings.show_available(info.version)
        text = {"downloading": "Downloading the update…", "failed": "The update could not be downloaded."}.get(state, "Version {v} is available")
        self.update_text.setText(tr(text).replace("{v}", info.version))
        busy = state == "downloading"
        self.update_bar.setVisible(busy)
        for item in (self.update_news, self.update_later, self.update_go):
            item.setVisible(not busy)
        self.update_go.setText(tr("Try again" if state == "failed" else "Update now" if self.app.can_install_update() else "Download"))

    # ----- navigation ----------------------------------------------------- #
    def _sidebar(self):
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(212)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(14, 24, 14, 18)
        layout.setSpacing(4)
        name = label("DropFlow", "h2")
        name.setContentsMargins(12, 0, 12, 14)
        layout.addWidget(name)
        self.nav, group = {}, QButtonGroup(self)
        for key, text, picture in (("convert", "Convert files", "convert"), ("recent", "Recent", "recent"),
                                   ("settings", "Settings", "settings"), ("phone", "Phone", "phone")):
            item = button(tr(text), partial(self.go, key), "phone" if key == "phone" else "nav")
            item.setIcon(theme.icon(picture, self.tokens["accent"] if key == "phone" else self.tokens["fg"]))
            item.setIconSize(QSize(20, 20))
            item.setCheckable(True)
            group.addButton(item)
            self.nav[key] = item
            if key == "phone":
                mini = button(tr("Mini mode"), self.app.enter_mini, "nav")
                mini.setIcon(theme.icon("mini", self.tokens["fg"]))
                mini.setIconSize(QSize(20, 20))
                mini.setToolTip(tr("A small square that stays above other windows. Drop files on it."))
                layout.addWidget(mini)
                layout.addStretch(1)
            layout.addWidget(item)
        return side

    def go(self, key):
        self.nav[key].setChecked(True)
        if key == "convert":
            self.stack.setCurrentWidget(self.flow or self.home)
        elif key == "recent":
            self._fill_recent()
            self.stack.setCurrentWidget(self.recent)
        else:
            self.stack.setCurrentWidget(getattr(self, key))

    def _set_flow(self, page):
        old, self.flow = self.flow, page
        if page:
            self.stack.addWidget(page)
        self.go("convert")
        if old:
            if hasattr(old, "dispose"):
                old.dispose()
            self.stack.removeWidget(old)
            old.deleteLater()

    def _escape(self):
        if self.job is None and self.stack.currentWidget() is self.home:
            self.app.hide_window()

    def tell(self, text):
        QMessageBox.information(self, "DropFlow", text)

    # ----- choosing files ------------------------------------------------- #
    def _home(self):
        page = Page()
        page.area = DropArea(self.tokens, tr("Drop files here"), tr("PDFs, photos, documents, videos and ZIP files"),
                             [button(tr("Choose files"), self.pick_files, "primary"), button(tr("Choose folder"), self.pick_folder)])
        page.box.addWidget(page.area, 1)
        note = label(tr("Everything stays on this computer."), "small")
        note.setAlignment(Qt.AlignCenter)
        page.box.addWidget(note)
        return page

    def pick_files(self, then=None):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Choose files"))
        if paths:
            (then or self.open_paths)(paths)

    def pick_folder(self, then=None):
        path = QFileDialog.getExistingDirectory(self, tr("Choose folder"))
        if path:
            (then or self.open_paths)([path])

    def open_paths(self, paths):
        paths = [Path(p) for p in paths if Path(p).exists()]
        if not paths:
            return
        if self.job is not None:
            self.go("convert")
            self.tell(tr("Finish or cancel the current job first."))
            return
        if hasattr(self.flow, "add_paths"):
            self.go("convert")
            self.flow.add_paths(paths)
            return
        merged = list(self.paths) if getattr(self.flow, "choosing", False) else []
        known = {str(p).casefold() if engine.IS_WINDOWS else str(p) for p in merged}
        for path in paths:
            key = str(path).casefold() if engine.IS_WINDOWS else str(path)
            if key not in known:
                known.add(key)
                merged.append(path)
        self.paths = merged
        self.show_actions()

    def _drop_paths(self, event):
        return [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]

    def _hot(self, on):
        area = self.phone.area if self.stack.currentWidget() is self.phone else self.home.area
        if area:
            area.set_hot(on)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and self._drop_paths(event):
            event.setDropAction(Qt.CopyAction)
            event.accept()
            self._hot(True)

    def dragMoveEvent(self, event):
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self._hot(False)

    def dropEvent(self, event):
        self._hot(False)
        paths = self._drop_paths(event)
        event.setDropAction(Qt.CopyAction)
        event.accept()
        target = self.phone.open if self.stack.currentWidget() is self.phone else self.open_paths
        QTimer.singleShot(0, lambda: target(paths))  # let Explorer finish the drag first

    def start_over(self):
        self.paths = []
        self.pictures, self.pages = {}, {}
        self._set_flow(None)

    # ----- actions -------------------------------------------------------- #
    def back_to_actions(self):
        self.show_actions()

    def show_actions(self):
        _, actions = engine.build_actions(self.paths)
        page = Page()
        page.choosing = True
        page.box.addWidget(label(tr("What do you want to do?"), "h1"))
        hint = label(tr("Drag to change the order.") if len(self.paths) > 1 else "", "muted")
        line = row(hint, button(tr("Add more"), self.pick_files, "quiet"), button(tr("Start over"), self.start_over, "quiet"))
        grow(line, 0)
        page.box.addWidget(label(files_title(self.paths, tr), "h2"))
        page.box.addLayout(line)
        page.strip = FilesStrip(self.tokens, self.paths, self.pictures, self.pages)
        page.strip.changed.connect(self._files_changed)
        page.dispose = page.strip.dispose
        page.box.addWidget(page.strip)
        search = QLineEdit()
        search.setPlaceholderText(tr("Search, for example: shrink, merge, image"))
        search.setClearButtonEnabled(True)
        page.box.addWidget(search)
        scroll = Scroll()
        page.box.addWidget(scroll, 1)

        def shown():
            text = search.text().strip()
            return search_actions(actions, text, lambda s: " ".join([tr(s)] + [
                f"{title(a)} {description(a)} {tr(title(a))} {tr(description(a))}" for a in actions if a.label == s]))

        def fill():
            clear(scroll.body)
            found = shown()
            favorites, counts = self.cfg.get("favorite_actions", []), self.cfg.get("action_usage", {})
            groups = [("", found)] if len(actions) <= 6 or search.text().strip() else sections(found, favorites, counts)
            for heading, group in groups:
                if not group:
                    continue
                if heading:
                    scroll.body.addWidget(label(tr(heading), "h2"))
                cards = []
                for action in group:
                    item = ActionCard(tr(title(action)), tr(description(action)), self.tokens, identity(action) in favorites, tr("Favorite"))
                    item.clicked.connect(lambda _=False, a=action: self.choose(a))
                    item.starred.connect(lambda a=action: (self._star(a), QTimer.singleShot(0, fill)))
                    cards.append(item)
                scroll.body.addLayout(two_columns(cards))
            if not found:
                scroll.body.addWidget(label(tr("Nothing matches that search."), "muted"))
            scroll.body.addStretch(1)

        search.textChanged.connect(fill)
        search.returnPressed.connect(lambda: search.text().strip() and shown() and self.choose(shown()[0]))
        QShortcut(QKeySequence.Find, page, search.setFocus)
        fill()
        page.search = search
        self._set_flow(page)
        search.setFocus()

    def _files_changed(self, paths, removed):
        self.paths = [Path(p) for p in paths]
        if removed:  # other files allow other actions
            QTimer.singleShot(0, self.show_actions if self.paths else self.start_over)

    def name_of(self, action):
        return title(action)

    def quick_actions(self, limit=5):
        """The likeliest actions for these files, and whether each can run without a question."""
        _, actions = engine.build_actions(self.paths)
        ordered = [a for _, group in sections(actions, self.cfg.get("favorite_actions", []), self.cfg.get("action_usage", {})) for a in group]
        return [(a, self._is_quick(a)) for a in ordered[:limit]]

    @staticmethod
    def _is_quick(action):
        if action.func.__name__ in {"act_organize_pdf", "act_rename", "act_scan_to_pdf", "act_watermark"}:
            return False
        if action.ask_text or action.media_options or action.office_options:
            return False
        return not action.ask or bool(preset_values(action.ask[0], *action.ask[2:5]))

    def _star(self, action):
        favorites, key = self.cfg.setdefault("favorite_actions", []), identity(action)
        favorites.remove(key) if key in favorites else favorites.append(key)
        self.app.save()

    def choose(self, action):
        if action.func.__name__ == "act_organize_pdf":
            try:
                self._set_flow(OrganizerPage(self, action, self.paths))
            except Exception as exc:
                self.tell(str(exc))
            return
        if action.func.__name__ == "act_rename":
            self._set_flow(RenamePage(self, action, self.paths))
            return
        if action.func.__name__ == "act_scan_to_pdf":
            self._set_flow(ScanPage(self, action, self.paths))
            return
        self.show_options(action, {})

    def open_scan(self, photos, folder):
        """Sheets photographed with the phone."""
        self.go("convert")
        if self.job is not None:
            self.tell(tr("Finish or cancel the current job first."))
            return False
        if isinstance(self.flow, ScanPage) and self.flow.folder:
            self.flow.add_paths(photos)
            return True
        self.paths = list(photos)
        self._set_flow(ScanPage(self, engine.Action("Scan paper from photos\u2026", engine.act_scan_to_pdf), photos, folder))
        return True

    # ----- options -------------------------------------------------------- #
    def show_options(self, action, fixed):
        key_id = identity(action)
        page = Page()
        page.box.addWidget(label(tr(title(action)), "h1"))
        page.box.addWidget(Elided(", ".join(p.name for p in self.paths), "muted"))
        scroll = Scroll()
        page.box.addWidget(scroll, 1)
        more = QWidget()
        extra = QVBoxLayout(more)
        extra.setContentsMargins(0, 0, 0, 0)
        extra.setSpacing(10)
        getters, setters, main, watched = {}, {}, [], []

        def quality(presets, apply):
            line, group = QHBoxLayout(), QButtonGroup(page)
            line.setSpacing(10)
            for index, text in enumerate(LABELS):
                item = button(tr(text), partial(apply, index), "choice")
                item.setCheckable(True)
                item.setChecked(index == 1)
                group.addButton(item, index)
                line.addWidget(item, 1)
            main.append(line)

            def custom():
                group.setExclusive(False)
                for item in group.buttons():
                    item.setChecked(False)
                group.setExclusive(True)
            return custom

        def slider(lo, hi, value, step, unit):
            control, number = QSlider(Qt.Horizontal), label("")
            control.setRange(0, (hi - lo) // step)
            read = lambda: lo + control.value() * step
            write = lambda v: control.setValue(round((int(v) - lo) / step))
            control.valueChanged.connect(lambda _: number.setText(f"{read()}{unit}"))
            write(value)
            number.setText(f"{read()}{unit}")
            number.setMinimumWidth(76)
            line = row(control, number, spacing=14)
            grow(line, 0)
            return control, line, read, write

        def combo(pairs, selected):
            box = QComboBox()
            for text, value in pairs:
                box.addItem(text, value)
            box.setCurrentIndex(max(0, box.findData(selected)))
            return box

        def bind(name, read, write):
            getters[name], setters[name] = read, write

        if action.ask:
            name, caption, lo, hi, default, unit, step = action.ask
            choices = preset_values(name, lo, hi, default)
            if hi - lo <= 60 and step == 1 and not choices:
                spin = QSpinBox()
                spin.setRange(lo, hi)
                spin.setValue(default)
                main.append(row(label(tr(caption)), spin))
                bind(name, spin.value, lambda v: spin.setValue(int(v)))
            else:
                control, line, read, write = slider(lo, hi, default, step, unit)
                bind(name, read, write)
                watched.append(control.valueChanged)
                if choices:
                    custom = quality(choices, lambda i: write(choices[i]))
                    control.sliderMoved.connect(lambda _: custom())
                    extra.addWidget(label(tr(caption), "muted"))
                    extra.addLayout(line)
                else:
                    main += [label(tr(caption), "muted"), line]
        elif action.ask_text:
            name, caption, default, hint = action.ask_text
            entry = QLineEdit(str(default))
            entry.setLayoutDirection(Qt.LeftToRight)
            main += [label(tr(caption)), entry, label(tr(hint), "small", True)]
            bind(name, entry.text, lambda v: entry.setText(str(v)))
        elif action.video_options:
            crf, line, read, write = slider(18, 32, 23, 1, "")
            size = combo([(tr("Keep original"), "Keep original")] + [(s, s) for s in ("2160p", "1440p", "1080p", "720p", "480p")], "Keep original")
            target, gpu = QLineEdit(), QCheckBox(tr("Use NVIDIA graphics card"))
            target.setMaximumWidth(140)
            gpu.setEnabled(False)
            self._probe_gpu(gpu)

            def apply(index):
                write(VIDEO[index][0])
                size.setCurrentIndex(size.findData(VIDEO[index][1]))
                target.clear()
            custom = quality(VIDEO, apply)
            size.activated.connect(lambda _: custom())
            target.textEdited.connect(lambda _: custom())
            crf.sliderMoved.connect(lambda _: custom())
            for item in (label(tr("Lower number = better quality"), "muted"), line, row(label(tr("Video size")), size),
                         row(label(tr("Target size (MB, optional)")), target), gpu):
                extra.addWidget(item) if isinstance(item, QWidget) else extra.addLayout(item)
            bind("quality", read, write)
            bind("resolution", size.currentData, lambda v: size.setCurrentIndex(size.findData(v)))
            bind("target_mb", lambda: target.text().strip(), lambda v: target.setText(str(v)))
            bind("gpu", gpu.isChecked, lambda v: gpu.setChecked(bool(v)))
        elif action.media_options or action.office_options:
            name = "format" if action.media_options else "target"
            formats, names, default = self._formats(action)
            box = combo([(tr(names.get(f, f.upper())), f) for f in formats], default)
            line = row(label(tr("Convert to")), box, spacing=14)
            grow(line, 1)
            main.append(line)
            bind(name, box.currentData, lambda v: box.setCurrentIndex(max(0, box.findData(v))))
        elif action.func.__name__ == "act_watermark":
            last = {**WATERMARK, **self.cfg.get("watermark", {})}
            words = QLineEdit(last["text"])
            words.setMaxLength(200)
            words.setPlaceholderText(tr("Type your watermark, for example: Draft"))
            place = combo([(tr("Across the page"), "diagonal"), (tr("Center"), "center"), (tr("Repeated"), "tile"), (tr("Corner"), "corner")], last["position"])
            shade = combo([(tr("Automatic color"), "auto"), (tr("Gray"), "gray"), (tr("Red"), "red"), (tr("Blue"), "blue"), (tr("Black"), "black")], last["color"])
            big, big_line, read_size, write_size = slider(10, 100, last["size"], 5, "%")
            strong, strong_line, read_strong, write_strong = slider(5, 100, last["opacity"], 5, "%")
            cover = QCheckBox(tr("Leave the first page clean"))
            cover.setChecked(last["skip_first"])
            cover.setVisible(any(p.suffix.lower() == ".pdf" for p in self.paths))
            bind("text", words.text, lambda v: words.setText(str(v)))
            bind("position", place.currentData, lambda v: place.setCurrentIndex(max(0, place.findData(v))))
            bind("size", read_size, write_size)
            bind("opacity", read_strong, write_strong)
            bind("color", shade.currentData, lambda v: shade.setCurrentIndex(max(0, shade.findData(v))))
            bind("skip_first", cover.isChecked, lambda v: cover.setChecked(bool(v)))
            sample = page.preview = WatermarkPreview(self.tokens, self.paths, lambda: {name: read() for name, read in getters.items()})
            for signal in (words.textChanged, place.currentIndexChanged, shade.currentIndexChanged, big.valueChanged, strong.valueChanged):
                signal.connect(lambda _: sample.update())
            controls = QVBoxLayout()
            controls.setSpacing(9)
            for item in (words, row(place, shade), label(tr("Size"), "muted"), big_line, label(tr("Strength"), "muted"), strong_line, cover,
                         label(tr("Every page is measured by itself, whatever its size or direction."), "small", True)):
                controls.addWidget(item) if isinstance(item, QWidget) else controls.addLayout(item)
            controls.addStretch(1)
            both = QHBoxLayout()
            both.setSpacing(20)
            both.addLayout(controls, 1)
            both.addWidget(sample, 1)
            main.append(both)
            page.focus = words

        # Destination
        defaults = self.cfg.get("output_defaults", {}).get(key_id, {})
        folder = {"path": defaults.get("folder", "")}
        where, reset = Elided(), button(tr("Use original folder"), lambda: set_folder(""), "quiet")

        def set_folder(path):
            folder["path"] = path
            where.set_full(path or tr("Same folder as the original"))
            reset.setVisible(bool(path))

        def browse():
            path = QFileDialog.getExistingDirectory(self, tr("Save in"), folder["path"] or str(self.paths[0].parent))
            if path:
                set_folder(str(Path(path)))
        dest = row(label(tr("Save in"), "muted"), where, reset, button(tr("Change"), browse), spacing=12)
        grow(dest, 1)
        pattern = QLineEdit(defaults.get("pattern", ""))
        pattern.setPlaceholderText(tr("Automatic"))
        for item in (label(tr("File name"), "muted"), pattern, label(tr("You can use {name}, {action}, {index} and {date}."), "small", True)):
            extra.addWidget(item)
        set_folder(folder["path"])
        error = label("", "bad", True)
        error.hide()

        def fail(text):
            error.setText(str(text))
            error.show()

        def collect():
            options = {**deepcopy(fixed), **{name: read() for name, read in getters.items()}}
            if "target_mb" in options:
                engine._parse_target_mb(options["target_mb"])
            if action.func.__name__ == "act_watermark":
                import watermark
                watermark.text_path(options["text"])
                self.cfg["watermark"] = {name: options[name] for name in WATERMARK}
            output = clean_output({"folder": folder["path"], "pattern": pattern.text()})
            if output["pattern"]:
                for index, source in enumerate(self.paths, 1):
                    render_name(output["pattern"], source, key_id, index)
            return options, output

        # Saved presets
        records = [r for r in self.cfg.get("saved_presets", []) if r["action_id"] == key_id]
        if records:
            saved = combo([(tr("None"), "")] + [(r["name"], r["id"]) for r in records], "")

            def load(_):
                record = next((r for r in records if r["id"] == saved.currentData()), None)
                if record:
                    for name, value in record["options"].items():
                        if name in setters:
                            setters[name](value)
                    set_folder(record["output"]["folder"])
                    pattern.setText(record["output"]["pattern"])

            def forget():
                chosen = saved.currentData()
                if chosen:
                    self.cfg["saved_presets"] = [r for r in self.cfg["saved_presets"] if r["id"] != chosen]
                    records[:] = [r for r in records if r["id"] != chosen]
                    self.app.save()
                    saved.removeItem(saved.currentIndex())
                    saved.setCurrentIndex(0)
            saved.activated.connect(load)
            line = row(label(tr("Preset"), "muted"), saved, button(tr("Delete"), forget, "quiet"), spacing=12)
            grow(line, 1)
            main.insert(0, line)
        preset_name = QLineEdit()
        preset_name.setPlaceholderText(tr("Name this preset"))
        store = button(tr("Save preset"), lambda: None)

        def save():
            try:
                options, output = collect()
                self.cfg["saved_presets"] = save_preset(self.cfg.get("saved_presets", []), key_id, preset_name.text(), options, output)
                self.app.save()
                store.setText(tr("Preset saved"))
                error.hide()
            except Exception as exc:
                fail(exc)
        store.clicked.connect(save)
        line = row(preset_name, store)
        grow(line, 0)
        extra.addLayout(line)

        def run():
            try:
                options, output = collect()
            except Exception as exc:
                fail(exc)
                return
            self.cfg.setdefault("output_defaults", {})[key_id] = output
            usage = self.cfg.setdefault("action_usage", {})
            usage[key_id] = usage.get(key_id, 0) + 1
            self.app.save()
            self.start(action, {**options, "_output": output})

        if main:
            scroll.body.addWidget(card(*main, spacing=12))
        if action.func.__name__ in SUPPORTED:
            wanted = {".pdf"} if action.func.__name__ == "act_compress_pdfs" else engine.IMG_EXTS
            page.compare = ComparePanel(self.tokens, action, [p for p in self.paths if p.suffix.lower() in wanted], getters["quality"])
            page.dispose = page.compare.dispose
            for signal in watched:
                signal.connect(lambda _: page.compare.schedule())
            scroll.body.addWidget(page.compare)
        scroll.body.addWidget(card(dest, label(tr("Your originals are never changed."), "small")))
        toggle = button(tr("More options"), lambda: None, "quiet")
        toggle.setIcon(theme.icon("back" if is_rtl() else "forward", self.tokens["fg"], 16))
        panel = card(more)
        panel.hide()
        toggle.clicked.connect(lambda: panel.setVisible(panel.isHidden()))
        scroll.body.addLayout(row(toggle))
        scroll.body.addWidget(panel)
        scroll.body.addStretch(1)
        page.box.addWidget(error)
        page.run = run
        page.toggle, page.getters = toggle, getters
        go = button(tr("Start"), run, "primary")
        go.setDefault(True)
        page.box.addLayout(row(button(tr("Back"), self.back_to_actions, "quiet"), None, go))
        self._set_flow(page)
        getattr(page, "focus", go).setFocus()

    def _formats(self, action):
        if action.media_options:
            videos = engine._video_files(self.paths)
            mp4 = bool(videos) and all(p.suffix.lower() == ".mp4" for p in videos)
            formats = (["mkv", "avi", "mov", "webm", "gif"] if mp4 else ["mp4"]) + ["mp3", "aac", "wav", "m4a", "flac"]
            return formats, getattr(engine.media, "FORMAT_LABELS", {}), formats[0]
        docs = [p for p in self.paths if p.suffix.lower() in engine.OFFICE_INPUT_EXTS]
        order = ["pdf", "png", "jpg", "txt", "docx", "csv", "html", "json", "pptx", "xlsx"]
        if engine.office and docs:
            common = set.intersection(*[set(engine.office.OfficeConverter.targets_for(p)) for p in docs])
            formats = [f for f in order if f in common]
        else:
            formats = ["pdf", "txt"]
        default = "pdf" if "pdf" in formats else "xlsx" if "xlsx" in formats and all(p.suffix.lower() in (".csv", ".json") for p in docs) else (formats or [""])[0]
        return formats, getattr(engine.office, "TARGET_LABELS", {}), default

    def _probe_gpu(self, box):
        """FFmpeg takes a moment to answer, so ask it away from the interface."""
        bridge = Bridge(box)
        bridge.progress.connect(lambda ok: box.setEnabled(bool(ok)))

        def work():
            try:
                ok = engine._ffmpeg_has_encoder("h264_nvenc")
                bridge.progress.emit("yes" if ok else "")
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    # ----- running -------------------------------------------------------- #
    def start(self, action, options, retry=False):
        if self.job is not None:
            return
        if not retry:
            self.items = [ItemResult(Path(p), index=n) for n, p in enumerate(self.paths, 1)]
        self.action, self.options = action, options
        self.pictures, self.pages = {}, {}  # files may change now
        previous = self.undo_record if retry else None
        self.undo_record, self.undo_id = None, ""
        self.app.job_progress(0.0)
        items = self.items if not retry or is_combined(action) else [i for i in self.items if i.status == "Failed"]
        bridge = self.bridge = Bridge()
        job = self.job = engine.JobContext(bridge.progress.emit, self.cfg, bridge.password.emit)
        self._show_running()
        bridge.progress.connect(self._progress)
        bridge.item.connect(self._item_changed)
        bridge.password.connect(self._ask_password)
        bridge.finished.connect(self._finished)

        def work():
            message = ""
            try:
                with PDF_LOCK:
                    execute(action, items, options, job, lambda item: bridge.item.emit(), engine.Cancelled)
            except Exception as exc:
                engine.log.exception("Job failed")
                message = str(exc) or type(exc).__name__
            try:
                if action.func.__name__ == "act_rename":
                    if any(i.status == "Done" for i in items):
                        self.undo_record = undo.record_rename(options["_rename"])
                else:
                    self.undo_record = undo.record_outputs([i.source for i in self.items], [p for i in items for p in i.outputs])
                    if previous and previous["kind"] == "outputs":  # a retry adds to the first run
                        files = {**previous["files"], **(self.undo_record or {}).get("files", {})}
                        self.undo_record = {"kind": "outputs", "files": files}
            except OSError:
                engine.log.exception("Undo is not available for this job")
            bridge.finished.emit(message)
        self.worker = threading.Thread(target=work, name="DropFlowJob", daemon=True)
        self.worker.start()

    def _show_running(self):
        page = Page()
        page.box.addStretch(1)
        page.box.addWidget(label(tr("Working on it…"), "h1"))
        page.box.addWidget(label(tr(title(self.action)), "muted"))
        page.bar = QProgressBar()
        page.bar.setTextVisible(False)
        page.bar.setRange(0, 0)
        page.box.addWidget(page.bar)
        page.count, page.message = label("", "h2"), Elided(tr("Starting…"), "muted")
        page.box.addWidget(page.count)
        page.box.addWidget(page.message)
        page.cancel = button(tr("Cancel"), self.cancel)
        page.box.addLayout(row(page.cancel))
        page.box.addStretch(2)
        self._set_flow(page)
        self._item_changed()

    def cancel(self):
        if self.job:
            self.job.cancel()
            self.flow.cancel.setEnabled(False)
            self.flow.cancel.setText(tr("Cancelling…"))

    def _done(self):
        return sum(i.status in ("Done", "Unchanged") for i in self.items)

    def _bar(self, part=0.0):
        single = len(self.items) == 1 or is_combined(self.action)
        finished = sum(i.status in ("Done", "Unchanged", "Failed", "Cancelled") for i in self.items)
        total = 1 if single else len(self.items)
        if part or (finished and not single):
            value = min(1, ((0 if single else finished) + part) / total)
            self.flow.bar.setRange(0, 1000)
            self.flow.bar.setValue(int(1000 * value))
            self.app.job_progress(value)

    def _progress(self, text):
        if self.job is None:
            return
        self.flow.message.set_full(text)
        percent, steps = re.search(r"(\d+)%", text), re.search(r"(\d+)\s*/\s*(\d+)", text)
        if percent:
            self._bar(min(100, int(percent[1])) / 100)
        elif steps and int(steps[2]):
            self._bar(min(1, int(steps[1]) / int(steps[2])))

    def _item_changed(self):
        if self.job is None:
            return
        if len(self.items) > 1 and not is_combined(self.action):
            self.flow.count.setText(tr("{n} of {total} done").replace("{n}", str(self._done())).replace("{total}", str(len(self.items))))
            self._bar()

    def _ask_password(self, request):
        dialog = QDialog(self)
        dialog.setWindowTitle("DropFlow")
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)
        entry = QLineEdit()
        entry.setEchoMode(QLineEdit.Password)
        entry.setPlaceholderText(tr("Password"))
        show = QCheckBox(tr("Show password"))
        show.toggled.connect(lambda on: entry.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        name = Elided(Path(request.archive).name, "muted")
        name.setMinimumWidth(360)
        for item in (label(tr("This archive needs a password"), "h2"), name, entry, show):
            layout.addWidget(item)
        if request.error:
            layout.addWidget(label(tr(request.error), "bad", True))
        unlock = button(tr("Unlock"), dialog.accept, "primary")
        unlock.setDefault(True)
        layout.addLayout(row(button(tr("Cancel"), dialog.reject, "quiet"), None, unlock))
        self.app.show_window()
        if dialog.exec() and entry.text():
            request.password = entry.text()
        else:
            request.cancelled = True
        entry.clear()
        request.event.set()

    def _finished(self, message):
        self.job = None
        if message:
            for item in self.items:
                if item.status in ("Queued", "Running"):
                    item.status, item.error = "Failed", message
        if self.cfg.get("remember_recent", True):
            self.cfg["recent_activity"] = remember(self.cfg.get("recent_activity", []), title(self.action), self.items)
            if self.undo_record:
                self.undo_id = self.cfg["recent_activity"][0]["id"]
                try:
                    self.history.save(self.undo_id, self.undo_record)
                except OSError:
                    engine.log.exception("Could not save undo data")
            self.history.keep_only(r["id"] for r in self.cfg["recent_activity"])
        self.app.save()
        self._show_results()
        self.app.job_finished(any(i.status == "Failed" for i in self.items))

    # ----- results -------------------------------------------------------- #
    def outputs(self):
        return [Path(p) for p in dict.fromkeys(str(p) for i in self.items for p in i.outputs) if Path(p).exists()]

    def undo_last(self):
        if self.job is None and self.undo_record and self._undo(self.undo_record, self.undo_id):
            self.undo_record = None
            sources = [i.source for i in self.items if i.source.exists()]
            self.start_over()
            if sources:
                self.open_paths(sources)

    def _undo(self, record, key):
        """Put things back. Returns True when nothing is left to undo."""
        changed = undo.edited_since(record)
        if changed:
            text = tr("These files were changed after DropFlow made them. Move them to the Recycle Bin anyway?")
            if QMessageBox.question(self, "DropFlow", text + "\n\n" + "\n".join(changed[:10])) != QMessageBox.Yes:
                return False
        try:
            count, failed = undo.run(record, move_to_bin)
        except OSError as exc:
            self.tell(tr("Nothing was undone.") + "\n\n" + str(exc))
            return False
        if failed:
            self.tell(tr("These files could not be moved to the Recycle Bin. They may be open in another program.") + "\n\n" + "\n".join(failed[:10]))
            return False
        self.history.drop(key)
        for item in self.cfg.get("recent_activity", []):
            if key and item["id"] == key:
                item["status"], item["outputs"] = "undone", []
        self.app.save()
        return True

    def continue_with_result(self):
        """Use the new files as the next input, without dropping them again."""
        paths = []
        for path in self.outputs():
            inside = sorted((p for p in path.iterdir() if p.is_file()), key=engine.natural_key) if path.is_dir() else []
            paths += inside or [path]
        self.start_over()
        self.open_paths(paths)

    def _show_results(self):
        page = Page()
        failed = [i for i in self.items if i.status == "Failed"]
        stopped = any(i.status == "Cancelled" for i in self.items)
        heading = "Some files need attention" if failed else "Stopped" if stopped else "All done"
        page.box.addWidget(label(tr(heading), "h1"))
        outputs = self.outputs()
        summary = [tr("{n} of {total} done").replace("{n}", str(self._done())).replace("{total}", str(len(self.items)))]
        sizes = [p.stat().st_size for p in outputs if p.is_file()]
        before = [i.source.stat().st_size for i in self.items if i.source.is_file()]
        if "ompress" in self.action.label and sizes and len(sizes) == len(outputs) and before:
            summary.append(tr("{before} → {after}").replace("{before}", engine.fmt_size(sum(before))).replace("{after}", engine.fmt_size(sum(sizes))))
        page.box.addWidget(label("   ·   ".join(summary), "muted"))
        scroll = Scroll()
        page.box.addWidget(scroll, 1)
        shown = set()
        for item in self.items:
            if item.status in ("Done",) and item.outputs:
                for path in map(Path, item.outputs):
                    if str(path) in shown:
                        continue
                    shown.add(str(path))
                    line = row(Elided(path.name), label(engine.fmt_size(path.stat().st_size) if path.is_file() else "", "small"),
                               button(tr("Open"), partial(engine.open_path, path), "quiet"), spacing=12)
                    grow(line, 0)
                    scroll.body.addWidget(card(line))
            else:
                line = row(Elided(item.source.name), label(tr(item.status), "bad" if item.status == "Failed" else "muted"), spacing=12)
                grow(line, 0)
                parts = [line]
                if item.error:
                    detail = label(item.error, "small", True)
                    detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
                    parts.append(detail)
                scroll.body.addWidget(card(*parts))
        previews = [i.preview for i in self.items if i.preview]
        if previews:
            text = label(previews[0][:1500], "muted", True)
            text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            scroll.body.addWidget(card(text))
        scroll.body.addStretch(1)
        buttons = [button(tr("New"), self.start_over, "quiet")]
        if self.undo_record:
            page.undo = button(tr("Undo"), self.undo_last, "quiet")
            page.undo.setToolTip(tr("Puts the old names back.") if self.undo_record["kind"] == "rename"
                                 else tr("Moves the new files to the Recycle Bin. Your originals stay."))
            page.undo.setIcon(theme.icon("undo", self.tokens["fg"], 18))
            QShortcut(QKeySequence.Undo, page, self.undo_last)
            buttons.append(page.undo)
        buttons.append(None)
        clips = "\n".join(i.clipboard for i in self.items if i.clipboard)
        if clips:
            copy = button(tr("Copy text"), lambda: None)
            copy.clicked.connect(lambda: (QApplication.clipboard().setText(clips), copy.setText(tr("Copied"))))
            buttons.append(copy)
        if outputs:
            buttons += [button(tr("Continue with result"), self.continue_with_result), button(tr("Send to phone"), lambda: self.send_to_phone(outputs)),
                        button(tr("Open folder"), partial(engine.reveal, outputs[0]), "" if failed else "primary")]
        if failed or (stopped and not outputs):
            again = (lambda: self.start(self.action, self.options, retry=True)) if failed else self.back_to_actions
            buttons.append(button(tr("Try again"), again, "primary"))
        page.box.addLayout(row(*buttons))
        self._set_flow(page)

    def send_to_phone(self, paths):
        self.go("phone")
        self.phone.open(paths)

    # ----- recent --------------------------------------------------------- #
    def _fill_recent(self):
        box = self.recent.box
        clear(box)
        records = clean_history(self.cfg.get("recent_activity", []))
        head = [label(tr("Recent"), "h1"), None]
        if records:
            head.append(button(tr("Clear list"), self._clear_recent, "quiet"))
        box.addLayout(row(*head))
        if not records:
            box.addStretch(1)
            for item in (label(tr("Nothing here yet"), "h2"), label(tr("Your finished jobs will show up here."), "muted")):
                item.setAlignment(Qt.AlignCenter)
                box.addWidget(item)
            box.addStretch(2)
            return
        scroll = Scroll()
        box.addWidget(scroll, 1)
        from datetime import datetime
        for record in records:
            try:
                when = datetime.fromisoformat(record["at"]).astimezone().strftime("%d/%m · %H:%M")
            except ValueError:
                when = ""
            status = record["status"].replace("failed", tr("Failed")).replace("cancelled", tr("Cancelled")).replace("undone", tr("Undone"))
            text = QVBoxLayout()
            text.setSpacing(2)
            text.addWidget(label(tr(record["action"]), "h2"))
            text.addWidget(Elided(", ".join(Path(p).name for p in record["sources"]), "muted"))
            text.addWidget(label(f"{when}   ·   {status}", "small"))
            again, folder = button(tr("Use files again"), partial(self._reuse, record), "quiet"), button(tr("Open folder"), partial(self._recent_folder, record))
            again.setEnabled(bool(record["sources"]) and record["complete_inputs"])
            folder.setEnabled(bool(record["outputs"]))
            back = [button(tr("Undo"), partial(self._undo_recent, record), "quiet")] if self.history.load(record["id"]) else []
            line = row(text, *back, again, folder, spacing=8)
            grow(line, 0)
            scroll.body.addWidget(card(line))
        scroll.body.addStretch(1)

    def _clear_recent(self):
        self.cfg["recent_activity"] = []
        self.history.keep_only([])
        self.app.save()
        self._fill_recent()

    def _undo_recent(self, record):
        if self.job is not None:
            self.tell(tr("Finish or cancel the current job first."))
            return
        saved = self.history.load(record["id"])
        if saved and self._undo(saved, record["id"]):
            if record["id"] == self.undo_id:  # its result page is out of date
                self.undo_record = None
                self.start_over()
            QTimer.singleShot(0, self._fill_recent)

    def _reuse(self, record):
        paths, missing = existing_inputs(record)
        if missing and (self.history.load(record["id"]) or {}).get("kind") == "rename":
            paths, missing = existing_inputs({**record, "sources": record["outputs"]})
        if missing or not paths:
            self.tell(tr("Those files have been moved or deleted."))
            return
        if self.job is None and not hasattr(self.flow, "add_paths"):
            self.start_over()
        self.open_paths(paths)

    def _recent_folder(self, record):
        path = next((Path(p) for p in record["outputs"] if Path(p).exists()), None)
        if path:
            engine.reveal(path)
        else:
            self.tell(tr("Those files have been moved or deleted."))

    def closeEvent(self, event):
        if self.app.close_requested():
            event.accept()
        else:
            event.ignore()
