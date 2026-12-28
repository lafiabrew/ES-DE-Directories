"""Open .zip and .7z archives in the same way, and refuse any that can't be trusted."""

import contextlib
import os
import re
import shutil
import subprocess
import zipfile
import zlib
from typing import NamedTuple

from files import CHUNK, Keep, read

DAMAGED = "unfinished or corrupt"


class Entry(NamedTuple):
    """One file in an archive."""

    path: str
    size: int
    crc: int

    @property
    def name(self):
        """Its name without any folders, so nothing can land outside the game folder."""
        return self.path.replace("\\", "/").rsplit("/", 1)[-1]


def matches(path, entry):
    """Read a file from disk and compare it with an archive's record of it."""
    if path.stat().st_size != entry.size:
        return False
    checksum = 0
    for chunk in read(path):
        checksum = zlib.crc32(chunk, checksum)
    return checksum == entry.crc


class Zip:
    def __init__(self, path):
        self.file = open(path, "rb")
        try:
            self.zip = zipfile.ZipFile(self.file)
        except Exception:
            self.file.close()
            raise
        self.infos = {Entry(info.filename, info.file_size, info.CRC): info for info in self.zip.infolist()}
        self.entries = [entry for entry in self.infos if entry.name]
        self.locked = any(info.flag_bits & 1 for info in self.infos.values())

    def close(self):
        self.zip.close()
        self.file.close()

    def check(self):
        """Read the whole archive, looking for damage."""
        if not self.fills_its_file():
            raise Keep(f"{DAMAGED}, or an unusual kind of zip")
        # Reading a file to its end checks its name and CRC. testzip() can miss a damaged name.
        for info in self.infos.values():
            with self.zip.open(info) as inside:
                while inside.read(CHUNK):
                    pass

    def fills_its_file(self):
        """Check that a zip starts at the first byte, ends at the last, and lists every file it promises.

        Otherwise an unfinished zip full of zips could pass for one of the zips inside it.
        """
        infos = self.zip.infolist()
        self.file.seek(-22 - len(self.zip.comment), os.SEEK_END)
        record = self.file.read(22)
        return (record.startswith(b"PK\x05\x06")
                and int.from_bytes(record[10:12], "little") == len(infos)
                and min(info.header_offset for info in infos) == 0)

    def open(self, entry):
        return self.zip.open(self.infos[entry])


class SevenZip:
    # -p with no password stops 7-Zip from asking for one.
    OPTIONS = ("-t7z", "-p", "-sccUTF-8", "-bd")

    def __init__(self, path):
        self.path = path
        self.program = shutil.which("7z") or shutil.which("7zz")
        if not self.program:
            raise Keep("needs 7-Zip. To install it: sudo apt install 7zip")
        open(path, "rb").close()  # If another program has it locked, this says so. 7-Zip would call it damaged.
        listing = subprocess.run([self.program, "l", "-slt", *self.OPTIONS, "--", path], stdin=subprocess.DEVNULL,
                                 capture_output=True, encoding="utf-8", errors="surrogateescape")
        about, found, files = listing.stdout.partition("\n----------\n")
        if listing.returncode and "Enter password" in listing.stdout + listing.stderr or "encrypted" in listing.stderr.lower():
            raise Keep("password-protected")
        own_size = re.search(r"^Physical Size = (\d+)$", about, re.M)
        # 7-Zip says nothing about data after the end, which could be a second archive.
        if listing.returncode or not found or not own_size or int(own_size[1]) != path.stat().st_size:
            raise Keep(DAMAGED)
        fields = [dict(line.split(" = ", 1) for line in block.splitlines() if " = " in line) for block in files.strip().split("\n\n")]
        fields = [file for file in fields if file.get("Path") and not file.get("Attributes", "").startswith("D")]
        self.entries = [Entry(file["Path"], int(file.get("Size") or 0), int(file.get("CRC") or "0", 16)) for file in fields]
        self.locked = any(file.get("Encrypted") == "+" for file in fields)

    def close(self):
        pass

    def check(self):
        """Nothing to do: 7-Zip has checked the index, and every file is checked when it's extracted."""

    @contextlib.contextmanager
    def open(self, entry):
        process = subprocess.Popen([self.program, "e", "-so", "-spd", *self.OPTIONS, "--", self.path, entry.path],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            yield process.stdout
        finally:
            read_to_the_end = not process.stdout.read(1)
            process.stdout.close()
            if process.wait() and read_to_the_end:
                raise Keep(DAMAGED) from None


ARCHIVES = {".zip": Zip, ".7z": SevenZip}


@contextlib.contextmanager
def open_archive(path):
    archive = ARCHIVES[path.suffix.lower()](path)
    try:
        if archive.locked:
            raise Keep("password-protected")
        yield archive
    finally:
        archive.close()
