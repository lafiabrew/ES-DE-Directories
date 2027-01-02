# Tools for looking after a ROMs folder. Type `make` to see the commands.
# To add a system, add a row to tools/systems.py. `make gaps` tells you what it needs.

SYSTEMS := $(shell python3 -B tools/systems.py)
MAKEFLAGS += --keep-going --no-print-directory

export URLS DOWNLOADS LEAVE COPY PATCH HOURS OFF CARD GAMES MINIMIZED HASH FIND FIGHTS
TO ?=

.PHONY: help setup queue find wanted titles download status gaps names rename undo bios achievements compare sync pull space saves restore cards backup health playlists doubles originals apps games doctor patch stats report startup auto progress stop plugins budokai test $(SYSTEMS)

help: ## List these commands
	@awk -F ':.*## ' '/^[a-z0-9]+:.*## / { printf "  make %-13s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo "  make <folder>: get that folder's games ready to play, then remove what they came in."
	@echo "                 Folders: $(SYSTEMS)"

queue: ## List the Vimm pages to download. To add some: make queue URLS="..."
	@python3 -B tools/vimm.py queue

find: ## Search Vimm for games by file name, and add them: make find GAMES="gc/Pikmin (USA)"
	@python3 -B tools/vimm.py find

wanted: ## Find the games on your RetroAchievements Want to Play list, and add them after asking
	@python3 -B tools/wanted.py

titles: ## Write each game's name after its link in downloads.txt
	@python3 -B tools/vimm.py titles

download: ## Open those pages one by one, and put each download in its console's folder
	@python3 -B tools/vimm.py download

auto: ## Do it all in the background: download the list, get games ready, copy them over
	@python3 -B tools/auto.py start

progress: ## Show how far that is, how fast, and whether it needs you
	@python3 -B tools/auto.py progress

stop: ## Stop it. make auto carries on later
	@python3 -B tools/auto.py stop

status: ## Show what's waiting in every folder and what would happen. Changes nothing
	@python3 -B tools/roms.py status

gaps: ## Print what an agent needs to know to add what's missing
	@python3 -B tools/gaps.py

$(SYSTEMS):
	@python3 -B tools/roms.py ready $@

apps: ## Show which emulators are on the handheld, and which consoles have none. Changes nothing
	@python3 -B tools/apps.py

originals: ## List what's in "ROMs originals", and ask which of it to delete
	@python3 -B tools/originals.py

names: ## Show each game's official name, going by its contents. Changes nothing
	@python3 -B tools/names.py show

rename: ## Rename the games whose official name is certain. make undo puts old names back
	@python3 -B tools/names.py rename

undo: ## List past renames, and ask which to put back. For some games: make undo GAME="mother 3"
	@python3 -B tools/undo.py --game "$$GAME" --script "$$SCRIPT"

bios: ## Check the BIOS files your games need. Changes nothing
	@python3 -B tools/bios.py

achievements: ## Show which games have achievements on RetroAchievements. Changes nothing
	@python3 -B tools/achievements.py

compare: ## Show which ready games the handheld is missing. Changes nothing
	@python3 -B tools/sync.py compare --card "$$CARD"

sync: ## Copy those games and their BIOS files to the handheld over USB. To its microSD card: make sync CARD=1
	@python3 -B tools/sync.py sync --card "$$CARD"

pull: ## Copy games that are only on the handheld to this PC. Changes nothing there
	@python3 -B tools/sync.py pull --card "$$CARD"

space: ## Show how full the handheld is. To leave something off it: make space LEAVE="xbox"
	@python3 -B tools/space.py --leave "$$LEAVE" --copy "$$COPY"

saves: ## Back up the saves on the handheld to a dated folder next to this one
	@python3 -B tools/saves.py

restore: ## Put a backup of your saves back on the handheld. Asks which, and backs up what's there first
	@python3 -B tools/restore.py

cards: ## Back up the saves on a PSP or 3DS card, and fetch 3DS games exported with GodMode9
	@python3 -B tools/cards.py

backup: ## Copy games, BIOS files and saves to a second drive. The first time: make backup TO=/mnt/d
	@python3 -B tools/library.py backup "$(TO)"

health: ## Read every game in full, and report any that went bad since the last check
	@python3 -B tools/library.py health

playlists: ## Write an .m3u for each game with several discs, for swapping them
	@python3 -B tools/sets.py playlists

doubles: ## List games that are here in several versions, and ask which to keep
	@python3 -B tools/sets.py doubles

plugins: ## Let GTA and Metal Gear Solid on PSP use the right stick, in PPSSPP on the handheld
	@python3 -B tools/plugins.py

budokai: ## Let the AYN Thor play Budokai's World Tournament by itself. For more than one fight: make budokai FIGHTS=5
	@python3 -B tools/budokai.py --fights "$$FIGHTS"

setup: ## Install the programs these tools need, after asking
	@python3 -B tools/programs.py

doctor: ## Check that everything these tools need is in place, and how to fix what isn't
	@python3 -B tools/doctor.py

patch: ## Apply a hack or translation to a copy: make patch GAME="gba/Game.gba" PATCH="/path/to/Hack.bps"
	@python3 -B tools/patch.py --game "$$GAME" --patch "$$PATCH"

games: ## Keep a database of your games: checksum, page, download date. FIND=zelda looks one up, HASH=1 reads them in full
	@python3 -B tools/games.py

stats: ## Show what landed per hour, download speeds, and how big your library is. Changes nothing
	@python3 -B tools/stats.py

report: ## Sum up what was downloaded, and what needs a look. For longer than a day: make report HOURS=48
	@python3 -B tools/report.py --hours "$$HOURS"

startup: ## Carry on with make auto when you log in to Windows. To turn it off: make startup OFF=1
	@python3 -B tools/startup.py --off "$$OFF"

test: ## Test the tools in throwaway folders
	@python3 -B -m unittest discover -s tools
