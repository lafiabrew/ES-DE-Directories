"""Tests for wanted.py. None of them goes online."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import achievements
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
