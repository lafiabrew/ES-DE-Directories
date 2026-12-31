"""Tests for gaps.py: what can't be handled is named, and what's fine isn't."""

import contextlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import gaps
import roms

NOTES = "System name:\n{}\n\nSupported file extensions:\n{}\n\nPlatform (for scraping):\n{}\n"


class GapsTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        for name, types, platform in (("gba", ".gba .GBA .zip", "gba"), ("pcengine", ".pce .PCE .sgx .7z .zip", "pcengine"),
                                      ("mame", ".zip .7z", "arcade"), ("psx", ".chd .cue .bin .zip", "psx"), ("n3ds", ".cxi .cci", "n3ds")):
            (self.root / name).mkdir()
            (self.root / name / "systeminfo.txt").write_text(NOTES.format(name, types, platform))
        for name in ("bios", "tools"):
            (self.root / name).mkdir()

    def add_zip(self, name, files):
        with zipfile.ZipFile(self.root / name, "w") as archive:
            for inner_name, data in files.items():
                archive.writestr(inner_name, data)

    def output(self, function):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            function(self.root)
        return output.getvalue()

    def test_a_system_without_a_rule_gets_a_brief_an_agent_can_act_on(self):
        self.add_zip("pcengine/Some Game (USA).zip", {"Some Game (USA).pce": "x" * 5000, "about.txt": "hi"})
        short, brief = self.output(gaps.show_short), self.output(gaps.show_brief)
        self.assertIn("pcengine: 1 file, such as Some Game (USA).zip. There's no rule for this folder.", short)
        for needed in ("pcengine/Some Game (USA).zip", "Some Game (USA).pce (5,000 bytes)", ".pce .sgx", '"pcengine": System(', "tools/systems.py", "make test"):
            self.assertIn(needed, brief)

    def test_other_gaps_are_named_with_their_reason(self):
        (self.root / "pcengine/a.rar").write_bytes(b"x")
        (self.root / "psx/a.cue").write_bytes(b"x")
        (self.root / "psp").mkdir()
        (self.root / "psp/a.cue").write_bytes(b"x")
        (self.root / "gba/a.xyz").write_bytes(b"x")
        self.add_zip("gba/b.zip", {"b.pce": "x"})
        short = self.output(gaps.show_short)
        for reason in ("can't open .rar", "Loose CD files", "Games on a CD aren't handled here", "know .xyz here", "No .gba inside"):
            self.assertIn(reason, short, reason)

    def test_the_brief_looks_further_than_status_does(self):
        (self.root / "pcengine/broken.zip").write_bytes(b"x")
        self.add_zip("psx/a.zip", {"a.cue": 'FILE "a.bin" BINARY\n  TRACK 01 MODE1/2048\n    INDEX 01 00:00:00\n', "a.bin": "x"})
        self.assertNotIn("psx", self.output(gaps.show_short))
        brief = self.output(gaps.show_brief)
        self.assertIn("could not be opened", brief)
        self.assertIn("its .cue has a line these tools can't check: TRACK 01 MODE1/2048", brief)

    def test_what_is_fine_is_not_reported(self):
        self.add_zip("gba/good.zip", {"good.gba": "x"})
        self.add_zip("mame/arcade.zip", {"chip.rom": "x"})  # Arcade games stay zipped.
        self.add_zip("bios/neogeo.zip", {"chip.rom": "x"})
        (self.root / "n3ds/game.cxi").write_bytes(b"x")  # ES-DE plays it as it is.
        (self.root / "gba/game.sav").write_bytes(b"x")
        (self.root / "gba/Unconfirmed 1.crdownload").write_bytes(b"x")
        (self.root / "gba/damaged.zip").write_bytes(b"x")  # Reported by `make status` as damaged, not unknown.
        self.assertEqual(self.output(gaps.show_short), "")
        self.assertIn("No gaps", self.output(gaps.show_brief))

    def test_status_ends_with_the_gaps(self):
        self.add_zip("pcengine/a.zip", {"a.pce": "x"})
        self.assertIn("Can't handle yet:\n  pcengine: 1 file", self.output(lambda root: roms.main(["status"], root=root)))


if __name__ == "__main__":
    unittest.main()
