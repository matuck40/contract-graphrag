"""Tests for turning one contract's chunk facts into a graph (Task 5).

The facts are written by hand, shaped like what the LLM returns (Task 4),
so the tests need no API. Each test checks one rule of the merge: quotes
must be in their chunk, values must be in their quote, aliases resolve to
parties, one clause per category, and every edge keeps its source chunk.
"""

from contract_graphrag.extraction.build import build_contract_graph
from contract_graphrag.extraction.facts import (
    ChunkFacts,
    ClauseFact,
    ContractHeader,
    JurisdictionFact,
    PartyFact,
)
from contract_graphrag.extraction.schema import clause_id

KEY = "vitaminshoppe-test"
EXCITE = "Excite, Inc."
VS = "Vitamin Shoppe Industries Inc."

CHUNKS = [
    {
        "id": "c0",
        "text": 'SPONSORSHIP AGREEMENT entered into by and between Excite, Inc. ("Excite"),\n'
        'and Vitamin Shoppe Industries Inc. ("Client").',
    },
    {
        "id": "c1",
        "text": "Neither party may assign this Agreement without consent.\n"
        "This Agreement will be governed by the laws of the State of California.\n"
        "Client shall keep insurance at its own cost.",
    },
    {"id": "c2", "text": "Client grants to Excite a non-exclusive license to use the User Data."},
    {"id": "c3", "text": "Each party hereby grants to the other a license to use its trademarks."},
    {"id": "c4", "text": "This Agreement is governed by the laws of the State of Texas."},
]

HEADER = ContractHeader(
    title="Sponsorship Agreement",
    contract_type="Sponsorship",
    agreement_date=None,
    effective_date=None,
    parties=[
        PartyFact(name=EXCITE, role="Excite", aliases=["Excite"], quote='Excite, Inc. ("Excite")'),
        PartyFact(
            name=VS, role="Client", aliases=["Client"], quote='Vitamin Shoppe Industries Inc. ("Client")'
        ),
    ],
    quote="SPONSORSHIP AGREEMENT",
)


def facts(clauses=(), jurisdiction=None) -> ChunkFacts:
    return ChunkFacts(clauses=list(clauses), jurisdiction=jurisdiction, term=None)


def clause(category, quote, binds=(), benefits=()) -> ClauseFact:
    return ClauseFact(category=category, quote=quote, binds=list(binds), benefits=list(benefits))


def build(by_chunk: dict):
    """Build with empty facts for every chunk not given."""
    all_facts = {c["id"]: by_chunk.get(c["id"], facts()) for c in CHUNKS}
    return build_contract_graph(KEY, CHUNKS, HEADER, all_facts)


def edges(graph, rel_type: str) -> set[tuple[str, str]]:
    """(source, target) pairs of one relationship type."""
    return {(r.source, r.target) for r in graph.relationships if r.type == rel_type}


ANTI = clause("Anti-Assignment", "Neither party may assign this Agreement", ["Excite", "Client"], ["Excite", "Client"])


def test_header_gives_contract_parties_and_party_to():
    graph, report = build({})
    assert graph.contracts[0].doc_id == KEY
    assert {p.name for p in graph.parties} == {EXCITE, VS}
    roles = {r.source: r.role for r in graph.relationships if r.type == "PARTY_TO"}
    assert roles == {EXCITE: "Excite", VS: "Client"}


def test_party_named_only_by_mutual_phrase_is_kept():
    graph, report = build({"c1": facts([ANTI])})
    anti = clause_id(KEY, "Anti-Assignment")
    assert edges(graph, "BINDS") == {(anti, EXCITE), (anti, VS)}
    assert edges(graph, "BENEFITS") == {(anti, EXCITE), (anti, VS)}
    assert report.value_mismatches == []


def test_alias_resolves_to_party():
    lic = clause("License Grant", "Client grants to Excite a non-exclusive license", ["Client"], ["Excite"])
    graph, _ = build({"c2": facts([lic])})
    cid = clause_id(KEY, "License Grant")
    assert edges(graph, "BINDS") == {(cid, VS)}
    assert edges(graph, "BENEFITS") == {(cid, EXCITE)}


def test_fact_with_unverified_quote_is_discarded():
    # "can" instead of "may": a paraphrase is not in the chunk.
    paraphrase = clause("Anti-Assignment", "Neither party can assign this Agreement", ["Excite"], [])
    graph, report = build({"c1": facts([paraphrase])})
    assert graph.clauses == []
    assert len(report.discarded_quotes) == 1


def test_jurisdiction_not_in_its_quote_is_discarded():
    # The quote is real (chunk c4) but names Texas, not California.
    wrong = JurisdictionFact(name="California", quote="governed by the laws of the State of Texas")
    graph, report = build({"c4": facts(jurisdiction=wrong)})
    assert graph.jurisdictions == []
    assert edges(graph, "GOVERNED_BY") == set()
    assert len(report.value_mismatches) == 1


def test_party_not_named_in_its_clause_quote_is_dropped():
    # The insurance sentence names only Client; an edge to Excite has no proof.
    ins = clause("Insurance", "Client shall keep insurance at its own cost.", ["Client", "Excite"], [])
    graph, report = build({"c1": facts([ins])})
    assert edges(graph, "BINDS") == {(clause_id(KEY, "Insurance"), VS)}
    assert len(report.value_mismatches) == 1


def test_unknown_party_drops_only_that_edge():
    lic = clause("License Grant", "Client grants to Excite a non-exclusive license", ["Client", "Acme"], [])
    graph, report = build({"c2": facts([lic])})
    assert edges(graph, "BINDS") == {(clause_id(KEY, "License Grant"), VS)}
    assert report.unknown_parties == ["Acme"]


def test_same_category_in_two_chunks_gives_one_clause_with_union_of_edges():
    # The Vitamin Shoppe License Grant case (decision D2): a one-way license
    # in one chunk and a mutual one in another become one clause whose edges
    # are the union of both.
    one_way = clause("License Grant", "Client grants to Excite a non-exclusive license", ["Client"], ["Excite"])
    mutual = clause("License Grant", "Each party hereby grants to the other a license", ["Excite", "Client"], ["Excite", "Client"])
    graph, _ = build({"c2": facts([one_way]), "c3": facts([mutual])})
    cid = clause_id(KEY, "License Grant")
    assert len(graph.clauses) == 1
    assert graph.clauses[0].chunk_id == "c2"  # the first verified quote is kept
    assert edges(graph, "BINDS") == {(cid, VS), (cid, EXCITE)}
    assert edges(graph, "BENEFITS") == {(cid, EXCITE), (cid, VS)}


def test_every_relationship_has_the_chunk_id_of_its_fact():
    law = JurisdictionFact(name="California", quote="governed by the laws of the State of California")
    graph, _ = build({"c1": facts([ANTI], jurisdiction=law)})
    by_type = {}
    for r in graph.relationships:
        by_type.setdefault(r.type, set()).add(r.chunk_id)
    assert by_type == {"PARTY_TO": {"c0"}, "GOVERNED_BY": {"c1"}, "HAS_CLAUSE": {"c1"}, "BINDS": {"c1"}, "BENEFITS": {"c1"}}


def test_first_verified_jurisdiction_wins():
    texas = JurisdictionFact(name="Texas", quote="governed by the laws of the State of Texas")
    california = JurisdictionFact(name="California", quote="governed by the laws of the State of California")
    graph, _ = build({"c1": facts(jurisdiction=california), "c4": facts(jurisdiction=texas)})
    assert [j.name for j in graph.jurisdictions] == ["California"]


def test_clause_id_is_stable_across_runs():
    first, _ = build({"c1": facts([ANTI])})
    second, _ = build({"c1": facts([ANTI])})
    assert first.clauses[0].clause_id == second.clauses[0].clause_id == clause_id(KEY, "Anti-Assignment")


def header_with(parties) -> ContractHeader:
    return HEADER.model_copy(update={"parties": parties})


def test_party_listed_twice_is_kept_once():
    # The header naming one party twice crashed ContractGraph ("node key is
    # used twice") instead of being reported (review finding 6).
    twice = header_with([*HEADER.parties, HEADER.parties[0]])
    graph, report = build_contract_graph(KEY, CHUNKS, twice, {c["id"]: facts() for c in CHUNKS})
    assert sorted(p.name for p in graph.parties) == [EXCITE, VS]
    assert any("listed twice" in item for item in report.value_mismatches)


def test_party_without_role_is_dropped_and_reported():
    # PARTY_TO needs a role; an empty one crashed ContractGraph (finding 6).
    no_role = header_with([HEADER.parties[0].model_copy(update={"role": " "}), HEADER.parties[1]])
    graph, report = build_contract_graph(KEY, CHUNKS, no_role, {c["id"]: facts() for c in CHUNKS})
    assert [p.name for p in graph.parties] == [VS]
    assert any("no role" in item for item in report.value_mismatches)
