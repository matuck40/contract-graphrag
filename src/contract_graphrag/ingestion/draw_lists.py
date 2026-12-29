"""Split the 510 CUAD contracts into the test set, the dev set and a reserve.

Run once (phase 18, Task 8); it refuses to run again:
    uv run python -m contract_graphrag.ingestion.draw_lists

What: reads only file names and party names from master_clauses.csv, never a
contract, and draws the lists at random with a fixed seed.

Why by company: two contracts of the same company often share whole passages.
If one were tuned on and the other tested, the test would not be of unseen
contracts. So contracts tied by a company, directly or through a third one,
always go to the same side.
"""

import csv
import json
import random
import re
from collections import defaultdict

from contract_graphrag.graph_model.normalize import party_key
from contract_graphrag.ingestion.ingest import CUAD_DIR
from contract_graphrag.ingestion.subset import LISTS_PATH, match_key, pdfs_by_key

SEED = 18
HELDOUT = 30
DEV_NEW = 70

# How the first 30 contracts were chosen in phase 1: companies that appear in
# more than one contract, so that questions across contracts have answers. A
# contract joins when any of these names is in its parties or its file name.
FIRST_PARTIES = (
    "bellring",
    "premier nutrition",
    "cardlytics",
    "verticalnet",
    "federated",
    "excite",
    "bravatek",
    "leju",
    "yisheng",
)


def first_contracts(rows: list[dict[str, str]]) -> set[str]:
    """The keys of the 30 contracts of phases 1 to 17."""
    return {
        match_key(row["Filename"])
        for row in rows
        if any(party in f"{row['Parties']} {row['Filename']}".lower() for party in FIRST_PARTIES)
    }


def _filer(file_name: str) -> str:
    """The company that filed the contract, which starts the file name:
    "GSVINC_05_15_1998-EX-10..." or "Monsanto Company - Second..."."""
    return match_key(re.split(r"_\d|\s-\s", file_name)[0])


# How CUAD's party answers were read on the day of the draw. A copy on purpose:
# evaluation/cuad_truth.py reads them better since then, and with it the same
# seed would give other lists.
_DEFINED_TERM = re.compile(r'\([^()]*["“”][^()]*(?:\)|$)')
_BARE_TERM = re.compile(r'["“][^"“”]*["”]')
_TERM_LIST = re.compile(r"^(?:party\s+\w+[\s,]*(?:and\s+)?)+$", re.I)


def _parties_as_drawn(text: str) -> set[str]:
    while (stripped := _DEFINED_TERM.sub("", text)) != text:
        text = stripped
    names = (part.strip(" ,") for part in _BARE_TERM.sub("", text).split(";"))
    return {party_key(name) for name in names if name and not _TERM_LIST.match(name)}


def company_groups(rows: list[dict[str, str]]) -> list[list[str]]:
    """The contracts' keys, grouped so that no company is in two groups."""
    companies = {
        match_key(row["Filename"]): {f"filer {_filer(row['Filename'])}"}
        | {f"party {party}" for party in _parties_as_drawn(row["Parties-Answer"]) if re.search("[a-z]", party)}
        for row in rows
    }
    contracts_of = defaultdict(set)
    for key, names in companies.items():
        for name in names:
            contracts_of[name].add(key)

    # From each contract not yet placed, follow the companies to every other
    # contract they reach.
    groups, placed = [], set()
    for start in sorted(companies):
        if start in placed:
            continue
        group, to_visit = set(), [start]
        while to_visit:
            key = to_visit.pop()
            if key not in group:
                group.add(key)
                to_visit += [other for name in companies[key] for other in contracts_of[name]]
        placed |= group
        groups.append(sorted(group))
    return groups


def draw(
    groups: list[list[str]], first: set[str], seed: int, heldout: int = HELDOUT, dev_new: int = DEV_NEW
) -> dict[str, list[str]]:
    """The four lists. Whole groups are drawn in a random order; one that
    would not fit in what is left of a list is passed over."""
    # Contracts tied to the first ones are dev contracts whatever the draw.
    tied = [key for group in groups if first & set(group) for key in group if key not in first]
    free = sorted(sorted(group) for group in groups if not first & set(group))
    random.Random(seed).shuffle(free)  # noqa: S311 (a draw to repeat, not a secret)

    def take(size: int, chosen: list[str]) -> list[str]:
        for group in list(free):
            if len(chosen) + len(group) <= size:
                chosen += group
                free.remove(group)
        if len(chosen) != size:
            raise ValueError(f"{len(chosen)} contracts drawn, {size} wanted")
        return chosen

    # The test set first: nothing decided later can touch it.
    lists = {"heldout": take(heldout, []), "dev_first": list(first), "dev_new": take(dev_new, tied)}
    lists["reserve"] = [key for group in free for key in group]
    return {name: sorted(keys) for name, keys in lists.items()}


def main() -> None:
    if LISTS_PATH.exists():
        raise SystemExit(f"The lists are already drawn: {LISTS_PATH}. A second draw would spoil the test set.")
    with (CUAD_DIR / "master_clauses.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    pdfs = pdfs_by_key(CUAD_DIR)
    lists = {
        name: [pdfs[key].name for key in keys]
        for name, keys in draw(company_groups(rows), first_contracts(rows), SEED).items()
    }
    LISTS_PATH.write_text(
        json.dumps({"seed": SEED, "lists": lists}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(", ".join(f"{name} {len(names)}" for name, names in lists.items()), "->", LISTS_PATH)


if __name__ == "__main__":
    main()
