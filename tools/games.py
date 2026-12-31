"""Keep a database of your games: checksum, Vimm page, download date, official name and achievements.

Run it through the Makefile: `make games`, `make games FIND=zelda` or `make games HASH=1`.
It reads your games, and never changes them.
"""

import argparse
import contextlib
import datetime
import json
import os
import re
import sqlite3

import names
import vimm
from database import FACTS, NAME, opened, text
from files import read, sha1
from library import RECORD
from roms import count
from sync import ready_games
from systems import ROOT, SYSTEMS

DONE = re.compile(r"^# done (\S+) (\S+) (\S+) (.+)$")
DISC = re.compile(r" \(Dis[ck] [^)]*\)", re.I)


def json_lines(path):
    """Every line that can be read. One that was cut off is left out."""
    for line in path.read_bytes().splitlines() if path.exists() else []:
        try:
            yield json.loads(line)
        except ValueError:
            continue


def add_downloads(data, root):
    for line in vimm.Queue(root).lines():
        if isinstance(line, str) and (done := DONE.match(line)) and (page := vimm.LINK.findall(done[2])):
            data.execute("INSERT INTO downloads (page, url, folder, file, finished) VALUES (?, ?, ?, ?, ?) ON CONFLICT (page) DO UPDATE SET "
                         "folder = excluded.folder, file = excluded.file, finished = excluded.finished", (page[0], vimm.PAGE + page[0], done[3], text(done[4]), done[1]))
    for game in json_lines(root / vimm.HISTORY):
        if isinstance(game, dict):
            data.execute("UPDATE downloads SET seconds = ?, bytes = ? WHERE page = ?", (game.get("seconds"), game.get("bytes"), str(game.get("page"))))


def stem(name):
    return re.sub(r"(\.xiso)?\.[^.]*$", "", name).casefold()


def find_pages(found, folder, name):
    """The pages that fit a game's name. One download can hold several discs."""
    return found.get((folder, name)) or found.get((folder, DISC.sub("", name))) or set()


def pages(data, root):
    """Which pages each game can have come from, as {(folder, name without its ending): pages}. Replays downloads and `make rename` in order."""
    events = [(row["finished"].replace("T", " "), [(row["folder"], None, row["file"], row["page"])]) for row in data.execute("SELECT * FROM downloads")]
    for run in json_lines(root / names.HISTORY):
        try:
            events.append((str(run["when"]), [(folder, stem(old), new, None) for folder, old, new in run["games"]]))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    found = {}
    for _, changes in sorted(events, key=lambda event: event[0]):
        moved = [find_pages(found, folder, old) if old else {page} for folder, old, _, page in changes]
        for folder, old, _, _ in changes:
            found.pop((folder, old), None)
        for (folder, _, new, _), those in zip(changes, moved):
            found[folder, stem(new)] = found.get((folder, stem(new)), set()) | those
    return found


def add_files(data, root, today):
    here, stats = {}, {}
    for name in SYSTEMS:
        for path in ready_games(name, root):
            if path.suffix.lower() != ".m3u":
                with contextlib.suppress(OSError):  # It may be gone since.
                    stats[name, text(path.name)] = path.stat()
                    here[name, text(path.name)] = path
    known = {(row["folder"], row["name"]): row for row in data.execute("SELECT * FROM files")}
    gone = {(row["folder"], row["size"], row["modified"], row["inode"]): key for key, row in known.items() if key not in here}
    came_from = pages(data, root)
    finished = {row["page"]: row["finished"].replace("T", " ") for row in data.execute("SELECT * FROM downloads")}
    for key, stat in stats.items():
        same = stat.st_size, stat.st_mtime_ns, str(stat.st_ino)
        fits = find_pages(came_from, key[0], stem(key[1]))
        page = next(iter(fits)) if len(fits) == 1 else None
        if key not in known and (old := gone.pop((key[0], *same), None)):  # Renamed: it's still the same file on the drive.
            data.execute("UPDATE files SET name = ? WHERE folder = ? AND name = ?", (key[1], *old))
        elif key not in known:
            data.execute("INSERT INTO files (folder, name, size, modified, inode, first_seen) VALUES (?, ?, ?, ?, ?, ?)", (*key, *same, today))
        elif (known[key]["size"], known[key]["modified"]) != same[:2]:  # Other contents, so what was known about them no longer holds.
            before = datetime.datetime.fromtimestamp(known[key]["modified"] / 1e9).isoformat(" ")
            if page and finished[page] < before:  # That download was for the earlier contents. An empty page stays empty.
                page = ""
            data.execute(f"UPDATE files SET size = ?, modified = ?, sha1 = NULL, page = NULL, {', '.join(f'{name} = NULL' for name in FACTS)} WHERE folder = ? AND name = ?", (*same[:2], *key))
        data.execute("UPDATE files SET gone = NULL, inode = ?, page = coalesce(page, ?) WHERE folder = ? AND name = ?", (same[2], page, *key))
    data.executemany("UPDATE files SET gone = ? WHERE folder = ? AND name = ? AND gone IS NULL", [(today, *key) for key in gone.values()])
    return here


def add_known_checksums(data, root):
    """Take over what `make health` and `make backup` have read already."""
    path = root / RECORD
    for name, (size, modified, checksum) in (json.loads(path.read_text(encoding="utf-8")).get("files", {}) if path.exists() else {}).items():
        folder, _, file = name.partition("/")
        data.execute("UPDATE files SET sha1 = ? WHERE folder = ? AND name = ? AND size = ? AND modified = ? AND sha1 IS NULL", (checksum, folder, text(file), size, modified))


def add_checksums(data, here):
    """Read every game that has no checksum yet. Each one is saved at once, so that a stopped run carries on."""
    todo = [(key, here[key]) for row in data.execute("SELECT folder, name FROM files WHERE sha1 IS NULL AND gone IS NULL ORDER BY folder, name").fetchall() if (key := tuple(row)) in here]
    for number, (key, path) in enumerate(todo, 1):
        print(f"  reading  {key[0]}/{key[1]}  ({number} of {len(todo)})", flush=True)
        try:
            before = path.stat()
            checksum = sha1(read(path)).hex()
            after = path.stat()
        except OSError as error:
            print(f"  problem  {key[1]}: {error}")
            continue
        if (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns):
            with data:
                data.execute("UPDATE files SET sha1 = ? WHERE folder = ? AND name = ? AND size = ? AND modified = ?", (checksum, *key, after.st_size, after.st_mtime_ns))


def show(row):
    print(f"\n{row['system']}/{row['name']}{f'  (gone since {row['gone']})' if row['gone'] else ''}")
    print(f"  size          {row['size'] / 1e9:.2f} GB")
    if row["official"]:
        print(f"  official      {row['official']}")
    print(f"  page          {row['url'] or 'not known'}")
    if row["downloaded"]:
        print(f"  downloaded    {row['downloaded'].replace('T', ' ')}")
    if row["achievements"]:
        print(f"  achievements  {row['achievements']}, {row['points']} points  https://retroachievements.org/game/{row['achievements_id']}")
    print(f"  sha1          {row['sha1'] or 'not read yet: make games HASH=1'}")


def summary(data):
    print(f"{'':<14}{'games':>6}{'page known':>12}{'checksum':>10}{'official':>10}{'achievements':>14}")
    query = "SELECT system, count(*), count(url), count(sha1), count(official), count(achievements_id) FROM games WHERE gone IS NULL GROUP BY system"
    rows = [tuple(row) for row in data.execute(query)]
    for name, *numbers in [*rows, ("all", *(sum(column) for column in list(zip(*rows))[1:]))] if rows else []:
        print(f"{name:<14}" + "".join(f"{number:>{width}}" for number, width in zip(numbers, (6, 12, 10, 10, 14))))
    lost = data.execute("SELECT folder, file, url FROM downloads WHERE page NOT IN (SELECT page FROM files WHERE page IS NOT NULL AND gone IS NULL) ORDER BY folder, file").fetchall()
    if lost:
        print(f"\n{count(len(lost), 'download')} with no finished game by that name:")
        print("\n".join(f"  {row['folder']}/{row['file']}  {row['url']}" for row in lost))
    for row in data.execute("SELECT group_concat(folder || '/' || name, ', ') AS files FROM files WHERE sha1 IS NOT NULL AND gone IS NULL GROUP BY sha1 HAVING count(*) > 1"):
        print(f"\nIdentical: {row['files']}")


def main(args=None, root=ROOT):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    try:
        with opened(root) as data:
            with data:
                add_downloads(data, root)
                here = add_files(data, root, datetime.date.today().isoformat())
                add_known_checksums(data, root)
            if os.environ.get("HASH"):
                add_checksums(data, here)
            if wanted := os.environ.get("FIND", "").split():
                rows = [row for row in data.execute("SELECT * FROM games ORDER BY system, name")
                        if all(word.casefold() in f"{row['system']} {row['name']} {row['official'] or ''} {row['sha1'] or ''}".casefold() for word in wanted)]
                for row in rows:
                    show(row)
                print(f"\n{count(len(rows), 'game')} found")
            else:
                summary(data)
    except sqlite3.DatabaseError as error:
        if "locked" in str(error):
            print(f"Stopped: another program is using {NAME}. Close it there, and run this again.")
        else:
            print(f"Stopped: {NAME} can't be used: {error}. If this stays, delete it and run this again. It's only notes, and no game is in it.")
        return 1
    except (OSError, ValueError) as error:
        print(f"Stopped: a file couldn't be read: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
