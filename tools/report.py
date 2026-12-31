"""Sum up what the download queue did, and what needs a look. Changes nothing.

Run it through the Makefile: `make report`, or `make report HOURS=48`.
"""

import argparse
import collections
import datetime
import re

import auto
import vimm
from roms import count, waiting_in
from systems import ROOT, SYSTEMS

DONE = re.compile(r"^# done (\S+) (\S+) (\S+) (.+)$", re.M)
TROUBLE = re.compile(r"KEEP|PROBLEM|skipped|stays on the list|NOT BACKED UP|gave no download|\d+ failed|NO SAVES FOUND|UNSURE|Nothing was changed: |Something else is copying|Couldn't look in")


def downloaded(root, since):
    """Returns {folder: names}, for what finished since then. The oldest lines only have a date, which counts as midnight."""
    path, found = root / vimm.LIST, collections.defaultdict(list)
    for stamp, _, folder, name in DONE.findall(path.read_text(encoding="utf-8") if path.exists() else ""):
        if datetime.datetime.fromisoformat(stamp) >= since:
            found[folder].append(name)
    return found


def troubles(log, finished):
    """The lines that need a look, each with its page. Pages that worked later are left out."""
    page, found = "", []
    for line in log.splitlines():
        if match := re.match(r"\S+  (https://\S+)", line):
            page = match[1]
        elif TROUBLE.search(line):
            about_page = "on the list" in line
            if not (about_page and page in finished):
                found.append(f"{page}: {line.strip()}" if about_page and page else line.strip())
    return [*dict.fromkeys(found)]


def show(root, hours, now):
    done = downloaded(root, now - datetime.timedelta(hours=hours))
    print(f"Downloaded in the last {hours:g} hours: {count(sum(map(len, done.values())), 'game')}")
    for folder, names in sorted(done.items()):
        print(f"  {folder}: {len(names)}")
        for name in names:
            print(f"    {name}")
    for name, system in SYSTEMS.items():
        if (root / name).is_dir() and (files := waiting_in(root / name, system)):
            print(f"Not ready yet in {name}: {', '.join(path.name for path in files)}")
    log = auto.log_path()
    text = (root / vimm.LIST).read_text(encoding="utf-8") if (root / vimm.LIST).exists() else ""
    found = troubles(log.read_text(errors="replace"), {url for _, url, _, _ in DONE.findall(text)}) if log.exists() else []
    print("\nWorth a look, since make auto last started:" if found else "\nNo problems in the log since make auto last started.")
    for line in found:
        print(f"  {line}")
    print(f"\n{count(len(vimm.Queue(root).waiting()), 'page')} still on the list. make compare shows what the handheld is missing.")
    return 0


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", default="")
    options = parser.parse_args(args)
    try:
        hours = float(options.hours or 24)
        return show(root, hours, datetime.datetime.now())
    except (ValueError, OverflowError):
        print("HOURS has to be a number: make report HOURS=48")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
