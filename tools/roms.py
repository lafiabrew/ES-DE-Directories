"""Get the games in each folder ready to play, and prove every result before removing anything.

Run it through the Makefile: `make status`, then for example `make gba`.
"""

import argparse
import collections
import contextlib
import errno
import sys
import zipfile
import zlib
from pathlib import Path

import discs
import gaps
from archives import ARCHIVES, DAMAGED, matches, open_archive
from files import Keep, check_drive, originals, place, read, set_aside, version
from systems import ROOT, SYSTEMS

# What each system can need, and the Ubuntu package it comes in.
PACKAGES = {"7z": "7zip", "chdman": "mame-tools", "dolphin-tool": "dolphin-emu"}
# What can go when an archive is deleted. With anything else inside, such as a save, the archive is set aside instead.
HARMLESS = {".txt", ".nfo", ".diz", ".url", ".md", ".htm", ".html", ".jpg", ".jpeg", ".png", ".gif"}


def handle_archive(path, system, work, would_add):
    """Unpack or shrink the games in an archive, or without `work` only check that it could be done.

    Returns what was done, the names of the other files inside, and whether the archive is set aside instead of deleted.
    Raises Keep if it must stay.
    """
    before, complete = version(path), True
    with open_archive(path) as archive:
        games, others, shrink = discs.sort_contents(archive, system)
        archive.check()
        precious = [name for name in others if Path(name).suffix.lower() not in HARMLESS]
        if shrink:
            names = [entry.name.rsplit(".", 1)[0] + system.shrunk for entry in games if entry.name.lower().endswith(discs.disc_types(system))]
            ready = all(path.with_name(name).exists() or name.casefold() in would_add for name in names)
            if work:
                complete = discs.shrink_archive(work, archive, games, path.parent, system)
            would_add.update({name.casefold(): None for name in names})
        else:
            ready = unpack(path, archive, games, work, would_add)
    if shrink and ready and not work:
        return f"compare  {path.name}  (with the {system.shrunk} that's already there)", others, bool(precious)
    aside = bool(precious) or not complete
    if work:
        remove(path, before, work.root if aside else None)
    notes = [f"already {'shrunk' if shrink else 'extracted'}"] if ready else []
    notes += [f"moved to the originals, because of {precious[0]}"] if precious else []
    action = "move   " if ready and aside else "delete " if ready else "shrink " if shrink else "extract"
    return f"{action}  {path.name}" + (f"  ({', '.join(notes)})" if notes else ""), others, aside


def unpack(path, archive, games, work, would_add):
    """Extract the games that aren't there yet. Returns True if they all were."""
    missing = []
    for entry in games:
        target = path.with_name(entry.name)
        # Checking writes nothing, so it lists games in would_add for later archives to see.
        earlier = would_add.get(target.name.casefold())
        if earlier:
            same = (earlier.size, earlier.crc) == (entry.size, entry.crc)
        elif target.exists():
            same = matches(target, entry)
        else:
            missing.append((entry, target))
            continue
        if not same:
            raise Keep(f"clashes with a different {target.name}")
    for entry, target in missing:
        if work:
            with archive.open(entry) as source:
                place(iter(lambda: source.read(1024 * 1024), b""), target, lambda copy, entry=entry: matches(copy, entry))
        else:
            would_add[target.name.casefold()] = entry
    return not missing


def handle_iso(path, system, work, would_add):
    """Shrink a loose ISO, then move the original out of the way."""
    before = version(path)
    discs.length_of(path, system)  # Notices one that is still being copied.
    ready = path.with_suffix(system.shrunk).exists() or path.with_suffix(system.shrunk).name.casefold() in would_add
    if work:
        discs.shrink_loose(work, path, system)
        remove(path, before, work.root)
    would_add[path.with_suffix(system.shrunk).name.casefold()] = None
    if ready and not work:
        return f"compare  {path.name}  (with the {system.shrunk} that's already there)", [], True
    return f"{'move   ' if ready else 'shrink '}  {path.name}" + ("  (already shrunk)" if ready else ""), [], True


def remove(path, before, root):
    """Delete a file that's no longer needed, or set it aside if `root` is given."""
    if version(path) != before:
        raise Keep("ready, but the original was replaced while this was running")
    try:
        set_aside(path, root) if root else path.unlink()
    except OSError:
        raise Keep("ready, but the original could not be deleted or moved. Is another program using it?") from None


def explain(error):
    if isinstance(error, (zipfile.BadZipFile, zlib.error, EOFError)):
        return DAMAGED
    if isinstance(error, PermissionError):
        return "permission denied. Is another program using it?"
    if getattr(error, "errno", None) == errno.ENOSPC:
        return f"a disk is full. Besides this one, it needs room in {discs.WORK.parent}"
    return getattr(error, "strerror", None) or str(error) or type(error).__name__


def count(number, word):
    return f"{number} {word}{'' if number == 1 else 's'}"


def waiting_in(folder, system):
    """The files in a folder that still need work."""
    types = {*ARCHIVES, *([".iso"] if system.shrunk and ".iso" in discs.disc_types(system) else [])}
    return sorted(path for path in folder.iterdir() if path.suffix.lower() in types and path.is_file())


class Folder:
    """One run through a folder. Without `work`, it only says what would happen."""

    def __init__(self, name, root):
        self.name, self.path, self.system, self.root = name, root / name, SYSTEMS[name], root
        self.waiting = waiting_in(self.path, self.system)
        self.ready = sum(path.name.lower().endswith(self.system.games) for path in self.path.iterdir())

    def missing_programs(self):
        needed = {"7z": any(path.suffix.lower() == ".7z" for path in self.waiting), "chdman": self.system.chd and self.waiting,
                  "dolphin-tool": self.system.rvz and self.waiting}
        return [name for name in needed if needed[name] and not discs.program(name)]

    def go(self, work=None):
        """Deal with every file, printing a line for each. Returns how many were kept."""
        if work:
            for leftover in self.path.glob(".roms-*.part"):  # From an interrupted run.
                with contextlib.suppress(OSError):
                    leftover.unlink()
        print(f"{self.name}: {count(len(self.waiting), 'file')} waiting, {count(self.ready, 'game')} ready")
        kept, not_kept, would_add, done = 0, {}, {}, collections.Counter()
        unreadable = [path for path in self.waiting if path.suffix.lower() == ".7z"] if "7z" in self.missing_programs() else []
        for path in unreadable:
            print(f"  later    {path.name}  (needs 7-Zip)")
        for path in self.waiting:
            if path in unreadable:
                continue
            if work and sys.stdout.isatty():
                print(f"  working on {path.name}", end="\r", flush=True)
            loose = path.suffix.lower() == ".iso"
            try:
                line, others, aside = (handle_iso if loose else handle_archive)(path, self.system, work, would_add)
                done["iso" if loose else "aside" if aside else "deleted"] += 1
                for name in [] if aside else others:
                    not_kept.setdefault(name, []).append(path.name)
            except Exception as error:  # Whatever went wrong, keep the file and carry on.
                kept += 1
                line = f"KEEP     {path.name}  ({explain(error)})"
            print(f"\033[K  {line}" if work and sys.stdout.isatty() else f"  {line}", flush=True)
        if not_kept:
            print("Not kept, because they aren't games:")
        for name, holders in sorted(not_kept.items(), key=lambda item: len(item[1])):
            print(f"  {name}  (in {holders[0] if len(holders) == 1 else count(len(holders), 'archive')})")
        self.sum_up(work, done, kept)
        return kept

    def sum_up(self, work, done, kept):
        parts = []
        if done["deleted"] or not done:
            parts.append(f"{count(done['deleted'], 'archive')} " + ("dealt with and deleted" if work else "permanently deleted once its games are ready"))
        if done["aside"]:
            parts.append(f"{count(done['aside'], 'archive')} dealt with and moved to {originals(self.root).name}")
        if done["iso"]:
            parts.append(f"{count(done['iso'], 'ISO')} shrunk and moved to {originals(self.root).name}")
        if done or kept:
            print(f"{'Done' if work else f'With `make {self.name}`'}: {', '.join(parts)}. {kept} kept.")


def show_status(root):
    """Preview every folder, and name everything that needs a hand."""
    folders = [Folder(name, root) for name in SYSTEMS if (root / name).is_dir()]
    for folder in folders:
        if folder.waiting:
            folder.go()
            print()
    if not any(folder.waiting for folder in folders):
        print("Nothing is waiting.\n")
    if missing := sorted({program for folder in folders for program in folder.missing_programs()}):
        print(f"First install {' and '.join(missing)}: sudo apt install {' '.join(PACKAGES[program] for program in missing)}\n")
    if any(folder.system.shrunk or path.suffix.lower() == ".7z" for folder in folders for path in folder.waiting):
        print("Discs and .7z files are only read in full during the run. Any that turn out to be damaged are kept.\n")
    gaps.show_short(root)
    print("Ready to play:", ", ".join(f"{folder.name} {folder.ready}" for folder in folders if folder.ready) or "nothing yet")
    return 0


def get_ready(name, root):
    """Deal with one folder for real. Returns the exit code."""
    if not (root / name).is_dir():
        print(f"There's no {name} folder here.")
        return 1
    folder = Folder(name, root)
    if missing := folder.missing_programs():
        packages = " ".join(PACKAGES[program] for program in missing)
        print(f"{name} needs {' and '.join(missing)}, so nothing was changed. To install: sudo apt install {packages}")
        return 1
    try:
        with discs.Workspace() as work:
            work.root = root
            try:
                if folder.waiting:
                    check_drive(folder.path)
            except (Keep, OSError) as error:
                print(f"Nothing was changed: {explain(error)}")
                return 1
            return 1 if folder.go(work) else 0
    except discs.Busy:
        print("An earlier run is still finishing. Try again in a minute.")
        return 1
    except KeyboardInterrupt:
        print("\nStopped safely. Run it again to carry on.")
        return 130


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="show what would happen, without changing anything")
    commands.add_parser("ready", help="get a folder's games ready to play").add_argument("system", choices=SYSTEMS)
    options = parser.parse_args(args)
    return show_status(root) if options.command == "status" else get_ready(options.system, root)


if __name__ == "__main__":
    raise SystemExit(main())
