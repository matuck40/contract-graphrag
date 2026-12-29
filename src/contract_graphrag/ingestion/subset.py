"""Select the CUAD contracts used by the project, by the name of a list.

The 510 contracts of CUAD are split once, in contract_lists.json (drawn by
draw_lists.py): the test set, the contracts the project may read and tune on,
and a reserve. Without a list name, everything works on the first 30.
"""

import json
import re
import unicodedata
from pathlib import Path

from contract_graphrag.config import ListName

# heldout: the test set, measured once and never tuned on. dev_first: the 30
# contracts of phases 1 to 17. dev_new: 70 more to read and tune on. reserve:
# not touched, a second test set for when this one is spent.
LISTS_PATH = Path(__file__).with_name("contract_lists.json")

# One file whose name in CUAD's table lacks its last words.
_OTHER_NAMES = {
    "harpoontherapeuticsinc 20200312 10 k ex 10 18 12051356 ex 10 18 development agreement option agreement": (
        "harpoontherapeuticsinc 20200312 10 k ex 10 18 12051356 ex 10 18 development agreement"
    ),
}


def match_key(file_name: str) -> str:
    """One key for a contract, from its name in master_clauses.csv or in the
    PDF folder: the two differ in case, in extension and in the signs a file
    name cannot hold ("MACY'S" in the table, "MACY_S" in the folder)."""
    stem = re.sub(r"\.pdf'?$", "", file_name.strip(), flags=re.I)
    plain = unicodedata.normalize("NFKC", stem).lower()
    key = " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())
    return _OTHER_NAMES.get(key, key)


def list_keys(name: ListName) -> set[str]:
    """The keys of the contracts in one list."""
    lists = json.loads(LISTS_PATH.read_text(encoding="utf-8"))["lists"]
    lists["dev"] = lists["dev_first"] + lists["dev_new"]
    return {match_key(file_name) for file_name in lists[name]}


def saved_files(folder: Path, name: ListName) -> list[Path]:
    """The JSON files of one list's contracts in a folder, sorted. Every list
    is saved in the same folders, one file per contract, so a command that
    read them all would mix the lists."""
    keys = list_keys(name)
    return sorted(p for p in folder.glob("*.json") if match_key(p.stem) in keys)


def pdfs_by_key(cuad_dir: Path) -> dict[str, Path]:
    """Every PDF of CUAD by its key. They sit in nested folders
    (Part_*/<contract type>/), with the extension as ".pdf" or ".PDF"."""
    pdfs = (p for p in (cuad_dir / "full_contract_pdf").rglob("*") if p.suffix.lower() == ".pdf")
    return {match_key(p.name): p for p in pdfs}


def select_subset(cuad_dir: Path, name: ListName = "dev_first") -> list[Path]:
    """The PDF paths of the contracts in one list, sorted, so every run
    ingests them in the same order."""
    pdfs = pdfs_by_key(cuad_dir)
    keys = list_keys(name)
    # A silently skipped contract would go unnoticed.
    if missing := sorted(keys - pdfs.keys()):
        raise FileNotFoundError(f"No PDF found for {'; '.join(missing)}")
    return sorted(pdfs[key] for key in keys)
