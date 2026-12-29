"""Finds, downloads and starts DropFlow updates from GitHub (no UI dependencies)."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

LOG = logging.getLogger("DropFlow.Update")
API_URL = "https://api.github.com/repos/eyadjamal/dropflow/releases/latest"
RELEASES_URL = "https://github.com/eyadjamal/dropflow/releases/latest"
DOWNLOADS = "https://github.com/eyadjamal/dropflow/releases/download/"
MAX_INSTALLER = 500 * 1024 * 1024


@dataclass
class UpdateInfo:
    version: str
    url: str
    name: str = ""
    notes: str = ""
    installer: str = ""
    size: int = 0
    sha256: str = ""


def version_key(value: str) -> tuple[int, ...]:
    """Turn v3.2.1 into a comparable tuple."""
    nums = re.findall(r"\d+", str(value or ""))
    return tuple(int(n) for n in nums[:4]) or (0,)


def is_newer(latest: str, current: str) -> bool:
    return version_key(latest) > version_key(current)


def should_check(last_check: float, now: float, interval: float = 86400) -> bool:
    try:
        return float(now) - float(last_check) >= interval
    except (TypeError, ValueError):
        return True


def find_installer(assets, version: str) -> tuple[str, int, str]:
    """The installer's address, size and SHA-256, or blanks if anything is missing."""
    for asset in assets if isinstance(assets, list) else []:
        if not isinstance(asset, dict) or asset.get("name") != f"DropFlow-Setup-{version}.exe":
            continue
        url, size, digest = str(asset.get("browser_download_url")), asset.get("size"), str(asset.get("digest"))
        match = re.fullmatch(r"sha256:([0-9a-f]{64})", digest)
        if url.startswith(DOWNLOADS) and match and type(size) is int and 0 < size <= MAX_INSTALLER:
            return url, size, match[1]
    return "", 0, ""


def can_install() -> bool:
    """Only a copy set up by the installer can be replaced by the installer."""
    return (sys.platform == "win32" and bool(getattr(sys, "frozen", False))
            and any(Path(sys.executable).parent.glob("unins*.exe")))


def update_folder() -> Path:
    return Path(tempfile.gettempdir()) / "DropFlow-update"


def clean_downloads() -> None:
    shutil.rmtree(update_folder(), ignore_errors=True)


def file_sha256(path) -> str:
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(stream.read()).hexdigest()


def download(info: UpdateInfo, progress=lambda percent: None) -> Path:
    """Download the installer and accept it only if size and SHA-256 match."""
    clean_downloads()
    folder = update_folder()
    folder.mkdir(parents=True)
    target = folder / f"DropFlow-Setup-{'.'.join(map(str, version_key(info.version)))}.exe"
    partial = target.with_suffix(".part")
    request = urllib.request.Request(info.installer, headers={"User-Agent": "DropFlow-UpdateChecker"})
    done, shown = 0, -1
    with urllib.request.urlopen(request, timeout=30) as response, partial.open("wb") as stream:
        while data := response.read(256 * 1024):
            done += len(data)
            if done > info.size:
                break
            stream.write(data)
            if done * 100 // info.size != shown:
                shown = done * 100 // info.size
                progress(shown)
    if done != info.size or file_sha256(partial) != info.sha256:
        clean_downloads()
        raise RuntimeError("The download was incomplete or damaged. Please try again.")
    partial.replace(target)
    return target


def start_installer(path, info: UpdateInfo) -> None:
    """Check the file once more, then run it. It closes and reopens DropFlow."""
    if file_sha256(path) != info.sha256:
        raise RuntimeError("The download was incomplete or damaged. Please try again.")
    # The restarted app must not inherit this copy's PyInstaller settings.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith(("_PYI", "_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(path), "/SILENT", "/SP-", "/NORESTART", "/RELAUNCH=1"], env=env, creationflags=flags,
                     close_fds=True, cwd=str(Path(path).parent))


def check_latest(current: str, timeout: float = 8.0) -> UpdateInfo | None:
    """Return the latest release if it is newer than current."""
    request = urllib.request.Request(
        API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "DropFlow-UpdateChecker",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    if not tag:
        return None
    if not is_newer(tag, current):
        return None
    version = tag.lstrip("vV")
    installer, size, sha256 = find_installer(data.get("assets"), version)
    return UpdateInfo(
        version=version,
        url=str(data.get("html_url") or RELEASES_URL),
        name=str(data.get("name") or tag),
        notes=str(data.get("body") or ""),
        installer=installer, size=size, sha256=sha256,
    )
