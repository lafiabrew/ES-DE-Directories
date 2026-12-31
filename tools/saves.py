"""Back up the saves on the handheld to a dated folder next to your ROMs folder.

It only reads from the handheld, checks every copy, and never replaces or deletes an earlier backup.
"""

import argparse
import collections
import contextlib
import datetime
import re
import secrets
import shlex
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from files import read, sha1
from roms import count
from sync import DEVICE, Handheld, Problem, chosen
from systems import ROOT

# Where each emulator keeps its saves, below /sdcard.
PLACES = {
    "DuckStation": ("Android/data/com.github.stenzek.duckstation/files", ("memcards", "savestates")),
    "ARMSX2": ("Android/data/come.nanodata.armsx2/files", ("memcards", "sstates")),
    "Dolphin": ("Android/data/org.dolphinemu.dolphinemu/files", ("GC", "Wii", "StateSaves")),
    "hakuX": ("Android/data/com.jreinach.hakux/files", ("x1box/hdd.img", "x1box/eeprom.bin")),  # A whole Xbox hard drive, with the saves on it.
    "RetroArch": ("Android/media/com.retroarch/RetroArch", ("saves", "states")),
    "RetroArch shared": ("RetroArch", ("saves", "states")),
    "PPSSPP": ("ROMs/psp/PSP", ("SAVEDATA", "PPSSPP_STATE")),
    "PPSSPP shared": ("PSP", ("SAVEDATA", "PPSSPP_STATE")),
}
APPS = {
    "DuckStation": "com.github.stenzek.duckstation", "ARMSX2": "come.nanodata.armsx2", "Dolphin": "org.dolphinemu.dolphinemu",
    "hakuX": "com.jreinach.hakux", "RetroArch": "com.retroarch", "RetroArch shared": "com.retroarch",
    "PPSSPP": "org.ppsspp.ppsspp", "PPSSPP shared": "org.ppsspp.ppsspp", "Beside games": "com.retroarch",
}
RETROARCH, PPSSPP = ("RetroArch", "RetroArch shared", "Beside games"), ("PPSSPP", "PPSSPP shared")
# Emulators by the name of their app, and where above their saves can be. The names come from ES-DE's list, and from docs/notes.md.
EMULATORS = {
    "com.retroarch": ("RetroArch", RETROARCH), "com.retroarch.aarch64": ("RetroArch 64-bit", RETROARCH), "com.retroarch.ra32": ("RetroArch 32-bit", RETROARCH),
    "org.ppsspp.ppsspp": ("PPSSPP", PPSSPP), "org.ppsspp.ppssppgold": ("PPSSPP Gold", PPSSPP),
    "com.github.stenzek.duckstation": ("DuckStation", ("DuckStation",)), "come.nanodata.armsx2": ("ARMSX2", ("ARMSX2",)),
    "org.dolphinemu.dolphinemu": ("Dolphin", ("Dolphin",)), "com.jreinach.hakux": ("hakuX", ("hakuX",)),
    # `make saves` doesn't look for the saves of these yet.
    "com.armsx2": ("ARMSX2 (com.armsx2)", ()), "com.armsx2.nightly": ("ARMSX2 nightly", ()), "xyz.aethersx2.android": ("NetherSX2", ()),
    "xyz.aethersx2.tturnip": ("NetherSX2 Turnip", ()), "xyz.aethersx2.cturnip": ("NetherSX2 Turnip Classic", ()),
    "org.dolphinemu.mmjr": ("Dolphin MMJR2", ()), "org.mm.jr": ("Dolphin MMJR", ()),
    "io.github.krystovirus.dolphinduo": ("Dolphin Duo", ()), "io.github.rfandango.azahar": ("Azahar RF", ()),
    "org.azahar_emu.azahar": ("Azahar", ()), "io.github.azaharplus.android": ("AzaharPlus", ()), "io.github.lime3ds.android": ("Lime3DS", ()),
    "io.github.mandarine3ds.mandarine": ("Mandarine", ()), "org.citra.citra_emu": ("Citra", ()), "org.citra.emu": ("Citra MMJ", ()),
    "dev.dfd.fractal": ("Fractal", ()), "info.cemu.cemu": ("Cemu", ()), "info.cemu.Cemu": ("Cemu", ()), "com.izzy2lost.x1box": ("X1-Box", ()),
    "com.rfandango.haku_x": ("hakuX (com.rfandango)", ()), "com.flycast.emulator": ("Flycast", ()), "io.recompiled.redream": ("Redream", ()),
    "org.devmiyax.yabasanshioro2": ("Yaba Sanshiro 2", ()), "org.devmiyax.yabasanshioro2.pro": ("Yaba Sanshiro 2 Pro", ()),
    "com.explusalpha.SaturnEmu": ("Saturn.emu", ()), "com.epsxe.ePSXe": ("ePSXe", ()), "com.emulator.fpse": ("FPse", ()), "com.emulator.fpse64": ("FPse64", ()),
    "it.dbtecno.pizzaboygba": ("Pizza Boy GBA", ()), "it.dbtecno.pizzaboygbapro": ("Pizza Boy GBA Pro", ()),
    "it.dbtecno.pizzaboy": ("Pizza Boy GBC", ()), "it.dbtecno.pizzaboypro": ("Pizza Boy GBC Pro", ()),
    "com.dsemu.drastic": ("DraStic", ()), "me.magnum.melonds": ("melonDS", ()), "me.magnum.melondualds": ("melonDualDS", ()),
    "org.mupen64plusae.v3.fzurita": ("M64Plus FZ", ()), "org.mupen64plusae.v3.fzurita.pro": ("M64Plus FZ Pro", ()),
}
BESIDE = r"find ROMs -maxdepth 2 -type f \( -iname '*.sav' -o -iname '*.srm' -o -iname '*.dsv' -o -iname '*.state*' \) 2>/dev/null"
TRIES = 3  # A game that's being played can save in the middle of a copy.


def folder_for(root):
    return root.parent / f"{root.name} saves"


def local_name(path):
    """Where a file goes in a backup, such as DuckStation/memcards/Game_1.mcd."""
    for label, (base, folders) in PLACES.items():
        if any(f"{path}/".startswith(f"{base}/{folder}/") for folder in folders):
            return f"{label}/{path.removeprefix(f'{base}/')}"
    return f"Beside games/{path.removeprefix('ROMs/')}"


def look(handheld):
    """Find the saves. Returns {path: checksum}, and the paths that only their own app may read."""
    wanted = " ".join(shlex.quote(f"{base}/{folder}") for base, folders in PLACES.values() for folder in folders)
    folders = handheld.shell(f"cd /sdcard && for d in {wanted}; do [ -e \"$d\" ] && echo \"$d\"; done; true").splitlines()
    sources = [*folders, *handheld.shell(f"cd /sdcard && {BESIDE}; true").splitlines()]
    if not sources:
        return {}, []
    # Some apps, such as DuckStation, make their files private. Those are reported, and the rest is still copied.
    listing = handheld.shell(f"cd /sdcard && find {shlex.join(sources)} -type f | while IFS= read -r f; do "
                             '[ -r "$f" ] && sha1sum "$f" || echo "PRIVATE $f"; done; true').splitlines()
    return ({line[42:]: line[:40] for line in listing if not line.startswith("PRIVATE ")},
            [line.removeprefix("PRIVATE ") for line in listing if line.startswith("PRIVATE ")])


def without_saves(handheld, paths):
    """Say which emulators on the handheld have no saves in `paths`, as lines to print."""
    apps = {line.strip().removeprefix("package:") for line in handheld.shell("pm list packages 2>/dev/null; true").splitlines()}
    if not apps:
        return ["The handheld didn't say which apps it has, so an emulator whose saves are missed can't be named."]
    # Other emulators keep .sav and .dsv files beside games too, so those don't show that RetroArch's were found.
    found = {label for path in paths if (label := local_name(path).split("/")[0]) != "Beside games" or re.search(r"\.(srm|state[^.]*)$", path, re.I)}
    lines, silent, shared = [], [], set()
    for app, (name, labels) in EMULATORS.items():
        if app not in apps:
            continue
        if found & {*labels}:
            twins = [other for key, (other, theirs) in EMULATORS.items() if key in apps and key != app and theirs == labels]
            if twins:
                shared.add(" and ".join(sorted([name, *twins])))
            continue
        places = [PLACES[label][0] for label in labels if label in PLACES]
        silent.append(name)
        lines.append(f"  {name}: " + (f"nothing in {' or '.join(places)}" if places else "make saves doesn't know where its saves are yet"))
    if lines:
        lines = [f"NO SAVES FOUND for {', '.join(silent)}. If you've played in one, its saves are somewhere else, such as on a microSD card. "
                 "Back those up from the app itself:", *lines]
    lines += [f"UNSURE whose saves were found: {names} use the same folders. Check that each one is in the backup." for names in sorted(shared)]
    return lines


def on_card(handheld):
    """Say so if there are saves beside the games on a microSD card, as lines to print."""
    if handheld.device in (None, DEVICE):
        return []
    found = handheld.shell(f"cd {handheld.device} && find . -maxdepth 2 -type f \\( -iname '*.sav' -o -iname '*.srm' -o -iname '*.dsv' -o -iname '*.state*' \\) ; "
                           "find psp/PSP/SAVEDATA psp/PSP/PPSSPP_STATE -type f 2>/dev/null; true").splitlines()
    return [f"NOT BACKED UP: {count(len(found), 'save file')} on the microSD card, in {handheld.device}. make saves only copies from the handheld's own storage."] if found else []


def is_open(handheld, label):
    """Whether an emulator is running, even in the background."""
    return bool(handheld.shell(f"pidof {APPS[label]}; true"))


def fetch(handheld, sums, target):
    """Copy everything into a folder. Raises Problem unless each file matches."""
    with tempfile.TemporaryDirectory(dir="/var/tmp") as scratch:
        packed = Path(scratch, "saves.tar")
        # The names go in through a file, because there can be too many for one command.
        names = Path(scratch, "names")
        names.write_text("".join(f"{path}\n" for path in sums), encoding="utf-8")
        listed = f"/data/local/tmp/saves-{secrets.token_hex(8)}"
        try:
            handheld.push(names, listed)
            with open(packed, "wb") as output:
                subprocess.run([handheld.adb, "exec-out", f"cd /sdcard && tar -cf - -T {listed} 2>/dev/null"], stdin=subprocess.DEVNULL, stdout=output)
        finally:
            handheld.shell(f"rm -f {listed}")
        arrived = {}
        try:
            with tarfile.open(packed) as archive:
                for member in archive:
                    if member.isfile() and member.name in sums:
                        path = target / local_name(member.name)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        with archive.extractfile(member) as source, open(path, "xb") as copy:
                            shutil.copyfileobj(source, copy)
                        arrived[member.name] = sha1(read(path)).hex()
        except (tarfile.TarError, EOFError):
            raise Problem("the copy was cut off") from None
    if arrived != sums:
        raise Problem("a save changed during the copy, or it was cut off")


def contents(folder):
    return {path.relative_to(folder).as_posix(): sha1(read(path)).hex() for path in folder.rglob("*") if path.is_file()}


def backups(root):
    return sorted(path for path in folder_for(root).glob("20*") if path.is_dir() and path.suffix != ".part")


def back_up(handheld, root, now):
    store = folder_for(root)
    for attempt in range(TRIES):
        sums, private = look(handheld)
        if attempt == 0 and private:
            print(f"NOT BACKED UP, because only the app itself may read {count(len(private), 'file')}:")
            print("".join(f"  {local_name(path)}\n" for path in private), end="")
        if attempt == 0:
            print("".join(f"{line}\n" for line in [*without_saves(handheld, [*sums, *private]), *on_card(handheld)]), end="")
        if attempt == 0 and any(local_name(path).startswith("hakuX/") for path in sums) and is_open(handheld, "hakuX"):
            print("hakuX is open, so the copy of its hard drive may be incomplete. Close it and run make saves again.")
        if not sums:
            print("There are no saves on the handheld that can be copied.")
            return
        earlier = backups(root)
        if earlier and contents(earlier[-1]) == {local_name(path): checksum for path, checksum in sums.items()}:
            print(f"Nothing new to copy since the backup in {earlier[-1]}.")
            return
        target = store / now.strftime("%Y-%m-%d %H.%M.%S")
        part = target.with_name(f"{target.name}.part")
        try:
            part.mkdir(parents=True)
            fetch(handheld, sums, part)
            part.rename(target)
            break
        except Problem:
            if attempt == TRIES - 1:
                raise
        finally:
            with contextlib.suppress(FileNotFoundError):
                shutil.rmtree(part)
    for label, number in sorted(collections.Counter(local_name(path).split("/")[0] for path in sums).items()):
        print(f"  {label}: {count(number, 'file')}")
    print(f"Backed up and checked: {target}")


def connect(root):
    """The saves are on the handheld's own storage, so a microSD card that's out is no reason to stop."""
    try:
        return Handheld(chosen(root))
    except Problem as error:
        handheld = Handheld(None)
        print(f"Saves beside the games weren't looked for on a microSD card: {error}")
        return handheld


def main(args=None, root=ROOT):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    try:
        back_up(connect(root), root, datetime.datetime.now())
    except (Problem, OSError) as error:
        print(f"No backup was made: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
