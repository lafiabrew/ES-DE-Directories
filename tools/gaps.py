"""Say what these tools can't handle yet, with everything needed to teach them.

`make status` ends with the short version. `make gaps` prints a brief that an agent, or you, can act on.
"""

import collections
import re

import discs
from archives import ARCHIVES, open_archive
from files import Gap
from systems import ROOT, SYSTEMS

NOT_SYSTEMS = {"bios", "docs", "tools"}
# Files that belong beside games, or are still arriving.
FINE = {".txt", ".sav", ".srm", ".state", ".cfg", ".xml", ".m3u", ".jpg", ".png", ".mp4", ".nomedia", ".part", ".crdownload", ".tmp", ".sh"}
OTHER_ARCHIVES = {".rar", ".tar", ".gz", ".xz", ".bz2"}
LISTS = "https://github.com/libretro/libretro-database/tree/master/metadat"


def played_by_es_de(folder):
    """The file types that ES-DE opens in a folder, and whether it's an arcade system, from ES-DE's own notes."""
    notes = folder / "systeminfo.txt"
    text = notes.read_text(encoding="utf-8", errors="replace") if notes.exists() else ""
    types = re.search(r"Supported file extensions:\s*\n(.*)", text)
    arcade = re.search(r"Platform \(for scraping\):\s*\n.*arcade", text)
    return {word.lower() for word in types[1].split()} if types else set(), bool(arcade)


def look_inside(path):
    """What an archive holds, biggest first."""
    try:
        with open_archive(path) as archive:
            entries = sorted(archive.entries, key=lambda entry: -entry.size)
    except Exception as error:  # Whatever is wrong with it, the brief must still get printed.
        return [f"could not be opened: {error}"]
    names = [f"{entry.path} ({entry.size:,} bytes)" for entry in entries[:6]]
    return names + ([f"and {len(entries) - 6} more"] if len(entries) > 6 else [])


def reason(name, path, played, thorough):
    """Why a file can't be handled, or None if there's nothing to do for it."""
    suffix = path.suffix.lower()
    system = SYSTEMS.get(name)
    if suffix in FINE or path.name.startswith("."):
        return None
    if suffix in OTHER_ARCHIVES:
        return f"these tools can't open {suffix} files"
    if suffix in ARCHIVES:
        if not system:
            return "there's no rule for this folder"
        try:
            with open_archive(path) as archive:
                games, _, shrink = discs.sort_contents(archive, system)
                for cue in [entry for entry in games if shrink and thorough and entry.name.lower().endswith(".cue")]:
                    with archive.open(cue) as file:
                        list(discs.cue_lines(file.read().decode(errors="replace")))
        except Gap as gap:
            return str(gap)
        except Exception:  # Damaged, or 7-Zip is missing. `make status` says so.
            return None
        return None
    if system and (suffix in system.games or (system.shrunk and suffix == ".iso" in discs.disc_types(system))):
        return None
    if system and system.shrunk and suffix in (".cue", ".bin"):
        return "loose CD files aren't handled. In a .zip or .7z they are" if ".cue" in discs.disc_types(system) else "games on a CD aren't handled here, only .iso files"
    return None if suffix in played else f"neither ES-DE nor these tools know {suffix or 'files without a type'} here"


def find(root, thorough=False):
    """Everything that can't be handled, as {(folder, reason): files}. A thorough search reads every .cue, which takes a while."""
    gaps = collections.defaultdict(list)
    for folder in sorted(path for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")):
        if folder.name in NOT_SYSTEMS or not (folder / "systeminfo.txt").exists() and folder.name not in SYSTEMS:
            continue
        played, arcade = played_by_es_de(folder)
        if arcade:
            continue  # Arcade games are meant to stay zipped.
        for path in sorted(folder.iterdir()):
            if path.is_file() and (why := reason(folder.name, path, played, thorough)):
                gaps[folder.name, why].append(path)
    return gaps


def show_short(root):
    gaps = find(root)
    if gaps:
        print("Can't handle yet:")
        for (name, why), files in gaps.items():
            print(f"  {name}: {len(files)} {'file' if len(files) == 1 else 'files'}, such as {files[0].name}. {why[0].upper() + why[1:]}.")
        print("`make gaps` prints what an agent needs to add these.\n")


def show_brief(root):
    gaps = find(root, thorough=True)
    if not gaps:
        print("No gaps: these tools can handle everything in your folders.")
        return
    print(f"""\
# Teach the ROM tools {len(gaps)} new thing{'' if len(gaps) == 1 else 's'}

You're in a ROMs folder with tools in tools/. Read AGENTS.md, docs/how-it-works.md, docs/notes.md and tools/systems.py first.

Rules that must stay true:
- Nothing is deleted before its replacement has been read back and proven. Nothing is overwritten.
- Never add bios or an arcade folder. Never commit games, BIOS files or saves.
- Try everything on copies in a scratch folder first, never on the real files.
""")
    for (name, why), files in gaps.items():
        played, _ = played_by_es_de(root / name)
        print(f"## {name}: {len(files)} {'file' if len(files) == 1 else 'files'}\n\nWhy: {why}.\nFiles:")
        for path in files[:3]:
            print(f"- {path.relative_to(root)} ({path.stat().st_size:,} bytes)")
            if path.suffix.lower() in ARCHIVES:
                print("".join(f"    holds: {line}\n" for line in look_inside(path)), end="")
        if len(files) > 3:
            print(f"- and {len(files) - 3} more")
        print(f"ES-DE opens these types here: {' '.join(sorted(played)) or 'unknown'}")
        if name not in SYSTEMS:
            print(f"""To add it: a row in SYSTEMS in tools/systems.py, with the type of the game file inside the archive:
    "{name}": System((".type",), ("no-intro/<list>.dat",)),
Name lists are at {LISTS} (no-intro for cartridges, redump for discs).""")
        else:
            print(f'It has a rule already: {SYSTEMS[name]}. Extend that, or tools/discs.py or tools/archives.py.')
        print()
    print("""\
## When you're done

1. Add a test for each new thing to tools/test_*.py, and run `make test`.
2. Copy one of the files above to a scratch ROMs folder and run the new command there. Then check the result.
3. For discs: only turn on shrinking once a .chd has been seen playing on the handheld.
4. Run `make status` here. The gap should be gone.
5. Add what you learned to docs/notes.md, then commit and push.""")


if __name__ == "__main__":
    show_brief(ROOT)
