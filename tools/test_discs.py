"""Tests for shrinking discs. They use the real chdman and 7-Zip, on small made-up discs."""

import contextlib
import hashlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import discs
import nod
import roms
from systems import SYSTEMS


def iso(sectors=60):
    """A made-up disc whose header gives its real length. The last sector is empty, as on most discs."""
    data = bytearray(os.urandom(sectors * 2048))
    data[16 * 2048:16 * 2048 + 6] = b"\1CD001"
    data[16 * 2048 + 80:16 * 2048 + 84] = sectors.to_bytes(4, "little")
    data[-2048:] = bytes(2048)
    return bytes(data)


def cd(name, sound=True):
    """A made-up CD, as files for an archive: one data track and perhaps one with music."""
    files = {f"{name} (Track 1).bin": os.urandom(400 * 2352)}
    cue = f'FILE "{name} (Track 1).bin" BINARY\r\n  TRACK 01 MODE2/2352\r\n    INDEX 01 00:00:00\r\n'
    if sound:
        files[f"{name} (Track 2).bin"] = os.urandom(300 * 2352)
        cue += f'FILE "{name} (Track 2).bin" BINARY\r\n  TRACK 02 AUDIO\r\n    FLAGS DCP\r\n    INDEX 00 00:00:00\r\n    INDEX 01 00:02:00\r\n'
    return {f"{name}.cue": cue.encode(), **files}


def named(name):
    entry = mock.Mock(size=1)
    entry.name = name
    return entry


@unittest.skipUnless(shutil.which("chdman") and shutil.which("7z"), "needs chdman and 7-Zip")
class DiscsTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.root = self.scratch / "ROMs"
        self.psp, self.psx = self.root / "psp", self.root / "psx"
        self.psp.mkdir(parents=True)
        self.psx.mkdir()
        work = mock.patch.object(discs, "WORK", self.scratch / "work")
        work.start()
        self.addCleanup(work.stop)

    def pack(self, path, files):
        """Make a .zip or .7z with these files in a folder of their own, as downloads often have them."""
        if path.suffix == ".zip":
            with zipfile.ZipFile(path, "w") as archive:
                for name, data in files.items():
                    archive.writestr(f"{path.stem}/{name}", data)
            return path
        inside = self.scratch / "inside" / path.stem
        inside.mkdir(parents=True)
        for name, data in files.items():
            (inside / name).write_bytes(data)
        subprocess.run(["7z", "a", "-mx1", path, inside], check=True, stdout=subprocess.DEVNULL)
        shutil.rmtree(inside.parent)
        return path

    def run_tool(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = roms.main(args, root=self.root)
        return code, output.getvalue()

    def files(self, folder):
        return sorted(path.name for path in folder.iterdir())

    def originals(self):
        folder = self.scratch / "ROMs originals"
        return {str(path.relative_to(folder)): path.read_bytes() for path in folder.rglob("*") if path.is_file()} if folder.exists() else {}

    def back_to_iso(self, chd):
        target = self.scratch / "back.iso"
        target.unlink(missing_ok=True)
        subprocess.run(["chdman", "extractdvd", "-i", chd, "-o", target], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return target.read_bytes()

    def when(self, step, before=lambda source: None, after=lambda target: None):
        """Let something happen right before or after a step of chdman."""
        real_chdman = discs.Workspace.chdman

        def chdman(work, command, *arguments, **options):
            if command != step:
                return real_chdman(work, command, *arguments, **options)
            before(Path(arguments[arguments.index("-i") + 1]))
            worked = real_chdman(work, command, *arguments, **options)
            after(Path(arguments[arguments.index("-o") + 1]))
            return worked

        return mock.patch.object(discs.Workspace, "chdman", chdman)

    def assert_kept(self, path, reason, others=()):
        """The file survives untouched, the run fails, the reason is shown, and nothing is left behind."""
        before = path.read_bytes()
        code, output = self.run_tool("ready", path.parent.name)
        self.assertEqual(code, 1, output)
        self.assertIn(reason, output)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.files(path.parent), sorted([path.name, *others]))
        self.assertEqual(self.originals(), {})
        self.assertFalse((discs.WORK / "files").exists())

    # What should work

    def test_an_archived_iso_becomes_a_chd_and_the_archive_goes(self):
        first, second = iso(), iso()
        self.pack(self.psp / "Cats & Dogs (USA).7z", {"Cats & Dogs (USA).iso": first, "about.txt": b"hi"})
        self.pack(self.psp / "Pirate's Island.zip", {"Pirate's Island.iso": second})
        _, preview = self.run_tool("status")
        code, output = self.run_tool("ready", "psp")
        self.assertEqual(code, 0, output)
        self.assertIn("\n".join(output.splitlines()[:-1]), preview)
        self.assertEqual(self.files(self.psp), ["Cats & Dogs (USA).chd", "Pirate's Island.chd"])
        self.assertEqual(self.back_to_iso(self.psp / "Cats & Dogs (USA).chd"), first)
        self.assertEqual(self.back_to_iso(self.psp / "Pirate's Island.chd"), second)
        self.assertEqual(self.originals(), {})
        self.assertIn("0 files waiting", self.run_tool("ready", "psp")[1])

    def test_your_own_iso_is_set_aside_and_only_the_disc_is_kept(self):
        disc = iso()
        rips = {"exact.iso": disc, "extra.ISO": disc + os.urandom(4096), "short.iso": disc[:-2048]}
        for name, data in rips.items():
            (self.psp / name).write_bytes(data)
        code, output = self.run_tool("ready", "psp")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.files(self.psp), ["exact.chd", "extra.chd", "short.chd"])
        for chd in self.psp.iterdir():
            self.assertEqual(self.back_to_iso(chd), disc)
        self.assertEqual(self.originals(), {f"psp/{name}": data for name, data in rips.items()})

    def test_an_archive_with_extra_data_in_its_iso_is_set_aside_too(self):
        path = self.pack(self.psp / "x.zip", {"x.iso": iso() + os.urandom(4096)})
        before = path.read_bytes()
        self.assertEqual(self.run_tool("ready", "psp")[0], 0)
        self.assertEqual(self.originals(), {"psp/x.zip": before})

    def test_a_ps2_disc_with_two_layers_is_kept_whole(self):
        """Its header only counts the first layer. The second one starts with a header of its own."""
        disc, ps2 = iso() + iso()[16 * 2048:], self.root / "ps2"
        ps2.mkdir()
        (ps2 / "own.iso").write_bytes(disc)
        self.pack(ps2 / "archived.7z", {"archived.iso": disc})
        code, output = self.run_tool("ready", "ps2")
        self.assertEqual((code, self.files(ps2)), (0, ["archived.chd", "own.chd"]), output)
        for chd in ps2.iterdir():
            self.assertEqual(self.back_to_iso(chd), disc)
        self.assertEqual(self.originals(), {"ps2/own.iso": disc})
        odd = iso() + os.urandom(4096)  # Not a second layer, but it may still matter.
        (ps2 / "odd.iso").write_bytes(odd)
        self.assertEqual(self.run_tool("ready", "ps2")[0], 0)
        self.assertEqual(self.back_to_iso(ps2 / "odd.chd"), odd)

    def test_cds_with_and_without_music_become_chds(self):
        games = {"Music (USA)": cd("Music (USA)"), "Quiet (USA)": cd("Quiet (USA)", sound=False)}
        self.pack(self.psx / "Music (USA).7z", games["Music (USA)"])
        self.pack(self.psx / "Quiet (USA).zip", games["Quiet (USA)"])
        (self.psx / "old.pbp").write_bytes(b"left alone")
        code, output = self.run_tool("ready", "psx")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.files(self.psx), ["Music (USA).chd", "Quiet (USA).chd", "old.pbp"])
        for name, files in games.items():
            subprocess.run(["chdman", "extractcd", "-f", "-i", self.psx / f"{name}.chd", "-o", self.scratch / "b.cue", "-ob", self.scratch / "b.bin"],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.assertEqual((self.scratch / "b.bin").read_bytes(), b"".join(data for file, data in files.items() if file.endswith(".bin")))

    def test_two_discs_in_one_archive_become_two_chds(self):
        self.pack(self.psx / "Long.zip", {**cd("Long (Disc 1)"), **cd("Long (Disc 2)", sound=False)})
        code, output = self.run_tool("ready", "psx")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.files(self.psx), ["Long (Disc 1).chd", "Long (Disc 2).chd"])

    def test_an_interrupted_run_is_finished_after_proving_the_chd_again(self):
        disc, files = iso(), cd("b")
        (self.psp / "a.iso").write_bytes(disc)
        self.pack(self.psx / "b.zip", files)
        with mock.patch.object(roms, "remove", side_effect=KeyboardInterrupt):
            for system in ("psp", "psx"):
                self.assertEqual(self.run_tool("ready", system)[0], 130)
        self.assertEqual(self.files(self.psp) + self.files(self.psx), ["a.chd", "a.iso", "b.chd", "b.zip"])
        for system in ("psp", "psx"):
            code, output = self.run_tool("ready", system)
            self.assertEqual(code, 0, output)
            self.assertIn("already shrunk", output)
        self.assertEqual(self.files(self.psp) + self.files(self.psx), ["a.chd", "b.chd"])
        self.assertEqual(self.originals(), {"psp/a.iso": disc})

    # What must be kept

    def test_setting_an_original_aside_is_finished_after_being_cut_off(self):
        disc = iso()
        (self.psp / "a.iso").write_bytes(disc)
        aside = self.scratch / "ROMs originals/psp/a.iso"
        aside.parent.mkdir(parents=True)
        os.link(self.psp / "a.iso", aside)
        code, output = self.run_tool("ready", "psp")
        self.assertEqual((code, self.files(self.psp), self.originals()), (0, ["a.chd"], {"psp/a.iso": disc}), output)

    def test_a_different_chd_with_the_same_name_is_never_replaced(self):
        (self.psp / "a.iso").write_bytes(iso())
        self.run_tool("ready", "psp")
        shutil.rmtree(self.scratch / "ROMs originals")
        chd = (self.psp / "a.chd").read_bytes()
        (self.psp / "a.iso").write_bytes(iso())
        self.assertIn("compare  a.iso  (with the .chd that's already there)", self.run_tool("status")[1])
        self.assert_kept(self.psp / "a.iso", "clashes with a different a.chd", others=["a.chd"])
        self.assertEqual((self.psp / "a.chd").read_bytes(), chd)

        self.pack(self.psx / "b.zip", cd("b"))
        self.run_tool("ready", "psx")
        other = self.pack(self.psx / "b.zip", cd("b"))
        self.assertIn("compare  b.zip  (with the .chd that's already there)", self.run_tool("status")[1])
        self.assert_kept(other, "clashes with a different b.chd", others=["b.chd"])

    def test_the_same_data_with_other_tracks_is_another_disc(self):
        files = cd("a")
        self.pack(self.psx / "a.zip", files)
        self.run_tool("ready", "psx")
        files["a.cue"] = files["a.cue"].replace(b"INDEX 01 00:02:00", b"INDEX 01 00:01:00")
        self.assert_kept(self.pack(self.psx / "a.zip", files), "clashes with a different a.chd", others=["a.chd"])

    def test_a_disc_is_never_compared_with_itself(self):
        """The .chd that's there is unpacked to compare it. That must not land on top of the archive's own files."""
        def disc():
            return {"back.cue": b'FILE "back.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n', "back.bin": os.urandom(400 * 2352)}

        self.pack(self.psx / "back.zip", disc())
        self.run_tool("ready", "psx")
        self.assert_kept(self.pack(self.psx / "back.zip", disc()), "clashes with a different back.chd", others=["back.chd"])

    def test_an_iso_that_is_still_being_copied_is_kept(self):
        (self.psp / "a.iso").write_bytes(iso(200)[:150 * 2048])
        self.assert_kept(self.psp / "a.iso", "shorter than its own header says")
        (self.psp / "a.iso").write_bytes(os.urandom(90_000))
        self.assert_kept(self.psp / "a.iso", "not a disc image")
        ps2 = self.root / "ps2"
        ps2.mkdir()
        (ps2 / "b.iso").write_bytes(iso() + iso(100)[16 * 2048:-50 * 2048])
        self.assert_kept(ps2 / "b.iso", "its second layer is shorter than its own header says")

    def test_cds_that_cannot_be_checked_are_kept(self):
        good = cd("x")
        cue = good["x.cue"].decode()
        problems = {
            "needs x (Track 2).bin": {name: data for name, data in good.items() if "Track 2" not in name},
            "part-way through a sector": {**good, "x (Track 2).bin": good["x (Track 2).bin"][:-100]},
            "can't check: PREGAP 00:02:00": {**good, "x.cue": cue.replace("INDEX 00 00:00:00", "PREGAP 00:02:00").encode()},
            "can't check: INDEX 02 00:03:00": {**good, "x.cue": f"{cue}    INDEX 02 00:03:00\r\n".encode()},  # A .chd can't keep it.
            "can't check: TRACK 01 MODE1/2048": {**good, "x.cue": cue.replace("MODE2/2352", "MODE1/2048").encode()},
            "no .cue inside uses y.bin": {**good, "y.bin": os.urandom(2352)},  # Another disc, perhaps.
            "lists no tracks": {**good, "x.cue": b"REM nothing here"},
            "no .chd or .pbp or .cue inside": {"x.bin": good["x (Track 1).bin"]},
        }
        for reason, files in problems.items():
            with self.subTest(reason):
                path = self.pack(self.psx / "x.zip", files)
                self.assert_kept(path, reason)
                path.unlink()
        self.assert_kept(self.pack(self.psp / "nameless.zip", {".iso": iso()}), "no .chd or .iso inside")

    def test_a_damaged_working_copy_or_chd_is_noticed(self):
        def damage(path, at=60_000):
            path = path if path.suffix != ".cue" else next(path.parent.glob("*1).bin"))
            data = bytearray(path.read_bytes())
            data[at if path.suffix != ".chd" else len(data) // 2] ^= 1  # A .chd keeps its right header.
            path.write_bytes(data)

        (self.psp / "own.iso").write_bytes(iso())
        exact = self.pack(self.psp / "exact.zip", {"exact.iso": iso()})
        extra = self.pack(self.psp / "extra.zip", {"extra.iso": iso() + os.urandom(4096)})
        music = self.pack(self.psx / "music.zip", cd("music"))
        psp = ["exact.zip", "extra.zip", "own.iso"]
        with self.when("createdvd", before=damage), self.when("createcd", before=damage):
            self.assert_kept(exact, "the unpacked copy was damaged", others=psp[1:])
            self.assert_kept(extra, "the unpacked copy was damaged", others=[psp[0], psp[2]])
            self.assert_kept(self.psp / "own.iso", "two different results", others=psp[:2])
            self.assert_kept(music, "the unpacked copy was damaged")
        with self.when("createdvd", after=damage):
            self.assert_kept(exact, "the new .chd did not match", others=psp[1:])

        # chdman says so when the checksum is wrong, but its exit code still means success.
        programs = self.scratch / "programs"
        programs.mkdir()
        (programs / "chdman").write_text(f'#!/bin/sh\n[ "$1" = verify ] && echo "Error: Raw SHA1 in header = 0" && exit 0\nexec {shutil.which("chdman")} "$@"\n')
        (programs / "chdman").chmod(0o755)
        with mock.patch.dict(os.environ, PATH=f"{programs}:{os.environ['PATH']}"):
            self.assert_kept(exact, "the new .chd did not match", others=psp[1:])

    def test_a_damaged_copy_is_noticed_even_if_an_earlier_chd_has_the_same_damage(self):
        real_take_out = discs.take_out

        def bad_disk(*arguments):
            path = real_take_out(*arguments)
            data = bytearray(path.read_bytes())
            data[60_000] ^= 1
            path.write_bytes(data)
            return path

        path = self.pack(self.psp / "a.zip", {"a.iso": iso()})
        original = path.read_bytes()
        with mock.patch.object(discs, "take_out", bad_disk):
            with mock.patch.object(discs, "matches", return_value=True):
                self.run_tool("ready", "psp")
            path.write_bytes(original)
            self.assert_kept(path, "the unpacked copy was damaged", others=["a.chd"])

    def test_a_chd_that_goes_bad_after_its_proof_is_noticed(self):
        real_holds_disc = discs.holds_disc

        def then_goes_bad(work, chd, disc):
            held = real_holds_disc(work, chd, disc)
            data = bytearray(chd.read_bytes())
            data[len(data) // 2] ^= 1
            chd.write_bytes(data)
            return held

        with mock.patch.object(discs, "holds_disc", then_goes_bad):
            self.assert_kept(self.pack(self.psp / "a.zip", {"a.iso": iso()}), "the new .chd did not match")
            self.assert_kept(self.pack(self.psx / "b.zip", cd("b")), "the new .chd did not match")

    def test_a_chd_of_another_disc_is_never_trusted(self):
        """As if chdman had made a mistake: what it was given and what it made differ."""
        saved = {}

        def swap(source):
            target = source if source.suffix == ".iso" else next(source.parent.glob("*1).bin"))
            saved[target] = target.read_bytes()
            target.write_bytes(saved[target][:50_000] + b"changed" + saved[target][50_007:])

        def swap_back(_):
            for target, data in saved.items():
                target.write_bytes(data)
            saved.clear()

        (self.psp / "a.iso").write_bytes(iso())
        self.pack(self.psx / "b.zip", cd("b"))
        with self.when("createdvd", swap, swap_back), self.when("createcd", swap, swap_back):
            self.assert_kept(self.psp / "a.iso", "the new .chd did not match")
            self.assert_kept(self.psx / "b.zip", "the new .chd did not match")

    def test_an_original_that_changes_during_the_run_is_kept(self):
        newer = iso()
        (self.psp / "a.iso").write_bytes(iso())
        with self.when("createdvd", after=lambda _: (self.psp / "a.iso").write_bytes(newer)):
            code, output = self.run_tool("ready", "psp")
        self.assertEqual(code, 1)
        self.assertIn("two different results", output)
        self.assertEqual(self.files(self.psp), ["a.iso"])  # And no .chd of the old one.
        self.assertEqual((self.psp / "a.iso").read_bytes(), newer)

        path = self.pack(self.psx / "b.zip", cd("b"))
        with self.when("createcd", after=lambda _: path.write_bytes(b"a newer download")):
            code, output = self.run_tool("ready", "psx")
        self.assertEqual(code, 1)
        self.assertIn("replaced while this was running", output)
        self.assertEqual(path.read_bytes(), b"a newer download")

    def test_an_original_is_not_set_aside_over_another_one(self):
        other = self.scratch / "ROMs originals" / "psp" / "a.iso"
        other.parent.mkdir(parents=True)
        other.write_bytes(b"an earlier original")
        (self.psp / "a.iso").write_bytes(iso())
        code, output = self.run_tool("ready", "psp")
        self.assertEqual(code, 1)
        self.assertIn("there already is a a.iso", output)
        self.assertEqual(self.files(self.psp), ["a.chd", "a.iso"])
        self.assertEqual(other.read_bytes(), b"an earlier original")

    def test_one_problem_does_not_stop_the_rest_and_missing_programs_change_nothing(self):
        (self.psp / "a.7z").write_bytes(b"nonsense")
        self.pack(self.psp / "b.7z", {"b.iso": iso()})
        with mock.patch.object(shutil, "which", return_value=None):
            code, output = self.run_tool("ready", "psp")
            self.assertEqual(code, 1)
            self.assertIn("sudo apt install 7zip mame-tools", output)
            self.assertIn("later    b.7z", self.run_tool("status")[1])
        self.assertEqual(self.files(self.psp), ["a.7z", "b.7z"])
        code, output = self.run_tool("ready", "psp")
        self.assertEqual(code, 1, output)
        self.assertEqual(self.files(self.psp), ["a.7z", "b.chd"])

    def test_other_cds_are_shrunk_too(self):
        for name in ("saturn", "segacd", "dreamcast"):
            with self.subTest(name):
                (self.root / name).mkdir()
                files = cd("Game")
                if name == "dreamcast":  # A GD-ROM's .cue says where its second area starts.
                    files = {f"Game (Track {n}).bin": os.urandom(400 * 2352) for n in (1, 2, 3)}
                    files = {"Game.cue": (
                        'REM SINGLE-DENSITY AREA\r\nFILE "Game (Track 1).bin" BINARY\r\n  TRACK 01 MODE1/2352\r\n    INDEX 01 00:00:00\r\n'
                        'FILE "Game (Track 2).bin" BINARY\r\n  TRACK 02 AUDIO\r\n    INDEX 00 00:00:00\r\n    INDEX 01 00:02:00\r\n'
                        'REM HIGH-DENSITY AREA\r\nFILE "Game (Track 3).bin" BINARY\r\n  TRACK 03 MODE1/2352\r\n    INDEX 01 00:00:00\r\n').encode(), **files}
                self.pack(self.root / name / "Game.zip", files)
                code, output = self.run_tool("ready", name)
                self.assertEqual((code, self.files(self.root / name)), (0, ["Game.chd"]), output)
                if name == "dreamcast":
                    info = subprocess.run(["chdman", "info", "-i", self.root / name / "Game.chd"], capture_output=True, text=True).stdout
                    self.assertIn("CHGD", info)

    def test_a_ps2_folder_takes_both_dvds_and_cds(self):
        ps2 = self.root / "ps2"
        ps2.mkdir()
        self.pack(ps2 / "Dvd.zip", {"Dvd.iso": iso()})
        self.pack(ps2 / "Cd.7z", cd("Cd", sound=False))
        code, output = self.run_tool("ready", "ps2")
        self.assertEqual((code, self.files(ps2)), (0, ["Cd.chd", "Dvd.chd"]), output)
        for name, kind in (("Cd", "CHT2"), ("Dvd", "DVD")):
            self.assertIn(f"Tag='{kind}", subprocess.run(["chdman", "info", "-i", ps2 / f"{name}.chd"], capture_output=True, text=True).stdout)

    @unittest.skipUnless(discs.program("dolphin-tool"), "needs dolphin-tool")
    def test_gamecube_discs_become_rvz(self):
        gc = self.root / "gc"
        gc.mkdir()
        size = 3_000_000
        data = b"GTSE01" + bytes(22) + bytes.fromhex("c2339f3d") + b"Game" + os.urandom(size - 36)
        with mock.patch.object(discs, "GC_SIZES", (size,)):
            self.pack(gc / "Good.7z", {"Good.iso": data})
            self.pack(gc / "Short.zip", {"Short.iso": data[:-2048]})
            self.pack(gc / "Other.zip", {"Other.iso": iso()})
            code, output = self.run_tool("ready", "gc")
            self.assertEqual((code, self.files(gc)), (1, ["Good.rvz", "Other.zip", "Short.zip"]), output)
            self.pack(gc / "Good.zip", {"Good.iso": data[:-1] + bytes([data[-1] ^ 1])})
            code, output = self.run_tool("ready", "gc")
            self.assertIn("clashes with a different Good.rvz", output)
            self.assertTrue((gc / "Good.zip").exists())

    def ciso(self, listed=True, rebuilds=True):
        """Run `make gc` on a .ciso, with pretend programs. Returns the exit code, output and files."""
        gc = self.root / "gc"
        gc.mkdir(exist_ok=True)
        disc = b"GTSE01" + bytes(22) + bytes.fromhex("c2339f3d") + b"Game" * 1000
        self.pack(gc / "Game.zip", {"Game.ciso": b"CISO packed", "Vimm's Lair.txt": b"Hello"})

        def run(work, *command, says):
            if command[1] == "convert" and command[0] == "nodtool":
                self.assertEqual(command[2].read_bytes(), b"CISO packed")
                command[3].write_bytes(disc if rebuilds else b"")
                return rebuilds
            if command[1] == "convert":
                command[command.index("-o") + 1].write_bytes(command[command.index("-i") + 1].read_bytes())
                return True
            return says == hashlib.sha1(command[command.index("-i") + 1].read_bytes()).hexdigest()

        names = f"sha1 {(hashlib.sha1(disc).hexdigest() if listed else '0' * 40).upper()} )"
        with (mock.patch.object(discs, "GC_SIZES", (len(disc),)), mock.patch.object(discs.Workspace, "run", run),
              mock.patch.object(discs, "program", lambda name: name), mock.patch.object(nod, "nodtool", lambda cache: "nodtool"),
              mock.patch.object(nod, "fetch", lambda path: names)):
            code, output = self.run_tool("ready", "gc")
        return code, output, self.files(gc)

    def test_a_ciso_becomes_a_full_disc_first(self):
        code, output, files = self.ciso()
        self.assertEqual((code, files), (0, ["Game.rvz"]), output)
        code, output, files = self.ciso()  # The same game again.
        self.assertEqual((code, files), (0, ["Game.rvz"]), output)

    def test_a_ciso_stays_unless_its_disc_is_official(self):
        code, output, files = self.ciso(listed=False)
        self.assertEqual((code, files), (1, ["Game.zip"]), output)
        self.assertIn("isn't on the official list", output)
        code, output, files = self.ciso(rebuilds=False)
        self.assertEqual((code, files), (1, ["Game.zip"]), output)
        self.assertIn("could not rebuild", output)

    def test_a_full_disc_is_used_before_a_ciso(self):
        entries = [named("Game.ciso"), named("Game.iso")]
        games, others, shrink = discs.sort_contents(mock.Mock(entries=entries), SYSTEMS["gc"])
        self.assertEqual(([game.name for game in games], others, shrink), (["Game.iso"], ["Game.ciso"], True))

    def test_a_ciso_waits_when_the_list_cannot_be_downloaded(self):
        for problem in (OSError("no internet"), nod.http.client.IncompleteRead(b""), nod.Problem("not a list")):
            with (mock.patch.object(nod, "nodtool", lambda cache: "nodtool"), mock.patch.object(nod, "fetch", side_effect=problem),
                  mock.patch.object(discs, "take_out") as take_out, self.assertRaisesRegex(discs.Keep, "when you're online")):
                discs.shrink_archive(mock.Mock(), None, [named("Game.ciso")], self.root, SYSTEMS["gc"])
            take_out.assert_not_called()

    def test_only_the_known_nodtool_is_used(self):
        cache = self.scratch / "cache"
        with (mock.patch.object(nod.shutil, "which", return_value=None), mock.patch.object(nod.platform, "machine", return_value="x86_64"),
              mock.patch.object(nod.platform, "system", return_value="Linux"), mock.patch.object(nod, "get", return_value=b"other"),
              contextlib.redirect_stdout(io.StringIO())):
            with self.assertRaisesRegex(discs.Keep, "isn't the file it should be"):
                nod.nodtool(cache)
            self.assertFalse(cache.exists())
            with mock.patch.dict(nod.SHA256, x86_64=hashlib.sha256(b"other").hexdigest()):
                self.assertEqual(Path(nod.nodtool(cache)).read_bytes(), b"other")
            with mock.patch.object(nod.platform, "system", return_value="Darwin"):
                with self.assertRaisesRegex(discs.Keep, "put it on your PATH"):
                    nod.nodtool(self.scratch / "empty")
                with mock.patch.object(nod.shutil, "which", return_value="/bin/nodtool"):
                    self.assertEqual(nod.nodtool(self.scratch / "empty"), "/bin/nodtool")


if __name__ == "__main__":
    unittest.main()
