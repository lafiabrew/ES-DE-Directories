"""List what's in the "ROMs originals" folder, and ask which of it to delete.

Run it through the Makefile: `make originals`.
It only offers an original if the finished game holds every byte of it. Nothing goes without a yes.
"""

import argparse

import discs
from files import Busy, originals, read, sha1, version
from roms import count, explain
from systems import ROOT, SYSTEMS


def shrunk_games(folder, system):
    """The finished discs in a folder, as {checksum of the disc inside: path}. It goes by contents, because a game can be renamed."""
    found = {}
    for path in sorted(folder.glob("*.chd")) if system.chd and folder.is_dir() else ():
        with open(path, "rb") as file:
            header = file.read(84)
        if header[:8] == b"MComprHD" and len(header) == 84:
            found[header[64:84]] = path
    return found


def proof(work, path, root, games):
    """Returns the finished game that holds all of this original and its version, or why it isn't proven."""
    system = SYSTEMS.get(path.parent.name)
    if path.parent.parent != originals(root) or not system:
        return None, None, "not in a folder these tools know"
    if path.suffix.lower() != ".iso":
        return None, None, "not a loose .iso, so it can hold more than the game, or be another version"
    if not system.shrunk:
        return None, None, "these tools don't shrink games for this console"
    whole = sha1(read(path))
    game = root / path.parent.name / f"{path.stem}{system.shrunk}" if system.rvz else games.get(whole)
    if not game or not game.is_file():
        return None, None, f"no finished game in {path.parent.name} " + ("has the same name" if system.rvz else "holds exactly this file")
    seen = version(game)  # Before it's read, so that a change in the meantime shows up later.
    work.empty()
    copy = work.folder / f"game{game.suffix}"
    with open(copy, "wb") as output:  # chdman is much slower on the Windows drive.
        for chunk in read(game):
            output.write(chunk)
    if sha1(read(copy)) != sha1(read(game)):
        return None, None, f"reading {game.name} twice gave two different results"
    with open(copy, "rb") as file:
        header = file.read(84)
    if system.rvz:
        good = work.dolphin("verify", "-i", copy, "-a", "sha1", says=whole.hex())
    else:
        good = header[64:84] == whole and work.chdman("verify", "-i", copy, says="Raw SHA1 verification successful")
    return (game, seen, "") if good else (None, None, f"{game.name} doesn't hold exactly this file, or couldn't be checked")


def pick(answer, number):
    """Turn an answer such as `1 3` or `all` into indexes. None if it isn't clear."""
    words = answer.replace(",", " ").split()
    if [word.lower() for word in words] == ["all"]:
        return list(range(number))
    if not all(word.isascii() and word.isdigit() and 1 <= int(word) <= number for word in words):
        return None
    return sorted({int(word) - 1 for word in words})


def go(work, root, ask):
    store = originals(root)
    files = sorted(path for path in store.rglob("*") if path.is_file()) if store.is_dir() else []
    if not files:
        print(f"There's nothing in {store.name}.")
        return 0
    print(f"{store.name}: {count(len(files), 'file')}, {sum(path.stat().st_size for path in files) / 1e9:.1f} GB. "
          "Reading them in full, which can take a while.", flush=True)
    games = {name: shrunk_games(root / name, system) for name, system in SYSTEMS.items()}
    offered = []
    for path in files:
        name = path.relative_to(store)
        try:
            before = version(path)
            game, after, why = proof(work, path, root, games.get(path.parent.name, {}))
        except OSError as error:
            game, after, why = None, None, explain(error)
        if game:
            offered.append((path, before, game, after))
            print(f"  {len(offered):>3}  {name}  ({path.stat().st_size / 1e9:.1f} GB, all of it is in {game.name})", flush=True)
        else:
            print(f"  keep {name}  ({why})", flush=True)
    if not offered:
        print("None of these can be made again from a finished game, so there's nothing to delete.")
        return 0
    print("The numbered ones can be made again from the finished game. After this, that game is your only copy here, unless you have a backup.")
    picked = pick(ask("Which ones to delete? Such as 1 3, or all. Enter for none: "), len(offered))
    if not picked:
        print("Nothing was deleted." if picked == [] else "That isn't one of the numbers. Nothing was deleted.")
        return 0
    chosen = [offered[index] for index in picked]
    size = sum(path.stat().st_size for path, *_ in chosen) / 1e9
    if ask(f"Delete {count(len(chosen), 'original')} for good, {size:.1f} GB? Type yes: ").strip().lower() != "yes":
        print("Nothing was deleted.")
        return 0
    kept = 0
    for path, before, game, after in chosen:
        try:
            if version(path) != before or version(game) != after:
                raise OSError("it or its game changed since it was checked")
            path.unlink()
            print(f"  deleted  {path.relative_to(store)}")
        except OSError as error:
            kept += 1
            print(f"  KEEP     {path.relative_to(store)}  ({explain(error)})")
    print(f"Done: {count(len(chosen) - kept, 'original')} deleted. {kept} kept.")
    return 1 if kept else 0


def main(args=None, root=ROOT, ask=input):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    try:
        with discs.Workspace() as work:
            return go(work, root, ask)
    except Busy:
        print("Another run is using the work folder, such as make auto. Try again when it's done.")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Nothing more was deleted.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
