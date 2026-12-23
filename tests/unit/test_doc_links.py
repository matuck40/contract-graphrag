"""Every relative link and image of the Markdown docs points to a file that
exists: phase 15 moved sections between files, and a moved link is easy to
break without seeing it."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "docs" / "evaluation").glob("*.md"))]
# [text](target) and ![alt](target), and src="target" in the README's HTML.
LINK = re.compile(r"\]\(([^)\s]+)\)|src=\"([^\"]+)\"")


def broken(doc: Path) -> list[str]:
    found = []
    for match in LINK.finditer(doc.read_text()):
        target = (match.group(1) or match.group(2)).split("#")[0]
        if not target or re.match(r"[a-z]+:", target):  # a section link, or http(s): and mailto:
            continue
        if not (doc.parent / target).exists():
            found.append(target)
    return found


def test_every_relative_link_of_the_docs_exists():
    assert {str(doc.relative_to(ROOT)): broken(doc) for doc in DOCS if broken(doc)} == {}
