# ES-DE Directories (Android)
This is a collection of default <a href="https://es-de.org">ES-DE</a> ROM directories, from their Android app.

ES-DE creates its own file structure during the setup process, which makes onboarding very easy -- simply drop your ROMs into their corresponding subfolder(s) and the app does the rest.  However, this can be annoying if you have already set up your own ROM folders elsewhere, forcing you to copy/paste all of your files to match ES-DE's expected structure.

This release contains all of the ES-DE folders, so you can drop this ROMs folder into a microSD card, and then add all of your games to those corresponding subfolders.  You can then use this setup with whatever frontend you'd like -- but once you're ready to try ES-DE, everything will be organized correctly too.  _Just say no to copy/pasting!_

## Tools in this fork

Small helpers for looking after a ROMs folder from Linux or WSL. They need `make` and Python 3.11 or newer, and nothing else.

| Command | What it does | Changes files? |
|---|---|---|
| `make` | Lists the commands | No |
| `make status` | Shows which zipped GBA games are waiting, and what `make gba` would do | No |
| `make gba` | Extracts each zip, checks the ROM, then **permanently deletes the zip** | **Yes** |
| `make test` | Tests the tools in throwaway folders | No |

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

### Safety

- **Bring your own games.** This repo holds no games, BIOS files or saves. Git ignores everything that isn't listed in `.gitignore`, so they can't be committed by accident.
- **Nothing is deleted on trust.** A zip goes only after its ROM has been read back from disk and matches. Anything doubtful is kept and reported.
- **Other files in a zip go with it.** Only the game itself is kept. `make status` names the rest beforehand, so check there for a save, a patch or a manual.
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
