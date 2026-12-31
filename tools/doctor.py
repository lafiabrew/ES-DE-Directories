"""Check that everything these tools need is in place, and say how to fix what isn't.

It changes nothing, apart from a tiny test file that it removes again.

Run it through the Makefile: `make doctor`.
"""

import argparse
import datetime
import json
import shutil
import sys
from pathlib import Path

import auto
import discs
import library
import linux
import programs as needed
import saves
import vimm
from files import Keep, check_drive
from roms import count
from sync import Handheld, Problem, chosen
from systems import ROOT, SYSTEMS
from windows import linux_path, powershell

OK, NOTE, FIX = "ok", "note", "FIX"
LOW = 50e9  # Bytes free, below which it's worth a warning.


def programs(root):
    yield (OK, f"Python {sys.version.split()[0]}") if sys.version_info >= (3, 12) else (FIX, "Python is older than 3.12. Install a newer one")
    for program in ("7z", "chdman"):
        yield (OK, f"{program} is installed") if discs.program(program) else (FIX, f"{program} is missing, for {needed.WHY[program]}: {needed.how(program)}, or run make setup")
    if not discs.program("dolphin-tool"):
        waiting = [path for name in ("gc", "wii") if (root / name).is_dir() for path in (root / name).iterdir() if path.suffix.lower() in (".iso", ".7z", ".zip")]
        yield (FIX if waiting else NOTE), f"dolphin-tool is missing, for {needed.WHY['dolphin-tool']}: {needed.how('dolphin-tool')}, or run make setup"


def handheld(root):
    try:
        device = Handheld(chosen(root))
    except Problem as error:
        yield NOTE, f"Handheld: {error}"
        return
    yield OK, "The handheld is connected"
    free = device.free()
    yield (OK if free > LOW else FIX), f"The handheld has {free / 1e9:.0f} GB free" + ("" if free > LOW else ". See make space")


def browser(root):
    found = vimm.browser_with_add_on()
    if not found:
        yield NOTE, "No browser has the add-on in tools/browser, so you'd click Download yourself. See docs/guide.md"
        return
    yield OK, f"The add-on is in {'Edge' if found[0] == 'msedge' else 'Chrome' if found[0] == 'chrome' else Path(found[0]).name}"
    if not shutil.which("powershell.exe"):
        data = next(folder / found[1] for program, folder in linux.browsers() if program == found[0] and (folder / found[1]).is_dir())
    else:
        data = linux_path(powershell("$env:LOCALAPPDATA")) / ("Microsoft/Edge" if found[0] == "msedge" else "Google/Chrome") / "User Data" / found[1]
    download = json.loads((data / "Preferences").read_text(encoding="utf-8")).get("download", {})
    if download.get("prompt_for_download"):
        yield FIX, "The browser asks where to save every download. Turn that off in its download settings"


def folders(root):
    free = shutil.disk_usage(root).free
    yield (OK if free > LOW else FIX), f"This drive has {free / 1e9:.0f} GB free"
    try:
        check_drive(root)
        yield OK, "This drive can hold finished games"
    except (Keep, OSError) as error:
        yield FIX, f"This drive can't be used: {error}"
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
    yield second_copy(root)


def second_copy(root):
    record = library.Record(root)
    if not record.backup:
        return NOTE, "Your library has no second copy. Run make backup TO=/mnt/d"
    target = Path(record.backup)
    last = f"last finished on {record.finished}" if record.finished else "hasn't finished yet, as far as we know"
    if not target.is_dir():
        return NOTE, f"The backup in {target} {last}. It isn't there now, so the files weren't checked. Is the drive connected?"
    missing, different = library.not_backed_up(library.library(root), target)
    text = f"The backup in {target} {last}. " + (f"{count(len(missing), 'file')} missing there: run make backup" if missing else "Nothing that make backup covers is missing")
    if different:
        text += f". {count(len(different), 'file')} with another size there, which make backup lists and leaves alone"
    return (OK if record.finished and not missing and not different else NOTE), text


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
