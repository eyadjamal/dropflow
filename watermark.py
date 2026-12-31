"""Text watermarks for PDFs and images.

Qt shapes the text (so Arabic joins correctly) and gives vector outlines. In a
PDF the outlines are stored once per page size and shared by every page.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QImage, QPainter, QPainterPath, QTransform

import engine
from pdf_lock import PDF_LOCK

fitz = engine.fitz
POSITIONS = ("diagonal", "center", "tile", "corner")
COLORS = {"auto": None, "gray": "#6b7280", "red": "#d92d20", "blue": "#1d4ed8", "black": "#000000"}
CONTRAST_SECONDS = 40  # reading page brightness must not slow down huge files


def text_path(text: str) -> QPainterPath:
    text = " ".join(str(text).split())
    if not text:
        raise ValueError(engine.tr("Type the watermark text first."))
    if len(text) > 200:
        raise ValueError(engine.tr("The watermark text is too long."))
    font = QFont()
    font.setPixelSize(100)
    font.setBold(True)
    path = QPainterPath()
    path.addText(0, 0, font, text)
    box = path.boundingRect()
    if box.isEmpty():
        raise ValueError(engine.tr("Type the watermark text first."))
    return path.translated(-box.center())


def layout(glyphs: QPainterPath, width: float, height: float, position: str, size: int) -> QPainterPath:
    """Place the text for one page or image; every page is measured by itself."""
    box, small, amount = glyphs.boundingRect(), min(width, height), max(10, min(100, int(size))) / 100

    def scaled(length, tallest):
        return min(length / box.width(), tallest / box.height())

    def place(scale, angle, x, y):
        return QTransform().translate(x, y).rotate(angle).scale(scale, scale).map(glyphs)

    if position == "center":
        return place(scaled(width * .92 * amount, small * .45 * amount + 4), 0, width / 2, height / 2)
    if position == "corner":
        scale = scaled(width * .5 * amount, small * .09 * amount + 4)
        w, h, gap = box.width() * scale, box.height() * scale, small * .035
        return place(scale, 0, width - gap - w / 2, height - gap - h / 2)
    if position == "tile":
        scale = scaled(math.hypot(width, height) * .34 * amount, small * .10 * amount + 3)
        step_x, step_y = box.width() * scale + small * .12, box.height() * scale * 3.2 + small * .03
        turn, result = QTransform().translate(width / 2, height / 2).rotate(-30), QPainterPath()
        reach = math.hypot(width, height) / 2
        rows, columns = min(40, int(reach / step_y) + 1), min(40, int(reach / step_x) + 2)
        page = QRectF(0, 0, width, height)
        for row in range(-rows, rows + 1):
            for column in range(-columns, columns + 1):
                spot = QTransform(turn).translate(column * step_x + (row % 2) * step_x / 2, row * step_y).scale(scale, scale)
                if spot.mapRect(box).intersects(page):
                    result.addPath(spot.map(glyphs))
        return result
    # Diagonal: follow this page's own diagonal, whatever its shape.
    angle = math.atan2(height, width)
    scale = scaled(math.hypot(width, height) * .86 * amount, small * .30 * amount + 4)
    # Keep the turned text inside the page.
    w, h = box.width() * scale, box.height() * scale
    spread = max((w * math.cos(angle) + h * math.sin(angle)) / (width * .97), (w * math.sin(angle) + h * math.cos(angle)) / (height * .97))
    text = place(scale / max(1, spread), -math.degrees(angle), width / 2, height / 2)
    # Letters of different heights look off-centre once turned; how much depends on the font.
    middle = text.boundingRect().center()
    return text.translated(width / 2 - middle.x(), height / 2 - middle.y())


def pdf_operators(path: QPainterPath, height: float) -> bytes:
    """Qt outlines (y down) as PDF drawing operators (y up)."""
    out, index, count = [], 0, path.elementCount()
    point = lambda e: f"{e.x:.2f} {height - e.y:.2f}"
    while index < count:
        element = path.elementAt(index)
        if element.isMoveTo():
            out.append(point(element) + " m")
        elif element.isLineTo():
            out.append(point(element) + " l")
        else:  # a curve is this element plus the next two
            out.append(" ".join(point(path.elementAt(index + k)) for k in range(3)) + " c")
            index += 2
        index += 1
    return "\n".join(out).encode() + b"\nf"


def _rgb(name, dark_background):
    color = COLORS.get(name) or ("#ffffff" if dark_background else "#3f4552")
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _dark(page) -> bool:
    side = max(page.rect.width, page.rect.height, 1)
    pix = page.get_pixmap(matrix=fitz.Matrix(24 / side, 24 / side), colorspace=fitz.csGRAY, alpha=False)
    data = pix.samples
    return bool(data) and sum(data) / len(data) < 105


def _options(opts):
    position = opts.get("position", "diagonal")
    return (text_path(opts.get("text", "")), position if position in POSITIONS else "diagonal", int(opts.get("size", 70)),
            max(3, min(100, int(opts.get("opacity", 20)))) / 100, opts.get("color", "auto"))


def stamp_pdf(source: Path, target: Path, opts: dict, ctx) -> None:
    glyphs, position, size, opacity, color = _options(opts)
    with PDF_LOCK, engine._open_pdf(source) as document, fitz.open() as stamps:
        ready, total = {}, len(document)
        first = 1 if opts.get("skip_first") and total > 1 else 0
        deadline, shown = time.monotonic() + CONTRAST_SECONDS, 0.0
        for number in range(first, total):
            if number % 10 == 0 or time.monotonic() - shown > .2:
                shown = time.monotonic()
                ctx.progress(f"{source.name}: {number + 1}/{total}")
            page = document[number]
            width, height = page.rect.width, page.rect.height  # as the reader sees it, rotation included
            dark = color == "auto" and time.monotonic() < deadline and _dark(page)
            key = (round(width), round(height), dark)
            if key not in ready:
                red, green, blue = (v / 255 for v in _rgb(color, dark))
                sheet = stamps.new_page(width=width, height=height)
                stamps.xref_set_key(sheet.xref, "Resources", f"<</ExtGState<</G<</ca {opacity:.2f}>>>>>>")
                body = b"/G gs %.3f %.3f %.3f rg\n" % (red, green, blue) + pdf_operators(layout(glyphs, width, height, position, size), height)
                xref = stamps.get_new_xref()
                stamps.update_object(xref, "<<>>")
                stamps.update_stream(xref, body)
                stamps.xref_set_key(sheet.xref, "Contents", f"{xref} 0 R")
                ready[key] = sheet.number
            turn = page.rotation
            page.show_pdf_page(page.rect * page.derotation_matrix, stamps, ready[key], rotate=turn, keep_proportion=False)
        ctx.progress(engine.tr("Saving…"))
        document.save(str(target), garbage=1, deflate=True)


def stamp_image(source: Path, target: Path, opts: dict, ctx) -> None:
    glyphs, position, size, opacity, color = _options(opts)
    with Image.open(source) as raw:
        if getattr(raw, "n_frames", 1) > 1:
            raise ValueError(engine.tr("Animated or multi-page images can't be watermarked yet."))
        kind, icc = raw.format, raw.info.get("icc_profile")
        dpi = raw.info.get("dpi")
    image = engine._rgb_or_rgba(engine.flatten_rgb(engine.load_image(source)) if kind == "JPEG" else engine.load_image(source))
    ctx.check()
    tiny = image.convert("L").resize((16, 16))
    dark = sum(tiny.tobytes()) / 256 < 105
    mask = QImage(image.width, image.height, QImage.Format_Grayscale8)
    mask.fill(0)
    painter = QPainter(mask)
    painter.setRenderHint(QPainter.Antialiasing)
    path = layout(glyphs, image.width, image.height, position, size)
    path.setFillRule(Qt.WindingFill)
    level = round(255 * opacity)
    from PySide6.QtGui import QColor
    painter.fillPath(path, QColor(level, level, level))
    painter.end()
    cover = Image.frombuffer("L", (image.width, image.height), bytes(mask.constBits()), "raw", "L", mask.bytesPerLine(), 1)
    ink = Image.new("RGB", image.size, _rgb(color, dark))
    if image.mode == "RGBA":
        from PIL import ImageChops
        alpha = image.getchannel("A")
        base = Image.composite(ink, image.convert("RGB"), cover)
        image = base
        image.putalpha(ImageChops.lighter(alpha, cover))
    else:
        image.paste(ink, mask=cover)
    extra = {key: value for key, value in (("icc_profile", icc), ("dpi", dpi)) if value}
    suffix = target.suffix.lower()
    if suffix in (".jpg", ".jpeg"):
        image.convert("RGB").save(target, quality=95, subsampling=0, **extra)
    elif suffix == ".webp":
        extra.pop("dpi", None)
        image.save(target, quality=95, **extra)
    else:
        image.save(target, "PNG", **extra)


def watermark_files(paths, opts, ctx):
    files = [Path(p) for p in paths if Path(p).suffix.lower() in {".pdf", *engine.IMG_EXTS}]
    if not files:
        raise engine.NotApplicable("No PDFs or images to watermark.")
    outputs = []
    for source in files:
        ctx.check()
        ctx.progress(source.name)
        suffix = source.suffix.lower()
        target = engine.get_unique_filename(source.with_name(
            f"{source.stem}_watermark{source.suffix if suffix in ('.pdf', '.jpg', '.jpeg', '.webp') else '.png'}"))
        try:
            (stamp_pdf if suffix == ".pdf" else stamp_image)(source, target, opts, ctx)
        except BaseException:
            engine.discard([target])
            raise
        outputs.append(target)
    return engine.Result(f"Watermark added to {len(outputs)} file(s)", outputs)
