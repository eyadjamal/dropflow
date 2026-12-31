"""Themes, stylesheet, line icons and the Windows glass backdrop."""
import ctypes
import sys
from functools import lru_cache

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QLinearGradient, QPainter, QPixmap, QRadialGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

import appearance
import i18n

CHOICES = [("system", "System"), ("glass", "Glass"), ("midnight", "Midnight"), ("light", "Light"),
           ("ocean", "Ocean"), ("forest", "Forest"), ("rose", "Rose"), ("sepia", "Sepia"),
           ("high_contrast", "High contrast")]
LEGACY = {"windows_glass": "glass", "win11_glass": "glass", "slate": "midnight"}
GLASS = dict(bg="#141626", fg="#f4f6ff", accent="#a9c8ff", accent_hi="#cfe0ff", surface="#232741",
             hover="#3a4066", subtle="#b6bcd8", green="#86e3bd", red="#ffa3b1")


def resolve(setting, accent=""):
    setting = LEGACY.get(setting, setting)
    if setting == "glass":
        return "glass", dict(GLASS)
    name, tokens = appearance.resolve_theme(setting, accent or None)
    return name, tokens


def rgba(color, alpha):
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def stylesheet(name, t):
    glass = name == "glass"
    card = "rgba(255,255,255,20)" if glass else t["surface"]
    card_hover = "rgba(255,255,255,38)" if glass else t["hover"]
    line = "rgba(255,255,255,34)" if glass else (t["fg"] if name == "high_contrast" else t["hover"])
    side = "rgba(255,255,255,12)" if glass else rgba(t["surface"], 130)
    field = "rgba(10,12,28,120)" if glass else t["surface"]
    on_accent = appearance.readable_text(t["accent"])
    popup = t["surface"]
    filled = "add" if i18n.is_rtl() else "sub"  # Qt mirrors the handle but not these names
    return f"""
    * {{ color:{t['fg']}; font-size:14px; }}
    QWidget#root, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{ background:transparent; border:none; }}
    QDialog, QMessageBox, QMenu, QToolTip {{ background:{t['bg']}; }}
    QToolTip, QMenu {{ border:1px solid {line}; padding:6px; }}
    QMenu::item {{ padding:7px 22px; border-radius:6px; }} QMenu::item:selected {{ background:{t['hover']}; }}
    QLabel {{ background:transparent; }}
    QLabel#h1 {{ font-size:27px; font-weight:650; }}
    QLabel#h2 {{ font-size:16px; font-weight:650; }}
    QLabel#muted {{ color:{t['subtle']}; }}
    QLabel#small {{ color:{t['subtle']}; font-size:12px; }}
    QLabel#good {{ color:{t['green']}; font-weight:600; }}
    QLabel#bad {{ color:{t['red']}; }}
    QFrame#side {{ background:{side}; border:none; }}
    QFrame#card {{ background:{card}; border:1px solid {line}; border-radius:12px; }}
    QPushButton {{ background:{card}; border:1px solid {line}; border-radius:9px; padding:9px 16px; min-height:20px; }}
    QPushButton:hover {{ background:{card_hover}; }}
    QPushButton:focus, QToolButton:focus, QCheckBox:focus {{ border:1px solid {t['accent']}; }}
    QPushButton:disabled {{ color:{rgba(t['subtle'], 130)}; }}
    QPushButton#primary {{ background:{t['accent']}; color:{on_accent}; border:1px solid {t['accent']}; font-weight:650; padding:10px 24px; }}
    QPushButton#primary:hover {{ background:{t['accent_hi']}; }}
    QPushButton#primary:focus {{ border:2px solid {t['fg']}; }}
    QPushButton#primary:disabled {{ background:{card}; border-color:{line}; color:{t['subtle']}; }}
    QPushButton#quiet {{ background:transparent; border:1px solid transparent; }}
    QPushButton#quiet:hover {{ background:{card_hover}; }}
    QPushButton#quiet:focus {{ border:1px solid {t['accent']}; }}
    QPushButton#nav {{ background:transparent; border:1px solid transparent; text-align:left; padding:10px 12px; }}
    QPushButton#nav:hover {{ background:{card_hover}; }}
    QPushButton#nav:checked {{ background:{card_hover}; font-weight:650; }}
    QPushButton#nav:focus {{ border:1px solid {t['accent']}; }}
    QPushButton#phone {{ background:{rgba(t['accent'], 34)}; border:1px solid {rgba(t['accent'], 130)}; text-align:left; padding:12px; font-weight:650; }}
    QPushButton#phone:hover, QPushButton#phone:checked {{ background:{rgba(t['accent'], 74)}; }}
    QPushButton#phone:focus {{ border:1px solid {t['fg']}; }}
    QPushButton#choice {{ padding:12px 10px; }}
    QPushButton#choice:checked {{ background:{rgba(t['accent'], 60)}; border:1px solid {t['accent']}; }}
    QPushButton#action {{ background:{card}; border:1px solid {line}; border-radius:11px; padding:0; min-height:62px; max-height:62px; }}
    QPushButton#action:hover {{ background:{card_hover}; }}
    QPushButton#action:focus {{ border:1px solid {t['accent']}; }}
    QToolButton {{ background:transparent; border:1px solid transparent; border-radius:7px; padding:5px; }}
    QToolButton:hover {{ background:{card_hover}; }}
    QLineEdit, QComboBox, QSpinBox, QKeySequenceEdit QLineEdit {{ background:{field}; border:1px solid {line}; border-radius:9px;
        padding:8px 11px; min-height:20px; selection-background-color:{t['accent']}; selection-color:{on_accent}; }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border:1px solid {t['accent']}; }}
    QComboBox::drop-down {{ border:none; width:26px; }}
    QComboBox::down-arrow {{ image:url({_icon_file("down", t['subtle'])}); width:14px; height:14px; }}
    QSpinBox::up-button, QSpinBox::down-button {{ width:0; border:none; }}
    QComboBox QAbstractItemView {{ background:{popup}; border:1px solid {line}; selection-background-color:{t['hover']}; selection-color:{t['fg']}; outline:none; }}
    QCheckBox {{ background:transparent; border:1px solid transparent; border-radius:6px; spacing:10px; padding:5px 2px; }}
    QCheckBox::indicator {{ width:18px; height:18px; border-radius:5px; border:1px solid {t['subtle']}; background:{field}; }}
    QCheckBox::indicator:checked {{ background:{t['accent']}; border-color:{t['accent']}; image:url({_icon_file("check", on_accent)}); }}
    QSlider::groove:horizontal {{ height:4px; border-radius:2px; background:{line}; }}
    QSlider::{filled}-page:horizontal {{ background:{t['accent']}; border-radius:2px; }}
    QSlider::handle:horizontal {{ width:16px; height:16px; margin:-6px 0; border-radius:8px; background:{t['accent']}; }}
    QProgressBar {{ background:{line}; border:none; border-radius:4px; height:8px; max-height:8px; }}
    QProgressBar::chunk {{ background:{t['accent']}; border-radius:4px; }}
    QListWidget {{ background:transparent; border:none; outline:none; }}
    QListWidget::item {{ border:1px solid transparent; border-radius:10px; padding:6px; }}
    QListWidget::item:hover {{ background:{card}; }}
    QListWidget::item:selected {{ background:{rgba(t['accent'], 50)}; border:1px solid {t['accent']}; color:{t['fg']}; }}
    QListWidget#strip::item {{ padding:0; border:none; background:transparent; }}
    QTableWidget {{ background:{card}; border:1px solid {line}; border-radius:12px; outline:none; }}
    QTableWidget::item {{ padding:5px 10px; border:none; }}
    QHeaderView, QHeaderView::section {{ background:transparent; border:none; color:{t['subtle']}; }}
    QHeaderView::section {{ padding:9px 10px; }}
    QScrollBar:vertical {{ background:transparent; width:10px; margin:0; }}
    QScrollBar::handle:vertical {{ background:{rgba(t['subtle'], 110)}; border-radius:4px; min-height:36px; margin:1px; }}
    QScrollBar::handle:vertical:hover {{ background:{t['subtle']}; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; border:none; height:0; width:0; }}
    QScrollBar:horizontal {{ background:transparent; height:10px; }}
    QScrollBar::handle:horizontal {{ background:{rgba(t['subtle'], 110)}; border-radius:4px; min-width:36px; margin:1px; }}
    """


ICONS = {
    "convert": '<path d="M4 8h13M13 4l4 4-4 4M20 16H7M11 12l-4 4 4 4"/>',
    "recent": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "phone": '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    "drop": '<path d="M12 3.5v11M7.5 10l4.5 4.5L16.5 10M4 15.5v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
    "star": '<path d="M12 4l2.4 5 5.4.7-4 3.8 1 5.4-4.8-2.7-4.8 2.7 1-5.4-4-3.8 5.4-.7z"/>',
    "star_on": '<path fill="COLOR" d="M12 4l2.4 5 5.4.7-4 3.8 1 5.4-4.8-2.7-4.8 2.7 1-5.4-4-3.8 5.4-.7z"/>',
    "down": '<path d="M6 9.5l6 6 6-6"/>',
    "back": '<path d="M15 5l-7 7 7 7"/>', "forward": '<path d="M9 5l7 7-7 7"/>',
    "mini": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><rect x="12" y="12" width="6" height="5" rx="1.2" fill="COLOR"/>',
    "undo": '<path d="M8 5L4 9l4 4M4 9h9a6 6 0 0 1 0 12h-3"/>',
    "alert": '<path d="M12 5.5v8M12 18v.3"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
}


def _svg(name, color):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name].replace("COLOR", color)}</svg>')


@lru_cache(maxsize=128)
def pixmap(name, color, size=20, ratio=2):
    image = QPixmap(size * ratio, size * ratio)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(_svg(name, color).encode())).render(painter)
    painter.end()
    image.setDevicePixelRatio(ratio)
    return image


def icon(name, color, size=20):
    return QIcon(pixmap(name, color, size))


def _icon_file(name, color):
    """Qt stylesheets need image files; keep one small SVG per icon and color."""
    from engine import DATA_DIR
    path = DATA_DIR / f"{name}-{color.strip('#')}.svg"
    try:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_svg(name, color).replace('1.8', '3'), encoding="utf-8")
    except OSError:
        return ""
    return '"' + path.as_posix() + '"'


class Backdrop(QWidget):
    """Paints the window background; translucent when Windows supplies the blur."""
    def __init__(self, name, tokens):
        super().__init__()
        self.setObjectName("root")
        self.name, self.tokens, self.live = name, tokens, False

    def paintEvent(self, event):
        painter = QPainter(self)
        area = QRectF(self.rect())
        if self.name != "glass":
            painter.fillRect(area, QColor(self.tokens["bg"]))
            return
        if self.live:
            painter.setCompositionMode(QPainter.CompositionMode_Source)
            painter.fillRect(area, QColor(20, 22, 38, 150))
            return
        # No system blur here: a soft lit gradient keeps the frosted cards readable.
        base = QLinearGradient(0, 0, area.width(), area.height())
        base.setColorAt(0, QColor("#1b2145"))
        base.setColorAt(1, QColor("#14172b"))
        painter.fillRect(area, base)
        for x, y, radius, color in ((.12, .05, .55, QColor(86, 120, 255, 105)), (.95, .3, .5, QColor(178, 92, 220, 80)),
                                    (.5, 1.05, .6, QColor(40, 170, 190, 75))):
            center = QPointF(area.width() * x, area.height() * y)
            glow = QRadialGradient(center, area.width() * radius)
            glow.setColorAt(0, color)
            glow.setColorAt(1, QColor(color.red(), color.green(), color.blue(), 0))
            painter.fillRect(area, glow)


def keep_on_top(window, on):
    """Hold the window above other programs, or release it, without closing it."""
    if QGuiApplication.platformName() == "windows":
        # Qt would recreate the window here, which flickers and drops the glass effect.
        place = ctypes.WinDLL("user32", use_last_error=True).SetWindowPos
        place.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint]
        topmost, normal = -1, -2
        keep_size_place_and_focus = 0x0001 | 0x0002 | 0x0010
        if not place(int(window.winId()), topmost if on else normal, 0, 0, 0, 0, keep_size_place_and_focus):
            raise ctypes.WinError(ctypes.get_last_error())
    elif bool(window.windowFlags() & Qt.WindowStaysOnTopHint) != on:
        visible = window.isVisible()
        window.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        if visible:
            window.show()


def dress_window(window, dark, glass):
    """Dark title bar plus Windows 11 acrylic. Returns True when the blur is active."""
    if sys.platform != "win32":
        return False
    try:
        dwm, hwnd = ctypes.WinDLL("dwmapi"), ctypes.c_void_p(int(window.winId()))
        value = ctypes.c_int(int(dark))
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), 4)
        if not glass or sys.getwindowsversion().build < 22621:
            return False
        margins = (ctypes.c_int * 4)(-1, -1, -1, -1)
        kind = ctypes.c_int(3)  # DWMSBT_TRANSIENTWINDOW: acrylic
        return (dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins)) == 0
                and dwm.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(kind), 4) == 0)
    except (OSError, AttributeError):
        return False
