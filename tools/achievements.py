"""Show which games here have achievements on RetroAchievements. Changes nothing.

Run it through the Makefile: `make achievements`.
It goes by each game's contents, using RetroAchievements' own fingerprint tool, RAHasher.
"""

import argparse
import getpass
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import database
from names import Problem, explain
from sync import ready_games
from systems import ROOT

CONSOLES = {"gb": 4, "gba": 5, "gbc": 6, "psx": 12, "ps2": 21, "psp": 41, "gc": 16, "dreamcast": 40, "saturn": 39, "segacd": 9,
            "nes": 7, "snes": 3, "n64": 2, "nds": 18, "genesis": 1, "mastersystem": 11, "gamegear": 15}
GAME_BOY = {".gb": 4, ".gbc": 6}  # Each kind has its own list, and can be in either folder.
UNREADABLE = (".pbp", ".rvz")  # RAHasher can't open these. The emulators can.
API = "https://retroachievements.org/API/API_"
HASHER = "https://github.com/RetroAchievements/RALibretro/releases/download/1.8.5/RAHasher-x64-Linux-1.8.5.zip"
HASHER_SHA256 = "f72d3dcd207cb05a112c23cf0a59405b3b924d4841a0136804ec73e2345d75db"
CACHE = Path.home() / ".cache" / "rom-achievements"
KEY = Path.home() / ".config" / "rom-tools" / "retroachievements-key"  # Outside this folder, so it can't end up in git.
DAY = 24 * 60 * 60


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "ES-DE-Directories-tools/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def save(path, data, mode=0o644):
    """Save a file under its real name only once it's complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "wb") as file:
            file.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def get_hasher():
    """Find RAHasher, or download the one version whose checksum is known."""
    if found := shutil.which("RAHasher"):
        return found
    program = CACHE / "RAHasher-1.8.5"
    if not program.exists():
        if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
            raise Problem("RAHasher is needed. Get it from https://github.com/RetroAchievements/RALibretro/releases and put it on your PATH")
        print("Downloading RAHasher, RetroAchievements' fingerprint tool.", flush=True)
        data = get(HASHER)
        if hashlib.sha256(data).hexdigest() != HASHER_SHA256:
            raise Problem("RAHasher's download isn't the file it should be, so it wasn't used")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            name = next(name for name in archive.namelist() if name.rsplit("/", 1)[-1] == "RAHasher")
            save(program, archive.read(name), 0o755)
    return str(program)


def get_key():
    """Read the key, or ask for it the first time. Returns (key, whether it's new)."""
    if KEY.exists():
        return KEY.read_text().strip(), False
    if not sys.stdin.isatty():
        raise Problem("your RetroAchievements key isn't saved yet. Run `make achievements` in a terminal, and it asks for it")
    print("This needs your RetroAchievements web API key. It's at https://retroachievements.org/settings, under Keys.")
    print(f"It gets saved in {KEY}, which isn't in git.")
    key = getpass.getpass("Paste it here (it stays invisible), then press Enter: ").strip()
    if not key:
        raise Problem("no key was given")
    return key, True


def ask_site(what, key, **query):
    """Ask RetroAchievements something, such as GetGameList."""
    try:
        return json.loads(get(f"{API}{what}.php?{urllib.parse.urlencode({**query, 'y': key})}"))
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise Problem(f"RetroAchievements didn't accept the key. If it's wrong, delete {KEY} and try again") from None
        raise Problem(f"RetroAchievements answered with error {error.code}. Try again later") from None


def get_sets(console, key, fresh=False):
    """List a console's games that have achievements. The list is kept for a day."""
    saved = CACHE / f"{console}.json"
    if not fresh and saved.exists() and time.time() - saved.stat().st_mtime < DAY:
        return json.loads(saved.read_text())
    sets = ask_site("GetGameList", key, i=console, f=1, h=1)
    if not isinstance(sets, list):
        raise Problem("RetroAchievements sent something other than a list of games")
    save(saved, json.dumps(sets).encode())
    return sets


def simplify(title):
    """Reduce a title to what stays the same however it's written."""
    title = re.sub(r"~[^~]*~|\([^)]*\)|\[[^]]*\]", " ", title)
    title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return "".join(word for word in re.findall(r"[a-z0-9]+", title.replace("'", "")) if word != "the")


def fingerprint(hasher, console, path):
    result = subprocess.run([hasher, str(console), str(path)], capture_output=True, text=True, errors="replace")
    lines = result.stdout.split()
    return lines[-1].lower() if lines and re.fullmatch(r"[0-9a-fA-F]{32}", lines[-1]) else None


def console_of(name, path):
    return GAME_BOY.get(path.suffix.lower(), CONSOLES[name])


def check(name, console, games, hasher, sets):
    """Print what RetroAchievements has for each game in a folder."""
    sets = [game for game in sets if "[Subset" not in game["Title"]]
    by_hash = {value.lower(): game for game in sets for value in game.get("Hashes") or []}
    by_title = {simplify(title): game for game in sets for title in game["Title"].split(" | ")}
    lines, found, facts = [], 0, {}
    for path in games:
        same_title = by_title.get(simplify(path.stem))
        mark = None if path.suffix.lower() in UNREADABLE else fingerprint(hasher, console, path)
        if mark:
            facts[path] = {"achievements_id": None, "achievements": None, "points": None}
        if game := by_hash.get(mark):
            found += 1
            facts[path] = {"achievements_id": game["ID"], "achievements": game["NumAchievements"], "points": game["Points"]}
            lines.append(f"  yes      {path.name}: {game['NumAchievements']} achievements, {game['Points']} points")
        elif mark is None:
            hint = "There is a set with this title" if same_title else "No set with this title"
            lines.append(f"  unsure   {path.name}: can't be checked here. {hint}")
        elif same_title:
            lines.append(f"  other    {path.name}: has a set, but not for this release. See https://retroachievements.org/game/{same_title['ID']}/hashes")
        else:
            lines.append(f"  no       {path.name}")
    if games:
        database.note(games[0].parent.parent, facts)
    order = ("yes", "other", "unsure", "no")
    label = f"{name}, {'Game Boy' if console == GAME_BOY['.gb'] else 'Game Boy Color'} games" if console != CONSOLES[name] else name
    print(f"{label}: {found} of {len(games)} ready for achievements")
    print("\n".join(sorted(lines, key=lambda line: order.index(line.split()[0]))), flush=True)
    return found


def main(args=None, root=ROOT):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    folders = {}
    for name in CONSOLES:
        for path in ready_games(name, root):
            if path.suffix.lower() != ".m3u":
                folders.setdefault((name, console_of(name, path)), []).append(path)
    if not folders:
        print("No games are ready for a console that has achievements.")
        return 0
    try:
        key, is_new = get_key()
        hasher, found = None, 0
        for (name, console), games in folders.items():
            sets = get_sets(console, key, fresh=is_new)
            if is_new:  # Only save a key that worked.
                save(KEY, key.encode(), 0o600)
                is_new = False
            hasher = hasher or get_hasher()
            found += check(name, console, games, hasher, sets)
        print(f"\n{found} of {sum(map(len, folders.values()))} games are ready. Log in to RetroAchievements in each emulator to earn them.")
    except (Problem, OSError, ValueError) as error:
        print(f"Stopped: {explain(error)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
