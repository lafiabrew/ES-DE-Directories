"""Read exactly the disc in an ISO file, whatever the ripping tool did to its end."""

SECTOR = 2048
MISSING_OK = 32  # Some rips miss a few empty sectors at the end.


def disc_length(file, size):
    """How long the disc is, by its own header. Raises ValueError if this isn't a whole disc."""
    file.seek(16 * SECTOR)
    header = file.read(SECTOR)
    length = int.from_bytes(header[80:84], "little") * SECTOR
    if header[1:6] != b"CD001" or length <= 16 * SECTOR:
        raise ValueError("not a disc image")
    if size < length - MISSING_OK * SECTOR:
        raise ValueError("unfinished: it's shorter than its own header says")
    return length


def disc_data(file, length, chunk=1024 * 1024):
    """Yield the disc: without extra data after its end, and with missing empty sectors filled in."""
    file.seek(0)
    while length and (data := file.read(min(chunk, length))):
        length -= len(data)
        yield data
    if length:
        yield bytes(length)
