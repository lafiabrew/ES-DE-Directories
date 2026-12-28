"""Tests for sync.py, with a pretend adb that runs every command against a scratch folder."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sync

ADB = r"""#!/bin/sh
here() { printf '%s' "$1" | sed "s#/sdcard#$PHONE#g"; }
case "$1" in
  devices) [ -e "$PHONE/unplugged" ] || printf 'List of devices attached\n%s\n' "$ATTACHED" ;;
  shell) sh -c "$(here "$2")" ;;
  push)
    case "$DAMAGE" in
      unplug) touch "$PHONE/unplugged"; exit 1 ;;
      once) [ -e "$PHONE/hiccup" ] || { touch "$PHONE/hiccup"; exit 1; } ;;
    esac
    case "$DAMAGE:$3" in
      all:*) head -c 2 "$2" > "$(here "$3")" ;;
      batch:*.tar) LC_ALL=C sed 's/biosbios/biosBIOS/' "$2" > "$(here "$3")" ;;
      *) cp "$2" "$(here "$3")" ;;
    esac
    [ -z "$APPEARS" ] || [ -e "$PHONE/appeared" ] || { mkdir -p "$(dirname "$APPEARS")"; printf theirs > "$APPEARS"; touch "$PHONE/appeared"; } ;;
esac
"""


class SyncTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root, self.phone, programs = (Path(scratch.name, name) for name in ("ROMs", "phone", "programs"))
        for folder in (self.root / "gba", self.root / "bios", self.phone / "ROMs", programs):
            folder.mkdir(parents=True)
        (programs / "adb").write_text(ADB)
        (programs / "adb").chmod(0o755)
        self.game = self.root / "gba/Sid's $HOME & Garden! (USA).gba"
        self.game.write_bytes(b"game" * 1000)
        (self.root / "bios/gba_bios.bin").write_bytes(b"bios")
        environment = {"PATH": f"{programs}:{os.environ['PATH']}", "PHONE": str(self.phone), "ATTACHED": "THOR\tdevice", "DAMAGE": "", "APPEARS": ""}
        patch = mock.patch.dict(os.environ, environment)
        patch.start()
        self.addCleanup(patch.stop)

    def add_more_bios_files(self):
        for number in range(3):
            path = self.root / f"bios/It's a $folder/{number} & more.bin"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"bios" * number)
        return {f"bios/It's a $folder/{number} & more.bin": b"bios" * number for number in range(3)} | {"bios/gba_bios.bin": b"bios"}

    def run_tool(self, command, **environment):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.dict(os.environ, environment):
            code = sync.main([command], root=self.root)
        return code, output.getvalue()

    def on_phone(self):
        return {str(path.relative_to(self.phone / "ROMs")): path.read_bytes() for path in (self.phone / "ROMs").rglob("*") if path.is_file()}

    def test_compare_lists_what_is_missing_and_changes_nothing(self):
        code, output = self.run_tool("compare")
        self.assertEqual((code, self.on_phone()), (0, {}))
        self.assertIn(f"copy     {self.game.name}", output)
        self.assertIn("would copy 2 files", output)

    def test_sync_copies_games_and_bios_files_once(self):
        (self.phone / "ROMs/gba").mkdir()
        (self.phone / "ROMs/gba/.sync-0123.part").write_bytes(b"left by a run that was cut off")
        bios = self.add_more_bios_files()
        code, output = self.run_tool("sync")
        self.assertEqual((code, self.on_phone()), (0, {f"gba/{self.game.name}": b"game" * 1000, **bios}), output)
        self.assertIn("copied   4 BIOS files  (4 of 5)", output)
        self.assertIn("has everything", self.run_tool("sync")[1])

    def test_another_version_on_the_handheld_is_left_alone(self):
        (self.phone / "ROMs/gba").mkdir()
        theirs = self.phone / "ROMs/gba" / self.game.name.upper()  # Android ignores upper and lower case.
        theirs.write_bytes(b"theirs")
        code, output = self.run_tool("sync")
        self.assertEqual((code, theirs.read_bytes(), len(self.on_phone())), (0, b"theirs", 2), output)
        self.assertIn("differs", output)

    def test_a_file_that_appears_during_the_copy_is_not_replaced(self):
        self.add_more_bios_files()
        for name in ("bios/gba_bios.bin", f"gba/{self.game.name}"):
            code, output = self.run_tool("sync", APPEARS=str(self.phone / "ROMs" / name))
            self.assertEqual((code, self.on_phone()[name], len(self.on_phone())), (0, b"theirs", 5), output)
            for path in self.phone.rglob("*"):
                if path.is_file():
                    path.unlink()

    def test_a_damaged_copy_never_gets_the_name_of_the_game(self):
        code, output = self.run_tool("sync", DAMAGE="all")
        self.assertEqual((code, self.on_phone()), (1, {}), output)
        self.assertIn("the copy did not match", output)

    def test_a_damaged_batch_is_copied_again_one_by_one(self):
        bios = self.add_more_bios_files()
        code, output = self.run_tool("sync", DAMAGE="batch")
        self.assertEqual((code, self.on_phone()), (0, {f"gba/{self.game.name}": b"game" * 1000, **bios}), output)
        self.assertIn("again    4 BIOS files, one by one", output)

    def test_a_game_that_was_renamed_here_is_not_copied_again(self):
        (self.phone / "ROMs/gba").mkdir()
        (self.phone / "ROMs/gba/old name.gba").write_bytes(self.game.read_bytes())
        (self.phone / "ROMs/gba/another game.gba").write_bytes(b"GAME" * 1000)  # The same size.
        code, output = self.run_tool("sync")
        self.assertEqual((code, set(self.on_phone())), (0, {"gba/old name.gba", "gba/another game.gba", "bios/gba_bios.bin"}), output)
        self.assertIn("the handheld has it as old name.gba", output)

    def test_stops_when_the_handheld_is_unplugged(self):
        with mock.patch("time.sleep"):
            code, output = self.run_tool("sync", DAMAGE="unplug")
        self.assertEqual((code, self.on_phone()), (1, {}), output)
        self.assertIn("Plug it in", output)

    def test_tries_again_when_the_connection_drops_out(self):
        bios = self.add_more_bios_files()
        code, output = self.run_tool("sync", DAMAGE="once")
        self.assertEqual((code, self.on_phone()), (0, {f"gba/{self.game.name}": b"game" * 1000, **bios}), output)
        self.assertIn("again", output)

    def test_stops_before_copying_when_it_does_not_fit(self):
        with mock.patch.object(sync.Handheld, "free", lambda self: 1_000_000_000):
            code, output = self.run_tool("sync")
        self.assertEqual((code, self.on_phone()), (1, {}))
        self.assertIn("more than fits", output)

    def test_says_what_to_do_when_the_handheld_is_not_ready(self):
        for attached, advice in (("", "Plug it in"), ("THOR\tunauthorized", "tap Allow"), ("A\tdevice\nB\tdevice", "Leave only the handheld")):
            code, output = self.run_tool("compare", ATTACHED=attached)
            self.assertEqual(code, 1)
            self.assertIn(advice, output)
        (self.phone / "ROMs").rmdir()
        self.assertIn("has no /sdcard/ROMs folder", self.run_tool("compare")[1])


if __name__ == "__main__":
    unittest.main()
