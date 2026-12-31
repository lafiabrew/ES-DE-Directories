"""Back up the saves on a PSP or 3DS memory card, and fetch 3DS games that GodMode9 exported.

Run it through the Makefile: `make cards`. It only reads the card.
Windows does the reading, because WSL can't see a card that was plugged in after it started.
"""

import argparse
import datetime
import os
import secrets
import shutil
import subprocess

from files import Keep, check_drive, read, sha1
from roms import count
from saves import contents, folder_for
from systems import ROOT
from windows import powershell

HOUR = 3600
UTF8 = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; $ErrorActionPreference='Stop'; "
# What to back up, with * for any one folder. The saves of installed 3DS games stay locked to that 3DS.
SAVES = {
    "PSP": ("PSP/SAVEDATA",),
    "3DS": ("Nintendo 3DS/*/*/title/*/*/data", "Nintendo 3DS/*/*/extdata", "3ds/Checkpoint", "JKSV", "3ds/JKSV"),
}
EXPORTS = ("gm9/out/*.cxi", "gm9/out/*.cci", "gm9/out/*.3ds")


def quote(text):
    return "'" + str(text).replace("'", "''") + "'"


def windows(path):
    return subprocess.run(["wslpath", "-w", path], capture_output=True, text=True, check=True).stdout.strip()


def find_cards():
    """Returns {"PSP" or "3DS": drive, such as "G:"}."""
    said = powershell(UTF8 + "Get-CimInstance Win32_LogicalDisk | Where-Object DriveType -eq 2 | ForEach-Object { $d=$_.DeviceID; "
                      "if (Test-Path \"$d\\Nintendo 3DS\") { \"3DS $d\" } elseif (Test-Path \"$d\\PSP\\SAVEDATA\") { \"PSP $d\" } }")
    return dict(line.split() for line in said.splitlines() if line.strip())


def look(drive, patterns):
    """List files on a card with their checksums, as {path: checksum}."""
    places = ",".join(quote(f"{drive}/{pattern}") for pattern in patterns)
    said = powershell(UTF8 + f"Get-Item -Path {places} -ErrorAction SilentlyContinue | ForEach-Object {{ if ($_.PSIsContainer) "
                      "{ Get-ChildItem -LiteralPath $_.FullName -Recurse -File -Force } else { $_ } } | "
                      "ForEach-Object { (Get-FileHash -Algorithm SHA1 -LiteralPath $_.FullName).Hash + ' ' + $_.FullName.Substring(3) }; 'END'", timeout=HOUR)
    lines = said.splitlines()
    if not lines or lines[-1] != "END":
        raise OSError(f"{drive} couldn't be read in full")
    return {line[41:].replace("\\", "/"): line[:40].lower() for line in lines[:-1]}


def copy(drive, name, target):
    powershell(UTF8 + f"Copy-Item -LiteralPath {quote(f'{drive}/{name}')} -Destination {quote(windows(target.parent) + chr(92) + target.name)}", timeout=HOUR)


def back_up(kind, drive, root, now):
    store = folder_for(root) / f"{kind} card"
    there = look(drive, SAVES[kind])
    if not there:
        print(f"{kind} card: no saves found.")
        return
    earlier = sorted(path for path in store.glob("20*") if path.suffix != ".part")
    if earlier and contents(earlier[-1]) == there:
        print(f"{kind} card: nothing new since {earlier[-1].name}.")
        return
    target = store / now.strftime("%Y-%m-%d %H.%M.%S")
    part = target.with_name(f"{target.name}.part")
    try:
        for name in there:
            (part / name).parent.mkdir(parents=True, exist_ok=True)
        base = quote(windows(part))
        places = ",".join(quote(f"{drive}/{pattern}") for pattern in SAVES[kind])
        powershell(UTF8 + f"Get-Item -Path {places} -ErrorAction SilentlyContinue | ForEach-Object {{ Get-ChildItem -LiteralPath $_.FullName -Recurse -File -Force }} | "
                   f"ForEach-Object {{ Copy-Item -LiteralPath $_.FullName -Destination (Join-Path {base} $_.FullName.Substring(3)) }}", timeout=HOUR)
        if contents(part) != there:
            raise OSError("the copy did not match the card")
        part.rename(target)
    finally:
        shutil.rmtree(part, ignore_errors=True)
    print(f"{kind} card: {count(len(there), 'file')} backed up and checked, in {target}")


def is_unlocked(path):
    """Whether a 3DS game can be read by an emulator, going by its header."""
    with open(path, "rb") as file:
        start = file.read(0x200)
        if start[0x100:0x104] == b"NCSD":
            file.seek(int.from_bytes(start[0x120:0x124], "little") * 0x200)
            start = file.read(0x200)
    return start[0x100:0x104] == b"NCCH" and bool(start[0x18F] & 4)


def fetch_games(drive, root):
    """Copy exported games to n3ds. Returns how many failed."""
    folder, failed = root / "n3ds", 0
    folder.mkdir(exist_ok=True)
    check_drive(root)
    here = {path.name.casefold() for path in folder.iterdir()}
    exports = powershell(UTF8 + f"Get-Item -Path {','.join(quote(f'{drive}/{pattern}') for pattern in EXPORTS)} -ErrorAction SilentlyContinue | ForEach-Object Name").splitlines()
    for name in exports:
        if name.casefold() in here:
            continue
        part = folder / f".roms-{secrets.token_hex(8)}.part"
        try:
            copy(drive, f"gm9/out/{name}", part)
            if [sha1(read(part)).hex()] != [*look(drive, [f"gm9/out/{name.replace('[', '`[').replace(']', '`]')}"]).values()]:
                raise OSError("the copy did not match the card")
            if not is_unlocked(part):
                raise OSError("it's still locked to the 3DS. Export it with Dump CXI/NDS file")
            os.link(part, folder / name)
            print(f"  copied   n3ds/{name}", flush=True)
        except OSError as error:
            failed += 1
            print(f"  PROBLEM  {name}: {error}")
        finally:
            part.unlink(missing_ok=True)
    installers = powershell(UTF8 + f"Get-Item -Path {quote(f'{drive}/gm9/out/*.cia')} -ErrorAction SilentlyContinue | ForEach-Object Name").splitlines()
    if installers:
        print(f"Left on the card: {', '.join(installers)}\n  A .cia has to be installed inside Azahar. For a game that opens from its folder, "
              "export it with Dump CXI/NDS file.")
    elif not exports:
        print("No exported 3DS games in gm9/out on the card. docs/guide.md explains how to export them.")
    return failed


def main(args=None, root=ROOT):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    if not shutil.which("powershell.exe"):
        print("This needs Windows with WSL.")
        return 1
    cards = find_cards()
    if not cards:
        print("No PSP or 3DS card found. Plug one in, or connect the console by USB.")
        return 1
    failed = 0
    for kind, drive in cards.items():
        try:
            back_up(kind, drive, root, datetime.datetime.now())
            if kind == "3DS":
                failed += fetch_games(drive, root)
        except (Keep, OSError, subprocess.SubprocessError) as error:
            failed += 1
            print(f"{kind} card: {error}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
