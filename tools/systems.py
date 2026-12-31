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
    cds: bool = False  # Whether some of its games came on CDs, besides the DVDs that `chd` is for.
    rvz: bool = False  # For GameCube and Wii discs, which Dolphin's own tool shrinks.

    @property
    def shrunk(self):
        """The file type that discs get shrunk to, if they are."""
        return ".rvz" if self.rvz else ".chd" if self.chd else ""


# Never add bios or an arcade folder: emulators load those zips as they are.
SYSTEMS = {
    "gba": System((".gba",), ("no-intro/Nintendo - Game Boy Advance.dat",)),
    "gb": System((".gb", ".gbc"), ("no-intro/Nintendo - Game Boy.dat", "no-intro/Nintendo - Game Boy Color.dat")),
    "gbc": System((".gbc", ".gb"), ("no-intro/Nintendo - Game Boy Color.dat", "no-intro/Nintendo - Game Boy.dat")),
    # What ARMSX2 makes itself. Older emulators, such as NetherSX2, can't read this kind.
    # Never trim: the header of a disc with two layers only counts the first one.
    "ps2": System((".chd",), ("redump/Sony - PlayStation 2.dat",), chd=("createdvd", "-hs", "16384", "-c", "zstd"), cds=True),
    "psp": System((".chd",), ("redump/Sony - PlayStation Portable.dat", "no-intro/Sony - PlayStation Portable (PSN).dat"),
                  chd=("createdvd", "-hs", "2048", "-c", "zstd"), trim=True),
    "psx": System((".chd", ".pbp"), ("redump/Sony - PlayStation.dat",), chd=("createcd",)),
    "wiiu": System((".wua",)),
    # Not tried on the handheld yet. Every result is still compared with the original disc.
    "gc": System((".rvz",), ("redump/Nintendo - GameCube.dat",), rvz=True),
    "wii": System((".rvz",), ("redump/Nintendo - Wii.dat",), rvz=True),
    "dreamcast": System((".chd",), ("redump/Sega - Dreamcast.dat",), chd=("createcd",)),
    "saturn": System((".chd",), ("redump/Sega - Saturn.dat",), chd=("createcd",)),
    "segacd": System((".chd",), ("redump/Sega - Mega-CD - Sega CD.dat",), chd=("createcd",)),
    "n3ds": System((".3ds", ".cci", ".cxi", ".3dsx", ".zcci", ".zcxi", ".z3dsx")),
    # Cartridges are only unpacked. Not tried on the handheld yet.
    "nes": System((".nes",), ("no-intro/Nintendo - Nintendo Entertainment System.dat",)),
    "snes": System((".sfc", ".smc"), ("no-intro/Nintendo - Super Nintendo Entertainment System.dat",)),
    "n64": System((".z64", ".n64", ".v64"), ("no-intro/Nintendo - Nintendo 64.dat",)),
    "nds": System((".nds",), ("no-intro/Nintendo - Nintendo DS.dat",)),
    "genesis": System((".md", ".gen"), ("no-intro/Sega - Mega Drive - Genesis.dat",)),
    "mastersystem": System((".sms",), ("no-intro/Sega - Master System - Mark III.dat",)),
    "gamegear": System((".gg",), ("no-intro/Sega - Game Gear.dat",)),
    "xbox": System((".iso", ".xiso"), ("redump/Microsoft - Xbox.dat",)),
}

if __name__ == "__main__":
    print(*SYSTEMS)  # For the Makefile.
