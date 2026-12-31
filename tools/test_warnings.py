"""Tests for what the tools say when something would be missed, or can't work. Nothing here touches a real handheld or folder."""

import datetime
import errno
import os
import threading
import unittest
from unittest import mock

import achievements
import discs
import doctor
import files
import library
import plugins
import roms
import saves
import sync
from test_library import Case, FakeHandheld


def no_links(*_, **__):
    raise OSError(errno.EPERM, "Operation not permitted")


class Warnings(Case):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(discs, "WORK", self.scratch / "work")
        patch.start()
        self.addCleanup(patch.stop)
        self.drive = self.scratch / "drive"
        self.drive.mkdir()

    def backup(self, *args):
        return self.say(library.main, ["backup", *args], self.root)


class MissedSavesTest(Warnings):
    def setUp(self):
        super().setUp()
        self.handheld = FakeHandheld(self.scratch)
        self.apps = ""
        real = self.handheld.shell
        self.handheld.shell = lambda command: self.apps if command.startswith("pm list") else real(command)

    def warn(self, paths, *apps):
        self.apps = "\n".join(f"package:{app}" for app in apps)
        return "\n".join(saves.without_saves(self.handheld, paths))

    def test_an_emulator_without_saves_is_named(self):
        there = [f"{saves.PLACES['DuckStation'][0]}/memcards/a.mcd"]
        output = self.warn(there, "com.github.stenzek.duckstation", "org.ppsspp.ppsspp", "org.azahar_emu.azahar", "com.android.chrome")
        self.assertIn("  PPSSPP: nothing in ROMs/psp/PSP or PSP", output)
        self.assertIn("  Azahar: make saves doesn't know", output)
        self.assertNotIn("DuckStation", output)
        self.assertNotIn("chrome", output)

    def test_it_is_silent_when_everything_was_found(self):
        self.assertEqual(self.warn(["PSP/SAVEDATA/a"], "org.ppsspp.ppssppgold"), "")

    def test_a_save_of_another_emulator_does_not_hide_retroarch(self):
        for path, silent in (("ROMs/nds/a.dsv", False), ("ROMs/gba/a.sav", False), ("ROMs/gba/a.srm", True), ("ROMs/gba/a.state1", True)):
            self.assertEqual(self.warn([path], "com.retroarch") == "", silent, path)

    def test_two_apps_that_share_folders_are_not_told_apart(self):
        output = self.warn(["PSP/SAVEDATA/a"], "org.ppsspp.ppsspp", "org.ppsspp.ppssppgold")
        self.assertEqual(output.count("UNSURE"), 1)
        self.assertIn("PPSSPP and PPSSPP Gold", output)

    def test_no_list_of_apps_is_not_taken_for_no_emulators(self):
        self.assertIn("didn't say which apps", self.warn([]))

    def test_make_saves_warns_even_when_there_is_nothing_to_copy(self):
        self.apps = "package:org.ppsspp.ppsspp"
        output = self.say(saves.back_up, self.handheld, self.root, datetime.datetime(2026, 1, 1))[1]
        self.assertIn("PPSSPP: nothing in", output)
        self.assertIn("no saves on the handheld", output)

    def test_every_place_belongs_to_an_emulator(self):
        self.assertEqual({label for _, labels in saves.EMULATORS.values() for label in labels}, {*saves.APPS})


class DriveTest(Warnings):
    def test_the_check_leaves_nothing_behind(self):
        files.check_drive(self.drive)
        with mock.patch.object(os, "link", no_links), self.assertRaisesRegex(files.Keep, "exFAT"):
            files.check_drive(self.drive)
        self.assertEqual([*self.drive.iterdir()], [])

    def test_a_game_is_not_started_on_a_drive_that_cannot_hold_it(self):
        (self.psx / "Game.zip").write_bytes(b"x")
        with mock.patch.object(os, "link", no_links), mock.patch.object(roms.Folder, "missing_programs", return_value=[]), \
                mock.patch.object(roms.Folder, "go") as go:
            code, output = self.say(roms.get_ready, "psx", self.root)
        self.assertEqual((code, go.called), (1, False))
        self.assertIn("Nothing was changed", output)
        self.assertEqual([path.name for path in self.psx.iterdir()], ["Game.zip"])

    def test_a_backup_is_not_started_there_either(self):
        (self.psx / "Game.chd").write_bytes(b"good")
        with mock.patch.object(os, "link", no_links):
            code, output = self.backup(str(self.drive))
        self.assertEqual((code, [*self.drive.iterdir()]), (1, []))
        self.assertIn("Nothing was copied", output)

    def test_the_doctor_says_so(self):
        with mock.patch.object(os, "link", no_links):
            self.assertTrue(any(state == doctor.FIX and "exFAT" in text for state, text in doctor.folders(self.root)))


class CardSavesTest(Warnings):
    def test_saves_on_the_chosen_card_are_mentioned(self):
        handheld = FakeHandheld(self.scratch)
        card = self.scratch / "card/ROMs"
        (card / "gba").mkdir(parents=True)
        self.assertEqual(saves.on_card(handheld), [])
        handheld.device = str(card)
        self.assertEqual(saves.on_card(handheld), [])
        (card / "gba/a.srm").write_text("x")
        self.assertIn("NOT BACKED UP: 1 save file on the microSD card", saves.on_card(handheld)[0])
        handheld.device = None
        self.assertEqual(saves.on_card(handheld), [])

    def test_a_card_that_is_out_does_not_stop_a_backup_of_saves(self):
        (self.root / sync.PLACE).write_text("/storage/1A2B-3C4D/ROMs")

        def connect(device=sync.DEVICE):
            if device:
                raise sync.Problem("no card")
            return "any handheld"
        with mock.patch.object(saves, "Handheld", connect):
            result, output = self.say(saves.connect, self.root)
        self.assertEqual(result, "any handheld")
        self.assertIn("weren't looked for on a microSD card: no card", output)


class SkippedTest(Warnings):
    def test_folders_with_games_are_named(self):
        for name in ("pcengine", "atarilynx", "bios"):
            (self.root / name).mkdir()
            (self.root / name / "systeminfo.txt").write_text("x")
        self.assertEqual(sync.unknown_folders(self.root), [])
        for name in ("pcengine", "bios", "psx"):
            (self.root / name / "a.bin").write_text("x")
        self.assertEqual(sync.unknown_folders(self.root), ["Skipped, because these tools don't handle it yet: pcengine"])
        self.assertIn("handle it yet: pcengine", self.backup(str(self.drive))[1])

    def test_a_folder_that_cannot_be_read_does_not_stop_a_backup(self):
        (self.root / "pcengine").mkdir()
        (self.root / "pcengine" / "systeminfo.txt").write_text("x")
        (self.psx / "Game.chd").write_bytes(b"good")
        with mock.patch.object(sync, "has_games", side_effect=PermissionError(13, "no")):
            code, output = self.backup(str(self.drive))
        self.assertEqual(code, 0)
        self.assertIn("Couldn't look in: pcengine", output)


class BackupLineTest(Warnings):
    def setUp(self):
        super().setUp()
        self.game = self.psx / "Game.chd"
        self.game.write_bytes(b"good")

    def test_the_doctor_only_trusts_a_backup_that_finished(self):
        self.assertIn("no second copy", doctor.second_copy(self.root)[1])
        with mock.patch.object(library, "place", side_effect=files.Keep("no")):
            self.assertEqual(self.backup(str(self.drive))[0], 1)
        state, text = doctor.second_copy(self.root)
        self.assertEqual(state, doctor.NOTE)
        self.assertIn("hasn't finished yet", text)
        self.assertIn("1 file missing", text)
        self.assertEqual(self.backup()[0], 0)
        state, text = doctor.second_copy(self.root)
        self.assertEqual(state, doctor.OK)
        self.assertIn("Nothing that make backup covers is missing", text)
        (self.psx / "New.chd").write_bytes(b"new")
        self.game.write_bytes(b"longer")
        state, text = doctor.second_copy(self.root)
        self.assertEqual(state, doctor.NOTE)
        self.assertIn("1 file missing there", text)
        self.assertIn("1 file with another size", text)

    def test_a_drive_that_is_away_is_not_called_empty(self):
        self.backup(str(self.drive))
        self.drive.rename(self.scratch / "away")
        for _ in range(2):
            state, text = doctor.second_copy(self.root)
            self.assertEqual(state, doctor.NOTE)
            self.assertIn("isn't there now", text)
            self.assertNotIn("missing", text)
            self.assertEqual(self.backup()[0], 1)
            self.drive.mkdir(exist_ok=True)  # What WSL leaves when a drive isn't connected.
        self.assertEqual([*self.drive.iterdir()], [])

    def test_a_blank_drive_with_the_same_letter_starts_without_a_date(self):
        self.backup(str(self.drive))
        self.drive.rename(self.scratch / "old")
        self.drive.mkdir()
        with mock.patch.object(library, "place", side_effect=files.Keep("no")):
            self.backup(str(self.drive))
        self.assertIsNone(library.Record(self.root).finished)

    def test_another_drive_starts_without_a_date(self):
        self.backup(str(self.drive))
        other = self.scratch / "other"
        other.mkdir()
        with mock.patch.object(library, "place", side_effect=files.Keep("no")):
            self.backup(str(other))
        self.assertIsNone(library.Record(self.root).finished)


class LockTest(Warnings):
    def test_a_second_sync_or_plugin_copy_is_refused(self):
        with sync.handheld_lock(), mock.patch.object(sync, "Handheld") as one, mock.patch.object(plugins, "Handheld") as two:
            for function, *args in ((sync.main, ["sync"], self.root), (plugins.main,)):
                code, output = self.say(function, *args)
                self.assertEqual(code, 1)
                self.assertIn("Something else is copying", output)
        self.assertFalse(one.called or two.called)

    def test_make_auto_waits_for_its_turn(self):
        first, order = sync.handheld_lock(), []
        first.__enter__()
        with mock.patch.object(sync, "run", side_effect=lambda *_: order.append("sync") or 0):
            thread = threading.Thread(target=sync.main, args=(["sync", "--wait"], self.root))
            thread.start()
            thread.join(0.3)
            order.append("first is done")
            first.__exit__(None, None, None)
            thread.join(10)
        self.assertEqual(order, ["first is done", "sync"])

    def test_waiting_has_an_end(self):
        path = self.scratch / "a.lock"
        def wait():
            with files.only_one(path, 0.1):
                pass
        with files.only_one(path), self.assertRaises(files.Busy):
            self.say(wait)

    def test_backup_and_health_do_not_run_together(self):
        with files.only_one(self.root / ".checksums.lock"):
            for command in ("backup", "health"):
                code, output = self.say(library.main, [command], self.root)
                self.assertEqual(code, 1)
                self.assertIn("still running", output)
        self.assertFalse((self.root / library.RECORD).exists())


class SmallFixesTest(Warnings):
    def test_game_boy_games_use_their_own_list_in_both_folders(self):
        for name in ("gb/One.gb", "gbc/Two.gb", "gbc/Three.gbc", "gb/Four.gbc"):
            (self.root / name).parent.mkdir(exist_ok=True)
            (self.root / name).write_text(name)
        asked = []
        def fingerprint(_, console, path):
            asked.append((console, path.name))
            return f"{console}{path.stem}"
        sets = lambda console, *_, **__: [{"Title": "x", "ID": 1, "NumAchievements": 1, "Points": 1, "Hashes": ["4one", "4two"] if console == 4 else ["6three", "6four"]}]
        with mock.patch.multiple(achievements, fingerprint=fingerprint, get_sets=sets, get_key=lambda: ("k", False), get_hasher=lambda: "h"), \
                mock.patch.object(achievements, "simplify", return_value=""):
            code, output = self.say(achievements.main, [], self.root)
        self.assertEqual(sorted(asked), [(4, "One.gb"), (4, "Two.gb"), (6, "Four.gbc"), (6, "Three.gbc")])
        self.assertEqual(code, 0)
        self.assertNotIn("  no ", output)

    def test_a_game_boy_download_is_handled(self):
        self.assertIn("gb", roms.SYSTEMS)

    def test_the_doctor_finds_dolphin_where_the_tools_do(self):
        with mock.patch.object(doctor.discs, "program", return_value="/usr/games/x"):
            self.assertFalse(any("missing" in text for _, text in doctor.programs(self.root)))


if __name__ == "__main__":
    unittest.main()
