"""Tests for the load command's preparation steps (phase 3, Task 4).

Before anything is written to Neo4j: every contract must exist in OpenArch
(its id replaces the placeholder doc_id), names are normalized, and AMENDS
edges are built with OpenArch ids on both ends. A fake OpenArch client stands
in for the real one, so these tests need no server.
"""

from pathlib import Path

import pytest

from contract_graphrag.extraction.schema import ContractGraph
from contract_graphrag.graph.load import LoadError, amends_relationships, prepare, resolve_doc_ids
from contract_graphrag.openarch import ROOT_ID

FIXTURE = Path(__file__).parents[1] / "fixtures" / "vitamin_shoppe_expected.json"
VITAMIN = "VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT"
BASE = "FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT"
FIRST = BASE + "_AMENDMENT"


class FakeOpenArch:
    """find_child over a fixed tree: root -> "contracts" -> documents by name."""

    def __init__(self, documents: dict[str, str]):
        self.documents = documents  # document name -> id
        self.calls = []

    def find_child(self, parent_id: str, name: str) -> str | None:
        self.calls.append(name)
        if parent_id == ROOT_ID:
            return "folder-1" if name == "contracts" else None
        return self.documents.get(name)


def test_missing_document_is_named_before_any_write():
    oa = FakeOpenArch({f"{VITAMIN}.pdf": "oa-vitamin"})
    pdf_names = {VITAMIN: f"{VITAMIN}.pdf", BASE: f"{BASE}.PDF", FIRST: f"{FIRST}.PDF"}
    with pytest.raises(LoadError) as error:
        resolve_doc_ids(oa, pdf_names)
    # Every missing contract is named at once, not only the first one.
    assert BASE in str(error.value) and FIRST in str(error.value)


def test_upper_case_pdf_extension_is_found():
    # CUAD mixes ".pdf" and ".PDF": the real file name is what OpenArch knows.
    oa = FakeOpenArch({f"{BASE}.PDF": "oa-base"})
    assert resolve_doc_ids(oa, {BASE: f"{BASE}.PDF"}) == {BASE: "oa-base"}


def test_doc_id_is_swapped_in_nodes_and_edges():
    graph = ContractGraph.model_validate_json(FIXTURE.read_text())
    (out,) = prepare({VITAMIN: graph}, {VITAMIN: "oa-vitamin"})

    assert [c.doc_id for c in out.contracts] == ["oa-vitamin"]
    ends = {r.source for r in out.relationships} | {r.target for r in out.relationships}
    assert VITAMIN not in ends and "oa-vitamin" in ends
    assert out.counts() == graph.counts()


def test_amends_relationships_use_openarch_ids():
    rels = amends_relationships(
        [VITAMIN, BASE, FIRST],
        {VITAMIN: "oa-v", BASE: "oa-base", FIRST: "oa-first"},
        {FIRST: "chunk-0-of-first"},
    )
    assert [(r.type, r.source, r.target, r.chunk_id) for r in rels] == [
        ("AMENDS", "oa-first", "oa-base", "chunk-0-of-first")
    ]
