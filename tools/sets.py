"""Games that belong together: discs of one game, and one game in several versions."""

import argparse
import collections
import re
import sys

from files import Keep, originals, set_aside
from sync import ready_games
from systems import ROOT, SYSTEMS

DISC = re.compile(r" \(Disc (\d+)\)", re.I)
PLAYLISTS = ("psx", "dreamcast", "saturn", "segacd", "gc", "wii")  # Whose emulators open .m3u files.


def write_playlists(root):
    """Write an .m3u for every game with several discs. One that's there already is left alone."""
    for name in PLAYLISTS:
        games = collections.defaultdict(dict)
        for path in ready_games(name, root):
            if (disc := DISC.search(path.stem)) and path.suffix != ".m3u":
                games[DISC.sub("", path.stem)][int(disc[1])] = path.name
        for title, discs in sorted(games.items()):
            playlist = root / name / f"{title}.m3u"
            if sorted(discs) != list(range(1, len(discs) + 1)) or len(discs) < 2:
                print(f"  {name}: {title} has only disc {', '.join(map(str, sorted(discs)))}, so it gets no playlist")
            elif not playlist.exists():
                playlist.write_text("".join(f"{discs[number]}\n" for number in sorted(discs)), encoding="utf-8")
                print(f"  {name}: wrote {playlist.name}, for {len(discs)} discs")
    return 0


def find_doubles(name, root):
    """Games that are there in several versions, as {title: {version: files}}."""
    titles = collections.defaultdict(lambda: collections.defaultdict(list))
    for path in ready_games(name, root):
        version = DISC.sub("", path.stem)
        titles[version.split(" (")[0].casefold()][version].append(path)
    return {title: versions for title, versions in titles.items() if len(versions) > 1}


def show_doubles(root):
    """List them, and at a keyboard ask which to keep. The others are moved, not deleted."""
    found = False
    for name in SYSTEMS:
        for versions in find_doubles(name, root).values() if (root / name).is_dir() else []:
            found = True
            print(f"{name}:")
            for number, (version, files) in enumerate(versions.items(), 1):
                print(f"  {number}  {version}  ({sum(path.stat().st_size for path in files) / 1e6:,.0f} MB)")
            if not sys.stdin.isatty():
                continue
            answer = input("  Keep which? A number, or Enter for all: ").strip()
            if answer.isdigit() and 1 <= int(answer) <= len(versions):
                for path in [path for number, files in enumerate(versions.values(), 1) if number != int(answer) for path in files]:
                    try:
                        set_aside(path, root)
                        print(f"  moved to {originals(root).name}: {path.name}")
                    except (Keep, OSError) as error:
                        print(f"  KEEP     {path.name}  ({error})")
    if not found:
        print("No game is here in more than one version.")
    return 0


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("playlists", "doubles"))
    return write_playlists(root) if parser.parse_args(args).command == "playlists" else show_doubles(root)


if __name__ == "__main__":
    raise SystemExit(main())
