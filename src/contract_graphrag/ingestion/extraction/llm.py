"""The three questions the extraction asks an LLM.

What: extract_header (pass 1, on the first chunk), extract_chunk (pass 2,
on any chunk) and check_clause (the check of one extracted clause, Task 6b)
choose the instructions, the text and the shape of the answer. The call
itself, at OpenAI or Anthropic, is in structured.py.

Why each call says `what` it is about: a failure on one chunk must name the
chunk, so the run can report it and stop instead of writing a partial graph
silently (plan, Review Focus 5).
"""

from contract_graphrag.graph_model.schema import ClauseNode
from contract_graphrag.ingestion.extraction.facts import (
    ChunkFacts,
    ClauseVerdict,
    ContractDates,
    ContractHeader,
    PartyFact,
)
from contract_graphrag.ingestion.extraction.prompt import (
    CHECK_INSTRUCTIONS,
    CHUNK_INSTRUCTIONS,
    DATES_INSTRUCTIONS,
    HEADER_INSTRUCTIONS,
    check_input,
    chunk_input,
)
from contract_graphrag.ingestion.extraction.structured import StructuredLLM


def extract_header(chunks: list[dict], llm: StructuredLLM) -> ContractHeader:
    """Pass 1: title, dates and parties from these chunks (the preamble)."""
    return llm.parse(
        instructions=HEADER_INSTRUCTIONS,
        text="\n\n".join(chunk["text"] for chunk in chunks),
        shape=ContractHeader,
        what=f"chunk {chunks[0]['id']}",
    )


def extract_dates(chunks: list[dict], llm: StructuredLLM) -> ContractDates:
    """The agreement and effective dates, from the chunks of dates.opening_and_signatures."""
    return llm.parse(
        instructions=DATES_INSTRUCTIONS,
        text="\n\n".join(chunk["text"] for chunk in chunks),
        shape=ContractDates,
        what=f"dates, chunk {chunks[0]['id']}",
    )


def extract_chunk(chunk: dict, parties: list[PartyFact], llm: StructuredLLM) -> ChunkFacts:
    """Pass 2: clauses, governing law and term stated in one chunk."""
    return llm.parse(
        instructions=CHUNK_INSTRUCTIONS,
        text=chunk_input(chunk["text"], parties),
        shape=ChunkFacts,
        what=f"chunk {chunk['id']}",
    )


def check_clause(clause: ClauseNode, passage: str, llm: StructuredLLM) -> ClauseVerdict:
    """Task 6b: does this extracted clause fit its CUAD category? passage is
    the text of the chunk the clause was quoted from."""
    return llm.parse(
        instructions=CHECK_INSTRUCTIONS,
        text=check_input(clause.category, clause.text, passage),
        shape=ClauseVerdict,
        what=f"clause {clause.category} in chunk {clause.chunk_id}",
    )
