"""Tests for roms.py. Each one builds its own throwaway ROMs folder."""

import contextlib
import io
import os
import resource
import shutil
import signal
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import discs
import roms

ROM = os.urandom(50_000)
OTHER_ROM = os.urandom(50_000)


class Case(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.gba = self.root / "ROMs" / "gba"
        self.gba.mkdir(parents=True)
        work = mock.patch.object(discs, "WORK", self.root / "work")
        work.start()
        self.addCleanup(work.stop)

    def add_zip(self, name, files, damage_at=None):
        """Damaging a zip leaves it listing normally, with one file's data corrupt."""
        path = self.gba / name
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for inner_name, data in files:
                archive.writestr(inner_name, data)
        if damage_at:
            data = bytearray(path.read_bytes())
            data[damage_at] ^= 0xFF
            path.write_bytes(data)
        return path

    def run_tool(self, *args):
        """Run a command and return its exit code and everything it printed."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                code = roms.main(args, root=self.root / "ROMs")
            except SystemExit as stop:
                code = stop.code
        return code, output.getvalue()

    def files(self):
        return sorted(path.name for path in self.gba.iterdir())

    def assert_kept(self, zip_path, reason, also_there=()):
        """The zip survives untouched, the run fails, and the reason is shown."""
        before = zip_path.read_bytes()
        code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 1, output)
        self.assertIn(zip_path.name, output)
        self.assertIn(reason, output)
        self.assertEqual(zip_path.read_bytes(), before)
        self.assertEqual(self.files(), sorted([zip_path.name, *also_there]))


class ZipTest(Case):
    # Zips that should be extracted and deleted

    def test_awkward_names_are_extracted_and_zips_deleted(self):
        names = ["Cats & Dogs (USA)", "Pirate's Island [!]", "100% $HOME; `x`"]
        for name in names:
            self.add_zip(f"{name}.zip", [(f"{name}.gba", ROM), ("about.txt", "hi")])
        code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.files(), sorted(f"{name}.gba" for name in names))
        for path in self.gba.iterdir():
            self.assertEqual(path.read_bytes(), ROM)

    def test_rom_paths_inside_a_zip_cannot_escape_the_folder(self):
        self.add_zip("game.ZIP", [("../../up.GBA", ROM), ("sub\\dir\\win.gba", OTHER_ROM)])
        code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.files(), ["up.GBA", "win.gba"])
        self.assertEqual([path.name for path in self.gba.parent.iterdir()], ["gba"])

    def test_zip_is_deleted_when_its_rom_is_already_there(self):
        self.add_zip("game.zip", [("game.gba", ROM)])
        (self.gba / "game.gba").write_bytes(ROM)
        code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.files(), ["game.gba"])
        self.assertEqual((self.gba / "game.gba").read_bytes(), ROM)

    def test_rerun_finishes_after_a_kill(self):
        self.add_zip("game.zip", [("game.gba", ROM)])
        child = os.fork()
        if child == 0:  # A copy of this process, killed once the ROM is written but not yet checked.
            try:
                os.fsync = lambda descriptor: os.kill(os.getpid(), signal.SIGKILL)
                self.run_tool("ready", "gba")
            finally:
                os._exit(1)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), -signal.SIGKILL)
        self.assertEqual(len(self.files()), 2)  # The zip and a temp file...
        self.assertFalse([name for name in self.files() if name.endswith(".gba")])  # ...but no ROM.
        code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.files(), ["game.gba"])
        self.assertEqual((self.gba / "game.gba").read_bytes(), ROM)

    def test_a_zip_of_several_is_finished_when_one_rom_is_already_there(self):
        self.add_zip("pair.zip", [("a.gba", ROM), ("b.gba", OTHER_ROM)])
        (self.gba / "a.gba").write_bytes(ROM)
        code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.files(), ["a.gba", "b.gba"])
        self.assertEqual((self.gba / "b.gba").read_bytes(), OTHER_ROM)

    # Zips that must be kept

    def test_a_different_rom_with_the_same_name_is_not_overwritten(self):
        path = self.add_zip("game.zip", [("game.gba", ROM)])
        (self.gba / "game.gba").write_bytes(OTHER_ROM)
        self.assert_kept(path, "different", also_there=["game.gba"])
        self.assertEqual((self.gba / "game.gba").read_bytes(), OTHER_ROM)

    def test_a_repeat_zip_is_checked_against_the_disk(self):
        # Having extracted a ROM earlier in the run doesn't prove it is still intact.
        self.add_zip("game (1).zip", [("game.gba", ROM)])
        repeat = self.add_zip("game.zip", [("game.gba", ROM)])
        real_unlink = Path.unlink

        def rom_changes_after_the_first_zip(target, *args, **kwargs):
            real_unlink(target, *args, **kwargs)
            if target.name == "game (1).zip":
                (self.gba / "game.gba").write_bytes(OTHER_ROM)

        with mock.patch.object(Path, "unlink", rom_changes_after_the_first_zip):
            self.assert_kept(repeat, "clashes", also_there=["game.gba"])

    def test_a_rom_that_appears_mid_run_is_not_overwritten(self):
        path = self.add_zip("game.zip", [("game.gba", ROM)])
        real_fsync = os.fsync

        def another_program_saves_the_same_name(descriptor):
            real_fsync(descriptor)
            (self.gba / "game.gba").write_bytes(OTHER_ROM)

        with mock.patch("os.fsync", another_program_saves_the_same_name):
            self.assert_kept(path, "game.gba", also_there=["game.gba"])
        self.assertEqual((self.gba / "game.gba").read_bytes(), OTHER_ROM)

    def test_a_clash_with_one_rom_keeps_a_zip_of_several(self):
        path = self.add_zip("pair.zip", [("a.gba", ROM), ("b.gba", ROM)])
        (self.gba / "b.gba").write_bytes(OTHER_ROM)
        self.assert_kept(path, "b.gba", also_there=["b.gba"])

    def test_one_corrupt_rom_keeps_a_zip_of_several(self):
        path = self.add_zip("pair.zip", [("a.gba", ROM), ("b.gba", ROM)], damage_at=75_000)
        self.assert_kept(path, "unfinished or corrupt")

    def test_a_damaged_index_cannot_hide_a_rom(self):
        entry_size = 46 + len("a.gba")  # The same for all three files.
        name = entry_size + 46  # Where b.gba's name starts in the index.
        damage = {
            "the first entry swallows b.gba": (32, entry_size.to_bytes(2, "little")),
            "b.gba is renamed": (name, b"b.txt"),
            "b.gba is renamed to match another file": (name, b"b.gbs"),
            "b.gba loses its name": (name, b"\0"),
        }
        for problem, (offset, data) in damage.items():
            with self.subTest(problem):
                path = self.add_zip("pair.zip", [("a.gba", ROM), ("b.gba", ROM), ("b.gbs", b"hi")])
                with zipfile.ZipFile(path) as archive:
                    start = archive.start_dir + offset
                content = bytearray(path.read_bytes())
                content[start:start + len(data)] = data
                path.write_bytes(content)
                self.assert_kept(path, "unfinished or corrupt")

    def test_a_zip_that_does_not_fill_its_file_is_kept(self):
        first, second = (self.add_zip(f"{name}.zip", [(f"{name}.gba", ROM)]) for name in "ab")
        pack = self.gba / "pack.zip"
        with zipfile.ZipFile(pack, "w") as archive:  # Not compressed, so a.zip sits inside it whole.
            archive.write(first, "a.zip")
            archive.write(second, "b.zip")
        end_of_a = pack.read_bytes().index(first.read_bytes()) + first.stat().st_size
        contents = {
            "a zip of zips, cut off right after a.zip": pack.read_bytes()[:end_of_a],
            "a zip of zips, cut off a little later": pack.read_bytes()[:end_of_a + 10],
            "two zips joined together": first.read_bytes() + second.read_bytes(),
            "a zip with something after it": first.read_bytes() + b"\n",
            "a zip that hides its file count": first.read_bytes()[:-14] + b"\xff" * 4 + first.read_bytes()[-10:],
        }
        first.unlink()
        second.unlink()
        for problem, content in contents.items():
            with self.subTest(problem):
                pack.write_bytes(content)
                self.assert_kept(pack, "unfinished or corrupt")

    def test_empty_rom_is_kept(self):
        self.assert_kept(self.add_zip("pair.zip", [("a.gba", ROM), ("b.gba", b"")]), "empty")

    def test_unfinished_zip_is_kept(self):
        path = self.add_zip("game.zip", [("game.gba", ROM)])
        path.write_bytes(path.read_bytes()[:30_000])
        self.assert_kept(path, "unfinished or corrupt")

    def test_corrupt_zip_is_kept(self):
        path = self.add_zip("game.zip", [("game.gba", ROM)], damage_at=25_000)
        self.assert_kept(path, "unfinished or corrupt")

    def test_corrupt_zip_is_kept_even_if_its_rom_is_already_there(self):
        path = self.add_zip("game.zip", [("game.gba", ROM)], damage_at=25_000)
        (self.gba / "game.gba").write_bytes(ROM)
        self.assert_kept(path, "unfinished or corrupt", also_there=["game.gba"])

    def test_password_protected_zip_is_kept(self):
        path = self.add_zip("game.zip", [("game.gba", ROM)])
        locked = bytearray(path.read_bytes())
        locked[6] |= 1  # the "encrypted" flag, in the file's own header
        locked[locked.rindex(b"PK\x01\x02") + 8] |= 1  # and in the zip's index
        path.write_bytes(locked)
        self.assert_kept(path, "(password-protected)")

    def test_zip_without_a_rom_is_kept(self):
        self.assert_kept(self.add_zip("notes.zip", [("readme.txt", "hi")]), "no .gba")

    def test_roms_sharing_a_name_are_kept(self):
        # Windows treats these as the same file, so one would replace the other.
        path = self.add_zip("two.zip", [("v1/game.gba", ROM), ("v2/Game.GBA", OTHER_ROM)])
        self.assert_kept(path, "same name")

    def test_failed_write_leaves_no_partial_rom(self):
        path = self.add_zip("pair.zip", [("a.gba", ROM[:10_000]), ("b.gba", ROM)])
        limits = resource.getrlimit(resource.RLIMIT_FSIZE)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_FSIZE, limits)
        # A real write failure partway through the second ROM, much like a full disk.
        resource.setrlimit(resource.RLIMIT_FSIZE, (20_000, limits[1]))
        self.assert_kept(path, "File too large", also_there=["a.gba"])

    def test_bad_write_is_caught_before_the_zip_is_deleted(self):
        path = self.add_zip("game.zip", [("game.gba", ROM)])
        real_fsync = os.fsync

        def disk_corrupts_a_byte(descriptor):
            os.pwrite(descriptor, bytes([ROM[100] ^ 0xFF]), 100)
            real_fsync(descriptor)

        with mock.patch("os.fsync", disk_corrupts_a_byte):
            self.assert_kept(path, "did not match")

    def test_a_zip_replaced_mid_run_is_kept(self):
        replacement = self.add_zip("new.zip", [("2nd.gba", OTHER_ROM)]).read_bytes()
        (self.gba / "new.zip").unlink()

        def save_over(path):
            path.write_bytes(replacement)

        def move_over(path):
            (self.root / "new.zip").write_bytes(replacement)
            (self.root / "new.zip").replace(path)

        real_fsync = os.fsync
        for replace in (save_over, move_over):
            with self.subTest(replace.__name__):
                path = self.add_zip("game.zip", [("1st.gba", ROM)])
                os.utime(path, (1, 1))
                self.assertEqual(path.stat().st_size, len(replacement))  # The size gives nothing away.

                def another_program_replaces_it(descriptor):
                    real_fsync(descriptor)
                    replace(path)

                with mock.patch("os.fsync", another_program_replaces_it):
                    code, output = self.run_tool("ready", "gba")
                self.assertEqual(code, 1, output)
                self.assertIn("replaced", output)
                self.assertEqual(path.read_bytes(), replacement)
                self.assertEqual((self.gba / "1st.gba").read_bytes(), ROM)
                (self.gba / "1st.gba").unlink()

    def test_zip_in_use_is_reported_then_deleted_next_time(self):
        path = self.add_zip("game.zip", [("game.gba", ROM)])
        real_unlink = Path.unlink

        def windows_has_it_open(target, *args, **kwargs):
            if target.suffix == ".zip":
                raise PermissionError(13, "Permission denied")
            return real_unlink(target, *args, **kwargs)

        with mock.patch.object(Path, "unlink", windows_has_it_open):
            self.assert_kept(path, "could not be deleted", also_there=["game.gba"])
        self.assertEqual((self.gba / "game.gba").read_bytes(), ROM)
        self.assertEqual(self.run_tool("ready", "gba")[0], 0)
        self.assertEqual(self.files(), ["game.gba"])

    # The run as a whole

    def test_a_problem_zip_does_not_stop_the_rest(self):
        (self.gba / "a-broken.zip").write_bytes(b"not a zip")
        unusual = self.add_zip("b-unusual.zip", [("b-unusual.gba", ROM)])
        content = bytearray(unusual.read_bytes())
        content[8] = content[content.rindex(b"PK\x01\x02") + 10] = 9  # A compression type Python can't read.
        unusual.write_bytes(content)
        self.add_zip("c-good.zip", [("c-good.gba", ROM)])
        code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 1, output)
        self.assertIn("compression method is not supported", output)
        self.assertEqual(self.files(), ["a-broken.zip", "b-unusual.zip", "c-good.gba"])

    def test_a_temp_file_in_use_does_not_stop_the_rest(self):
        self.add_zip("a.zip", [("a.gba", ROM)])
        self.add_zip("b.zip", [("b.gba", ROM)])
        real_unlink = Path.unlink
        held = set()

        def windows_has_the_first_temp_file_open(target, *args, **kwargs):
            if target.suffix == ".part" and (not held or target in held):
                held.add(target)
                raise PermissionError(13, "Permission denied")
            real_unlink(target, *args, **kwargs)

        # Without the check of the drive, the first temp file is the one of a game.
        with mock.patch.object(Path, "unlink", windows_has_the_first_temp_file_open), mock.patch.object(roms, "check_drive"):
            code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 1, output)
        self.assertNotIn("b.zip", self.files())
        self.assertEqual(self.run_tool("ready", "gba")[0], 0)
        self.assertEqual(self.files(), ["a.gba", "b.gba"])

    def test_a_zip_that_also_holds_a_save_is_set_aside_instead(self):
        path = self.add_zip("saved.zip", [("saved.gba", ROM), ("saved.sav", "a save"), ("about.txt", "hi")])
        self.add_zip("plain.zip", [("plain.gba", ROM)])
        before = path.read_bytes()
        _, preview = self.run_tool("status")
        code, run = self.run_tool("ready", "gba")
        self.assertEqual((code, self.files()), (0, ["plain.gba", "saved.gba"]), run)
        self.assertEqual((self.root / "ROMs originals/gba/saved.zip").read_bytes(), before)
        for output in (preview, run):
            self.assertIn("extract  saved.zip  (moved to the originals, because of saved.sav)", output)
            self.assertIn("1 archive dealt with and moved to ROMs originals", output)
            self.assertNotIn("about.txt", output)
        self.assertIn("Nothing is waiting", self.run_tool("status")[1])

    def test_status_predicts_the_run_and_changes_nothing(self):
        self.add_zip("new.zip", [("new.gba", ROM), ("about.txt", "hi"), ("guide.txt", "hi")])
        self.add_zip("done.zip", [("done.gba", ROM), ("about.txt", "hi")])
        (self.gba / "done.gba").write_bytes(ROM)
        self.add_zip("damaged.zip", [("damaged.gba", ROM)], damage_at=25_000)
        # The same game downloaded twice, then again with a first try that went wrong.
        self.add_zip("twice (1).zip", [("twice.gba", ROM)])
        self.add_zip("twice.zip", [("twice.gba", ROM)])
        self.add_zip("retry 1.zip", [("retry.gba", ROM)], damage_at=25_000)
        self.add_zip("retry 2.zip", [("retry.gba", ROM)])
        # Two different games whose ROMs have the same name.
        self.add_zip("clash 1.zip", [("clash.gba", ROM)])
        self.add_zip("clash 2.zip", [("clash.gba", OTHER_ROM)])
        (self.gba / ".roms-123.part").write_bytes(b"left over")

        def snapshot():
            return {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in self.gba.iterdir()}

        before = snapshot()
        code, preview = self.run_tool("status")
        self.assertEqual(code, 0, preview)
        self.assertEqual(snapshot(), before)
        # A file that is in most zips is only mentioned once, so an unusual one stands out.
        self.assertIn("  guide.txt  (in new.zip)\n  about.txt  (in 2 archives)\n", preview)
        self.assertIn("6 archives permanently deleted once its games are ready. 3 kept.", preview)
        _, run = self.run_tool("ready", "gba")
        self.assertEqual(preview.count("\n  "), 9 + 2)
        self.assertEqual(preview.splitlines()[:-3], run.splitlines()[:-1])

    def test_only_listed_folders_can_be_extracted(self):
        arcade = self.root / "ROMs" / "bios" / "neogeo.zip"
        arcade.parent.mkdir()
        with zipfile.ZipFile(arcade, "w") as archive:
            archive.writestr("game.gba", ROM)
        for name in ("bios", "../bios", "gba/../bios"):
            code, output = self.run_tool("ready", name)
            self.assertEqual(code, 2, output)
        self.assertTrue(arcade.exists())

    def test_a_second_run_waits_for_the_first(self):
        path = self.add_zip("game.zip", [("game.gba", ROM)])
        with discs.Workspace():
            code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 1)
        self.assertIn("still finishing", output)
        self.assertTrue(path.exists())
        self.assertEqual(self.run_tool("ready", "gba")[0], 0)


@unittest.skipUnless(shutil.which("7z"), "needs 7-Zip")
class SevenZipTest(Case):

    def add_7z(self, name, files, *options):
        inside = self.root / "inside"
        shutil.rmtree(inside, ignore_errors=True)
        for inner_name, data in files:
            (inside / inner_name).parent.mkdir(parents=True, exist_ok=True)
            (inside / inner_name).write_bytes(data)
        subprocess.run(["7z", "a", "-mx1", *options, self.gba / name, "."], cwd=inside, check=True, stdout=subprocess.DEVNULL)
        return self.gba / name

    def test_7z_games_are_extracted_and_checked(self):
        names = ["Cats & Dogs (USA)", "Pirate's Island [!]", "100% $HOME; `x`", "-dash", "@at", "Pok\u00e9 \u2605"]
        for name in names:
            self.add_7z(f"{name}.7z", [(f"some folder/{name}.gba", ROM), ("about.txt", b"hi")])
        code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.files(), sorted(f"{name}.gba" for name in names))
        self.assertTrue(all(path.read_bytes() == ROM for path in self.gba.iterdir()))
        self.assertIn("about.txt  (in 6 archives)", output)

    def test_7z_already_extracted_or_clashing(self):
        self.add_7z("same.7z", [("same.gba", ROM)])
        (self.gba / "same.gba").write_bytes(ROM)
        self.add_7z("other.7z", [("other.gba", ROM)])
        (self.gba / "other.gba").write_bytes(OTHER_ROM)
        code, output = self.run_tool("ready", "gba")
        self.assertEqual(code, 1, output)
        self.assertEqual(self.files(), ["other.7z", "other.gba", "same.gba"])
        self.assertEqual((self.gba / "other.gba").read_bytes(), OTHER_ROM)

    def test_untrustworthy_7z_files_are_kept(self):
        good = self.add_7z("a.7z", [("a.gba", ROM)]).read_bytes()
        second = self.add_7z("b.7z", [("b.gba", OTHER_ROM)]).read_bytes()
        flipped = bytearray(good)
        flipped[len(good) // 2] ^= 0xFF
        for path in self.gba.iterdir():
            path.unlink()
        for problem, content in {"unfinished": good[:-1000], "damaged": bytes(flipped), "with something after it": good + b"junk",
                                 "two joined together": good + second, "not a 7z": b"nonsense", "empty": b""}.items():
            with self.subTest(problem):
                path = self.gba / "x.7z"
                path.write_bytes(content)
                self.assert_kept(path, "unfinished or corrupt")

    def test_a_7z_in_use_is_not_called_damaged(self):
        path = self.add_7z("busy.7z", [("busy.gba", ROM)])
        with mock.patch("archives.open", side_effect=PermissionError(13, "Permission denied"), create=True):
            self.assert_kept(path, "Is another program using it?")

    def test_locked_7z_files_are_kept_without_asking_for_a_password(self):
        for option in ("-mhe=off", "-mhe=on"):
            with self.subTest(option):
                path = self.add_7z("x.7z", [("a.gba", ROM)], "-psecret", option)
                self.assert_kept(path, "password-protected")
                path.unlink()

    def test_7z_without_a_game_or_with_two_of_one_name(self):
        self.assert_kept(self.add_7z("notes.7z", [("readme.txt", b"hi")]), "no .gba")
        (self.gba / "notes.7z").unlink()
        self.assert_kept(self.add_7z("two.7z", [("v1/game.gba", ROM), ("v2/Game.GBA", OTHER_ROM)]), "same name")


if __name__ == "__main__":
    unittest.main()
