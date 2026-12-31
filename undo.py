"""Undo for finished jobs: new files go to the Recycle Bin, renames are reversed."""
from __future__ import annotations

import json
from pathlib import Path

import rename_files


def fingerprint(path: Path):
    """Changes when a file, or anything inside a folder, is edited later."""
    path = Path(path)
    if path.is_file():
        stat = path.stat()
        return [1, stat.st_size, stat.st_mtime_ns]
    count = size = newest = 0
    for item in path.rglob("*"):
        if item.is_file():
            stat = item.stat()
            count, size, newest = count + 1, size + stat.st_size, max(newest, stat.st_mtime_ns)
    return [count, size, newest]


def record_outputs(sources, outputs):
    """Remember only what the job created. A source file is never touched."""
    sources = [Path(p).resolve() for p in sources]
    made = {}
    for output in outputs:
        path = Path(output)
        if not path.exists():
            continue
        real = path.resolve()
        if any(real == s or real in s.parents for s in sources):
            continue
        made[str(real)] = fingerprint(real)
    return {"kind": "outputs", "files": made} if made else None


def record_rename(pairs):
    pairs = [[str(a), str(b)] for a, b in pairs if str(a) != str(b)]
    return {"kind": "rename", "pairs": pairs} if pairs else None


def valid(record):
    if not isinstance(record, dict):
        return False
    if record.get("kind") == "outputs":
        return isinstance(record.get("files"), dict) and bool(record["files"])
    return record.get("kind") == "rename" and bool(record.get("pairs")) and all(
        isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p) for p in record["pairs"])


def edited_since(record):
    """Names of created files that were changed after the job."""
    if record["kind"] != "outputs":
        return []
    return [Path(p).name for p, mark in record["files"].items() if Path(p).exists() and fingerprint(Path(p)) != list(mark)]


def run(record, trash):
    """Return (number undone, names that could not be undone). `trash` moves one path to the bin."""
    if record["kind"] == "rename":
        rename_files.rename_all([(new, old) for old, new in record["pairs"]])
        return len(record["pairs"]), []
    done, failed = 0, []
    for name in record["files"]:
        path = Path(name)
        if not path.exists():
            continue
        if trash(path):
            done += 1
        else:
            failed.append(path.name)
    return done, failed


class Store:
    """Undo data for the Recent list, one small file per job."""
    def __init__(self, folder):
        self.folder = Path(folder)

    def _path(self, key):
        return self.folder / f"{key}.json" if key.isalnum() else None

    def save(self, key, record):
        self.folder.mkdir(parents=True, exist_ok=True)
        self._path(key).write_text(json.dumps(record), encoding="utf-8")

    def load(self, key):
        try:
            record = json.loads(self._path(key).read_text(encoding="utf-8"))
        except (OSError, ValueError, AttributeError):
            return None
        return record if valid(record) else None

    def drop(self, key):
        if self._path(key):
            self._path(key).unlink(missing_ok=True)

    def keep_only(self, keys):
        keys = set(keys)
        for path in self.folder.glob("*.json") if self.folder.is_dir() else []:
            if path.stem not in keys:
                path.unlink(missing_ok=True)
