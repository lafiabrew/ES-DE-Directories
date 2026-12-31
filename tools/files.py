"""Careful file handling, shared by the tools."""

import contextlib
import fcntl
import hashlib
import os
import secrets
import time

CHUNK = 1024 * 1024


class Keep(Exception):
    """A reason to leave a file alone."""


class Gap(Keep):
    """Something these tools can't do yet. `make gaps` lists these for whoever teaches them."""


class Busy(Exception):
    """An earlier run is still working."""


@contextlib.contextmanager
def only_one(path, wait=0):
    """Hold a lock, so that only one run at a time does something. If another has it for longer than `wait` seconds, raise Busy."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as lock:
        until, told = time.monotonic() + wait, False
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise Busy from None
                if not told:
                    print("Waiting for another run to finish.", flush=True)
                    told = True
                time.sleep(min(1, wait))
        yield


def read(path):
    """Yield a file in pieces."""
    with open(path, "rb") as file:
        while chunk := file.read(CHUNK):
            yield chunk


def sha1(chunks):
    checksum = hashlib.sha1()
    for chunk in chunks:
        checksum.update(chunk)
    return checksum.digest()


def version(path):
    """Tell a file apart from a different one saved over it."""
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def place(chunks, target, is_right):
    """Save data as a new file. It only gets its real name once it has been read back and checked."""
    temp = target.with_name(f".roms-{secrets.token_hex(8)}.part")
    try:
        with open(temp, "xb") as output:
            for chunk in chunks:
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if not is_right(temp):
            raise Keep(f"the new {target.suffix} did not match")
        try:
            os.link(temp, target)  # Unlike a rename, this can't replace a file.
        except FileExistsError:
            raise Keep(f"{target.name} appeared while this was running") from None
    finally:
        temp.unlink(missing_ok=True)


def check_drive(folder):
    """Raise Keep if files can't get their final name here, which `place` would only find out after all the work."""
    temp = folder / f".roms-{secrets.token_hex(8)}.part"
    twin = temp.with_name(f"{temp.name}.link.part")
    try:
        temp.touch(exist_ok=False)
        try:
            os.link(temp, twin)
        except OSError as error:
            raise Keep(f"no file could be finished in {folder}, because making a hard link there failed ({error.strerror}). "
                       "exFAT drives can't do that. Use an NTFS or Linux drive") from None
    finally:
        for path in (twin, temp):
            with contextlib.suppress(OSError):  # A virus scanner can have it open. What stays behind is empty.
                path.unlink()


def originals(root):
    """Where your own discs go once they've been shrunk."""
    return root.parent / f"{root.name} originals"


def set_aside(path, root):
    """Move an original out of the ROMs folder, unless that would replace another file."""
    target = originals(root) / path.parent.name / path.name
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(path, target)  # Unlike a rename, this can't replace a file.
    except FileExistsError:
        if not path.samefile(target):  # It is the same one if an earlier run was cut off right here.
            raise Keep(f"ready, but there already is a {path.name} in {originals(root).name}") from None
    path.unlink()
