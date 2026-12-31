"""Copy ready games and BIOS files to an Android handheld over USB, and games back from it.

Run it through the Makefile: `make compare`, then `make sync` or `make pull`.
It only adds files, on either side, and checks every copy with a checksum.
"""

import argparse
import collections
import contextlib
import fcntl
import fnmatch
import glob
import os
import re
import secrets
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

import discs
from bios import has_games
from files import Busy, Keep, check_drive, only_one, read, sha1
from roms import count
from systems import ROOT, SYSTEMS

DEVICE = "/sdcard/ROMs"
PLACE = ".handheld-folder.txt"  # In the ROMs folder. The microSD card to use instead, if you chose one.
# WSL can't reach USB devices, so this uses adb on the Windows side.
WINGET = "/mnt/c/Users/*/AppData/Local/Microsoft/WinGet/Packages/Google.PlatformTools*/platform-tools/adb.exe"
BATCH = 500_000_000  # BIOS files travel together, in archives of about this many bytes.
LEFT_OUT = ".not-synced.txt"  # What `make space` was told to leave off the handheld.
WAIT = 3600  # Seconds that `make auto` waits for another copy to the handheld.
TRIES = 3  # For each file. USB connections drop out now and then.
# Give the files of a batch their real names, and print the ones whose name is taken.
MOVE = """cd {temp}/files && find . -type f | while IFS= read -r file; do
  target={device}/${{file#./}}
  if [ -e "$target" ]; then echo "$file"; else mkdir -p "${{target%/*}}" && mv "$file" "$target" || echo "$file"; fi
done"""


class Problem(Exception):
    """A reason to stop, or to skip one file."""


class Handheld:
    def __init__(self, device=DEVICE):
        """`device` is the ROMs folder on the handheld. With None, any handheld will do."""
        self.device, self.bios = device, f"{device}/bios"
        self.adb = shutil.which("adb") or shutil.which("adb.exe") or next(iter(glob.glob(WINGET)), None)
        if not self.adb:
            raise Problem("This needs adb. " + ("In PowerShell: winget install Google.PlatformTools" if shutil.which("powershell.exe") else "Run make setup"))
        self.check()

    def check(self):
        """Stop with advice unless one handheld is connected and ready."""
        devices = [line.split("\t") for line in self.run("devices").splitlines() if "\t" in line]
        if not devices:
            raise Problem("No handheld found. Plug it in and turn on USB debugging, under Developer options.")
        if len(devices) > 1:
            raise Problem("More than one Android device is plugged in. Leave only the handheld.")
        if devices[0][1] != "device":
            raise Problem('The handheld is waiting for you: tap Allow on its "Allow USB debugging?" question.')
        if self.device and self.shell(f"[ -d {self.device} ] && echo yes || true") != "yes":
            raise Problem(f"The handheld has no {self.device} folder." + ("" if self.device == DEVICE else
                          " Is the microSD card in it? To use the handheld's own storage again: make sync CARD=0"))

    def reconnect(self):
        """Wait half a minute for a handheld that dropped out. Stop with advice if it doesn't come back."""
        for _ in range(6):
            with contextlib.suppress(Problem):
                return self.check()
            time.sleep(5)
        self.check()

    def run(self, *arguments):
        result = subprocess.run([self.adb, *arguments], stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace")
        if result.returncode:
            raise Problem(" ".join((result.stderr or result.stdout).split())[:200] or "adb failed")
        return result.stdout.replace("\r", "")

    def shell(self, command):
        return self.run("shell", command).strip()

    def push(self, source, target):
        self.run("push", windows_path(source) if self.adb.endswith(".exe") else str(source), target)

    def pull(self, source, target):
        self.run("pull", source, windows_path(target) if self.adb.endswith(".exe") else str(target))

    def files(self, folder):
        """List a folder on the handheld, as {path below it: size}."""
        listing = self.shell(f"cd {shlex.quote(folder)} 2>/dev/null && find . -type f -printf '%s %P\\n' || true")
        return {path: int(size) for size, path in (line.split(" ", 1) for line in listing.splitlines() if " " in line)}

    def free(self):
        return int(self.shell(f"df -k {self.device} | tail -1").split()[3]) * 1024

    def checksum(self, path):
        return self.shell(f"sha1sum {shlex.quote(path)}").split(" ")[0]

    def clear_leftovers(self):
        """Remove what a run left behind when it was cut off."""
        self.shell(f"rm -rf {self.device}/.sync-*.part; find {self.device} -name '.sync-*.part' -type f -delete")

    def missing(self, job):
        """What's left to copy of a job that was cut off."""
        folder = self.bios if job[0][1].startswith(f"{self.bios}/") else job[0][1].rsplit("/", 1)[0]
        there = self.files(folder)
        return [(source, target) for source, target in job if target.removeprefix(f"{folder}/") not in there]

    def add(self, source, target):
        """Copy a file over. It only gets its real name once its checksum matches."""
        folder = target.rsplit("/", 1)[0]
        temp = f"{folder}/.sync-{secrets.token_hex(8)}.part"
        self.shell(f"mkdir -p {shlex.quote(folder)}")
        try:
            self.push(source, temp)
            if self.checksum(temp) != checksum(source):
                raise Problem("the copy did not match")
            name = shlex.quote(target)
            if self.shell(f"[ -e {name} ] && echo taken || mv {shlex.quote(temp)} {name}"):
                raise Problem("a file with that name appeared on the handheld")
        finally:
            self.shell(f"rm -f {shlex.quote(temp)}")

    def add_batch(self, files):
        """Copy many small files as one archive. None gets its real name unless all their checksums match."""
        temp = f"{self.device}/.sync-{secrets.token_hex(8)}.part"
        sources = {target.removeprefix(f"{self.device}/"): source for source, target in files}
        with tempfile.TemporaryDirectory(dir="/var/tmp") as folder:
            packed = Path(folder, "files.tar")
            with tarfile.open(packed, "w", format=tarfile.GNU_FORMAT) as archive:
                for name, source in sources.items():
                    archive.add(source, name)
            try:
                self.shell(f"mkdir -p {temp}/files")
                self.push(packed, f"{temp}/files.tar")
                self.shell(f"tar -xmf {temp}/files.tar -C {temp}/files && rm {temp}/files.tar")
                sums = self.shell(f"cd {temp}/files && find . -type f -exec sha1sum {{}} +")
                arrived = {line[44:]: line[:40] for line in sums.splitlines()}  # "<checksum>  ./<name>"
                if arrived != {name: checksum(source) for name, source in sources.items()}:
                    raise Problem("the copies did not match")
                if self.shell(MOVE.format(temp=temp, device=self.device)):
                    raise Problem("some of those names appeared on the handheld")
            finally:
                self.shell(f"rm -rf {temp}")


def chosen(root):
    """The ROMs folder on the handheld that you chose, on its own storage or on a microSD card."""
    path = root / PLACE
    place = path.read_text(encoding="utf-8").strip() if path.exists() else DEVICE
    if place != DEVICE and not re.fullmatch(r"/storage/[\w-]+/ROMs", place):
        raise Problem(f"{PLACE} doesn't name a microSD card. To choose again: make sync CARD=1")
    return place


def tidy(root):
    """Remove unfinished copies from the place used so far, because later runs only look in the new one."""
    try:
        Handheld(chosen(root)).clear_leftovers()
    except (Problem, OSError, subprocess.SubprocessError):
        pass  # It isn't connected now, or it has no ROMs folder.


def choose_card(root, card):
    """Remember where to copy to: 0 for the handheld's own storage, 1 for its only card, or the name of a card."""
    if card == "0":
        tidy(root)
        (root / PLACE).unlink(missing_ok=True)
        return
    names = Handheld(None).shell('for d in /storage/*-*; do [ -d "$d" ] && echo "${d##*/}"; done; true').splitlines()
    if not names:
        raise Problem("The handheld shows no microSD card.")
    if card == "1" and len(names) > 1:
        raise Problem(f"There's more than one card or drive. Choose one, such as: make sync CARD={names[0]}\nThey are: {', '.join(names)}")
    name = names[0] if card == "1" else card
    if name not in names:
        raise Problem(f"There's no card called {card}. The handheld shows: {', '.join(names)}")
    place = f"/storage/{name}/ROMs"
    Handheld(place)  # Stops here if the card has no ROMs folder.
    tidy(root)
    temp = root / f"{PLACE}.part"
    temp.write_text(f"{place}\n", encoding="utf-8")
    temp.replace(root / PLACE)


def checksum(path):
    return sha1(read(path)).hex()


def windows_path(path):
    folder = subprocess.run(["wslpath", "-w", path.parent], capture_output=True, text=True, check=True).stdout.strip()
    return f"{folder}\\{path.name}"


def ready_games(name, root):
    folder = root / name
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.is_file() and path.name.lower().endswith((*SYSTEMS[name].games, ".m3u")))


def unknown_folders(root):
    """Name the folders with games that these tools don't handle, as lines to print."""
    names, unreadable = [], []
    for folder in sorted(root.iterdir()):
        try:
            if folder.name not in SYSTEMS and (folder / "systeminfo.txt").exists() and has_games(folder):
                names.append(folder.name)
        except OSError:  # This is only a notice, so it never stops the copying.
            unreadable.append(folder.name)
    lines = [f"Skipped, because these tools don't handle {'it' if len(names) == 1 else 'them'} yet: {', '.join(names)}"] if names else []
    return lines + ([f"Couldn't look in: {', '.join(unreadable)}"] if unreadable else [])


def left_out(root):
    path = root / LEFT_OUT
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def is_left_out(name, path, patterns):
    """Whether a game matches a line such as `xbox`, `ps2/Burnout*` or `ps2/Burnout (USA).chd`."""
    game = f"{name}/{path.name}".casefold()
    return any(line in (name, game) or fnmatch.fnmatchcase(game, line) for line in map(str.casefold, patterns))


def other_name(handheld, source, folder, spare):
    """The name a game has on the handheld, if the same file is there under another one."""
    same_size = [path for path, size in spare.items() if size == source.stat().st_size]
    mine = checksum(source) if same_size else None
    return next((path for path in same_size if handheld.checksum(f"{folder}/{path}") == mine), None)


def plan(handheld, root):
    """Work out what the handheld is missing. Returns ([(source, target)], lines to print)."""
    copies, lines, skip = [], [], left_out(root)

    def compare(label, wanted, folder):
        """`wanted` holds (source, path below the folder)."""
        there = handheld.files(folder)
        sizes = {path.casefold(): size for path, size in there.items()}
        new = [(source, path) for source, path in wanted if path.casefold() not in sizes]
        different = [path for source, path in wanted if path.casefold() in sizes and sizes[path.casefold()] != source.stat().st_size]
        renamed = {}
        if folder != handheld.bios:
            names = {path.casefold() for _, path in wanted}
            spare = {path: size for path, size in there.items() if path.casefold() not in names}
            renamed = {path: twin for source, path in new if (twin := other_name(handheld, source, folder, spare))}
            new = [(source, path) for source, path in new if path not in renamed]
        size = sum(source.stat().st_size for source, _ in new)
        lines.append(f"{label}: {len(wanted) - len(new) - len(different)} already there" + (f", {len(new)} to copy ({size / 1e9:.1f} GB)" if new else ""))
        if folder != handheld.bios:  # There can be thousands of those.
            lines.extend(f"  copy     {path}" for _, path in new)
        lines.extend(f"  same     {path}: the handheld has it as {twin}" for path, twin in renamed.items())
        lines.extend(f"  differs  {path}: another version is on the handheld, so it's left alone" for path in different)
        copies.extend((source, f"{folder}/{path}") for source, path in new)

    if bios := sorted(path for path in (root / "bios").rglob("*") if path.is_file()):
        compare("bios", [(path, str(path.relative_to(root / "bios"))) for path in bios], handheld.bios)
    for name in SYSTEMS:
        if games := [path for path in ready_games(name, root) if not is_left_out(name, path, skip)]:
            compare(name, [(path, path.name) for path in games], f"{handheld.device}/{name}")
    return copies, lines


def split(copies, bios):
    """Sort the copies into jobs: BIOS files in batches, and every game on its own."""
    jobs, batch, size = [], [], 0
    for source, target in copies:
        if not target.startswith(f"{bios}/"):
            jobs.append([(source, target)])
            continue
        batch.append((source, target))
        size += source.stat().st_size
        if size >= BATCH:
            jobs.append(batch)
            batch, size = [], 0
    return ([batch] if batch else []) + jobs


def copy(handheld, copies):
    """Do all the copying. Returns how many files made it, and how many didn't."""
    done = failed = 0
    jobs, tries = split(copies, handheld.bios), collections.Counter()
    for job in jobs:  # It grows when something has to be tried again.
        what = job[0][0].name if len(job) == 1 else f"{len(job)} BIOS files"
        try:
            handheld.add(*job[0]) if len(job) == 1 else handheld.add_batch(job)
            done += len(job)
            print(f"  copied   {what}  ({done} of {len(copies)})", flush=True)
            continue
        except (Problem, OSError) as error:
            reason = error
        handheld.reconnect()
        left = handheld.missing(job)
        done += len(job) - len(left)
        if not left:
            continue
        tries[len(left), left[0]] += 1
        if tries[len(left), left[0]] < TRIES:
            print(f"  again    {what}: {reason}", flush=True)
            jobs.append(left)
        elif len(left) > 1:
            print(f"  again    {what}, one by one: {reason}", flush=True)
            jobs.extend([pair] for pair in left)
        else:
            failed += 1
            print(f"  PROBLEM  {what}: {reason}", flush=True)
    return done, failed


def plan_pull(handheld, root):
    """Work out which games are only on the handheld. Returns ([(source, target, size)], lines to print)."""
    copies, lines = [], []
    for name, system in SYSTEMS.items():
        folder = f"{handheld.device}/{name}"
        there = {path: size for path, size in handheld.files(folder).items()
                 if "/" not in path and not path.startswith(".") and path.lower().endswith((*system.games, ".m3u"))}
        here = {path.name.casefold(): path for path in ready_games(name, root)}
        names = {path.casefold() for path in there}
        spare = [path for key, path in here.items() if key not in names]
        new, twins = [], []
        for path, size in sorted(there.items()):
            if path.casefold() in here:
                continue
            same_size = [mine for mine in spare if mine.stat().st_size == size]
            theirs = handheld.checksum(f"{folder}/{path}") if same_size else None
            twin = next((mine for mine in same_size if checksum(mine) == theirs), None)
            if twin:
                twins.append(f"  same     {path}: it's here as {twin.name}")
            else:
                new.append((f"{folder}/{path}", root / name / path, size))
        if new:
            lines.append(f"{name}: {len(new)} only on the handheld ({sum(size for *_, size in new) / 1e9:.1f} GB)")
            lines.extend(f"  pull     {target.name}" for _, target, _ in new)
        lines.extend(twins)
        copies.extend(new)
    return copies, lines


def fetch(handheld, source, target):
    """Copy one game here. It only gets its real name once its checksum matches."""
    target.parent.mkdir(exist_ok=True)
    temp = target.with_name(f".pull-{secrets.token_hex(8)}.part")
    try:
        wanted = handheld.checksum(source)
        handheld.pull(source, temp)
        if checksum(temp) != wanted:
            raise Problem("the copy did not match")
        try:
            os.link(temp, target)  # Unlike a rename, this can't replace a file.
        except FileExistsError:
            raise Problem("a file with that name appeared here") from None
    finally:
        temp.unlink(missing_ok=True)


@contextlib.contextmanager
def only_pull(root):
    """Allow one pull at a time, and remove what an earlier one left behind when it was cut off."""
    with open(root / ".pull.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("Another `make pull` is still running.") from None
        for name in SYSTEMS:
            for leftover in (root / name).glob(".pull-*.part"):
                leftover.unlink()
        yield


def pull(handheld, copies):
    """Copy games here. Returns how many made it, and how many didn't."""
    done = failed = 0
    for source, target, _ in copies:
        for attempt in range(1, TRIES + 1):
            try:
                fetch(handheld, source, target)
                done += 1
                print(f"  copied   {target.name}  ({done} of {len(copies)})", flush=True)
                break
            except (Problem, OSError) as error:
                last = attempt == TRIES or target.exists()
                print(f"  {'PROBLEM' if last else 'again  '}  {target.name}: {error}", flush=True)
                handheld.reconnect()
                if last:
                    failed += 1
                    break
    return done, failed


def handheld_lock(wait=0):
    """For whatever copies to the handheld. A second run would remove the first one's unfinished file."""
    return only_one(discs.WORK / "handheld.lock", wait)


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("compare", "sync", "pull"))
    parser.add_argument("--wait", action="store_true", help="wait for another copy to the handheld to finish")
    parser.add_argument("--card", default="", help="1 for the microSD card, 0 for the handheld's own storage")
    options = parser.parse_args(args)
    command = options.command
    if options.card and command != "sync":
        print(f"make {command} uses the place that make sync last used. To change that: make sync CARD={options.card}")
        return 1
    try:
        with handheld_lock(WAIT if options.wait else 0) if command == "sync" else contextlib.nullcontext():
            if options.card:
                choose_card(root, options.card)
            return run(command, root)
    except Problem as error:
        print(error)
        return 1
    except Busy:
        print("Something else is copying to the handheld, such as make auto. Try again when it's done.")
        return 1
    except KeyboardInterrupt:  # While waiting, or before the first copy.
        print("\nStopped safely. Run it again to carry on.")
        return 130


def run(command, root):
    try:
        handheld = Handheld(chosen(root))
        if handheld.device != DEVICE:
            print(f"Using the microSD card: {handheld.device}")
        if command == "pull":
            copies, lines = plan_pull(handheld, root)
            print("\n".join(lines) or "Every game on the handheld is here too.", flush=True)
            size = sum(size for *_, size in copies)
            if size > shutil.disk_usage(root).free - 2_000_000_000:
                raise Problem(f"That's {size / 1e9:.0f} GB, more than fits here.")
            if not copies:
                return 0
            check_drive(root)
        else:
            copies, lines = plan(handheld, root)
            print("\n".join(lines) or "No games are ready to copy yet.", flush=True)
            print("".join(f"{line}\n" for line in unknown_folders(root)), end="", flush=True)
            size = sum(source.stat().st_size for source, _ in copies)
            if size > handheld.free() - 2_000_000_000:
                raise Problem(f"That's {size / 1e9:.0f} GB, more than fits on the handheld.")
            if command == "compare" or not copies:
                print(f"`make sync` would copy {count(len(copies), 'file')}." if copies else "The handheld has everything.")
                if command == "compare" and (extra := plan_pull(handheld, root)[0]):
                    print(f"`make pull` would copy {count(len(extra), 'game')} here that {'is' if len(extra) == 1 else 'are'} only on the handheld ({sum(size for *_, size in extra) / 1e9:.1f} GB).")
                return 0
            handheld.clear_leftovers()
    except (Problem, Keep) as error:
        print(error)
        return 1
    try:
        if command == "pull":
            with only_pull(root):
                done, failed = pull(handheld, copies)
        else:
            done, failed = copy(handheld, copies)
    except Problem as error:
        print(f"{error} Then run it again to carry on.")
        return 1
    except KeyboardInterrupt:
        print("\nStopped safely. Run it again to carry on.")
        return 130
    print(f"Done: {count(done, 'file')} copied and checked." + (f" {failed} failed." if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
