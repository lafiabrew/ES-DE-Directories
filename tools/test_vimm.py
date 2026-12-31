"""Tests for vimm.py. None of them goes online or opens a browser."""

import contextlib
import io
import json
import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import database
import discs
import systems
import vimm

PSP, PS2 = "https://vimm.net/vault/23755", "https://vimm.net/vault/7959"
FROM_VIMM = "[ZoneTransfer]\nZoneId=3\nReferrerUrl=https://vimm.net/\nHostUrl=https://dl2.vimm.net/\n"


class Case(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root, self.inbox = Path(scratch.name) / "ROMs", Path(scratch.name) / "Downloads"
        for folder in (self.root / "psp", self.root / "ps2", self.inbox):
            folder.mkdir(parents=True)
        self.list = self.root / vimm.LIST
        self.opened, self.on_open, self.title = [], {}, ""
        self.notify = mock.Mock()
        self.ask = mock.Mock(side_effect={"23755": "PSP", "7959": "PS2"}.get)
        for target, name, new in ((vimm, "ask_console", self.ask), (vimm, "PAUSE", 0), (vimm, "titles", lambda *_, **__: self.title), (vimm, "notify", self.notify), (vimm, "open_page", self.open_page),
                                  (vimm, "downloads_folder", lambda: self.inbox), (discs, "WORK", Path(scratch.name) / "work")):
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)

    def open_page(self, url):
        self.opened.append(url)
        self.on_open.get(url, lambda: None)()

    def arrive(self, name, record=FROM_VIMM):
        path = self.inbox / name
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("game.iso", name)
        if record:
            Path(f"{path}:Zone.Identifier").write_text(record)
        return path

    def run_tool(self, *args, typed=(), says=False):
        output, typed = io.StringIO(), iter(typed)
        with contextlib.redirect_stdout(output), mock.patch.object(vimm, "typed", lambda: next(typed, None)), \
                mock.patch.object(vimm, "confirm", return_value=says) as self.confirm:
            code = vimm.main(args, root=self.root)
        return code, output.getvalue()


class QueueTest(Case):
    def test_adding_finds_links_in_any_text_and_looks_up_each_console_once(self):
        code, output = self.run_tool("queue", f"-> {PSP} is PSP, {PS2}, etc {PSP}")
        self.assertEqual((code, self.list.read_text()), (0, f"{PSP} psp\n{PS2} ps2\n"), output)
        self.run_tool("queue", PS2)
        self.assertEqual(self.list.read_text(), f"{PSP} psp\n{PS2} ps2\n")
        self.assertEqual(self.ask.call_count, 2)

    def test_links_pasted_into_the_file_work_and_the_rest_of_it_survives(self):
        self.list.write_text(f"# mine\n{PSP}\nhttps://example.com/x\n")
        _, output = self.run_tool("queue")
        self.assertEqual(self.list.read_text(), f"# mine\n{PSP} psp\nhttps://example.com/x\n")
        self.assertIn("not a Vimm page: https://example.com/x", output)

    def test_a_page_without_a_console_can_be_given_a_folder(self):
        _, output = self.run_tool("queue", "https://vimm.net/vault/12000")
        self.assertIn("names no console", output)
        self.list.write_text("https://vimm.net/vault/12000 psp\n")
        _, output = self.run_tool("queue")
        self.assertIn("Next: make download", output)

    def test_every_folder_name_is_one_es_de_uses(self):
        known = {path.parent.name for path in systems.ROOT.glob("ROMs/*/systeminfo.txt")} | {path.parent.name for path in systems.ROOT.glob("*/systeminfo.txt")}
        if not known:
            self.skipTest("the ES-DE folders aren't here")
        self.assertEqual({*vimm.FOLDERS.values()} - known, set())


    def test_names_are_added_from_the_public_lists_and_survive_a_download(self):
        self.list.write_text(f"# mine\n{PSP}\n{PS2} ps2 opened 2026-12-28T20:00:00\n")
        pages = {vimm.PAGE + "PSP/S": '<a href="/vault/2">Other</a><a href="/vault/PSP/S/?page=2">2</a> <a href="/vault/PSP/S/?page=2">Next</a>',
                 vimm.PAGE + "PSP/S/?page=2": '<a href="/vault/23755" onmouseover="x(this)">Simpsons  Game &amp; <b>#1</b></a>',
                 vimm.PAGE + "PS2/A": '<a href="/vault/7959">An opened Door</a><a href="/vault/1">Other</a>'}
        with mock.patch.object(vimm, "list_page", side_effect=lambda at: pages.get(at, "")) as read:
            code, output = self.run_tool("titles")
        self.assertEqual(code, 0, output)
        named = f"# mine\n{PSP} psp # Simpsons Game & #1\n{PS2} ps2 opened 2026-12-28T20:00:00 # An opened Door\n"
        self.assertEqual(self.list.read_text(), named)
        self.assertNotIn(mock.call(vimm.PAGE + "PS2/B"), read.mock_calls)  # It had everything by then.
        self.on_open[PSP + vimm.MARK] = self.on_open[PSP] = lambda: self.arrive("Simpsons.zip")
        self.assertIn("Simpsons Game & #1", self.run_tool("queue")[1])
        items = vimm.Queue(self.root).waiting()
        vimm.Queue(self.root).change(items[0], items[0]._replace(opened=1))
        self.assertIn("# Simpsons Game & #1\n", self.list.read_text())

    def test_a_check_for_a_person_keeps_the_names_found_so_far(self):
        self.list.write_text(f"{PSP} psp\n{PS2} ps2\n")
        pages = {vimm.PAGE + "PS2/A": '<a href="/vault/7959">A Game</a>', vimm.PAGE + "PSP/A": '<form id="turnstile-form">'}
        with mock.patch.object(vimm, "list_page", side_effect=lambda at: pages.get(at, "")):
            code, output = self.run_tool("titles")
        self.assertEqual((code, self.list.read_text()), (1, f"{PSP} psp\n{PS2} ps2 # A Game\n"), output)
        self.assertIn("try again later", output)


class FindTest(Case):
    def row(self, number, title, regions=("USA",), version="1.0", label=""):
        flags = "".join(f'<img class="flag" title="{region}">' for region in regions)
        label = label and f'&nbsp; <b class="redBorder" style="x" title="{label}">{label[0]}</b>'
        return f'<tr><td style="x"><a href="/vault/{number}" onmouseover="x(this)">{title}</a>{label}</td><td>{flags}</td><td>{version}</td><td>en</td></tr>'

    def find(self, games, *rows):
        with mock.patch.object(vimm, "list_page", return_value="<table>" + "".join(rows)) as self.read:
            return self.run_tool("find", games)

    def test_only_the_same_release_is_added(self):
        code, output = self.find("psp/Tale of X, The - Bob's Day (USA, Canada) (En,Fr).chd", self.row(1, "Cheats for The Tale of X: Bob&#039;s Day"),
                                 self.row(2, "Tale of X, The: Bob&#039;s Day", ("Europe",)), self.row(3, "Tale of X, The: Bob&#039;s Day", ("USA", "Canada")),
                                 self.row(4, "Tale of X, The: Bob&#039;s Day", ("USA", "Canada"), label="Prototype"))
        self.assertEqual((code, self.list.read_text()), (0, f"{vimm.PAGE}3 psp # Tale of X, The - Bob's Day (USA, Canada) (En,Fr)\n"), output)
        self.assertIn("q=Tale+of+X+Bob%27s+Day", self.read.mock_calls[0].args[0])
        self.assertIn("listed", self.find("psp/Tale of X, The - Bob's Day (USA, Canada)", self.row(3, "Tale of X, The: Bob&#039;s Day", ("USA", "Canada")))[1])

    def test_the_version_has_to_match(self):
        for tag, version, same in (("", "1.0", True), ("", "1.1", False), (" (Rev 1)", "1.1", True), (" (Rev 1)", "1.01", False), (" (Rev 1)", "1.0", False),
                                   (" (v2.00)", "2.0", True), (" (v2.01)", "2.1", False), ("", "2002-08-25", False), (" (Hack)", "1.0", False), (" (Disc 1)", "1.0", False)):
            with self.subTest(tag=tag, version=version):
                self.assertEqual(vimm.is_same(f"Game (USA){tag}", vimm.Found("1", "Game", ("USA",), version, "")), same)

    def test_what_is_unsure_is_shown_and_not_added(self):
        code, output = self.find("psp/Game; Game (USA); ps2/Gone (USA)", self.row(1, "Game"), self.row(2, "Game", label="Demo"))
        self.assertEqual((code, self.list.exists()), (1, False), output)
        self.assertIn(f"{vimm.PAGE}2  Game (USA) 1.0 Demo", output)
        self.assertIn("write its folder first", output)

    def test_a_game_that_was_downloaded_or_is_still_here_is_mentioned(self):
        self.list.write_text(f"# done 2026-12-28 {PSP} psp Game (USA).7z\n")
        (self.root / "psp/Game (USA).chd").touch()
        _, output = self.find("psp/Game (USA).chd", self.row(23755, "Game"))
        self.assertIn("downloaded before", output)
        self.assertIn("Game (USA).chd is still in psp", output)
        self.assertEqual(self.list.read_text(), f"# done 2026-12-28 {PSP} psp Game (USA).7z\n")

    def test_a_game_under_another_name_is_mentioned_and_still_added(self):
        for folder, facts, same in (("psp", {"page": "23755"}, True), ("psp", {"official": "Game (USA)"}, True), ("psp", {"official": "Game (USA) (En,Fr).iso"}, True),
                                    ("psp", {}, False), ("psp", {"official": "Game (Europe)", "page": "1"}, False), ("psp", {"official": "Game (USA) (Rev 1)"}, False),
                                    ("gb", {"official": "Game (USA)"}, True), ("gbc", {"official": "Game (USA)"}, True)):
            with self.subTest(folder=folder, facts=facts):
                self.list.unlink(missing_ok=True)
                (self.root / database.NAME).unlink(missing_ok=True)
                path = self.root / folder / "mine.chd"
                path.parent.mkdir(exist_ok=True)
                path.touch()
                row = {"folder": folder, "name": path.name, "size": 0, "modified": path.stat().st_mtime_ns, **facts}
                with database.opened(self.root) as data, data:
                    data.execute(f"INSERT INTO files ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
                queue, output = vimm.Queue(self.root), io.StringIO()
                with contextlib.redirect_stdout(output):
                    vimm.add_page(queue, self.root, "gbc" if folder == "gb" else folder, "Game (USA)", "23755", database.known(self.root))
                self.assertEqual(f"already, as {folder}/mine.chd" in output.getvalue(), same, output.getvalue())
                self.assertIn("23755", self.list.read_text())
                if folder == "psp":
                    self.list.unlink()
                    self.assertEqual("already, as" in self.find("psp/Game (USA)", self.row(23755, "Game"))[1], same)

    def test_it_stops_at_a_check_for_a_person(self):
        code, output = self.find("psp/A (USA); psp/B (USA)", '<form id="turnstile-form">')
        self.assertEqual((code, self.read.call_count), (1, 1), output)


class DownloadTest(Case):
    def test_each_download_goes_to_its_console_and_is_not_asked_for_again(self):
        self.list.write_text(f"{PSP}\n{PS2}\n")
        self.on_open = {PSP: lambda: self.arrive("A.zip"), PS2: lambda: self.arrive("B.zip")}
        code, output = self.run_tool("download")
        self.assertEqual(code, 0, output)
        self.assertTrue((self.root / "psp" / "A.zip").exists() and (self.root / "ps2" / "B.zip").exists())
        self.assertFalse((self.inbox / "A.zip").exists())
        self.assertIn("make ps2 psp", output)
        self.assertIn("Added 0", self.run_tool("queue", PSP)[1])
        self.run_tool("download")
        self.assertEqual(self.opened, [PSP, PS2])

    def test_links_pasted_during_a_run_are_downloaded_too(self):
        self.list.write_text(PSP)

        def paste():
            self.list.write_text(f"{self.list.read_text()}{PS2}\n")
            self.arrive("A.zip")

        self.on_open = {PSP: paste, PS2: lambda: self.arrive("B.zip")}
        code, output = self.run_tool("download")
        self.assertEqual((code, self.opened), (0, [PSP, PS2]), output)

    def test_a_page_that_cannot_be_used_is_mentioned_once(self):
        self.list.write_text(f"https://vimm.net/vault/12000\n{PSP}\n{PS2}\n")
        self.on_open = {PSP: lambda: self.arrive("A.zip"), PS2: lambda: self.arrive("B.zip")}
        _, output = self.run_tool("download")
        self.assertEqual(output.count("names no console"), 1, output)
        self.assertEqual(self.opened, [PSP, PS2])

    def test_other_downloads_are_left_alone(self):
        self.list.write_text(PSP)
        old = self.arrive("old.zip")
        other_page = FROM_VIMM.replace("https://vimm.net/\n", f"{PS2}\n")
        self.on_open[PSP] = lambda: (self.arrive("work.zip", "HostUrl=https://notvimm.net/work.zip\n"), self.arrive("other.zip", other_page),
                                     self.arrive("unknown.zip", None))
        old_time = time.time() - 1000
        os.utime(old, (old_time, old_time))
        code, output = self.run_tool("download", typed=[None] * (vimm.PATIENCE + 5) + ["s"])
        self.assertEqual(code, 1, output)
        self.assertEqual(self.confirm.call_count, 1)  # Only about the one that Windows says nothing about.
        self.assertEqual(sorted(path.name for path in self.inbox.glob("*.zip")), ["old.zip", "other.zip", "unknown.zip", "work.zip"])
        self.assertIn(PSP, self.list.read_text())

    def test_the_browser_may_note_the_origin_a_moment_later(self):
        self.list.write_text(PSP)
        self.on_open[PSP] = lambda: self.arrive("A.zip")
        with mock.patch.object(vimm, "came_from", side_effect=[(None, None), (None, None), ("vimm", None)]):
            code, output = self.run_tool("download")
        self.assertEqual((code, self.confirm.call_count), (0, 0), output)
        self.assertNotIn("left alone", output)

    def test_a_page_that_leads_nowhere_does_not_hold_up_the_rest(self):
        for title in ("No Download button here", "Download clicked"):
            self.list.write_text(f"{PSP}\n{PS2}\n")
            self.title, self.on_open = title, {PS2: lambda: self.arrive("B.zip")}
            with mock.patch.object(vimm, "STALLED", 0):
                code, output = self.run_tool("download")
            self.assertEqual(code, 1, output)
            self.assertIn(PSP + " psp", self.list.read_text())
            (self.root / "ps2" / "B.zip").unlink()

    def test_a_restart_does_not_download_the_same_game_twice(self):
        self.list.write_text(f"{PSP} psp opened 2026-12-28T18:00:00\n")
        going = self.inbox / "Unconfirmed 1.crdownload"
        going.write_text("half")

        def finish():
            if going.exists():
                going.unlink()
                self.arrive("A.zip")

        with mock.patch.object(vimm.time, "sleep", lambda _: finish()):
            code, output = self.run_tool("download")
        self.assertEqual((code, self.opened), (0, []), output)
        self.assertTrue((self.root / "psp" / "A.zip").exists())

    def test_it_notes_the_speed(self):
        numbers = ["101", "102"]
        self.list.write_text("".join(f"{vimm.PAGE}{number} ps2\n" for number in numbers))
        for number in numbers:
            self.on_open[vimm.PAGE + number] = lambda number=number: self.arrive(f"{number}.zip")
        code, output = self.run_tool("download")
        self.assertEqual((code, output.count("MB/s on average")), (0, 2), output)
        noted = [json.loads(line) for line in (self.root / vimm.HISTORY).read_text().splitlines()]
        self.assertEqual([note["page"] for note in noted], numbers)

    def test_it_stops_when_no_page_gives_a_download(self):
        self.list.write_text("".join(f"https://vimm.net/vault/{number} psp\n" for number in range(1, 9)))
        self.title = "No Download button here"
        with mock.patch.object(vimm, "STALLED", 0):
            code, output = self.run_tool("download")
        self.assertEqual((code, len(self.opened)), (1, vimm.IN_A_ROW), output)

    def test_an_unanswered_check_is_waited_for(self):
        self.list.write_text(PSP)
        self.title = "Are you human? Click here"
        with mock.patch.object(vimm, "STALLED", 0):
            _, output = self.run_tool("download", typed=[None] * 20 + ["s"])
        self.assertNotIn("stopped", output)
        self.assertIn("skipped", output)
        self.assertEqual(self.notify.call_count, 1)

    def test_a_page_that_is_done_is_not_downloaded_again(self):
        self.list.write_text(f"# done 2026-12-28 {PSP} psp A.zip\n{PSP}\n")
        self.assertIn("Nothing to download", self.run_tool("download")[1])

    def test_an_unfinished_download_is_not_moved(self):
        self.list.write_text(PSP)

        def half():
            path = self.arrive("A.zip")
            path.write_bytes(path.read_bytes()[:-10])

        self.on_open[PSP] = half
        _, output = self.run_tool("download", typed=[None, "s"])
        self.assertIn("isn't complete yet", output)
        self.assertTrue((self.inbox / "A.zip").exists())

    def test_a_download_that_finished_after_stopping_is_picked_up(self):
        self.list.write_text(PSP)
        self.on_open[PSP] = mock.Mock(side_effect=KeyboardInterrupt)
        self.assertEqual(self.run_tool("download")[0], 130)
        self.arrive("A.zip")
        self.on_open = {}
        code, output = self.run_tool("download", says=True)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.confirm.call_count, 1)
        self.assertTrue((self.root / "psp" / "A.zip").exists())

    def test_nothing_is_replaced(self):
        self.list.write_text(PSP)
        (self.root / "psp" / "A.zip").write_text("mine")
        self.on_open[PSP] = lambda: self.arrive("A.zip")
        code, output = self.run_tool("download")
        self.assertEqual(code, 1)
        self.assertIn("already has a A.zip", output)
        self.assertEqual((self.root / "psp" / "A.zip").read_text(), "mine")
        self.assertTrue((self.inbox / "A.zip").exists())

    def test_another_drive(self):
        path = self.arrive("A.zip")
        data = path.read_bytes()
        link = vimm.os.link

        def refuse(source, target):
            if source == path:
                raise OSError(vimm.errno.EXDEV, "another drive")
            link(source, target)

        with mock.patch.object(vimm.os, "link", refuse):
            vimm.move(path, self.root / "psp")
        self.assertEqual((self.root / "psp" / "A.zip").read_bytes(), data)
        self.assertFalse(path.exists())

    def test_a_7z_is_whole_when_its_size_matches_its_header(self):
        path = self.inbox / "A.7z"
        whole = b"7z\xbc\xaf\x27\x1c\0\x04" + bytes(4) + (100).to_bytes(8, "little") + (20).to_bytes(8, "little") + bytes(4 + 120)
        for data, expected in ((whole, True), (whole[:-1], False), (whole + b"x", False), (b"", False), (b"<html>", False)):
            path.write_bytes(data)
            self.assertEqual(vimm.is_whole(path), expected)


class WithoutTitlesTest(Case):
    def test_a_page_without_a_download_is_given_up_on_when_nobody_can_type(self):
        with (mock.patch.object(vimm, "sees_titles", return_value=False), mock.patch.object(vimm, "open_page"), mock.patch.object(vimm, "notify"),
              mock.patch.object(vimm, "titles", return_value=""), mock.patch.object(vimm, "typed", return_value=None), mock.patch.object(vimm, "STALLED", 0),
              mock.patch.object(vimm, "GIVE_UP", 0), mock.patch.object(vimm.sys, "stdin", mock.Mock(isatty=lambda: False)), self.assertRaises(vimm.Stuck)):
            vimm.wait(vimm.Item("1", "psp"), self.inbox, {}, False)


class MinimizedTest(Case):
    def setUp(self):
        super().setUp()
        self.did = []
        for name in ("minimized", "sees_titles"):  # As on Windows, wherever the tests run.
            patch = mock.patch.object(vimm, name, lambda: True)
            patch.start()
            self.addCleanup(patch.stop)
        for name in ("bring_up", "minimize", "close"):
            patch = mock.patch.object(vimm, name, lambda window, name=name: self.did.append((name, window)))
            patch.start()
            self.addCleanup(patch.stop)
        self.list.write_text(f"{PSP} psp\n")

    def open_page(self, url):
        super().open_page(url)
        return 7

    def test_the_window_closes_once_the_file_is_there(self):
        self.on_open[PSP] = lambda: self.arrive("Game.zip")
        code, output = self.run_tool("download")
        self.assertEqual((code, self.did), (0, [("close", 7)]), output)

    def test_the_window_comes_up_for_the_check_and_goes_down_after_it(self):
        said = iter(["Are you human? Click here", "Are you human? Click here", "Download clicked"])

        def titles(*_, **__):
            title = next(said, None)
            if title is None:
                self.arrive("Game.zip")
            return title or "Download clicked"
        with mock.patch.object(vimm, "titles", titles), mock.patch.object(vimm.time, "monotonic", side_effect=range(0, 10**6, 20)):
            code, output = self.run_tool("download")
        self.assertEqual((code, self.did), (0, [("bring_up", 7), ("minimize", 7), ("close", 7)]), output)
        self.assertEqual(self.notify.call_args_list[0].args[0], "Are you human?")

    def test_a_skipped_page_stays_open_because_its_download_may_be_going(self):
        self.run_tool("download", typed=["s"])
        self.assertEqual(self.did, [])

    def look(self, titles, typed=()):
        """Download with these titles, one per look, while each look at the clock is 20 seconds later."""
        said = iter(titles)
        with mock.patch.object(vimm, "titles", lambda *_, **__: next(said, "")), mock.patch.object(vimm.time, "monotonic", side_effect=range(0, 10**6, 20)):
            return self.run_tool("download", typed=typed)[1]

    def test_a_closed_window_is_noticed(self):
        self.assertIn("its window was closed", self.look([]))

    def test_a_page_without_a_button_is_closed(self):
        self.assertIn("no Download button", self.look(["No Download button here"]))
        self.assertEqual(self.did, [("close", 7)])

    def test_titles_of_earlier_pages_dont_count_when_the_window_isnt_found(self):
        with mock.patch.object(vimm, "open_page", lambda url: None):
            self.assertIn("its window was closed, or couldn't be found", self.look(["No Download button here"] * 999))

    def test_opening_again_tells_again_about_the_check(self):
        self.look(["Are you human?"] * 4, typed=[None, None, None, None, None, "", None])
        self.assertEqual(self.did.count(("bring_up", 7)), 2)
        self.assertEqual(self.did.count(("close", 7)), 1)

    def test_the_old_window_stays_if_opening_again_fails(self):
        numbers = iter([7, None])
        with mock.patch.object(vimm, "open_page", lambda url: next(numbers)):
            self.look([], typed=[None, ""])
        self.assertNotIn(("close", 7), self.did)


class AddOnTest(unittest.TestCase):
    def test_minimized_pages_need_the_add_on(self):
        for add_on, asked, expected in ((None, "1", False), (("msedge", "Default"), "1", True), (("msedge", "Default"), "0", False), (("msedge", "Default"), "", False)):
            with mock.patch.dict(os.environ, MINIMIZED=asked), mock.patch.object(vimm.shutil, "which", return_value="x"), \
                    mock.patch.object(vimm, "browser_with_add_on", lambda add_on=add_on: add_on):
                self.assertEqual(vimm.minimized(), expected)

    def test_pages_carry_the_mark_that_the_add_on_looks_for(self):
        with mock.patch.object(vimm.shutil, "which", return_value=None), mock.patch.object(vimm.webbrowser, "open") as browser:
            vimm.open_page(PSP)
        browser.assert_called_once_with(PSP + vimm.MARK)
        script = (Path(vimm.__file__).parent / "browser" / "click.js").read_text(encoding="utf-8")
        self.assertIn(f'const MARK = "{vimm.MARK[1:]}"', script)

    def test_pages_open_where_the_add_on_is_turned_on(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder)
            self.assertFalse(vimm.has_add_on(profile))
            (profile / "Preferences").write_text("{}")
            for reasons, expected in (([], True), ([1], False)):
                add_on = {"path": "C:\\ROMs\\tools\\browser", "disable_reasons": reasons}
                (profile / "Secure Preferences").write_text(json.dumps({"extensions": {"settings": {"a": add_on}}}))
                self.assertEqual(vimm.has_add_on(profile), expected)


if __name__ == "__main__":
    unittest.main()
