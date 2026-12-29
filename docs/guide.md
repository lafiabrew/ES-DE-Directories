# The guide

From an empty setup to a game on your handheld. No experience needed: type the commands in the grey boxes, and press Enter.

**On this page:** [Set it up](#set-it-up) · [Your first game](#your-first-game) · [Download from a list](#download-from-a-list) · [Let it run by itself](#let-it-run-by-itself) · [Copy games to a handheld](#copy-games-to-a-handheld) · [Keep your saves and games safe](#keep-your-saves-and-games-safe) · [Names, discs and versions](#names-discs-and-versions) · [Both sticks in PSP games](#both-sticks-in-psp-games) · [When something goes wrong](#when-something-goes-wrong) · [Words you'll see](#words-youll-see)

## Set it up

**On Windows, you need WSL first.** It runs Linux inside Windows. Open PowerShell as administrator, run `wsl --install`, and restart. Then open **Ubuntu** from the Start menu. All commands below go in there, unless they say PowerShell.

```bash
sudo apt update && sudo apt install git make python3
```

**Go to your ROMs folder.** Windows drives are under `/mnt` in WSL, so `C:\Users\you\Downloads\ROMs` becomes:

```bash
cd /mnt/c/Users/you/Downloads/ROMs
```

You need a ROMs folder: one that ES-DE made, or a copy of this repo's `ROMs` folder. Then run this **inside your ROMs folder**, all at once:

```bash
git init -b main &&
git remote add origin https://github.com/lafiabrew/ES-DE-Directories.git &&
git sparse-checkout set tools docs .github &&
git fetch origin && git checkout main &&
cp .gitignore .git/info/exclude
```

**Don't keep games in a clone of this repo.** There, `git sparse-checkout` deletes everything under `ROMs/`, games included.

**Some commands need one more program:**

| For | Install |
|---|---|
| `.7z` files, and shrinking discs | `sudo apt install 7zip mame-tools` |
| `make gc`, `make wii` | `sudo apt install dolphin-emu` |
| `make compare`, `make sync`, `make saves`, `make plugins` | `adb`. On WSL, run `winget install Google.PlatformTools` in PowerShell, because WSL can't reach USB devices |

**Check that it works:** `make` lists the commands, and `make status` shows what's in your folders. Neither changes anything.

## Your first game

1. **Put an archive in its console's folder.** A PSP game goes in `psp`, as the `.zip` or `.7z` you have.
2. **Look first.** `make status` shows what would happen, and which files would be deleted.
3. **Get it ready.** `make psp` unpacks the game, shrinks it, and compares the result with the original. Only then does it delete the archive.
4. **Copy it over.** [Connect the handheld](#copy-games-to-a-handheld), then run `make sync`.
5. **Find it on the handheld.** If your frontend, such as ES-DE or Cocoon, doesn't show it yet, let it scan for games again.

### What each folder gets

| Folder | Takes | Leaves | What happens to the original |
|---|---|---|---|
| `gba`, `gbc` | `.zip`, `.7z` | The game | **Deleted** |
| `wiiu` | `.zip`, `.7z` | `.wua` | **Deleted** |
| `xbox` | `.zip`, `.7z` | `.iso`, `.xiso` | **Deleted** |
| `psx`, `saturn`, `segacd`, `dreamcast` | `.zip` or `.7z` with a `.cue` and its `.bin` files | `.chd` | **Deleted** |
| `ps2`, `psp` | `.zip`, `.7z`, `.iso`. For PS2 games on a CD, an archive with a `.cue` | `.chd` | Archives are **deleted**. Your own `.iso` files move to `ROMs originals`, next to your ROMs folder |
| `gc`, `wii` | `.zip`, `.7z`, `.iso` | `.rvz` | The same |
| `n3ds` | `.zip`, `.7z` | `.3ds`, `.cci`, `.cxi` | **Deleted** |

Saturn, Sega CD, Dreamcast, GameCube and Wii are new, and we haven't played their results on the handheld yet. Try one game first.

- **Nothing is removed on trust.** An original goes only after its game has been read back from disk and matches. A `.chd` or `.rvz` must hold the identical disc. Extra data that some rips have after the disc's end is left out, so those originals are kept too. Anything doubtful is kept and reported.
- **Text and pictures in an archive go with it.** If there's anything else beside the game, such as a save, the archive moves to `ROMs originals` instead. `make status` tells you beforehand.
- **On an exFAT drive, every original is kept.** Use NTFS or a Linux drive for your main library.

## Download from a list

```bash
make queue URLS="https://vimm.net/vault/23755 https://vimm.net/vault/7959"
make download
```

`make download` opens the first page in your browser. If the site asks whether you're human, **answer it yourself**: the tab's title tells you when. The add-on below then clicks Download. Once the file has arrived, it moves to the right folder (`psp` for the first one, `ps2` for the second) and the next page opens. Then `make status` and `make psp ps2` do the rest.

**Set up the add-on once**, in Edge or Chrome. Without it, you click Download yourself.

1. Open `edge://extensions` or `chrome://extensions`, and turn on **Developer mode**.
2. Choose **Load unpacked**, and pick the `tools/browser` folder inside your ROMs folder.

`make download` opens pages in the browser that has the add-on, even if it isn't your default. If you've told that browser to ask where to save each file, turn that off.

The add-on only runs on Vimm's game pages, only clicks on pages that `make download` opened, and never touches the check.

- **The list is `downloads.txt`**, in your ROMs folder. You can paste links into it, one per line, reorder them or delete them, even while `make download` runs.
- **To see which games they are**, run `make titles`. It writes each name after its link, such as `https://vimm.net/vault/7959 ps2 # Name`. Anything after the `#` is only for you.
- **You can stop at any time.** A download that's still going can finish, and the next `make download` picks it up.
- **Your other downloads stay where they are.** Windows records where each file came from. If it has no record, you're asked.
- **Does your browser save files somewhere else?** Use `make download DOWNLOADS=/mnt/d/Downloads`.

**Is a console not recognised?** Write its folder after the link: `https://vimm.net/vault/23755 psp`.

## Let it run by itself

`make auto` works through `downloads.txt` in the background. Each game is made ready and copied to the handheld while the next one downloads, and **archives are deleted** just as with `make psp`. It backs up your saves first.

- **On Windows, you get a notification** when a page asks whether you're human, when a page is skipped, and when everything is done.
- **`make progress`** shows the time, what landed lately, the speed and roughly when it will be finished. **`make stop`** stops it, and the next `make auto` carries on.
- **After a restart of your PC**, run `make auto` again, or let `make startup` do that whenever you log in.
- **`make stats`** shows what landed in each of the last 24 hours, the usual speed for each hour, how much is left, and the size of your library.
- **`make report`** sums up what was downloaded and what went wrong, such as after a night.
- **It stops after three pages in a row without a download**, because then something is wrong with the site.

## Copy games to a handheld

1. On the handheld, open Settings, About, and tap **Build number** seven times. Then turn on **USB debugging** under Developer options.
2. Plug it in, unlock it, and tap **Allow**.
3. Run `make compare` to see what's missing, then `make sync`.

Games go to `/sdcard/ROMs/<system>`. Your whole `bios` folder goes to `/sdcard/ROMs/bios`, so point your emulators there. Nothing on the handheld is ever replaced or deleted, and you can unplug it at any time: the next `make sync` carries on.

**Are the games on the handheld, but not on your PC?** Run `make pull`. It copies the ones your PC doesn't have, replaces nothing, and leaves the handheld as it is. After that, `make backup` includes them. Saves aren't games: `make saves` copies those.

**Is the handheld getting full?** `make space` shows what each console takes up. `make space LEAVE="xbox"` stops `make sync` from copying Xbox games, and `make space LEAVE="ps2/Burnout*"` does that for some games. What's already on the handheld stays there.

## 3DS games

Games installed on a 3DS are locked to that console, so copying them off the card isn't enough. On a 3DS with GodMode9, export them first:

1. Start GodMode9, press HOME, and choose **Title manager**, then the SD card.
2. Pick a game, then **Manage Title...** and **Dump CXI/NDS file**. It ends up in `gm9/out` on the card.
3. Put the card in your PC and run `make cards`, then `make sync`.

`make cards` leaves out any export that's still locked. It also leaves out `.cia` files, which **Build CIA** makes: those have to be installed inside Azahar, and don't show up in the `n3ds` folder's game list. We haven't taken a game through these steps yet, so try a small one first.

## See which games have achievements

`make achievements` checks your games against [RetroAchievements](https://retroachievements.org). The first time, it asks for your web API key, which is in your settings on their site. It's saved outside this folder, so it can't end up in git.

- **yes**: this release has achievements. Log in to RetroAchievements in the emulator to earn them.
- **other**: the game has a set, but for a different release. The link shows which ones it accepts.
- **unsure**: a `.pbp` or `.rvz`, which can't be checked here. The emulator can tell you.
- **no**: there's no set for it.

## Keep your saves and games safe

- **`make saves` only reads from the handheld**, and never replaces an earlier backup. It covers DuckStation, ARMSX2, Dolphin, PPSSPP, RetroArch and hakuX.
- **Close hakuX before `make saves`.** It keeps all Xbox saves on one virtual hard drive, and a copy made while it's open may be incomplete.
- **Some saves can't be read over USB**, because the emulator keeps them private. DuckStation does this. They're listed by name, so back those up from the emulator itself.
- **`make backup` never replaces a file.** A game that went bad isn't copied, so the good copy stays good.
- **The first `make health` only takes note** of what every file looks like. From the second one on, it can find damage. It checks the backup too.

Backups of your saves are in `ROMs saves`, next to your ROMs folder: one folder per date, and in it one per emulator.

- **`make restore` puts one back.** It asks for the date and the emulator, backs up what's there now, and only goes ahead if you type `yes`. Close the emulator first. It hasn't been used on real saves yet.
- **`make cards` backs up a PSP or 3DS memory card.** It only reads the card. 3DS saves are locked to their console, so that backup is for the same 3DS.

## Names, discs and versions

`make names` compares each game's contents with the No-Intro and Redump lists, which it fetches from [libretro](https://github.com/libretro/libretro-database) and keeps for 30 days. It reads every game in full, so a big library takes a few minutes.

- **Only exact matches are renamed.** Hacks, translations and altered rips are listed, but never touched.
- **It can't name** PSX `.chd` files, Wii U games, or Xbox discs that were made smaller.
- **Rename before you play.** RetroArch finds a save by the game's file name, so a renamed game needs its save renamed too.

- **To undo a `make rename`**, run `make undo`. It lists each past run and asks which one to put back. For one game, add part of its name: `make undo GAME="mother 3"`. It still works after a game has been shrunk.
- **`make undo` only renames games on this PC.** The handheld keeps its copy under the newer name, so the next `make sync` adds the game there a second time.
- **Hacks and translations:** `make patch GAME="gba/Game.gba" PATCH="/path/to/Hack.bps"` makes a patched copy beside the game. It can't patch a `.chd` or `.rvz`.
- **Games with several discs:** `make playlists` writes one `.m3u` for each. Open that one, and the emulator can swap discs.
- **The same game twice:** `make doubles` lists the versions and asks which to keep. The others move to `ROMs originals`.

## Both sticks in PSP games

`make plugins` adds plugins to PPSSPP on the handheld, so the right stick moves the camera. They come straight from their authors, and only the exact files we tested are used.

| Game | Plugin |
|---|---|
| GTA: Liberty City Stories and Vice City Stories | [ppsspp-GTARemastered](https://github.com/Freakler/ppsspp-GTARemastered) |
| Metal Gear Solid: Peace Walker | [RemasteredControls_MGS_PPSSPP](https://github.com/Kethen/RemasteredControls_MGS_PPSSPP), plus a one-byte fix for the USA v2.00 release |

Both build on TheFloW's [Remastered Controls](https://github.com/TheOfficialFloW/RemasteredControls).

## When something goes wrong

**Start with `make doctor`.** It checks the programs, the handheld, the add-on and free space, and says how to fix what's missing.

| You see | What it means | What to do |
|---|---|---|
| `KEEP` in front of a file | The tools weren't sure, so they left it alone. The reason is behind it | `unfinished or corrupt`: get the file again. For anything the tools don't know, see `make gaps` |
| `Can't handle yet` | There's no rule for this kind of file | `make gaps` prints instructions for you or a coding agent |
| The handheld isn't found | It's unplugged, locked, or hasn't allowed this PC | Plug it in, unlock it, tap **Allow**, and run `make compare` again |
| Tab title "👉 Are you human? Click here" | The site wants to know that a person is there | Answer it. The queue waits for you |
| Tab title "⚠ No Download button here" | That page has no download, or the site changed | Look at the page. If it does have a button, click it yourself |
| A download was skipped | It stopped moving, or the page had none | It stays on the list. Run `make download` or `make auto` again later |
| `make progress` says "Not running" | It finished, was stopped, or the PC restarted | `make auto` carries on |
| A disk is full | Shrinking needs room on the Linux drive too, not only in your ROMs folder | Free some space, and run the command again |

You can stop any command with Ctrl+C and run it again. Unfinished work is never given a game's real name.

## Words you'll see

| Word | Meaning |
|---|---|
| Archive | One file with others packed inside: `.zip` or `.7z` |
| BIOS | A console's own software. Some emulators need a copy of it |
| `.iso`, `.cue` with `.bin` | A full copy of a disc |
| `.chd`, `.rvz` | The same disc made smaller. Emulators play it as it is |
| `.m3u` | A list of the discs that belong to one game |
| Frontend | The app that shows your games and starts the right emulator, such as ES-DE |
| WSL | Linux inside Windows |
| `adb` | Android's own tool for reaching a device over USB |
