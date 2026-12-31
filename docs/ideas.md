# Ideas for more tools

**None of this is built yet.** It's a plan, in the order we'd do it. The first group says how we'd know that it works. The last one says what's in the way.

```mermaid
flowchart LR
    next["<b>1. Build next</b><br/>Help for everyday use"] --> later["<b>2. Later</b><br/>Needs a device, a choice<br/>or more proof"]
```

## 1. Build next

| Command | What it would do | Why | Size | Done when |
|---|---|---|---|---|
| `make sync` to a microSD card | Lets you choose the card instead of `/sdcard` | The zip's instructions put the library on a card, and the tools can't reach it there | Medium | Checksums match on a real card, nothing is replaced, and a copy that was cut off carries on |
| `make originals` | Lists what's in `ROMs originals`, proves which ones can be made again from the finished game, and asks which to delete | That folder only grows. In the library we looked at, it's 29 GB | Medium | It never offers an original that holds anything extra, and nothing goes without a `yes` |
| `make apps` | Shows which emulators are on the handheld, and which console still has none | "Which app plays this?" was the first question of our new reader | Small | It only reads, and matches [the table](consoles.md#which-app-plays-it) |
| `make names` for GameCube | Uses the Redump list, which is there, and the checksum that `dolphin-tool` gives | 65 games in that library can't be named or checked | Small | A real game matches, and a changed one doesn't |
| `make snes`, `make nes`, `make n64` and other cartridges | First unpack and copy them, one row each. Then names, which need a reader for headers and byte orders | The folders are there, but the tools skip them | Small, then medium | A game of each unpacks, copies and plays. Names match with and without a header |

`make names` for Dreamcast, Saturn and Sega CD could follow. Redump lists exist for those too, but a `.chd` has to be turned back into tracks first, which is slow.

### Prove what's there

Not new tools, but worth as much. Each needs somebody with the game or the drive.

| To try | Proven when |
|---|---|
| One GameCube, Wii, Dreamcast, Saturn, Sega CD and 3DS game, and a PS2 game from a CD | It starts, saves and loads on the handheld |
| The warning in `make saves` about emulators without saves | It names the right apps on a real handheld |
| The drive check on a real exFAT drive | `make doctor` and `make backup` say so, and leave nothing behind |
| `make backup` and `make health` on a real library | A second run finds everything there and nothing damaged |
| `make restore` on a save you can miss | The emulator loads it |

## 2. Later

| Idea | What's in the way |
|---|---|
| Saves for Azahar and Fractal in `make saves` | Someone has to find where they are, and whether USB can read them |
| Saves that move between PC and handheld | Two changed copies of one save need a person to choose. A mistake loses progress |
| `make health` that carries on after a stop, and follows renames | The list of checksums needs a new layout, without losing the old one |
| Pictures and descriptions for a frontend | ES-DE has its own scraper, so this may not be worth it |

## What we'd leave out

- **Anything that answers a site's check for a person.** That stays with you.
- **Downloading BIOS files.** They come from your own console.
- **Deleting anything that isn't proven**, or anything at all on the handheld.
- **A graphical app.** It would be more to keep working than all the tools together.

## Want to build one?

Read [How it works](how-it-works.md) first, then [AGENTS.md](../AGENTS.md) for the rules, which are good ones for people too. Start with one that says **Small** in the first table.
