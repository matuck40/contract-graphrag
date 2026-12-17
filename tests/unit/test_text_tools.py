"""The search_chunks tool, with OpenArch and the embedding call faked: no
network, no cost. The real search runs in tests/integration/test_search_tool.py."""

import json

import httpx
import pytest

from contract_graphrag.config import Settings
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.retrieval import search
from contract_graphrag.tools.inputs import ToolInputError
from contract_graphrag.tools.text_tools import search_chunks

HIT = {
    "sysembed_id": "0eab1602-0b39-5b5a-9f06-56c04e314ffd",
    "sysembed_docId": "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
    "sysembed_text": "Each party hereby grants to the other a non-exclusive license",
    "sysembed_score": 0.0328,
}


@pytest.fixture
def fake(monkeypatch):
    """OpenArch answers with one hit and records the requests; the question's
    embedding is a fixed short vector instead of an OpenAI call."""
    sent: list[httpx.Request] = []

    def answer(request):
        sent.append(request)
        return httpx.Response(200, json={"embeddings": [HIT]})

    oa = OpenArchClient("http://openarch.test", "user", "password")
    oa._http = httpx.Client(base_url="http://openarch.test", transport=httpx.MockTransport(answer))
    monkeypatch.setattr(search, "embed_texts", lambda texts, **kw: [[0.1, 0.2]])
    settings = Settings(
        openarch_url="x", openarch_user="u", openarch_password="p", openai_api_key="k", neo4j_password="n"
    )
    return {"oa": oa, "openai_client": None, "settings": settings}, sent


def test_search_returns_the_spec_shape(fake):
    deps, _sent = fake
    result = search_chunks("Who may use the other's trademarks?", **deps)
    assert result.model_dump(mode="json") == {
        "chunks": [
            {
                "text": HIT["sysembed_text"],
                "chunk_id": HIT["sysembed_id"],
                "doc_id": HIT["sysembed_docId"],
                "score": 0.0328,
            }
        ]
    }


def test_search_is_hybrid(fake):
    deps, sent = fake
    search_chunks("anti-assignment clause", k=3, **deps)
    body = json.loads(sent[0].content)
    assert body["chunkFTS"] == "anti-assignment clause"  # words, fused with the vector


def test_search_asks_for_more_candidates_and_keeps_k(fake, monkeypatch):
    # Approximate search with a doc filter goes wrong with a tiny limit, so
    # OpenArch is asked for at least 20 candidates and only k are kept.
    deps, sent = fake
    many = [dict(HIT, sysembed_id=f"chunk-{i}") for i in range(20)]
    deps["oa"]._http = httpx.Client(
        base_url="http://openarch.test",
        transport=httpx.MockTransport(lambda r: (sent.append(r), httpx.Response(200, json={"embeddings": many}))[1]),
    )
    result = search_chunks("anti-assignment clause", k=3, **deps)
    assert json.loads(sent[0].content)["limit"] == 20
    assert [c.chunk_id for c in result.chunks] == ["chunk-0", "chunk-1", "chunk-2"]


def test_search_bad_doc_id_or_k_never_reaches_openarch(fake):
    deps, sent = fake
    with pytest.raises(ToolInputError, match="doc_id"):
        search_chunks("x", doc_id="x' OR 1=1", **deps)
    with pytest.raises(ToolInputError, match="k must"):
        search_chunks("x", k=50, **deps)
    assert sent == []
