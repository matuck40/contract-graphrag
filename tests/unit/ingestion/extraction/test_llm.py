"""Tests for the questions the extraction asks (Task 4): the prompt, the text
and the shape each one sends. The LLM is a fake with the interface of
structured.py; the calls to OpenAI and Anthropic are tested in
test_structured.py.
"""

from contract_graphrag.config import Settings
from contract_graphrag.graph_model.schema import CLAUSE_CATEGORIES
from contract_graphrag.ingestion.extraction.facts import (
    ChunkFacts,
    ClauseFact,
    ContractHeader,
    PartyFact,
)
from contract_graphrag.ingestion.extraction.llm import extract_chunk, extract_header
from contract_graphrag.ingestion.extraction.prompt import CATEGORY_DEFINITIONS
from contract_graphrag.ingestion.extraction.structured import TokenUsage

CHUNK = {"id": "chunk-20", "index": 20, "section": "16. GENERAL", "text": "Neither party may assign"}
PARTIES = [
    PartyFact(name="Excite, Inc.", role="Excite", aliases=["Excite"], quote="Excite, Inc."),
    PartyFact(
        name="Vitamin Shoppe Industries Inc.",
        role="Client",
        aliases=["Client"],
        quote="Vitamin Shoppe Industries Inc.",
    ),
]


class FakeLLM:
    """Has the interface of structured.py; returns `result`, keeps the calls."""

    effort = None

    def __init__(self, result):
        self.model, self.usage = "test-model", TokenUsage()
        self.result, self.calls = result, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


def no_facts() -> ChunkFacts:
    return ChunkFacts(clauses=[], jurisdiction=None, term=None)


def test_header_is_returned_parsed():
    header = ContractHeader(
        title="Sponsorship Agreement",
        contract_type="Sponsorship",
        agreement_date=None,
        effective_date=None,
        parties=PARTIES,
        quote="SPONSORSHIP AGREEMENT",
    )
    llm = FakeLLM(header)
    assert extract_header(CHUNK, llm) == header
    assert llm.calls[0]["shape"] is ContractHeader


def test_chunk_facts_are_returned_parsed():
    facts = ChunkFacts(
        clauses=[
            ClauseFact(
                category="Anti-Assignment",
                quote="Neither party may assign",
                binds=["Excite", "Client"],
                benefits=["Excite", "Client"],
            )
        ],
        jurisdiction=None,
        term=None,
    )
    llm = FakeLLM(facts)
    assert extract_chunk(CHUNK, PARTIES, llm) == facts
    assert llm.calls[0]["shape"] is ChunkFacts


def test_chunk_prompt_lists_the_parties_and_aliases():
    llm = FakeLLM(no_facts())
    extract_chunk(CHUNK, PARTIES, llm)
    sent = llm.calls[0]["text"]
    for name in ("Excite, Inc.", "Vitamin Shoppe Industries Inc.", "Client"):
        assert name in sent
    assert CHUNK["text"] in sent


def test_instructions_list_every_clause_category():
    llm = FakeLLM(no_facts())
    extract_chunk(CHUNK, PARTIES, llm)
    instructions = llm.calls[0]["instructions"]
    assert all(category in instructions for category in CLAUSE_CATEGORIES)


def test_every_category_is_sent_with_its_cuad_definition():
    # The first Vitamin Shoppe run over-extracted (Task 6 review): a bare
    # category name let the model guess, so each one now carries CUAD's own
    # description, the one the annotators followed.
    assert set(CATEGORY_DEFINITIONS) == set(CLAUSE_CATEGORIES)
    llm = FakeLLM(no_facts())
    extract_chunk(CHUNK, PARTIES, llm)
    instructions = llm.calls[0]["instructions"]
    assert all(f"- {name}: {text}" in instructions for name, text in CATEGORY_DEFINITIONS.items())


def test_extraction_model_setting_has_a_default():
    # EXTRACTION_MODEL may be left out of .env; the default is the model
    # chosen at the Task 4 review of phase 2.
    assert Settings.model_fields["extraction_model"].default == "gpt-5.4-mini"
