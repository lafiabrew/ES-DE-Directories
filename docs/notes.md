# What we learned

**You don't need this page to play.** It's for looking things up, once you want to know why. [The guide](guide.md) has the steps, and [Consoles and apps](consoles.md) says what plays what.

Notes from moving games off a PSP and a 3DS and tidying them for ES-DE, in December 2026. The tools were Windows 11 with WSL, and the target an Android handheld.

## Reading a memory card from WSL

- **WSL can't see a card that was plugged in after it started.** Windows can, so call `powershell.exe` or `robocopy.exe` from WSL.
- **Copy with `robocopy FROM TO FILE /J`.** `/J` skips Windows' memory, so taking a checksum afterwards reads the card a second time and catches a bad read.
- **Robocopy reports success as any number below 8.**
- **Only read from the card.** Until the copies are checked, it holds the originals.

## What's where

| On the card | What it is | What to do with it |
|---|---|---|
| PSP: `ISO/` | PSP games | Copy to `psp/` |
| PSP: `PSP/GAME/<game ID>/EBOOT.PBP` | PSX games, with up to five discs in one file | Copy to `psx/` as `<name>.pbp`. RetroArch plays them as they are. Homebrew lives in the same folder |
| PSP: `PSP/SAVEDATA/` | Saves | PPSSPP uses the same folders. PSX saves need [converting](#psx-saves-from-a-psp) |
| 3DS: `Nintendo 3DS/` | Installed games, locked to that console | See [3DS](#3ds) |

## Recognising a rip

- **PSP ISOs copied on a PSP often have extra data after the disc ends**, or miss the last empty sectors. The disc's real length is in its header: 4 bytes at 32848, counted in 2048-byte sectors. The checksum of just that part matches the official lists.
- **A PSP `.chd` carries the checksum of its original ISO**, 20 bytes at 64, so it doesn't need unpacking.
- **Each disc in a PSX `.pbp` names its own game** in a file called `SYSTEM.CNF`. Its contents match the first track in the official lists. Extra audio tracks are often missing.
- **Hacks and translations have no official name.** We use `Name (v1.2) (Hack)` and `Name (Japan) (T-En v1.3)`.
- **RetroArch names a save after the game's file.** Rename games before playing them, or rename the save too.

`make names` does all of the recognising. For a PSP `.chd` it trusts the header, and for a PSX game the first track. It doesn't check the rest.

## Shrinking discs

| System | How | Does it play on our handheld? |
|---|---|---|
| PSP | `chdman createdvd -hs 2048 -c zstd` | Yes, in PPSSPP |
| PSX | `chdman createcd` | Yes, in DuckStation |
| PS2 | `chdman createdvd -hs 16384 -c zstd` | Yes, in ARMSX2. NetherSX2 can't read this kind |
| Saturn, Sega CD, Dreamcast | `chdman createcd` | Not tried yet |
| GameCube, Wii | `dolphin-tool convert -f rvz -b 131072 -c zstd -l 5` | 8 GameCube discs shrunk, and all matched the Redump list. Wii not tried yet |
| Xbox | Not on the PC. hakuX can do it: open the game's menu and choose Convert to XISO | Not tried yet. An `.xiso.iso` that was already made smaller plays |

We measured four PSP games, and all of them converted back to identical ISOs. As `.7z` they took 3.1 GB, as `.chd` 4.0 GB, and as `.iso` 6.3 GB.

```bash
chdman extractdvd -i game.chd -o game.iso                  # turn a PSP .chd back into an ISO
chdman extractcd -i game.chd -o game.cue -ob game.bin      # the same for PSX
```

- **For PS2 we use what ARMSX2 makes itself.** San Andreas went from 4.5 to 3.1 GB. `lzma` saves another 3%, but takes six times as much work to read.
- **Some PS2 games came on a CD**, such as Legend of Alon D'ar. Those have a `.cue`, and get `chdman createcd`. Not tried on the handheld yet.
- **A PS2 disc can have two layers, and its header only counts the first.** So a PS2 disc is always kept whole. Only PSP rips have extra data to leave out.
- **Work on the Linux drive, then copy the result over.** One game took 19 seconds there and 208 on the Windows drive.
- **`zstd` makes files 1 to 3% bigger than the default** and converts faster. PPSSPP's own guide suggests it.
- **`chdman` never finishes on a `.cue` without tracks**, so the tools read the `.cue` first.
- **`chdman verify` exits with success even when the disc is wrong.** Look for "Raw SHA1 verification successful" in what it prints.
- **7-Zip doesn't mention extra data after the end of a `.7z`**, so the tools compare its size with the real one.

## Copying to an Android handheld

- **WSL can't reach USB devices**, so the tools call the Windows `adb.exe`.
- **Send small files as one archive.** 6,333 BIOS files took 12 minutes that way, checks included.
- **The connection drops out now and then**, so the sync tries again by itself.
- **In an app's own folder, run `chmod 666` on what you push.** Otherwise the app may be able to read a file, but not change it.
- **A laptop that goes to sleep stops the copy.** Keep it on its charger with the lid open.
- **RetroArch from the Play Store has no all-files access.** It may not find BIOS files outside its own folder, `Android/media/com.retroarch/RetroArch/system`.
- **DuckStation has its own BIOS folder too**: `Android/data/com.github.stenzek.duckstation/files/bios`.

## PSX saves from a PSP

- **`SCEVMC0.VMP` is an ordinary memory card behind a header of 128 bytes.** Cut that off, and what's left is a `.mcd` file for DuckStation.
- **DuckStation finds a card by its name.** On Android they're in `Android/data/com.github.stenzek.duckstation/files/memcards`:

| Game | Name of the card |
|---|---|
| One disc | The title in DuckStation's own list, such as `Chocobo Racing (USA)_1.mcd` |
| Several discs in one `.pbp` | The title inside the `.pbp`, such as `Final Fantasy IX_1.mcd` |

This goes for version 0.1-8974. Newer versions use other names for games with several discs.

## Both sticks in PSP games

- **PPSSPP loads plugins from `PSP/PLUGINS`** in its memory stick folder. The four `RightAn` entries under Control mapping must be mapped. On our handheld they already were.
- **The GTA plugin works with** Liberty City Stories (USA) v3.00 and Vice City Stories (USA).
- **The Peace Walker plugin only does aiming in the USA v2.00 release.** It finds the camera by a jump of 0x4F steps, and that release has 0x55. So `make plugins` adds a second copy with that one byte changed.
- **To test a plugin without the handheld**, run the desktop PPSSPP with `RemoteDebuggerOnStartup = True`. Its debugger can move the sticks, read the memory and take pictures.

## Achievements

- **RetroAchievements recognises a game by a fingerprint of its contents**, so its file name doesn't matter. A `.chd` has the same fingerprint as its disc.
- **Each game only accepts some releases.** Many PSP ones want the European release. [RAHasher](https://github.com/RetroAchievements/RALibretro/releases) prints a file's fingerprint, and the game's page on their site lists the ones it accepts.
- **RetroArch can't recognise PSX games in `.pbp` files.** DuckStation reads them as they are. For RetroArch they'd have to be `.chd`, which also takes 16% less space.
- **RAHasher 1.8.5 can't read `.pbp` or `.rvz`.** It does read `.chd`, for PS2 games on CD too.
- **The 3DS, Wii U and Xbox have no achievements yet** (December 2026). The 3DS has a number in their code, and [Azahar's support](https://github.com/azahar-emu/azahar/pull/1752) is an unfinished draft.

### Hardcore or Casual

Only Hardcore lets you master a game. It blocks loading save states, and [their rules](https://docs.retroachievements.org/guidelines/users/global-leaderboard-and-achievement-hunting-rules.html) also forbid saves that were made in Casual or without RetroAchievements. Breaking them can cost you your place on the leaderboards. **So set a game to Casual before you load an old save in it.**

| Emulator | An exception for one game |
|---|---|
| PPSSPP | `PSP/SYSTEM/<game ID>_ppsspp.ini` with `[Achievements]` and `AchievementsChallengeMode = False`. Also copy `[ControlMapping]` from `controls.ini` into it, or that game gets the default buttons |
| DuckStation | Hold the game, Game Properties, Achievements. It's saved as `gamesettings/<serial number>.ini`, under the first disc's number |
| Dolphin | None: its switch is for all games. Also turn off Dual Core, which [isn't supported](https://docs.retroachievements.org/general/emulator-support-and-issues.html) for achievements |
| RetroArch | Not tried yet: `config/<core>/<game>.cfg` with `cheevos_hardcore_mode_enable = "false"` |

RetroArch only logs in when a game starts, so a wrong password shows up late.

## Discs of other consoles

- **To turn a Dreamcast `.chd` back into its tracks, use `chdman extractcd` with `-sb`.** Without it, chdman 0.285 stops with an error, and the `.gdi` it can write moves the gaps between tracks.
- **The Redump lists at libretro have one track per disc.** For Dreamcast that's usually track 3, for the others track 1. So a `.chd` is turned back into all its tracks, and any of them may match. This named all 8 of our PlayStation `.chd` files.
- **`dolphin-tool verify -a sha1` gives the checksum of the original disc** for an `.rvz`, and it's the one in the Redump list. It matched 57 of our 65 GameCube games. For the other 8 it said that some of the data could not be read. Ubuntu 26.04 has it in `dolphin-emu`, in `/usr/games`.
- **Those 8 were damaged.** Each had between 1 and 18 game files that differed from a good copy, mostly videos and sound. Copies that we rebuilt from new downloads replaced them.
- **Vimm's GameCube downloads can be `.ciso` files made with NKit 2.** `dolphin-tool` reads them, but gives a checksum that isn't in the Redump list. [nodtool](https://github.com/encounter/nod) 2.0.0-alpha.12 rebuilds the full disc: `nodtool convert game.ciso game.iso`. All 8 we tried by hand matched the list. `make gc` now does this itself for a `.ciso` in an archive, and downloads that version of nodtool the first time. A loose `.ciso` is left alone. No Wii `.ciso` has been tried.
- **Copying devices added a header to some cartridge games:** 512 bytes for some SNES files, which the list leaves out, and 16 bytes that start with `NES`, which the list has for some games and not for others. Nintendo 64 games are listed in the `.z64` byte order.
- **`dolphin-tool` accepts files that aren't GameCube or Wii discs**, with only a warning. So check the header first.
- **A program over USB can't read a file that an app made private.** DuckStation makes its memory cards that way. Cards you put there yourself with `chmod 666` can be read.

## Xbox

- **We use [hakuX CE](https://github.com/jreinach-alt/hakuX) on Android**, a community version of [hakuX](https://github.com/rfandango/hakuX). It needs a boot ROM, a BIOS and a hard disk image. Halo starts, and its opening scene runs at about 30 frames per second.
- **hakuX CE 0.5.2 crashed at the start with the usual `xbox_hdd.qcow2`.** That file is compressed, and reading it failed every time on our Snapdragon 8 Gen 2. An uncompressed copy has the same contents and works. We put it in place of `x1box/hdd.img`, before there were any saves on it:

  ```bash
  qemu-img convert -O qcow2 xbox_hdd.qcow2 xbox_hdd_plain.qcow2
  ```

- **Its saves should be on `x1box/hdd.img`**, a virtual Xbox hard drive in `Android/data/com.jreinach.hakux/files`. It can be read over USB. We haven't tried putting one back yet.
- **A `.xiso.iso` is an `.iso` that was already made smaller.** It needs no converting.
- **A complete disc is almost 8 GB.** Much of that is padding and a part for DVD players, which games don't use.
- **On a Snapdragon chip, add a Turnip graphics driver** in its settings. Without one, some games are slower or look wrong.

## Letting the Thor play Budokai

`make budokai` plays the World Tournament in Dragon Ball Z: Budokai (USA), in ARMSX2 on an AYN Thor. **Nothing else was tried**: no other handheld, game, fighter or difficulty. Open World Tournament first, with the cursor on Goku.

- **It plays like a person would**: it reads the health bars, ki and grass from the screen, and presses the controller's buttons. It doesn't read or change the game's memory.
- **It reached the Novice final once, and lost it.** It counted 6 wins and 24 losses, 16 of them by ring-out, but some of those wins may have been losses (see the next point).
- **The bracket also shows for about 2 seconds after a loss**, before the "sorry" screen. We saw this in PCSX2 on a PC. `make budokai` used to count that as a win, so now the bracket has to stay for 6 seconds. The new check hasn't been tried on the Thor yet.
- **The final's bracket looks different from the earlier ones.** `make budokai` stopped there before, as if it was a new screen. It now knows it, from a picture taken on a PC. That hasn't been tried on the Thor yet.
- **Several overlapping `screencap` runs see more.** One at a time gave about 11 pictures a second, and three at once about 26.
- **Guard with up or down gets away from the edge best**, in its own scores.
- **It remembers what worked** in `/data/local/tmp/thorlearn.json` on the handheld.
- **It stops at a screen it doesn't know.** That includes the one after winning the final, which it has never seen.
- **RetroAchievements counts this as a bot**, and [their rules](https://docs.retroachievements.org/guidelines/users/global-leaderboard-and-achievement-hunting-rules.html) don't allow bots for earning achievements. No achievements unlocked while it played, going by ARMSX2's log.

## Linking a Game Boy Advance to a GameCube game

- **Dolphin 2612 can't do it on Android.** It's an [open request](https://github.com/dolphin-emu/dolphin/pull/14745), and [Dolphin Duo](https://github.com/Krystovirus/Dolphin-Duo) is an unofficial build that includes it. It installs next to the official app, with its own settings and saves.
- **Sonic Adventure 2: Battle and Sonic Advance run side by side**, one on each screen. The buttons control the screen you touched last. We haven't moved a Chao yet.
- **To set it up**, make controller port 2 an Emulated GBA. Then choose GBA ROM 2 and a 16 KB GBA BIOS.
- **The Game Boy game has its own save**, `GBA/Saves/<game>-2.sav`. A copy of RetroArch's `.srm` works under that name. Don't copy it back into a Hardcore game.
- **Turn off Automatic 16:9 profiles for GameCube**, or set `DuoProfiles = False` under `[Settings]` in `GFX.ini`. It switches on cheats by itself, and Sonic Adventure 2 then complains about a master code.

## Wii U

- **We use [Fractal](https://github.com/dfdx047/Fractal) on Android.** It opens `.wua` files without keys. The Wind Waker HD runs at 30 frames per second, which is the game's limit.
- **It can show the GamePad on a second screen.** Turn on Show GamePad screen in the menu inside the game.
- **Check the buttons first.** Our handheld's own buttons became player 2. In the controller settings, let new gamepads become a Wii U GamePad, reset controller 1 to automatic mapping, and disable controller 2.
- **Leave its Nintendo layout off if A is already on the right** on your handheld. It swaps A with B and X with Y.

## 3DS

- **Installed games can't be used on a PC as they are.** They're locked to the console they were installed on. GodMode9 can export them on the 3DS itself.
- **We picked [Azahar RF](https://github.com/rfandango/azahar-rf) for Android.** With its landscape layout on Single Screen, a second display should show the other screen by itself. We haven't tried a game yet.

## ES-DE on Android

- **PSP games open in RetroArch by default.** To use the PPSSPP app instead, choose it under Other settings, Alternative emulators.

## Cocoon and Obtainium

**Cocoon 3.13 doesn't know Fractal or hakuX CE.** Save these as two files, and import each one under Settings, Library & data, Platforms, Custom players. Games then start straight from Cocoon.

```yaml
# wiiu.yaml
name: Nintendo Wii U
players:
  - name: Fractal
    id: wiiu.dev.dfd.fractal
    app: dev.dfd.fractal/.emulation.EmulationActivity
    action: none
    game: uri
    files: [wua, wux, wud, iso, rpx]
    flags: [clear-task, clear-top]
```

```yaml
# xbox.yaml
name: Xbox
players:
  - name: hakuX CE
    id: xbox.com.jreinach.hakux
    app: com.jreinach.hakux/com.rfandango.haku_x.LauncherActivity
    action: none
    game: uri
    files: [xiso, iso]
```

**Obtainium keeps these apps up to date.** Fractal only has prereleases so far, so turn on Include prereleases. For Azahar RF, turn off Reconcile with installed app, or it keeps offering the version you already have.
