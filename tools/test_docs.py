"""Tests for the docs: the commands they name exist, and their links lead somewhere."""

import re
import unittest

from systems import ROOT, SYSTEMS

DOCS = [ROOT / name for name in ("README.md", "AGENTS.md", "docs/guide.md", "docs/how-it-works.md", "docs/notes.md")]
COMMANDS = set(re.findall(r"^([a-z]+):.*## ", (ROOT / "Makefile").read_text(encoding="utf-8"), re.M))


def anchors(path):
    """The names that GitHub gives to a page's headings."""
    headings = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


class DocsTest(unittest.TestCase):
    def test_the_commands_exist(self):
        for path in DOCS:
            for command in re.findall(r"(?:`|^)make ([a-z]+)", path.read_text(encoding="utf-8"), re.M):
                self.assertIn(command, COMMANDS | {*SYSTEMS}, path.name)

    def test_the_readme_lists_every_command(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for command in COMMANDS - {"help"}:
            self.assertRegex(readme, rf"(?m)^\|.*`make {command}`.*\|", command)

    def test_the_guide_covers_every_console(self):
        guide = (ROOT / "docs/guide.md").read_text(encoding="utf-8")
        for name in SYSTEMS:
            self.assertRegex(guide, rf"(?m)^\| .*`{name}`", name)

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
