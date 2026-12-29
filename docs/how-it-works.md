# How it works

For whoever wants to trust these tools, or change them. To use them, read [the guide](guide.md). For facts about formats and emulators, read [the notes](notes.md).

Everything is plain Python with no packages to install. The [Makefile](../Makefile) only gives each command a short name.

## The path of a game

```
downloads.txt ─ vimm.py ─> psp/Game.7z ─ roms.py ─> psp/Game.chd ─ sync.py ─> /sdcard/ROMs/psp/Game.chd
                                            │                    └ library.py ─> a second drive
                                            └ archives.py opens it, discs.py shrinks it, files.py saves it
```

`auto.py` runs these same tools one after the other. It has no way of its own to handle a game.

## What each file does

| File | Job | Command |
|---|---|---|
| [systems.py](../tools/systems.py) | The table of consoles. Everything else follows from it | |
| [roms.py](../tools/roms.py) | Gets a folder's games ready | `make status`, `make psp` and so on |
| [archives.py](../tools/archives.py) | Opens `.zip` and `.7z`, and refuses any that can't be trusted | |
| [discs.py](../tools/discs.py), [isos.py](../tools/isos.py) | Shrink discs, and prove that the result holds the identical disc | |
| [files.py](../tools/files.py) | Saves and moves files without ever replacing one | |
| [names.py](../tools/names.py) | Finds official names by contents | `make names`, `make rename` |
| [bios.py](../tools/bios.py) | Checks BIOS files | `make bios` |
| [achievements.py](../tools/achievements.py) | Compares fingerprints with RetroAchievements' lists. Keeps those in `~/.cache/rom-achievements`, and the key in `~/.config/rom-tools` | `make achievements` |
| [sync.py](../tools/sync.py) | Talks to the handheld through `adb` | `make compare`, `make sync`, `make pull` |
| [saves.py](../tools/saves.py) | Backs up the handheld's saves | `make saves` |
| [restore.py](../tools/restore.py) | Puts a backup of the saves back | `make restore` |
| [cards.py](../tools/cards.py) | Reads PSP and 3DS memory cards through Windows | `make cards` |
| [space.py](../tools/space.py) | Room on the handheld, and what stays off it | `make space` |
| [plugins.py](../tools/plugins.py) | Adds PPSSPP plugins to the handheld | `make plugins` |
| [library.py](../tools/library.py) | Copies the library to a second drive, and finds damage | `make backup`, `make health` |
| [sets.py](../tools/sets.py) | Several discs, several versions | `make playlists`, `make doubles` |
| [vimm.py](../tools/vimm.py), [browser/](../tools/browser) | The download list, and the add-on that clicks Download | `make queue`, `make download` |
| [auto.py](../tools/auto.py) | All of it in the background | `make auto`, `make progress`, `make stop` |
| [stats.py](../tools/stats.py) | Reads `.downloads.jsonl`, the list and the folders | `make stats` |
| [report.py](../tools/report.py) | Reads the list and `auto.log` | `make report` |
| [startup.py](../tools/startup.py) | Writes `ROM queue.cmd` in the Windows Startup folder, which runs `auto.py hold` | `make startup` |
| [doctor.py](../tools/doctor.py) | Checks the setup | `make doctor` |
| [patch.py](../tools/patch.py) | Applies patches. `.ups` and `.bps` have checksums for the game and the result, `.ips` has none | `make patch` |
| [windows.py](../tools/windows.py) | Notifications on Windows | |
| [gaps.py](../tools/gaps.py) | Says what the tools can't do yet | `make gaps` |

## Promises, and where they're kept

| Promise | How |
|---|---|
| A half-written file never looks finished | `files.place` writes to `.roms-*.part`, flushes it to disk, reads it back, and only then gives it its real name. On the handheld, `Handheld.add` does the same with `.sync-*.part` |
| No file is replaced | On the PC the real name comes from a hard link, which fails if the name is taken. A plain rename wouldn't |
| An original goes last | `roms.remove` runs after the result was proven, and only if the original is still the same file it was at the start |
| A shrunk disc is the same disc | `discs.py` compares it with the source's checksum. A `.cue` disc is turned back into tracks and compared, layout included |
| Anything unusual stays | `Keep` is the exception for "leave this alone, and say why". `Gap` is the kind that `make gaps` lists |

This is why exFAT drives keep every original: they have no hard links.

`make backup` and `make health` share a list of checksums. If a file's checksum changed while its size and date didn't, it's reported as damaged, and it isn't copied.

## Where things are kept

| Place | What |
|---|---|
| `downloads.txt` | The download list, and what's done |
| `.checksums.json` | Checksums for `make health`, and where `make backup` goes |
| `.downloads.jsonl` | The size and duration of every download, one per line, for `make stats` |
| `.renames.jsonl` | Every `make rename`, one run per line, for `make undo`. Delete it and old names can't be put back |
| `.not-synced.txt` | What `make space LEAVE=` keeps off the handheld |
| `../ROMs originals` | Originals that were moved instead of deleted |
| `../ROMs saves` | Dated backups of the handheld's saves |
| `/var/tmp/rom-tools` | Work in progress, locks and `auto.log`. On the Linux drive, because `chdman` is about ten times slower on the Windows one |
| `~/.cache/rom-names` | Downloaded lists of names |

The two folders beside yours are named after it, so a folder called `Games` gets `Games saves`. None of this is in git.

## The download list

`downloads.txt` is meant to be edited by hand, also while it's being used. Every change reads it again first.

```
https://vimm.net/vault/7959                                  waiting
https://vimm.net/vault/7959 ps2                              waiting, console known
https://vimm.net/vault/7959 ps2 opened 2026-12-28T18:57:24   its page was opened
# done 2026-12-28T19:12:40 https://vimm.net/vault/7959 ps2 Game (USA).7z
```

- **The add-on and `vimm.py` only share two things.** `vimm.py` puts `#rom-queue` after the address, and the add-on answers in the tab's title.
- **The check for a person is left to the person.** Neither part reads, solves or skips it. Pages are opened one at a time.
- **A download is matched by Windows' own note** of where a file came from, the `Zone.Identifier` stream. WSL can't read it, so PowerShell does.
- **Limits:** a clicked download that stands still for 10 minutes is skipped, and three failures in a row stop the queue.

## The background job

`make auto` holds a lock with its process number in it, so there's only ever one. It looks at the folders every 30 seconds, and tries again after 10 minutes if something failed, such as an unplugged handheld. `make stop` interrupts the tools it started and waits for them.

A tool that's already running keeps the code it started with. The background job starts most tools anew each time, so those pick up a change at once. `auto.py` and `vimm.py` need a `make stop` and `make auto`.

## Add a console

1. Put a game in its folder, and run `make gaps`. It prints what's inside, and which types ES-DE opens there.
2. Add a row to `SYSTEMS` in [systems.py](../tools/systems.py):

   ```python
   "snes": System((".sfc", ".smc"), ("no-intro/Nintendo - Super Nintendo Entertainment System.dat",)),
   ```

   For discs, `chd` is the `chdman` command, `rvz` is for GameCube and Wii, `trim` leaves out extra data after the disc's end, and `cds` is for a DVD console that also had CDs. The Makefile picks the new folder up by itself.
3. Add a test, run `make test`, and try it on a copy.
4. Play the result on the handheld before you trust it with more games.

**Never add `bios` or an arcade folder.** Emulators load those archives as they are.

## Tests

`make test` runs everything in throwaway folders. The handheld, the browser and the internet are pretend, while `chdman`, 7-Zip and `dolphin-tool` are the real ones. Tests for a program you don't have are skipped, so look at the number of skipped tests.

GitHub runs the same tests on every push, from `.github/workflows/test.yml`. In a fork, Actions has to be turned on once.

`test_docs.py` checks that the docs only name commands that exist, that the README lists every command, and that links between the docs lead somewhere.

## What isn't proven yet

- Saturn, Sega CD, Dreamcast, GameCube and Wii discs, and PS2 games from a CD, haven't been played on the handheld after shrinking. Most of these were only tried with small made-up discs.
- `make backup`, `make health` and `make doubles` have only run on test files.
- `make restore` and `make startup` have only run in tests.
- No 3DS game has been exported, fetched and played yet.
