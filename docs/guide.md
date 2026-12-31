# The guide

From an empty setup to a game on your handheld. No experience needed: type the commands in the grey boxes, and press Enter. If a word is new, it's probably in [Words you'll see](#words-youll-see).

**Start here:** [How it fits together](#how-it-fits-together) · [Set it up](#set-it-up) · [Your first game](#your-first-game) · [Copy games to a handheld](#copy-games-to-a-handheld)

**When you want more:** [Download from a list](#download-from-a-list) · [Let it run by itself](#let-it-run-by-itself) · [3DS games](#3ds-games) · [Achievements](#see-which-games-have-achievements) · [Keep your saves and games safe](#keep-your-saves-and-games-safe) · [Names, discs and versions](#names-discs-and-versions) · [Both sticks in PSP games](#both-sticks-in-psp-games)

**When you're stuck:** [When something goes wrong](#when-something-goes-wrong) · [Words you'll see](#words-youll-see)

## How it fits together

```mermaid
flowchart LR
    front["<b>Frontend</b>, such as ES-DE<br/>Shows your games"] -->|starts| app["<b>Emulator</b>, such as PPSSPP<br/>Acts like the console"]
    game["<b>Game file</b>, or ROM<br/>Game.chd"] --> app
    bios["<b>BIOS file</b><br/>Only for some consoles"] --> app
    app --> save["<b>Saves</b><br/>Your progress"]
```

**You bring** the games, and the BIOS files if your console needs them. **You install** an emulator for each console on the handheld. A frontend is optional, but nice. [Consoles and apps](consoles.md) says which emulator to get.

**These tools do the rest, on your PC.** They unpack and shrink games, check them, and copy them over.

**What's allowed differs by country.** Copying a game or BIOS you own is often treated differently from downloading one. Look up what goes for you.

## Set it up

You do this once.

### 1. Get a Linux window

**On Windows**, right-click Start, choose **Terminal (Admin)**, and run:

```powershell
wsl --install
```

Restart, then open **Ubuntu** from the Start menu. The first time, it asks you to make up a username and password. **You won't see the password while you type it.** That's normal. If this step fails, [Microsoft's page](https://learn.microsoft.com/windows/wsl/install) helps.

From here on, every command goes in the Ubuntu window, unless it says PowerShell. To paste there, right-click. **On Linux**, use your own terminal.

### 2. Install what the tools need

```bash
sudo apt update && sudo apt install git make python3 7zip mame-tools
```

That line is for Ubuntu and Debian. On Fedora or Arch, install `git`, `make` and Python, and let `make setup` do the rest once you have the tools.

It asks for your password. The last two open `.7z` files and shrink discs. Some commands need one more:

| For | Install |
|---|---|
| `make gc`, `make wii` | `sudo apt install dolphin-emu` |
| Anything that reaches the handheld, such as `make sync` | `adb`. On Linux, `make setup` installs it. On Windows, run `winget install Google.PlatformTools` in **PowerShell**, because WSL can't reach USB devices |

### 3. Get a ROMs folder

No folder yet? Download [ROMs.zip](https://github.com/retrogamecorps/ES-DE-Directories/releases/latest) and unpack it in your Downloads folder. A folder that ES-DE made is fine too.

**Keep it on a normal Windows or Linux drive.** Many USB sticks and external drives use exFAT, and the tools can't finish a game there. To check, right-click the drive in Explorer and choose **Properties**: it should say NTFS.

Then go to that folder. Your `C:` drive is called `/mnt/c` here. The first line shows the names of the user folders, and yours goes in place of `you` in the second:

```bash
ls /mnt/c/Users
cd "/mnt/c/Users/you/Downloads/ROMs"
ls
```

You should see folder names such as `gba` and `psp`. If you see another `ROMs`, run `cd ROMs` first.

### 4. Add the tools to it

Copy this whole block, and paste it at once:

```bash
git init -b main &&
git remote add origin https://github.com/lafiabrew/ES-DE-Directories.git &&
git sparse-checkout set tools docs .github &&
git fetch origin && git checkout main &&
cp .gitignore .git/info/exclude
```

Your games stay where they are. **Do it this way, and don't use `git clone`.** In a clone, the third line deletes everything under `ROMs/`, games included.

### 5. Check that it works

```bash
make doctor
```

It says what's fine and how to fix what isn't. A missing handheld is no problem yet, and `FIX` for free space is only a warning. If a command ends with `Error 1`, that's `make` saying something needs a look, not a crash. `make` lists all commands, and `make status` shows what's in your folders. None of these change anything.

**Next time**, open Ubuntu and do the `cd` line again. **To get newer tools**, run `git pull` there.

## Your first game

**Keep a second copy of your first game somewhere else** until you've played it. Then you can try everything without worry.

A PSP game is a good first one, because it needs no BIOS. For PlayStation 1 and 2, [get the BIOS ready](consoles.md#bios-files) first.

1. **Put an archive in its console's folder.** A PSP game goes in `psp`, as the `.zip` or `.7z` you have.
2. **Look first.** `make status` shows what would happen, and which files would be deleted.
3. **Get it ready.** `make psp` unpacks the game, shrinks it, and compares the result with the original. Only then does it delete the archive.
4. **Copy it over.** [Connect the handheld](#copy-games-to-a-handheld), then run `make sync`.
5. **Play it.** Install [its emulator](consoles.md#which-app-plays-it) on the handheld. For the PSP that's PPSSPP. If it asks where to keep its data, choose `ROMs/psp`, because `make saves` looks there. Then browse to `ROMs/psp` in the built-in storage, and tap the game. Or open it from your frontend. If a frontend doesn't show it yet, let it scan for games again.

```mermaid
flowchart TD
    zip["psp/Game.zip"] --> work["<b>make psp</b><br/>unpacks it and shrinks it"]
    work --> same{"Is it still exactly<br/>the same disc?"}
    same -->|Yes| done["psp/Game.chd is ready<br/>Game.zip is deleted"]
    same -->|"No, or not sure"| keep["Game.zip stays<br/>You see KEEP, and why"]
```

### What each folder gets

| Folder | Takes | Leaves | What happens to the original |
|---|---|---|---|
| `gb`, `gbc`, `gba` | `.zip`, `.7z` | The game | **Deleted** |
| `nes`, `snes`, `n64`, `nds`, `genesis`, `mastersystem`, `gamegear` | `.zip`, `.7z` | The game | **Deleted** |
| `wiiu` | `.zip`, `.7z` with a `.wua` inside | The `.wua` | **Deleted** |
| `xbox` | `.zip`, `.7z` with an `.iso` or `.xiso` inside | That file | **Deleted** |
| `psx`, `saturn`, `segacd`, `dreamcast` | `.zip` or `.7z` with a `.cue` and its `.bin` files | `.chd` | **Deleted** |
| `ps2`, `psp` | `.zip`, `.7z`, `.iso`. For PS2 games on a CD, an archive with a `.cue` | `.chd` | Archives are **deleted**. Your own `.iso` files move to `ROMs originals`, next to your ROMs folder |
| `gc`, `wii` | `.zip`, `.7z`, `.iso`. In an archive, also a `.ciso`, which needs the internet the first time | `.rvz` | The same |
| `n3ds` | `.zip`, `.7z` with a `.3ds`, `.cci` or `.cxi` inside | That file | **Deleted** |

**Some consoles are new**, and we haven't played their results on the handheld yet. [See which](consoles.md#which-app-plays-it), and try one game first.

**Game Boy games can go in `gb` or `gbc`.** Both work. The tools don't handle a `.cso`.

- **Nothing is removed on trust.** An original goes only after its game has been read back and matches. A `.chd` or `.rvz` must hold the identical disc. Extra data that some rips have after the disc's end is left out, so those originals move to `ROMs originals`. Anything doubtful is kept and reported.
- **Text and pictures in an archive go with it.** If there's anything else beside the game, such as a save, the archive moves to `ROMs originals` instead. `make status` tells you beforehand. Only extra data after a disc's end shows up during the run itself.
- **On an exFAT drive, no game can be finished.** The tools check this first, and stop before they do any work. Use NTFS or a Linux drive, for `make backup` too.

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
- **Are the pages in your way?** With the add-on, `make download MINIMIZED=1` or `make auto MINIMIZED=1` opens each page in a small window of its own, minimized. It comes up when the site asks whether you're human, and closes once the file has arrived. It can show for a moment when it opens. `make startup` doesn't use this.
- **Does your browser save files somewhere else?** Use `make download DOWNLOADS=/mnt/d/Downloads`.

**Is a console not recognised?** Write its folder after the link: `https://vimm.net/vault/23755 psp`.

### Find a page by its game's name

Do you have a game's name, but not its link? For example, because your copy is damaged:

```bash
make find GAMES="gc/Pikmin (USA); psp/Patapon (USA)"
```

Write the folder, then the file's name. Put `;` between games. A page is only added to `downloads.txt` if its title, regions and version are all the same. Otherwise you see what the site found, and add the right one with `make queue`. Demos, prototypes, hacks and single discs of a set are never added by themselves. If you have the game under another name, and [the database](how-it-works.md#the-games-database) knows, it tells you, but still adds the page.

**Replacing a damaged game?** The tools never replace a game that's already there. Move the old one out of its folder first, and keep it until the new one works.

### Download your Want to Play list

`make wanted` reads the [Want to Play list](https://retroachievements.org) of your RetroAchievements account, and looks for each game on Vimm. The first time, run it in a terminal: it asks for your username and your web API key, which is in your settings on their site.

It only picks a release that RetroAchievements lists for that game, and prefers USA, then World, then Europe. You see everything it found before anything is added.

- **found**: it can go on your list.
- **here**: you have a release of this game. `make achievements` says whether it's the right one. A file with another name counts too, once `make games` and then `make names` or `make achievements` have looked at it. A demo or prototype doesn't count, but one disc of a set does.
- **unsure**: no page is certainly the right release. That's always so for games with several discs. Look at the link, and add the page with `make queue`.
- **skipped**: a hack or homebrew game, or a console these tools don't know.

## Let it run by itself

`make auto` works through `downloads.txt` in the background. **It also handles every archive you put in the folders yourself**, so run `make status` first. Each game is made ready and copied to the handheld while the next one downloads, and **archives are deleted** just as with `make psp`. If the handheld is connected, it backs up your saves first.

**On Linux without Windows,** use Edge, Chrome, Chromium or Brave for the downloads. The tools look in the browser's history to see where a file came from. With another browser, such as Firefox, `make download` asks you, and `make auto` can't go on. We've tested this with made-up histories, but haven't downloaded a game that way yet.

- **You get a notification** when a page asks whether you're human, when a page is skipped, and when everything is done. Linux can't tell what a page asks, so there it says when nothing is downloading, and moves on after an hour.
- **`make progress`** shows the time, what landed lately, the speed and roughly when it will be finished. **`make stop`** stops it, and the next `make auto` carries on.
- **After a restart of your PC**, run `make auto` again, or let `make startup` do that whenever you log in. It only starts if there's something left on the download list.
- **`make stats`** shows what landed in each of the last 24 hours, the usual speed for each hour, how much is left, and the size of your library.
- **`make games FIND=zelda`** shows where a game came from, when you downloaded it, and what else is known about it.
- **`make report`** sums up what was downloaded and what went wrong, such as after a night. The problems are only those since the last `make auto`.
- **It stops after three pages in a row without a download**, because then something is wrong with the site.

## Copy games to a handheld

1. On the handheld, open Settings, About, and tap **Build number** seven times. Then turn on **USB debugging** under Developer options.
2. Plug it in, unlock it, and tap **Allow**.
3. Run `make compare` to see what's missing, then `make sync`.

```mermaid
flowchart LR
    roms["<b>ROMs</b>, on your PC<br/>games and BIOS files"]
    saves["<b>ROMs saves</b>, on your PC<br/>one folder per date"]
    device["<b>/sdcard/ROMs</b>, on the handheld"]
    apps["<b>The emulators' folders</b>,<br/>on the handheld"]
    drive["<b>A second drive</b>"]
    roms -->|"make sync"| device
    device -->|"make pull"| roms
    apps -->|"make saves"| saves
    saves -->|"make restore"| apps
    roms -->|"make backup"| drive
    saves -->|"make backup"| drive
```

**`/sdcard` is the handheld's built-in storage**, despite its name. `make sync` copies there, and needs a folder called `ROMs`: if there's none, make one in the handheld's Files app.

**Is your library on a microSD card?** Leave the card in the handheld, and run `make sync CARD=1` once. From then on `make sync`, `make compare`, `make pull` and `make space` use the `ROMs` folder on the card. If the card is out, they stop, and don't fall back to built-in storage. `make sync CARD=0` switches back. We haven't tried this on a real card yet, so check the first game yourself.

Games go to `/sdcard/ROMs/<system>`, or the same folder on the card. Your whole `bios` folder goes to `bios` beside them, so [point your emulators there](consoles.md#bios-files). Nothing on the handheld is ever replaced or deleted, and you can unplug it at any time: the next `make sync` carries on.

**Are the games on the handheld, but not on your PC?** Run `make pull`. It copies the ones your PC doesn't have, replaces nothing, and leaves the handheld as it is. After that, `make backup` includes them. Saves aren't games: `make saves` copies those.

**If everything that's missing doesn't fit, `make sync` copies nothing.** `make backup` works the same way.

**Is the handheld getting full?** `make space` shows what each console takes up. `make space LEAVE="xbox"` stops `make sync` from copying Xbox games, and `make space LEAVE="ps2/Burnout*"` does that for some games. What's already on the handheld stays there. To copy them again, use `COPY=` instead of `LEAVE=`.

## 3DS games

Games installed on a 3DS are locked to that console, so copying them off the card isn't enough. On a 3DS with GodMode9, export them first:

1. Start GodMode9, press HOME, and choose **Title manager**, then the SD card.
2. Pick a game, then **Manage Title...** and **Dump CXI/NDS file**. It ends up in `gm9/out` on the card.
3. Put the card in your PC and run `make cards`, then `make sync`.

`make cards` leaves out any export that's still locked. It also leaves out `.cia` files, which **Build CIA** makes: those have to be installed inside Azahar, and don't show up in the `n3ds` folder's game list. We haven't taken a game through these steps yet, so try a small one first.

## See which games have achievements

`make achievements` checks your games against [RetroAchievements](https://retroachievements.org). The first time, it asks for your web API key, which is in your settings on their site. It's saved outside this folder, so it can't end up in git. The first run also downloads RAHasher, RetroAchievements' own fingerprint program, and only uses it if its checksum is right.

- **yes**: this release has achievements. Log in to RetroAchievements in the emulator to earn them.
- **other**: the game has a set, but for a different release. The link shows which ones it accepts.
- **unsure**: a `.pbp` or `.rvz`, which can't be checked here. The emulator can tell you.
- **no**: there's no set for it.

## Keep your saves and games safe

- **`make saves` only reads from the handheld**, and never replaces an earlier backup. It covers DuckStation, ARMSX2, Dolphin, PPSSPP, RetroArch and hakuX.
- **Close hakuX before `make saves`.** It keeps all Xbox saves on one virtual hard drive, and a copy made while it's open may be incomplete.
- **It only looks in [these folders](consoles.md#saves).** If it finds nothing for an emulator it knows, it names that emulator. Its saves may then be somewhere else, such as on a microSD card, so back those up from the app itself. If you chose a card for `make sync`, it also tells you when there are saves beside the games on it. If it did find some saves for an app, it can't tell whether there are more elsewhere.
- **Azahar (3DS) and Fractal (Wii U) aren't covered.** Back those up from the app itself.
- **Removing an app usually removes its saves.** Before you remove or reset one, run `make saves`, and look in `ROMs saves` to see that they're really there.
- **Some saves can't be read over USB**, because the emulator keeps them private. DuckStation does this. They're listed by name, so back those up from the emulator itself.
- **`make backup` covers the [console folders the tools know](consoles.md#which-app-plays-it), BIOS files and saves.** Other folders, archives that are still waiting and `ROMs originals` aren't in it. It names the other folders that have games in them.
- **`make doctor` says how your backup is doing**: when it last finished, and how many files are missing there or have another size.
- **In `make backup TO=/mnt/d`, the `d` is the drive's letter.** If you plugged the drive in after opening Ubuntu, WSL may not see it yet. For drive D, this helps: `sudo mkdir -p /mnt/d && sudo mount -t drvfs D: /mnt/d`.
- **`make backup` never replaces a file.** A game that went bad since an earlier `make health` or `make backup` isn't copied.
- **The first `make health` only takes note** of what every file looks like. From the second one on, it can find damage. It checks the backup too. It recognises a game that you renamed. If you stop a check, the next one within a week carries on.

Backups of your saves are in `ROMs saves`, next to your ROMs folder: one folder per date, and in it one per emulator.

- **`make restore` puts one back.** It asks for the date and the emulator, backs up what's there now, and only goes ahead if you type `yes`. Close the emulator first. It hasn't been used on real saves yet.
- **`make cards` backs up a PSP or 3DS memory card.** It only reads the card. 3DS saves are locked to their console, so that backup is for the same 3DS.

## Names, discs and versions

`make names` compares each game's contents with the No-Intro and Redump lists, which it fetches from [libretro](https://github.com/libretro/libretro-database) and keeps for 30 days. It reads most games in full, so a big library takes a while. For a PSP or PS2 `.chd` it only reads the checksum inside. CDs and GameCube and Wii discs take longest, because each one has to be turned back into the original disc. To find damage, use `make health`.

- **Only exact matches are renamed.** Hacks, translations and altered rips are listed, but never touched. For a PSX `.pbp`, that match is the first track of each disc. For a CD `.chd` it's one of its tracks, and the others aren't checked.
- **It can't name every console.** [See which](consoles.md#what-the-tools-can-do).
- **Rename before you play.** RetroArch finds a save by the game's file name, so a renamed game needs its save renamed too.

- **To undo a `make rename`**, run `make undo`. It lists each past run and asks which one to put back. For one game, add part of its name: `make undo GAME="mother 3"`. It still works after a game has been shrunk.
- **`make undo` only renames games on this PC.** The handheld keeps its copy under the newer name. `make sync` sees that it's the same game, and doesn't add it again.
- **Hacks and translations:** `make patch GAME="gba/Game.gba" PATCH="/path/to/Hack.bps"` makes a patched copy beside the game. It can't patch a `.chd` or `.rvz`.
- **Games with several discs:** `make playlists` writes one `.m3u` for each. Open that one, and the emulator can swap discs. The files need `(Disc 1)`, `(Disc 2)` and so on in their names. PS2 games don't get one.
- **Is `ROMs originals` getting big?** `make originals` checks each `.iso` in there against the finished game, and offers only those that the game holds completely. It asks twice before it deletes anything. An archive is never offered, because it can hold more than the game. After that, the finished game is your only copy, so run `make backup` first.
- **The same game twice:** `make doubles` lists the versions and asks which to keep. The others move to `ROMs originals`.

## Both sticks in PSP games

`make plugins` adds plugins to PPSSPP on the handheld, so the right stick moves the camera. They come straight from their authors, and only the exact files we tested are used.

| Game | Plugin |
|---|---|
| GTA: Liberty City Stories and Vice City Stories | [ppsspp-GTARemastered](https://github.com/Freakler/ppsspp-GTARemastered) |
| Metal Gear Solid: Peace Walker and Portable Ops | [RemasteredControls_MGS_PPSSPP](https://github.com/Kethen/RemasteredControls_MGS_PPSSPP), plus a one-byte fix for the USA v2.00 release of Peace Walker |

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
| `KEEP` with `permission denied` | Another program has the file open | Close it, and run the command again |
| `a drive without hard links` | The drive is probably exFAT, so nothing was started | Move your ROMs folder to an NTFS drive |
| `Something else is copying to the handheld` | Another `make sync`, `make plugins` or `make auto` is busy | Wait until it's done, and try again |
| A game doesn't start | Often the frontend started another app, or a BIOS is missing | See [Consoles and apps](consoles.md#if-your-frontend-starts-another-app), and run `make bios` |
| `make sync` says there's no `ROMs` folder | It doesn't create one | Make a folder called `ROMs` in the place it names: built-in storage, or the microSD card you chose |
| A disk is full | Shrinking needs room on the Linux drive too, not only in your ROMs folder | Free some space, and run the command again |

You can stop any command with Ctrl+C and run it again. Unfinished work is never given a game's real name.

## Words you'll see

| Word | Meaning |
|---|---|
| ROM | A copy of a game, as a file. For discs, people also say ISO |
| Emulator | An app that acts like a console, such as PPSSPP for the PSP |
| Core | An emulator inside RetroArch |
| Save | What the game itself saves, as on the real console |
| Save state | A snapshot that the emulator makes, at any moment. It may stop working after an update, so save in the game too |
| Archive | One file with others packed inside: `.zip` or `.7z` |
| BIOS | A console's own software. Some emulators need a copy of it |
| `.iso`, `.cue` with `.bin` | A full copy of a disc |
| `.chd`, `.rvz` | The same disc made smaller. Emulators play it as it is |
| `.m3u` | A list of the discs that belong to one game |
| Frontend | The app that shows your games and starts the right emulator, such as ES-DE |
| WSL | Linux inside Windows |
| `adb` | Android's own tool for reaching a device over USB |
