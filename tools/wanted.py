"""Find the games on your RetroAchievements "Want to Play" list on Vimm, and add them to downloads.txt after asking.

Run it through the Makefile: `make wanted`, then `make download`.
It only picks a release that RetroAchievements says its achievements work with.
"""

import argparse
import re
import sys
import time

import achievements
import vimm
from names import Problem, explain
from systems import ROOT

USER = achievements.KEY.with_name("retroachievements-user")
# RetroAchievements' number for each console, and Vimm's name for it.
CONSOLES = {1: "Genesis", 2: "N64", 3: "SNES", 4: "GB", 5: "GBA", 6: "GBC", 7: "NES", 9: "SegaCD", 11: "SMS", 12: "PS1", 15: "GG",
            16: "GameCube", 18: "DS", 19: "Wii", 21: "PS2", 39: "Saturn", 40: "Dreamcast", 41: "PSP"}
REGIONS = ("USA", "World", "Europe")  # The order to prefer releases in, when achievements work with several.
MOST = 500  # The site gives no more at once.


def get_user():
    if USER.exists():
        return USER.read_text(encoding="utf-8").strip()
    if not sys.stdin.isatty():
        raise Problem("your RetroAchievements username isn't saved yet. Run `make wanted` in a terminal, and it asks for it")
    if user := input(f"Your RetroAchievements username, which is then saved in {USER}: ").strip():
        return user
    raise Problem("no username was given")


def get_wanted(user, key):
    games = []
    while True:
        page = achievements.ask_site("GetUserWantToPlayList", key, u=user, c=MOST, o=len(games))
        if not isinstance(page, dict) or not isinstance(page.get("Results"), list):
            raise Problem("RetroAchievements sent something other than a Want to Play list")
        games += page["Results"]
        if not page["Results"] or len(games) >= page.get("Total", 0):
            return games


def releases(files):
    """The official names of the unchanged releases that a set works with, the preferred region first."""
    names = {re.sub(r"\.\w{2,4}$", "", file["Name"]) for file in files if file.get("Name") and not file.get("PatchUrl")}
    names = [name for name in names if " (" in name]

    def place(name):
        regions = name.split(" (")[1].rstrip(")").split(", ")
        return min((REGIONS.index(region) for region in regions if region in REGIONS), default=len(REGIONS)), name

    return sorted(names, key=place)


def owned(title, folder, names, root):
    """A game that's here already, or None. Any release counts: `make achievements` says whether it's the right one."""
    folders = ("gb", "gbc") if folder in ("gb", "gbc") else (folder,)
    titles = {achievements.simplify(name) for name in (title, *names)}
    return next((path.name for name in folders for path in sorted((root / name).glob("*"))
                 if path.name != "systeminfo.txt" and achievements.simplify(path.stem) in titles), None)


def match(game, key, root):
    """Find one game's page. Returns (folder, name, number), or says why not and returns None."""
    title, console = game["Title"], CONSOLES.get(game["ConsoleID"])
    if not console:
        return print(f"  skipped  {title}  ({game.get('ConsoleName', 'its console')} isn't one these tools can look after)")
    if title.startswith("~"):
        return print(f"  skipped  {title}  (not an official release)")
    folder = vimm.FOLDERS[console]
    if here := owned(title, folder, (), root):
        return print(f"  here     {folder}/{here}")
    time.sleep(vimm.PAUSE)
    answer = achievements.ask_site("GetGameHashes", key, i=game["ID"])
    names = releases(answer.get("Results") or [] if isinstance(answer, dict) else [])
    if here := owned(title, folder, names, root):
        return print(f"  here     {folder}/{here}")
    results = {}
    for name in names:
        asked = name.split(" (")[0]
        if asked not in results:
            time.sleep(vimm.PAUSE)
            results[asked] = vimm.search(console, asked)
        same = [found for found in results[asked] if vimm.is_same(name, found)]
        if len(same) == 1:
            print(f"  found    {folder}/{name}", flush=True)
            return folder, name, same[0].number
    why = "no page is certainly a release that its achievements work with" if names else "RetroAchievements names no official release for it"
    print(f"  unsure   {folder}/{title}  ({why}. See https://retroachievements.org/game/{game['ID']}/hashes)", flush=True)
    for found in list(dict.fromkeys(found for some in results.values() for found in some))[:5]:
        print(f"             {found}")


def main(args=None, root=ROOT, confirm=vimm.confirm):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    found, code = [], 0
    try:
        user, (key, is_new) = get_user(), achievements.get_key()
        games = get_wanted(user, key)
        if is_new:  # Only save what worked.
            achievements.save(achievements.KEY, key.encode(), 0o600)
        achievements.save(USER, user.encode())
        print(f"Games on your Want to Play list: {len(games)}", flush=True)
        for game in games:
            if page := match(game, key, root):
                found.append(page)
    except (Problem, vimm.Stuck, OSError, ValueError, KeyError) as error:
        print(f"Stopped: {explain(error)}")
        code = 1
    if not found:
        print("Nothing to add.")
        return code
    if not confirm(f"Add {len(found)} to {vimm.LIST}?"):
        print("Nothing was added.")
        return code
    queue = vimm.Queue(root)
    added = sum(vimm.add_page(queue, root, *page) for page in found)
    print(f"Added {added} to {vimm.LIST}." + (" Next: make download" if added else ""))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
