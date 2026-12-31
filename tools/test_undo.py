"""Tests for undo.py. Each one builds its own throwaway ROMs folder."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import names
import undo


class UndoTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        for folder in ("gba", "psp", "psx"):
            (self.root / folder).mkdir()

    def add(self, *files):
        for file in files:
            (self.root / file).write_text(file)

    def files(self):
        return sorted(str(path.relative_to(self.root)) for path in self.root.glob("*/*"))

    def run_tool(self, *args, answer="1", keyboard=True):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch("builtins.input", return_value=answer) as self.asked, \
                mock.patch.object(undo.sys, "stdin", mock.Mock(isatty=lambda: keyboard)):
            code = undo.main(args, root=self.root)
        return code, output.getvalue()

    def test_a_game_that_was_shrunk_since_gets_its_old_name_with_its_new_type(self):
        names.record([("psp", "WORMS.iso", "Worms - Open Warfare (USA).iso")], self.root)
        self.add("psp/Worms - Open Warfare (USA).chd")
        code, output = self.run_tool()
        self.assertEqual((code, self.files()), (0, ["psp/WORMS.chd"]), output)

    def test_nothing_changes_without_a_keyboard_or_a_choice(self):
        names.record([("gba", "a.gba", "Cats.gba")], self.root)
        self.add("gba/Cats.gba")
        for how in ({"keyboard": False}, {"answer": ""}, {"answer": "2"}, {"answer": "0"}, {"answer": "²"}):
            code, output = self.run_tool(**how)
            self.assertEqual((code, self.files()), (0, ["gba/Cats.gba"]), output)
            self.assertIn("Nothing changed", output)
            self.assertIn("`make sync`\nleaves those alone", output)

    def test_one_game_can_be_picked_by_part_of_its_name(self):
        names.record([("gba", "a.gba", "Cats.gba"), ("gba", "b.gba", "Dogs.gba")], self.root)
        self.add("gba/Cats.gba", "gba/Dogs.gba")
        self.run_tool("--game", "DOG")
        self.assertEqual(self.files(), ["gba/Cats.gba", "gba/b.gba"])

    def test_an_earlier_run_can_be_undone_on_its_own(self):
        names.record([("gba", "a.gba", "Cats.gba")], self.root, "2026-01-01 00:00:00")
        names.record([("gba", "b.gba", "Dogs.gba")], self.root, "2026-01-02 00:00:00")
        self.add("gba/Cats.gba", "gba/Dogs.gba")
        self.run_tool(answer="2")
        self.assertEqual(self.files(), ["gba/Dogs.gba", "gba/a.gba"])

    def test_a_name_that_is_back_is_not_offered_again(self):
        names.record([("gba", "Seed.gba", "SEED.gba"), ("gba", "a.gba", "Cats.gba")], self.root)
        self.add("gba/SEED.gba", "gba/Cats.gba")
        self.run_tool()
        self.assertEqual(self.files(), ["gba/Seed.gba", "gba/a.gba"])
        _, output = self.run_tool()
        self.assertIn("No names to put back", output)
        self.asked.assert_not_called()

    def test_a_game_with_files_that_rely_on_its_name_is_kept(self):
        names.record([("gba", "a.gba", "Cats.gba"), ("psx", "b.pbp", "Dogs (Disc 1).pbp")], self.root)
        self.add("gba/Cats.gba", "gba/Cats.srm", "psx/Dogs (Disc 1).pbp")
        (self.root / "psx/Dogs.m3u").write_text("Dogs (Disc 1).pbp\nDogs (Disc 2).pbp\n")
        before = self.files()
        _, output = self.run_tool()
        self.assertEqual(self.files(), before)
        self.assertIn("such as Cats.srm", output)
        self.assertIn("such as Dogs.m3u", output)

    def test_an_older_script_can_be_added_once(self):
        script = self.root / "old.sh"
        script.write_text("back() {\n}\nback 'psp/Cat'\"'\"'s (USA).iso' psp/CATS.iso\nback gba/../x.gba gba/y.gba\nback bios/a bios/b\n")
        self.add("psp/Cat's (USA).chd")
        for says in ("Added 1 rename", "added before"):
            code, output = self.run_tool("--script", str(script), answer="")
            self.assertEqual(code, 0, output)
            self.assertIn(says, output)
        self.assertEqual(len(undo.past_runs(self.root)), 1)
        self.run_tool()
        self.assertEqual(self.files(), ["psp/CATS.chd"])

    def test_a_damaged_line_does_not_hide_the_rest(self):
        (self.root / names.HISTORY).write_text('{"when": "2026')
        names.record([("gba", "a.gba", "Cats.gba")], self.root)
        self.add("gba/Cats.gba")
        _, output = self.run_tool()
        self.assertIn("can't be read", output)
        self.assertEqual(self.files(), ["gba/a.gba"])


if __name__ == "__main__":
    unittest.main()
