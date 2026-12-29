"""Tests for the draw of the contract lists (phase 18, Task 8)."""

import csv
import json

import pytest
from paths import CUAD_DIR

from contract_graphrag.ingestion import draw_lists
from contract_graphrag.ingestion.draw_lists import company_groups, draw, first_contracts
from contract_graphrag.ingestion.subset import LISTS_PATH, match_key


def row(name: str, parties: str) -> dict[str, str]:
    return {"Filename": f"{name}.pdf", "Parties": parties, "Parties-Answer": parties}


def test_contracts_that_share_a_company_are_one_group():
    rows = [
        row("ACME_01_02_2000-EX-1-SUPPLY", "Acme, Inc.; Beta LLC"),
        row("BETA_03_04_2001-EX-2-HOSTING", "Beta LLC; Gamma Corp."),  # shares Beta
        row("DELTA_05_06_2002-EX-3-SERVICE", "Delta Ltd."),
        row("DELTA_07_08_2003-EX-4-SERVICE", ""),  # no parties: tied by the filer's name
        row("OMEGA_09_10_2004-EX-5-LICENSE", "Omega Co."),
    ]
    sizes = sorted(len(group) for group in company_groups(rows))
    assert sizes == [1, 2, 2]


def test_the_draw_never_splits_a_group_and_puts_every_contract_in_one_list():
    groups = [["a1", "a2", "a3"], ["b1", "b2"], ["old1", "tied"], ["old2"], *[[f"s{i}"] for i in range(20)]]
    everyone = sorted(name for group in groups for name in group)
    for seed in range(30):
        lists = draw(groups, first={"old1", "old2"}, seed=seed, heldout=5, dev_new=6)
        assert {name: len(names) for name, names in lists.items() if name != "reserve"} == {
            "heldout": 5,
            "dev_first": 2,
            "dev_new": 6,
        }
        assert sorted(name for names in lists.values() for name in names) == everyone
        where = {name: ("dev" if key.startswith("dev") else key) for key, names in lists.items() for name in names}
        assert all(len({where[name] for name in group}) == 1 for group in groups)
        # A contract tied to one already read can never be a test contract.
        assert "tied" in lists["dev_new"]


def test_the_same_seed_gives_the_same_lists():
    groups = [[f"s{i}"] for i in range(40)]
    first = draw(groups, first={"s0"}, seed=18, heldout=5, dev_new=6)
    assert draw(list(reversed(groups)), first={"s0"}, seed=18, heldout=5, dev_new=6) == first
    assert draw(groups, first={"s0"}, seed=19, heldout=5, dev_new=6) != first


def test_the_lists_are_drawn_only_once(tmp_path, monkeypatch):
    path = tmp_path / "lists.json"
    path.write_text("{}")
    monkeypatch.setattr(draw_lists, "LISTS_PATH", path)
    with pytest.raises(SystemExit, match="already drawn"):
        draw_lists.main()
    assert path.read_text() == "{}"


# --- The saved lists ----------------------------------------------------------


def test_the_saved_lists_have_their_sizes_and_no_contract_twice():
    lists = json.loads(LISTS_PATH.read_text(encoding="utf-8"))["lists"]
    assert {name: len(names) for name, names in lists.items()} == {
        "heldout": 30,
        "dev_first": 30,
        "dev_new": 70,
        "reserve": 380,
    }
    assert len({match_key(name) for names in lists.values() for name in names}) == 510


@pytest.mark.skipif(not CUAD_DIR.exists(), reason="CUAD dataset not downloaded")
def test_the_saved_lists_are_the_draw_of_their_seed():
    # Nobody moved a contract by hand, and the first 30 are still the same.
    saved = json.loads(LISTS_PATH.read_text(encoding="utf-8"))
    with (CUAD_DIR / "master_clauses.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    again = draw(company_groups(rows), first_contracts(rows), seed=saved["seed"])
    assert {n: {match_key(c) for c in names} for n, names in saved["lists"].items()} == {
        n: set(names) for n, names in again.items()
    }
