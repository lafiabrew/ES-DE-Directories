"""Carry on with `make auto` whenever you log in to Windows.

Run it through the Makefile: `make startup`, or `make startup OFF=1` to turn it off.
It adds one small file to your Windows Startup folder.
"""

import argparse
import os
import shutil

from systems import ROOT
from windows import linux_path, powershell

NAME = "ROM queue.cmd"
MARK = "rem Made by make startup"


def script(root, distro):
    # The window stays open, minimized, because WSL shuts down once Windows has nothing running in it.
    folder = str(root).replace("%", "%%")
    return "\r\n".join(["@echo off", MARK, "chcp 65001 >nul",
                        f'start "ROM queue" /min wsl.exe -d "{distro}" --cd "{folder}" -- bash -lc "python3 -B tools/auto.py hold"', ""])


def switch(root, folder, distro, off=False):
    path = folder / NAME
    if path.exists() and MARK not in path.read_text(encoding="utf-8", errors="replace"):
        print(f"There's another {NAME} in {folder}, so nothing was changed.")
        return 1
    if off:
        path.unlink(missing_ok=True)
        print("Off. make auto only starts when you run it.")
        return 0
    path.write_bytes(script(root, distro).encode())
    print("On. When you log in to Windows, make auto carries on if there's anything on the list.\n"
          "Leave the small window it opens alone. To turn this off: make startup OFF=1")
    return 0


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--off", default="")
    options = parser.parse_args(args)
    distro = os.environ.get("WSL_DISTRO_NAME")
    if not distro or not shutil.which("powershell.exe"):
        print("This only works in WSL on Windows.")
        return 1
    return switch(root, linux_path(powershell('[Environment]::GetFolderPath("Startup")')), distro, bool(options.off))


if __name__ == "__main__":
    raise SystemExit(main())
