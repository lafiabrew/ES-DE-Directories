"""Copy ready games and BIOS files to an Android handheld over USB.

Run it through the Makefile: `make compare`, then `make sync`.
It only adds files to the handheld, and checks every copy there with a checksum.
"""

import argparse
import collections
import contextlib
import glob
import secrets
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

from files import read, sha1
from roms import count
from systems import ROOT, SYSTEMS

DEVICE = "/sdcard/ROMs"
BIOS = f"{DEVICE}/bios"
# WSL can't reach USB devices, so this uses adb on the Windows side.
WINGET = "/mnt/c/Users/*/AppData/Local/Microsoft/WinGet/Packages/Google.PlatformTools*/platform-tools/adb.exe"
BATCH = 500_000_000  # BIOS files travel together, in archives of about this many bytes.
TRIES = 3  # For each file. USB connections drop out now and then.
# Give the files of a batch their real names, and print the ones whose name is taken.
MOVE = """cd {temp}/files && find . -type f | while IFS= read -r file; do
  target={device}/${{file#./}}
  if [ -e "$target" ]; then echo "$file"; else mkdir -p "${{target%/*}}" && mv "$file" "$target" || echo "$file"; fi
done"""


class Problem(Exception):
    """A reason to stop, or to skip one file."""


class Handheld:
    def __init__(self):
        self.adb = shutil.which("adb") or shutil.which("adb.exe") or next(iter(glob.glob(WINGET)), None)
        if not self.adb:
            raise Problem("This needs adb. In PowerShell: winget install Google.PlatformTools")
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
        if self.shell(f"[ -d {DEVICE} ] && echo yes || true") != "yes":
            raise Problem(f"The handheld has no {DEVICE} folder.")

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

    def files(self, folder):
        """List a folder on the handheld, as {path below it: size}."""
        listing = self.shell(f"cd {shlex.quote(folder)} 2>/dev/null && find . -type f -printf '%s %P\\n' || true")
        return {path: int(size) for size, path in (line.split(" ", 1) for line in listing.splitlines() if " " in line)}

    def free(self):
        return int(self.shell(f"df -k {DEVICE} | tail -1").split()[3]) * 1024

    def checksum(self, path):
        return self.shell(f"sha1sum {shlex.quote(path)}").split(" ")[0]

    def clear_leftovers(self):
        """Remove what a run left behind when it was cut off."""
        self.shell(f"rm -rf {DEVICE}/.sync-*.part; find {DEVICE} -name '.sync-*.part' -type f -delete")

    def missing(self, job):
        """What's left to copy of a job that was cut off."""
        folder = BIOS if job[0][1].startswith(f"{BIOS}/") else job[0][1].rsplit("/", 1)[0]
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
        temp = f"{DEVICE}/.sync-{secrets.token_hex(8)}.part"
        sources = {target.removeprefix(f"{DEVICE}/"): source for source, target in files}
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
                if self.shell(MOVE.format(temp=temp, device=DEVICE)):
                    raise Problem("some of those names appeared on the handheld")
            finally:
                self.shell(f"rm -rf {temp}")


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


def other_name(handheld, source, folder, spare):
    """The name a game has on the handheld, if the same file is there under another one."""
    same_size = [path for path, size in spare.items() if size == source.stat().st_size]
    mine = checksum(source) if same_size else None
    return next((path for path in same_size if handheld.checksum(f"{folder}/{path}") == mine), None)


def plan(handheld, root):
    """Work out what the handheld is missing. Returns ([(source, target)], lines to print)."""
    copies, lines = [], []

    def compare(label, wanted, folder):
        """`wanted` holds (source, path below the folder)."""
        there = handheld.files(folder)
        sizes = {path.casefold(): size for path, size in there.items()}
        new = [(source, path) for source, path in wanted if path.casefold() not in sizes]
        different = [path for source, path in wanted if path.casefold() in sizes and sizes[path.casefold()] != source.stat().st_size]
        renamed = {}
        if folder != BIOS:
            names = {path.casefold() for _, path in wanted}
            spare = {path: size for path, size in there.items() if path.casefold() not in names}
            renamed = {path: twin for source, path in new if (twin := other_name(handheld, source, folder, spare))}
            new = [(source, path) for source, path in new if path not in renamed]
        size = sum(source.stat().st_size for source, _ in new)
        lines.append(f"{label}: {len(wanted) - len(new) - len(different)} already there" + (f", {len(new)} to copy ({size / 1e9:.1f} GB)" if new else ""))
        if folder != BIOS:  # There can be thousands of those.
            lines.extend(f"  copy     {path}" for _, path in new)
        lines.extend(f"  same     {path}: the handheld has it as {twin}" for path, twin in renamed.items())
        lines.extend(f"  differs  {path}: another version is on the handheld, so it's left alone" for path in different)
        copies.extend((source, f"{folder}/{path}") for source, path in new)

    if bios := sorted(path for path in (root / "bios").rglob("*") if path.is_file()):
        compare("bios", [(path, str(path.relative_to(root / "bios"))) for path in bios], BIOS)
    for name in SYSTEMS:
        if games := ready_games(name, root):
            compare(name, [(path, path.name) for path in games], f"{DEVICE}/{name}")
    return copies, lines


def split(copies):
    """Sort the copies into jobs: BIOS files in batches, and every game on its own."""
    jobs, batch, size = [], [], 0
    for source, target in copies:
        if not target.startswith(f"{BIOS}/"):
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
    jobs, tries = split(copies), collections.Counter()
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


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("compare", "sync"))
    command = parser.parse_args(args).command
    try:
        handheld = Handheld()
        copies, lines = plan(handheld, root)
        print("\n".join(lines) or "No games are ready to copy yet.", flush=True)
        size = sum(source.stat().st_size for source, _ in copies)
        if size > handheld.free() - 2_000_000_000:
            raise Problem(f"That's {size / 1e9:.0f} GB, more than fits on the handheld.")
        if command == "compare" or not copies:
            print(f"`make sync` would copy {count(len(copies), 'file')}." if copies else "The handheld has everything.")
            return 0
        handheld.clear_leftovers()
    except Problem as error:
        print(error)
        return 1
    try:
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
