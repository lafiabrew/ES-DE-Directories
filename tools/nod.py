"""Turn a GameCube or Wii .ciso back into the full disc, with nodtool, and prove it against the official list."""

import hashlib
import http.client
import platform
import re
import shutil

from achievements import get, save
from files import Keep, read, sha1
from names import Problem, fetch

VERSION = "2.0.0-alpha.12"
SITE = "https://github.com/encounter/nod/releases"
SHA256 = {
    "x86_64": "ee8345c004248eb82a86dd0c6068e0fcf3dc75baf68d18fe949bf4589822f5a5",
    "aarch64": "33e801c0e4aee7e714ad84e89521f50e2f79005571b9d4779b695e44ea21ff99",
}


def nodtool(cache):
    """Find nodtool, or download the one version whose checksum is known. Your own is only used where that one can't be."""
    program = cache / f"nodtool-{VERSION}"
    if not program.exists():
        machine = platform.machine()
        if platform.system() != "Linux" or machine not in SHA256:
            if found := shutil.which("nodtool"):
                return found
            raise Keep(f"a .ciso needs nodtool. Get it from {SITE} and put it on your PATH")
        print("Downloading nodtool, which rebuilds full discs.", flush=True)
        try:
            data = get(f"{SITE}/download/v{VERSION}/nodtool-linux-{machine}")
        except (OSError, http.client.HTTPException):
            raise Keep("nodtool couldn't be downloaded. Try again later") from None
        if hashlib.sha256(data).hexdigest() != SHA256[machine]:
            raise Keep("nodtool's download isn't the file it should be, so it wasn't used")
        save(program, data, 0o755)
    return str(program)


def official_lists(system):
    try:
        return [fetch(path) for path in system.lists]
    except (OSError, http.client.HTTPException, Problem):
        raise Keep("a .ciso is checked against the official list, which couldn't be downloaded. Try again when you're online") from None


def get_ready(system, cache):
    """Get what a .ciso needs, before the slow work starts."""
    nodtool(cache)
    official_lists(system)


def full_disc(work, ciso, system, cache):
    """Rebuild the disc in a .ciso. Returns it and its checksum. Raises Keep unless it's exactly an official one."""
    iso = work.folder / "full" / f"{ciso.stem}.iso"
    iso.parent.mkdir(exist_ok=True)
    if not work.run(nodtool(cache), "convert", ciso, iso, says="") or not iso.exists():
        raise Keep("nodtool could not rebuild the full disc. It may be damaged, or the disk is full")
    checksum = sha1(read(iso))
    if not any(re.search(rf"\bsha1 {checksum.hex()}\b", text, re.IGNORECASE) for text in official_lists(system)):
        raise Keep("the disc rebuilt from its .ciso isn't on the official list, so it can't be proven")
    return iso, checksum
