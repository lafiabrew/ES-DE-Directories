"""Play the World Tournament in Dragon Ball Z: Budokai by itself, on an AYN Thor.

Run it through the Makefile: `make budokai`, or `make budokai FIGHTS=5`.
The fighter in tools/fighter runs on the handheld. It only looks at the screen and presses buttons.
"""

import argparse
import contextlib
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import discs
from files import Busy, only_one
from sync import Handheld, Problem

SOURCE = Path(__file__).resolve().parent / "fighter"
FIGHTER = "/data/local/tmp/thorbot"
PICTURES = "/data/local/tmp/thorframes"  # Small pictures of the last fight, to see what went wrong.
CONTROLLER = "Odin Controller"
PATIENCE = 45  # Seconds to wait for a menu.
STAYS = 6  # Seconds the bracket has to stay after a fight, to count as a win.


def build():
    """Compile the fighter for the handheld."""
    go = shutil.which("go") or shutil.which("go", path=Path.home() / ".local/go/bin")
    if not go:
        raise Problem("This needs Go, to build the fighter: https://go.dev/dl")
    target = discs.WORK / "fighter"
    result = subprocess.run([go, "build", "-trimpath", "-o", str(target), "."], cwd=SOURCE, capture_output=True, text=True,
                            env={**os.environ, "CGO_ENABLED": "0", "GOOS": "android", "GOARCH": "arm64"})
    if result.returncode:
        raise Problem(f"The fighter didn't build: {result.stderr.strip()[:300]}")
    return target


def find_screen(listing):
    """The top screen's number, which is different on each handheld."""
    found = re.search(r"^Display (\d+) \(HWC display 0\)", listing, re.M)
    if not found:
        raise Problem("Can't tell which screen the game is on.")
    return found[1]


def find_controller(listing):
    found = re.search(rf'(/dev/input/event\d+)\s+name:\s+"{CONTROLLER}"', listing)
    if not found:
        raise Problem(f'No "{CONTROLLER}" found. Only the AYN Thor was tried.')
    return found[1]


class Game:
    def __init__(self, handheld):
        self.handheld = handheld
        screen = find_screen(handheld.shell("dumpsys SurfaceFlinger --display-id"))
        controller = find_controller(handheld.shell("getevent -pl 2>/dev/null"))
        self.command = f"SCREEN={screen} PAD={controller} {FIGHTER}"

    def fighter(self, arguments):
        return self.handheld.shell(f"{self.command} {arguments}")

    def press(self, button, pause):
        self.fighter(f"press {button}")
        time.sleep(pause)

    def screen(self):
        """Wait until the same menu is seen twice in a row, or give up."""
        until, last = time.monotonic() + PATIENCE, None
        while time.monotonic() < until:
            seen = self.fighter("screen").split(" ")[0]
            if seen == last != "unknown":
                return seen
            last = seen
            time.sleep(1.5)
        return "unknown"

    def after_fight(self):
        """The screen a fight leads to. The bracket also shows for about 2 seconds after a loss, so it has to stay."""
        screen = self.screen()
        until = time.monotonic() + STAYS
        while screen == "bracket" and time.monotonic() < until:
            screen = self.screen()
        return screen

    def to_bracket(self):
        """Go through the menus to the next match. It never presses anything on a screen it doesn't know."""
        for _ in range(6):
            screen = self.screen()
            if screen == "bracket":
                return
            if screen == "sorry":
                self.press("B", 5)
            elif screen == "menu":
                self.press("B", 3)
            elif screen == "level":
                for pause in (3.5, 1.5, 5):  # Novice, Goku, Custom.
                    self.press("B", pause)
            else:
                break
        raise Problem("This isn't a screen it knows, so it stopped. Open World Tournament in the game's menu, and try again.")

    def fight(self):
        """Fight one match. Returns whether it was won, and the fighter's last line."""
        self.press("B", 1.5)
        self.handheld.shell(f"mkdir -p {PICTURES} && rm -f {PICTURES}/*.png")
        end = self.fighter(f"140 {PICTURES}").split("\n")[-1]
        if not end.endswith("seen true"):
            raise Problem(f"No fight started. The fighter said: {end[:200]}")
        screen = self.after_fight()
        if screen == "unknown":
            raise Problem("The fight is over, but the next screen is new to it, so this one isn't counted. Have a look at the handheld.")
        won = screen == "bracket"
        self.fighter("won" if won else "lost")
        return won, end


def play(game, fights):
    won = 0
    for number in range(1, fights + 1):
        game.to_bracket()
        print(f"Fight {number} of {fights}", end=": ", flush=True)
        victory, end = game.fight()
        won += victory
        health = re.search(r"foe (\d+) me (\d+)", end)
        print("won" if victory else "lost", f"(health left: Goku {health[2]}, opponent {health[1]}, of 300)" if health else "", flush=True)
    print(f"{won} of {fights} won.")


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fights", default="", help="how many to play. Normally 1")
    fights = parser.parse_args(args).fights or "1"
    if not fights.isdecimal() or not int(fights):
        print("FIGHTS has to be a number, such as FIGHTS=5.")
        return 1
    try:
        with only_one(discs.WORK / "budokai.lock"):
            handheld = Handheld(None)
            handheld.push(build(), f"{FIGHTER}.new")
            handheld.shell(f"chmod 755 {FIGHTER}.new && mv {FIGHTER}.new {FIGHTER}")
            try:
                play(Game(handheld), int(fights))
            finally:
                # Stopping adb doesn't stop the fighter, and it lets go of the buttons when it's told to end.
                with contextlib.suppress(Problem):
                    handheld.shell("pkill -TERM thorbot || true")
    except Problem as error:
        print(error)
        return 1
    except Busy:
        print("It's already playing.")
        return 1
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
