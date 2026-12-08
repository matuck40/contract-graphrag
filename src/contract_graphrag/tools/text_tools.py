"""The text tool of the agent (spec 5, tool 1): hybrid search on OpenArch.

A thin layer over retrieval/search.py: it checks the LLM's arguments and
returns a Pydantic model, like the graph tools, so all four tools answer in
the same way.
"""

from openai import OpenAI
from pydantic import BaseModel

from contract_graphrag.config import Settings
from contract_graphrag.openarch import OpenArchClient
from contract_graphrag.retrieval import search
from contract_graphrag.tools.inputs import check_doc_id, check_k


class ChunkResult(BaseModel):
    text: str
    chunk_id: str  # cite it; get_graph_context takes it
    doc_id: str  # the contract; get_contract_details takes it
    score: float  # rank score of the hybrid search: higher is better, about 0.01 to 0.03


class SearchResult(BaseModel):
    chunks: list[ChunkResult]  # best first


def search_chunks(
    query: str,
    k: int = 5,
    doc_id: str | None = None,
    *,
    oa: OpenArchClient,
    openai_client: OpenAI,
    settings: Settings,
) -> SearchResult:
    """The k chunks that best match the question (description: Task 7)."""
    k = check_k(k)
    if doc_id is not None:
        doc_id = check_doc_id(doc_id)  # a bad id stops here, before OpenArch
    hits = search.search_chunks(query, k, doc_id, oa=oa, openai_client=openai_client, settings=settings)
    return SearchResult(chunks=[ChunkResult(text=h.text, chunk_id=h.chunk_id, doc_id=h.doc_id, score=h.score)
                                for h in hits])
