"""Tests for apps.py. Nothing here touches a real handheld."""

import re
import unittest
from unittest import mock

import apps
from saves import EMULATORS
from systems import ROOT, SYSTEMS
from test_library import Case


class AppsTest(Case):
    def test_every_console_has_an_app_and_every_name_is_known(self):
        self.assertEqual(apps.FIRST.keys(), SYSTEMS.keys())
        names = [name for name, _ in EMULATORS.values()]
        for start, plays in apps.PLAYS.items():
            self.assertTrue(any(name.startswith(start) for name in names), start)
            self.assertLessEqual({*plays}, {*SYSTEMS})

    def test_it_matches_the_table_in_the_docs(self):
        table = (ROOT / "docs/consoles.md").read_text(encoding="utf-8").split("## Which app plays it")[1].split('\n\n"Not yet"')[0]
        rows = [line for line in table.splitlines() if line.startswith("|")]
        for console, app in apps.FIRST.items():
            row = next(row for row in rows if f"`{console}`" in row)
            self.assertIn(re.split(",| ", app)[0], row, console)

    def test_the_report(self):
        text = "\n".join(apps.report({"com.retroarch", "org.ppsspp.ppsspp", "xyz.aethersx2.android", "com.android.chrome"}, ["psp", "gba", "ps2"]))
        self.assertIn("Emulators on the handheld: NetherSX2, PPSSPP, RetroArch\n", text)
        self.assertIn("  ok     psp: PPSSPP", text)
        self.assertIn("  check  gba: RetroArch, with mGBA", text)
        self.assertIn("  NONE   ps2: we'd start with ARMSX2. RetroArch may", text)
        self.assertIn("No app yet for ps2.", text)

    def test_the_variants_we_picked_are_known(self):
        text = "\n".join(apps.report({"io.github.rfandango.azahar", "io.github.krystovirus.dolphinduo"}, ["n3ds", "gc"]))
        self.assertIn("  ok     n3ds: Azahar RF", text)
        self.assertIn("  ok     gc: Dolphin Duo", text)

    def test_it_only_asks_for_the_list(self):
        (self.psx / "a.chd").write_bytes(b"x")
        with mock.patch.object(apps, "Handheld") as handheld:
            handheld.return_value.shell.return_value = "package:com.github.stenzek.duckstation"
            code, output = self.say(apps.main, [], self.root)
            self.assertEqual((code, len(handheld.return_value.mock_calls)), (0, 1))
            self.assertIn("  ok     psx: DuckStation", output)
            handheld.return_value.shell.return_value = ""
            self.assertEqual(self.say(apps.main, [], self.root)[0], 1)


if __name__ == "__main__":
    unittest.main()
