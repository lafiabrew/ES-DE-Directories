# How it works

For whoever wants to trust these tools, or change them. To use them, read [the guide](guide.md). For facts about formats and emulators, read [the notes](notes.md).

**To decide whether to trust them:** [The path of a game](#the-path-of-a-game) · [What happens to an original](#what-happens-to-an-original) · [How a disc is proven](#how-a-disc-is-proven) · [Promises](#promises-and-where-theyre-kept) · [Known limits](#known-limits) · [What isn't proven yet](#what-isnt-proven-yet)

**To change them:** [What each file does](#what-each-file-does) · [Where things are kept](#where-things-are-kept) · [The background job](#the-background-job) · [Add a console](#add-a-console) · [Tests](#tests)

Everything is plain Python with no packages to install. The one exception is the fighter for `make budokai`, which needs Go. The one program it fetches by itself is RAHasher, for `make achievements`, with a fixed checksum. The [Makefile](../Makefile) only gives each command a short name.

## The path of a game

```mermaid
flowchart LR
    list["downloads.txt"] -->|vimm.py| archive["psp/Game.7z"]
    archive -->|roms.py| game["psp/Game.chd"]
    game -->|sync.py| device["/sdcard/ROMs/psp/Game.chd"]
    game -->|library.py| second["A second drive"]
    archives["archives.py<br/>opens it"] -.-> archive
    discs["discs.py shrinks it<br/>files.py saves it"] -.-> game
```

`auto.py` runs these same tools one after the other. It has no way of its own to handle a game.

## What happens to an original

```mermaid
flowchart TD
    original["An archive or .iso"] --> safe{"Can it be read,<br/>and is it a known<br/>kind of file?"}
    safe -->|No| keep["<b>Kept</b> where it is,<br/>with the reason"]
    safe -->|Yes| proof{"Is the result<br/>proven?"}
    proof -->|No| keep
    proof -->|Yes| extra{"Was it a loose .iso,<br/>or is there more<br/>in it than the game?"}
    extra -->|Yes| aside["<b>Moved</b> to ROMs originals"]
    extra -->|No| gone["<b>Deleted</b>"]
```

"More than the game" means a file in the archive that isn't text or a picture, such as a save or an `.sbi`, or data after the disc's end.

## How a disc is proven

| Source | Proof |
|---|---|
| A cartridge, `.wua` or Xbox `.iso` | The unpacked file is read back and compared |
| `.iso` to `.chd` | The raw SHA-1 in the `.chd` header equals the disc's, and `chdman verify` agrees with that header |
| `.cue` to `.chd` | `chdman extractcd` turns it back into tracks, and those are compared |
| `.iso` to `.rvz` | `dolphin-tool verify` gives the same SHA-1 as the disc |
| `.ciso` in an archive, to `.rvz` | `nodtool` rebuilds the full disc, and its SHA-1 has to be on the Redump list. Then it's the same as for an `.iso` |

**For a `.cue`, the disc's data is proven, but not every line of the sheet:**

| | |
|---|---|
| Compared | Each track's type, `INDEX 00` and `INDEX 01`, and all track data |
| Ignored, and not in the result | `FLAGS`, `CATALOG`, `ISRC`, `REM`, titles and names |
| Refused, so the archive stays | `PREGAP`, `INDEX 02` and up, 2048-byte tracks, `.wav` tracks |

**If you collect exact Redump sets, keep your own copy of the `.cue`.** The archive it came in is deleted. Subchannel data isn't read: an `.sbi`, which some protected European PSX games need, moves to `ROMs originals` with its archive, and `make sync` doesn't copy it.

## What each file does

| File | Job | Command |
|---|---|---|
| [systems.py](../tools/systems.py) | The table of consoles. Achievements, playlists and Vimm's folders have small tables of their own | |
| [roms.py](../tools/roms.py) | Gets a folder's games ready | `make status`, `make psp` and so on |
| [archives.py](../tools/archives.py) | Opens `.zip` and `.7z`, and refuses any that can't be trusted | |
| [discs.py](../tools/discs.py), [isos.py](../tools/isos.py) | Shrink discs, and prove that the result holds the identical disc | |
| [nod.py](../tools/nod.py) | Turns a GameCube or Wii `.ciso` back into the full disc | |
| [files.py](../tools/files.py) | Saves and moves files without ever replacing one | |
| [names.py](../tools/names.py) | Finds official names by contents | `make names`, `make rename` |
| [originals.py](../tools/originals.py) | Proves which originals a finished game holds completely, and deletes the ones you choose | `make originals` |
| [apps.py](../tools/apps.py) | Compares the emulators on the handheld with the consoles here | `make apps` |
| [bios.py](../tools/bios.py) | Checks BIOS files | `make bios` |
| [achievements.py](../tools/achievements.py) | Compares fingerprints with RetroAchievements' lists. Keeps those in `~/.cache/rom-achievements`, and the key and username in `~/.config/rom-tools` | `make achievements` |
| [sync.py](../tools/sync.py) | Talks to the handheld through `adb` | `make compare`, `make sync`, `make pull` |
| [saves.py](../tools/saves.py) | Backs up the handheld's saves | `make saves` |
| [restore.py](../tools/restore.py) | Puts a backup of the saves back | `make restore` |
| [cards.py](../tools/cards.py) | Reads PSP and 3DS memory cards through Windows | `make cards` |
| [space.py](../tools/space.py) | Room on the handheld, and what stays off it | `make space` |
| [plugins.py](../tools/plugins.py) | Adds PPSSPP plugins to the handheld | `make plugins` |
| [budokai.py](../tools/budokai.py), [fighter/](../tools/fighter) | Goes through the menus of Dragon Ball Z: Budokai, and fights. The fighter is written in Go, because it runs on the handheld | `make budokai` |
| [library.py](../tools/library.py) | Copies the library to a second drive, and finds damage | `make backup`, `make health` |
| [sets.py](../tools/sets.py) | Several discs, several versions | `make playlists`, `make doubles` |
| [vimm.py](../tools/vimm.py), [browser/](../tools/browser) | The download list, and the add-on that clicks Download | `make queue`, `make download` |
| [auto.py](../tools/auto.py) | All of it in the background | `make auto`, `make progress`, `make stop` |
| [games.py](../tools/games.py), [database.py](../tools/database.py) | Keep `.games.db`, from the list, the logs and the games themselves | `make games` |
| [stats.py](../tools/stats.py) | Reads `.downloads.jsonl`, the list and the folders | `make stats` |
| [report.py](../tools/report.py) | Reads the list and `auto.log` | `make report` |
| [startup.py](../tools/startup.py) | Writes `ROM queue.cmd` in the Windows Startup folder, which runs `auto.py hold` | `make startup` |
| [doctor.py](../tools/doctor.py) | Checks the setup | `make doctor` |
| [patch.py](../tools/patch.py) | Applies patches. `.ups` and `.bps` have checksums for the game and the result, `.ips` has none | `make patch` |
| [wanted.py](../tools/wanted.py) | Matches your Want to Play list with Vimm's pages, by the releases RetroAchievements lists | `make wanted` |
| [programs.py](../tools/programs.py) | Knows what each program's package is called, and installs the missing ones after asking | `make setup` |
| [windows.py](../tools/windows.py) | Notifications and browser windows on Windows | |
| [linux.py](../tools/linux.py) | Finds the browser on Linux, and reads where a download came from in its history | |
| [gaps.py](../tools/gaps.py) | Says what the tools can't do yet | `make gaps` |

## Promises, and where they're kept

| Promise | How |
|---|---|
| A half-written file never looks finished | `files.place` writes to `.roms-*.part`, flushes it to disk, reads it back, and only then gives it its real name. The reading may come from memory, so it proves the copy, not the drive: `make health` does that later. On the handheld, `Handheld.add` also uses a temporary name, `.sync-*.part`, and compares checksums, without a flush |
| No file is replaced | On the PC the real name comes from a hard link, which fails if the name is taken. A plain rename wouldn't. `make rename`, `make undo` and the handheld look first and then rename, which leaves a tiny gap. `make restore` is the one that does replace files, after a backup and your `yes` |
| An original goes last | `roms.remove` runs after the result was proven, and only if the original is still the same file it was at the start |
| A shrunk disc is the same disc | `discs.py` compares it with the source's checksum. [See how](#how-a-disc-is-proven) |
| Anything unusual stays | `Keep` is the exception for "leave this alone, and say why". `Gap` is the kind that `make gaps` lists |

**This is why exFAT doesn't work:** it has no hard links, so a finished game can't get its name. `files.check_drive` tries a hard link first, so `make <folder>`, `make backup`, `make pull` and `make cards` stop before they do the work, and `make doctor` tells you too. We tried this by making hard links fail, not on a real exFAT drive.

## Known limits

- **Only the folders in `SYSTEMS` count**, and only the files directly in them. `make sync` and `make backup` name other folders that have games. `make health` skips them without a word, and none of them mention files in subfolders of the ones they do know.
- **`make doctor` compares a backup by names and sizes**, which is quick. Only `make health` reads the files.
- **`make health` recognises a renamed file by its folder, size and date**, down to the nanosecond, and only if a single file fits. Otherwise it counts as new. `make backup` copies a renamed game again under its new name.
- **An unfinished `make health` carries on for a week.** After that, or with another backup drive, it starts over, so that no result is older than that.
- **`make saves` looks in [fixed folders](consoles.md#saves).** It names each emulator it knows and found nothing for. It can't tell when an app has some saves there and others elsewhere, or when the emulator isn't in its list.
- **On plain Linux, downloads are recognised by the browser's history.** That works for Edge, Chrome, Chromium and Brave, and was only tried with made-up histories. The tools can't see what a page says there, so `make auto` goes on to the next page after an hour without progress, even if a check for a person is waiting.
- **`make sync` writes to one place at a time**: `/sdcard/ROMs`, or the `ROMs` folder on the microSD card you chose. The card was only tried with a pretend handheld in the tests. `make saves` doesn't copy from it, but says so if there are saves beside the games.
- **A CD's name goes by one track.** The lists have one track of each disc, so `make names` doesn't check the others. If several games share that track, it says so and renames nothing.
- **`make originals` only offers a loose `.iso`** whose whole checksum is the one inside a finished game. A GameCube or Wii game is found by its name, so it's kept if you renamed the game since. Everything else stays, with the reason.
- **Work in progress needs room on the Linux drive:** for a disc in an archive, about the unpacked disc plus the result. A `.cue` needs the disc a second time, and a `.ciso` needs the full disc as well.

`make backup` and `make health` share a list of checksums. If a file's checksum changed while its size and date didn't, it's reported as damaged, and it isn't copied.

## Where things are kept

| Place | What |
|---|---|
| `downloads.txt` | The download list, and what's done |
| `.checksums.json` | Checksums for `make health`, and where `make backup` goes |
| `.games.db` | What `make games` knows about each game. See [the database](#the-games-database) |
| `.downloads.jsonl` | The size and duration of every download, one per line, for `make stats` |
| `.handheld-folder.txt` | The microSD card you chose with `make sync CARD=1`. Without it, built-in storage is used |
| `.renames.jsonl` | Every `make rename`, one run per line, for `make undo`. Delete it and old names can't be put back |
| `.not-synced.txt` | What `make space LEAVE=` keeps off the handheld |
| `../ROMs originals` | Originals that were moved instead of deleted |
| `../ROMs saves` | Dated backups of the handheld's saves |
| `/var/tmp/rom-tools` | Work in progress, locks and `auto.log`. On the Linux drive, because `chdman` is about ten times slower on the Windows one |
| `~/.cache/rom-names` | Downloaded lists of names |
| `~/.cache/rom-nodtool` | The downloaded `nodtool`, for `.ciso` discs |

The two folders beside yours are named after it, so a folder called `Games` gets `Games saves`. None of this is in git.

## The games database

`.games.db` is an SQLite file that any SQLite program can open. **It only holds notes.** If you delete it, `make games`, `make names` and `make achievements` fill it again. Only two things are lost: when each game was first seen or went missing, and the page of a game you renamed by hand.

```mermaid
flowchart LR
    list["<b>downloads.txt</b><br/>page and date"] --> db[("<b>.games.db</b>")]
    log["<b>.downloads.jsonl</b><br/>size and duration"] --> db
    health["<b>make games HASH=1</b><br/><b>make health</b><br/>checksum"] --> db
    names["<b>make names</b><br/>official name"] --> db
    ra["<b>make achievements</b><br/>set and points"] --> db
```

- **The view `games` has everything together**, such as `SELECT name, url, downloaded FROM games WHERE system = 'ps2'`.
- **The checksum is of the file you have**, such as a `.chd`. It isn't the disc's checksum in the official lists.
- **The page goes by the name**, because the archive is gone once a game is ready. It follows `make rename`, and any rename after the first `make games`. If two pages fit, it stays unknown.
- **New contents clear what was known.** If a file's size or date changes, its checksum, official name, achievements and page are emptied, unless a newer download explains it.
- **`make names` and `make achievements` only add to games that are in the database already.** Run `make games` first, and after adding games. They tell you if any were left out.
- **`make wanted` and `make find` use it to spot games you have under another name.** They only trust a row if the file's size and date are still the same.
- **Your RetroAchievements key isn't in it.** That stays in `~/.config/rom-tools`, where only you can read it.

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

```mermaid
flowchart TD
    start["make auto"] --> saves["Back up the saves"]
    saves --> look["Look at the folders"]
    downloads["Downloads arrive<br/>one at a time"] --> look
    look -->|"a game is waiting"| ready["Get it ready<br/>and write playlists"]
    ready --> sync["Copy to the handheld"]
    sync --> more{"More to come?"}
    more -->|"Yes, look again<br/>in 30 seconds"| look
    more -->|No| finish["Tell you it's done"]
```

`make auto` holds a lock with its process number in it, so there's only ever one. It looks at the folders every 30 seconds, and tries again after 10 minutes if something failed, such as an unplugged handheld. `make stop` interrupts the tools it started and waits for them, for up to a minute. Once the list is finished, it tries the handheld one last time and ends.

**Not everything has a lock:**

| Commands | Two at once? |
|---|---|
| `make auto` | Refused |
| `make <folder>` | Refused, also while `make auto` is getting a game ready |
| `make download` | Refused, also while `make auto` downloads |
| `make pull` | Refused |
| `make sync`, `make plugins` | Refused, also together, and while `make auto` is copying. `make auto` waits for its turn instead, for up to an hour |
| `make backup`, `make health` | Refused, also together, because both rewrite `.checksums.json` |
| `make restore`, `make saves` | **Not guarded** |

The locks of `make pull`, `make backup` and `make health` are in the ROMs folder. The others are in `/var/tmp/rom-tools`, which a scratch copy of the tools shares. So `make stop` in a copy stops the real job.

A tool that's already running keeps the code it started with. The background job starts most tools anew each time, so those pick up a change at once. `auto.py`, `vimm.py` and a new row in `systems.py` need a `make stop` and `make auto`.

## Add a console

1. Put a game in its folder, and run `make gaps`. It prints what's inside, and which types ES-DE opens there.
2. Add a row to `SYSTEMS` in [systems.py](../tools/systems.py):

   ```python
   "pcengine": System((".pce",), ("no-intro/NEC - PC Engine - TurboGrafx 16.dat",)),
   ```

   For discs, `chd` is the `chdman` command, `rvz` is for GameCube and Wii, `trim` leaves out extra data after the disc's end, and `cds` is for a DVD console that also had CDs. The Makefile picks the new folder up by itself. If they apply, also add the console to `CONSOLES` in `achievements.py`, `PLAYLISTS` in `sets.py` and `FOLDERS` in `vimm.py`. Many cartridge files have a header or another byte order, and need a reader in `names.py` before their names match.
3. Add a test, run `make test`, and try it on a copy.
4. Play the result on the handheld before you trust it with more games.

**Never add `bios` or an arcade folder.** Emulators load those archives as they are.

## Tests

`make test` runs everything in throwaway folders. The handheld, the browser and the internet are pretend, while `chdman`, 7-Zip and `dolphin-tool` are the real ones. Tests for a program you don't have are skipped, so look at the number of skipped tests. GitHub doesn't install `dolphin-tool`, so the real `.rvz` test is always skipped there.

GitHub runs the same tests on every push, from `.github/workflows/test.yml`. In a fork, Actions has to be turned on once.

`test_docs.py` checks that the docs only name commands that exist, that the README lists every command, and that links between the docs lead somewhere.

## What isn't proven yet

- Several consoles haven't been played on the handheld after shrinking. [The table](consoles.md#which-app-plays-it) says which. Most of them were only tried with small made-up discs.
- `make backup`, `make health` and `make doubles` have only run on test files.
- `make restore` and `make startup` have only run in tests.
- Real exFAT drives, and `chdman` versions other than the one we use, haven't been tried.
- No 3DS game has been exported, fetched and played yet.
