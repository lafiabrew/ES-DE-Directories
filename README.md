# ES-DE Directories (Android)
This is a collection of default <a href="https://es-de.org">ES-DE</a> ROM directories, from their Android app.

ES-DE creates its own file structure during the setup process, which makes onboarding very easy -- simply drop your ROMs into their corresponding subfolder(s) and the app does the rest.  However, this can be annoying if you have already set up your own ROM folders elsewhere, forcing you to copy/paste all of your files to match ES-DE's expected structure.

This release contains all of the ES-DE folders, so you can drop this ROMs folder into a microSD card, and then add all of your games to those corresponding subfolders.  You can then use this setup with whatever frontend you'd like -- but once you're ready to try ES-DE, everything will be organized correctly too.  _Just say no to copy/pasting!_

## Tools in this fork

Small helpers that get games ready to play, tidy their names, and copy them to an Android handheld. They run on Linux or WSL, with `make` and Python 3.11 or newer.

```
make status  ->  make psp       ->  make names      ->  make compare   ->  make sync
what's waiting   gets it ready      official names      what's missing     onto the handheld
```

| Command | What it does | Changes files? |
|---|---|---|
| `make` | Lists the commands | No |
| `make status` | Shows what's waiting in each folder, and what would happen to it | No |
| `make gba`, `gbc`, `ps2`, `psp`, `psx`, `wiiu` or `xbox` | Gets that folder's games ready, then removes what they came in | **Yes** |
| `make names` | Shows each game's official name, going by its contents | No |
| `make rename` | Renames the games whose official name is certain, after writing an undo script | **Yes** |
| `make bios` | Checks the BIOS files your games need | No |
| `make compare` | Shows which ready games and BIOS files the handheld is missing | No |
| `make sync` | Copies those to the handheld over USB, and checks every copy | Adds files to the handheld |
| `make plugins` | Lets some PSP games use the right stick, in PPSSPP on the handheld | Adds files to the handheld |
| `make gaps` | Explains what the tools can't handle yet, and how to add it | No |
| `make test` | Tests the tools in throwaway folders | No |

### What each folder gets

| Folder | Takes | Leaves | What happens to the original |
|---|---|---|---|
| `gba`, `gbc` | `.zip`, `.7z` | The game | **Deleted** |
| `wiiu` | `.zip`, `.7z` | `.wua` | **Deleted** |
| `xbox` | `.zip`, `.7z` | `.iso`, `.xiso` | **Deleted** |
| `psx` | `.zip` or `.7z` with a `.cue` and its `.bin` files | `.chd` | **Deleted** |
| `ps2`, `psp` | `.zip`, `.7z`, `.iso` | `.chd` | Archives are **deleted**. Your own `.iso` files move to `ROMs originals`, next to your ROMs folder |

### Set it up

You need a ROMs folder: one that ES-DE made, or a copy of this repo's `ROMs` folder. Then run this **inside your ROMs folder**, all at once:

```bash
git init -b main &&
git remote add origin git@github.com:lafiabrew/ES-DE-Directories.git &&
git sparse-checkout set tools docs .github &&
git fetch origin && git checkout main &&
cp .gitignore .git/info/exclude
```

**Don't keep games in a clone of this repo.** There, `git sparse-checkout` deletes everything under `ROMs/`, games included.

**Some commands need one more program:**

| For | Install |
|---|---|
| `.7z` files, `make ps2`, `make psp`, `make psx` | `sudo apt install 7zip mame-tools` |
| `make compare`, `make sync`, `make plugins` | `adb`. On WSL, run `winget install Google.PlatformTools` in PowerShell, because WSL can't reach USB devices |

### Copy games to a handheld

1. On the handheld, open Settings, About, and tap **Build number** seven times. Then turn on **USB debugging** under Developer options.
2. Plug it in, unlock it, and tap **Allow**.
3. Run `make compare` to see what's missing, then `make sync`.

Games go to `/sdcard/ROMs/<system>`. Your whole `bios` folder goes to `/sdcard/ROMs/bios`, so point your emulators there. Nothing on the handheld is ever replaced or deleted, and you can unplug it at any time: the next `make sync` carries on.

### Use both sticks in PSP games

`make plugins` adds plugins to PPSSPP on the handheld, so the right stick moves the camera. They come straight from their authors, and only the exact files we tested are used.

| Game | Plugin |
|---|---|
| GTA: Liberty City Stories and Vice City Stories | [ppsspp-GTARemastered](https://github.com/Freakler/ppsspp-GTARemastered) |
| Metal Gear Solid: Peace Walker | [RemasteredControls_MGS_PPSSPP](https://github.com/Kethen/RemasteredControls_MGS_PPSSPP), plus a one-byte fix for the USA v2.00 release |

Both build on TheFloW's [Remastered Controls](https://github.com/TheOfficialFloW/RemasteredControls).

### When the tools can't do something

`make status` ends with anything the tools don't know how to handle. `make gaps` turns that into instructions for you or a coding agent. Most new systems are one row in [tools/systems.py](tools/systems.py).

### How names are found

`make names` compares each game's contents with the No-Intro and Redump lists, which it fetches from [libretro](https://github.com/libretro/libretro-database) and keeps for 30 days. It reads every game in full, so a big library takes a few minutes.

- **Only exact matches are renamed.** Hacks, translations and altered rips are listed, but never touched.
- **It can't name** PSX `.chd` files, Wii U games, or Xbox discs that were made smaller.
- **Rename before you play.** RetroArch finds a save by the game's file name, so a renamed game needs its save renamed too.

[docs/notes.md](docs/notes.md) covers the rest of what we learned, such as copying from a PSP and which formats play on the handheld.

### Safety

- **Bring your own games.** This repo holds no games, BIOS files or saves. Git ignores everything that isn't listed in `.gitignore`, so they can't be committed by accident.
- **Nothing is removed on trust.** An original goes only after its game has been read back from disk and matches. A `.chd` must hold the identical disc. Extra data that some rips have after the disc's end is left out, so those originals are kept too. Anything doubtful is kept and reported.
- **Text and pictures in an archive go with it.** If there's anything else beside the game, such as a save, the archive moves to `ROMs originals` instead. `make status` tells you beforehand.
- **On an exFAT drive, every original is kept.** Use NTFS or a Linux drive for your main library.
- **Never run `git clean -x`, `git clean -X` or `git stash --all` in here.** They remove ignored files, and those are your games.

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
