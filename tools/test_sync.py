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
here() { printf '%s' "$1" | sed -e "s#/sdcard#$PHONE#g" -e "s#/storage/#$PHONE/storage/#g"; }
case "$1" in
  devices) [ -e "$PHONE/unplugged" ] || printf 'List of devices attached\n%s\n' "$ATTACHED" ;;
  shell) sh -c "$(here "$2")" ;;
  pull)
    case "$DAMAGE" in
      all) head -c 2 "$(here "$2")" > "$3" ;;
      *) cp "$(here "$2")" "$3" ;;
    esac
    [ -z "$APPEARS" ] || printf mine > "$APPEARS" ;;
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
        for patch in (mock.patch.dict(os.environ, environment), mock.patch.object(sync.discs, "WORK", Path(scratch.name, "work"))):
            patch.start()
            self.addCleanup(patch.stop)

    def add_more_bios_files(self):
        for number in range(3):
            path = self.root / f"bios/It's a $folder/{number} & more.bin"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"bios" * number)
        return {f"bios/It's a $folder/{number} & more.bin": b"bios" * number for number in range(3)} | {"bios/gba_bios.bin": b"bios"}

    def run_tool(self, *arguments, **environment):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.dict(os.environ, environment):
            code = sync.main([*arguments], root=self.root)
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

    def add_to_phone(self, name, data):
        path = self.phone / "ROMs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def here(self):
        return {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

    def test_pull_only_brings_games_that_are_missing_here(self):
        self.add_to_phone("gc/It's $HOME & more (USA).rvz", b"cube")
        self.add_to_phone("gba/Old name.gba", b"game" * 1000)  # The same as self.game.
        for name in ("gc/systeminfo.txt", "gc/.sync-1.part", "gc/.hidden.rvz", "psp/PSP/SAVEDATA/a.iso", "bios/x.bin"):
            self.add_to_phone(name, b"not a game")
        before, phone = self.here(), self.on_phone()
        self.assertIn("`make pull` would copy 1 game here", self.run_tool("compare")[1])
        self.assertEqual(self.here(), before)
        code, output = self.run_tool("pull")
        self.assertEqual((code, self.here()), (0, before | {"gc/It's $HOME & more (USA).rvz": b"cube", ".pull.lock": b""}), output)
        self.assertEqual(self.on_phone(), phone)
        self.assertIn(f"it's here as {self.game.name}", output)
        (self.phone / "ROMs/gba/Old name.gba").unlink()
        self.assertIn("is here too", self.run_tool("pull")[1])

    def test_pull_leaves_another_version_here_alone(self):
        self.add_to_phone(f"gba/{self.game.name.upper()}", b"theirs")
        before = self.here()
        self.assertEqual((self.run_tool("pull")[0], self.here()), (0, before))

    def test_a_damaged_pull_leaves_nothing_behind(self):
        self.add_to_phone("gc/a.rvz", b"cube")
        (self.root / "gc").mkdir()
        (self.root / ".pull.lock").touch()
        before = self.here()
        (self.root / "gc/.pull-1.part").write_bytes(b"cut off")
        code, output = self.run_tool("pull", DAMAGE="all")
        self.assertEqual((code, self.here()), (1, before), output)
        self.assertIn("PROBLEM  a.rvz: the copy did not match", output)

    def test_pull_does_not_replace_a_file_that_appears(self):
        self.add_to_phone("gc/a.rvz", b"cube")
        (self.root / "gc").mkdir()
        code, output = self.run_tool("pull", APPEARS=str(self.root / "gc/a.rvz"))
        self.assertEqual((code, (self.root / "gc/a.rvz").read_bytes(), len(list((self.root / "gc").iterdir()))), (1, b"mine", 1), output)

    def test_a_game_that_was_renamed_here_is_not_copied_again(self):
        (self.phone / "ROMs/gba").mkdir()
        (self.phone / "ROMs/gba/old name.gba").write_bytes(self.game.read_bytes())
        (self.phone / "ROMs/gba/another game.gba").write_bytes(b"GAME" * 1000)  # The same size.
        code, output = self.run_tool("sync")
        self.assertEqual((code, set(self.on_phone())), (0, {"gba/old name.gba", "gba/another game.gba", "bios/gba_bios.bin"}), output)
        self.assertIn("the handheld has it as old name.gba", output)

    def test_the_microsd_card_is_used_once_chosen(self):
        self.assertIn("shows no microSD card", self.run_tool("sync", "--card", "1")[1])
        card = self.phone / "storage/1A2B-3C4D"
        card.mkdir(parents=True)
        self.assertIn("has no /storage/1A2B-3C4D/ROMs folder", self.run_tool("sync", "--card", "1")[1])
        (card / "ROMs").mkdir()
        self.assertIn("There's no card called typo", self.run_tool("sync", "--card", "typo")[1])
        self.assertFalse((self.root / sync.PLACE).exists())
        self.assertEqual(self.on_phone(), {})
        code, output = self.run_tool("sync", "--card", "1")
        self.assertEqual(code, 0, output)
        self.assertEqual((card / "ROMs/gba" / self.game.name).read_bytes(), self.game.read_bytes())
        self.assertEqual((card / "ROMs/bios/gba_bios.bin").read_bytes(), b"bios")
        self.assertEqual(self.on_phone(), {})
        self.assertIn("Using the microSD card", self.run_tool("compare")[1])
        self.assertEqual(self.run_tool("sync", "--card", "0")[0], 0)
        self.assertIn(f"gba/{self.game.name}", self.on_phone())

    def test_switching_removes_unfinished_copies_and_only_sync_switches(self):
        (self.phone / "storage/1A2B-3C4D/ROMs").mkdir(parents=True)
        self.add_to_phone("gba/.sync-0123.part", b"half")
        for command in ("compare", "pull"):
            self.assertIn("make sync CARD=1", self.run_tool(command, "--card", "1")[1])
        self.assertFalse((self.root / sync.PLACE).exists())
        self.assertEqual(self.run_tool("sync", "--card", "1")[0], 0)
        self.assertEqual(self.on_phone(), {})

    def test_two_cards_need_a_choice(self):
        for name in ("AAAA-1111", "BBBB-2222"):
            (self.phone / "storage" / name / "ROMs").mkdir(parents=True)
        self.assertIn("more than one card", self.run_tool("sync", "--card", "1")[1])
        self.assertEqual(self.run_tool("sync", "--card", "BBBB-2222")[0], 0)
        self.assertTrue((self.phone / "storage/BBBB-2222/ROMs/gba" / self.game.name).exists())
        self.assertEqual([*(self.phone / "storage/AAAA-1111/ROMs").iterdir()], [])

    def test_a_card_that_is_out_never_falls_back(self):
        (self.root / sync.PLACE).write_text("/storage/1A2B-3C4D/ROMs\n")
        code, output = self.run_tool("sync")
        self.assertEqual((code, self.on_phone()), (1, {}))
        self.assertIn("Is the microSD card in it?", output)
        for place in ("/sdcard/x; rm -rf /", "/storage/../ROMs", ""):
            (self.root / sync.PLACE).write_text(place)
            self.assertIn("doesn't name a microSD card", self.run_tool("sync")[1])

    def test_folders_that_are_skipped_are_named(self):
        (self.root / "pcengine").mkdir()
        for name in ("systeminfo.txt", "a.pce"):
            (self.root / "pcengine" / name).write_text("x")
        for command in ("compare", "sync"):
            self.assertIn("handle it yet: pcengine", self.run_tool(command)[1])

    def test_pull_does_not_start_on_a_drive_without_hard_links(self):
        self.add_to_phone("gba/New.gba", b"new")
        with mock.patch.object(os, "link", side_effect=PermissionError(1, "no")), mock.patch.object(sync, "fetch") as fetch:
            code, output = self.run_tool("pull")
        self.assertEqual((code, fetch.called), (1, False))
        self.assertIn("exFAT", output)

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
