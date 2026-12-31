"""Tests for wanted.py. None of them goes online."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import achievements
import database
import vimm
import wanted
from systems import SYSTEMS


def file(name, patch=None):
    return {"Name": name, "PatchUrl": patch, "MD5": "0" * 32, "Labels": []}


def page(number, title, *regions, version="1.0"):
    return vimm.Found(str(number), title, regions, version, "")


class WantedTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "ROMs"
        (self.root / "psp").mkdir(parents=True)
        self.key, self.user = Path(scratch.name) / "key", Path(scratch.name) / "user"
        self.key.write_text("secret")
        self.user.write_text("somebody")
        for target, name, new in ((achievements, "KEY", self.key), (wanted, "USER", self.user), (vimm, "PAUSE", 0)):
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)

    def run_tool(self, files=(), pages=(), title="Tale", console=41, says=True, search=None):
        games = [{"ID": 7, "Title": title, "ConsoleID": console, "ConsoleName": "Some console"}]
        answers = {"GetUserWantToPlayList": {"Total": 1, "Results": games}, "GetGameHashes": {"Results": list(files)}}
        output = io.StringIO()
        with (contextlib.redirect_stdout(output), mock.patch.object(achievements, "ask_site", lambda what, key, **_: answers[what]),
              mock.patch.object(vimm, "search", search or mock.Mock(return_value=list(pages))) as self.search):
            code = wanted.main([], self.root, lambda question: says)
        listed = self.root / vimm.LIST
        return code, output.getvalue(), [item.number for item in vimm.Queue(self.root).waiting()] if listed.exists() else []

    def test_a_release_that_achievements_work_with_is_added(self):
        code, output, added = self.run_tool([file("Tale (Europe).iso"), file("Tale (USA).iso")], [page(1, "Tale", "Europe"), page(2, "Tale", "USA")])
        self.assertEqual((code, added), (0, ["2"]), output)
        self.assertNotIn("secret", output)
        self.assertNotIn("somebody", output)

    def test_another_release_or_a_patched_one_is_not_added(self):
        for files in ([file("Tale (Japan).iso")], [file("Tale (USA).iso", "https://example.com/patch.zip")], [file(None)], []):
            code, output, added = self.run_tool(files, [page(2, "Tale", "USA")])
            self.assertEqual((code, added), (0, []), output)
            self.assertIn("unsure", output)

    def test_nothing_is_added_without_a_yes(self):
        self.assertEqual(self.run_tool([file("Tale (USA).iso")], [page(2, "Tale", "USA")], says=False)[2], [])

    def test_a_game_that_is_here_is_not_looked_up(self):
        (self.root / "psp/Tale (Japan).chd").touch()
        code, output, added = self.run_tool([file("Tale (USA).iso")], [page(2, "Tale", "USA")])
        self.assertEqual((code, added), (0, []), output)
        self.assertIn("here", output)
        self.search.assert_not_called()

    def remember(self, name, folder="psp", **facts):
        path = self.root / folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"disc")
        stat = path.stat()
        row = {"folder": folder, "name": name, "size": stat.st_size, "modified": stat.st_mtime_ns, **facts}
        with database.opened(self.root) as data, data:
            data.execute(f"INSERT INTO files ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
        return path

    def test_a_game_under_another_name_is_known_by_its_contents(self):
        for facts in ({"achievements_id": 7}, {"official": "Tale (Japan)"}, {"official": "Tale (Japan).iso"}):
            with self.subTest(facts=facts):
                path = self.remember("my favourite.chd", **facts)
                code, output, added = self.run_tool([file("Tale (USA).iso")], [page(2, "Tale", "USA")])
                self.assertEqual((code, added), (0, []), output)
                self.assertIn("here     psp/my favourite.chd", output)
                self.search.assert_not_called()
                path.unlink()
                (self.root / database.NAME).unlink()

    def test_old_facts_and_other_games_do_not_count(self):
        def grow(path):
            stat = path.stat()
            path.write_bytes(b"longer than before")
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))

        for name, facts, change in (("unknown", {}, None), ("other", {"achievements_id": 8}, None), ("other", {"official": "Another Tale (USA)"}, None),
                                    ("bigger", {"achievements_id": 7}, grow), ("newer", {"achievements_id": 7}, lambda path: os.utime(path, (1, 1))),
                                    ("deleted", {"achievements_id": 7}, Path.unlink), ("gone", {"achievements_id": 7, "gone": "2026-12-30"}, None),
                                    ("demo", {"official": "Tale (USA) (Demo)"}, None), ("Tale (USA) (Demo)", {}, None),
                                    ("Tale (USA)", {"achievements_id": 8}, None), ("Tale (USA)", {"official": "Another Tale (USA)"}, None)):
            with self.subTest(name=name, facts=facts):
                path = self.remember(f"{name}.chd", **facts)
                if change:
                    change(path)
                code, output, added = self.run_tool([file("Tale (USA).iso")], [page(2, "Tale", "USA")])
                self.assertEqual((code, added), (0, ["2"]), output)
                for used in (path, self.root / database.NAME, self.root / vimm.LIST):
                    used.unlink(missing_ok=True)

    def test_game_boy_games_are_known_in_both_folders(self):
        for folder in ("gb", "gbc"):
            for console in (4, 6):
                with self.subTest(folder=folder, console=console):
                    path = self.remember("mine.gbc", folder, achievements_id=7)
                    self.assertIn(f"here     {folder}/mine.gbc", self.run_tool(console=console)[1])
                    path.unlink()
                    (self.root / database.NAME).unlink()

    def test_the_database_is_read_once(self):
        with mock.patch.object(database, "known", return_value={}) as known:
            self.run_tool([file("Tale (USA).iso")], [page(2, "Tale", "USA")])
        known.assert_called_once()

    def test_a_broken_database_does_not_stop_it(self):
        (self.root / database.NAME).write_bytes(b"not a database" * 100)
        code, output, added = self.run_tool([file("Tale (USA).iso")], [page(2, "Tale", "USA")])
        self.assertEqual((code, added), (0, ["2"]), output)
        self.assertIn("only compared by file name", output)

    def test_hacks_and_other_consoles_are_skipped(self):
        for about in ({"title": "~Hack~ Tale"}, {"console": 999}):
            self.assertIn("skipped", self.run_tool(**about)[1])
            self.search.assert_not_called()

    def test_a_check_for_a_person_stops_it(self):
        code, output, added = self.run_tool([file("Tale (USA).iso")], search=mock.Mock(side_effect=vimm.Stuck("a person is needed")))
        self.assertEqual((code, added), (1, []), output)

    def test_a_long_list_is_read_to_the_end(self):
        pages = [{"Total": 3, "Results": [1, 2]}, {"Total": 3, "Results": [3]}]
        with mock.patch.object(achievements, "ask_site", side_effect=pages) as ask:
            self.assertEqual(wanted.get_wanted("me", "key"), [1, 2, 3])
        self.assertEqual([call.kwargs["o"] for call in ask.mock_calls], [0, 2])

    def test_the_consoles_agree_with_the_other_tools(self):
        for number, console in wanted.CONSOLES.items():
            self.assertIn(vimm.FOLDERS[console], SYSTEMS)
        for folder, number in achievements.CONSOLES.items():
            if number in wanted.CONSOLES:
                self.assertEqual(vimm.FOLDERS[wanted.CONSOLES[number]], folder)


if __name__ == "__main__":
    unittest.main()
