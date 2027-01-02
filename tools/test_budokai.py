"""Tests for budokai.py, with a pretend game. They don't touch a handheld."""

import contextlib
import io
import os
import re
import shutil
import subprocess
import unittest
from unittest import mock

import budokai
from sync import Problem

SCREENS = 'Display 4630 (HWC display 0): port=131\nDisplay 4631 (HWC display 3): port=132'
INPUTS = 'add device 1: /dev/input/event9\n  name:     "Odin Controller"\nadd device 2: /dev/input/event10\n  name:     "ODIN Station Virtual Mouse"'


class Pretend:
    """Shows one screen after another, and remembers what was pressed."""

    def __init__(self, *screens, end="end 70.7s frames 1859 foe 0 me 107 seen true"):
        self.screens, self.end, self.did = list(screens), end, []
        self.flash = []  # Screens that show by themselves after a fight, before the one that stays.

    def shell(self, command):
        if command.startswith("dumpsys"):
            return SCREENS
        if command.startswith("getevent"):
            return INPUTS
        if budokai.FIGHTER not in command:
            return ""
        asked = command.split(f"{budokai.FIGHTER} ")[1]
        if asked == "screen":
            if self.flash and "140" in self.did:
                return f"{self.flash.pop(0)} 3"
            return f"{self.screens[0]} 3"
        self.did.append(asked.split(" ")[0])
        if asked.startswith("press") and len(self.screens) > 1:
            self.screens.pop(0)
        return f"fight on\n{self.end}" if asked.startswith("140") else ""


class BudokaiTest(unittest.TestCase):
    def setUp(self):
        clock = iter(range(0, 10 ** 6, 5))
        for target, change in ((budokai.time, {"sleep": lambda _: None, "monotonic": lambda: next(clock)}),):
            patch = mock.patch.multiple(target, **change)
            patch.start()
            self.addCleanup(patch.stop)

    def play(self, pretend, fights=1):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            budokai.play(budokai.Game(pretend), fights)
        return said.getvalue()

    def test_a_win_is_counted(self):
        pretend = Pretend("bracket", "bracket")
        self.assertIn("1 of 1 won", self.play(pretend))
        self.assertEqual(pretend.did, ["press", "140", "won"])

    def test_a_loss_is_counted(self):
        pretend = Pretend("bracket", "sorry")
        said = self.play(pretend)
        self.assertIn("0 of 1 won", said)
        self.assertIn("Goku 107, opponent 0", said)
        self.assertEqual(pretend.did[-1], "lost")

    def test_a_bracket_that_only_flashes_up_is_a_loss(self):
        pretend = Pretend("bracket", "sorry")
        pretend.flash = ["unknown", "bracket", "bracket"]
        self.assertIn("0 of 1 won", self.play(pretend))
        self.assertEqual(pretend.did, ["press", "140", "lost"])

    def test_it_finds_its_way_from_the_menu(self):
        pretend = Pretend("menu", "level", "character", "custom", "bracket", "bracket")
        self.play(pretend)
        self.assertEqual(pretend.did, ["press"] * 5 + ["140", "won"])

    def test_nothing_is_pressed_on_an_unknown_screen(self):
        pretend = Pretend("unknown")
        with self.assertRaises(Problem):
            self.play(pretend)
        self.assertEqual(pretend.did, [])

    def test_an_unknown_screen_after_a_fight_is_not_counted(self):
        pretend = Pretend("bracket", "unknown")
        with self.assertRaises(Problem):
            self.play(pretend)
        self.assertEqual(pretend.did, ["press", "140"])

    def test_it_stops_when_no_fight_starts(self):
        with self.assertRaisesRegex(Problem, "No fight started"):
            self.play(Pretend("bracket", end="end 45.0s frames 9 foe 0 me 0 seen false"))

    def test_it_finds_the_screen_and_controller(self):
        self.assertEqual(budokai.find_screen(SCREENS), "4630")
        self.assertEqual(budokai.find_controller(INPUTS), "/dev/input/event9")
        for find in (budokai.find_screen, budokai.find_controller):
            with self.assertRaises(Problem):
                find("")

    def test_fights_has_to_be_a_number(self):
        for wrong in ("0", "-1", "many"):
            with contextlib.redirect_stdout(io.StringIO()) as said:
                self.assertEqual(budokai.main([f"--fights={wrong}"]), 1)
            self.assertIn("FIGHTS=5", said.getvalue())

    def test_each_menu_has_a_full_grid(self):
        grids = re.findall(r'"([\w ]+)": +"([0-9a-f]+)"', (budokai.SOURCE / "screens.go").read_text())
        self.assertEqual({name for name, _ in grids}, {"sorry", "menu", "level", "bracket", "bracket final"})
        self.assertEqual({len(grid) for _, grid in grids}, {16 * 9 * 3 * 2})

    @unittest.skipUnless(shutil.which("go"), "needs Go")
    def test_the_fighter_has_no_mistakes_go_can_see(self):
        result = subprocess.run(["go", "vet", "."], cwd=budokai.SOURCE, capture_output=True, text=True,
                                env={**os.environ, "CGO_ENABLED": "0", "GOOS": "android", "GOARCH": "arm64"})
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("go"), "needs Go")
    def test_the_fighter_recognises_its_menus(self):
        result = subprocess.run(["go", "test", "."], cwd=budokai.SOURCE, capture_output=True, text=True,
                                env={**os.environ, "CGO_ENABLED": "0"})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
