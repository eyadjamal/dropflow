"""Bulk rename: plan first, then rename everything or nothing."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import re
import uuid

RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def taken_date(path: Path) -> str:
    """The day a photo was taken, or the day the file last changed."""
    try:
        from PIL import Image
        with Image.open(path) as image:
            exif = image.getexif()
            value = exif.get_ifd(0x8769).get(0x9003) or exif.get(306)
        return datetime.strptime(str(value)[:10], "%Y:%m:%d").date().isoformat()
    except Exception:
        return datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()


def problem(name: str) -> str:
    if not name.strip() or name.startswith("."):
        return "The new name is empty."
    if len(name) > 200:
        return "The new name is too long."
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name != name.rstrip(" ."):
        return 'A name can\'t contain < > : " / \\ | ? *'
    if name.split(".")[0].upper() in RESERVED:
        return "Windows does not allow this name."
    return ""


def make_plan(paths, mode="number", text="", start=1, date=False, find="", replace="", dates=None):
    """Return [(old, new, problem)] in the order given."""
    paths, plan = [Path(p) for p in paths], []
    text = " ".join(text.split())
    digits = max(3 if len(paths) > 9 else 2, len(str(start + len(paths) - 1)))
    for index, path in enumerate(paths):
        if mode == "replace":
            stem = path.stem.replace(find, replace).strip() if find else path.stem
        else:
            day = (dates or {}).get(path) or taken_date(path) if date else ""
            number = f"{start + index:0{digits}d}" if len(paths) > 1 or not text else ""
            stem = " ".join(part for part in (text, day, number) if part)
        issue = problem(stem)
        plan.append([path, path if issue else path.with_name(stem + path.suffix), issue])
    # Two files must not get one name, and no other file may be in the way.
    key = lambda p: os.path.normcase(str(p)).casefold()
    old, seen = {key(p) for p in paths}, {}
    for row in plan:
        seen.setdefault(key(row[1]), []).append(row)
    for name, rows in seen.items():
        for row in rows:
            if not row[2] and len(rows) > 1:
                row[2] = "Two files would get the same name."
            elif not row[2] and name not in old and row[1].exists():
                row[2] = "A file with this name already exists."
    return [tuple(row) for row in plan]


def rename_all(pairs, check=lambda: None):
    """Rename (old, new) pairs through temporary names; put everything back on failure."""
    pairs = [(Path(a), Path(b)) for a, b in pairs if Path(a) != Path(b)]
    for old, _ in pairs:
        if not old.is_file():
            raise FileNotFoundError(f"{old.name} was moved or deleted.")
    token, steps = uuid.uuid4().hex[:8], []
    middle = [(old, old.with_name(f".dropflow-{token}-{n}{old.suffix}"), new) for n, (old, new) in enumerate(pairs)]
    try:
        for old, temporary, _ in middle:
            check()
            os.rename(old, temporary)
            steps.append((old, temporary))
        for _, temporary, new in middle:
            if new.exists():
                raise FileExistsError(f"{new.name} already exists.")
            os.rename(temporary, new)
            steps.append((temporary, new))
    except BaseException:
        for before, after in reversed(steps):
            try:
                os.rename(after, before)
            except OSError:
                pass
        raise
    return [new for _, _, new in middle]
