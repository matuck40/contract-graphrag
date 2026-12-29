"""The text of a contract, put back together from its chunks, and the place
of a quote in it (phase 19).

Why the chunks: they are the text each quote was checked against, so the
quote is found in it exactly as the source check found it.
"""

import re
from dataclasses import dataclass

from contract_graphrag.chunks import CHUNK_OVERLAP, chunk_id


class MissingChunk(RuntimeError):
    """The chunks stored for a contract are not a whole contract."""


@dataclass(frozen=True)
class ContractText:
    text: str
    spans: dict[str, tuple[int, int]]  # chunk id → where its text starts and ends


def join_chunks(contract_key: str, chunks: dict[str, str]) -> ContractText:
    """The whole text, from the chunks by id, in any order. A gap is an error.
    Chunks missing at the end cannot be told: nothing stored says how many
    there should be (the ingestion checks that all were indexed)."""
    if not chunks:
        raise MissingChunk(f"{contract_key}: no chunks")
    text, previous = "", ""
    spans = {}
    for index in range(len(chunks)):
        # An id says nothing about the position, but it is computed from it.
        key = chunk_id(contract_key, index)
        if key not in chunks:
            raise MissingChunk(f"{contract_key}: chunk {index} of {len(chunks)} is missing")
        chunk = chunks[key]
        if len(chunk) > CHUNK_OVERLAP and previous.endswith(chunk[:CHUNK_OVERLAP]):
            start = len(text) - CHUNK_OVERLAP  # its beginning is already written
            text += chunk[CHUNK_OVERLAP:]
        else:
            text += "\n\n" if text else ""
            start = len(text)
            text += chunk
        spans[key] = (start, len(text))
        previous = chunk
    return ContractText(text, spans)


def find_passage(contract: ContractText, chunk: str, quote: str) -> tuple[str, str, str] | None:
    """The text before the quote, the quote as the contract writes it, and the
    text after; None if that chunk does not hold it. Whitespace is forgiven,
    as in the source check (graph_model/quotes.py)."""
    words = [re.escape(word) for word in quote.split()]
    if not words or chunk not in contract.spans:
        return None
    # Only inside its chunk: the same words may be elsewhere in the contract.
    match = re.compile(r"\s+".join(words)).search(contract.text, *contract.spans[chunk])
    if not match:
        return None
    return contract.text[: match.start()], match.group(), contract.text[match.end() :]
