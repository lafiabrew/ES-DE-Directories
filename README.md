# ES-DE Directories (Android)
This is a collection of default <a href="https://es-de.org">ES-DE</a> ROM directories, from their Android app.

ES-DE creates its own file structure during the setup process, which makes onboarding very easy -- simply drop your ROMs into their corresponding subfolder(s) and the app does the rest.  However, this can be annoying if you have already set up your own ROM folders elsewhere, forcing you to copy/paste all of your files to match ES-DE's expected structure.

This release contains all of the ES-DE folders, so you can drop this ROMs folder into a microSD card, and then add all of your games to those corresponding subfolders.  You can then use this setup with whatever frontend you'd like -- but once you're ready to try ES-DE, everything will be organized correctly too.  _Just say no to copy/pasting!_

## Tools in this fork

Small helpers that get games ready to play, tidy their names, and copy them to an Android handheld. They run on Linux or WSL, with `make` and Python 3.11 or newer.

| You want to | Read |
|---|---|
| Get going, step by step | [The guide](docs/guide.md) |
| Know how it works, or change it | [How it works](docs/how-it-works.md) |
| Look up formats, emulators and memory cards | [What we learned](docs/notes.md) |
| Let a coding agent work on it | [AGENTS.md](AGENTS.md) |

### The short version

Put an archive in its console's folder, such as `psp`. Then, inside your ROMs folder:

```bash
make status     # what's waiting, and what would happen to it. Changes nothing
make psp        # get the PSP games ready, then delete the archives they came in
make compare    # what the handheld is missing. Changes nothing
make sync       # copy it over USB
```

New here? [Set it up](docs/guide.md#set-it-up) first.

### All commands

| Command | What it does | Changes files? |
|---|---|---|
| `make` | Lists the commands | No |
| `make queue` | Lists the [Vimm pages](docs/guide.md#download-from-a-list) you want to download, and adds the ones in `URLS="..."` | Only `downloads.txt` |
| `make titles` | Writes each game's name after its link, from Vimm's public lists | Only `downloads.txt` |
| `make download` | Opens those pages one by one, and puts each download in its console's folder | Moves the downloads |
| `make auto` | Does it all [in the background](docs/guide.md#let-it-run-by-itself): downloads the list, gets every game ready, and copies it to the handheld | **Yes** |
| `make progress`, `make stop` | Shows how far that is, or stops it | No |
| `make status` | Shows what's waiting in each folder, and what would happen to it | No |
| `make <folder>`, such as `make psp` | Gets that folder's games ready, then removes what they came in | **Yes** |
| `make names` | Shows each game's official name, going by its contents | No |
| `make rename` | Renames the games whose official name is certain, and remembers the old names | **Yes** |
| `make undo` | Lists past renames and asks which to put back. `GAME="mother 3"` shows only some games | Only the names you choose |
| `make bios` | Checks the BIOS files your games need | No |
| `make achievements` | Shows which games have achievements on RetroAchievements. Asks for your key the first time | No |
| `make compare` | Shows which ready games and BIOS files the handheld is missing | No |
| `make sync` | Copies those to the handheld over USB, and checks every copy | Adds files to the handheld |
| `make pull` | Copies games that are only on the handheld to your PC, and checks every copy | Adds games here |
| `make space` | Shows how full the handheld is, and whether the rest of your list fits. `LEAVE="xbox"` keeps something off it, `COPY="xbox"` allows it again | Only `.not-synced.txt` |
| `make saves` | Backs up the handheld's saves to a dated folder in `ROMs saves`, next to your ROMs folder | Adds a backup |
| `make restore` | Puts a backup of your saves back on the handheld. Asks which, and backs up the current ones first | **Replaces saves**, after you type `yes` |
| `make cards` | Backs up the saves on a PSP or 3DS memory card, and fetches [exported 3DS games](docs/guide.md#3ds-games) | Adds a backup, and games in `n3ds` |
| `make backup` | Copies games, BIOS files and saves to a second drive. The first time, say which: `make backup TO=/mnt/d` | Adds files there |
| `make health` | Reads every game in full, and reports any that went bad since the last check | No |
| `make playlists` | Writes an `.m3u` for each game with several discs, so you can swap them | Adds `.m3u` files |
| `make doubles` | Lists games you have in several versions, and asks which to keep | Moves the others to `ROMs originals` |
| `make plugins` | Lets some PSP games use the right stick, in PPSSPP on the handheld | Adds files to the handheld |
| `make patch` | Applies an `.ips`, `.ups` or `.bps` patch to a copy of a game | Adds the patched game |
| `make stats` | Shows what landed per hour, download speeds, what's left, and how big your library is | No |
| `make report` | Sums up what was downloaded and what needs a look. `HOURS=48` looks further back | No |
| `make startup` | Carries on with `make auto` when you log in to Windows. `OFF=1` turns it off | One file in your Windows Startup folder |
| `make doctor` | Checks that everything the tools need is in place, and says how to fix what isn't | No |
| `make gaps` | Explains what the tools can't handle yet, and how to add it | No |
| `make test` | Tests the tools in throwaway folders | No |

### Safety

- **Bring your own games.** This repo holds no games, BIOS files or saves. Git ignores everything that isn't listed in `.gitignore`, so they can't be committed by accident.
- **Nothing is removed on trust.** An original goes only after its game has been read back from disk and matches. Anything doubtful is kept and reported.
- **Never run `git clean -x`, `git clean -X` or `git stash --all` in here.** They remove ignored files, and those are your games.
- **Don't keep games in a clone of this repo.** [Set it up](docs/guide.md#set-it-up) the way the guide says.

## Instructions
- Go to the <a href="https://github.com/retrogamecorps/ES-DE-Directories/releases/latest">Releases page</a> and download the latest ROMs.zip release
- Unzip the file and place the `ROMs` folder on your microSD card
- Drop all of your ROMs into their corresponding subfolder
- Pop the card in your Android handheld and enjoy
- If and when you install <a href="https://es-de.org">ES-DE</a>, point the app to your ROMs directory, and everything should work seamlessly
- Celebrate with a snack and drink

## Potential use cases
1. You just bought a shiny new handheld and it's taking forever to ship.  While you wait, you could buy a microSD card and build out your ROMs directory so that you can have _immediate gaming nirvana_ on day one
2. Maybe you want to try another great frontend like Daijisho, Beacon, Cocoon, or Console Launcher.  Those frontends are folder agnostic, so you could use this ES-DE folder directory on them too.  Then when you're ready to use ES-DE, your ROMs will already be properly organized
3. You have an old hard drive lying around, and you want to turn it into the **ultimate ROM repository**.  You could use this ROMs folder to organize things in a way that will make it easy to drag and drop them onto a microSD card in the future.  Sync all that up with a tool like Syncthing and you basically become a superhero

## Credits
- All credit goes to the <a href="https://es-de.org">ES-DE team</a> and the wonderful frontend they've created.
