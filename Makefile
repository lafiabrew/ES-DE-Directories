# Tools for looking after a ROMs folder. Type `make` to see the commands.
# To add a system, add a row to tools/systems.py. `make gaps` tells you what it needs.

SYSTEMS := $(shell python3 -B tools/systems.py)
MAKEFLAGS += --keep-going --no-print-directory

.PHONY: help status gaps names rename bios compare sync plugins test $(SYSTEMS)

help: ## List these commands
	@awk -F ':.*## ' '/^[a-z0-9]+:.*## / { printf "  make %-8s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo "  make <folder>: get that folder's games ready to play, then remove what they came in."
	@echo "                 Folders: $(SYSTEMS)"

status: ## Show what's waiting in every folder and what would happen. Changes nothing
	@python3 -B tools/roms.py status

gaps: ## Print what an agent needs to know to add what's missing
	@python3 -B tools/gaps.py

$(SYSTEMS):
	@python3 -B tools/roms.py ready $@

names: ## Show each game's official name, going by its contents. Changes nothing
	@python3 -B tools/names.py show

rename: ## Rename the games whose official name is certain. Writes an undo script first
	@python3 -B tools/names.py rename

bios: ## Check the BIOS files your games need. Changes nothing
	@python3 -B tools/bios.py

compare: ## Show which ready games the handheld is missing. Changes nothing
	@python3 -B tools/sync.py compare

sync: ## Copy those games and their BIOS files to the handheld over USB
	@python3 -B tools/sync.py sync

plugins: ## Let GTA and Metal Gear Solid on PSP use the right stick, in PPSSPP on the handheld
	@python3 -B tools/plugins.py

test: ## Test the tools in throwaway folders
	@python3 -B -m unittest discover -s tools
