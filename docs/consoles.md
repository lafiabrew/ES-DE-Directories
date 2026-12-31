# Consoles and apps

What plays what, which files it needs, and what these tools can do for it. New here? Read the first table, and come back for the rest when you need it.

**On this page:** [Which app plays it](#which-app-plays-it) · [BIOS files](#bios-files) · [How much room games take](#how-much-room-games-take) · [What the tools can do](#what-the-tools-can-do) · [Saves](#saves) · [Other consoles](#other-consoles)

## Which app plays it

An emulator is an app that acts like a console. You install it on the handheld yourself: these tools don't.

| Console | Folder | App we'd start with | Needs a BIOS? | Played here after `make <folder>`? |
|---|---|---|---|---|
| Game Boy Advance | `gba` | [RetroArch](https://www.retroarch.com/?page=platforms) | No | The game isn't changed, only unpacked |
| Game Boy, Game Boy Color | `gb` and `gbc` | RetroArch | No | The same |
| NES | `nes` | RetroArch, with Mesen | No | Not yet |
| Super Nintendo | `snes` | RetroArch, with Snes9x | No | Not yet |
| Nintendo 64 | `n64` | M64Plus FZ | No | Not yet |
| Nintendo DS | `nds` | melonDS | No | Not yet |
| Genesis (Mega Drive), Master System, Game Gear | `genesis`, `mastersystem`, `gamegear` | RetroArch, with Genesis Plus GX | No | Not yet |
| PlayStation | `psx` | [DuckStation](https://www.duckstation.org) | **Yes** | Yes |
| PlayStation 2 | `ps2` | [ARMSX2](https://armsx2.net). NetherSX2 can't read the files made here | **Yes** | Yes. Games that came on a CD: not yet |
| PSP | `psp` | [PPSSPP](https://www.ppsspp.org/download/) | No | Yes |
| GameCube, Wii | `gc`, `wii` | [Dolphin](https://dolphin-emu.org/download/) | No | Not yet |
| Dreamcast | `dreamcast` | RetroArch, with Flycast | No, but it helps | Not yet |
| Saturn | `saturn` | RetroArch, with Beetle Saturn | **Yes** | Not yet |
| Sega CD | `segacd` | RetroArch, with Genesis Plus GX | **Yes** | Not yet |
| 3DS | `n3ds` | [Azahar](https://azahar-emu.org). We picked [a variant](notes.md#3ds) | No | Not yet |
| Wii U | `wiiu` | [Fractal](notes.md#wii-u) | No, with `.wua` files | Yes |
| Xbox | `xbox` | [hakuX CE](notes.md#xbox) | **Yes**, and a hard disk image | Yes |

"Not yet" means the result was compared with what it came from, but nobody here has played one. Try one game before you do them all.

`make apps` compares this with what's on your handheld. RetroArch is one app with many emulators inside, called **cores**. Get the core you need under Online Updater, Core Downloader.

### If your frontend starts another app

ES-DE has its own first choice for each console, and it's often RetroArch. If a game won't start, or your saves aren't where you expect them, look here first. You change it in ES-DE under **Other settings, Alternative emulators**.

| Folder | ES-DE starts | To use the app above |
|---|---|---|
| `psx` | RetroArch, with Beetle PSX | Choose DuckStation |
| `ps2` | RetroArch, with a PS2 core | Choose ARMSX2 |
| `psp` | RetroArch, with PPSSPP | Choose PPSSPP. `make plugins` only works with that one |
| `gc`, `wii` | RetroArch, with Dolphin | Choose Dolphin |
| `n3ds` | RetroArch, with Azahar | Choose Azahar |
| `wiiu`, `xbox` | Cemu, X1-Box | Fractal isn't in its list. We start these two [from Cocoon](notes.md#cocoon-and-obtainium) |

This goes by the `systeminfo.txt` that ES-DE puts in each folder. A newer version may choose differently, so check yours.

## BIOS files

A BIOS is the software that was built into a console. It isn't included here, and has to come from your own console.

1. Put the files in the `bios` folder inside your ROMs folder, with exactly the names below. For the PS2, any name will do.
2. Put a game in its console's folder, and run `make bios`. It only looks at consoles you have games for. It reads their contents, so it also spots a wrong file with the right name. **"Can't tell" doesn't mean it's right:** for the Xbox, for example, there's no list to compare with.
3. `make sync` copies them to `/sdcard/ROMs/bios`, or to `ROMs/bios` on the microSD card you chose.
4. Point the app there in its settings. **DuckStation and the Play Store's RetroArch use [their own folder](notes.md#copying-to-an-android-handheld)**. See if the app's BIOS settings can import a file. Otherwise, copy the files to that folder.

| Console | Files |
|---|---|
| PlayStation | `scph5501.bin` for American games, `scph5500.bin` for Japanese, `scph5502.bin` for European |
| PlayStation 2 | A copy from a PS2, usually a `.bin` file of 4 MB, in `bios/pcsx2/bios` |
| Saturn | `mpr-17933.bin` for American and European games, `sega_101.bin` for Japanese |
| Sega CD | `bios_CD_U.bin` for American games, `bios_CD_E.bin` for European, `bios_CD_J.bin` for Japanese |
| Dreamcast | `dc/dc_boot.bin`, if you have it |
| Xbox | A boot ROM, a BIOS and a hard disk image. [What went wrong for us](notes.md#xbox) |

The names are those of RetroArch's cores. `make bios` checks what ES-DE's first choice needs, so if you chose another app, look at its own instructions too.

## How much room games take

Averages from one real library, ready to play:

| Console | One game | On 256 GB |
|---|---|---|
| Game Boy Advance | 0.01 GB | All you like |
| PlayStation | 0.6 GB | About 400 |
| PSP | 0.7 GB | About 350 |
| GameCube | 0.8 GB | About 300 |
| PlayStation 2 | 2.2 GB | About 110 |
| Wii U | 2.5 GB | About 100 |
| Xbox | 3.8 GB | About 65 |

Android needs some of that room too. `make space` shows what's left on yours.

## What the tools can do

For planning a bigger library. A dash means that the tools don't do this.

| Folder | Made into | `make names` | `make playlists` | `make achievements` |
|---|---|---|---|---|
| `gb`, `gbc`, `gba` | Unpacked only | Yes | – | Yes |
| `nes`, `snes`, `n64` | Unpacked only | Yes, also with a header or in another byte order | – | Yes |
| `nds`, `genesis`, `mastersystem`, `gamegear` | Unpacked only | Yes | – | Yes |
| `psx` | `.chd`, `createcd` | Yes. A `.pbp` by the first track of each disc, a `.chd` by the track in the list | Yes | `.chd` only |
| `ps2` | `.chd`, `createdvd`, 16 KB hunks, zstd | Yes | – | Yes |
| `psp` | `.chd`, `createdvd`, 2 KB hunks, zstd | Yes | – | Yes |
| `gc` | `.rvz`, 128 KB blocks, zstd | Yes, with `dolphin-tool` | Yes | The app has to tell you |
| `wii` | `.rvz`, the same | Yes, with `dolphin-tool` | Yes | – |
| `dreamcast`, `saturn`, `segacd` | `.chd`, `createcd` | Yes, by the track in the list | Yes | Yes |
| `n3ds`, `wiiu` | Unpacked only | – | – | – |
| `xbox` | Unpacked only | Full-size discs only | – | – |

Why these settings: [Shrinking discs](notes.md#shrinking-discs). What's compared, and what isn't: [How a disc is proven](how-it-works.md#how-a-disc-is-proven).

## Saves

Saves go by app, not by console. `make saves` looks in these places on the handheld, all in built-in storage:

| App | Where it looks |
|---|---|
| DuckStation, ARMSX2, Dolphin, hakuX | The app's own folder in `Android/data`. Some DuckStation files are private, and are listed but not copied |
| RetroArch | `Android/media/com.retroarch/RetroArch` and `RetroArch` |
| PPSSPP | `ROMs/psp/PSP` and `PSP` |
| Any | `.sav`, `.srm`, `.dsv` and `.state` files beside the games |

**Azahar and Fractal aren't covered**, and neither is a microSD card. Back those up from the app itself. `make saves` names the emulators on your handheld that it found nothing for.

## Other consoles

The folder for almost every console is here, but the tools only know the ones above. A game in `atarilynx` or `pcengine` is never touched, and also never copied, backed up or checked. `make sync` and `make backup` name such folders. Copy it by hand, or [add a console](how-it-works.md#add-a-console): for a cartridge it's one line to unpack and copy it. Official names can take more.

**Arcade games are different.** Emulators load those `.zip` files as they are, so never unpack them.
