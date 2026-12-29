# Tools for looking after a ROMs folder. Type `make` to see the commands.
# To add a system, add a row to tools/systems.py. `make gaps` tells you what it needs.

SYSTEMS := $(shell python3 -B tools/systems.py)
MAKEFLAGS += --keep-going --no-print-directory

export URLS DOWNLOADS
TO ?=

.PHONY: help queue download status gaps names rename undo bios achievements compare sync pull saves backup health playlists doubles auto progress stop plugins test $(SYSTEMS)

help: ## List these commands
	@awk -F ':.*## ' '/^[a-z0-9]+:.*## / { printf "  make %-13s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo "  make <folder>: get that folder's games ready to play, then remove what they came in."
	@echo "                 Folders: $(SYSTEMS)"

queue: ## List the Vimm pages to download. To add some: make queue URLS="..."
	@python3 -B tools/vimm.py queue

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
	@python3 -B tools/sync.py compare

sync: ## Copy those games and their BIOS files to the handheld over USB
	@python3 -B tools/sync.py sync

pull: ## Copy games that are only on the handheld to this PC. Changes nothing there
	@python3 -B tools/sync.py pull

saves: ## Back up the saves on the handheld to a dated folder next to this one
	@python3 -B tools/saves.py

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

test: ## Test the tools in throwaway folders
	@python3 -B -m unittest discover -s tools
