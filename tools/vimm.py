"""Work through a list of Vimm's Lair pages, and put each download in its console's folder.

Vimm checks that a person is there, and that part is yours. This opens the pages one at a time, notices when each
download has finished, moves it to the right folder, and opens the next page. The add-on in tools/browser clicks Download.

Run it through the Makefile: `make queue URLS="..."`, then `make download`.
"""

import argparse
import collections
import contextlib
import datetime
import errno
import fcntl
import functools
import html
import json
import os
import re
import select
import shutil
import string
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import NamedTuple

import database
import discs
import linux
from archives import ARCHIVES, Zip
from files import Keep, place, read, sha1, version
from systems import ROOT, SYSTEMS
from windows import bring_up, close, linux_path, minimize, notify, open_minimized, powershell, window_title, window_titles

LIST = "downloads.txt"
SECTIONS = ("number", *string.ascii_uppercase)  # How the site splits its public list of each console's games.
PAGE = "https://vimm.net/vault/"
LINK = re.compile(r"vimm\.net/vault/(\d+)")
MARK = "#rom-queue"  # Tells the add-on in tools/browser that this page is from the list.
PATIENCE = 30  # Looks before asking about a file. Browsers note where it came from a moment after it has its real name.
REMIND = 900  # Seconds between notifications about the same check for a person.
IN_A_ROW = 3  # Pages without a download before stopping, because then something is wrong with all of them.
HISTORY = ".downloads.jsonl"  # One line per download, for make stats.
STALLED = 600  # Seconds without progress before giving up on a download that was clicked.
GIVE_UP = 3600  # Seconds without progress before going on to the next page, where the title can't be read and nobody can type.
NUDGE = 60  # Seconds without a download before saying so, where the page's title can't be read.
PAUSE = 2  # Seconds between looks at the Downloads folder, and between questions to the site.
# Vimm's name for each console, and its folder here.
FOLDERS = {
    "32X": "sega32x", "3DO": "3do", "3DS": "n3ds", "Atari2600": "atari2600", "Atari5200": "atari5200", "Atari7800": "atari7800",
    "CDi": "cdimono1", "DS": "nds", "DSi": "nds", "Dreamcast": "dreamcast", "GB": "gb", "GBA": "gba", "GBC": "gbc", "GG": "gamegear",
    "GameCube": "gc", "Genesis": "genesis", "Jaguar": "atarijaguar", "JaguarCD": "atarijaguarcd", "Lynx": "atarilynx", "N3DS": "n3ds",
    "N64": "n64", "NES": "nes", "PS1": "psx", "PS2": "ps2", "PS3": "ps3", "PSP": "psp", "SMS": "mastersystem", "SNES": "snes",
    "Saturn": "saturn", "SegaCD": "segacd", "TG16": "tg16", "TGCD": "tg-cd", "VB": "virtualboy", "Wii": "wii", "WiiU": "wiiu",
    "WiiWare": "wii", "X360-D": "xbox360", "Xbox": "xbox", "Xbox360": "xbox360",
}


class Stuck(Exception):
    """A page that gives no download."""


class Item(NamedTuple):
    """One page on the list."""

    number: str
    folder: str = ""
    opened: float = 0  # When its page was opened, so that a download can finish while this isn't running.
    name: str = ""  # Only for people. `make titles` fills it in.

    @property
    def url(self):
        return PAGE + self.number

    def __str__(self):
        opened = f"opened {datetime.datetime.fromtimestamp(self.opened).isoformat(timespec='seconds')}" if self.opened else ""
        return " ".join(filter(None, (self.url, self.folder, opened, self.name and f"# {self.name}")))


def parse(line):
    """Turn a line of the list into its pages. Comments, and lines without a page, stay text."""
    numbers = LINK.findall(line)
    if line.lstrip().startswith("#") or not numbers:
        return [line]
    if len(numbers) > 1:
        return [Item(number) for number in numbers]
    rest, _, name = line[LINK.search(line).end():].partition("#")
    words = rest.split()
    folder = next((word for word in words[:1] if re.fullmatch(r"[a-z0-9-]+", word) and word != "opened"), "")
    opened = 0
    if "opened" in words[:-1]:
        with contextlib.suppress(ValueError):
            opened = datetime.datetime.fromisoformat(words[words.index("opened") + 1]).timestamp()
    return [Item(numbers[0], folder, opened, name.strip())]


class Queue:
    """The list, in a text file that you can edit too. It's read again before every change."""

    def __init__(self, root):
        self.path = root / LIST

    def lines(self):
        text = self.path.read_text(encoding="utf-8-sig") if self.path.exists() else ""
        return [part for line in text.splitlines() for part in parse(line)]

    def waiting(self):
        done = self.done()
        pages = [line for line in self.lines() if isinstance(line, Item) and line.number not in done]
        return list({page.number: page for page in reversed(pages)}.values())[::-1]

    def done(self):
        return {number for line in self.lines() if isinstance(line, str) and line.startswith("# done ") for number in LINK.findall(line)}

    def save(self, lines):
        temp = self.path.with_name(f".{LIST}.part")
        temp.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        temp.replace(self.path)

    def add(self, text):
        """Add every new page in a piece of text. Returns how many were new."""
        known = {item.number for item in self.waiting()} | self.done()
        new = [number for number in dict.fromkeys(LINK.findall(text)) if number not in known]
        if new:
            self.save([*self.lines(), *map(Item, new)])
        return len(new)

    def change(self, item, new):
        """Replace a page's line, and drop any repeats of it."""
        lines, placed = [], False
        for line in self.lines():
            if not isinstance(line, Item) or line.number != item.number:
                lines.append(line)
            elif not placed:
                lines.append(new)
                placed = True
        self.save(lines)


# The site and the browser


def ask_console(number):
    """Vimm's name for a page's console, or None. The page says so even before its check for a person."""
    try:
        with urllib.request.urlopen(PAGE + number, timeout=30) as response:
            page = response.read()
    except urllib.error.HTTPError as error:  # The check itself arrives as a 404.
        page = error.read()
    found = re.search(rb'name="system" value="([^"]+)"', page)
    return found[1].decode() if found else None


def list_address(console, section):
    return f"{PAGE}?p=list&system={console}&section=number" if section == "number" else f"{PAGE}{console}/{section}"


def list_page(address):
    """One page of the site's public list of games."""
    try:
        with urllib.request.urlopen(address, timeout=30) as response:
            return response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        return error.read().decode("utf-8", "replace")  # A letter without games, or the check for a person.


def find_names(wanted):
    """Yield (number, name) for pages, given as {number: folder}. Reads no more of the site's lists than it needs."""
    left = dict(wanted)
    for console, folder in FOLDERS.items():
        to_read, seen = [list_address(console, section) for section in SECTIONS], set()
        while to_read and folder in left.values():
            address = to_read.pop(0)
            seen.add(address)
            time.sleep(PAUSE)
            page = list_page(address)
            # A page holds 200 games. The next one is a link at the bottom.
            if (more := re.search(r'<a href="(/vault/[^"]+)">Next</a>', page)) and (more := urllib.parse.urljoin(PAGE, html.unescape(more[1]))) not in seen:
                to_read.insert(0, more)
            if "turnstile-form" in page:
                raise Stuck("the site wants to check for a person first, so try again later")
            for number, name in re.findall(r'<a\b[^>]*href\s*=\s*"?/vault/(\d+)"?[^>]*>(.*?)</a>', page, re.S):
                if left.get(number) == folder:
                    del left[number]
                    yield number, " ".join(html.unescape(re.sub(r"<[^>]+>", "", name)).split())


class Found(NamedTuple):
    """One line of the site's search results."""

    number: str
    title: str
    regions: tuple
    version: str
    label: str  # Such as Prototype or Demo. Empty for a normal release.

    def __str__(self):
        return f"{PAGE}{self.number}  {self.title} ({', '.join(self.regions)}) {self.version} {self.label}".rstrip()


def plain(text):
    return "".join(letter for letter in unicodedata.normalize("NFKD", text) if not unicodedata.combining(letter))


def words(title):
    """A title's words in any order, because "Legend of Zelda, The - X" and "The Legend of Zelda: X" are the same game."""
    return sorted(re.findall(r"\w+", plain(title).lower().replace("'", "")))


def search(console, title):
    """What the site's own search finds. It finds nothing if there's a loose hyphen, or The in another place."""
    asked = " ".join(word for word in re.findall(r"[\w'&.]+", plain(title)) if word.lower() != "the")
    page = list_page(f"{PAGE}?{urllib.parse.urlencode({'p': 'list', 'system': console, 'q': asked})}")
    if "turnstile-form" in page:
        raise Stuck("the site wants to check for a person first, so try again later")
    found = []
    for row in re.findall(r"<tr>(.*?)</tr>", page, re.S):
        link = re.search(r'<a\b[^>]*href\s*=\s*"?/vault/(\d+)"?[^>]*>(.*?)</a>', row, re.S)
        cells = [html.unescape(re.sub(r"<[^>]+>", "", cell)).strip() for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if link and len(cells) > 2:
            label = re.search(r'class="redBorder"[^>]*title="([^"]*)"', row)
            found.append(Found(link[1], " ".join(html.unescape(re.sub(r"<[^>]+>", "", link[2])).split()),
                               tuple(re.findall(r'class="flag" title="([^"]+)"', row)), cells[2], label[1] if label else ""))
    return found


def is_same(name, found):
    """Whether a page is certainly the game with this official name: the same title, regions and version, and a normal release."""
    title, *tags = re.split(r"\s*\(", name.replace(")", ""))
    regions, *rest = tags or [""]
    version = "1.0"
    for tag in rest:
        if number := re.fullmatch(r"Rev (\d+)", tag):
            version = f"1.{number[1]}"
        elif number := re.fullmatch(r"v(\d+\.\d+)", tag):
            version = number[1]
        elif not re.fullmatch(r"[A-Z][a-z](,[A-Z][a-z])*", tag):  # Languages say nothing new. A disc, hack or translation does.
            return False
    numbers = [re.fullmatch(r"(\d+)\.(\d+)", text) for text in (version, found.version)]
    return (not found.label and words(title) == words(found.title) and {*regions.split(", ")} == {*found.regions}
            and all(numbers) and len({(number[1], number[2].rstrip("0")) for number in numbers}) == 1)


def has_add_on(profile):
    """Whether the add-on is loaded and turned on in a browser profile, going by the browser's own settings."""
    for name in ("Secure Preferences", "Preferences"):
        with contextlib.suppress(OSError, ValueError, AttributeError, KeyError):
            settings = json.loads((profile / name).read_text(encoding="utf-8"))["extensions"]["settings"]
            for add_on in settings.values():
                if str(add_on.get("path", "")).replace("\\", "/").endswith("/tools/browser") and not add_on.get("disable_reasons"):
                    return True
    return False


@functools.cache
def browser_with_add_on():
    """The browser to open pages in, as (program, profile), or None for the default one."""
    if not shutil.which("powershell.exe"):
        return next(((program, path.parent.name) for program, folder in linux.browsers() for path in sorted(folder.glob("*/Preferences"))
                     if has_add_on(path.parent)), None)
    data = linux_path(powershell("$env:LOCALAPPDATA"))
    for program, folder in (("msedge", "Microsoft/Edge/User Data"), ("chrome", "Google/Chrome/User Data")):
        for profile in sorted((data / folder).glob("*/Preferences")):
            if has_add_on(profile.parent):
                return program, profile.parent.name
    return None


def minimized():
    """Whether MINIMIZED=1 was asked for, and can work. Without the add-on, the person has to see the page to click Download."""
    return os.environ.get("MINIMIZED", "0") not in ("", "0") and bool(shutil.which("powershell.exe")) and bool(browser_with_add_on())


def open_page(url):
    """Open a page. Returns the number of its window if it has a minimized one of its own."""
    url += MARK
    if minimized():
        return open_minimized(*browser_with_add_on(), url, "vimm|vault|human|Download (clicked|button)")
    browser = browser_with_add_on()
    if not shutil.which("powershell.exe"):
        if browser:
            subprocess.Popen([browser[0], f"--profile-directory={browser[1]}", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            webbrowser.open(url)
    elif browser:
        powershell(f"Start-Process {browser[0]} -ArgumentList '--profile-directory=\"{browser[1]}\"','{url}'")
    else:
        powershell(f"Start-Process '{url}'")


def sees_titles():
    """Whether the add-on's reports can be read. Linux has no way that works on every desktop."""
    return bool(shutil.which("powershell.exe"))


def titles(window=None, every=False):
    """The titles of the browser windows, where the add-on says how it went. Or of one window, or of every one, minimized ones too."""
    if not shutil.which("powershell.exe"):
        return ""
    if window or every:
        return window_title(window) if window else window_titles()
    with contextlib.suppress(subprocess.SubprocessError):
        return powershell("(Get-Process msedge,chrome -ErrorAction SilentlyContinue).MainWindowTitle")
    return ""


def downloads_folder():
    """Where the browser saves files. DOWNLOADS=... overrides it."""
    if chosen := os.environ.get("DOWNLOADS"):
        return Path(chosen).expanduser()
    if shutil.which("powershell.exe"):
        folder = powershell("(New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path")
        if folder:
            return linux_path(folder)
    elif shutil.which("xdg-user-dir"):
        folder = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True).stdout.strip()
        if folder and Path(folder) != Path.home():  # Which is what it says if it doesn't know.
            return Path(folder)
    return Path.home() / "Downloads"


# The downloads


def origin_record(path):
    """What Windows or the browser noted about where a file came from. WSL can't read Windows' notes itself."""
    if shutil.which("powershell.exe") and str(path).startswith("/mnt/"):
        windows = subprocess.run(["wslpath", "-w", path], capture_output=True, text=True, check=True).stdout.strip().replace("'", "''")
        return powershell(f"Get-Content -LiteralPath '{windows}' -Stream Zone.Identifier -ErrorAction SilentlyContinue")
    note = Path(f"{path}:Zone.Identifier")
    return note.read_text(encoding="utf-8", errors="replace") if note.exists() else linux.origin_record(path)


def came_from(path):
    """Where Windows or the browser says a file was downloaded from: "vimm", "elsewhere", or None if it doesn't say. Also the page's number, if known."""
    try:
        record = origin_record(path)
    except (OSError, subprocess.SubprocessError):
        return None, None
    urls = re.findall(r"^(HostUrl|ReferrerUrl)=(https?://\S+)", record, re.M)
    if not urls:
        return None, None
    # A page can link to a file on another site, so the file's own address decides if it's known.
    file_urls = [url for kind, url in urls if kind == "HostUrl"] or [url for _, url in urls]
    page = LINK.search(" ".join(url for _, url in urls))
    ours = all(f".{urllib.parse.urlsplit(url).hostname or ''}".endswith(".vimm.net") for url in file_urls)
    return "vimm" if ours else "elsewhere", page and page[1]


def is_whole(path):
    """Check that an archive has all its bytes, without needing 7-Zip. `make <folder>` checks the contents."""
    try:
        if path.suffix.lower() == ".zip":
            archive = Zip(path)
            try:
                return archive.fills_its_file()
            finally:
                archive.close()
        with open(path, "rb") as file:
            header = file.read(32)
        end = 32 + int.from_bytes(header[12:20], "little") + int.from_bytes(header[20:28], "little")
        return header.startswith(b"7z\xbc\xaf\x27\x1c") and end > 32 and path.stat().st_size == end
    except Exception:  # Still being written, or locked by the browser or a virus scanner.
        return False


def archives_in(folder):
    found = {}
    for path in folder.iterdir():
        with contextlib.suppress(OSError):
            if path.suffix.lower() in ARCHIVES and path.is_file():
                found[path] = version(path)
    return found


def move(path, folder):
    """Move a download into a console's folder, unless that would replace another file."""
    target = folder / path.name
    try:
        os.link(path, target)  # Unlike a rename, this can't replace a file.
    except FileExistsError:
        raise Keep(f"{folder.name} already has a {path.name}, so the new one stays in {path.parent}") from None
    except OSError as error:
        if error.errno not in (errno.EXDEV, errno.EPERM, errno.EOPNOTSUPP):
            raise
        checksum = sha1(read(path))  # It's on another drive.
        place(read(path), target, lambda copy: sha1(read(copy)) == checksum)
    path.unlink()


def arriving(folder):
    """The unfinished downloads and their sizes, to see whether anything is happening."""
    sizes = {}
    for path in folder.iterdir():
        with contextlib.suppress(OSError):
            if path.suffix.lower() in (".crdownload", ".part"):
                sizes[path] = path.stat().st_size
    return sizes


def confirm(question):
    return sys.stdin.isatty() and input(f"{question} [y/n] ").strip().lower() in ("y", "yes")


def typed():
    """What was typed since the last look, while waiting for a download."""
    if sys.stdin.isatty() and select.select([sys.stdin], [], [], 0)[0]:
        return sys.stdin.readline().strip().lower()
    return None


def wait(item, inbox, before, resumed):
    """Open a page and wait for its download to finish. Returns the file, or None to skip the page.

    A page that was opened by an earlier run isn't opened again if its download is still going, or has arrived by now.

    `before` holds the archives that were there already. Those only count if they arrived after the page was first opened.
    """
    ignored, unfinished, looks = set(), set(), collections.Counter()
    progress, since, asked, told, shown = arriving(inbox), time.monotonic(), time.monotonic(), None, False
    window, up, blank = None, False, 0  # The page's own window, with MINIMIZED=1, and whether it was brought up for the person.
    while True:
        unsure = False
        for path, now in archives_in(inbox).items():
            old = before.get(path) == now
            if (path, now) in ignored or old and not (item.opened and path.stat().st_mtime >= item.opened):
                continue
            source, page = came_from(path)
            if source == "elsewhere" or page and page != item.number:
                ignored.add((path, now))
            elif not is_whole(path):
                if source and path not in unfinished:
                    print(f"  {path.name} isn't complete yet. If its download failed, start it again")
                    unfinished.add(path)
            elif not source and looks[path] < PATIENCE:
                looks[path] += 1
                unsure = True
            elif page == item.number or source and not old or confirm(f"  Is {path.name} the {item.folder} game from {item.url}?"):
                if window:  # Only now: closing the browser's last window can stop a download.
                    close(window)
                return path
            else:
                print(f"  left alone: {path.name}")
                ignored.add((path, now))
        if not shown and not (resumed and (unsure or arriving(inbox))):
            window = open_page(item.url)
            shown, since = True, time.monotonic()
            continue
        if (answer := typed()) is not None:
            if answer.startswith("s"):
                return None
            old_window, window, up, told = window, open_page(item.url), False, None
            if old_window and window:
                close(old_window)
        if (now := arriving(inbox)) != progress:
            progress, since = now, time.monotonic()
        # An unanswered check for a person is waited for. Only what the add-on reports is given up on.
        if time.monotonic() - max(since, asked) >= min(30, STALLED):
            asked, said = time.monotonic(), titles(window, every=minimized())
            if window and up and "Download clicked" in said:
                minimize(window)
                up = False
            if minimized():
                if not window and "Are you human" not in said:
                    said = ""  # Those titles can be of earlier pages.
                blank = 0 if said else blank + 1
                if blank > 1 and asked - since >= STALLED:
                    raise Stuck("its window was closed, or couldn't be found")
            if not sees_titles() and not sys.stdin.isatty() and asked - since >= GIVE_UP:
                raise Stuck("nothing was downloaded for an hour")
            if not sees_titles() and asked - since >= NUDGE and (told is None or asked - told >= REMIND):
                told = asked
                notify("Is your browser waiting for you?", f"Nothing is downloading for the {item.folder} game. Look at its page.")
            if "No Download button here" in said:
                if window:
                    close(window)
                raise Stuck("the page has no Download button")
            if "Download clicked" in said and asked - since >= STALLED:
                raise Stuck("its download stopped, or never started")
            if "Are you human" in said and (told is None or asked - told >= REMIND):
                told = asked
                if window:
                    bring_up(window)
                    up = True
                notify("Are you human?", f"Vimm is asking, before the next {item.folder} game. Answer it in your browser.")
        time.sleep(PAUSE)


# The commands


def look_up(queue, root, item):
    """Find the folder for a page. Returns the page, ready to download, or None after saying what's wrong."""
    if not item.folder:
        try:
            console = ask_console(item.number)
        except OSError as error:
            print(f"  {item.url}  (can't reach the site: {getattr(error, 'reason', None) or error})")
            return None
        if console not in FOLDERS:
            print(f"  {item.url}  ({f'no folder is known for {console}' if console else 'the site names no console'}."
                  f" If the page is right, write its folder after it in {LIST}, such as: {item.url} psp)")
            return None
        new = item._replace(folder=FOLDERS[console])
        queue.change(item, new)
        item = new
    if (root / item.folder).is_dir():
        return item
    print(f"  {item.url}  (there's no {item.folder} folder here)")
    return None


def show(queue, root, text=""):
    if text.strip():
        links = len(set(LINK.findall(text)))
        added = queue.add(text)
        print(f"Added {added}." + (f" {links - added} already on the list or done." if links > added else "")
              + ("" if links else " That has no links like https://vimm.net/vault/23755."))
    for line in queue.lines():
        if isinstance(line, str) and line.strip() and not line.lstrip().startswith("#"):
            print(f"  not a Vimm page: {line}")
    ready = 0
    for item in queue.waiting():
        asks = not item.folder
        if item := look_up(queue, root, item):
            ready += 1
            print(f"  {item.folder:<6} {item.url}  {item.name}".rstrip(), flush=True)
        if asks:
            time.sleep(PAUSE)
    total = len(queue.waiting())
    print(f"{total} waiting, {len(queue.done())} done." + (" Next: make download" if ready else f" To add some: make queue URLS=\"...\", or paste them into {LIST}" if not total else ""))
    return 0


def add_names(queue, root):
    """Write each game's name after its link."""
    wanted, names = {}, {}
    for item in queue.waiting():
        if not item.name:
            asks = not item.folder
            if found := look_up(queue, root, item):
                wanted[item.number] = found.folder
            if asks:
                time.sleep(PAUSE)
    print(f"Looking for {len(wanted)} names in the site's lists. That takes up to a minute per console.", flush=True)
    problem = ""
    try:
        for number, name in find_names(wanted):
            names[number] = name
    except (Stuck, OSError) as error:
        problem = f" Stopped early: {error}."
    except KeyboardInterrupt:
        problem = " Stopped early."
    if names:
        queue.save([line._replace(name=names[line.number]) if isinstance(line, Item) and not line.name and line.number in names else line
                    for line in queue.lines()])
    nameless = sum(not item.name for item in queue.waiting())
    print(f"Added {len(names)} names to {LIST}. {nameless} without one.{problem}")
    return 1 if problem else 0


def release(name):
    """An official name without its languages and file type, which don't make it another release."""
    return re.sub(r" \([A-Z][a-z](,[A-Z][a-z])*\)|\.\w{2,4}$", "", name)


def add_page(queue, root, folder, name, number, known={}):
    """Put a page that was found on the list, unless it's been there. Returns whether it was added."""
    added = False
    if number in queue.done():
        print(f"  before   {folder}/{name}  (downloaded before. To get it again, delete its # done line in {LIST}: {PAGE}{number})")
    elif number in {item.number for item in queue.waiting()}:
        print(f"  listed   {folder}/{name}  {PAGE}{number}")
    else:
        queue.save([*queue.lines(), Item(number, folder, name=name)])
        added = True
        print(f"  added    {folder}/{name}  {PAGE}{number}", flush=True)
    there = [path.name for path in (root / folder).glob("*") if path.stem == name]
    if there:
        print(f"             {there[0]} is still in {folder}. Move it away before make {folder}, or the new one is kept beside it, unopened")
    for place in ("gb", "gbc") if folder in ("gb", "gbc") else (folder,):
        for file, row in known.get(place, {}).items():
            if file not in there and (row["page"] == number or row["official"] and release(row["official"]) == release(name)):
                print(f"             You have this game already, as {place}/{file}")
    return added


def find(queue, root, text):
    """Search the site for games by their file names, and add the pages that are certain."""
    games = [game.strip() for game in re.split(r"[;\n]", text) if game.strip()]
    if not games:
        print('Say which games, with their folder: make find GAMES="gc/Pikmin (USA); psp/Patapon (USA)"')
        return 1
    known = database.known(root)
    added = unsure = 0
    for game in games:
        folder, _, name = game.replace("\\", "/").rpartition("/")
        folder, name = folder.rpartition("/")[2], re.sub(r"\.(7z|[A-Za-z]\w{1,3})$", "", name)
        consoles = [console for console, its in FOLDERS.items() if its == folder or {its, folder} == {"gb", "gbc"}]
        if not consoles or not words(name):
            print(f"  unsure   {game}  (write its folder first, such as gc/{name or 'Pikmin (USA)'})")
            unsure += 1
            continue
        results = []
        try:
            for console in consoles:
                time.sleep(PAUSE)
                results += search(console, name.split(" (")[0])
        except (Stuck, OSError) as error:
            print(f"  Stopped at {game}: {error}. Added {added}.")
            return 1
        same = [found for found in results if is_same(name, found)]
        if len(same) != 1:
            unsure += 1
            print(f"  unsure   {folder}/{name}  ({'pick one yourself, with make queue URLS=...' if results else 'the site finds nothing by that name'})")
            for found in results[:10]:
                print(f"             {found}")
            if len(results) > 10:
                print(f"             and {len(results) - 10} more")
            continue
        added += add_page(queue, root, folder, name, same[0].number, known)
    print(f"Added {added} to {LIST}. {unsure} unsure." + (" Next: make download" if added else ""))
    return 1 if unsure else 0


def download_one(queue, root, inbox, item, filled):
    """Open one page and put its download in place. Returns whether that worked."""
    before, resumed = archives_in(inbox), bool(item.opened)
    if not resumed:
        new = item._replace(opened=int(time.time()))
        queue.change(item, new)
        item = new
    path = wait(item, inbox, before, resumed)
    if not path:
        print("  skipped. It stays on the list")
        return False
    size, landed = path.stat().st_size, path.stat().st_mtime  # After a restart, it may have landed long ago.
    seconds = max((landed if landed > item.opened else time.time()) - item.opened, 1)
    try:
        move(path, root / item.folder)
    except (Keep, OSError) as error:
        print(f"  KEEP     {path.name}  ({error})")
        return False
    queue.change(item, f"# done {datetime.datetime.now().isoformat(timespec='seconds')} {item.url} {item.folder} {path.name}")
    filled.append(item.folder)
    print(f"  moved to {item.folder}: {path.name}")
    print(f"  speed    {size / seconds / 1e6:.1f} MB/s on average", flush=True)
    note = {"page": item.number, "folder": item.folder, "file": path.name, "opened": int(item.opened),
            "seconds": round(seconds), "bytes": size}
    try:
        with open(root / HISTORY, "a", encoding="utf-8") as file:
            file.write(json.dumps(note, ensure_ascii=False) + "\n")
    except OSError as error:
        print(f"  couldn't note its speed: {error}")
    return True


def download(queue, root):
    inbox, filled, left = downloads_folder(), [], []
    if not inbox.is_dir():
        print(f"There's no {inbox} folder. Say where your browser saves files: make download DOWNLOADS=/path/to/folder")
        return 1
    if not queue.waiting():
        print("Nothing to download. To add some: make queue URLS=\"...\"")
        return 0
    print(f"Watching {inbox}. If a page asks whether you're human, answer it.\n"
          "The add-on in tools/browser then clicks Download. Without it, click that too.\nEnter opens the page again, s and Enter skips it, Ctrl+C stops.\n")
    if os.environ.get("MINIMIZED", "0") not in ("", "0"):
        print("Pages open minimized, and come up when you're needed.\n" if minimized() else
              "MINIMIZED=1 needs Windows, and the add-on in tools/browser. Pages open as usual.\n")
    try:
        tried, stuck = set(), 0
        # The list is read again each time, so links pasted into it in the meantime count too.
        while items := [item for item in queue.waiting() if item.number not in tried]:
            tried.add(items[0].number)
            item = look_up(queue, root, items[0])
            if item:
                print(f"{item.folder}  {item.url}  {item.name and item.name + '  '}({len(items) - 1} more after this)", flush=True)
            try:
                if not item or not download_one(queue, root, inbox, item, filled):
                    left.append(items[0])
                stuck = 0
            except Stuck as error:
                print(f"  {error}. It stays on the list", flush=True)
                left.append(items[0])
                stuck += 1
                notify("A download was skipped", f"{item.url}: {error}.")
            if stuck == IN_A_ROW:
                print(f"Stopped, because {IN_A_ROW} pages in a row gave no download. Is the site working in your browser?")
                notify("The downloads stopped", f"{IN_A_ROW} pages in a row gave no download. Is the site working?")
                break
    except KeyboardInterrupt:
        print("\nStopped. A download that's still going can finish: make download picks it up.")
        return 130
    finally:
        if ours := [name for name in SYSTEMS if name in filled]:
            print(f"\nNext: make status, then make {' '.join(ours)}")
        if others := sorted({*filled} - {*SYSTEMS}):
            print(f"\nNo unpacking rule yet for {', '.join(others)}. `make gaps` tells you what to add, if anything.")
    return 1 if left else 0


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("queue", help="add pages from $URLS or the command line, and show the list").add_argument("urls", nargs="*")
    commands.add_parser("find", help="search for the games in $GAMES by file name, and add the certain ones").add_argument("games", nargs="*")
    commands.add_parser("titles", help="write each game's name after its link")
    commands.add_parser("download", help="open each page, and put its download in the right folder")
    options = parser.parse_args(args)
    queue = Queue(root)
    if options.command == "queue":
        return show(queue, root, " ".join([*options.urls, os.environ.get("URLS", "")]))
    if options.command == "find":
        return find(queue, root, ";".join([*options.games, os.environ.get("GAMES", "")]))
    if options.command == "titles":
        return add_names(queue, root)
    discs.WORK.mkdir(parents=True, exist_ok=True)
    with open(discs.WORK / "downloads.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("make download is already running in another window.")
            return 1
        return download(queue, root)


if __name__ == "__main__":
    raise SystemExit(main())
