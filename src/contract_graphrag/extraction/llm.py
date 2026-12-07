"""The two extraction calls to the OpenAI API.

What: extract_header (pass 1, on the first chunk) and extract_chunk (pass 2,
on any chunk) send the instructions and the text, ask for a structured
response, and return the parsed Pydantic object.

Why the wrapping: a failure on one chunk must say which chunk, so the run can
report it and stop instead of writing a partial graph silently (plan, Review
Focus 5). A refusal (no parsed object) counts as a failure too.
"""

from typing import TypeVar

import openai
from pydantic import BaseModel, ValidationError

from contract_graphrag.extraction.facts import ChunkFacts, ContractHeader, PartyFact
from contract_graphrag.extraction.prompt import (
    CHUNK_INSTRUCTIONS,
    HEADER_INSTRUCTIONS,
    chunk_input,
)

T = TypeVar("T", bound=BaseModel)


class ExtractionError(RuntimeError):
    """The LLM could not give facts for one chunk; the message names it."""


def _parse(client, *, model: str, instructions: str, text: str, shape: type[T], chunk_id: str) -> T:
    """One structured call; any API error or refusal becomes ExtractionError."""
    try:
        response = client.responses.parse(
            model=model,
            instructions=instructions,
            input=text,
            text_format=shape,
            temperature=0,
        )
    except openai.OpenAIError as error:
        raise ExtractionError(f"chunk {chunk_id}: API error: {error}") from error
    except ValidationError as error:
        # The SDK parses the answer with pydantic: a cut-off answer or an
        # impossible value (a date such as 1998-02-30) fails here.
        raise ExtractionError(f"chunk {chunk_id}: the answer does not fit {shape.__name__}: {error}") from error
    if response.output_parsed is None:
        raise ExtractionError(f"chunk {chunk_id}: the model gave no parsed answer (refusal)")
    return response.output_parsed


def extract_header(chunk: dict, *, client, model: str) -> ContractHeader:
    """Pass 1: title, dates and parties from the first chunk (the preamble)."""
    return _parse(
        client,
        model=model,
        instructions=HEADER_INSTRUCTIONS,
        text=chunk["text"],
        shape=ContractHeader,
        chunk_id=chunk["id"],
    )


def extract_chunk(chunk: dict, parties: list[PartyFact], *, client, model: str) -> ChunkFacts:
    """Pass 2: clauses, governing law and term stated in one chunk."""
    return _parse(
        client,
        model=model,
        instructions=CHUNK_INSTRUCTIONS,
        text=chunk_input(chunk["text"], parties),
        shape=ChunkFacts,
        chunk_id=chunk["id"],
    )
