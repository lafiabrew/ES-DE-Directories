"""Copy your library to a second drive, and check now and then that no file has gone bad.

Neither command ever replaces or deletes a game. The checksums are kept in .checksums.json, in your ROMs folder.
"""

import argparse
import time
import collections
import datetime
import json
import shutil
from pathlib import Path

from files import Busy, Keep, check_drive, only_one, place, read, sha1
from roms import count
from saves import folder_for
from sync import ready_games, unknown_folders
from systems import ROOT, SYSTEMS

RECORD = ".checksums.json"


class Record:
    """What each file's checksum was when it was first seen."""

    def __init__(self, root):
        self.path = root / RECORD
        data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.files, self.backup = data.get("files", {}), data.get("backup")
        self.finished = data.get("finished")  # When a backup last got everything across.
        self.round = data.get("round")  # A check that isn't finished: when it began, with which backup, and what's done.

    def save(self):
        temp = self.path.with_name(f"{RECORD}.part")
        temp.write_text(json.dumps({"backup": self.backup, "finished": self.finished, "round": self.round, "files": self.files}, indent=0), encoding="utf-8")
        temp.replace(self.path)

    def follow(self, files):
        """Keep what's known about a file that got another name. Renaming doesn't change its size or date, down to the nanosecond."""
        here = collections.defaultdict(list)
        for name, path in files.items():
            if name not in self.files and not name.startswith(("bios/", "saves/")):  # Those can share a size and an old date.
                stat = path.stat()
                here[name.split("/")[0], stat.st_size, stat.st_mtime_ns].append(name)
        gone = collections.defaultdict(list)
        for name, (size, modified, _) in self.files.items():
            if name not in files:
                gone[name.split("/")[0], size, modified].append(name)
        for key, old in gone.items():
            if len(old) == len(here[key]) == 1:
                self.files[here[key][0]] = self.files.pop(old[0])
                yield old[0], here[key][0]

    def carry_on(self, target):
        """The files that an unfinished check already found good, as {name: [size, date]}. Starts a new check if it's old, or was with another backup."""
        now = time.time()
        if target:  # Another drive can have the same letter.
            stat = target.stat()
            target = [str(target), stat.st_dev, stat.st_ino]
        if not self.round or self.round["backup"] != target or now - self.round["began"] > 7 * 24 * 3600:
            self.round = {"began": now, "backup": target, "done": {}}
        return self.round["done"]

    def check(self, name, path):
        """Read a file in full. Returns "new", "same", "changed" (saved again since) or "DAMAGED"."""
        stat, checksum = path.stat(), sha1(read(path)).hex()
        size, modified, known = self.files.get(name, (None, None, None))
        if checksum != known and (size, modified) == (stat.st_size, stat.st_mtime_ns):
            return "DAMAGED"
        self.files[name] = (stat.st_size, stat.st_mtime_ns, checksum)
        return "new" if known is None else "same" if checksum == known else "changed"


def library(root):
    """Everything worth keeping, as {name in the backup: path}."""
    files = {f"{name}/{path.name}": path for name in SYSTEMS for path in ready_games(name, root)}
    for label, folder in (("bios", root / "bios"), ("saves", folder_for(root))):
        files |= {f"{label}/{path.relative_to(folder).as_posix()}": path for path in sorted(folder.rglob("*")) if path.is_file() and ".part" not in str(path)}
    return files


def is_done(done, name, path):
    """Whether this check already read a file, and it wasn't saved again since."""
    stat = path.stat()
    return tuple(done.get(name, ())) == (stat.st_size, stat.st_mtime_ns)


def not_backed_up(files, target):
    """The names of files that the backup doesn't have, and of those that have another size there."""
    missing, different = [], []
    for name, path in files.items():
        try:
            if (target / name).stat().st_size != path.stat().st_size:
                different.append(name)
        except FileNotFoundError:
            missing.append(name)
    return missing, different


def back_up(root, record, to):
    if to:
        if not Path(to).is_dir():
            print(f"There's no {to}. Is the drive plugged in?")
            return 1
        chosen = str(Path(to).resolve() / f"{root.name} backup")
        if chosen != record.backup or not Path(chosen).is_dir():  # A new drive can have the old one's letter.
            record.backup, record.finished = chosen, None
    if not record.backup:
        print("Say where to, once: make backup TO=/mnt/d")
        return 1
    target = Path(record.backup)
    if not target.parent.is_dir():
        print(f"There's no {target.parent}. Is the drive plugged in?")
        return 1
    if record.finished and not to and not target.is_dir():
        print(f"The earlier backup isn't in {target} now. Is the drive connected? To start a new one there, use TO= again.")
        return 1
    try:
        check_drive(target if target.is_dir() else target.parent)
    except (Keep, OSError) as error:
        print(f"Nothing was copied: {error}")
        return 1
    print("".join(f"{line}\n" for line in unknown_folders(root)), end="")
    files = library(root)
    for _ in record.follow(files):  # So that a renamed game is still compared with its earlier checksum.
        pass
    missing = {name: path for name, path in files.items() if not (target / name).exists()}
    size = sum(path.stat().st_size for path in missing.values())
    print(f"{target}: {len(files) - len(missing)} already there, {len(missing)} to copy ({size / 1e9:.1f} GB)", flush=True)
    if size > shutil.disk_usage(target.parent).free - 2_000_000_000:
        print("That's more than fits there, so nothing was copied.")
        return 1
    record.save()
    problems = 0
    for number, (name, path) in enumerate(missing.items(), 1):
        try:
            if record.check(name, path) == "DAMAGED":
                raise Keep("damaged since it was last checked, so it isn't copied")
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            place(read(path), target / name, lambda copy, name=name: sha1(read(copy)).hex() == record.files[name][2])
            if not name.startswith(("bios/", "saves/")):
                print(f"  copied   {name}  ({number} of {len(missing)})", flush=True)
                record.save()
        except (Keep, OSError) as error:
            problems += 1
            print(f"  PROBLEM  {name}: {error}", flush=True)
    if not problems:
        record.finished = f"{datetime.datetime.now():%Y-%m-%d %H:%M}"
    record.save()
    differ = [name for name, path in files.items() if name not in missing and (target / name).stat().st_size != path.stat().st_size]
    for name in differ:
        print(f"  differs  {name}: the backup has another version, so it's left alone")
    print(f"Done: {count(len(missing) - problems, 'file')} copied and checked." + (f" {problems} failed." if problems else ""))
    return 1 if problems else 0


def check_health(root, record):
    files, damaged, new = library(root), 0, 0
    print(f"Reading {count(len(files), 'file')} in full. A big library takes a while.", flush=True)
    target = Path(record.backup) if record.backup else None
    if target and not target.is_dir():
        print(f"  The backup in {target} isn't there now, so only this copy is checked.")
        target = None
    for old, new_name in record.follow(files):
        print(f"  renamed  {old} to {new_name.split('/', 1)[1]}")
    done = record.carry_on(target)
    if skipped := sum(is_done(done, name, path) for name, path in files.items()):
        print(f"Carrying on with the last check, which found {count(skipped, 'file')} good.", flush=True)
    for number, (name, path) in enumerate(files.items(), 1):
        if is_done(done, name, path):
            continue
        verdict = record.check(name, path)
        new += verdict == "new"
        if verdict == "changed":
            print(f"  changed  {name}: saved again since the last check")
        copy = target / name if target else None
        copy_good = copy.exists() and sha1(read(copy)).hex() == record.files[name][2] if copy else None
        if verdict == "DAMAGED":
            damaged += 1
            print(f"  DAMAGED  {name}" + (f": the backup is still good, in {copy}" if copy_good else ""), flush=True)
        elif copy and copy.exists() and not copy_good:
            damaged += 1
            print(f"  DAMAGED  {copy}, or it's another version. This copy is good", flush=True)
        elif target is None or copy_good:  # A copy that couldn't be read has to be looked at again.
            done[name] = record.files[name][:2]
        if number % 50 == 0:
            record.save()
    record.save()
    gone = [name for name in record.files if name not in files]
    for name in gone:
        print(f"  gone     {name}: it was here at an earlier check")
        del record.files[name]
    record.round = None
    record.save()
    print(f"Done: {count(len(files) - new - skipped, 'file')} compared with an earlier check, {new} recorded for the next one. {damaged} damaged.")
    return 1 if damaged else 0


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("backup").add_argument("to", nargs="?", default="")
    commands.add_parser("health")
    options = parser.parse_args(args)
    try:
        with only_one(root / ".checksums.lock"):  # Both commands keep the same list of checksums.
            return run(options, root)
    except Busy:
        print("Another make backup or make health is still running. Try again when it's done.")
        return 1


def run(options, root):
    record = Record(root)
    try:
        return back_up(root, record, options.to) if options.command == "backup" else check_health(root, record)
    except KeyboardInterrupt:
        record.save()
        print("\nStopped safely. Run it again to carry on.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
