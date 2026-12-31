"""Tests for games.py and database.py."""

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import achievements
import database
import games
import names

NAME = "Ico (USA)"


class GamesTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        (self.root / "ps2").mkdir()
        self.game = self.root / f"ps2/{NAME}.chd"
        self.game.write_bytes(b"disc")
        (self.root / "downloads.txt").write_text(f"# done 2026-12-28T10:00:00 https://vimm.net/vault/77 ps2 {NAME}.7z\n")
        (self.root / ".downloads.jsonl").write_text(json.dumps({"page": "77", "seconds": 5, "bytes": 9}) + '\n{"page": "7')

    def run_tool(self, **options):
        output = io.StringIO()
        with mock.patch.dict(os.environ, {"HASH": "", "FIND": "", **options}), contextlib.redirect_stdout(output):
            self.code = games.main([], self.root)
        return output.getvalue()

    def rows(self):
        with database.opened(self.root) as data:
            return {row["name"]: dict(row) for row in data.execute("SELECT * FROM games")}

    def test_a_game_gets_its_page_date_and_checksum(self):
        self.run_tool(HASH="1")
        row = self.rows()[self.game.name]
        self.assertEqual((row["url"], row["downloaded"], row["sha1"]), ("https://vimm.net/vault/77", "2026-12-28T10:00:00", hashlib.sha1(b"disc").hexdigest()))
        self.assertIn("vault/77", self.run_tool(FIND="ico PS2"))
        self.assertIn("0 games found", self.run_tool(FIND="zelda"))

    def test_a_second_run_reads_nothing_again(self):
        self.assertIn("reading", self.run_tool(HASH="1"))
        self.assertNotIn("reading", self.run_tool(HASH="1"))

    def test_a_renamed_game_keeps_what_is_known(self):
        self.run_tool(HASH="1")
        before = self.rows()[self.game.name]
        self.game.rename(self.game.with_name("Other.chd"))
        self.run_tool()
        self.assertEqual(self.rows(), {"Other.chd": {**before, "name": "Other.chd"}})

    def test_a_rename_before_the_first_run_is_followed(self):
        self.game.rename(self.game.with_name("Ico (Europe).chd"))
        (self.root / ".renames.jsonl").write_text("\n" + json.dumps({"when": "2026-12-29 10:00:00", "games": [["ps2", f"{NAME}.chd", "Ico (Europe).chd"]]}) + "\n")
        self.run_tool()
        self.assertEqual(self.rows()["Ico (Europe).chd"]["url"], "https://vimm.net/vault/77")

    def test_every_disc_of_a_download_gets_its_page(self):
        for disc in (1, 2):
            self.game.with_name(f"{NAME} (Disc {disc}).chd").write_bytes(bytes([disc]))
        self.run_tool()
        self.assertEqual({row["url"] for row in self.rows().values()}, {"https://vimm.net/vault/77"})

    def test_other_contents_lose_the_old_facts(self):
        self.run_tool(HASH="1")
        database.note(self.root, {self.game: {"official": NAME}})
        self.assertEqual(self.rows()[self.game.name]["official"], NAME)
        self.game.write_bytes(b"another disc")
        self.run_tool()
        row = self.rows()[self.game.name]
        self.assertEqual((row["sha1"], row["official"]), (None, None))

    def test_new_contents_of_the_same_size_lose_the_old_page(self):
        self.run_tool(HASH="1")
        stat = self.game.stat()
        self.game.write_bytes(b"DISC")
        os.utime(self.game, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
        for _ in range(2):  # The name still fits that page on a later run.
            self.run_tool()
            row = self.rows()[self.game.name]
            self.assertEqual((row["sha1"], row["url"]), (None, None))

    def test_a_new_game_with_the_same_size_and_date_inherits_nothing(self):
        self.run_tool(HASH="1")
        stat, other = self.game.stat(), self.game.with_name("Other.chd")
        other.write_bytes(b"DISC")  # Before the other is deleted, so that it can't get its place on the drive.
        os.utime(other, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.game.unlink()
        self.run_tool()
        self.assertEqual((self.rows()["Other.chd"]["sha1"], self.rows()["Other.chd"]["url"]), (None, None))
        self.assertTrue(self.rows()[self.game.name]["gone"])

    def test_a_name_that_was_used_twice(self):
        with open(self.root / "downloads.txt", "a") as file:
            file.write(f"# done 2026-12-30T10:00:00 https://vimm.net/vault/88 ps2 {NAME}.7z\n")
        self.game.rename(self.game.with_name("Ico (Europe).chd"))
        self.game.write_bytes(b"another")
        renamed = {"when": "2026-12-29 10:00:00", "games": [["ps2", f"{NAME}.chd", "Ico (Europe).chd"]]}
        (self.root / ".renames.jsonl").write_text(json.dumps(renamed) + '\n{"when": "", "games": null}\n')
        self.run_tool()
        self.assertEqual([self.rows()[name]["url"][-2:] for name in ("Ico (Europe).chd", self.game.name)], ["77", "88"])

    def test_two_pages_that_both_fit_leave_it_unknown(self):
        with open(self.root / "downloads.txt", "a") as file:
            file.write(f"# done 2026-12-30T10:00:00 https://vimm.net/vault/88 ps2 {NAME}.7z\n")
        self.run_tool()
        self.assertIsNone(self.rows()[self.game.name]["url"])

    def test_renamed_discs_and_xbox_names(self):
        self.game.with_name("New (Disc 1).chd").write_bytes(b"1")
        (self.root / ".renames.jsonl").write_text(json.dumps({"when": "2026-12-29 10:00:00", "games": [["ps2", f"{NAME} (Disc 1).chd", "New (Disc 1).chd"]]}))
        (self.root / "xbox").mkdir()
        (self.root / "xbox/Halo (USA) (v1.0).xiso.iso").write_bytes(b"x")
        with open(self.root / "downloads.txt", "a") as file:
            file.write("# done 2026-12-30T10:00:00 https://vimm.net/vault/99 xbox Halo (USA) (v1.0).7z\n")
        self.run_tool()
        self.assertEqual({row["url"][-2:] for row in self.rows().values()}, {"77", "99"})

    def test_a_cut_off_letter_in_a_log_is_skipped(self):
        with open(self.root / ".downloads.jsonl", "ab") as file:
            file.write(b'\n{"file": "Pok\xc3')
        self.run_tool()
        self.assertEqual(self.code, 0)

    def test_searching_ignores_what_is_unknown(self):
        self.assertIn("0 games found", self.run_tool(FIND="none"))

    def test_a_result_for_a_game_it_does_not_have_is_reported(self):
        self.run_tool()
        new = self.game.with_name("New.chd")
        new.write_bytes(b"new")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            database.note(self.root, {new: {"official": "New"}, self.root / "ps2/away.chd": {"official": "Away"}, self.game: {"official": NAME}})
        self.assertIn("doesn't have 1 of these", output.getvalue())
        self.assertEqual(self.rows()[self.game.name]["official"], NAME)

    def test_make_names_and_make_achievements_add_and_clear(self):
        folder = self.root / "gba"
        folder.mkdir()
        game = folder / "Test.gba"
        game.write_bytes(b"cartridge")
        self.run_tool()
        official = mock.Mock(by_sha1={hashlib.sha1(b"cartridge").hexdigest(): "Test (USA)"}, names={"Test (USA)"}, every={})
        sets = [{"Title": "Test", "ID": 5, "NumAchievements": 7, "Points": 70, "Hashes": ["ab"]}]
        for expected in (("Test (USA)", 5, 7, 70), (None,) * 4):
            with (contextlib.redirect_stdout(io.StringIO()), mock.patch.object(names, "ROOT", self.root), mock.patch.object(names, "Official", return_value=official),
                  mock.patch.object(achievements, "fingerprint", return_value="ab")):
                names.check_folder("gba")
                achievements.check("gba", 5, [game], "hasher", sets)
            row = self.rows()[game.name]
            self.assertEqual((row["official"], row["achievements_id"], row["achievements"], row["points"]), expected)
            official.by_sha1, sets = {}, []

    def test_a_deleted_game_stays_known_as_gone(self):
        self.run_tool()
        self.game.unlink()
        self.assertIn("1 download with no finished game", self.run_tool())
        self.assertTrue(self.rows()[self.game.name]["gone"])
        self.game.write_bytes(b"back")
        self.run_tool()
        self.assertIsNone(self.rows()[self.game.name]["gone"])

    def test_checksums_from_make_health_are_used(self):
        stat = self.game.stat()
        (self.root / ".checksums.json").write_text(json.dumps({"files": {f"ps2/{self.game.name}": [stat.st_size, stat.st_mtime_ns, "ab"]}}))
        self.assertNotIn("reading", self.run_tool(HASH="1"))
        self.assertEqual(self.rows()[self.game.name]["sha1"], "ab")

    def test_other_tools_add_nothing_without_a_database(self):
        database.note(self.root, {self.game: {"official": NAME}})
        self.assertFalse((self.root / database.NAME).exists())

    def test_a_broken_database_stops_nothing_else(self):
        (self.root / database.NAME).write_bytes(b"not a database" * 100)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            database.note(self.root, {self.game: {"official": NAME}})
        self.assertIn("Couldn't add", output.getvalue())
        self.assertIn("delete it", self.run_tool())
        self.assertEqual((self.code, self.game.read_bytes()), (1, b"disc"))


if __name__ == "__main__":
    unittest.main()
