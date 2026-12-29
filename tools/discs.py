"""Shrink discs to .chd files, and prove that each one still holds the identical disc."""

import fcntl
import re
import shutil
import subprocess
import zlib
from pathlib import Path

from archives import DAMAGED, matches
from files import CHUNK, Gap, Keep, place, read, sha1
from isos import disc_data, disc_length, second_layer

WORK = Path("/var/tmp/rom-tools")  # On the Linux drive: chdman is ten times slower on the Windows drive.
CD_SECTOR = 2352
IGNORED_IN_CUE = ("FLAGS", "REM", "CATALOG", "ISRC", "TITLE", "PERFORMER", "SONGWRITER")


class Busy(Exception):
    """An earlier run is still working."""


class Workspace:
    """An empty folder for one run at a time."""

    def __enter__(self):
        WORK.mkdir(parents=True, exist_ok=True)
        self.lock = open(WORK / "lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close()
            raise Busy from None
        self.folder = WORK / "files"
        self.empty()
        return self

    def __exit__(self, *_):
        shutil.rmtree(self.folder, ignore_errors=True)
        self.lock.close()

    def empty(self):
        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder.mkdir()

    def chdman(self, *arguments, says=""):
        """Run chdman. Returns True if it succeeded and said what it should."""
        size = sum(path.stat().st_size for path in self.folder.rglob("*") if path.is_file())
        try:
            # It holds the lock too. If this run is killed, the next one waits until chdman has stopped.
            # It normally does over 50 MB a second, and hangs on some broken files.
            result = subprocess.run(["chdman", *arguments], pass_fds=[self.lock.fileno()], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=120 + size / 1_000_000)
            return result.returncode == 0 and says.encode() in result.stdout
        except subprocess.TimeoutExpired:
            return False


def disc_type(system):
    return ".iso" if system.chd[0] == "createdvd" else ".cue"


def sort_contents(archive, system):
    """Split an archive's files into the ones to use and the others. Returns (games, others, whether to shrink)."""
    def pick(types):
        return [entry for entry in archive.entries if Path(entry.name).suffix.lower() in types]

    games, shrink = pick(system.games), False
    if not games and system.chd:
        games, shrink = pick((disc_type(system),)), True
    if not games:
        types = [*system.games, disc_type(system)] if system.chd else system.games
        raise Gap(f"no {' or '.join(types)} inside")
    # Windows ignores case, so Game.gba and game.GBA would be one file.
    if len({entry.name.casefold() for entry in games}) < len(games):
        raise Keep("two games inside have the same name")
    if not all(entry.size for entry in games):
        raise Keep("a game inside is empty")
    if shrink and disc_type(system) == ".cue":
        games += pick((".bin",))
    return games, [entry.name for entry in archive.entries if entry not in games], shrink


def cue_lines(text):
    """Go through a .cue, giving a kind and a value for each line. Raises Gap for one that these tools can't check."""
    for line in map(str.strip, text.splitlines()):
        if file := re.fullmatch(r'FILE "?(.+?)"? BINARY', line):
            yield "file", file[1].replace("\\", "/").rsplit("/", 1)[-1]
        elif track := re.fullmatch(r"TRACK \d+ (MODE[12]/2352|AUDIO)", line):
            yield "track", track[1]
        elif index := re.fullmatch(r"INDEX (0[01]) (\d+):(\d+):(\d+)", line):
            yield "index", tuple(map(int, index.groups()))
        elif line and not line.startswith(IGNORED_IN_CUE):
            raise Gap(f"its .cue has a line these tools can't check: {line}")


def read_cue(cue):
    """List the files and tracks of a CD, as (files, tracks). A track is its type and where its parts start."""
    files, tracks, start = [], [], 0
    for kind, value in cue_lines(cue.read_text(encoding="utf-8", errors="replace")):
        if kind == "file":
            if files:
                start += files[-1].stat().st_size // CD_SECTOR
            files.append(cue.with_name(value))
            if not files[-1].exists():
                raise Keep(f"its .cue needs {files[-1].name}, which isn't there")
            if files[-1].stat().st_size % CD_SECTOR:
                raise Keep(f"{DAMAGED}: {files[-1].name} ends part-way through a sector")
        elif kind == "track":
            tracks.append([value])
        elif tracks:
            number, minutes, seconds, frames = value
            tracks[-1].append((number, start + (minutes * 60 + seconds) * 75 + frames))
    if not files or not tracks:
        raise Keep(f"{DAMAGED}: its .cue lists no tracks")
    return files, tracks


def holds_disc(work, chd, disc):
    """Prove that a .chd holds exactly this disc."""
    if disc.suffix.lower() == ".iso":
        with open(chd, "rb") as file:
            header = file.read(84)
        # The header carries the checksum of the disc, and verify reads everything to confirm it.
        # Its exit code is no use: that's 0 even if the checksum is wrong.
        return header[64:84] == sha1(read(disc)) and work.chdman("verify", "-i", chd, says="Raw SHA1 verification successful")
    back = work.folder / "back" / "disc.cue"  # In a folder of its own, so it can't replace the disc it's compared with.
    shutil.rmtree(back.parent, ignore_errors=True)
    back.parent.mkdir()
    if not work.chdman("extractcd", "-i", chd, "-o", back, "-ob", back.with_suffix(".bin")):
        return False
    files, tracks = read_cue(disc)
    return tracks == read_cue(back)[1] and sha1(chunk for file in files for chunk in read(file)) == sha1(read(back.with_suffix(".bin")))


def shrink(work, disc, target, command, confirm):
    """Put a disc in place as a .chd, or prove that the one already there is the same.

    `disc` is a working copy. `confirm` compares it with the original once more, after the .chd was compared with it.
    """
    if disc.suffix.lower() == ".cue":
        read_cue(disc)  # Before chdman sees it, which hangs on a .cue without tracks.
    chd = work.folder / "made.chd"
    chd.unlink(missing_ok=True)
    if target.exists():
        shutil.copyfile(target, chd)
        if not holds_disc(work, chd, disc):
            raise Keep(f"clashes with a different {target.name}")
        confirm()
        return
    if not work.chdman(*command, "-i", disc, "-o", chd):
        raise Keep("chdman could not shrink it. Is the disk full?")
    checksum = sha1(read(chd))  # Before the proof, so that any later damage shows.
    if not holds_disc(work, chd, disc):
        raise Keep("the new .chd did not match")
    confirm()
    place(read(chd), target, lambda copy: sha1(read(copy)) == checksum)


def take_out(archive, entry, folder):
    """Extract one file into the workspace, and check it against the archive's own record."""
    size, checksum = 0, 0
    with archive.open(entry) as source, open(folder / entry.name, "xb") as output:
        while chunk := source.read(CHUNK):
            output.write(chunk)
            size, checksum = size + len(chunk), zlib.crc32(chunk, checksum)
    if (size, checksum) != (entry.size, entry.crc):
        raise Keep(DAMAGED)
    return folder / entry.name


def length_of(iso, system):
    """How much of an ISO to use: everything, or just the disc if its rips can have extra data."""
    size = iso.stat().st_size
    with open(iso, "rb") as file:
        try:
            length = disc_length(file, size)
            if not system.trim:
                length += second_layer(file, length, size)
        except ValueError as error:
            raise Keep(str(error)) from None
    return length if system.trim else max(length, size)


def disc_sha1(iso, system):
    with open(iso, "rb") as file:
        return sha1(disc_data(file, length_of(iso, system)))


def exact_copy(iso, target, system):
    """Copy the disc in an ISO."""
    length = length_of(iso, system)
    target.parent.mkdir(exist_ok=True)
    with open(iso, "rb") as source, open(target, "wb") as output:
        for chunk in disc_data(source, length):
            output.write(chunk)
    return target


def shrink_archive(work, archive, entries, folder, system):
    """Shrink every disc in an archive. Returns True if that used every byte of them."""
    work.empty()
    unpacked = {take_out(archive, entry, work.folder): entry for entry in entries}
    parts = {path: [path, *(read_cue(path)[0] if path.suffix.lower() == ".cue" else [])] for path in unpacked if path.suffix.lower() != ".bin"}
    if unused := set(unpacked).difference(*parts.values()):
        raise Keep(f"no .cue inside uses {min(unused).name}")
    complete = True
    for disc, files in parts.items():
        copy = disc
        if disc.suffix.lower() == ".iso" and length_of(disc, system) != disc.stat().st_size:
            copy, complete = exact_copy(disc, work.folder / "exact" / disc.name, system), False

        def confirm(disc=disc, copy=copy, files=files):
            if not all(matches(path, unpacked[path]) for path in files) or copy != disc and sha1(read(copy)) != disc_sha1(disc, system):
                raise Keep("the unpacked copy was damaged. Try again")

        shrink(work, copy, folder / f"{disc.stem}.chd", system.chd, confirm)
    return complete


def shrink_loose(work, iso, system):
    """Shrink an ISO of your own. It has no checksum to compare with, so it's read twice."""
    work.empty()
    disc = exact_copy(iso, work.folder / iso.name, system)

    def confirm():
        if disc_sha1(iso, system) != sha1(read(disc)):
            raise Keep("it changed during the run, or reading it twice gave two different results")

    shrink(work, disc, iso.with_suffix(".chd"), system.chd, confirm)
