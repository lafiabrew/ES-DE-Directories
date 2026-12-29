"""Apply an .ips, .ups or .bps patch to a copy of a game, for hacks and translations.

Run it through the Makefile: make patch GAME="gba/Game.gba" PATCH="/path/to/Hack.bps"
The result is named after the patch and goes beside the game, which stays as it is.
"""

import argparse
import hashlib
import zlib
from pathlib import Path

from files import Keep, place, read, sha1
from systems import ROOT

DISCS = {".chd", ".rvz", ".pbp", ".zip", ".7z"}  # A patch is made for what's inside these.


def number(data, at):
    """Read one of the variable-length numbers in .ups and .bps. Returns it and where it ends."""
    value, shift = 0, 1
    while True:
        byte = data[at]
        at += 1
        value += (byte & 0x7F) * shift
        if byte & 0x80:
            return value, at
        shift <<= 7
        value += shift


def ips(patch, game):
    result, at = bytearray(game), 5
    while not (patch[at:at + 3] == b"EOF" and len(patch) - at in (3, 6)):
        if at + 5 > len(patch):
            raise Keep("the patch is cut off")
        offset, size = int.from_bytes(patch[at:at + 3], "big"), int.from_bytes(patch[at + 3:at + 5], "big")
        at += 5
        if size:
            data = patch[at:at + size]
            at += size
        else:  # One byte, repeated.
            size = int.from_bytes(patch[at:at + 2], "big")
            data = patch[at + 2:at + 3] * size
            at += 3
        if len(data) != size:
            raise Keep("the patch is cut off")
        result.extend(bytes(max(0, offset - len(result))))
        result[offset:offset + size] = data
    if len(patch) - at == 6:
        del result[int.from_bytes(patch[at + 3:], "big"):]
    return bytes(result)


def ups(patch, game):
    _, at = number(patch, 4)
    size, at = number(patch, at)
    result, position = bytearray(game[:size].ljust(size, b"\0")), 0
    while at < len(patch) - 12:
        skip, at = number(patch, at)
        position += skip
        while True:
            byte = patch[at]
            at += 1
            if byte and position < size:
                result[position] ^= byte
            position += 1
            if not byte:
                break
    return bytes(result)


def bps(patch, game):
    _, at = number(patch, 4)
    size, at = number(patch, at)
    notes, at = number(patch, at)
    at += notes
    result, from_game, from_result = bytearray(), 0, 0
    while at < len(patch) - 12:
        value, at = number(patch, at)
        action, length = value & 3, (value >> 2) + 1
        if len(result) + length > size:
            raise Keep("the patch is damaged")
        if action == 0:
            result += game[len(result):len(result) + length]
        elif action == 1:
            result += patch[at:at + length]
            at += length
        else:
            move, at = number(patch, at)
            move = -(move >> 1) if move & 1 else move >> 1
            if action == 2:
                from_game += move
                result += game[from_game:from_game + length]
                from_game += length
            else:
                from_result += move
                for _ in range(length):  # Byte by byte, because it can read what it just wrote.
                    result.append(result[from_result])
                    from_result += 1
    return bytes(result)


def apply(patch, game):
    """Returns the patched game, and whether checksums prove that it's right."""
    if patch.startswith(b"PATCH"):
        return ips(patch, game), False
    kinds = {b"UPS1": ups, b"BPS1": bps}
    if patch[:4] not in kinds or len(patch) < 19:
        raise Keep("this isn't an .ips, .ups or .bps patch")
    before, after, own = (int.from_bytes(patch[at:at + 4] if at + 4 else patch[at:], "little") for at in (-12, -8, -4))
    if zlib.crc32(patch[:-4]) != own:
        raise Keep("the patch is damaged")
    if zlib.crc32(game) != before:
        raise Keep("the patch is for another version of this game")
    try:
        result = kinds[patch[:4]](patch, game)
    except IndexError:
        raise Keep("the patch is damaged") from None
    if zlib.crc32(result) != after:
        raise Keep("the patched game doesn't match the patch's checksum")
    return result, True


def make(root, game, patch):
    game, patch = root / game, Path(patch).expanduser()
    for path in (game, patch):
        if not path.is_file():
            raise Keep(f"there's no file {path}")
    if game.suffix.lower() in DISCS:
        raise Keep(f"a {game.suffix} can't be patched. Patch the game or disc inside it")
    target = game.with_name(patch.stem + game.suffix)
    if target.exists():
        raise Keep(f"there already is a {target.name}")
    result, proven = apply(patch.read_bytes(), game.read_bytes())
    place([result], target, lambda path: sha1(read(path)) == hashlib.sha1(result).digest())
    print(f"Made {target.name}, beside {game.name}.")
    if not proven:
        print("An .ips can't tell whether this was the right version of the game, so try it before you rely on it.")


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", default="")
    parser.add_argument("--patch", default="")
    options = parser.parse_args(args)
    if not options.game or not options.patch:
        print('Say which game and which patch: make patch GAME="gba/Game.gba" PATCH="/path/to/Hack.bps"')
        return 1
    try:
        make(root, options.game, options.patch)
    except (Keep, OSError) as error:
        print(f"Nothing was made: {error}.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
