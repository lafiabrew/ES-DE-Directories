# Extracts zipped ROMs. Type `make` to see the commands.
# To add a system, list it in SYSTEMS in tools/roms.py and add a target here.

.PHONY: help status gba test

help: ## List these commands
	@awk -F ':.*## ' '/^[a-z]+:.*## / { printf "  make %-8s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

status: ## Show what's waiting and what would happen. Changes nothing
	@python3 tools/roms.py status

gba: ## Extract the GBA zips, check each ROM, then permanently delete the zips
	@python3 tools/roms.py extract gba

test: ## Test the tool in throwaway folders
	@python3 -B -m unittest discover -s tools
