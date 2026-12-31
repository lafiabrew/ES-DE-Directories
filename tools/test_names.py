"""Tests for names.py. Each one builds its own throwaway ROMs folder and its own tiny lists of names."""

import contextlib
import hashlib
import http.client
import io
import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
import zlib
from pathlib import Path
from unittest import mock

import names
import undo
from systems import SYSTEMS

CATS, DOGS = os.urandom(5000), os.urandom(5000)
COVERED = [system for system, about in SYSTEMS.items() if about.lists]


def sha1(data):
    return hashlib.sha1(data).hexdigest()


def disc_image(sectors, file_name, contents, empty=1):
    """A small disc with one file in its main folder, as a list of 2048-byte sectors. The last ones are empty."""
    disc = [bytearray(os.urandom(2048)) for _ in range(sectors)]
    disc[16] = bytearray(b"\1CD001".ljust(2048, b"\0"))
    disc[16][80:84] = sectors.to_bytes(4, "little")
    disc[16][158:162], disc[16][166:170] = (20).to_bytes(4, "little"), (2048).to_bytes(4, "little")
    disc[20] = bytearray(2048)
    disc[20][102:106] = (21).to_bytes(4, "little")
    disc[20][133:133 + len(file_name)] = file_name
    disc[21] = bytearray(contents.ljust(2048, b"\0"))
    disc[-empty:] = [bytearray(2048)] * empty
    return disc


def psp_disc(game_id, sectors=40, empty=1):
    return b"".join(disc_image(sectors, b"UMD_DATA.BIN", game_id.encode() + b"|0001", empty))


def chd(disc, map_at=200, metadata_at=150):
    """A shrunk PSP game of 300 bytes, whose header says where its map and its metadata start."""
    return (b"MComprHD" + bytes(4) + b"\0\0\0\5" + bytes(24) + map_at.to_bytes(8, "big") + metadata_at.to_bytes(8, "big")
            + bytes(8) + bytes.fromhex(sha1(disc))).ljust(300, b"\0")


def psx_disc(game_id):
    disc = disc_image(48, b"SYSTEM.CNF;1", f"BOOT = cdrom:\\{game_id[:4]}_{game_id[5:8]}.{game_id[8:]};1".encode())
    return b"".join(bytes(24) + bytes(sector) + bytes(280) for sector in disc)


def pbp(*discs, damaged=False, sizes=None):
    """Pack PSX discs the way a PSP does. Every block has the same size, unless other sizes are given."""
    packed = []
    for disc in discs:
        index, data = b"", b""
        for size in sizes or [names.BLOCK] * (len(disc) // names.BLOCK):
            packer = zlib.compressobj(wbits=-15)
            block = packer.compress(disc[:size]) + packer.flush()
            if len(block) > size:  # It didn't get smaller, so it's stored as it is.
                block = disc[:size]
            disc = disc[size:]
            index += len(data).to_bytes(4, "little") + len(block).to_bytes(4, "little") + bytes(24)
            data += block
        data = data[:-3000] + bytes(3000) if damaged else data
        packed.append((b"PSISOIMG0000".ljust(0x4000, b"\0") + index).ljust(0x100000, b"\0") + data)
    header = b"\0PBP".ljust(36, b"\0") + (64).to_bytes(4, "little") + bytes(24)
    if len(packed) == 1:
        return header + packed[0]
    starts = [0x8000 + sum(map(len, packed[:i])) for i in range(len(packed))]
    table = b"".join(start.to_bytes(4, "little") for start in starts)
    return header + (b"PSTITLEIMG000000".ljust(0x200, b"\0") + table).ljust(0x8000, b"\0") + b"".join(packed)


class NamesTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.lists = self.root / ".cache" / "rom-names"  # Where the tool looks if this folder is its user's home.
        for folder in (*COVERED, "tools", self.lists):
            (self.root / folder).mkdir(parents=True)
        for name, value in {"ROOT": self.root, "CACHE": self.lists}.items():
            patch = mock.patch.object(names, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for system in COVERED:
            for path in SYSTEMS[system].lists:
                self.saved(path).write_text("a list\n")

    def saved(self, path):
        """Where the tool keeps its copy of a list."""
        return self.lists / path.rsplit("/", 1)[-1]

    def list_game(self, system, name, data, game_id="NONE-00000", number=0):
        """Add a game to one of a system's pretend official lists."""
        with open(self.saved(SYSTEMS[system].lists[number]), "a") as file:
            file.write(f'\ngame (\n\tname "{name}"\n\tserial "{game_id}"\n\trom ( name "{name}.bin" size {len(data)} '
                       f'crc 00000000 md5 00 sha1 {sha1(data).upper()} serial "{game_id}" )\n)')

    def add(self, file, data):
        (self.root / file).write_bytes(data)

    def run_tool(self, command):
        output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True)  # As strict as a real terminal.
        with contextlib.redirect_stdout(output):
            code = names.main([command])
        return code, os.fsdecode(output.buffer.getvalue())

    def undo(self):
        """Undo the last run."""
        output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True)
        with contextlib.redirect_stdout(output), mock.patch("builtins.input", return_value="1"), \
                mock.patch.object(undo.sys, "stdin", mock.Mock(isatty=lambda: True)):
            undo.main([], root=self.root)
        return os.fsdecode(output.buffer.getvalue())

    def files(self):
        return {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.glob("*/*")
                if path.parent.name in COVERED and path.is_file()}

    def assert_renamed(self, new_names, says=""):
        """`make names` changes nothing and foretells `make rename`, which only renames the games given."""
        before = self.files()
        code, preview = self.run_tool("show")
        self.assertEqual(code, 0, preview)
        self.assertEqual(self.files(), before)
        self.assertIn(says, preview)
        code, output = self.run_tool("rename")
        self.assertEqual(code, 0, output)
        self.assertEqual(preview.splitlines()[:-1], output.splitlines()[:len(preview.splitlines()) - 1])
        self.assertEqual(self.files(), {new_names.get(file, file): data for file, data in before.items()})
        return output

    # Finding the name

    def test_gba_games_are_known_by_their_contents(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/catz_v1.gba", CATS)
        self.add("gba/my own hack.gba", DOGS)
        self.assert_renamed({"gba/catz_v1.gba": "gba/Cats & Dogs (USA).gba"}, says="unknown  my own hack.gba")

    def test_psp_rips_may_have_extra_data_or_miss_an_empty_end(self):
        exact, extra, short = (psp_disc(f"ULUS-1000{i}") for i in range(3))
        for name, disc in (("Exact (USA)", exact), ("Extra (USA)", extra), ("Short (USA)", short)):
            self.list_game("psp", name, disc)
        self.add("psp/a.ISO", exact)
        self.add("psp/b.iso", extra + os.urandom(9000))
        self.add("psp/c.iso", short[:-2048])
        self.assert_renamed({"psp/a.ISO": "psp/Exact (USA).ISO", "psp/b.iso": "psp/Extra (USA).iso", "psp/c.iso": "psp/Short (USA).iso"})

    def test_a_psp_chd_is_known_by_the_checksum_it_carries(self):
        disc = psp_disc("ULUS-10000")
        self.list_game("psp", "Squeezed (USA)", disc)
        self.add("psp/x.chd", b"MComprHD" + bytes(4) + b"\0\0\0\5" + bytes(48) + bytes.fromhex(sha1(disc)) + bytes(40))
        self.assert_renamed({"psp/x.chd": "psp/Squeezed (USA).chd"})

    def test_a_changed_psp_game_is_never_renamed(self):
        self.list_game("psp", "Original (USA)", psp_disc("ULUS-10000"), "ULUS-10000")
        self.add("psp/x.iso", psp_disc("ULUS-10000"))  # The same ID, but not the same contents.
        self.assert_renamed({}, says="unsure   x.iso: its ID belongs to Original (USA)")

    def test_psx_games_with_several_discs_get_one_name(self):
        discs = [psx_disc(f"SLUS-0000{i}") for i in range(5)]
        self.list_game("psx", "Long (USA) (Disc 1) (Rev 1)", discs[0], "SLUS-00000")
        self.list_game("psx", "Long (USA) (Disc 2) (Rev 1)", discs[1], "SLUS-00001")
        self.list_game("psx", "Long (USA) (The Making of)", discs[2], "SLUS-00002")
        self.list_game("psx", "Single (USA)", discs[3], "SLUS-00003")
        self.add("psx/long.pbp", pbp(*discs[:3]))
        self.add("psx/single.pbp", pbp(discs[3]))
        self.assert_renamed({"psx/long.pbp": "psx/Long (USA) (Rev 1).pbp", "psx/single.pbp": "psx/Single (USA).pbp"})

    def test_incomplete_or_odd_psx_games_are_left_alone(self):
        first, second, other = (psx_disc(f"SLUS-0000{i}") for i in range(3))
        self.list_game("psx", "Long (USA) (Disc 1)", first, "SLUS-00000")
        self.list_game("psx", "Long (USA) (Disc 2)", second, "SLUS-00001")
        self.list_game("psx", "Other (USA)", other, "SLUS-00002")
        self.add("psx/half.pbp", pbp(first))
        self.add("psx/mixed.pbp", pbp(first, second, other))
        self.add("psx/changed.pbp", pbp(psx_disc("SLUS-00002")))
        self.add("psx/half changed.pbp", pbp(first, psx_disc("SLUS-00001")))
        self.add("psx/damaged.pbp", pbp(other, damaged=True))
        self.add("psx/nonsense.pbp", b"nonsense")
        output = self.assert_renamed({})
        self.assertEqual(len(re.findall("unsure", output)), 4, output)
        self.assertEqual(len(re.findall("problem", output)), 2, output)

    def test_most_systems_go_by_the_whole_file(self):
        """This also covers any system added to systems.py, unless it needs its own way of reading."""
        renames = {}
        for system in set(COVERED) - {"ps2", "psp", "psx", "gc", "wii", "dreamcast", "saturn", "segacd"}:
            for kind in SYSTEMS[system].games:
                for number in range(len(SYSTEMS[system].lists)):
                    file, name, data = f"{system}/{kind[1:]}{number}{kind}", f"Cats for {kind[1:]} {number} (USA)", os.urandom(5000)
                    self.list_game(system, name, data, number=number)
                    self.add(file, data)
                    renames[file] = f"{system}/{name}{kind}"
        self.assert_renamed(renames)

    def test_xbox_discs_without_their_video_part_are_unknown_not_a_problem(self):
        trimmed = bytes(32 * 2048) + b"MICROSOFT*XBOX*MEDIA" + os.urandom(3000)
        self.add("xbox/trimmed.iso", trimmed)
        self.add("xbox/full.iso", CATS)
        self.list_game("xbox", "Cats (USA)", CATS)
        self.add("xbox/something else.iso", DOGS)
        output = self.assert_renamed({"xbox/full.iso": "xbox/Cats (USA).iso"}, says="unknown  trimmed.iso")
        self.assertIn("problem  something else.iso: not an Xbox disc", output)

    def test_a_tool_that_is_missing_leaves_those_games_out(self):
        self.add("psx/one.chd", CATS)
        self.add("gc/two.rvz", DOGS)
        with mock.patch.object(names, "program", return_value=None):
            output = self.assert_renamed({}, says="psx: 1 game not checked, because that needs chdman")
        self.assertIn("gc: 1 game not checked, because that needs dolphin-tool", output)

    @unittest.skipUnless(shutil.which("chdman"), "needs chdman")
    def test_a_cd_goes_by_the_track_in_the_list(self):
        def shrink(name, *tracks):
            with tempfile.TemporaryDirectory() as folder:
                cue = ""
                for number, data in enumerate(tracks, 1):
                    Path(folder, f"{number}.bin").write_bytes(data)
                    cue += f'FILE "{number}.bin" BINARY\n  TRACK {number:02} {"MODE1/2352" if number == 1 else "AUDIO"}\n    INDEX 01 00:00:00\n'
                Path(folder, "a.cue").write_text(cue)
                subprocess.run(["chdman", "createcd", "-i", Path(folder, "a.cue"), "-o", self.root / name], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cats, dogs, birds, song = (os.urandom(2352 * 400) for _ in range(4))
        shrink("saturn/c.chd", cats, song)
        shrink("saturn/changed.chd", cats[:-1] + bytes([cats[-1] ^ 1]), song)
        shrink("saturn/b.chd", birds)
        shrink("saturn/Dogs (Europe).chd", dogs)
        self.add("saturn/broken.chd", CATS)
        self.list_game("saturn", "Cats (USA)", cats)
        for name in ("Birds (USA)", "Birds (Japan)"):
            self.list_game("saturn", name, birds)
        for name in ("Dogs (USA)", "Dogs (Europe)"):
            self.list_game("saturn", name, dogs)
        output = self.assert_renamed({"saturn/c.chd": "saturn/Cats (USA).chd"}, says="unknown  changed.chd")
        self.assertIn("problem  b.chd: its disc is the same as in Birds (Japan) and Birds (USA)", output)
        self.assertIn("problem  broken.chd: chdman can't read it", output)
        self.assertNotIn("Dogs", output)

    def test_a_gamecube_game_goes_by_what_dolphin_says(self):
        tool = self.root / "dolphin-tool"
        tool.write_text(f"#!/bin/sh\ncase \"$*\" in *good*) echo {sha1(CATS)} ;; *silent*) ;; *odd*) echo {sha1(DOGS)} ;; *) exit 1 ;; esac\n")
        tool.chmod(0o755)
        for name in ("good", "silent", "odd", "bad"):
            self.add(f"gc/{name}.rvz", os.urandom(50))
        self.list_game("gc", "Cats (USA)", CATS)
        with mock.patch.object(names, "program", return_value=str(tool)):
            output = self.assert_renamed({"gc/good.rvz": "gc/Cats (USA).rvz"}, says="unknown  odd.rvz")
        self.assertIn("problem  silent.rvz: dolphin-tool gave no checksum", output)
        self.assertIn("problem  bad.rvz: dolphin-tool can't read it", output)

    def test_cartridges_match_with_a_header_or_another_byte_order(self):
        nes, snes = os.urandom(4096), os.urandom(4096)
        z64 = bytes.fromhex("80371240") + os.urandom(4092)
        v64 = b"".join(z64[i + 1:i + 2] + z64[i:i + 1] for i in range(0, 4096, 2))
        n64 = b"".join(z64[i:i + 4][::-1] for i in range(0, 4096, 4))
        for system, data in (("nes", nes), ("snes", snes), ("n64", z64)):
            self.list_game(system, f"Cats {system} (USA)", data)
        self.add("nes/a.nes", b"NES\x1a" + bytes(12) + nes)
        self.add("snes/a.smc", bytes(512) + snes)
        self.add("snes/changed.smc", bytes(512) + snes[:-1] + bytes([snes[-1] ^ 1]))
        self.add("n64/a.z64", z64)
        self.assert_renamed({"nes/a.nes": "nes/Cats nes (USA).nes", "snes/a.smc": "snes/Cats snes (USA).smc", "n64/a.z64": "n64/Cats n64 (USA).z64"}, says="unknown  changed.smc")
        for kind, data in (("v64", v64), ("n64", n64)):
            self.add(f"n64/b.{kind}", data)
            self.assert_renamed({f"n64/b.{kind}": f"n64/Cats n64 (USA).{kind}"})

    def test_folders_without_games_are_skipped_silently(self):
        (self.root / "psx").rmdir()
        self.add("gba/notes.txt", b"hi")
        (self.root / "gbc" / "a folder.gbc").mkdir()
        (self.root / "wiiu").mkdir()
        self.add("wiiu/a system without lists.wua", CATS)
        self.assertEqual(self.run_tool("show"), (0, "`make rename` would rename 0 games.\n"))

    def test_an_iso_that_is_not_a_whole_disc_is_a_problem(self):
        disc = psp_disc("ULUS-10000", sectors=80)
        for system in ("ps2", "psp"):
            self.add(f"{system}/half.iso", disc[:len(disc) // 2])
            self.add(f"{system}/not a disc.iso", CATS)
        output = self.assert_renamed({})
        self.assertEqual(output.count("  problem  half.iso: unfinished"), 2, output)
        self.assertEqual(output.count("  problem  not a disc.iso: not a disc image"), 2, output)

    def test_a_disc_may_miss_32_empty_sectors_but_no_more(self):
        disc = psp_disc("ULUS-10000", sectors=80, empty=40)
        self.list_game("psp", "Short (USA)", disc)
        self.add("psp/short.iso", disc[:-32 * 2048])
        self.add("psp/too short.iso", disc[:-33 * 2048])
        self.assert_renamed({"psp/short.iso": "psp/Short (USA).iso"}, says="problem  too short.iso: unfinished")

    def test_a_list_entry_of_size_0_matches_nothing(self):
        for system in ("gba", "psp"):
            self.list_game(system, "Nothing (USA)", b"")
        disc = bytearray(psp_disc("ULUS-10000"))
        disc[16 * 2048 + 80:16 * 2048 + 84] = bytes(4)  # It says that it's 0 sectors long.
        self.add("gba/empty.gba", b"")
        self.add("psp/blank.iso", disc)
        output = self.assert_renamed({}, says="unknown  empty.gba")
        self.assertIn("problem  blank.iso: not a disc image", output)

    def test_a_half_copied_chd_is_a_problem(self):
        disc = psp_disc("ULUS-10000")
        for system in ("ps2", "psp"):
            self.list_game(system, "Squeezed (USA)", disc)
            self.add(f"{system}/whole.chd", chd(disc))
        self.add("psp/no map.chd", chd(disc, map_at=300))  # It would start right where the file ends.
        self.add("psp/no metadata.chd", chd(disc, metadata_at=300))
        output = self.assert_renamed({f"{system}/whole.chd": f"{system}/Squeezed (USA).chd" for system in ("ps2", "psp")})
        self.assertEqual(output.count("  problem  no m"), 2, output)

    def test_psx_blocks_of_the_wrong_size_are_a_problem(self):
        block = names.BLOCK
        track, music = psx_disc("SLUS-00000") + bytes(2 * block), os.urandom(block)
        self.list_game("psx", "Long (USA)", track, "SLUS-00000")  # Like the real lists, which leave out the music.
        whole = pbp(track + music)
        self.add("psx/whole.pbp", whole)
        self.add("psx/cut short.pbp", whole[:-1])
        self.add("psx/too long.pbp", pbp(track + music, sizes=[block] * 3 + [block * 2, block]))
        self.add("psx/too short.pbp", pbp(track + music, sizes=[block] * 3 + [block // 2] * 4 + [block]))
        output = self.assert_renamed({"psx/whole.pbp": "psx/Long (USA).pbp"})
        self.assertEqual(output.count("  problem  "), 3, output)

    def test_a_damaged_psx_block_cannot_fill_the_memory(self):
        size = 30_000_000
        self.add("psx/huge.pbp", pbp(psx_disc("SLUS-00000") + bytes(size), sizes=[names.BLOCK] * 3 + [size]))
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        self.assertIn("problem  huge.pbp", self.run_tool("show")[1])
        self.assertLess(tracemalloc.get_traced_memory()[1], size / 2)

    def test_a_pbp_that_ends_in_its_index_is_a_problem(self):
        self.add("psx/cut.pbp", pbp(psx_disc("SLUS-00000"))[:64 + 0x4000 + 50])
        self.assert_renamed({}, says="problem  cut.pbp: unfinished or corrupt")

    def test_only_a_whole_set_of_discs_gets_one_name(self):
        for name in ("Long (USA) (Disc 1) (Rev 1)", "Long (USA) (Disc 2)", "Long (USA) (The Making of)",
                     "War (USA) (Disc 1) (Cats)", "War (USA) (Disc 2) (Dogs)", "War (USA) (Disc 2) (Dogs) (Rev 1)",
                     "War (USA) (Demo) (Disc 2)", "Odd (USA) (Disc 1) (What?)", "Odd (USA) (Disc 2)", "Lost (USA) (Disc 1)",
                     "Single (USA)", "Other (USA)", "Alone (USA) (Disc 2)"):
            self.list_game("psx", name, os.urandom(10))
        self.list_game("psx", "Lost (USA) (Disc 2)", b"")  # Its contents aren't known, but it does exist.
        official = names.Official("psx")
        for held, expected in (
            (["War (USA) (Disc 1) (Cats)", "War (USA) (Disc 2) (Dogs)"], "War (USA)"),
            (["Long (USA) (The Making of)", "Long (USA) (Disc 2)", "Long (USA) (Disc 1) (Rev 1)"], "Long (USA)"),
            (["Single (USA)"], "Single (USA)"),
            (["Single (USA)", "Other (USA)"], None),
            # A disc is missing. The list has it, even where its name or its contents are no use.
            (["Long (USA) (Disc 1) (Rev 1)"], None),
            (["Long (USA) (Disc 2)"], None),
            (["Long (USA) (Disc 2)", "Long (USA) (The Making of)"], None),
            (["Odd (USA) (Disc 2)"], None),
            (["Lost (USA) (Disc 1)"], None),
            (["Alone (USA) (Disc 2)"], None),  # The list has no other disc, but there must be one.
            # There's a disc too many.
            (["Long (USA) (Disc 1) (Rev 1)", "Long (USA) (Disc 1) (Rev 1)", "Long (USA) (Disc 2)"], None),
            (["War (USA) (Disc 1) (Cats)", "War (USA) (Disc 2) (Dogs)", "War (USA) (Disc 2) (Dogs) (Rev 1)"], None),
            (["War (USA) (Disc 1) (Cats)", "War (USA) (Disc 2) (Dogs)", "Other (USA)"], None),
            # These are from different games, though the numbers are right.
            (["War (USA) (Disc 1) (Cats)", "Long (USA) (Disc 2)"], None),
            (["War (USA) (Disc 1) (Cats)", "War (USA) (Demo) (Disc 2)"], None),
        ):
            with self.subTest(held):
                self.assertEqual(names.combine(held, official), expected)

    # Renaming safely

    def test_repeats_are_reported_and_left_alone(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/CATS & dogs (usa).gba", DOGS)  # Windows would treat this as the same name.
        self.add("gba/one.gba", CATS)
        self.assert_renamed({}, says="one.gba: Cats & Dogs (USA).gba is already here")
        (self.root / "gba/CATS & dogs (usa).gba").unlink()
        self.add("gba/two.gba", CATS)
        self.assert_renamed({"gba/one.gba": "gba/Cats & Dogs (USA).gba"}, says="two.gba: Cats & Dogs (USA).gba is already here")

    def test_a_game_with_a_save_beside_it_is_left_alone(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/one.gba", CATS)
        self.add("gba/one.sav", b"progress")
        self.assert_renamed({}, says="other files share its name")

    def test_any_file_that_goes_by_the_name_of_a_game_counts(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/one.gba", CATS)
        self.add("gba/one more.sav", b"for another game")
        for companion in ("one.state.auto", "one.gba.sav", "ONE.SAV"):
            with self.subTest(companion):
                self.add(f"gba/{companion}", b"progress")
                self.assert_renamed({}, says=f"other files share its name, such as {companion}")
                (self.root / "gba" / companion).unlink()
        self.assert_renamed({"gba/one.gba": "gba/Cats & Dogs (USA).gba"})

    def test_a_game_that_changes_while_it_is_read_is_left_alone(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/one.gba", CATS)
        os.utime(self.root / "gba/one.gba", (1, 1))
        real_digest = hashlib.file_digest

        def another_program_saves_over_it(file, kind):
            digest = real_digest(file, kind)
            self.add("gba/one.gba", DOGS)
            return digest

        with mock.patch("hashlib.file_digest", another_program_saves_over_it):
            code, output = self.run_tool("rename")
        self.assertEqual(code, 1, output)
        self.assertIn("changed", output)
        self.assertEqual(self.files(), {"gba/one.gba": DOGS})

    def test_a_game_that_changes_mid_run_is_left_alone(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/one.gba", CATS)
        real_record = names.record

        def another_program_saves_over_it(renames):
            self.add("gba/one.gba", DOGS)
            return real_record(renames)

        with mock.patch.object(names, "record", another_program_saves_over_it):
            code, output = self.run_tool("rename")
        self.assertEqual(code, 1)
        self.assertIn("changed", output)
        self.assertEqual(self.files(), {"gba/one.gba": DOGS})

    def test_a_file_that_appears_mid_run_is_not_replaced(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/one.gba", CATS)
        real_record = names.record

        def another_program_takes_the_name(renames):
            self.add("gba/Cats & Dogs (USA).gba", DOGS)
            return real_record(renames)

        with mock.patch.object(names, "record", another_program_takes_the_name):
            code, output = self.run_tool("rename")
        self.assertEqual(code, 1)
        self.assertIn("already taken", output)
        self.assertEqual(self.files(), {"gba/one.gba": CATS, "gba/Cats & Dogs (USA).gba": DOGS})

    def test_a_name_taken_mid_run_in_other_capitals_is_taken_too(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/one.gba", CATS)
        real_record = names.record

        def another_program_takes_the_name(renames):
            self.add("gba/CATS & dogs (usa).gba", DOGS)  # Windows would treat this as the same name.
            return real_record(renames)

        with mock.patch.object(names, "record", another_program_takes_the_name):
            code, output = self.run_tool("rename")
        self.assertEqual(code, 1, output)
        self.assertIn("already taken", output)
        self.assertEqual(self.files(), {"gba/one.gba": CATS, "gba/CATS & dogs (usa).gba": DOGS})

    def test_a_game_that_cannot_be_read_does_not_stop_the_rest(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/locked.gba", DOGS)
        self.add("gba/one.gba", CATS)
        real_open = open

        def windows_has_it_open(path, *args, **kwargs):
            if str(path).endswith("locked.gba"):
                raise PermissionError(13, "Permission denied")
            return real_open(path, *args, **kwargs)

        with mock.patch("builtins.open", windows_has_it_open):
            self.assert_renamed({"gba/one.gba": "gba/Cats & Dogs (USA).gba"}, says="problem  locked.gba: permission denied")

    def test_a_rename_that_fails_does_not_stop_the_rest(self):
        self.list_game("gba", "Cats (USA)", CATS)
        self.list_game("gba", "Dogs (USA)", DOGS)
        self.add("gba/1.gba", CATS)
        self.add("gba/2.gba", DOGS)
        real_rename = Path.rename

        def windows_has_the_first_one_open(path, target):
            if path.name == "1.gba":
                raise PermissionError(13, "Permission denied")
            return real_rename(path, target)

        with mock.patch.object(Path, "rename", windows_has_the_first_one_open):
            code, output = self.run_tool("rename")
        self.assertEqual(code, 1, output)
        self.assertIn("1.gba was not renamed: permission denied", output)
        self.assertEqual(self.files(), {"gba/1.gba": CATS, "gba/Dogs (USA).gba": DOGS})

    def test_names_that_are_not_valid_text_crash_nothing(self):
        odd, unknown = os.fsdecode(b"gba/caf\xe9.gba"), os.fsdecode(b"gba/na\xefve.gba")
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add(odd, CATS)
        self.add(unknown, DOGS)
        before = self.files()
        self.assert_renamed({odd: "gba/Cats & Dogs (USA).gba"}, says=f"unknown  {Path(unknown).name}")
        self.undo()
        self.assertEqual(self.files(), before)

    def test_a_name_from_the_list_cannot_leave_the_folder(self):
        self.list_game("gba", "../../escaped", CATS)
        self.add("gba/one.gba", CATS)
        self.assert_renamed({}, says="unknown  one.gba")

    def test_undo_puts_the_old_names_back_without_replacing_anything(self):
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.list_game("gba", "Birds (USA)", DOGS)
        self.add("gba/cat's $HOME.gba", CATS)
        self.add("gba/BIRDS (usa).gba", DOGS)
        before = self.files()
        self.assert_renamed({"gba/cat's $HOME.gba": "gba/Cats & Dogs (USA).gba", "gba/BIRDS (usa).gba": "gba/Birds (USA).gba"})
        self.undo()
        self.assertEqual(self.files(), before)
        self.run_tool("rename")
        self.add("gba/cat's $HOME.gba", b"a newer file")
        self.undo()
        self.assertEqual(self.files()["gba/cat's $HOME.gba"], b"a newer file")
        self.assertEqual(self.files()["gba/Cats & Dogs (USA).gba"], CATS)

    def test_undo_works_when_one_game_took_the_old_name_of_another(self):
        self.list_game("gba", "Birds (USA)", DOGS)
        self.list_game("gba", "Cats (USA)", CATS)
        self.add("gba/Birds (USA).gba", CATS)
        self.add("gba/two.gba", DOGS)
        before = self.files()
        self.assert_renamed({"gba/Birds (USA).gba": "gba/Cats (USA).gba", "gba/two.gba": "gba/Birds (USA).gba"})
        self.undo()
        self.assertEqual(self.files(), before)

    def test_undo_does_not_replace_a_file_that_only_differs_in_capitals(self):
        self.list_game("gba", "Birds (USA)", DOGS)
        self.add("gba/BIRDS (usa).gba", DOGS)
        self.assert_renamed({"gba/BIRDS (usa).gba": "gba/Birds (USA).gba"})
        self.add("gba/BIRDS (usa).gba", CATS)  # These are two files, unless the drive ignores capitals.
        self.assertIn("is taken", self.undo())
        self.assertEqual(self.files(), {"gba/BIRDS (usa).gba": CATS, "gba/Birds (USA).gba": DOGS})

    def test_it_runs_as_a_script_in_its_own_folder(self):
        """The other tests only pretend that the tool sits in their throwaway folder."""
        for tool in Path(names.__file__).parent.glob("*.py"):
            shutil.copy(tool, self.root / "tools")
        self.list_game("gba", "Cats & Dogs (USA)", CATS)
        self.add("gba/one.gba", CATS)
        run = subprocess.run([sys.executable, "-B", "tools/names.py", "rename"], cwd=self.root,
                             env={**os.environ, "HOME": str(self.root)}, capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stdout)
        self.assertEqual(self.files(), {"gba/Cats & Dogs (USA).gba": CATS})
        self.assertIn("make undo", run.stdout)
        self.undo()
        self.assertEqual(self.files(), {"gba/one.gba": CATS})

    # The lists

    def test_lists_are_fetched_once_and_still_work_offline(self):
        path = SYSTEMS["gba"].lists[0]
        saved = self.saved(path)
        saved.unlink()
        fetched = "a list\ngame (fetched)"
        with mock.patch("urllib.request.urlopen", side_effect=lambda *_, **__: io.BytesIO(fetched.encode())) as urlopen:
            self.assertEqual([names.fetch(path), names.fetch(path)], [fetched, fetched])
            self.assertEqual(urlopen.call_count, 1)
        os.utime(saved, (1, 1))  # An old list is refreshed if possible, and used anyway if not.
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")) as urlopen:
            self.assertEqual(names.fetch(path), fetched)
            self.assertEqual(urlopen.call_count, 1)

    def test_a_failed_download_keeps_the_old_list(self):
        path, old = SYSTEMS["gba"].lists[0], "a list\ngame (old)"
        self.saved(path).write_text(old)
        os.utime(self.saved(path), (1, 1))
        dropped = mock.MagicMock()
        dropped.__enter__.return_value.read.side_effect = http.client.IncompleteRead(b"a list\ngame (half")
        for problem, response in {"the connection drops": dropped, "a login page": io.BytesIO(b"<html>Log in")}.items():
            with self.subTest(problem), mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
                self.assertEqual(names.fetch(path), old)
                self.assertEqual(urlopen.call_count, 1)

    def test_a_full_disk_keeps_the_old_list(self):
        path, old = SYSTEMS["gba"].lists[0], "a list\ngame (old)"
        self.saved(path).write_text(old)
        os.utime(self.saved(path), (1, 1))
        limits = resource.getrlimit(resource.RLIMIT_FSIZE)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_FSIZE, limits)
        resource.setrlimit(resource.RLIMIT_FSIZE, (20_000, limits[1]))  # A real write failure, partway through.
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b"a list\ngame (new)" + bytes(50_000))):
            self.assertEqual(names.fetch(path), old)

    def test_a_system_without_its_list_does_not_stop_the_rest(self):
        self.saved(SYSTEMS["gba"].lists[0]).unlink()
        self.add("gba/one.gba", CATS)
        self.list_game("gbc", "Cats & Dogs (USA)", CATS)
        self.add("gbc/one.gbc", CATS)
        for problem in (OSError("offline"), http.client.IncompleteRead(b"half")):
            with self.subTest(problem), mock.patch("urllib.request.urlopen", side_effect=problem):
                code, output = self.run_tool("show")
                self.assertEqual(code, 0, output)
                self.assertIn(f"gba: not checked, because its list of names can't be downloaded: {problem}", output)
                self.assertIn("would rename 1 game", output)


if __name__ == "__main__":
    unittest.main()
