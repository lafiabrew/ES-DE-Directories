"""Find each game's official name from its contents, and rename the ones that are certain.

Run it through the Makefile: `make names`, then `make rename`.
The names come from the No-Intro and Redump lists, as collected by libretro.
Systems and their lists are in systems.py. READERS, below, says how to read each type of game.
"""

import argparse
import collections
import hashlib
import http.client
import itertools
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import database
from discs import program
from isos import SECTOR, disc_data, disc_length
from roms import count
from systems import ROOT, SYSTEMS

SOURCE = "https://raw.githubusercontent.com/libretro/libretro-database/master/metadat/"
HISTORY = ".renames.jsonl"  # In the ROMs folder.
CACHE = Path.home() / ".cache" / "rom-names"
N64_ORDERS = {b"\x37\x80\x40\x12": (1, 0, 3, 2), b"\x40\x12\x37\x80": (3, 2, 1, 0)}  # How a game starts, and where each byte belongs.
BLOCK = 16 * 2352  # A .pbp stores a PSX disc as compressed runs of 16 raw sectors.


class Problem(Exception):
    """A reason to leave a game alone."""


def explain(error):
    """Say what went wrong, in plain words if possible."""
    if isinstance(error, PermissionError):
        return "permission denied. Is another program using it?"
    if isinstance(error, (struct.error, zlib.error, LookupError)):
        return "unfinished or corrupt"
    return getattr(error, "strerror", None) or str(error) or type(error).__name__


# The official names


def download(path, saved):
    """Get a list. This only replaces the saved copy once the new one is known to be good, and is all on disk."""
    with urllib.request.urlopen(SOURCE + urllib.parse.quote(path), timeout=60) as response:
        data = response.read()
    if b"\ngame (" not in data:
        raise Problem("the download isn't a list of games")
    CACHE.mkdir(parents=True, exist_ok=True)
    temp = saved.with_suffix(".part")
    temp.write_bytes(data)
    temp.replace(saved)


def fetch(path):
    """Read a list, downloading it if there's no copy from the last 30 days. If that fails, an older copy will do."""
    saved = CACHE / path.rsplit("/", 1)[-1]
    if not saved.exists() or time.time() - saved.stat().st_mtime > 30 * 24 * 3600:
        try:
            download(path, saved)
        except (OSError, http.client.HTTPException, Problem):
            if not saved.exists():
                raise
    return saved.read_text(encoding="utf-8", errors="replace")


class Official:
    """The official names for one system, by checksum and by game ID."""

    def __init__(self, system):
        self.names = set()  # Even the ones that are skipped below, because they show which discs exist.
        self.by_sha1, self.by_id = {}, collections.defaultdict(list)
        self.every = collections.defaultdict(set)  # All the names that share a checksum.
        for path in SYSTEMS[system].lists:
            for game in fetch(path).split("\ngame (")[1:]:
                name = re.search(r'name "(.+?)"', game)[1]
                self.names.add(name)
                if re.search(r'[<>:"/\\|?*]', name):  # Not safe as a file name.
                    continue
                ids = {"".join(parts) for parts in re.findall(r"([A-Z]{4})-?(\d{5})", game)}
                for size, sha1 in re.findall(r"size (\d+).*? sha1 ([0-9A-Fa-f]{40})", game):
                    if int(size) == 0:  # Its contents aren't known. It would match any empty file.
                        continue
                    self.by_sha1.setdefault(sha1.lower(), name)
                    self.every[sha1.lower()].add(name)
                    for game_id in ids:
                        self.by_id[game_id].append((name, int(size), sha1.lower()))

    def likely(self, game_ids):
        """The names that go with some game IDs, whatever the contents."""
        return sorted({name for game_id in game_ids for name, _, _ in self.by_id.get(game_id, [])})


# Reading games. Each reader returns the certain name, if there is one, and the likely names.


def read_whole_file(path, official):
    with open(path, "rb") as file:
        certain = official.by_sha1.get(hashlib.file_digest(file, "sha1").hexdigest())
        if not certain and path.suffix.lower() == ".iso":
            disc_length(file, path.stat().st_size)  # Raises an error if this isn't a whole disc.
    return certain, []


def read_cartridge(path, official):
    """The same game can have a header from an old copying device, or its bytes in another order. The lists don't always have that form."""
    data = path.read_bytes()
    forms = [data]
    if path.suffix.lower() in (".sfc", ".smc") and len(data) % 1024 == 512:
        forms.append(data[512:])
    if data[:4] == b"NES\x1a":
        forms.append(data[16:])
    if (order := N64_ORDERS.get(data[:4])) and len(data) % 4 == 0:
        turned = bytearray(len(data))
        for to, origin in enumerate(order):
            turned[to::4] = data[origin::4]
        forms.append(turned)
    return next((name for form in forms if (name := official.by_sha1.get(hashlib.sha1(form).hexdigest()))), None), []


def read_rvz(path, official):
    """Dolphin's own tool gives the checksum of the disc that's inside."""
    with tempfile.TemporaryDirectory(dir="/var/tmp") as scratch:
        said = run_tool("dolphin-tool", "verify", "-u", scratch, "-i", path, "-a", "sha1")
    found = re.findall(r"\b[0-9a-f]{40}\b", said.lower())
    if len(found) != 1:
        raise Problem("dolphin-tool gave no checksum for it")
    return official.by_sha1.get(found[0]), []


def run_tool(name, *arguments):
    try:
        result = subprocess.run([program(name) or name, *arguments], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=1800)
    except subprocess.TimeoutExpired:
        raise Problem(f"{name} took too long") from None
    if result.returncode:
        raise Problem(f"{name} can't read it. It may be unfinished or corrupt")
    return result.stdout


def read_xbox_iso(path, official):
    """Only a complete disc is in the lists. Emulators also take one without the part for DVD players, which can't be recognised."""
    with open(path, "rb") as file:
        certain = official.by_sha1.get(hashlib.file_digest(file, "sha1").hexdigest())
        if not certain and not any(file.seek(start + 32 * SECTOR) and file.read(20) == b"MICROSOFT*XBOX*MEDIA" for start in (0, 0x18300000)):
            raise Problem("not an Xbox disc")
    return certain, []


def read_from_disc(sector, name):
    """Read the start of a file in a disc's main folder. `sector` returns one sector by its number."""
    main = sector(16)
    if main[1:6] != b"CD001":
        raise Problem("not a disc image")
    first, size = (int.from_bytes(main[at:at + 4], "little") for at in (158, 166))
    folder = b"".join(sector(first + i) for i in range(min(-(-size // SECTOR), 64)))
    at = folder.find(name)
    return sector(int.from_bytes(folder[at - 31:at - 27], "little")) if at > 0 else b""


def read_psp_iso(path, official):
    with open(path, "rb") as file:
        def sector(number):
            file.seek(number * SECTOR)
            return file.read(SECTOR)

        length, checksum = disc_length(file, path.stat().st_size), hashlib.sha1()
        for data in disc_data(file, length):
            checksum.update(data)
        game_id = read_from_disc(sector, b"UMD_DATA.BIN")[:10].decode("latin1").replace("-", "")
    return official.by_sha1.get(checksum.hexdigest()), official.likely([game_id])


def read_dvd_chd(path, official):
    with open(path, "rb") as file:
        header = file.read(84)
    if header[:8] != b"MComprHD" or header[12:16] != b"\0\0\0\5":
        raise Problem("not a kind of .chd this can read")
    # The header says where to find a map and metadata. In a half-copied file, those are missing.
    if path.stat().st_size <= max(struct.unpack(">QQ", header[40:56])):
        raise Problem("unfinished: it's shorter than its own header says")
    if int.from_bytes(header[60:64], "big") == 2448:
        return read_cd_chd(path, official)
    return official.by_sha1.get(header[64:84].hex()), []  # The checksum of the original ISO.


def read_cd_chd(path, official):
    """Turn a CD back into its tracks. The lists have one track of each disc, because a .chd only has a checksum for all of them together."""
    with tempfile.TemporaryDirectory(dir="/var/tmp") as scratch:  # chdman is much slower on the Windows drive.
        copy = Path(scratch, "disc.chd")
        shutil.copyfile(path, copy)
        run_tool("chdman", "extractcd", "-i", copy, "-o", Path(scratch, "disc.cue"), "-ob", Path(scratch, "disc (Track %t).bin"), "-sb")
        names = set()
        for track in Path(scratch).glob("*.bin"):
            with open(track, "rb") as file:
                names |= official.every.get(hashlib.file_digest(file, "sha1").hexdigest(), set())
    if len(names) > 1 and path.stem not in names:
        raise Problem(f"its disc is the same as in {' and '.join(sorted(names))}, so its name isn't certain")
    return (path.stem if path.stem in names else min(names, default=None)), []


def read_psx_pbp(path, official):
    with open(path, "rb") as file:
        header = file.read(40)
        if header[:4] != b"\0PBP":
            raise Problem("not a .pbp file")
        start = int.from_bytes(header[36:40], "little")
        starts = [start]
        file.seek(start)
        if file.read(10) == b"PSTITLEIMG":  # Several discs, listed further on.
            file.seek(start + 0x200)
            starts = [start + offset for offset in struct.unpack("<5I", file.read(20)) if offset]
        discs = [read_psx_disc(file, start, official) for start in starts]
    certain = combine([name for name, _ in discs], official) if all(name for name, _ in discs) else None
    return certain, official.likely([game_id for _, game_id in discs])


def read_psx_disc(file, start, official):
    """Unpack a whole disc. Returns its official name, if there is one, and its ID."""
    file.seek(start)
    if file.read(12) != b"PSISOIMG0000":
        raise Problem("a disc inside isn't a PSX disc")
    file.seek(start + 0x4000)
    index = list(itertools.takewhile(lambda entry: entry[1], struct.iter_unpack("<IH26x", file.read(0x100000 - 0x4000))))

    def block(number):
        offset, length = index[number]
        file.seek(start + 0x100000 + offset)
        data, complete = file.read(length), True
        if length != BLOCK:  # Blocks that wouldn't get smaller are stored as they are.
            unpacker = zlib.decompressobj(-15)
            data = unpacker.decompress(data, BLOCK)  # No further, or a damaged file could fill the memory.
            complete = unpacker.eof
        if len(data) != BLOCK or not complete:
            raise Problem("unfinished or corrupt")
        return data

    def sector(number):
        return block(number // 16)[number % 16 * 2352 + 24:][:SECTOR]

    # SYSTEM.CNF names the program that a PlayStation starts, which is the game's ID.
    boot = re.search(rb"([A-Z]{4})_(\d{3})\.(\d{2})", read_from_disc(sector, b"SYSTEM.CNF"))
    game_id = b"".join(boot.groups()).decode() if boot else ""
    # The lists only cover the first track, so compare up to each size they give.
    listed = {(size, sha1): name for name, size, sha1 in official.by_id.get(game_id, [])}
    found, done, checksum = None, 0, hashlib.sha1()
    for number in range(len(index)):
        data = block(number)
        for size in {size for size, _ in listed if done < size <= done + len(data)}:
            part = checksum.copy()
            part.update(data[:size - done])
            found = listed.get((size, part.hexdigest()), found)
        checksum.update(data)
        done += len(data)
    return found, game_id


def split_disc(name):
    """Split `X (USA) (Disc 2) (Rev 1)` into `X (USA)`, `2` and ` (Rev 1)`. Without a number, it's all one part."""
    return re.fullmatch(r"(.+?)(?: \(Disc (\d+)\)(.*))?", name).groups()


def combine(discs, official):
    """One name for the discs in a file, if they are exactly the discs of one game. A bonus disc is fine."""
    numbered = [(title, number, rest) for title, number, rest in map(split_disc, discs) if number]
    if not numbered:
        return discs[0] if len(discs) == 1 else None
    title = numbered[0][0]
    if any(other != title for other, _, _ in numbered) or not all(name.startswith(f"{title} (") for name in discs):
        return None
    listed = {number for other, number, _ in map(split_disc, official.names) if other == title and number}
    if len(listed) < 2 or sorted(number for _, number, _ in numbered) != sorted(listed):
        return None  # A disc is missing, or the list knows only this one and can't tell.
    endings = {rest for _, _, rest in numbered}
    return title + (endings.pop() if len(endings) == 1 else "")


# How to read each type of game. Any other type in SYSTEMS is known by the checksum of the whole file.
READERS = {
    ("ps2", ".iso"): read_whole_file,  # An .iso isn't in SYSTEMS, because it still has to be shrunk.
    ("ps2", ".chd"): read_dvd_chd,
    ("psp", ".iso"): read_psp_iso,
    ("psp", ".chd"): read_dvd_chd,
    ("psx", ".pbp"): read_psx_pbp,
    **{(system, ".chd"): read_cd_chd for system in ("psx", "dreamcast", "saturn", "segacd")},
    **{(system, ".rvz"): read_rvz for system in ("gc", "wii")},
    **{(system, kind): read_cartridge for system in ("nes", "snes", "n64") for kind in SYSTEMS[system].games},
    ("xbox", ".iso"): read_xbox_iso,
    ("xbox", ".xiso"): read_xbox_iso,
}


TOOLS = {read_rvz: ("dolphin-tool", "dolphin-emu"), read_cd_chd: ("chdman", "mame-tools")}  # What a reader needs, and its package.


# Renaming


def version(path):
    """Tell a file apart from a different one saved over it."""
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def move(old, new):
    """Rename a file, unless that would replace another one. Windows ignores capitals, so this does too."""
    if any(name.casefold() == new.name.casefold() and name != old.name for name in os.listdir(new.parent)):
        raise Problem("the new name is already taken")
    old.rename(new)


def reader(system, path):
    """The function that reads a game. None means that there's no way to recognise it."""
    return READERS.get((system, path.suffix.lower()), read_whole_file)


def is_game(system, path):
    kind = path.suffix.lower()
    return (kind in SYSTEMS[system].games or (system, kind) in READERS) and path.is_file()


def read_game(system, path, official):
    """Returns a game's version, its certain name, its likely names, and what went wrong, if anything."""
    try:
        seen = version(path)  # Before reading it, so that a change in the meantime shows up later.
        return seen, *reader(system, path)(path, official), None
    except Exception as error:  # Whatever went wrong, leave this game alone and carry on.
        return None, None, [], explain(error)


def companions(path, files):
    """The files that rely on a game's name, such as its saves or a playlist. They'd lose it if only the game was renamed."""
    start = f"{path.stem}.".casefold()
    return [other.name for other in files if other != path and (
        other.name.casefold().startswith(start)
        or other.suffix.lower() == ".m3u" and path.name in other.read_text(encoding="utf-8", errors="surrogateescape").splitlines())]


def check_folder(system):
    """Print what each game really is. Returns the renames that are certain, as (path, new name, version)."""
    files = sorted((ROOT / system).iterdir())
    games = [path for path in files if is_game(system, path)]
    readable = [path for path in games if reader(system, path)]
    if not games:
        return []
    lacking = [path for path in readable if (tool := TOOLS.get(reader(system, path))) and not program(tool[0])]
    if lacking:
        tool, package = TOOLS[reader(system, lacking[0])]
        print(f"{system}: {count(len(lacking), 'game')} not checked, because that needs {tool}: sudo apt install {package}")
        readable = [path for path in readable if path not in lacking]
        if not readable:
            return []
    if slow := sum(reader(system, path) in TOOLS for path in readable):
        print(f"{system}: reading {count(slow, 'disc')} in full, which takes a while", flush=True)
    try:
        official = Official(system) if readable else None
    except (OSError, http.client.HTTPException, Problem) as error:
        print(f"{system}: not checked, because its list of names can't be downloaded: {explain(error)}")
        return []
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda path: read_game(system, path, official), readable))
    database.note(ROOT, {path: {"official": certain} for path, (seen, certain, _, problem) in zip(readable, results) if not problem and path.exists() and version(path) == seen})

    print(f"{system}: {count(len(readable), 'game')} checked")
    renames = report(readable, results, files)
    for kind, number in collections.Counter(path.suffix.lower() for path in games if path not in readable and path not in lacking).items():
        print(f"  {count(number, f'{kind} file')} can't be recognised this way")
    return renames


def report(games, results, files):
    """Print what to do with each game. Returns the renames that are certain, as (path, new name, version)."""
    taken = {path.name.casefold() for path in files}
    renames, right, close = [], 0, 0
    for path, (seen, certain, likely, problem) in zip(games, results):
        new = f"{certain}{path.suffix}"
        if problem:
            print(f"  problem  {path.name}: {problem}")
        elif certain and new == path.name:
            right += 1
        elif certain and new.casefold() in taken - {path.name.casefold()}:
            print(f"  repeat   {path.name}: {new} is already here")
        elif certain and (others := companions(path, files)):
            print(f"  skipped  {path.name}: should be {new}, but other files share its name, such as {others[0]}")
        elif certain:
            print(f"  rename   {path.name}\n       to  {new}")
            renames.append((path, new, seen))
            taken = taken - {path.name.casefold()} | {new.casefold()}
        elif path.stem in likely:
            close += 1
        elif likely:
            print(f"  unsure   {path.name}: its ID belongs to {' or '.join(likely)}, but it isn't an exact copy of the whole game")
        else:
            print(f"  unknown  {path.name}")
    if right:
        print(f"  {right} already right")
    if close:
        print(f"  {close} named after the right game, but not an exact copy of the official release")
    return renames


def record(games, root=None, when=None):
    """Add a run to the history that `make undo` reads, as (folder, old name, new name) for each game.

    It's written in full before the first rename. A game that then isn't renamed does no harm there.
    """
    run = {"when": when or time.strftime("%Y-%m-%d %H:%M:%S"), "games": games}
    with open((root or ROOT) / HISTORY, "a", encoding="utf-8") as file:
        file.write(f"\n{json.dumps(run)}\n")  # On a line of its own, even if an earlier one was cut off.
        file.flush()
        os.fsync(file.fileno())


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("show", "rename"))
    command = parser.parse_args(args).command
    if hasattr(sys.stdout, "reconfigure"):  # A test may catch the output in something simpler.
        sys.stdout.reconfigure(errors="surrogateescape")  # File names don't have to be valid text.

    folders = [system for system, about in SYSTEMS.items() if about.lists and (ROOT / system).is_dir()]
    renames = [rename for system in folders for rename in check_folder(system)]
    if command == "show" or not renames:
        print(f"`make rename` would rename {count(len(renames), 'game')}.")
        return 0
    record([(path.parent.name, path.name, new) for path, new, _ in renames])
    problems = 0
    for path, new, seen in renames:
        try:
            if version(path) != seen:
                raise Problem("it changed while this was running")
            move(path, path.with_name(new))
        except (OSError, Problem) as error:
            problems += 1
            print(f"PROBLEM: {path.name} was not renamed: {explain(error)}")
    print(f"Renamed {count(len(renames) - problems, 'game')}. To put old names back: make undo")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
