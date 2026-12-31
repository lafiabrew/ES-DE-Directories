# Ideas for more tools

The first group is built, but not proven on real hardware yet. The second isn't built.

```mermaid
flowchart LR
    prove["<b>1. Prove what's there</b><br/>Needs a game, a drive<br/>or the handheld"] --> later["<b>2. Later</b><br/>Needs a choice<br/>or more knowledge"]
```

The earlier plan is built: the microSD card, `make originals`, `make apps`, more names, cartridges, and a `make health` that carries on.

## 1. Prove what's there

These aren't new tools. Each needs somebody with the game or the drive.

| To try | Proven when |
|---|---|
| One GameCube, Wii, Dreamcast, Saturn, Sega CD and 3DS game, and a PS2 game from a CD | It starts, saves and loads on the handheld |
| One NES, SNES, Nintendo 64, DS, Genesis, Master System and Game Gear game | It starts, saves and loads. We had none here |
| `make sync CARD=1` with a real microSD card | Checksums match, nothing is replaced, and a copy that was cut off carries on |
| `make apps` on a real handheld | It names the right apps |
| The warning in `make saves` about emulators without saves | It names the right apps on a real handheld |
| The drive check on a real exFAT drive | `make doctor` and `make backup` say so, and leave nothing behind |
| `make backup` and `make health` on a real library | A second run finds everything there and nothing damaged |
| `make restore` on a save you can miss | The emulator loads it |

## 2. Later

| Idea | What's in the way |
|---|---|
| Saves for Azahar and Fractal in `make saves` | Someone has to find where they are, and whether USB can read them |
| Dolphin Duo's saves in `make saves` | Nothing: USB can read them. It comes before any of the choices below |
| The same GameCube saves in Dolphin and Dolphin Duo | [A choice between three ways](#one-set-of-saves-for-dolphin-and-dolphin-duo) |
| Saves that move between PC and handheld | Two changed copies of one save need a person to choose. A mistake loses progress |
| Pictures and descriptions for a frontend | ES-DE has its own scraper, so this may not be worth it |

### One set of saves for Dolphin and Dolphin Duo

[Dolphin Duo can link a Game Boy Advance](notes.md#linking-a-game-boy-advance-to-a-gamecube-game) and regular Dolphin can't, so a game you want to link may have its save in the wrong app.

**They can't share one folder.** Android keeps each app's folder private, and neither app asks for access to all files. Dolphin has a setting for another save folder, but its code can't use the kind of shared folder Android offers. We read this in the code and haven't tried it.

**Copying should work.** Both keep GameCube saves as `.gci` files, in the same layout. We haven't tried this either.

| Way | What you'd do | The catch |
|---|---|---|
| **1. Link games only in Duo** (our pick) | Copy those saves over once, and carry on in Duo | Regular Dolphin's copy stays at the old point |
| **2. Duo for every GameCube game** | Copy every save over, and make Duo the main app | It's an unofficial build of an older Dolphin |
| **3. A command that copies the newer save each way** | Run it when you switch apps | It needs the PC and USB each time. If both saves changed, a person has to choose |

Whichever it is, back up both apps first, close them, and never replace a save without asking. Save inside the game before switching, because save states may not work in the other version. Pokemon Colosseum is a good first one to try.

It's proven when a copied save loads in Duo, saves again, and the original in regular Dolphin hasn't changed.

## What we'd leave out

- **Anything that answers a site's check for a person.** That stays with you.
- **Downloading BIOS files.** They come from your own console.
- **Deleting anything that isn't proven**, or anything at all on the handheld.
- **A graphical app.** It would be more to keep working than all the tools together.

## Want to build one?

Read [How it works](how-it-works.md) first, then [AGENTS.md](../AGENTS.md) for the rules, which are good ones for people too. The first table is the best place to start: most of it needs no code.
