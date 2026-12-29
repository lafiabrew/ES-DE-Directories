"""Show how the downloads are going over time, and how big your library is. Changes nothing.

Every finished download is noted in .downloads.jsonl, with its size and how long it took.
"""

import collections
import datetime
import json
import re
import statistics

import vimm
from roms import count
from systems import ROOT, SYSTEMS


def history(root):
    """What was noted about each download. A line that was cut off is left out."""
    path, found = root / vimm.HISTORY, []
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        try:
            game = json.loads(line)
            found.append({**game, "speed": game["bytes"] / game["seconds"] / 1e6, "hour": datetime.datetime.fromtimestamp(game["opened"]).hour})
        except (ValueError, KeyError, TypeError, ZeroDivisionError):
            continue
    return found


def table(title, games, key, label):
    groups = collections.defaultdict(list)
    for game in games:
        groups[game[key]].append(game["speed"])
    print(f"\n{title}")
    for name, speeds in sorted(groups.items()):
        usual = statistics.median(speeds)
        print(f"  {label(name):<16} {usual:5.1f} MB/s  {'#' * round(usual * 2):<24} {count(len(speeds), 'game')}")


def show_downloads(games, left):
    if not games:
        print("No downloads measured yet. Each one is noted when it lands.")
        return
    size, seconds = sum(game["bytes"] for game in games), sum(game["seconds"] for game in games)
    speeds = [game["speed"] for game in games]
    print(f"Measured: {count(len(games), 'download')}, {size / 1e9:.1f} GB, {size / seconds / 1e6:.1f} MB/s overall")
    print(f"  slowest {min(speeds):.1f}, usual {statistics.median(speeds):.1f}, fastest {max(speeds):.1f} MB/s")
    table("Usual speed by hour it started", games, "hour", lambda hour: f"{hour:02}:00")
    if left:
        rest = len(left) * size / len(games)
        print(f"\nLeft: {count(len(left), 'game')}, about {rest / 1e9:.0f} GB going by the ones measured. "
              f"That's about {rest / (size / seconds) / 3600:.0f} hours of downloading.")


def show_hours(games, now):
    """What landed in each of the last 24 hours."""
    hours = collections.defaultdict(list)
    for game in games:
        done = datetime.datetime.fromtimestamp(game["opened"] + game["seconds"])
        if now - done <= datetime.timedelta(hours=24):
            hours[f"{done:%a %Y-%m-%d %H}:00"].append(game["bytes"] / 1e9)
    if hours:
        print("\nLanded per hour, over the last 24 hours")
        for hour, sizes in sorted(hours.items(), key=lambda pair: pair[0][4:]):
            print(f"  {hour}  {count(len(sizes), 'game'):>8}  {sum(sizes):6.1f} GB")


def show_days(root):
    path = root / vimm.LIST
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if days := collections.Counter(re.findall(r"^# done (\d{4}-\d\d-\d\d)", text, re.M)):
        print("\nGames downloaded per day")
        for day, number in sorted(days.items())[-14:]:
            print(f"  {day}  {number}")


def show_library(root):
    print("\nYour library on this PC")
    total = 0
    for name, system in SYSTEMS.items():
        folder = root / name
        sizes = [path.stat().st_size for path in folder.iterdir() if path.is_file() and path.name.lower().endswith(system.games)] if folder.is_dir() else []
        if sizes:
            total += sum(sizes)
            print(f"  {name:<10} {len(sizes):4} files  {sum(sizes) / 1e9:7.1f} GB")
    print(f"  {'total':<22}{total / 1e9:7.1f} GB")


def main(root=ROOT):
    games = history(root)
    show_downloads(games, vimm.Queue(root).waiting())
    show_hours(games, datetime.datetime.now())
    show_days(root)
    show_library(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
