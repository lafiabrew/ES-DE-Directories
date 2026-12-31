"""Tests for the docs: the commands they name exist, and their links lead somewhere."""

import re
import unittest

from systems import ROOT, SYSTEMS

DOCS = [ROOT / name for name in ("README.md", "AGENTS.md", "docs/guide.md", "docs/how-it-works.md", "docs/notes.md",
                              "docs/consoles.md", "docs/ideas.md")]
PLANNED = {"originals", "apps", "snes", "nes", "n64"}  # Named in docs/ideas.md, and not built yet.
COMMANDS = set(re.findall(r"^([a-z]+):.*## ", (ROOT / "Makefile").read_text(encoding="utf-8"), re.M))


def anchors(path):
    """The names that GitHub gives to a page's headings."""
    headings = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


class DocsTest(unittest.TestCase):
    def test_the_commands_exist(self):
        for path in DOCS:
            for command in re.findall(r"(?:`|^)make ([a-z][a-z0-9]*)", path.read_text(encoding="utf-8"), re.M):
                planned = PLANNED if path.name == "ideas.md" else set()
                self.assertIn(command, COMMANDS | {*SYSTEMS} | planned, path.name)

    def test_planned_commands_are_not_built_yet(self):
        self.assertEqual(PLANNED & (COMMANDS | {*SYSTEMS}), set(), "move it from docs/ideas.md to the README")

    def test_every_page_is_checked_and_can_be_found(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for path in (ROOT / "docs").glob("*.md"):
            self.assertIn(path, DOCS)
            self.assertIn(f"](docs/{path.name})", readme)

    def test_the_readme_lists_every_command(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for command in COMMANDS - {"help"}:
            self.assertRegex(readme, rf"(?m)^\|.*`make {command}`.*\|", command)

    def test_the_guide_covers_every_console(self):
        for page in ("guide.md", "consoles.md"):
            text = (ROOT / "docs" / page).read_text(encoding="utf-8")
            for name in SYSTEMS:
                self.assertRegex(text, rf"(?m)^\|.*`{name}`", f"{page}: {name}")

    def test_links_between_the_docs_work(self):
        for path in DOCS:
            for link in re.findall(r"\]\((?!https?:)([^)]+)\)", path.read_text(encoding="utf-8")):
                file, _, anchor = link.partition("#")
                target = (path.parent / file).resolve() if file else path
                self.assertTrue(target.exists(), f"{path.name}: {link}")
                if anchor:
                    self.assertIn(anchor, anchors(target), f"{path.name}: {link}")


if __name__ == "__main__":
    unittest.main()
