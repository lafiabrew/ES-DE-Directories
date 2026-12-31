"""Find the browser and what it downloaded, on Linux without Windows."""

import contextlib
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

# The programs a browser can be called, and where it keeps its profiles, from the home folder. The .var folders are for Flatpak.
BROWSERS = (
    (("microsoft-edge", "microsoft-edge-stable"), (".config/microsoft-edge", ".var/app/com.microsoft.Edge/config/microsoft-edge")),
    (("google-chrome", "google-chrome-stable"), (".config/google-chrome", ".var/app/com.google.Chrome/config/google-chrome")),
    (("chromium", "chromium-browser"), (".config/chromium", "snap/chromium/common/chromium", ".var/app/org.chromium.Chromium/config/chromium")),
    (("brave-browser", "brave"), (".config/BraveSoftware/Brave-Browser", ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser")),
)
FINISHED = 1


def browsers():
    """The browsers here that can have the add-on, as (program, folder with profiles)."""
    for names, folders in BROWSERS:
        program = next(filter(None, map(shutil.which, names)), None)
        for folder in folders:
            if program and (Path.home() / folder).is_dir():
                yield program, Path.home() / folder


def look_up(history, path):
    """Where a finished download came from, going by one browser's history: the file's own address, then the pages it was on."""
    with tempfile.TemporaryDirectory() as scratch:  # The browser keeps its own file locked.
        for end in ("", "-journal", "-wal"):
            with contextlib.suppress(FileNotFoundError):
                shutil.copyfile(f"{history}{end}", f"{scratch}/History{end}")
        with contextlib.closing(sqlite3.connect(f"{scratch}/History")) as data:
            row = data.execute("SELECT id, state, received_bytes, referrer, tab_url FROM downloads WHERE target_path = ? ORDER BY id DESC LIMIT 1",
                               (str(path),)).fetchone()
            if not row or row[1] != FINISHED or row[2] != path.stat().st_size:  # Or it's about an earlier file with this name.
                return None
            last = data.execute("SELECT url FROM downloads_url_chains WHERE id = ? ORDER BY chain_index DESC LIMIT 1", (row[0],)).fetchone()
    return last and (last[0], [url for url in row[3:] if url])


def origin_record(path):
    """Where a file came from, written like Windows' own note."""
    # The browser itself may be out of reach, as from inside Distrobox.
    for folder in (Path.home() / folder for _, folders in BROWSERS for folder in folders):
        for history in folder.glob("*/History"):
            with contextlib.suppress(OSError, sqlite3.Error):  # It may have been copied halfway through a change. The next look is better.
                if found := look_up(history, path):
                    url, pages = found
                    return "".join(f"ReferrerUrl={page}\n" for page in pages) + f"HostUrl={url}\n"
    return ""
