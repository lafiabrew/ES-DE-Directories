"""Shrink discs to .chd or .rvz files, and prove that each one still holds the identical disc."""

import fcntl
import re
import shutil
import subprocess
import zlib
from pathlib import Path

from archives import DAMAGED, matches
from files import CHUNK, Busy, Gap, Keep, place, read, sha1
from isos import disc_data, disc_length, second_layer

WORK = Path("/var/tmp/rom-tools")  # On the Linux drive: chdman is ten times slower on the Windows drive.
NOD_CACHE = Path.home() / ".cache" / "rom-nodtool"
CD_SECTOR = 2352
IGNORED_IN_CUE = ("FLAGS", "REM", "CATALOG", "ISRC", "TITLE", "PERFORMER", "SONGWRITER")


GC_SIZES, WII_SIZES = (1_459_978_240,), (4_699_979_776, 8_511_160_320)


def program(name):
    """Find a program. Ubuntu keeps Dolphin's with the games, which isn't always searched."""
    return shutil.which(name) or shutil.which(name, path="/usr/games")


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
        return self.run("chdman", *arguments, says=says)

    def dolphin(self, command, *arguments, says=""):
        return self.run(program("dolphin-tool") or "dolphin-tool", command, "-u", self.folder / "dolphin", *arguments, says=says)

    def run(self, *command, says):
        """Run a program. Returns True if it succeeded and said what it should."""
        size = sum(path.stat().st_size for path in self.folder.rglob("*") if path.is_file())
        try:
            # It holds the lock too. If this run is killed, the next one waits until chdman has stopped.
            # It normally does over 50 MB a second, and hangs on some broken files.
            result = subprocess.run(command, pass_fds=[self.lock.fileno()], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=120 + size / 1_000_000)
            return result.returncode == 0 and says.encode() in result.stdout
        except subprocess.TimeoutExpired:
            return False


def disc_types(system):
    """The kinds of disc a system has: .iso, .cue for CDs, or both. GameCube and Wii discs can also be a .ciso."""
    if system.rvz:
        return (".iso", ".ciso")
    if system.chd[0] == "createdvd":
        return (".iso", ".cue") if system.cds else (".iso",)
    return (".cue",)


def sort_contents(archive, system):
    """Split an archive's files into the ones to use and the others. Returns (games, others, whether to shrink)."""
    def pick(types):
        return [entry for entry in archive.entries if Path(entry.name).suffix.lower() in types]

    games, shrink = pick(system.games), False
    if not games and system.shrunk:
        games, shrink = pick(disc_types(system)), True
        # A full disc is better than one that has to be rebuilt.
        games = [entry for entry in games if not entry.name.lower().endswith(".ciso")] or games
    if not games:
        types = [*system.games, *disc_types(system)] if system.shrunk else system.games
        raise Gap(f"no {' or '.join(types)} inside")
    # Windows ignores case, so Game.gba and game.GBA would be one file.
    if len({entry.name.casefold() for entry in games}) < len(games):
        raise Keep("two games inside have the same name")
    if not all(entry.size for entry in games):
        raise Keep("a game inside is empty")
    if shrink and any(entry.name.lower().endswith(".cue") for entry in games):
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
    """Prove that a .chd or .rvz holds exactly this disc."""
    if chd.suffix == ".rvz":
        return work.dolphin("verify", "-i", chd, "-a", "sha1", says=sha1(read(disc)).hex())
    if disc.suffix.lower() == ".iso":
        with open(chd, "rb") as file:
            header = file.read(84)
        # The header carries the checksum of the disc, and verify reads everything to confirm it.
        # Its exit code is no use: that's 0 even if the checksum is wrong.
        return header[64:84] == sha1(read(disc)) and work.chdman("verify", "-i", chd, says="Raw SHA1 verification successful")
    back = work.folder / "back" / "disc.cue"  # In a folder of its own, so it can't replace the disc it's compared with.
    shutil.rmtree(back.parent, ignore_errors=True)
    back.parent.mkdir()
    # One file per track, because chdman can't put a Dreamcast disc back into a single one.
    if not work.chdman("extractcd", "-i", chd, "-o", back, "-ob", back.with_name("disc (Track %t).bin"), "-sb"):
        return False
    files, tracks = read_cue(disc)
    files_back, tracks_back = read_cue(back)
    return tracks == tracks_back and sha1(chunk for file in files for chunk in read(file)) == sha1(chunk for file in files_back for chunk in read(file))


def shrink(work, disc, target, system, confirm):
    """Put a disc in place as a .chd or .rvz, or prove that the one already there is the same.

    `disc` is a working copy. `confirm` compares it with the original once more, after the .chd was compared with it.
    """
    if disc.suffix.lower() == ".cue":
        read_cue(disc)  # Before chdman sees it, which hangs on a .cue without tracks.
    chd = work.folder / f"made{target.suffix}"
    chd.unlink(missing_ok=True)
    if target.exists():
        shutil.copyfile(target, chd)
        if not holds_disc(work, chd, disc):
            raise Keep(f"clashes with a different {target.name}")
        confirm()
        return
    if system.rvz:
        made = work.dolphin("convert", "-i", disc, "-o", chd, "-f", "rvz", "-b", "131072", "-c", "zstd", "-l", "5")
    else:
        made = work.chdman(*(("createcd",) if disc.suffix.lower() == ".cue" else system.chd), "-i", disc, "-o", chd)
    if not made:
        raise Keep(f"{'dolphin-tool' if system.rvz else 'chdman'} could not shrink it. Is the disk full?")
    checksum = sha1(read(chd))  # Before the proof, so that any later damage shows.
    if not holds_disc(work, chd, disc):
        raise Keep(f"the new {target.suffix} did not match")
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
        if system.rvz:
            header = file.read(32)
            sizes = GC_SIZES if header[28:] == bytes.fromhex("c2339f3d") else WII_SIZES if header[24:28] == bytes.fromhex("5d1c9ea3") else ()
            if not sizes:
                raise Keep("not a GameCube or Wii disc")
            if size not in sizes:
                raise Keep("not a full-size disc. It's unfinished, or something was left out of it")
            return size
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
    if any(entry.name.lower().endswith(".ciso") for entry in entries):
        import nod  # Here, because it needs modules that need this one.
        nod.get_ready(system, NOD_CACHE)
    unpacked = {take_out(archive, entry, work.folder): entry for entry in entries}
    parts = {path: [path, *(read_cue(path)[0] if path.suffix.lower() == ".cue" else [])] for path in unpacked if path.suffix.lower() != ".bin"}
    if unused := set(unpacked).difference(*parts.values()):
        raise Keep(f"no .cue inside uses {min(unused).name}")
    complete = True
    for disc, files in parts.items():
        copy, official = disc, None
        if disc.suffix.lower() == ".ciso":
            copy, official = nod.full_disc(work, disc, system, NOD_CACHE)
            length_of(copy, system)
        elif disc.suffix.lower() == ".iso" and length_of(disc, system) != disc.stat().st_size:
            copy, complete = exact_copy(disc, work.folder / "exact" / disc.name, system), False

        def confirm(disc=disc, copy=copy, files=files, official=official):
            if not all(matches(path, unpacked[path]) for path in files) or copy != disc and sha1(read(copy)) != (official or disc_sha1(disc, system)):
                raise Keep("the unpacked copy was damaged. Try again")

        shrink(work, copy, folder / f"{disc.stem}{system.shrunk}", system, confirm)
        if official:
            copy.unlink()  # It's big, and there may be more discs.
    return complete


def shrink_loose(work, iso, system):
    """Shrink an ISO of your own. It has no checksum to compare with, so it's read twice."""
    work.empty()
    disc = exact_copy(iso, work.folder / iso.name, system)

    def confirm():
        if disc_sha1(iso, system) != sha1(read(disc)):
            raise Keep("it changed during the run, or reading it twice gave two different results")

    shrink(work, disc, iso.with_suffix(system.shrunk), system, confirm)
