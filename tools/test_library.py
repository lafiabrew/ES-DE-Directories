"""Tests for saves.py, library.py, sets.py, auto.py and windows.py. Nothing here touches a real handheld or folder."""

import contextlib
import datetime
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import auto
import discs
import library
import saves
import sets
import windows


class FakeHandheld:
    """Runs the handheld's commands here, with a folder in place of /sdcard and of its temporary folder."""

    def __init__(self, folder):
        self.device = "/sdcard/ROMs"
        self.sdcard, self.adb = folder / "sdcard", folder / "adb"
        self.sdcard.mkdir()
        (folder / "tmp").mkdir()
        self.adb.write_text(f'#!/bin/bash\nshift\nexec bash -c "$(sed -e \'s#/sdcard#{self.sdcard}#g\' -e \'s#/data/local/tmp#{folder}/tmp#g\' <<< "$1")"\n')
        self.adb.chmod(0o755)
        self.adb = str(self.adb)
        self.tmp = folder / "tmp"

    def shell(self, command):
        return subprocess.run([self.adb, "shell", command], capture_output=True, text=True, check=True).stdout.strip()

    def push(self, source, target):
        (self.tmp / Path(target).name).write_bytes(Path(source).read_bytes())


class Case(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.root = self.scratch / "ROMs"
        self.psx = self.root / "psx"
        self.psx.mkdir(parents=True)

    def say(self, function, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = function(*args)
        return result, output.getvalue()


class SavesTest(Case):
    def setUp(self):
        super().setUp()
        self.handheld = FakeHandheld(self.scratch)
        self.cards = self.handheld.sdcard / saves.PLACES["DuckStation"][0] / "memcards"
        self.cards.mkdir(parents=True)
        (self.cards / "It's a Game (USA)_1.mcd").write_text("one")

    def back_up(self, second):
        return self.say(saves.back_up, self.handheld, self.root, datetime.datetime(2026, 1, 1, 0, 0, second))[1]

    def backups(self):
        return sorted(path.name for path in saves.folder_for(self.root).glob("*"))

    def test_each_change_gets_a_backup_and_earlier_ones_stay(self):
        self.back_up(1)
        self.assertIn("Nothing new", self.back_up(2))
        (self.cards / "It's a Game (USA)_1.mcd").write_text("two")
        self.back_up(3)
        self.assertEqual(self.backups(), ["2026-01-01 00.00.01", "2026-01-01 00.00.03"])
        first = saves.folder_for(self.root) / "2026-01-01 00.00.01" / "DuckStation" / "memcards" / "It's a Game (USA)_1.mcd"
        self.assertEqual(first.read_text(), "one")
        self.assertEqual(list(self.handheld.tmp.iterdir()), [])

    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_a_private_save_is_named_and_the_rest_is_copied(self):
        (self.cards / "Private.mcd").write_text("x")
        (self.cards / "Private.mcd").chmod(0)
        output = self.back_up(1)
        self.assertIn("NOT BACKED UP", output)
        self.assertIn("Private.mcd", output)
        self.assertEqual(len(self.backups()), 1)

    def test_the_xbox_hard_drive_is_copied_without_the_files_beside_it(self):
        xbox = self.handheld.sdcard / saves.PLACES["hakuX"][0] / "x1box"
        xbox.mkdir(parents=True)
        for name in ("hdd.img", "flash.bin", "mcpx.bin"):
            (xbox / name).write_text(name)
        for second, is_open in enumerate((True, False)):
            with mock.patch.object(saves, "is_open", return_value=is_open):
                self.assertEqual("hakuX is open" in self.back_up(second), is_open)
        copied = saves.folder_for(self.root) / "2026-01-01 00.00.00" / "hakuX" / "x1box"
        self.assertEqual([path.name for path in copied.iterdir()], ["hdd.img"])
        self.assertEqual(len(self.backups()), 1)

    def test_a_copy_that_does_not_match_is_not_kept(self):
        real = saves.look
        with mock.patch.object(saves, "look", lambda handheld: ({path: "0" * 40 for path in real(handheld)[0]}, [])):
            with self.assertRaises(saves.Problem):
                self.back_up(1)
        self.assertEqual(self.backups(), [])


class LibraryTest(Case):
    def setUp(self):
        super().setUp()
        self.game, self.drive = self.psx / "Game.chd", self.scratch / "drive"
        self.game.write_bytes(b"good")
        self.drive.mkdir()
        self.copy = self.drive / "ROMs backup" / "psx" / "Game.chd"

    def run_tool(self, *args):
        return self.say(library.main, args, self.root)

    def rot(self, path):
        """Change a file without changing its size or date, as a failing drive does."""
        stat = path.stat()
        path.write_bytes(b"baad")
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))

    def test_a_backup_needs_a_drive(self):
        self.assertEqual(self.run_tool("backup")[0], 1)
        self.assertEqual(self.run_tool("backup", str(self.scratch / "nowhere"))[0], 1)

    def test_damage_is_found_and_never_copied_over_the_good_one(self):
        self.assertEqual(self.run_tool("backup", str(self.drive))[0], 0)
        self.rot(self.game)
        code, output = self.run_tool("health")
        self.assertEqual(code, 1)
        self.assertIn("the backup is still good", output)
        self.run_tool("backup")
        self.assertEqual(self.copy.read_bytes(), b"good")
        self.assertEqual(self.run_tool("health")[0], 1)  # It keeps saying so.

    def test_damage_in_the_backup_is_found(self):
        self.run_tool("backup", str(self.drive))
        self.rot(self.copy)
        code, output = self.run_tool("health")
        self.assertEqual(code, 1)
        self.assertIn("This copy is good", output)

    def test_a_renamed_game_is_still_checked_for_damage(self):
        self.run_tool("health")
        new = self.game.with_name("New name.chd")
        self.game.rename(new)
        self.assertIn("renamed", self.run_tool("health")[1])
        self.rot(new)
        code, output = self.run_tool("health")
        self.assertEqual(code, 1, output)
        self.assertIn("DAMAGED", output)

    def test_a_renamed_game_that_was_damaged_is_not_backed_up(self):
        self.run_tool("health")
        new = self.game.with_name("New name.chd")
        self.game.rename(new)
        self.rot(new)
        code, output = self.run_tool("backup", str(self.drive))
        self.assertEqual(code, 1, output)
        self.assertEqual([path for path in self.drive.rglob("New name.chd")], [])

    def test_a_backup_that_vanished_is_read_again(self):
        self.run_tool("backup", str(self.drive))
        self.run_tool("health")
        away = self.drive.with_name("away")
        real = library.Record.check

        def check(record, name, path):
            if self.drive.exists():
                self.drive.rename(away)
            elif name == list(library.library(self.root))[-1]:
                raise KeyboardInterrupt
            return real(record, name, path)
        (self.psx / "Z.chd").write_bytes(b"last")
        with mock.patch.object(library.Record, "check", check):
            self.run_tool("health")
        away.rename(self.drive)
        self.rot(self.copy)
        self.assertEqual(self.run_tool("health")[0], 1)

    def test_a_bios_file_with_the_same_size_and_date_is_not_a_rename(self):
        folder = self.root / "bios"
        folder.mkdir(exist_ok=True)
        (folder / "a.bin").write_bytes(b"one")
        os.utime(folder / "a.bin", (1e9, 1e9))
        self.run_tool("health")
        (folder / "a.bin").unlink()
        (folder / "b.bin").write_bytes(b"two")
        os.utime(folder / "b.bin", (1e9, 1e9))
        self.assertEqual(self.run_tool("health")[0], 0)

    def test_a_check_that_was_stopped_carries_on(self):
        for name in ("A.chd", "Z.chd"):
            (self.psx / name).write_bytes(name.encode())
        real, seen = library.Record.check, []

        def check(record, name, path):
            if len(seen) == 2:
                raise KeyboardInterrupt
            seen.append(name)
            return real(record, name, path)
        with mock.patch.object(library.Record, "check", check):
            try:
                self.run_tool("health")
            except KeyboardInterrupt:
                pass
        code, output = self.run_tool("health")
        self.assertEqual(code, 0, output)
        self.assertIn("Carrying on with the last check, which found 2 files good.", output)
        self.assertNotIn("Carrying on", self.run_tool("health")[1])

    def test_a_damaged_game_is_not_backed_up(self):
        self.run_tool("health")
        self.rot(self.game)
        code, _ = self.run_tool("backup", str(self.drive))
        self.assertEqual((code, self.copy.exists()), (1, False))


class SetsTest(Case):
    def add(self, *names):
        for name in names:
            (self.psx / name).write_text(name)

    def test_playlists(self):
        self.add("Big (USA) (Disc 1) (Rev 1).chd", "Big (USA) (Disc 2) (Rev 1).chd", "Half (USA) (Disc 2).chd", "Small (USA).chd")
        _, output = self.say(sets.main, ["playlists"], self.root)
        self.assertEqual([path.name for path in self.psx.glob("*.m3u")], ["Big (USA) (Rev 1).m3u"])
        self.assertEqual((self.psx / "Big (USA) (Rev 1).m3u").read_text(), "Big (USA) (Disc 1) (Rev 1).chd\nBig (USA) (Disc 2) (Rev 1).chd\n")
        self.assertIn("Half (USA) has only disc 2", output)
        self.assertEqual(sets.find_doubles("psx", self.root), {})

    def test_doubles_are_moved_only_when_asked(self):
        self.add("Game (USA).chd", "Game (Europe).chd")
        with mock.patch("sys.stdin.isatty", return_value=True):
            for answer, left in (("", 2), ("9", 2), ("2", 1)):
                with mock.patch("builtins.input", return_value=answer):
                    self.say(sets.main, ["doubles"], self.root)
                self.assertEqual(len(list(self.psx.iterdir())), left)
        self.assertTrue((self.scratch / "ROMs originals" / "psx" / "Game (Europe).chd").exists())


class AutoTest(Case):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(discs, "WORK", self.scratch / "work"), mock.patch.object(auto, "notify"), mock.patch.object(auto, "LOOK", 0)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_only_one_runs_at_a_time(self):
        self.assertIsNone(auto.running())
        with auto.lock():
            self.assertEqual(auto.running(), os.getpid())
            self.assertEqual(self.say(auto.run, self.root)[0], 1)
        self.assertIsNone(auto.running())

    def test_it_shrinks_copies_and_ends(self):
        archive, ran = self.psx / "Game.7z", []
        archive.write_text("x")

        def run(*command):
            ran.append(command[0])
            if command[0] == "roms.py":
                archive.rename(self.psx / "Game.chd")
            return True

        self.say(auto.work, self.root, mock.Mock(run=run))
        self.assertEqual(ran, ["saves.py", "roms.py", "sets.py", "sync.py"])

    def test_it_ends_when_nothing_works(self):
        (self.psx / "Game.7z").write_text("x")
        _, output = self.say(auto.work, self.root, mock.Mock(run=lambda *_: False))
        self.assertIn("1 file couldn't be shrunk", output)

    def test_pace(self):
        self.assertIsNone(auto.pace(self.root))
        (self.root / "downloads.txt").write_text("".join(f"# done 2026-01-01T0{hour}:00:00 https://vimm.net/vault/{hour} psx a.7z\n" for hour in range(4)))
        self.assertEqual(auto.pace(self.root), 3600)


class NotifyTest(unittest.TestCase):
    def test_text_is_escaped(self):
        with mock.patch.object(windows, "powershell") as powershell, mock.patch.object(windows.shutil, "which", return_value="x"):
            windows.notify("Tom's <Game>", "a & b")
        self.assertIn("Tom''s &lt;Game&gt;", powershell.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
