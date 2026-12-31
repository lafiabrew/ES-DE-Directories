"""Tests for patch.py, report.py and startup.py."""

import datetime
import json
import unittest
import zlib
from unittest import mock

import auto
import patch
import report
import startup
import stats
import vimm
from test_library import Case


def number(value):
    """Write a number the way .ups and .bps do."""
    data = bytearray()
    while True:
        byte, value = value & 0x7F, value >> 7
        if not value:
            return bytes([*data, byte | 0x80])
        data.append(byte)
        value -= 1


def seal(body, game, result):
    body += zlib.crc32(game).to_bytes(4, "little") + zlib.crc32(result).to_bytes(4, "little")
    return body + zlib.crc32(body).to_bytes(4, "little")


GAME = b"hello world, hello rom"


class PatchTest(Case):
    def setUp(self):
        super().setUp()
        self.game = self.root / "gba/Game.gba"
        self.game.parent.mkdir(exist_ok=True)
        self.game.write_bytes(GAME)

    def run_patch(self, data, name="Hack.bps"):
        path = self.scratch / name
        path.write_bytes(data)
        result, output = self.say(patch.main, ["--game", "gba/Game.gba", "--patch", str(path)], self.root)
        made = self.root / "gba/Hack.gba"
        self.assertEqual(self.game.read_bytes(), GAME)
        return result, output, made.read_bytes() if made.exists() else None

    def test_numbers_survive_a_round_trip(self):
        for value in (0, 1, 127, 128, 129, 16511, 16512, 10**7):
            self.assertEqual(patch.number(number(value), 0), (value, len(number(value))))

    def test_ips(self):
        data = b"PATCH" + b"\0\0\0\0\x01J" + b"\0\0\x18\0\0\0\x03!" + b"EOF"
        result, output, made = self.run_patch(data, "Hack.ips")
        self.assertEqual((result, made), (0, b"J" + GAME[1:] + b"\0\0!!!"), output)
        self.assertIn("right version", output)

    def test_ips_can_shorten_a_game_but_not_be_cut_off(self):
        self.assertEqual(patch.ips(b"PATCHEOF\0\0\x05", GAME), b"hello")
        self.assertEqual(self.run_patch(b"PATCH\0\0\0\0\x09J")[::2], (1, None))

    def test_ups(self):
        new = b"hellO world, hello rom+"
        body = b"UPS1" + number(len(GAME)) + number(len(new)) + number(4) + bytes([ord("o") ^ ord("O"), 0]) + number(16) + b"+\0"
        result, output, made = self.run_patch(seal(body, GAME, new), "Hack.ups")
        self.assertEqual((result, made), (0, new), output)

    def test_bps_with_every_action(self):
        new = b"hello ababab rom" + b"hello"
        body = b"BPS1" + number(len(GAME)) + number(len(new)) + number(2) + b"{}"
        body += number(5 << 2 | 0) + number(1 << 2 | 1) + b"ab"
        body += number(3 << 2 | 3) + number(6 << 1) + number(3 << 2 | 2) + number(18 << 1)
        body += number(4 << 2 | 2) + number(22 << 1 | 1)
        result, output, made = self.run_patch(seal(body, GAME, new))
        self.assertEqual((result, made), (0, new), output)

    def test_the_wrong_game_or_a_damaged_patch_makes_nothing(self):
        body = b"UPS1" + number(len(GAME)) + number(len(GAME)) + number(0) + b"\x01\0"
        good = seal(body, b"another game", GAME)
        self.assertIn("another version", self.run_patch(good)[1])
        self.assertIn("damaged", self.run_patch(good[:-1] + bytes([good[-1] ^ 1]))[1])
        self.assertIn("isn't an", self.run_patch(b"nonsense" * 9)[1])
        self.assertIsNone(self.run_patch(good)[2])

    def test_nothing_is_replaced(self):
        (self.root / "gba/Hack.gba").write_bytes(b"mine")
        result, _, made = self.run_patch(b"PATCHEOF")
        self.assertEqual((result, made), (1, b"mine"))


class ReportTest(Case):
    def test_it_lists_what_landed_and_what_went_wrong(self):
        (self.root / vimm.LIST).write_text("# done 2026-01-01T23:00:00 https://vimm.net/vault/1 psp New.7z\n"
                                           "# done 2025-12-01 https://vimm.net/vault/2 psp Old.7z\nhttps://vimm.net/vault/3\n")
        log = self.scratch / "auto.log"
        log.write_text("psp  https://vimm.net/vault/1  (2 more after this)\n  skipped. It stays on the list\n"
                       "ps2  https://vimm.net/vault/3  (1 more after this)\n  no download. It stays on the list\n  KEEP     Odd.7z  (damaged)\n"
                       "NO SAVES FOUND for PPSSPP. If\nNothing was changed: no file could be finished\n")
        with mock.patch.object(auto, "log_path", return_value=log):
            result, output = self.say(report.show, self.root, 24, datetime.datetime(2026, 1, 2))
        self.assertEqual(result, 0)
        for part in ("New.7z", "vault/3: no download", "Odd.7z", "SAVES FOUND for PPSSPP", "Nothing was changed: no file", "1 page still"):
            self.assertIn(part, output)
        for part in ("Old.7z", "vault/1"):
            self.assertNotIn(part, output)

    def test_hours_must_be_a_number(self):
        self.assertEqual(self.say(report.main, ["--hours", "soon"], self.root)[0], 1)


class StatsTest(Case):
    def test_it_measures_downloads_and_the_library(self):
        note = {"page": "1", "folder": "psp", "file": "A.7z", "opened": 1767225600, "seconds": 100, "bytes": 10**9}
        lines = [json.dumps(note), json.dumps({**note, "seconds": 500}), '{"page": "3", "by']
        (self.root / vimm.HISTORY).write_text("\n".join(lines))
        (self.root / vimm.LIST).write_text("# done 2026-01-01T23:00:00 https://vimm.net/vault/1 psp A.7z\nhttps://vimm.net/vault/3 psp\n")
        (self.root / "psp").mkdir(exist_ok=True)
        (self.root / "psp/A.chd").write_bytes(b"x")
        result, output = self.say(stats.main, self.root)
        self.assertEqual(result, 0)
        for part in ("2 downloads, 2.0 GB, 3.3 MB/s overall", "slowest 2.0, usual 6.0, fastest 10.0", "1 game, about 1 GB", "2026-01-01  1", "psp           1 files"):
            self.assertIn(part, output)

    def test_an_empty_folder_is_fine(self):
        self.assertIn("No downloads measured yet", self.say(stats.main, self.root)[1])


    def test_landed_per_hour(self):
        now = datetime.datetime(2026, 1, 2, 12)
        games = [{"opened": (now - datetime.timedelta(hours=ago)).timestamp(), "seconds": 60, "bytes": 2 * 10**9} for ago in (1, 1, 30)]
        output = self.say(stats.show_hours, games, now)[1]
        self.assertIn("Fri 2026-01-02 11:00   2 games     4.0 GB", output)
        self.assertNotIn("2026-01-01", output)


class ProgressTest(Case):
    def test_it_says_when_it_is_and_what_landed_lately(self):
        now = datetime.datetime.now()
        stamps = [(now - datetime.timedelta(minutes=ago)).isoformat(timespec="seconds") for ago in (600, 120, 60 - 1, 5)]
        (self.root / vimm.LIST).write_text("".join(f"# done {stamp} https://vimm.net/vault/{number} psp A.7z\n" for number, stamp in enumerate(stamps, 1))
                                           + "https://vimm.net/vault/9 psp\n")
        with (mock.patch.object(auto, "running", return_value=None), mock.patch.object(vimm, "titles", return_value=""),
              mock.patch.object(vimm, "downloads_folder", return_value=self.root / "none")):
            result, output = self.say(auto.show_progress, self.root)
        self.assertEqual(result, 0)
        self.assertRegex(output, r"^\w{3} \d{4}-\d\d-\d\d \d\d:\d\d  Not running. 4 downloaded, 1 to go")
        self.assertIn("2 in the last hour, 3 in the last 6 hours, 4 in the last 24", output)
        self.assertRegex(output, r"around \w{3} \d\d:\d\d, at")


class StartupTest(Case):
    def test_on_and_off(self):
        self.say(startup.switch, self.root, self.scratch, "Ubuntu")
        text = (self.scratch / startup.NAME).read_text()
        self.assertIn("auto.py hold", text)
        self.assertIn(str(self.root), text)
        self.say(startup.switch, self.root, self.scratch, "Ubuntu", True)
        self.assertFalse((self.scratch / startup.NAME).exists())

    def test_someone_elses_file_stays(self):
        (self.scratch / startup.NAME).write_text("mine")
        for off in (False, True):
            self.assertEqual(self.say(startup.switch, self.root, self.scratch, "Ubuntu", off)[0], 1)
        self.assertEqual((self.scratch / startup.NAME).read_text(), "mine")

    def test_an_empty_list_starts_nothing(self):
        with mock.patch.object(auto, "start") as start:
            auto.hold(self.root)
        start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
