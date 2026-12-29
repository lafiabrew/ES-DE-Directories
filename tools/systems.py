"""Every system these tools handle.

To add one, add a row to SYSTEMS. The commands, the name lists and the tests all follow from it.
`make gaps` prints what you need to know for a folder that has no row yet.
"""

from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent  # The ROMs folder, which holds gba, psp and so on.


class System(NamedTuple):
    games: tuple  # File types that are ready to play.
    lists: tuple = ()  # Where the official names come from, in libretro-database/metadat.
    chd: tuple = ()  # For discs that get shrunk: the chdman command, checked on the real player.
    trim: bool = False  # Whether rips can have extra data after the end of the disc, which is left out.


# Never add bios or an arcade folder: emulators load those zips as they are.
SYSTEMS = {
    "gba": System((".gba",), ("no-intro/Nintendo - Game Boy Advance.dat",)),
    "gbc": System((".gbc", ".gb"), ("no-intro/Nintendo - Game Boy Color.dat", "no-intro/Nintendo - Game Boy.dat")),
    # What ARMSX2 makes itself. Older emulators, such as NetherSX2, can't read this kind.
    # Never trim: the header of a disc with two layers only counts the first one.
    "ps2": System((".chd",), ("redump/Sony - PlayStation 2.dat",), chd=("createdvd", "-hs", "16384", "-c", "zstd")),
    "psp": System((".chd",), ("redump/Sony - PlayStation Portable.dat", "no-intro/Sony - PlayStation Portable (PSN).dat"),
                  chd=("createdvd", "-hs", "2048", "-c", "zstd"), trim=True),
    "psx": System((".chd", ".pbp"), ("redump/Sony - PlayStation.dat",), chd=("createcd",)),
    "wiiu": System((".wua",)),
    "xbox": System((".iso", ".xiso"), ("redump/Microsoft - Xbox.dat",)),
}

if __name__ == "__main__":
    print(*SYSTEMS)  # For the Makefile.
