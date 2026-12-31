"""Tests for plugins.py, with a pretend handheld and downloads from a local folder."""

import contextlib
import hashlib
import http.client
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import plugins
import sync
from test_sync import ADB

MAPPED = "[ControlMapping]\nRightAn.Up = 10-4029\nRightAn.Down = 10-4028\nRightAn.Left = 10-4023\nRightAn.Right = 10-4022\n"


class PluginsTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.phone, self.site, programs = (Path(scratch.name, name) for name in ("phone", "site", "programs"))
        self.stick = self.phone / "ROMs/psp/PSP"
        for folder in (self.stick / "SYSTEM", self.site, programs):
            folder.mkdir(parents=True)
        (self.stick / "SYSTEM/ppsspp.ini").write_text("[General]\nEnablePlugins = True\nLoadPlugins = True\n")
        (self.stick / "SYSTEM/controls.ini").write_text(MAPPED)
        (programs / "adb").write_text(ADB)
        (programs / "adb").chmod(0o755)
        (self.site / "one.prx").write_bytes(b"program one")
        (self.site / "plugin.ini").write_bytes(b"settings one")
        with zipfile.ZipFile(self.site / "two.zip", "w") as archive:
            archive.mkdir("two")
            archive.writestr("two/two.prx", "program two")
            archive.writestr("two/plugin.ini", "settings two")
        page, sums = self.site.as_uri(), {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in self.site.iterdir()}
        known = (plugins.Plugin("one", "Game One", page, {name: sums[name] for name in ("one.prx", "plugin.ini")}),
                 plugins.Plugin("two", "Game Two", page, {"two.zip": sums["two.zip"]}))
        environment = {"PATH": f"{programs}:{os.environ['PATH']}", "PHONE": str(self.phone), "ATTACHED": "THOR\tdevice", "DAMAGE": "", "APPEARS": ""}
        for patch in (mock.patch.dict(os.environ, environment), mock.patch.object(plugins, "PLUGINS", known),
                      mock.patch.object(sync.discs, "WORK", self.phone.parent / "work")):
            patch.start()
            self.addCleanup(patch.stop)

    def run_tool(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = plugins.main()
        return code, output.getvalue()

    def installed(self):
        folder = self.stick / "PLUGINS"
        return {str(path.relative_to(folder)): path.read_bytes() for path in folder.rglob("*") if path.is_file()}

    def test_plugins_are_installed_once(self):
        code, output = self.run_tool()
        self.assertEqual((code, self.installed()), (0, {"one/one.prx": b"program one", "one/plugin.ini": b"settings one",
                                                        "two/two.prx": b"program two", "two/plugin.ini": b"settings two"}), output)
        self.assertIn("uses /sdcard/ROMs/psp/PSP/PLUGINS\n  copied   Game One\n  copied   Game Two\nThe right stick is mapped",
                      output.replace(str(self.phone), "/sdcard"))
        self.assertIn("ready    Game One\n  ready    Game Two\n", self.run_tool()[1])

    def test_they_go_where_ppsspp_was_used_last(self):
        old = self.phone / "PSP/SYSTEM/ppsspp.ini"
        old.parent.mkdir(parents=True)
        old.write_text("")
        os.utime(old, (1, 1))
        self.assertEqual(self.run_tool()[0], 0)
        self.assertEqual(len(self.installed()), 4)
        self.assertFalse((self.phone / "PSP/PLUGINS").exists())

    def test_a_small_change_is_made_to_exactly_the_tested_file(self):
        one = plugins.PLUGINS[0]
        with mock.patch.object(plugins, "PLUGINS", (one._replace(folder="new", changes={"one.prx": (8, ord("o"), ord("X")), "plugin.ini": "other"}),)):
            self.assertEqual(self.run_tool()[0], 0)
        self.assertEqual(self.installed(), {"new/one.prx": b"program Xne", "new/plugin.ini": b"other"})
        with mock.patch.object(plugins, "PLUGINS", (one._replace(changes={"one.prx": (8, ord("?"), ord("X"))}),)):
            code, output = self.run_tool()
        self.assertEqual((code, len(self.installed())), (1, 2))
        self.assertIn("isn't what the change for it expects", output)

    def test_another_version_on_the_handheld_is_left_alone(self):
        (self.stick / "PLUGINS/one").mkdir(parents=True)
        (self.stick / "PLUGINS/one/plugin.ini").write_bytes(b"other settings")  # The program itself isn't there.
        code, output = self.run_tool()
        self.assertEqual((code, {name for name in self.installed() if name.startswith("one/")}), (1, {"one/plugin.ini"}))
        self.assertIn("differs  Game One", output)
        self.assertIn("copied   Game Two", output)

    def test_a_download_that_is_not_the_tested_file_is_not_used(self):
        (self.site / "one.prx").write_bytes(b"something else")
        code, output = self.run_tool()
        self.assertEqual((code, self.installed()), (1, {}))
        self.assertIn("isn't the file that was tested", output)
        (self.site / "one.prx").unlink()
        self.assertIn("can't be reached", self.run_tool()[1])
        with mock.patch("urllib.request.urlopen", side_effect=http.client.IncompleteRead(b"")):
            self.assertIn("can't be reached", self.run_tool()[1])

    def test_says_what_is_still_to_be_set_in_ppsspp(self):
        awkward = self.phone / "Sid's games & more"
        (self.phone / "ROMs/psp").rename(awkward)
        self.stick = awkward / "PSP"
        (self.stick / "SYSTEM/ppsspp.ini").write_text("EnablePlugins = False\nLoadPlugins = True\n")
        (self.stick / "SYSTEM/controls.ini").write_text(MAPPED.replace("RightAn.Left = 10-4023\n", ""))
        output = self.run_tool()[1]
        self.assertIn("Turn on plugins in PPSSPP", output)
        self.assertIn("Map the right stick in PPSSPP", output)

    def test_says_so_when_ppsspp_was_never_opened(self):
        (self.stick / "SYSTEM/ppsspp.ini").unlink()
        code, output = self.run_tool()
        self.assertEqual((code, self.installed()), (1, {}))
        self.assertIn("Open it once", output)


if __name__ == "__main__":
    unittest.main()
