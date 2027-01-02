# For coding agents

This is somebody's real ROMs folder, with tools in `tools/`. **The games, saves and BIOS files around you are not in git, so git can't bring them back.**

Read [docs/how-it-works.md](docs/how-it-works.md) before you change code, and [docs/notes.md](docs/notes.md) before you look something up about a format or an emulator.

## Never

- Delete, rename or replace a game, save, BIOS file or original, unless the person asked for exactly that.
- Run `git clean -x`, `git clean -X` or `git stash --all`. They remove ignored files, which are the games.
- Commit games, BIOS files, saves, `downloads.txt` or `.renames.jsonl`. `.gitignore` lists what's allowed, and ignores the rest. Don't get around it with `git add -f`.
- Run `make undo` or `make originals` and answer their questions yourself. `make undo` renames games, and `make originals` deletes files for good. The person chooses.
- Run `make stop` from a scratch copy to clean up after a test. All copies share one lock in `/var/tmp/rom-tools`, so it stops the person's real job.
- Try to solve or avoid a site's check for a person. The person answers it.
- Weaken a check so that something passes. If a result can't be proven, raise `Keep`.
- Add `bios` or an arcade folder to `SYSTEMS`.

## Before you start

```bash
git status --short     # another agent may be working here too: don't touch changes you didn't make
make progress          # is the background job running?
make status            # what's waiting
```

| Command | Safe to run at any time? |
|---|---|
| `make`, `make status`, `make gaps`, `make names`, `make bios`, `make achievements`, `make compare`, `make progress`, `make report`, `make stats`, `make doctor`, `make apps`, `make space` without `LEAVE` or `COPY`, `make test` | Yes. They don't change games or the handheld |
| `make games`, `make health`, `make saves`, `make playlists`, `make queue`, `make find`, `make wanted`, `make titles` | They only add notes, backups or lists |
| `make sync`, `make pull`, `make plugins`, `make backup`, `make cards`, `make patch`, `make startup`, `make setup` | They add files to a device, drive or this folder, or install programs. Ask first |
| `make budokai` | It takes over the handheld's buttons. Only when asked |
| `make <folder>`, `make auto`, `make download`, `make rename`, `make undo`, `make doubles`, `make originals`, `make restore`, `make stop` | They move, rename or delete files, or interrupt a job. Only when asked |

## Changing the tools

1. Work in a scratch copy, on copies of files. `ROOT` is the folder above `tools/`, so a copied `tools/` works on the copy. `adb` still reaches the real handheld from there.
2. Keep to the style: standard library only, plain words in messages, and a comment only where the reason isn't obvious.
3. Save files with `files.place` and move them with `files.set_aside`. Don't write to a final name directly.
4. Add a test in `tools/test_*.py`, and run `make test`. Mention any skipped tests.
5. A new file must be added to `.gitignore`, except for `tools/*.py`.
6. Keep the docs right: a new command goes in the README's table, and anything learned goes in `docs/notes.md`. Say what was really tried, and what wasn't.
7. Commit and push finished work once `make test` passes, and only your own changes. First check that they hold no games, saves, keys or personal paths.

Adding a console is one row: see [Add a console](docs/how-it-works.md#add-a-console).
