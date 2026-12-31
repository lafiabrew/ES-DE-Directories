"""Show how full the handheld is, and choose what `make sync` leaves off it.

Run it through the Makefile: `make space`, `make space LEAVE="xbox"` or `make space COPY="xbox"`.
It never deletes anything from the handheld.
"""

import argparse
import collections

import vimm
from roms import count
from sync import LEFT_OUT, Handheld, Problem, chosen, is_left_out, left_out, ready_games
from systems import ROOT, SYSTEMS

SPARE = 20e9  # Bytes to keep free, for saves and updates.


def change(root, leave, copy):
    lines = [line for line in left_out(root) if line.casefold() != copy.strip().casefold()]
    if leave.strip() and leave.strip() not in lines:
        lines.append(leave.strip())
    (root / LEFT_OUT).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def still_coming(root, skip):
    """Guess how much the download list will add. Returns (bytes, pages it couldn't guess for)."""
    sizes = {name: [path.stat().st_size for path in ready_games(name, root)] for name in SYSTEMS}
    mean = {name: sum(each) / len(each) for name, each in sizes.items() if each}
    waiting = [item.folder for item in vimm.Queue(root).waiting()]
    known = [mean[name] for name in waiting if name in mean and name not in skip]
    unknown = sum(name is None or name not in mean for name in waiting if name not in skip)
    return sum(known) + (unknown * sum(known) / len(known) if known else 0), 0 if known else unknown


def show(handheld, root):
    there, number = collections.Counter(), collections.Counter()
    names = set()
    for path, size in handheld.files(handheld.device).items():
        folder, _, rest = path.partition("/")
        if rest:
            there[folder] += size
            number[folder] += 1
            names.add(path.casefold())
    for folder, size in there.most_common():
        if size >= 50e6:
            print(f"  {folder:<18} {size / 1e9:7.1f} GB  {count(number[folder], 'file')}")
    skip, free = left_out(root), handheld.free()
    to_copy = sum(path.stat().st_size for name in SYSTEMS for path in ready_games(name, root)
                  if f"{name}/{path.name}".casefold() not in names and not is_left_out(name, path, skip))
    coming, unsure = still_coming(root, skip)
    print(f"Free: {free / 1e9:.0f} GB. Ready to copy: {to_copy / 1e9:.0f} GB. Still on the download list: "
          + (f"can't tell for {count(unsure, 'page')}." if unsure else f"about {coming / 1e9:.0f} GB, going by the games you have."))
    if skip:
        print(f"Left off the handheld: {', '.join(skip)}")
    if to_copy + coming > free - SPARE:
        print('IT WON\'T ALL FIT. Leave something off, such as: make space LEAVE="xbox"')
        return 1
    print("That should fit.")
    return 0


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--leave", default="", help="a console, or a game such as ps2/Burnout*")
    parser.add_argument("--copy", default="", help="a line to take off that list again")
    options = parser.parse_args(args)
    if options.leave.strip() or options.copy.strip():
        change(root, options.leave, options.copy)
        print(f"make sync now leaves off: {', '.join(left_out(root)) or 'nothing'}. What's on the handheld already stays there.")
    try:
        return show(Handheld(chosen(root)), root)
    except Problem as error:
        print(error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
