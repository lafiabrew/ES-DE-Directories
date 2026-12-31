"""Let PSP games use the right stick, with plugins for PPSSPP on the handheld.

Run it through the Makefile: `make plugins`.
It downloads each plugin from its author's page and only uses the exact files that were tested.
"""

import hashlib
import http.client
import io
import shlex
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import NamedTuple

from files import Busy
from sync import Handheld, Problem, checksum, handheld_lock

# Where PPSSPP can keep its settings: in a folder you chose, or in its own.
SETTINGS = " ".join(f"{place}/PSP/SYSTEM/ppsspp.ini" for place in (
    "/sdcard", "/sdcard/*", "/sdcard/*/*", "/sdcard/Android/data/org.ppsspp.ppsspp*/files", "/storage/*-*", "/storage/*-*/*", "/storage/*-*/*/*"))


class Plugin(NamedTuple):
    folder: str  # Its name in PSP/PLUGINS.
    games: str
    page: str
    downloads: dict  # {path below the page: SHA-256}. A .zip is unpacked.
    changes: dict = {}  # {file: (position, old byte, new byte)}, or {file: new text}.


PLUGINS = (
    Plugin("gta_remastered_ppsspp", "GTA Liberty City Stories and Vice City Stories", "https://github.com/Freakler/ppsspp-GTARemastered", {
        "releases/download/1.0/gta_remastered_ppsspp.prx": "2477d8e3f3b2c5e5f4d050248e9cac1e74dc9e3edba5f4b677bb5436dfe295cc",
        "releases/download/1.0/plugin.ini": "cdbd549dfd67d80e0d90ea74bcfb25517dfb44f18a9f8af0824d812735b94800"}),
    Plugin("mgs_remastered", "Metal Gear Solid: Peace Walker and Portable Ops", "https://github.com/Kethen/RemasteredControls_MGS_PPSSPP", {
        "releases/download/2022-01-07/mgs_remastered.zip": "153b860e7feb82e10901698415103d06c68f4b0583d6d20f0bafcd1058883d31"}),
    # The plugin finds the camera by looking for a jump of 0x4F steps. In this release of the game it's 0x55.
    # Both copies load with it, and each one takes what it recognises.
    Plugin("mgs_remastered_usa_v2", "Metal Gear Solid: Peace Walker (USA, v2.00)", "https://github.com/Kethen/RemasteredControls_MGS_PPSSPP", {
        "releases/download/2022-01-07/mgs_remastered.zip": "153b860e7feb82e10901698415103d06c68f4b0583d6d20f0bafcd1058883d31"},
        {"mgs_remastered.prx": (0x3B4, 0x4F, 0x55),
         "plugin.ini": "[options]\ntype = prx\nversion = 1\nfilename = mgs_remastered.prx\n\n[games]\nULUS10509 = true\n"}),
)


def download(plugin):
    """Get a plugin's files, as {name: contents}."""
    files = {}
    for path, expected in plugin.downloads.items():
        try:
            with urllib.request.urlopen(f"{plugin.page}/{path}", timeout=30) as reply:
                data = reply.read()
        except (OSError, http.client.HTTPException) as error:
            raise Problem(f"{plugin.page} can't be reached: {error or type(error).__name__}") from None
        if hashlib.sha256(data).hexdigest() != expected:
            raise Problem(f"{path} on {plugin.page} isn't the file that was tested, so it isn't used.")
        if path.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                files.update({Path(name).name: archive.read(name) for name in archive.namelist() if not name.endswith("/")})
        else:
            files[Path(path).name] = data
    for name, change in plugin.changes.items():
        if isinstance(change, str):
            files[name] = change.encode()
            continue
        position, old, new = change
        if files[name][position] != old:
            raise Problem(f"{name} isn't what the change for it expects.")
        files[name] = files[name][:position] + bytes([new]) + files[name][position + 1:]
    return files


def install(handheld, plugin, folder):
    """Copy a plugin to the handheld. Returns what happened to it."""
    there, new = handheld.files(folder), []
    with tempfile.TemporaryDirectory(dir="/var/tmp") as scratch:
        for name, data in download(plugin).items():
            source = Path(scratch, name)
            source.write_bytes(data)
            if name not in there:
                new.append((source, f"{folder}/{name}"))
            elif handheld.checksum(f"{folder}/{name}") != checksum(source):
                return "differs"
        for source, target in new:
            handheld.add(source, target)
    return "copied" if new else "ready"


def advice(handheld, system):
    """What still has to be set in PPSSPP itself."""
    settings = handheld.shell(f"cd {shlex.quote(system)} && cat ppsspp.ini && {{ cat controls.ini 2>/dev/null || true; }}")
    values = dict(line.split(" = ", 1) for line in settings.splitlines() if " = " in line)
    if "False" in (values.get("EnablePlugins"), values.get("LoadPlugins")):
        yield "Turn on plugins in PPSSPP: Settings, System, Enable plugins."
    if not all(values.get(f"RightAn.{way}") for way in ("Up", "Down", "Left", "Right")):
        yield "Map the right stick in PPSSPP: Settings, Controls, Control mapping, the four RightAn entries."


def main():
    try:
        with handheld_lock():
            return run()
    except Busy:
        print("Something else is copying to the handheld, such as make auto. Try again when it's done.")
        return 1


def run():
    try:
        handheld = Handheld(None)
        found = handheld.shell(f"ls -t {SETTINGS} 2>/dev/null | head -1")  # The one that was used last.
        if not found:
            raise Problem("There's no PPSSPP on the handheld yet, or it was never opened. Open it once, then try again.")
        system = found.rsplit("/", 1)[0]
        folder, different = f"{system.rsplit('/', 1)[0]}/PLUGINS", 0
        print(f"PPSSPP on the handheld uses {folder}")
        for plugin in PLUGINS:
            result = install(handheld, plugin, f"{folder}/{plugin.folder}")
            different += result == "differs"
            print(f"  {result:<8} {plugin.games}" + (": another version is on the handheld, so it's left alone" if result == "differs" else ""))
        print("\n".join(advice(handheld, system)) or "The right stick is mapped and plugins are on. Restart a game to use them.")
        return 1 if different else 0
    except Problem as error:
        print(error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
