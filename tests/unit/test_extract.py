"""Tests for extracting one whole contract (Task 6), with a fake LLM.

The fake client answers like the real one (client.responses.parse ->
response.output_parsed and response.usage) with facts written by hand, so
these tests need no network, no key and cost nothing. They check the order
of the calls (the header first, then every chunk), that the answers reach
the graph, and that the token meter adds up every call.
"""

import json
from types import SimpleNamespace

from contract_graphrag.extraction.extract import MeteredClient, extract_contract
from contract_graphrag.extraction.facts import (
    ChunkFacts,
    ClauseFact,
    ContractHeader,
    JurisdictionFact,
    PartyFact,
)

KEY = "vitaminshoppe-test"
CHUNKS = [
    {
        "id": "c0",
        "index": 0,
        "section": None,
        "text": 'Agreement between Excite, Inc. ("Excite") and Vitamin Shoppe Industries Inc. ("Client").',
    },
    {
        "id": "c1",
        "index": 1,
        "section": "16. GENERAL",
        "text": "Neither party may assign this Agreement. "
        "This Agreement is governed by the laws of the State of California.",
    },
]
HEADER = ContractHeader(
    title="Sponsorship Agreement",
    contract_type="Sponsorship",
    agreement_date=None,
    effective_date=None,
    parties=[
        PartyFact(name="Excite, Inc.", role="Excite", aliases=["Excite"], quote='Excite, Inc. ("Excite")'),
        PartyFact(
            name="Vitamin Shoppe Industries Inc.",
            role="Client",
            aliases=["Client"],
            quote='Vitamin Shoppe Industries Inc. ("Client")',
        ),
    ],
    quote="Agreement between Excite, Inc.",
)
CHUNK_1_FACTS = ChunkFacts(
    clauses=[
        ClauseFact(
            category="Anti-Assignment",
            quote="Neither party may assign this Agreement.",
            binds=["Excite", "Client"],
            benefits=["Excite", "Client"],
        )
    ],
    jurisdiction=JurisdictionFact(name="California", quote="the laws of the State of California"),
    term=None,
)
NO_FACTS = ChunkFacts(clauses=[], jurisdiction=None, term=None)


class FakeResponses:
    """Stands in for client.responses: the header for the header shape,
    otherwise the facts of the chunk whose text is in the input."""

    def __init__(self):
        self.calls = []  # (shape, input) of each call, in order

    def parse(self, **kwargs):
        shape, text = kwargs["text_format"], kwargs["input"]
        self.calls.append((shape, text))
        if shape is ContractHeader:
            answer = HEADER
        else:
            answer = CHUNK_1_FACTS if CHUNKS[1]["text"] in text else NO_FACTS
        usage = SimpleNamespace(input_tokens=100, output_tokens=10)
        return SimpleNamespace(output_parsed=answer, usage=usage)


def write_chunks(tmp_path):
    path = tmp_path / f"{KEY}.json"
    path.write_text(json.dumps(CHUNKS), encoding="utf-8")
    return path


def test_header_first_then_every_chunk(tmp_path):
    responses = FakeResponses()
    extract_contract(write_chunks(tmp_path), SimpleNamespace(responses=responses), model="test-model")

    shapes = [shape for shape, _ in responses.calls]
    assert shapes == [ContractHeader, ChunkFacts, ChunkFacts]  # 1 header + 2 chunks
    assert CHUNKS[0]["text"] in responses.calls[0][1]  # the header reads the first chunk


def test_answers_reach_the_graph(tmp_path):
    graph, report = extract_contract(
        write_chunks(tmp_path), SimpleNamespace(responses=FakeResponses()), model="test-model"
    )

    assert graph.contracts[0].doc_id == KEY  # the file name is the contract key
    assert {p.name for p in graph.parties} == {"Excite, Inc.", "Vitamin Shoppe Industries Inc."}
    assert [c.category for c in graph.clauses] == ["Anti-Assignment"]
    assert [j.name for j in graph.jurisdictions] == ["California"]
    assert report.discarded_quotes == [] and report.value_mismatches == []


def test_metered_client_adds_up_every_call(tmp_path):
    client = MeteredClient(SimpleNamespace(responses=FakeResponses()))
    extract_contract(write_chunks(tmp_path), client, model="test-model")

    assert (client.usage.calls, client.usage.input_tokens, client.usage.output_tokens) == (3, 300, 30)
