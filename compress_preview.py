"""Tries a compression on a private copy and returns real before/after samples.

No interface code. Small files are compressed completely. Long PDFs use evenly
spaced pages, and the result is marked as an estimate.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import tempfile

from PIL import Image, ImageFilter

import engine
from pdf_lock import PDF_LOCK

SUPPORTED = {"act_compress_pdfs", "act_compress_image"}
CROP = (1500, 900)
SAMPLE_PAGES = 10
PDF_DPI = 220
MAX_BYTES = 400 * 1024 * 1024


@dataclass
class Sample:
    before: int
    after: int
    estimated: bool
    left: Image.Image
    right: Image.Image

    @property
    def unchanged(self):
        return self.after >= self.before


def busiest_box(image, size):
    """Find the crop with the most fine detail, where quality loss shows first."""
    width, height = image.size
    w, h = min(size[0], width), min(size[1], height)
    small = image.convert("L")
    small.thumbnail((600, 600))
    edges = small.filter(ImageFilter.FIND_EDGES).crop((2, 2, max(3, small.width - 2), max(3, small.height - 2)))
    columns, rows = max(1, round(width / w * 2)), max(1, round(height / h * 2))
    grid = edges.resize((columns, rows), Image.Resampling.BOX)
    best = max(range(columns * rows), key=lambda i: grid.getpixel((i % columns, i // columns)))
    x = (best % columns + .5) * width / columns - w / 2
    y = (best // columns + .5) * height / rows - h / 2
    x, y = int(max(0, min(width - w, x))), int(max(0, min(height - h, y)))
    return x, y, x + w, y + h


def _run(action, source, quality, context):
    result = action.func([source], {"quality": quality}, context)
    if result.failed:
        raise RuntimeError(result.message)
    return Path(result.outputs[0]) if result.outputs else source


def _flat(image):
    image = image.convert("RGBA")
    base = Image.new("RGBA", image.size, "white")
    base.alpha_composite(image)
    return base.convert("RGB")


def _image(action, source, quality, context, folder):
    copy = folder / ("sample" + source.suffix)
    shutil.copyfile(source, copy)
    output = _run(action, copy, quality, context)
    context.check()
    with engine.load_image(source) as original:
        box = busiest_box(original, CROP)
        left = _flat(original.crop(box))
    with engine.load_image(output) as smaller:
        right = _flat(smaller.crop(box))
    return Sample(source.stat().st_size, output.stat().st_size, False, left, right)


def _render(page, clip=None, dpi=PDF_DPI):
    pix = page.get_pixmap(dpi=dpi, clip=clip, colorspace=engine.fitz.csRGB, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _pdf(action, source, quality, context, folder):
    copy = folder / "sample.pdf"
    size = source.stat().st_size
    with engine._open_pdf(source) as document:
        total = len(document)
        if total > SAMPLE_PAGES:
            document.select([round(i * (total - 1) / (SAMPLE_PAGES - 1)) for i in range(SAMPLE_PAGES)])
            document.save(copy, garbage=3)
        else:
            shutil.copyfile(source, copy)
    context.check()
    output = _run(action, copy, quality, context)
    context.check()
    estimated = total > SAMPLE_PAGES
    after = round(size * min(1, output.stat().st_size / copy.stat().st_size)) if estimated else output.stat().st_size
    with engine.fitz.open(copy) as old, engine.fitz.open(output) as new:
        # Pictures are what this setting changes, so show the page with the most.
        def weight(page):
            return sum(i["width"] * i["height"] for i in page.get_image_info())
        number = max(range(len(old)), key=lambda n: weight(old[n]))
        page = old[number]
        scale = min(1.0, 900 / max(page.rect.width, page.rect.height, 1))
        overview = _render(page, dpi=max(12, round(72 * scale)))
        want = tuple(max(1, round(v / PDF_DPI * 72 * overview.width / page.rect.width)) for v in CROP)
        box = busiest_box(overview, want)
        factor = page.rect.width / overview.width
        clip = engine.fitz.Rect(*[v * factor for v in box])
        context.check()
        return Sample(size, after, estimated, _render(page, clip), _render(new[number], clip))


def make_sample(action, source, quality, context):
    source = Path(source)
    if source.stat().st_size > MAX_BYTES:
        raise ValueError("This file is too large to preview.")
    with tempfile.TemporaryDirectory(prefix="dropflow_preview_", ignore_cleanup_errors=True) as folder:
        if action.func.__name__ == "act_compress_pdfs":
            with PDF_LOCK:
                context.check()
                return _pdf(action, source, quality, context, Path(folder))
        return _image(action, source, quality, context, Path(folder))
