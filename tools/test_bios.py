"""Tests for bios.py. Each one builds its own throwaway ROMs folder, and only pretends to go online."""

import contextlib
import hashlib
import http.client
import io
import os
import shutil
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import bios

GOOD, OTHER = os.urandom(5000), os.urandom(5000)
CORES = "https://raw.githubusercontent.com/libretro/libretro-core-info/master/"
KNOWN = "https://raw.githubusercontent.com/libretro/libretro-database/master/dat/System.dat"
OFFLINE = urllib.error.URLError("offline")


def md5(data):
    return hashlib.md5(data).hexdigest()


def sha1(data):
    return hashlib.sha1(data).hexdigest()


def retroarch(core_file):
    """How ES-DE on Android starts a game in RetroArch."""
    return ("%EMULATOR_RETROARCH% %EXTRA_CONFIGFILE%=%EXTERNALDATA%/Android/data/%ANDROIDPACKAGE%/files/retroarch.cfg "
            f"%EXTRA_LIBRETRO%=%INTERNALDATA%/%ANDROIDPACKAGE%/cores/{core_file} %EXTRA_ROM%=%ROM%")


class CutOff(io.BytesIO):
    """A download that stops halfway."""

    def read(self, *_):
        raise http.client.IncompleteRead(b"half", 5000)


class BiosTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root, self.cache = Path(scratch.name) / "ROMs", Path(scratch.name) / "cache"
        (self.root / "bios").mkdir(parents=True)
        self.online, self.visited, self.known = {}, [], ""
        for name, value in {"bios.ROOT": self.root, "bios.CACHE": self.cache, "urllib.request.urlopen": self.visit}.items():
            patch = mock.patch(name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.list_known("something else.bin", OTHER)

    def visit(self, url, timeout):
        """Stand in for the internet, with the pages in self.online."""
        self.visited.append(url)
        page = self.online[url] if url in self.online else self.server_error(404)
        if isinstance(page, Exception):
            raise page
        return page() if callable(page) else io.BytesIO(page.encode())

    def server_error(self, code):
        error = urllib.error.HTTPError(KNOWN, code, "Sorry", {}, None)
        self.addCleanup(error.close)
        return error

    def add_system(self, system, command, others="", games=("game.zip",)):
        """A games folder, with the note that ES-DE leaves in it."""
        self.add(f"{system}/systeminfo.txt", (
            f"System name:\n{system}\n\nFull system name:\nA console\n\nSupported file extensions:\n.zip .ZIP\n\n"
            f"Launch command:\n{command}\n\nAlternative launch commands:\n{others}\n\nTheme folder:\n{system}\n").encode())
        for game in games:
            self.add(f"{system}/{game}", b"a game")

    def add_core(self, core, required=(), optional=(), notes="", about="{name} (Some BIOS)", count=None):
        """Put a core's list online, written like the real ones."""
        files = [(path, "false") for path in required] + [(path, "true") for path in optional]
        lines = ["# Software Information", f'display_name = "{core}"', "", "# Firmware / BIOS"]
        lines += [f"firmware_count = {len(files) if count is None else count}"] if files or count else []
        for number, (path, opt) in enumerate(files):
            lines.append(f'firmware{number}_desc = "{about.format(name=path.rsplit("/", 1)[-1])}"')
            lines.append(f'firmware{number}_path = "{path}"')
            lines.append(f'firmware{number}_opt = "{opt}"')
        self.online[f"{CORES}{core}_libretro.info"] = "\n".join([*lines, f'notes = "{notes}"', "", 'description = "A core."', ""])

    def list_known(self, path, data):
        """Add a file to the pretend System.dat."""
        name = f'"{path}"' if " " in path or "/" in path else path
        self.known += f"\trom ( name {name} size {len(data)} crc 01234567 md5 {md5(data)} sha1 {sha1(data)} )\n"
        self.online[KNOWN] = f'clrmamepro (\n\tname "System"\n)\n\ngame (\n\tname "System"\n\n\tcomment "A console"\n{self.known})\n'

    def add(self, path, data):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_bytes(data)

    def snapshot(self):
        """Every name, every byte and every time in the ROMs folder."""
        return {path: (path.stat().st_mtime_ns, path.is_file() and path.read_bytes()) for path in self.root.rglob("*")}

    def check(self):
        """Run the tool, which must never change anything. Returns its exit code, and what it says under each heading."""
        before, output = self.snapshot(), io.StringIO()
        with contextlib.redirect_stdout(output):
            code = bios.main([])
        self.assertEqual(self.snapshot(), before)
        self.lines, report = output.getvalue().splitlines(), {}
        for line in self.lines:
            if line.startswith("  "):
                report.setdefault(heading, []).append(line.strip())
            else:
                heading = line
        return code, report

    def forget(self):
        """Throw away the saved lists, so that they're downloaded again."""
        shutil.rmtree(self.cache, ignore_errors=True)

    def age(self, days):
        for saved in self.cache.iterdir():
            os.utime(saved, (time.time() - days * 24 * 3600,) * 2)

    # How each file is doing

    def test_a_required_file_is_right_different_unknown_or_missing(self):
        self.add_system("psx", retroarch("beetle_libretro_android.so"))
        for name in ("right.bin", "changed.bin", "absent.bin"):
            self.list_known(name, GOOD)
        self.add("bios/right.bin", GOOD)
        self.add("bios/changed.bin", OTHER)
        self.add("bios/new.bin", OTHER)
        for name, code, heading, line in (
                ("right.bin", 0, bios.RIGHT, "psx: right.bin"),
                ("changed.bin", 1, bios.FIX, "psx: changed.bin (Some BIOS) is there, but it's a different version"),
                ("new.bin", 0, bios.UNSURE, "psx: new.bin (Some BIOS) is there, but there's no known checksum to compare it with"),
                ("absent.bin", 1, bios.FIX, "psx: absent.bin (Some BIOS) is missing")):
            with self.subTest(name):
                self.forget()
                self.add_core("beetle", required=[name])
                self.assertEqual(self.check(), (code, {heading: [line]}))

    def test_optional_files_never_count_as_a_problem(self):
        self.add_system("gba", retroarch("mgba_libretro_android.so"))
        self.add_core("mgba", required=["must.bin"], optional=["changed.bin", "a.bin", "b.bin", "c.bin", "d.bin", "e.bin"])
        self.list_known("must.bin", GOOD)
        self.list_known("changed.bin", GOOD)
        self.add("bios/must.bin", GOOD)
        self.add("bios/changed.bin", OTHER)
        self.assertEqual(self.check(), (0, {
            bios.LOOK: ["gba: changed.bin (Some BIOS) is there, but it's a different version"],
            bios.RIGHT: ["gba: must.bin"],
            bios.ABSENT: ["gba: a.bin, b.bin, c.bin and 2 more"]}))

    def test_a_file_is_required_unless_its_core_says_otherwise(self):
        self.add_system("ports", retroarch("ecwolf_libretro_android.so"))
        self.add_core("ecwolf", required=["ecwolf.pk3"], optional=["extra.pk3"])
        page = f"{CORES}ecwolf_libretro.info"
        # Some real lists say nothing about a file, and some have an extra space.
        self.online[page] = self.online[page].replace('firmware0_opt = "false"\n', "").replace("firmware1_opt =", "firmware1_opt  =")
        self.assertEqual(self.check(), (1, {
            bios.FIX: ["ports: ecwolf.pk3 (Some BIOS) is missing"], bios.ABSENT: ["ports: extra.pk3"]}))

    def test_a_file_is_named_by_its_full_path(self):
        self.add_system("fmtowns", retroarch("towns_libretro_android.so"))
        for about, label in {  # Cores describe their files in all of these ways.
                "{name} (Marty BIOS)": "towns/marty/sys.rom (Marty BIOS)",
                "marty/{name} (Marty BIOS)": "towns/marty/sys.rom (Marty BIOS)",
                "Marty set with towns/marty/{name}": "Marty set with towns/marty/sys.rom",
                "Marty BIOS": "towns/marty/sys.rom (Marty BIOS)",
                "": "towns/marty/sys.rom"}.items():
            with self.subTest(about):
                self.forget()
                self.add_core("towns", required=["towns/marty/sys.rom"], about=about)
                self.assertEqual(self.check(), (1, {bios.FIX: [f"fmtowns: {label} is missing"]}))

    def test_a_whole_folder_is_never_called_right(self):
        self.add_system("ps2", retroarch("pcee2_libretro_android.so"))
        self.add_core("pcee2", required=["pcsx2/bios"], about="'pcsx2/bios' folder (any PS2 BIOS)")
        self.list_known("pcsx2/bios/ps2-0100j.bin", GOOD)
        self.assertEqual(self.check(), (1, {bios.FIX: ["ps2: 'pcsx2/bios' folder (any PS2 BIOS) is missing"]}))
        (self.root / "bios/pcsx2/bios").mkdir(parents=True)
        self.assertEqual(self.check(), (1, {bios.FIX: ["ps2: 'pcsx2/bios' folder (any PS2 BIOS) is empty"]}))
        self.add("bios/pcsx2/bios/my own copy.bin", GOOD)
        self.add("bios/pcsx2/bios/more/unknown.bin", OTHER)
        self.assertEqual(self.check(), (0, {
            bios.UNSURE: ["ps2: 'pcsx2/bios' folder (any PS2 BIOS) is there. Known files in it: 1 of 2"]}))

    def test_wrong_capitals_are_reported(self):
        self.add_system("psp", retroarch("ppsspp_libretro_android.so"))
        self.add_core("ppsspp", required=["PPSSPP/atlas.zim"], optional=["extra.bin"])
        self.list_known("ppsspp/Atlas.zim", GOOD)  # How the list spells it makes no difference.
        self.list_known("extra.bin", GOOD)
        self.add("bios/ppsspp/ATLAS.zim", GOOD)
        self.add("bios/Extra.bin", GOOD)
        extra = "psp: Extra.bin has the wrong capitals for Android. Rename it to extra.bin"
        self.assertEqual(self.check(), (1, {
            bios.FIX: ["psp: ppsspp/ATLAS.zim has the wrong capitals for Android. Rename it to PPSSPP/atlas.zim"], bios.LOOK: [extra]}))
        self.add("bios/PPSSPP/ATLAS.ZIM", OTHER)
        self.add("bios/PPSSPP/atlas.zim", GOOD)  # The exact name wins from any others.
        self.assertEqual(self.check(), (0, {bios.LOOK: [extra], bios.RIGHT: ["psp: PPSSPP/atlas.zim"]}))

    def test_a_file_that_cannot_be_read_is_reported(self):
        self.add_system("psx", retroarch("beetle_libretro_android.so"))
        self.add_core("beetle", required=["busy.bin"])
        self.list_known("busy.bin", GOOD)
        self.add("bios/busy.bin", GOOD)
        with mock.patch("bios.digests", side_effect=PermissionError(13, "Permission denied")):
            self.assertEqual(self.check(), (0, {bios.UNSURE: ["psx: busy.bin (Some BIOS) can't be read: Permission denied"]}))

    def test_nothing_is_changed_or_even_tried(self):
        self.add_system("psx", retroarch("beetle_libretro_android.so"))
        self.add_core("beetle", required=["right.bin", "changed.bin", "absent.bin", "capitals.bin"])
        for name in ("right.bin", "changed.bin", "capitals.bin"):
            self.list_known(name, GOOD)
        self.add("bios/right.bin", GOOD)
        self.add("bios/changed.bin", OTHER)
        self.add("bios/CAPITALS.bin", GOOD)
        everything = [self.root, *self.root.rglob("*")]
        for path in everything:
            path.chmod(0o555 if path.is_dir() else 0o444)  # An attempt would be an error.
            self.addCleanup(path.chmod, 0o755)
        self.assertEqual(self.check()[0], 1)

    # Known versions

    def test_checksums_in_a_cores_notes_count_too(self):
        self.add_system("mix", retroarch("mix_libretro_android.so"))
        paths = ["PPSSPP/atlas.zim", "other/atlas.zim", "neo/cd.rom", "card.pce", "kick.CD32", "kick.CD32.ext"]
        # A core can have several lines of notes.
        self.add_core("mix", required=paths, notes='"\nnotes = "'.join(["|".join((
            f"(!) atlas.zim (md5): {md5(GOOD)}",  # Without its folder, it's about the first file with this name.
            f"(!) neo/cd.rom (sha1): {sha1(GOOD).upper()}",
            f"(!) card.pce (md5): {md5(OTHER)} (v2.0), {md5(GOOD)} (v2.1)")),
            f"(!) kick.CD32 (md5): {md5(OTHER)}|(!) kick.CD32.ext (md5): {md5(GOOD)}", "(!) Homepage: somewhere"]))
        self.list_known("card.pce", b"yet another version")
        for path in paths:
            self.add(f"bios/{path}", GOOD)
        self.assertEqual(self.check(), (1, {
            bios.FIX: ["mix: kick.CD32 (Some BIOS) is there, but it's a different version"],
            bios.UNSURE: ["mix: other/atlas.zim (Some BIOS) is there, but there's no known checksum to compare it with"],
            bios.RIGHT: ["mix: PPSSPP/atlas.zim, neo/cd.rom, card.pce, kick.CD32.ext"]}))

    def test_files_with_the_same_name_are_told_apart_by_folder(self):
        self.add_system("gc", retroarch("dolphin_libretro_android.so"))
        self.add_core("dolphin", optional=["GC/USA/IPL.bin", "GC/EUR/IPL.bin", "7800 BIOS (U).rom"])
        self.list_known("GC/USA/IPL.bin", GOOD)
        self.list_known("GC/EUR/IPL.bin", OTHER)
        self.list_known("7800 BIOS (U).rom", GOOD)
        for path in ("GC/USA/IPL.bin", "GC/EUR/IPL.bin", "7800 BIOS (U).rom"):
            self.add(f"bios/{path}", GOOD)
        self.assertEqual(self.check(), (0, {
            bios.LOOK: ["gc: GC/EUR/IPL.bin (Some BIOS) is there, but it's a different version"],
            bios.RIGHT: ["gc: GC/USA/IPL.bin, 7800 BIOS (U).rom"]}))

    # What plays each system

    def test_only_the_default_player_counts(self):
        # ES-DE lists the other players after the default one.
        self.add_system("wiiu", "%EMULATOR_CEMU% %DATA%=%ROMSAF%", others=retroarch("cemu_libretro_android.so"))
        self.add_core("cemu", required=["absent.bin"])
        # The real n3ds folder names its core like this, without "_android".
        self.add_system("n3ds", retroarch("azahar_libretro.so"), others=retroarch("citra_libretro_android.so"))
        self.add_core("azahar", required=["right.bin"])
        self.add_core("citra", required=["absent.bin"])
        self.list_known("right.bin", GOOD)
        self.add("bios/right.bin", GOOD)
        self.assertEqual(self.check(), (0, {
            bios.UNSURE: ["wiiu: played by Cemu, but there's no list of the files it needs, so there's no telling whether bios/ has them"],
            bios.RIGHT: ["n3ds: right.bin"]}))

    def test_it_says_so_when_it_cannot_tell_what_is_needed(self):
        self.add_system("androidgames", "%ANDROIDAPP%=%FILEINJECT%")
        self.add("homemade/game.zip", b"a game")  # A folder that ES-DE didn't make.
        self.add_system("newer", retroarch("newer_libretro_android.so"))  # A core that isn't on the list.
        self.add_system("vague", retroarch("vague_libretro_android.so"))
        self.add_core("vague", count=2)  # Like the real hyperscanemu, it needs files but doesn't name them.
        self.assertEqual(self.check(), (0, {bios.UNSURE: [
            "androidgames: no systeminfo.txt says which emulator plays it, so there's no telling what it needs",
            "homemade: no systeminfo.txt says which emulator plays it, so there's no telling what it needs",
            "newer: played by the RetroArch core newer, but its list of files doesn't exist, so there's no telling what it needs",
            "vague: played by the RetroArch core vague, but its list of files is incomplete, so there's no telling what it needs"]}))

    def test_the_files_a_core_names_count_not_their_number(self):
        self.add_system("n3ds", retroarch("azahar_libretro.so"))
        self.add_core("azahar")
        self.add_system("saturn", retroarch("saturn_libretro_android.so"))
        self.add_core("saturn", required=["a.bin", "b.bin"], count=1)  # The real one also names more than it counts.
        self.assertEqual(self.check(), (1, {
            bios.FIX: ["saturn: a.bin (Some BIOS) is missing", "saturn: b.bin (Some BIOS) is missing"],
            bios.NOTHING: ["n3ds: the RetroArch core azahar doesn't list any BIOS files"]}))

    # Which folders are checked, and in what order

    def test_every_folder_with_games_is_checked_and_no_others(self):
        self.add_core("any", required=["absent.bin"])
        for system, files in {"one": ["game.zip"], "two": ["A game/disc 1.cue"], "empty": [],
                              "hidden": [".nomedia", ".trash/game.zip", "desktop.ini"], ".git": ["config"],
                              "bios": ["a.bin"], "docs": ["notes.md"], "tools": ["bios.py"]}.items():
            self.add_system(system, retroarch("any_libretro_android.so"), games=files)
        self.add("systems.txt", b"not a folder")
        self.assertEqual(self.check(), (1, {
            bios.FIX: ["one: absent.bin (Some BIOS) is missing", "two: absent.bin (Some BIOS) is missing"]}))

    def test_what_needs_attention_comes_first(self):
        self.list_known("right.bin", GOOD)
        self.add("bios/right.bin", GOOD)
        for system, needs, extra in (("a", "right.bin", "more.bin"), ("b", "absent.bin", "right.bin"), ("c", "right.bin", "new.bin")):
            self.add_system(system, retroarch(f"{system}_libretro_android.so"))
            self.add_core(system, required=[needs], optional=[extra])
        self.add("bios/new.bin", OTHER)
        self.assertEqual(self.check()[0], 1)
        self.assertEqual(self.lines[:2], [bios.FIX, "  b: absent.bin (Some BIOS) is missing"])
        self.add("bios/absent.bin", GOOD)
        self.assertEqual(self.check()[0], 0)
        self.assertEqual(self.lines[0], "Nothing wrong found.")

    def test_a_library_without_games_has_nothing_to_check(self):
        self.add_system("psx", retroarch("beetle_libretro_android.so"), games=())
        self.assertEqual(self.check(), (0, {}))
        self.assertIn("no games", self.lines[0])

    # The lists

    def test_lists_are_downloaded_once_a_month_and_work_offline(self):
        self.add_system("psx", retroarch("beetle_libretro_android.so"))
        self.add_core("beetle", required=["right.bin"])
        self.list_known("right.bin", GOOD)
        self.add("bios/right.bin", GOOD)
        right = (0, {bios.RIGHT: ["psx: right.bin"]})
        self.assertEqual(self.check(), right)
        self.assertCountEqual(self.visited, [KNOWN, f"{CORES}beetle_libretro.info"])
        self.online = dict.fromkeys(self.online, OFFLINE)
        for days, visits in ((29, 0), (31, 2)):  # An old list is refreshed if possible, and used anyway if not.
            self.age(days)
            self.visited.clear()
            self.assertEqual(self.check(), right)
            self.assertEqual(len(self.visited), visits)
        self.add_core("beetle", required=["absent.bin"])
        self.assertEqual(self.check(), (1, {bios.FIX: ["psx: absent.bin (Some BIOS) is missing"]}))

    def test_a_bad_download_is_never_used_or_kept(self):
        self.add_system("psx", retroarch("beetle_libretro_android.so"))
        self.add_core("beetle", required=["right.bin", "noted.bin"], notes=f"(!) noted.bin (md5): {md5(GOOD)}")
        self.list_known("right.bin", GOOD)
        self.add("bios/right.bin", GOOD)
        self.add("bios/noted.bin", GOOD)
        whole = dict(self.online)
        all_right = (0, {bios.RIGHT: ["psx: right.bin, noted.bin"]})
        no_core_list = (0, {bios.UNSURE: ["psx: played by the RetroArch core beetle, but its list of files "
                                          "couldn't be downloaded. Try again when you're online"]})
        no_known_list = (0, {bios.UNSURE: ["The list of known versions couldn't be downloaded. Try again when you're online",
                                           "psx: right.bin (Some BIOS) is there, but there's no known checksum to compare it with"],
                             bios.RIGHT: ["psx: noted.bin"]})
        for url, result in ((f"{CORES}beetle_libretro.info", no_core_list), (KNOWN, no_known_list)):
            saved = self.cache / url.rsplit("/", 1)[-1]
            for problem, page in {
                    "offline": OFFLINE, "slow": TimeoutError("timed out"), "cut off": CutOff,
                    "cut off, but nobody noticed": whole[url][:-20], "cut off early": whole[url][:20], "empty": "",
                    "the server's own error": self.server_error(503),
                    "a Wi-Fi login page": "<!DOCTYPE html>\n<title>Log in</title>\n"}.items():
                with self.subTest(f"{saved.name}: {problem}"):
                    self.forget()
                    self.online = whole | {url: page}
                    self.assertEqual(self.check(), result)
                    self.assertFalse(saved.exists())
                    self.online = whole
                    self.assertEqual(self.check(), all_right)
                    self.age(31)
                    self.online = whole | {url: page}
                    self.assertEqual(self.check(), all_right)  # With an older copy, nothing is lost.
                    self.assertEqual(saved.read_text(), whole[url])

    def test_a_damaged_copy_is_downloaded_again(self):
        self.add_system("psx", retroarch("beetle_libretro_android.so"))
        self.add_core("beetle", required=["right.bin"])
        self.list_known("right.bin", GOOD)
        self.add("bios/right.bin", GOOD)
        right = self.check()
        for saved in self.cache.iterdir():
            saved.write_text(saved.read_text()[:100])
        self.assertEqual(self.check(), right)
        self.assertEqual(len(self.visited), 4)

    def test_it_works_without_a_place_to_keep_the_lists(self):
        self.add_system("psx", retroarch("beetle_libretro_android.so"))
        self.add_core("beetle", required=["right.bin"])
        self.list_known("right.bin", GOOD)
        self.add("bios/right.bin", GOOD)
        self.cache.write_text("a file where the folder should be")
        self.assertEqual(self.check(), (0, {bios.RIGHT: ["psx: right.bin"]}))


if __name__ == "__main__":
    unittest.main()
