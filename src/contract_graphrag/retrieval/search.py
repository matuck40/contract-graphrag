"""Find the chunks closest in meaning to a question.

The question is embedded with the same model and size as the chunks (their
vectors are only comparable then), and OpenArch returns the nearest chunks.
The agent of phase 5 uses this as its vector search tool.
"""

from dataclasses import dataclass

from openai import OpenAI

from contract_graphrag.config import Settings
from contract_graphrag.ingestion.embeddings import embed_texts
from contract_graphrag.openarch import OpenArchClient


@dataclass
class ChunkHit:
    """One chunk found by a search, best first in the result list."""

    doc_id: str  # the contract it comes from
    chunk_id: str  # the stable chunk id (also used by the graph, phase 2)
    text: str
    score: float  # higher = closer to the question


def search_chunks(
    query: str,
    k: int = 5,
    doc_id: str | None = None,
    *,
    oa: OpenArchClient,
    openai_client: OpenAI,
    settings: Settings,
) -> list[ChunkHit]:
    """Return the k chunks closest to the question, optionally in one contract.

    The arguments after `*` must be given by name (oa=..., settings=...),
    which keeps calls readable.
    """
    [vector] = embed_texts(
        [query],
        client=openai_client,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
    )
    hits = oa.vector_search(vector, limit=k, doc_id=doc_id)
    # Turn OpenArch's JSON fields into a small, typed object.
    return [
        ChunkHit(
            doc_id=h["sysembed_docId"],
            chunk_id=h["sysembed_id"],
            text=h["sysembed_text"],
            score=h["sysembed_score"],
        )
        for h in hits
    ]
