"""Do everything in the background: download the list, get each game ready, and copy it to the handheld.

`make auto` starts it, `make progress` shows how far it is, and `make stop` stops it.
"""

import argparse
import contextlib
import datetime
import fcntl
import os
import re
import signal
import statistics
import subprocess
import sys
import time
from pathlib import Path

import discs
import vimm
from roms import count, waiting_in
from sync import ready_games
from systems import ROOT, SYSTEMS
from windows import notify

LOOK = 30  # Seconds between looks at the folders.
AGAIN = 600  # Seconds before trying again when something failed, such as an unplugged handheld.
TOOLS = Path(__file__).resolve().parent


def log_path():
    return discs.WORK / "auto.log"


@contextlib.contextmanager
def lock():
    """Hold the lock, which has our process number in it. Gives None if another run has it."""
    discs.WORK.mkdir(parents=True, exist_ok=True)
    with open(discs.WORK / "auto.lock", "a+") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
            return
        file.truncate(0)
        file.write(str(os.getpid()))
        file.flush()
        yield file
        file.truncate(0)


def running():
    """The process number of the run that's going, or None."""
    with lock() as mine:
        return None if mine else int((discs.WORK / "auto.lock").read_text() or 0)


class Jobs:
    """The tools this runs, so that stopping can stop them too."""

    def __init__(self):
        self.all = []

    def start(self, *command):
        job = subprocess.Popen([sys.executable, "-B", TOOLS / command[0], *command[1:]], stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONUNBUFFERED": "1"})
        self.all.append(job)
        return job

    def run(self, *command):
        return self.start(*command).wait() == 0

    def stop(self):
        for job in self.all:
            if job.poll() is None:
                job.send_signal(signal.SIGINT)
        for job in self.all:
            job.wait()


def work(root, jobs):
    folders = [name for name in SYSTEMS if (root / name).is_dir()]

    def waiting():
        return {(name, path.name) for name in folders for path in waiting_in(root / name, SYSTEMS[name])}

    def ready():
        return {(name, path.name) for name in folders for path in ready_games(name, root)}

    jobs.run("saves.py")
    downloads = jobs.start("vimm.py", "download") if vimm.Queue(root).waiting() else None
    seen, shrink_again, synced, sync_again = None, 0, None, 0
    while True:
        going = downloads and downloads.poll() is None
        now = waiting()
        if now and (now != seen or time.monotonic() >= shrink_again):
            print(f"--- {datetime.datetime.now():%Y-%m-%d %H:%M}", flush=True)
            results = [jobs.run("roms.py", "ready", name) for name in sorted({name for name, _ in now})]
            jobs.run("sets.py", "playlists")
            seen, shrink_again = waiting(), time.monotonic() + (AGAIN if not all(results) else 10**9)
        games = ready()
        if games != synced and (time.monotonic() >= sync_again or not going):
            if jobs.run("sync.py", "sync", "--wait"):
                synced = games
            sync_again = time.monotonic() + AGAIN
        if not going and waiting() <= (seen or set()):
            break
        time.sleep(LOOK)
    left = len(vimm.Queue(root).waiting())
    summary = (f"{count(left, 'page')} still on the list. " if left else "Every download is done. ") + (
        f"{count(len(waiting()), 'file')} couldn't be shrunk. " if waiting() else "") + (
        "The handheld has everything." if synced == ready() else "Plug in the handheld and run make sync.")
    print(summary)
    notify("ROM queue finished", summary)


def run(root):
    with lock() as mine:
        if not mine:
            print("make auto is already running. make progress shows how far it is.")
            return 1
        jobs = Jobs()
        signal.signal(signal.SIGINT, signal.default_int_handler)
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        try:
            work(root, jobs)
        except KeyboardInterrupt:
            print("Stopping.", flush=True)
            jobs.stop()
            return 130
    return 0


def start():
    if running():
        print("It's already running. make progress shows how far it is.")
        return 0
    with open(log_path(), "w") as log:
        subprocess.Popen([sys.executable, "-B", __file__, "run"], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                         env={**os.environ, "PYTHONUNBUFFERED": "1"})
    print("Started in the background. You'll get a notification when it needs you, and when it's done.\n"
          f"  make progress  shows how far it is\n  make stop      stops it\n  The details are in {log_path()}")
    return 0


def hold(root):
    """Start it, and stay until it's done. For `make startup`."""
    if not vimm.Queue(root).waiting():
        return 0
    start()
    time.sleep(10)  # It needs a moment to take the lock.
    while running():
        time.sleep(LOOK)
    return 0


def stop():
    process = running()
    if not process:
        print("It isn't running.")
        return 0
    os.kill(process, signal.SIGTERM)
    for _ in range(60):
        if not running():
            print("Stopped. A download that's going can finish in the browser, and make auto carries on from there.")
            return 0
        time.sleep(1)
    print("It's finishing the file it's working on, and stops after that.")
    return 0


def landed(root):
    """When each download finished, going by the list. The oldest lines only have a date, so they're left out."""
    text = (root / vimm.LIST).read_text(encoding="utf-8") if (root / vimm.LIST).exists() else ""
    return [datetime.datetime.fromisoformat(stamp) for stamp in re.findall(r"^# done (\S+T\S+)", text, re.M)]


def pace(root):
    """Seconds between the latest downloads, or None if there are too few to tell."""
    times = landed(root)[-11:]
    gaps = [(later - earlier).total_seconds() for earlier, later in zip(times, times[1:])]
    return statistics.median(gaps) if len(gaps) >= 2 else None


def show_progress(root):
    queue, now_is = vimm.Queue(root), datetime.datetime.now()
    left, inbox = queue.waiting(), vimm.downloads_folder()
    print(f"{now_is:%a %Y-%m-%d %H:%M}  {'Running' if running() else 'Not running'}. {len(queue.done())} downloaded, {len(left)} to go.")
    if times := landed(root):
        recent = [sum(now_is - time <= datetime.timedelta(hours=hours) for time in times) for hours in (1, 6, 24)]
        print("  landed       {} in the last hour, {} in the last 6 hours, {} in the last 24".format(*recent))
    before = vimm.arriving(inbox) if inbox.is_dir() else {}
    if before:
        time.sleep(5)
        now = vimm.arriving(inbox)
        speed = max(sum(now.values()) - sum(before.values()), 0) / 5
        name = max(left, key=lambda item: item.opened).name if left else ""
        print(f"  downloading  {name and name + ', '}{sum(now.values()) / 1e6:,.0f} MB so far, at {speed / 1e6:.1f} MB/s")
    if "Are you human" in vimm.titles(every=True):
        print("  WAITING FOR YOU: answer the check in your browser")
    for name in SYSTEMS:
        if (root / name).is_dir() and (files := waiting_in(root / name, SYSTEMS[name])):
            print(f"  to shrink    {name}: {', '.join(path.name for path in files[:3])}" + (f" and {len(files) - 3} more" if len(files) > 3 else ""))
    if left:
        each = pace(root)
        print(f"  finished     in about {each * len(left) / 3600:.0f} hours, around {now_is + datetime.timedelta(seconds=each * len(left)):%a %H:%M}, at {each / 60:.0f} minutes a game" if each
              else "  finished     can't tell yet. It takes three downloads to know the pace")
    if running() and log_path().exists():
        lines = [line for line in log_path().read_text(errors="replace").splitlines() if line.strip()]
        print("Latest:\n" + "\n".join(f"  {line.strip()}" for line in lines[-3:]))
    return 0


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start", "run", "hold", "stop", "progress"))
    command = parser.parse_args(args).command
    return {"start": start, "stop": stop, "run": lambda: run(root), "hold": lambda: hold(root), "progress": lambda: show_progress(root)}[command]()


if __name__ == "__main__":
    raise SystemExit(main())
