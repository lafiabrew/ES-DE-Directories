"""Extract zipped ROMs, check each one on disk, then delete the zips.

Run it through the Makefile: `make status`, then `make gba`.
"""

import argparse
import contextlib
import os
import secrets
import shutil
import zipfile
import zlib
from pathlib import Path

# The folder that holds gba, psp and so on. In a plain clone of the repo, that's ROMs.
ROOT = Path(__file__).resolve().parent.parent
if not (ROOT / "gba").is_dir():
    ROOT = ROOT / "ROMs"

# The only folders this tool touches, and the ROM types to look for in each.
# Never add bios or an arcade folder: emulators load those zips as they are.
SYSTEMS = {"gba": (".gba",)}

CHUNK = 1024 * 1024


class Keep(Exception):
    """A reason to keep a zip."""


def base_name(entry):
    """Drop any folders, so nothing can land outside the ROM folder."""
    return entry.filename.replace("\\", "/").rsplit("/", 1)[-1]


def version(stat):
    """Tell a file apart from a different one saved over it."""
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def fills_its_file(file, archive):
    """Check that a zip starts at the first byte, ends at the last, and lists every file it promises.

    Otherwise an unfinished zip full of zips could pass for one of the zips inside it.
    """
    entries = archive.infolist()
    file.seek(-22 - len(archive.comment), os.SEEK_END)
    record = file.read(22)
    return (record.startswith(b"PK\x05\x06")
            and int.from_bytes(record[10:12], "little") == len(entries)
            and min(entry.header_offset for entry in entries) == 0)


def list_contents(archive, extensions):
    """Return a zip's ROM entries, and the names of any other files in it."""
    roms, extras = [], []
    for entry in archive.infolist():
        name = base_name(entry)
        if name.lower().endswith(extensions):
            roms.append(entry)
        elif name:
            extras.append(name)
    if not roms:
        raise Keep(f"no {' or '.join(extensions)} inside")
    # Windows ignores case, so Game.gba and game.GBA would be one file.
    if len({base_name(rom).casefold() for rom in roms}) < len(roms):
        raise Keep("two ROMs inside have the same name")
    if any(entry.flag_bits & 1 for entry in archive.infolist()):
        raise Keep("password-protected")
    if not all(rom.file_size for rom in roms):
        raise Keep("a ROM inside is empty")
    return roms, extras


def matches(path, entry):
    """Read a file from disk and compare it with the zip's record of it."""
    if path.stat().st_size != entry.file_size:
        return False
    checksum = 0
    with open(path, "rb") as file:
        while chunk := file.read(CHUNK):
            checksum = zlib.crc32(chunk, checksum)
    return checksum == entry.CRC


def extract(archive, entry, target):
    """Write one ROM. It only gets its real name once it has been checked."""
    temp = target.with_name(f".roms-{secrets.token_hex(8)}.part")
    try:
        with archive.open(entry) as source, open(temp, "xb") as output:
            shutil.copyfileobj(source, output, CHUNK)
            output.flush()
            os.fsync(output.fileno())
        if not matches(temp, entry):
            raise Keep("the extracted ROM did not match the zip")
        try:
            os.link(temp, target)  # Unlike a rename, this can't replace a file.
        except FileExistsError:
            raise Keep(f"{target.name} appeared while this was running") from None
    finally:
        temp.unlink(missing_ok=True)


def handle_zip(zip_path, extensions, for_real, would_add):
    """Extract a zip and delete it, or only check that this would work.

    Checking writes nothing, so it lists ROMs in would_add for later zips to see.
    Returns what was done, for printing, and the names of the other files in the zip.
    Raises an error if the zip was kept.
    """
    before = version(zip_path.stat())
    with open(zip_path, "rb") as file, zipfile.ZipFile(file) as archive:
        roms, extras = list_contents(archive, extensions)
        if not fills_its_file(file, archive):
            raise Keep("unfinished or corrupt, or an unusual kind of zip")
        # Reading a file to its end checks its name and CRC. testzip() can miss a damaged name.
        for entry in archive.infolist():
            with archive.open(entry) as inside:
                while inside.read(CHUNK):
                    pass
        missing = []
        for entry in roms:
            target = zip_path.with_name(base_name(entry))
            earlier = would_add.get(target.name.casefold())
            if earlier:
                same = (earlier.file_size, earlier.CRC) == (entry.file_size, entry.CRC)
            elif target.exists():
                same = matches(target, entry)
            else:
                missing.append((entry, target))
                continue
            if not same:
                raise Keep(f"clashes with a different {target.name}")
        for entry, target in missing:
            if for_real:
                extract(archive, entry, target)
            else:
                would_add[target.name.casefold()] = entry
    if for_real:
        try:
            if version(zip_path.stat()) != before:
                raise Keep("extracted, but the zip was replaced while this was running")
            zip_path.unlink()
        except OSError:
            raise Keep("extracted, but the zip could not be deleted. "
                       "Is another program using it?") from None
    if missing:
        return f"extract  {zip_path.name}", extras
    return f"delete   {zip_path.name}  (already extracted)", extras


def explain(error):
    if isinstance(error, (zipfile.BadZipFile, zlib.error, EOFError)):
        return "unfinished or corrupt"
    if isinstance(error, PermissionError):
        return "permission denied. Is another program using it?"
    return getattr(error, "strerror", None) or str(error) or type(error).__name__


def count(number, word):
    return f"{number} {word}{'' if number == 1 else 's'}"


def handle_folder(folder, extensions, for_real):
    """Go through a folder's zips. Returns how many were kept."""
    if for_real:
        for leftover in folder.glob(".roms-*.part"):  # From an interrupted run.
            with contextlib.suppress(OSError):
                leftover.unlink()
    files = sorted(folder.iterdir())
    zips = [path for path in files if path.suffix.lower() == ".zip"]
    ready = [path for path in files if path.name.lower().endswith(extensions)]
    print(f"{folder.name}: {count(len(zips), 'zip')} waiting, {count(len(ready), 'ROM')} ready")

    kept, would_add, not_kept = 0, {}, {}
    for zip_path in zips:
        try:
            line, extras = handle_zip(zip_path, extensions, for_real, would_add)
            for name in extras:
                not_kept.setdefault(name, []).append(zip_path.name)
        except Exception as error:  # Whatever went wrong, keep the zip and carry on.
            kept += 1
            line = f"KEEP     {zip_path.name}  ({explain(error)})"
        print(f"  {line}", flush=True)

    if not_kept:
        print("Not kept, because they aren't ROMs:")
    for name, holders in sorted(not_kept.items(), key=lambda item: len(item[1])):
        print(f"  {name}  (in {holders[0] if len(holders) == 1 else count(len(holders), 'zip')})")
    done = count(len(zips) - kept, "zip")
    if zips and for_real:
        print(f"Done: {done} extracted, checked and deleted. {kept} kept.")
    elif zips:
        print(f"`make {folder.name}` would extract and permanently delete {done}, and keep {kept}.")
    return kept


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="show what extract would do, without changing anything")
    extract_command = commands.add_parser("extract", help="extract, check, then delete the zips")
    extract_command.add_argument("system", choices=SYSTEMS)
    options = parser.parse_args(args)

    if options.command == "status":
        for system, extensions in SYSTEMS.items():
            handle_folder(root / system, extensions, for_real=False)
        return 0
    try:
        kept = handle_folder(root / options.system, SYSTEMS[options.system], for_real=True)
    except KeyboardInterrupt:
        print("\nStopped safely. Run it again to carry on.")
        return 130
    return 1 if kept else 0


if __name__ == "__main__":
    raise SystemExit(main())
