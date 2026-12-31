"""Turns photos of paper into clean, straight pages. Pillow only."""
from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageFilter, ImageOps

STYLES = ("document", "bw", "photo")
FULL = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))  # top left, clockwise


def open_photo(path, side=0):
    with Image.open(path) as image:
        if side:
            image.draft("RGB", (side, side))
        image = ImageOps.exif_transpose(image).convert("RGB")
    if side:
        image.thumbnail((side, side), Image.Resampling.LANCZOS)
    return image


def _otsu(histogram):
    total, weighted = sum(histogram), sum(i * n for i, n in enumerate(histogram))
    best, level, count, partial = -1.0, 127, 0, 0
    for i, n in enumerate(histogram):
        count, partial = count + n, partial + i * n
        if not count or count == total:
            continue
        gap = partial / count - (weighted - partial) / (total - count)
        score = count * (total - count) * gap * gap
        if score > best:
            best, level = score, i
    return level


def _area(points):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))) / 2


def _hull(points):
    points = sorted(set(points))
    def half(items):
        out = []
        for p in items:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return half(points) + half(points[::-1])


def _cross(a, b, c, d):
    """Where the side a-b, continued past b, meets the side c-d, continued past d."""
    ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    turn = ux * vy - uy * vx
    if abs(turn) < 1e-9:
        return None
    t = ((c[0] - a[0]) * vy - (c[1] - a[1]) * vx) / turn
    s = ((c[0] - a[0]) * uy - (c[1] - a[1]) * ux) / turn
    return (a[0] + t * ux, a[1] + t * uy) if t >= 1 and s >= 1 else None


def find_corners(image):
    """The paper's corners as fractions, or the full photo when unsure."""
    small = image.copy()
    small.thumbnail((220, 220), Image.Resampling.BILINEAR)
    width, height = small.size
    red, green, blue = small.split()
    # Paper is bright in every channel; wood, skin and cloth are not.
    level = ImageChops.darker(ImageChops.darker(red, green), blue).filter(ImageFilter.MedianFilter(5))
    limit, data = _otsu(level.histogram()), level.tobytes()
    bright = bytearray(1 if value > limit else 0 for value in data)
    best = []
    for start in range(len(bright)):
        if bright[start] != 1:
            continue
        bright[start], stack, blob = 2, [start], []
        while stack:
            at = stack.pop()
            blob.append(at)
            x, y = at % width, at // width
            for near, inside in ((at - 1, x > 0), (at + 1, x < width - 1), (at - width, y > 0), (at + width, y < height - 1)):
                if inside and bright[near] == 1:
                    bright[near] = 2
                    stack.append(near)
        if len(blob) > len(best):
            best = blob
    if len(best) < width * height * .12:
        return FULL
    hull = _hull([(at % width, at // width) for at in best])
    if len(hull) < 4:
        return FULL
    around = _area(hull)
    # Paper that runs off the photo, or a white table, can't be told apart safely.
    border = sum(at % width in (0, width - 1) or at // width in (0, height - 1) for at in best)
    if border > (width + height) * .06:
        return FULL
    # Merge the least important side into its neighbours until four sides remain.
    while len(hull) > 4:
        options = []
        for i in range(len(hull)):
            before, start, end, after = hull[i - 1], hull[i], hull[(i + 1) % len(hull)], hull[(i + 2) % len(hull)]
            meet = _cross(before, start, after, end)
            if meet:
                options.append((_area([start, meet, end]), i, meet))
        if not options:
            return FULL
        _, i, meet = min(options)
        hull[i] = meet
        hull.pop((i + 1) % len(hull))
    inside = _area(hull)
    if inside < width * height * .12 or around < inside * .86 or len(best) < around * .75 or inside > width * height * .97:
        return FULL
    middle = (sum(p[0] for p in hull) / 4, sum(p[1] for p in hull) / 4)
    hull.sort(key=lambda p: math.atan2(p[1] - middle[1], p[0] - middle[0]))
    first = min(range(4), key=lambda i: hull[i][0] + hull[i][1])
    hull = hull[first:] + hull[:first]
    pull = 1.2  # step just inside the edge so no table shows
    result = []
    for x, y in hull:
        away = math.hypot(middle[0] - x, middle[1] - y) or 1
        x, y = x + .5 + (middle[0] - x) / away * pull, y + .5 + (middle[1] - y) / away * pull
        result.append((min(1.0, max(0.0, x / width)), min(1.0, max(0.0, y / height))))
    return tuple(result)


def _solve(rows, values):
    n = len(values)
    grid = [list(map(float, row)) + [float(value)] for row, value in zip(rows, values)]
    for i in range(n):
        pivot = max(range(i, n), key=lambda r: abs(grid[r][i]))
        if abs(grid[pivot][i]) < 1e-12:
            raise ValueError("The corners must form a page.")
        grid[i], grid[pivot] = grid[pivot], grid[i]
        for r in range(n):
            if r != i:
                factor = grid[r][i] / grid[i][i]
                grid[r] = [a - factor * b for a, b in zip(grid[r], grid[i])]
    return [grid[i][n] / grid[i][i] for i in range(n)]


def straighten(image, corners):
    points = [(x * image.width, y * image.height) for x, y in corners]
    if tuple(map(tuple, corners)) == FULL:
        return image
    side = lambda a, b: math.dist(points[a], points[b])
    width, height = round(max(side(0, 1), side(3, 2))), round(max(side(0, 3), side(1, 2)))
    if width < 8 or height < 8:
        raise ValueError("The corners must form a page.")
    # Perspective shortens the far side; snap to A4 when it is close.
    ratio = max(width, height) / min(width, height)
    if 1.30 < ratio < 1.53:
        if height > width:
            height = round(width * 1.4142)
        else:
            width = round(height * 1.4142)
    rows, values = [], []
    for (x, y), (u, v) in zip(((0, 0), (width, 0), (width, height), (0, height)), points):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        values += [u, v]
    return image.transform((width, height), Image.Transform.PERSPECTIVE, _solve(rows, values), Image.Resampling.BICUBIC)


def clean(image, style):
    """Even out the light so paper is white and ink is dark."""
    if style == "photo":
        return image
    if style == "bw":
        image = image.convert("L")
    tiny = image.copy()
    tiny.thumbnail((160, 160), Image.Resampling.BILINEAR)
    paper = tiny.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(6)).resize(image.size, Image.Resampling.BICUBIC)
    even = ImageChops.add(image, ImageChops.invert(paper))
    low, high = (105, 215) if style == "bw" else (75, 235)
    curve = [max(0, min(255, round((v - low) * 255 / (high - low)))) for v in range(256)]
    return even.point(curve * len(even.getbands()))


def make_page(path, corners, rotation=0, style="document", side=0):
    image = straighten(open_photo(path, side), corners)
    if rotation % 360:
        image = image.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[rotation % 360])
    return clean(image, style)
