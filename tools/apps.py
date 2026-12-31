"""Show which emulators are on the handheld, and which consoles have none. Changes nothing.

Run it through the Makefile: `make apps`.
"""

import argparse

from saves import EMULATORS
from sync import Handheld, Problem, has_games
from systems import ROOT, SYSTEMS

# The app we'd start with for each console, as in docs/consoles.md, and RetroArch's core if that's the one.
FIRST = {
    "gba": "RetroArch, with mGBA", "gb": "RetroArch, with Gambatte", "gbc": "RetroArch, with Gambatte", "psx": "DuckStation", "ps2": "ARMSX2",
    "psp": "PPSSPP", "gc": "Dolphin", "wii": "Dolphin", "dreamcast": "RetroArch, with Flycast", "saturn": "RetroArch, with Beetle Saturn",
    "segacd": "RetroArch, with Genesis Plus GX", "n3ds": "Azahar", "wiiu": "Fractal", "xbox": "hakuX",
    "nes": "RetroArch, with Mesen", "snes": "RetroArch, with Snes9x", "n64": "M64Plus FZ", "nds": "melonDS",
    "genesis": "RetroArch, with Genesis Plus GX", "mastersystem": "RetroArch, with Genesis Plus GX", "gamegear": "RetroArch, with Genesis Plus GX",
}
# What each app plays, by how its name starts. RetroArch isn't here: that depends on its cores, which can't be seen over USB.
PLAYS = {
    "PPSSPP": ("psp",), "DuckStation": ("psx",), "ePSXe": ("psx",), "FPse": ("psx",), "ARMSX2": ("ps2",),
    "Dolphin": ("gc", "wii"), "Azahar": ("n3ds",), "Lime3DS": ("n3ds",), "Mandarine": ("n3ds",), "Citra": ("n3ds",),
    "Fractal": ("wiiu",), "Cemu": ("wiiu",), "hakuX": ("xbox",), "X1-Box": ("xbox",), "Flycast": ("dreamcast",), "Redream": ("dreamcast",),
    "Yaba Sanshiro": ("saturn",), "Saturn.emu": ("saturn",), "Pizza Boy GBA": ("gba",), "Pizza Boy GBC": ("gb", "gbc"),
    "DraStic": ("nds",), "melon": ("nds",), "M64Plus": ("n64",),
    "NetherSX2": (),  # It can't read the .chd files that `make ps2` makes.
}


def report(installed, wanted):
    """Lines to print, for the apps on the handheld and the consoles with games here."""
    names = sorted({name for app, (name, _) in EMULATORS.items() if app in installed})
    yield f"Emulators on the handheld: {', '.join(names) or 'none that these tools know'}"
    retroarch, lacking = any(name.startswith("RetroArch") for name in names), []
    for console in wanted:
        own = [name for name in names if any(name.startswith(start) and console in plays for start, plays in PLAYS.items())]
        if own:
            yield f"  ok     {console}: {' or '.join(own)}"
        elif retroarch and FIRST[console].startswith("RetroArch"):
            yield f"  check  {console}: {FIRST[console]}. Whether it has that core can't be seen from here"
        else:
            lacking.append(console)
            yield f"  NONE   {console}: we'd start with {FIRST[console]}" + (". RetroArch may play it too, with the right core" if retroarch else "")
    if any(name.startswith("NetherSX2") for name in names):
        yield "NetherSX2 can't read the PlayStation 2 files that make ps2 makes."
    if not wanted:
        yield "There are no games here yet, so there's nothing to compare."
    elif lacking:
        yield f"No app yet for {', '.join(lacking)}. See docs/consoles.md for where to get one."


def main(args=None, root=ROOT):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    try:
        said = Handheld(None).shell("pm list packages 2>/dev/null; true")
    except Problem as error:
        print(error)
        return 1
    installed = {line.strip().removeprefix("package:") for line in said.splitlines()}
    if not installed:
        print("The handheld didn't say which apps it has.")
        return 1
    wanted = [name for name in SYSTEMS if (root / name).is_dir() and has_games(root / name)]
    print("\n".join(report(installed, wanted)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
