"""Tests for originals.py, in throwaway folders."""

import hashlib
import os
import shutil
import subprocess
import unittest
from unittest import mock

import discs
import originals
from test_library import Case


@unittest.skipUnless(shutil.which("chdman"), "needs chdman")
class OriginalsTest(Case):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(discs, "WORK", self.scratch / "work")
        patch.start()
        self.addCleanup(patch.stop)
        self.store = self.scratch / "ROMs originals"
        (self.root / "psp").mkdir()
        self.disc = os.urandom(2048 * 40)
        self.iso = self.original("psp/Cats.iso", self.disc)
        self.game = self.root / "psp/Official Cats (USA).chd"  # Renamed since.
        subprocess.run(["chdman", "createdvd", "-i", self.iso, "-o", self.game, "-hs", "2048"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def original(self, name, data):
        path = self.store / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def run_tool(self, *answers):
        self.ask = mock.Mock(side_effect=answers)
        return self.say(lambda: originals.main([], self.root, self.ask))

    def test_only_a_proven_one_goes_and_only_after_yes(self):
        others = [self.original("psp/extra.iso", self.disc + b"more"), self.original("psp/cut.iso", self.disc[:-2048]), self.original("psp/Cats.zip", self.disc),
                  self.original("gba/Cats.iso", self.disc), self.original("strange/Cats.iso", self.disc), self.original("Cats.iso", self.disc),
                  self.original("psp/deeper/Cats.iso", self.disc)]
        for answers in ([""], ["2"], ["1x"], ["0"], ["-1"], ["1", "y"], ["1", ""], ["all", "no"], [EOFError], ["1", KeyboardInterrupt]):
            self.run_tool(*answers)
            self.assertTrue(self.iso.exists(), answers)
        code, output = self.run_tool("all", "yes")
        self.assertEqual((code, self.iso.exists(), self.game.exists()), (0, False, True), output)
        self.assertIn("all of it is in Official Cats (USA).chd", output)
        self.assertEqual([path for path in others if not path.exists()], [])

    def test_a_damaged_game_proves_nothing(self):
        data = bytearray(self.game.read_bytes())
        data[len(data) // 2] ^= 1
        self.game.write_bytes(data)
        code, output = self.run_tool()
        self.assertEqual((code, self.iso.exists()), (0, True))
        self.assertIn("nothing to delete", output)
        self.game.unlink()
        self.assertIn("no finished game in psp holds exactly this file", self.run_tool()[1])

    def test_a_change_after_the_check_keeps_it(self):
        for change in (lambda: self.game.unlink(), lambda: self.iso.write_bytes(b"new")):
            self.setUp()
            def ask(question):
                if "Type yes" not in question:
                    return "1"
                change()
                return "yes"
            code, output = self.say(lambda: originals.main([], self.root, ask))
            self.assertEqual((code, self.iso.exists()), (1, True), output)
            self.assertIn("KEEP", output)

    def test_a_gamecube_game_needs_the_same_name_and_dolphins_word(self):
        self.iso.unlink()
        iso = self.original("gc/Dogs.iso", b"dogs")
        (self.root / "gc").mkdir()
        self.assertIn("no finished game in gc has the same name", self.run_tool()[1])
        (self.root / "gc/Dogs.rvz").write_bytes(b"shrunk")
        for good in (False, True):
            with mock.patch.object(discs.Workspace, "dolphin", return_value=good) as dolphin:
                self.run_tool("1", "yes")
            self.assertEqual(dolphin.call_args.kwargs["says"], hashlib.sha1(b"dogs").hexdigest())
            self.assertEqual(iso.exists(), not good)

    def test_another_good_game_in_its_place_proves_nothing(self):
        other, new = self.scratch / "other.iso", self.scratch / "other.chd"
        other.write_bytes(os.urandom(2048 * 40))
        subprocess.run(["chdman", "createdvd", "-i", other, "-o", new, "-hs", "2048"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        real = originals.proof

        def swap(*arguments):
            shutil.copyfile(new, self.game)
            return real(*arguments)
        with mock.patch.object(originals, "proof", swap):
            _, output = self.run_tool("1", "yes")
        self.assertTrue(self.iso.exists(), output)
        self.assertIn("nothing to delete", output)

    def test_a_game_replaced_during_the_check_proves_nothing(self):
        real = discs.Workspace.chdman

        def swap(work, *arguments, **options):
            self.game.write_bytes(b"another game")
            return real(work, *arguments, **options)
        with mock.patch.object(discs.Workspace, "chdman", swap):
            code, output = self.run_tool("1", "yes")
        self.assertEqual((code, self.iso.exists()), (1, True), output)

    def test_an_empty_or_missing_folder_is_fine(self):
        shutil.rmtree(self.store)
        self.assertEqual(self.run_tool(), (0, "There's nothing in ROMs originals.\n"))


if __name__ == "__main__":
    unittest.main()
