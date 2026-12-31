"""Tests for restore.py, space.py, doctor.py and cards.py. Nothing here touches a real handheld, card or folder."""

import datetime
import shutil
import unittest
from unittest import mock

import cards
import doctor
import restore
import saves
import space
import sync
import vimm
from test_library import Case, FakeHandheld

NOW = datetime.datetime(2026, 1, 2)


class RestoreTest(Case):
    def setUp(self):
        super().setUp()
        self.handheld = FakeHandheld(self.scratch)
        self.card = self.handheld.sdcard / saves.PLACES["DuckStation"][0] / "memcards/It's a Game_1.mcd"
        self.other = self.handheld.sdcard / saves.PLACES["Dolphin"][0] / "GC/b.gci"
        for path in (self.card, self.other):
            path.parent.mkdir(parents=True)
            path.write_text("old")
        self.say(saves.back_up, self.handheld, self.root, datetime.datetime(2026, 1, 1))
        for path in (self.card, self.other):
            path.write_text("new")

    def restore(self, *answers):
        return self.say(restore.restore, self.handheld, self.root, NOW, mock.Mock(side_effect=answers))

    def test_one_emulator_goes_back_and_the_newer_save_is_kept(self):
        extra = self.card.with_name("extra.mcd")
        extra.write_text("mine")
        result, output = self.restore("1", "2", "yes")
        self.assertEqual((result, self.card.read_text(), self.other.read_text(), extra.read_text()), (0, "old", "new", "mine"), output)
        self.assertEqual((saves.backups(self.root)[-1] / "DuckStation/memcards/It's a Game_1.mcd").read_text(), "new")
        self.assertEqual([*self.handheld.tmp.iterdir()], [])
        self.assertFalse([*self.card.parent.glob(".restore-*")])

    def test_a_deleted_save_comes_back(self):
        self.card.unlink()
        self.restore("1", "2", "yes")
        self.assertEqual(self.card.read_text(), "old")

    def test_anything_but_yes_changes_nothing(self):
        for answers in ([""], ["9"], ["1", ""], ["1", "2", "y"]):
            self.restore(*answers)
        self.assertEqual((self.card.read_text(), len(saves.backups(self.root))), ("new", 1))

    def test_saves_beside_games_need_the_games_folder(self):
        save = self.handheld.sdcard / "ROMs/gba/a.srm"
        save.parent.mkdir(parents=True)
        save.write_text("mine")
        self.say(saves.back_up, self.handheld, self.root, datetime.datetime(2026, 1, 2))
        shutil.rmtree(self.handheld.sdcard / "ROMs")
        with self.assertRaisesRegex(restore.Problem, "isn't there"):
            self.restore("1", "1", "yes")
        self.assertFalse((self.handheld.sdcard / "ROMs").exists())

    def test_an_open_emulator_stops_it(self):
        with mock.patch.object(restore, "is_open", return_value=True), self.assertRaises(sync.Problem):
            self.restore("1", "2")
        self.assertEqual(self.card.read_text(), "new")

    def test_a_bad_copy_replaces_nothing(self):
        with mock.patch.object(self.handheld, "push", lambda source, target: (self.handheld.tmp / target.split("/")[-1]).write_text("bad")):
            with mock.patch.object(restore, "back_up", side_effect=lambda *_: None), mock.patch.object(restore, "contents", side_effect=[
                    saves.contents(saves.backups(self.root)[0]), {"DuckStation/memcards/It's a Game_1.mcd": restore.sha1([b"new"]).hex()}]):
                with self.assertRaises(sync.Problem):
                    self.restore("1", "2", "yes")
        self.assertEqual(self.card.read_text(), "new")

    def test_every_place_has_an_app_and_a_way_back(self):
        self.assertEqual({*saves.APPS}, {*saves.PLACES, "Beside games"})
        for base, folders in saves.PLACES.values():
            path = f"{base}/{folders[0]}/a b.sav"
            self.assertEqual(restore.device_path(saves.local_name(path)), path)


class SpaceTest(Case):
    def setUp(self):
        super().setUp()
        (self.psx / "Game [b].chd").write_bytes(b"x" * 1000)
        (self.root / "gba").mkdir()
        (self.root / "gba/A.gba").write_bytes(b"x" * 10)

    def test_what_is_left_off_is_not_copied(self):
        handheld = mock.Mock(**{"files.return_value": {}})
        for line, left in (("PSX", ["A.gba"]), ("psx/game [b].chd", ["A.gba"]), ("gba/*", ["Game [b].chd"]), ("psx/other*", ["A.gba", "Game [b].chd"])):
            space.change(self.root, line, "")
            self.assertEqual(sorted(source.name for source, _ in sync.plan(handheld, self.root)[0]), left, line)
            space.change(self.root, "", line)
        self.assertEqual(sync.left_out(self.root), [])

    def test_it_warns_when_the_list_will_not_fit(self):
        (self.root / vimm.LIST).write_text("https://vimm.net/vault/1 psx\nhttps://vimm.net/vault/2\n")
        for free, result in ((space.SPARE + 5000, 0), (space.SPARE + 2000, 1)):
            handheld = mock.Mock(**{"files.return_value": {"psx/Old.chd": 1}, "free.return_value": free})
            self.assertEqual(self.say(space.show, handheld, self.root)[0], result)


class DoctorTest(Case):
    def test_missing_programs_come_with_their_fix(self):
        with mock.patch.object(doctor.shutil, "which", return_value=None), mock.patch.object(doctor.needed, "manager", return_value="apt-get"), \
                mock.patch.object(doctor.needed.os, "geteuid", return_value=1000):
            found = [*doctor.programs(self.root)]
        self.assertIn((doctor.FIX, "7z is missing, for unpacking: sudo apt-get install 7zip, or run make setup"), found)
        self.assertEqual(found[-1][0], doctor.NOTE)

    def test_a_check_that_breaks_does_not_stop_the_others(self):
        def folders(_):
            raise OSError("no")
        quiet = lambda _: iter([(doctor.OK, "fine")])
        with mock.patch.multiple(doctor, folders=folders, browser=quiet, handheld=quiet, programs=quiet, safety=quiet):
            result, output = self.say(doctor.main, [], self.root)
        self.assertEqual(result, 0)
        self.assertIn("Couldn't check the folders: no", output)


class CardsTest(Case):
    def test_locked_games_are_recognised(self):
        def ncch(flags):
            data = bytearray(0x200)
            data[0x100:0x104], data[0x18F] = b"NCCH", flags
            return bytes(data)
        card = bytearray(0x4000)
        card[0x100:0x104], card[0x120:0x124] = b"NCSD", (0x20).to_bytes(4, "little")
        for data, unlocked in ((ncch(4), True), (ncch(0), False), (bytes(card) + ncch(4), True), (bytes(card) + ncch(1), False), (b"x", False)):
            (self.root / "a.3ds").write_bytes(data)
            self.assertEqual(cards.is_unlocked(self.root / "a.3ds"), unlocked)

    def test_exports_are_not_copied_to_a_drive_without_hard_links(self):
        with mock.patch.object(cards.os, "link", side_effect=PermissionError(1, "no")), mock.patch.object(cards, "powershell") as powershell:
            self.assertRaisesRegex(cards.Keep, "exFAT", cards.fetch_games, "E:", self.root)
        self.assertFalse(powershell.called)

    def test_a_listing_that_was_cut_off_is_not_trusted(self):
        with mock.patch.object(cards, "powershell", return_value="A" * 40 + " PSP\\SAVEDATA\\a"), self.assertRaises(OSError):
            cards.look("E:", cards.SAVES["PSP"])


if __name__ == "__main__":
    unittest.main()
