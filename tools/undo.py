"""Put back the names from before a `make rename`.

Run it through the Makefile: `make undo`, or `make undo GAME="part of a name"` to see only some games.
A game is found by its name alone, so this still works once an .iso has become a .chd.
Without a keyboard it only lists what it could do.
"""

import argparse
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

from names import HISTORY, Problem, companions, explain, move, record
from roms import count
from systems import ROOT, SYSTEMS

UNREADY = (".iso", ".zip", ".7z")  # What a game may still be in, besides the types that are ready to play.


def past_runs(root):
    """Every `make rename` so far, newest first, as (when, [(folder, old name, new name)])."""
    try:
        lines = (root / HISTORY).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    runs = []
    for line in filter(None, lines):
        try:
            run = json.loads(line)
            runs.append((run["when"], [(folder, old, new) for folder, old, new in run["games"] if folder in SYSTEMS]))
        except (ValueError, KeyError, TypeError):
            print(f"A line in {HISTORY} can't be read, so it's left out.")
    return sorted(runs, key=lambda run: run[0], reverse=True)


def find(files, folder, name):
    """The file that has this name now, whatever its type. Windows ignores capitals, so an exact match only goes first."""
    stem = Path(name).stem
    found = [file for file in files if Path(file).stem.casefold() == stem.casefold()
             and Path(file).suffix.lower() in (*SYSTEMS[folder].games, *UNREADY)]
    return min(found, key=lambda file: (file != name, Path(file).stem != stem), default=None)


def plan(root, games):
    """What undoing these would do, as (path, old name, what's in the way). Leaves out what's back already or gone."""
    folders, steps = {}, []
    # The last rename is undone first, because it may have used a name that an earlier one gave up.
    for folder, old, new in reversed(games):
        if folder not in folders:
            folders[folder] = sorted(os.listdir(root / folder)) if (root / folder).is_dir() else []
        files = folders[folder]
        if not (now := find(files, folder, new)):
            continue
        kind = Path(now).suffix
        back = old if Path(old).suffix.lower() == kind.lower() else Path(old).stem + kind
        if now == back:
            continue
        path = root / folder / now
        problem = None
        if any(file.casefold() == back.casefold() and file != now for file in files):
            problem = f"the name {back} is taken"
        elif others := companions(path, [root / folder / file for file in files]):
            problem = f"other files use its name, such as {others[0]}"
        else:
            files[files.index(now)] = back
        steps.append((path, back, problem))
    return steps


def bring_in(script, root):
    """Add the renames of an older undo script to the history."""
    games = []
    for line in script.read_text(encoding="utf-8", errors="surrogateescape").splitlines():
        if line.startswith("back ") and len(words := shlex.split(line)) == 3:
            (folder, _, new), (other, _, old) = (word.partition("/") for word in words[1:])
            if folder == other and folder in SYSTEMS and new and old and "/" not in new + old:
                games.insert(0, (folder, old, new))  # These scripts start with the last rename.
    when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(script.stat().st_mtime))
    if not games:
        raise Problem(f"no renames found in {script.name}")
    if (when, games) in past_runs(root):
        print(f"The renames in {script.name} were added before.")
    else:
        record(games, root, when)
        print(f"Added {count(len(games), 'rename')} from {script.name}. That script isn't needed any more.")


def put_back(steps):
    done = problems = 0
    for path, back, problem in steps:
        if problem:
            continue
        try:
            move(path, path.with_name(back))
            print(f"  put back  {path.parent.name}/{back}")
            done += 1
        except (OSError, Problem) as error:
            problems += 1
            print(f"  PROBLEM   {path.name} was not renamed: {explain(error)}")
    print(f"Put back {count(done, 'name')}.")
    return 1 if problems else 0


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", default="", help="only games with this in their old or new name")
    parser.add_argument("--script", default="", help="first add the renames of an older undo script")
    options = parser.parse_args(args)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="surrogateescape")  # File names don't have to be valid text.
    if options.script:
        try:
            bring_in(Path(options.script), root)
        except (OSError, ValueError, Problem) as error:
            print(f"PROBLEM: {explain(error)}")
            return 1

    wanted = options.game.casefold()
    choices = []
    for when, games in past_runs(root):
        if steps := plan(root, [game for game in games if wanted in f"{game[1]}\n{game[2]}".casefold()]):
            choices.append(steps)
            print(f"{len(choices)}  renamed on {when}")
            for path, back, problem in steps:
                print(f"     {path.parent.name}/{path.name}\n       " + (f"KEEP: {problem}" if problem else f"back to  {back}"))
    if not any(not problem for steps in choices for _, _, problem in steps):
        print("No names to put back.")
        return 0
    print("\nThis only renames games here. The handheld keeps its copies under the newer names, so `make sync` would add\n"
          "these a second time. Emulators such as RetroArch find saves by the game's name.")
    if not sys.stdin.isatty():
        print("Nothing changed. Run `make undo` in a terminal to choose.")
        return 0
    answer = input("Put back which? A number, or Enter for none: ").strip()
    if not re.fullmatch(r"[0-9]+", answer) or not 1 <= int(answer) <= len(choices):
        print("Nothing changed.")
        return 0
    return put_back(choices[int(answer) - 1])


if __name__ == "__main__":
    raise SystemExit(main())
