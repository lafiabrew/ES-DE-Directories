"""The database of your games, in .games.db in the ROMs folder. `make games` makes it, and other tools add what they find out.

It only holds notes. Your list, the download log and the games themselves stay as they are, and it can be made again from them.
"""

import contextlib
import sqlite3

NAME = ".games.db"
SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
    page TEXT PRIMARY KEY, url TEXT, folder TEXT, file TEXT, finished TEXT, seconds INTEGER, bytes INTEGER);
CREATE TABLE IF NOT EXISTS files (
    folder TEXT, name TEXT, size INTEGER, modified INTEGER, inode TEXT, sha1 TEXT, page TEXT, official TEXT,
    achievements_id INTEGER, achievements INTEGER, points INTEGER, first_seen TEXT, gone TEXT, PRIMARY KEY (folder, name));
CREATE INDEX IF NOT EXISTS files_by_sha1 ON files (sha1);
CREATE VIEW IF NOT EXISTS games AS
    SELECT f.folder AS system, f.name, f.official, f.sha1, f.size, d.url, d.finished AS downloaded,
           f.achievements_id, f.achievements, f.points, f.first_seen, f.gone
    FROM files f LEFT JOIN downloads d ON d.page = f.page;
"""
FACTS = ("official", "achievements_id", "achievements", "points")  # What other tools find out. It goes with the contents.


def text(name):
    """A file name that can be stored. Names on disk don't have to be valid text."""
    return name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


@contextlib.contextmanager
def opened(root):
    with contextlib.closing(sqlite3.connect(root / NAME, timeout=30)) as data:
        data.row_factory = sqlite3.Row
        data.executescript(SCHEMA)
        yield data


def note(root, facts):
    """Add what a tool found out, as {path: {column: value}}. Does nothing without a database, and never stops the tool."""
    if not facts or not (root / NAME).exists():
        return
    try:
        with opened(root) as data, data:
            new = 0
            for path, found in facts.items():
                try:
                    stat = path.stat()
                except OSError:  # It's gone since.
                    continue
                columns = [name for name in FACTS if name in found]
                new += not data.execute(f"UPDATE files SET {', '.join(f'{name} = ?' for name in columns)} WHERE folder = ? AND name = ? AND size = ? AND modified = ?",
                             (*(found[name] for name in columns), path.parent.name, text(path.name), stat.st_size, stat.st_mtime_ns)).rowcount
        if new:
            print(f"  {NAME} doesn't have {new} of these yet. To keep what was found: make games, then this again")
    except (OSError, sqlite3.Error) as error:
        print(f"Couldn't add this to {NAME}: {error}")


def known(root):
    """What the database knows, as {folder: {file name: row}}. Leaves out games that are gone or have changed since."""
    found = {}
    if not (root / NAME).exists():
        return found
    try:
        with opened(root) as data:
            for row in data.execute("SELECT * FROM files WHERE gone IS NULL ORDER BY folder, name"):
                try:
                    stat = (root / row["folder"] / row["name"]).stat()
                except OSError:
                    continue
                if (stat.st_size, stat.st_mtime_ns) == (row["size"], row["modified"]):
                    found.setdefault(row["folder"], {})[row["name"]] = dict(row)
    except (OSError, sqlite3.Error) as error:
        print(f"Couldn't read {NAME}, so games are only compared by file name: {error}")
        return {}
    return found
