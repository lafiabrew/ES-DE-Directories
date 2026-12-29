"""Check that everything these tools need is in place, and say how to fix what isn't. Changes nothing.

Run it through the Makefile: `make doctor`.
"""

import argparse
import datetime
import json
import shutil
import sys

import auto
import library
import saves
import vimm
from sync import Handheld, Problem
from systems import ROOT, SYSTEMS
from windows import linux_path, powershell

OK, NOTE, FIX = "ok", "note", "FIX"
LOW = 50e9  # Bytes free, below which it's worth a warning.


def programs(root):
    yield (OK, f"Python {sys.version.split()[0]}") if sys.version_info >= (3, 12) else (FIX, "Python is older than 3.12. Install a newer one")
    for program, package, why in (("7z", "7zip", "unpacking"), ("chdman", "mame-tools", "shrinking discs")):
        yield (OK, f"{program} is installed") if shutil.which(program) else (FIX, f"{program} is missing, for {why}: sudo apt install {package}")
    if not shutil.which("dolphin-tool"):
        discs = [path for name in ("gc", "wii") if (root / name).is_dir() for path in (root / name).iterdir() if path.suffix.lower() in (".iso", ".7z", ".zip")]
        yield (FIX if discs else NOTE), "dolphin-tool is missing, for shrinking GameCube and Wii discs: sudo apt install dolphin-emu"


def handheld(root):
    try:
        device = Handheld()
    except Problem as error:
        yield NOTE, f"Handheld: {error}"
        return
    yield OK, "The handheld is connected"
    free = device.free()
    yield (OK if free > LOW else FIX), f"The handheld has {free / 1e9:.0f} GB free" + ("" if free > LOW else ". See make space")


def browser(root):
    if not shutil.which("powershell.exe"):
        yield NOTE, "This isn't WSL, so the browser wasn't checked"
        return
    found = vimm.browser_with_add_on()
    if not found:
        yield NOTE, "No browser has the add-on in tools/browser, so you'd click Download yourself. See docs/guide.md"
        return
    yield OK, f"The add-on is in {'Edge' if found[0] == 'msedge' else 'Chrome'}"
    data = linux_path(powershell("$env:LOCALAPPDATA")) / ("Microsoft/Edge" if found[0] == "msedge" else "Google/Chrome") / "User Data" / found[1]
    download = json.loads((data / "Preferences").read_text(encoding="utf-8")).get("download", {})
    if download.get("prompt_for_download"):
        yield FIX, "The browser asks where to save every download. Turn that off in its download settings"


def folders(root):
    free = shutil.disk_usage(root).free
    yield (OK if free > LOW else FIX), f"This drive has {free / 1e9:.0f} GB free"
    inbox = vimm.downloads_folder()
    yield (OK, f"Downloads arrive in {inbox}") if inbox.is_dir() else (FIX, f"There is no folder {inbox}. Say where downloads go: make download DOWNLOADS=/mnt/c/...")
    if not auto.running():  # Otherwise they are in use.
        parts = [path for name in SYSTEMS if (root / name).is_dir() for path in (root / name).glob(".roms-*.part")]
        if parts:
            yield NOTE, f"Left behind by a run that was cut off: {', '.join(f'{path.parent.name}/{path.name}' for path in parts)}"


def safety(root):
    stores = saves.backups(root)
    age = (datetime.datetime.now() - datetime.datetime.strptime(stores[-1].name, "%Y-%m-%d %H.%M.%S")).days if stores else None
    yield (OK, f"The latest backup of your saves is {stores[-1].name}") if age is not None and age < 14 else (
        NOTE, "Your saves have no recent backup. Run make saves")
    drive = library.Record(root).backup
    yield (OK, f"Your library has been backed up to {drive}") if drive else (NOTE, "Your library has no second copy. Run make backup TO=/mnt/d")


def main(args=None, root=ROOT):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    broken = 0
    for check in (programs, folders, browser, handheld, safety):
        try:
            for state, text in check(root):
                broken += state == FIX
                print(f"  {state:<5} {text}")
        except (OSError, ValueError) as error:
            print(f"  {NOTE:<5} Couldn't check the {check.__name__}: {error}")
    print(f"{broken} to fix." if broken else "Nothing needs fixing.")
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
