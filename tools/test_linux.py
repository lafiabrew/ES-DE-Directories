"""Tests for linux.py and programs.py. None of them installs anything or opens a browser."""

import contextlib
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import linux
import programs
import vimm


class HistoryTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.profile = self.home / ".config/chromium/Default"
        self.profile.mkdir(parents=True)
        self.game = self.home / "Game.7z"
        self.game.write_bytes(b"game")
        for patch in (mock.patch.object(linux.Path, "home", return_value=self.home),
                      mock.patch.object(linux.shutil, "which", lambda name, **_: f"/usr/bin/{name}" if name == "chromium" else None)):
            patch.start()
            self.addCleanup(patch.stop)

    def note(self, state=1, size=4, referrer="https://vimm.net/vault/7292", url="https://dl2.vimm.net/?mediaId=1"):
        with contextlib.closing(sqlite3.connect(self.profile / "History")) as data, data:
            data.execute("CREATE TABLE IF NOT EXISTS downloads (id INTEGER PRIMARY KEY, target_path, state, received_bytes, referrer, tab_url)")
            data.execute("CREATE TABLE IF NOT EXISTS downloads_url_chains (id, chain_index, url)")
            number = data.execute("INSERT INTO downloads (target_path, state, received_bytes, referrer, tab_url) VALUES (?, ?, ?, ?, '')",
                                  (str(self.game), state, size, referrer)).lastrowid
            data.execute("INSERT INTO downloads_url_chains VALUES (?, 0, ?)", (number, url))

    def test_a_download_is_recognised_by_the_browsers_history(self):
        self.note()
        self.assertEqual(vimm.came_from(self.game), ("vimm", "7292"))

    def test_a_download_from_another_site_is_not_taken_for_ours(self):
        self.note(referrer="https://notvimm.net/", url="https://notvimm.net/Game.7z")
        self.assertEqual(vimm.came_from(self.game)[0], "elsewhere")

    def test_a_file_that_a_vimm_page_links_to_elsewhere_is_not_taken(self):
        self.note(url="https://other.example/Game.7z")
        self.assertEqual(vimm.came_from(self.game)[0], "elsewhere")

    def test_a_browser_that_only_left_its_history_here_counts(self):
        self.profile = self.home / ".var/app/com.google.Chrome/config/google-chrome/Default"
        self.profile.mkdir(parents=True)
        self.note()
        self.assertEqual(vimm.came_from(self.game), ("vimm", "7292"))

    def test_an_unfinished_or_earlier_download_with_this_name_says_nothing(self):
        for about in ({"state": 0}, {"size": 3}):
            self.note(**about)
            self.assertEqual(linux.origin_record(self.game), "")

    def test_no_history_or_a_damaged_one_says_nothing(self):
        self.assertEqual(linux.origin_record(self.game), "")
        (self.profile / "History").write_text("not a database")
        self.assertEqual(linux.origin_record(self.game), "")


class SetupTest(unittest.TestCase):
    def run_tool(self, here=(), manager="apt-get", says=True, windows=False):
        self.here, output = set(here), io.StringIO()
        self.ran = []

        def run(command, **_):
            self.ran.append(command)
            if "install" in command or "-S" in command:
                self.here |= {*programs.WHY}

        with (contextlib.redirect_stdout(output), tempfile.TemporaryDirectory() as root, mock.patch.object(programs, "is_here", lambda name: name in self.here),
              mock.patch.object(programs, "manager", return_value=manager), mock.patch.object(programs, "on_windows", return_value=windows),
              mock.patch.object(programs.os, "geteuid", return_value=1000), mock.patch.object(programs.subprocess, "run", run)):
            code = programs.main([], Path(root), lambda question: says)
        return code, output.getvalue()

    def test_missing_programs_are_installed_after_a_yes(self):
        code, output = self.run_tool(here=["7z"])
        self.assertEqual((code, self.ran), (0, [["sudo", "apt-get", "update"], ["sudo", "apt-get", "install", "mame-tools", "adb", "libnotify-bin"]]), output)

    def test_nothing_is_installed_without_a_yes(self):
        code, output = self.run_tool(says=False)
        self.assertEqual((code, self.ran), (1, []), output)

    def test_nothing_runs_when_all_is_there_or_the_system_is_unknown(self):
        self.assertEqual((self.run_tool(here=programs.WHY)[0], self.ran), (0, []))
        code, output = self.run_tool(manager=None)
        self.assertEqual((code, self.ran), (1, []), output)
        self.assertIn("Distrobox", output)

    def test_with_windows_adb_is_left_to_windows(self):
        code, output = self.run_tool(here=["7z", "chdman"], windows=True)
        self.assertEqual((code, self.ran), (1, []), output)
        self.assertIn("winget", output)
        code, output = self.run_tool(here=["7z"], windows=True)
        self.assertEqual((code, len(self.ran)), (1, 2), output)
        self.assertIn("Still missing: adb", output)

    def test_every_command_is_shown_before_asking(self):
        output = self.run_tool(says=False)[1]
        self.assertIn("sudo apt-get update", output)
        self.assertIn("sudo apt-get install", output)


if __name__ == "__main__":
    unittest.main()
