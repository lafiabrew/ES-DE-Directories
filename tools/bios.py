"""Check that the BIOS files your games need are in bios/, and are the right versions. It never changes anything.

Run it through the Makefile: `make bios`.
It goes by the emulator that ES-DE uses unless you choose another one, and by libretro's lists of what that one needs.
"""

import argparse
import collections
import contextlib
import hashlib
import http.client
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import NamedTuple

from systems import ROOT

SOURCE = "https://raw.githubusercontent.com/libretro/"
CORE_LIST = "libretro-core-info/master/{}_libretro.info"
KNOWN_LIST = "libretro-database/master/dat/System.dat"
CACHE = Path.home() / ".cache" / "rom-names"

NOT_SYSTEMS = {"bios", "docs", "tools"}
NOT_GAMES = {"systeminfo.txt", "desktop.ini", "thumbs.db"}  # Windows hides the last two.

# What the tool says goes under these headings, in this order.
FIX = "Needs attention. The emulators list these files as required:"
LOOK = "Optional, but not right:"
UNSURE = "Can't tell:"
RIGHT = "Right:"
ABSENT = "Optional, and not there:"
NOTHING = "Nothing to check:"


class Unsure(Exception):
    """A reason why something can't be checked."""


class File(NamedTuple):
    """Something a core looks for in bios/. A few cores ask for a whole folder."""

    path: str
    about: str  # The core's own words for what it is. They usually start with some of its path.
    optional: bool
    known: set  # The checksums of the right versions, if anyone lists them.

    @property
    def label(self):
        if self.path in self.about:
            return self.about
        name = re.escape(self.path.rsplit("/", 1)[-1])
        label, found = re.subn(rf"[\w./-]*{name}", lambda _: self.path, self.about)
        return label if found else f"{self.path} ({self.about})" if self.about else self.path


# The lists


def is_whole(text):
    """Tell a list from an error page or half a list. Both kinds of list end with a complete line."""
    end = text.rstrip().rsplit("\n", 1)[-1]
    if text.startswith("clrmamepro ("):
        return end == ")"
    return "display_name" in text and bool(re.fullmatch(r'\w+ *= *(".*"|\w+)', end))


def download(path):
    """Get a list from the internet. Raises Unsure if it doesn't arrive in one piece."""
    try:
        with urllib.request.urlopen(SOURCE + urllib.parse.quote(path), timeout=30) as response:
            text = response.read().decode("utf-8", "replace")
    except (OSError, http.client.HTTPException) as error:  # The second kind is a download that was cut off.
        if getattr(error, "code", None) == 404:
            raise Unsure("doesn't exist, so there's no telling what it needs") from None
        text = ""
    if not is_whole(text):
        raise Unsure("couldn't be downloaded. Try again when you're online")
    return text


def fetch(path):
    """Read a list, downloading it if there's no copy from the last 30 days. An older copy will do when offline."""
    saved, copy = CACHE / path.rsplit("/", 1)[-1], ""
    with contextlib.suppress(OSError):
        copy, age = saved.read_text(encoding="utf-8", errors="replace"), time.time() - saved.stat().st_mtime
    if is_whole(copy) and age < 30 * 24 * 3600:
        return copy
    try:
        text = download(path)
    except Unsure:
        if is_whole(copy):
            return copy
        raise
    with contextlib.suppress(OSError):  # It works without a copy too, just not offline.
        CACHE.mkdir(parents=True, exist_ok=True)
        part = saved.with_name(f"{saved.name}.part")
        part.write_text(text, encoding="utf-8")
        part.replace(saved)
    return text


def checksums(text):
    """Every MD5 and SHA-1 in some text."""
    return set(re.findall(r"\b(?:[0-9a-f]{32}|[0-9a-f]{40})\b", text.lower()))


def known_versions():
    """The checksums of known BIOS files, by path in small letters. Empty if the list can't be had."""
    known = collections.defaultdict(set)
    with contextlib.suppress(Unsure):
        for path, about in re.findall(r'\brom \( name "?(.+?)"? size (.+)', fetch(KNOWN_LIST)):
            known[path.casefold()] |= checksums(about)
    return known


def noted_versions(text, paths):
    """The checksums in a core's notes, by path. The notes often leave out a file's folder."""
    noted = collections.defaultdict(set)
    for note in "|".join(re.findall(r'^notes *= *"(.*)"', text, re.M)).split("|"):
        for path in paths:
            name = re.escape(path.rsplit("/", 1)[-1])
            found = re.search(rf"(?<![\w.-]){name}(?![\w.-])(.*)", note, re.I)
            if found and checksums(found[1]):
                noted[path] |= checksums(found[1])
                break  # A name that fits several files is about the first one.
    return noted


# What a system needs


def default_core(system):
    """The RetroArch core that plays a system, according to the note that ES-DE leaves in its folder."""
    note = ""
    with contextlib.suppress(OSError):
        note = (ROOT / system / "systeminfo.txt").read_text(encoding="utf-8", errors="replace")
    # The other emulators you could choose are listed further down, so only read this one line.
    if core := re.search(r"^Launch command:\n.*?/cores/([^/\s]+?)_libretro", note, re.M):
        return core[1]
    if app := re.search(r"^Launch command:\n%EMULATOR_(?!RETROARCH)(.+?)%", note, re.M):
        raise Unsure(f"played by {app[1].capitalize()}, but there's no list of the files it needs, so there's no telling whether bios/ has them")
    raise Unsure("no systeminfo.txt says which emulator plays it, so there's no telling what it needs")


def core_files(core, known):
    """The files that a RetroArch core lists."""
    start = f"played by the RetroArch core {core}, but its list of files"
    try:
        text = fetch(CORE_LIST.format(core))
    except Unsure as reason:
        raise Unsure(f"{start} {reason}") from None
    fields = dict(re.findall(r'^(\w+) *= *"?(.*?)"? *$', text, re.M))
    numbers = re.findall(r"^firmware(\d+)_path", text, re.M)
    if len(numbers) < int(fields.get("firmware_count", 0)):
        raise Unsure(f"{start} is incomplete, so there's no telling what it needs")
    paths = [fields[f"firmware{number}_path"] for number in numbers]
    noted = noted_versions(text, paths)
    return [File(path, fields.get(f"firmware{number}_desc", ""), fields.get(f"firmware{number}_opt") == "true",
                 noted[path] | known_inside(path, known)) for number, path in zip(numbers, paths)]


def known_inside(path, known):
    """The checksums of a file's known versions. For a folder, those of all the known files in it."""
    path = path.casefold()
    return known.get(path) or set().union(*(sums for name, sums in known.items() if name.startswith(f"{path}/")))


# What's in bios/


def find(path):
    """The real path of something in bios/, whatever its capitals. None if it isn't there."""
    places = [Path()]
    for part in path.split("/"):
        folders = [place for place in places if (ROOT / "bios" / place).is_dir()]
        places = [folder / name for folder in folders for name in sorted(os.listdir(ROOT / "bios" / folder))
                  if name.casefold() == part.casefold()]
    return min((place.as_posix() for place in places), key=lambda place: place != path, default=None)


def digests(path):
    with open(path, "rb") as file:
        md5 = hashlib.file_digest(file, "md5").hexdigest()
        file.seek(0)
        return {md5, hashlib.file_digest(file, "sha1").hexdigest()}


def look(file):
    """Look for a file. Returns its real path in bios/, the files that are there, and which of those are right."""
    place = find(file.path)
    if place is None:
        return None, [], []
    path = ROOT / "bios" / place
    there = sorted(inside for inside in path.rglob("*") if inside.is_file()) if path.is_dir() else [path]
    return place, there, [one for one in there if file.known and digests(one) & file.known]


# The report


def judge(file):
    """Say how a file is doing, as pairs of a heading and some text."""
    trouble = LOOK if file.optional else FIX
    try:
        place, there, right = look(file)
    except OSError as error:
        yield UNSURE, f"{file.label} can't be read: {error.strerror}"
        return
    if not there:
        yield (ABSENT, file.path) if file.optional else (FIX, f"{file.label} is {'empty' if place else 'missing'}")
        return
    if place != file.path:
        yield trouble, f"{place} has the wrong capitals for Android. Rename it to {file.path}"
    if there != [ROOT / "bios" / place]:
        yield UNSURE, f"{file.label} is there. Known files in it: {len(right)} of {len(there)}"
    elif not file.known:
        yield UNSURE, f"{file.label} is there, but there's no known checksum to compare it with"
    elif not right:
        yield trouble, f"{file.label} is there, but it's a different version"
    elif place == file.path:
        yield RIGHT, file.path


def check_system(system, known):
    """Say how a system's files are doing, as pairs of a heading and some text."""
    try:
        core = default_core(system)
        files = core_files(core, known)
    except Unsure as reason:
        return [(UNSURE, reason)]
    if not files:
        return [(NOTHING, f"the RetroArch core {core} doesn't list any BIOS files")]
    said = [pair for file in files for pair in judge(file)]
    lines = [pair for pair in said if pair[0] not in (RIGHT, ABSENT)]
    right, absent = ([text for heading, text in said if heading == one] for one in (RIGHT, ABSENT))
    if right:
        lines.append((RIGHT, ", ".join(right)))
    if absent:
        lines.append((ABSENT, ", ".join(absent[:3]) + (f" and {len(absent) - 3} more" if len(absent) > 3 else "")))
    return lines


def has_games(folder):
    """Whether there's any file in a system's folder, apart from hidden ones and ES-DE's note."""
    if not folder.is_dir() or folder.name.startswith(".") or folder.name.lower() in NOT_SYSTEMS:
        return False
    return any(path.name.lower() not in NOT_GAMES and path.is_file()
               and not any(part.startswith(".") for part in path.relative_to(folder).parts) for path in folder.rglob("*"))


def main(args=None):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    systems = [folder.name for folder in sorted(ROOT.iterdir()) if has_games(folder)]
    if not systems:
        print(f"There are no games in {ROOT} yet, so there's nothing to check.")
        return 0

    report, known = collections.defaultdict(list), known_versions()
    if not known:
        report[UNSURE].append("The list of known versions couldn't be downloaded. Try again when you're online")
    for system in systems:
        for heading, text in check_system(system, known):
            report[heading].append(f"{system}: {text}")

    parts = [] if report[FIX] else ["Nothing wrong found."]
    parts += ["\n  ".join([heading, *report[heading]]) for heading in (FIX, LOOK, UNSURE, RIGHT, ABSENT, NOTHING) if report[heading]]
    print(*parts, "This goes by ES-DE's default emulators. If you chose another one for a system, it may need other files.", sep="\n\n")
    return 1 if report[FIX] else 0


if __name__ == "__main__":
    raise SystemExit(main())
