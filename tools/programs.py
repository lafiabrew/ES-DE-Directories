"""Check which programs these tools need, and install the missing ones after asking.

Run it through the Makefile: `make setup`.
"""

import argparse
import glob
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import discs
from sync import WINGET
from systems import ROOT

WHY = {"7z": "unpacking", "chdman": "shrinking discs", "dolphin-tool": "shrinking GameCube and Wii discs", "adb": "reaching the handheld",
       "notify-send": "telling you when a download needs you"}
# How each package manager installs, and what it calls the package of each program.
MANAGERS = {
    "apt-get": (("apt-get", "install"), {"7z": "7zip", "chdman": "mame-tools", "dolphin-tool": "dolphin-emu", "adb": "adb", "notify-send": "libnotify-bin"}),
    "dnf": (("dnf", "install"), {"7z": "7zip", "chdman": "mame-tools", "dolphin-tool": "dolphin-emu-tool", "adb": "android-tools", "notify-send": "libnotify"}),
    "pacman": (("pacman", "-S", "--needed"), {"7z": "7zip", "chdman": "mame-tools", "dolphin-tool": "dolphin-emu", "adb": "android-tools", "notify-send": "libnotify"}),
}
WINDOWS_ADB = "In PowerShell: winget install Google.PlatformTools"


def on_windows():
    return bool(shutil.which("powershell.exe"))


def manager():
    """This system's package manager, or None if it isn't known or the system can't be changed with it."""
    if Path("/run/ostree-booted").exists() or shutil.which("steamos-readonly"):
        return None
    return next((name for name in MANAGERS if shutil.which(name)), None)


def is_here(program):
    if program == "adb" and on_windows():
        return bool(shutil.which("adb") or shutil.which("adb.exe") or glob.glob(WINGET))
    return bool(discs.program(program))


def command(programs):
    """What installs these programs, or None."""
    if not (name := manager()):
        return None
    install, packages = MANAGERS[name]
    return [*([] if os.geteuid() == 0 else ["sudo"]), *install, *(packages[program] for program in programs)]


def how(program):
    """How to install one program, in words."""
    if program == "adb" and on_windows():
        return WINDOWS_ADB
    found = command([program])
    return shlex.join(found) if found else "install it the way your system does"


def wanted(root):
    has_discs = any((root / name).is_dir() and any(path.suffix.lower() != ".txt" for path in (root / name).iterdir()) for name in ("gc", "wii"))
    return ["7z", "chdman", *(["dolphin-tool"] if has_discs else []), "adb", *([] if on_windows() else ["notify-send"])]


def yes(question):
    return sys.stdin.isatty() and input(f"{question} [y/n] ").strip().lower() in ("y", "yes")


def finish(missing):
    print(f"\nStill missing: {', '.join(missing)}." if missing else "\nEverything is installed. make doctor checks the rest.")
    return 1 if missing else 0


def main(args=None, root=ROOT, ask=yes):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    todo = []  # What this can't install.
    if sys.version_info < (3, 12):
        todo.append("Python 3.12")
        print("  FIX    Python is older than 3.12. A newer version of your system has a newer one")
    missing = []
    for program in wanted(root):
        here = is_here(program)
        missing += [] if here else [program]
        print(f"  {'ok' if here else 'FIX':<6} {program}, for {WHY[program]}")
    if "adb" in missing and on_windows():
        missing.remove("adb")
        todo.append("adb")
        print(f"\nadb has to be on the Windows side. {WINDOWS_ADB}")
    if not missing:
        return finish(todo)
    install = command(missing)
    if not install:
        print("\nThis can't install them on your system. Install them yourself. On a Steam Deck or another system that can't be changed, use Distrobox.")
        return 1
    # Debian and Ubuntu need a fresh list of packages first.
    steps = [*([[*install[:install.index("apt-get")], "apt-get", "update"]] if "apt-get" in install else []), install]
    print("\nThis installs what's missing:\n" + "\n".join(f"  {shlex.join(step)}" for step in steps))
    if not ask("Run it now?"):
        print("Nothing was installed.")
        return 1
    for step in steps:
        subprocess.run(step)
    return finish([*todo, *(program for program in missing if not is_here(program))])


if __name__ == "__main__":
    raise SystemExit(main())
