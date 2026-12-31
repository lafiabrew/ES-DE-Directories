"""Put a backup made by `make saves` back on the handheld.

Run it through the Makefile: `make restore`. It asks which backup and which emulator.
The saves that are there now get backed up first, and saves that aren't in the backup stay.
"""

import argparse
import collections
import datetime
import secrets
import shlex

from files import read, sha1
from roms import count
from saves import APPS, PLACES, back_up, backups, contents, is_open, local_name, look
from sync import Handheld, Problem
from systems import ROOT


def device_path(name):
    """Where a file in a backup belongs, below /sdcard. The opposite of saves.local_name."""
    label, rest = name.split("/", 1)
    return f"ROMs/{rest}" if label == "Beside games" else f"{PLACES[label][0]}/{rest}"


def choose(question, options, ask):
    for number, option in enumerate(options, 1):
        print(f"{number:3}  {option}")
    answer = ask(f"{question} Type its number, or press Enter to stop: ").strip()
    return int(answer) - 1 if answer.isdecimal() and 1 <= int(answer) <= len(options) else None


def put(handheld, source, path):
    """Copy one save over. It only replaces the one that's there once the copy has been checked."""
    target = f"/sdcard/{path}"
    folder, code = target.rsplit("/", 1)[0], secrets.token_hex(8)
    arrived, part = f"/data/local/tmp/restore-{code}", f"{folder}/.restore-{code}.part"
    try:
        handheld.push(source, arrived)
        handheld.shell(f"mkdir -p {shlex.quote(folder)} && cp {arrived} {shlex.quote(part)}")
        if handheld.shell(f"sha1sum < {shlex.quote(part)}")[:40] != sha1(read(source)).hex():
            raise Problem("the copy did not match")
        # Without the chmod, an app may be able to read the file, but not save to it.
        handheld.shell(f"chmod 666 {shlex.quote(part)}; mv -f {shlex.quote(part)} {shlex.quote(target)}")
    finally:
        handheld.shell(f"rm -f {arrived} {shlex.quote(part)}")


def restore(handheld, root, now, ask=input):
    stores = backups(root)[::-1]
    if not stores:
        print("There are no backups yet. make saves makes one.")
        return 1
    picked = choose("Which backup?", [store.name for store in stores], ask)
    if picked is None:
        print("Nothing was changed.")
        return 0
    store = stores[picked]
    saved = {name: checksum for name, checksum in contents(store).items() if name.split("/")[0] in APPS}
    labels = sorted(collections.Counter(name.split("/")[0] for name in saved).items())
    picked = choose("Which emulator?", [f"{label}: {count(number, 'file')}" for label, number in labels], ask)
    if picked is None:
        print("Nothing was changed.")
        return 0
    label = labels[picked][0]
    sums, private = look(handheld)
    now_there = {local_name(path): checksum for path, checksum in sums.items()}
    locked = {local_name(path) for path in private}
    wanted = {name for name in saved if name.startswith(f"{label}/") and now_there.get(name) != saved[name]}
    for name in sorted(wanted & locked):
        print(f"  can't    {name}: only {label} itself may change it")
    wanted -= locked
    if not wanted:
        print("The handheld already has these saves.")
        return 0
    for name in sorted(wanted):
        print(f"  {'REPLACE ' if name in now_there else 'add     '} {name}")
    if any(device_path(name).startswith("ROMs/") for name in wanted) and handheld.shell("[ -d /sdcard/ROMs ] && echo yes || true") != "yes":
        raise Problem("These saves belong in /sdcard/ROMs, which isn't there. If your games are on a microSD card now, copy them there by hand.")
    if is_open(handheld, label):
        raise Problem(f"{APPS[label]} is open, and could save over this. Close it fully, then run make restore again.")
    if ask(f"Put {count(len(wanted), 'file')} back? What's there now is backed up first. Type yes: ").strip().lower() != "yes":
        print("Nothing was changed.")
        return 0
    if now_there:
        back_up(handheld, root, now)
        newest = contents(backups(root)[-1])
        if any(newest.get(name) != now_there[name] for name in wanted & now_there.keys()):
            raise Problem("A save changed just now. Close the emulator, then run make restore again.")
    done = 0
    try:
        for name in sorted(wanted):
            put(handheld, store / name, device_path(name))
            done += 1
    finally:
        print(f"{done} of {count(len(wanted), 'file')} put back and checked.")
    return 0


def main(args=None, root=ROOT):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    try:
        return restore(Handheld(None), root, datetime.datetime.now())
    except (Problem, OSError) as error:
        print(f"Stopped: {error}")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nStopped.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
