"""Tests for achievements.py. Nothing here goes online."""

import contextlib
import io
import json
import stat
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import achievements

GOOD, OTHER = "a" * 32, "b" * 32
SETS = [
    {"Title": "Legend of Test, The", "ID": 1, "NumAchievements": 10, "Points": 100, "Hashes": [GOOD.upper()]},
    {"Title": "~Hack~ Pok\u00e9mon Test", "ID": 2, "NumAchievements": 5, "Points": 50, "Hashes": ["c" * 32]},
    {"Title": "Legend of Test, The [Subset - Bonus]", "ID": 3, "NumAchievements": 1, "Points": 1, "Hashes": [GOOD]},
]


class AchievementsTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.root = self.home / "ROMs"
        (self.root / "gba").mkdir(parents=True)
        self.key = self.home / "config/key"
        self.get = mock.Mock(return_value=json.dumps(SETS).encode())
        self.typed = mock.Mock(return_value="secret")
        for name, value in {"KEY": self.key, "CACHE": self.home / "cache", "get": self.get, "get_hasher": lambda: "hasher",
                            "fingerprint": lambda _, __, path: path.read_text() or None}.items():
            patch = mock.patch.object(achievements, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_tool(self, tty=True):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch("sys.stdin.isatty", return_value=tty, create=True), \
                mock.patch.object(achievements.getpass, "getpass", self.typed):
            code = achievements.main([], root=self.root)
        return code, output.getvalue()

    def test_each_game_gets_the_right_answer(self):
        for name, mark in {"Renamed.gba": GOOD, "Legend of Test, The (Europe).gba": OTHER, "Pokemon Test (v2) (Hack).gba": OTHER,
                           "Nothing.gba": OTHER, "Broken.gba": ""}.items():
            (self.root / "gba" / name).write_text(mark)
        code, output = self.run_tool()
        self.assertEqual(code, 0, output)
        for line in ("yes      Renamed.gba: 10 achievements, 100 points", "other    Legend of Test, The (Europe).gba", "game/1/hashes",
                     "other    Pokemon Test (v2) (Hack).gba", "no       Nothing.gba", "unsure   Broken.gba", "1 of 5 games are ready"):
            self.assertIn(line, output)

    def test_a_key_that_works_is_kept_private_and_asked_for_once(self):
        (self.root / "gba/a.gba").write_text(GOOD)
        self.assertNotIn("secret", self.run_tool()[1])
        self.run_tool(tty=False)
        self.assertEqual((self.typed.call_count, self.get.call_count, self.key.read_text()), (1, 1, "secret"))
        self.assertEqual(stat.S_IMODE(self.key.stat().st_mode), 0o600)

    def test_a_wrong_key_is_not_saved_even_with_a_saved_list(self):
        (self.root / "gba/a.gba").write_text(GOOD)
        achievements.save(self.home / "cache/5.json", json.dumps(SETS).encode())
        self.get.side_effect = urllib.error.HTTPError("https://x/?y=secret", 401, "no", {}, io.BytesIO())
        code, output = self.run_tool()
        self.assertEqual((code, self.key.exists()), (1, False))
        self.assertIn("didn't accept the key", output)
        self.assertNotIn("secret", output)

    def test_without_a_terminal_it_says_what_to_do(self):
        (self.root / "gba/a.gba").write_text(GOOD)
        code, output = self.run_tool(tty=False)
        self.assertEqual((code, self.get.call_count), (1, 0))
        self.assertIn("in a terminal", output)


class HasherTest(unittest.TestCase):
    def test_a_download_with_the_wrong_checksum_is_not_used(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(achievements, "CACHE", Path(folder)), \
                mock.patch.object(achievements.shutil, "which", return_value=None), mock.patch.object(achievements, "get", return_value=b"other"), \
                mock.patch.object(achievements.platform, "system", return_value="Linux"), \
                mock.patch.object(achievements.platform, "machine", return_value="x86_64"), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(achievements.Problem):
                achievements.get_hasher()
            self.assertEqual(list(Path(folder).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
