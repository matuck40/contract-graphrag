"""End-to-end test: one real contract goes all the way in and is searched.

Vitamin Shoppe PDF -> parse -> clean -> chunks -> OpenAI embeddings ->
Parquet -> OpenArch -> search. This is phase 1's "done when".

Needs Docker Compose running, a real OPENAI_API_KEY in .env and the CUAD
data in data/raw. Costs about US$ 0.0003 per run (two OpenAI calls).
It uses the real "contracts" folder, not a throwaway one: chunk ids are
global in OpenArch, so a second copy of the contract elsewhere would take
the real one's chunks over. Ingesting again replaces the chunks in place.
"""

from pathlib import Path

import httpx
import pytest
from openai import OpenAI
from pydantic import ValidationError

from contract_graphrag.config import get_settings
from contract_graphrag.ingestion.ingest import ingest_contract
from contract_graphrag.ingestion.subset import select_subset
from contract_graphrag.openarch import ROOT_ID, OpenArchClient
from contract_graphrag.retrieval.search import search_chunks

pytestmark = pytest.mark.integration

CUAD_DIR = Path("data/raw/CUAD_v1")


@pytest.fixture
def settings():
    try:
        settings = get_settings()
    except ValidationError:
        pytest.skip("no .env with the OpenAI and OpenArch settings")
    try:
        httpx.get(settings.openarch_url, timeout=5)
    except httpx.TransportError:
        pytest.skip(f"OpenArch is not running at {settings.openarch_url}")
    if not CUAD_DIR.exists():
        pytest.skip("CUAD data not found in data/raw")
    return settings


def test_vitamin_shoppe_end_to_end(settings):
    oa = OpenArchClient.from_settings(settings)
    openai_client = OpenAI(api_key=settings.openai_api_key.get_secret_value())
    folder_id = oa.get_or_create(ROOT_ID, "SysFolder", "contracts")
    pdf = next(p for p in select_subset(CUAD_DIR) if "VITAMINSHOPPE" in p.name.upper())

    # 1. The whole pipeline for one contract.
    result = ingest_contract(pdf, folder_id, oa, openai_client, settings)
    assert result.n_chunks > 0

    # 2. Every chunk sent is in the index: asking for all of them, filtered
    #    to this contract, returns exactly that many (no silent zero rows).
    every_chunk = oa.vector_search([0.0] * 1023 + [1.0], limit=result.n_chunks, doc_id=result.doc_id)
    assert len(every_chunk) == result.n_chunks

    # 3. A real question finds real text: Excite is the sponsor in this contract.
    hits = search_chunks(
        "Who sponsors the Vitamin Shoppe area?",
        k=5,
        doc_id=result.doc_id,
        oa=oa,
        openai_client=openai_client,
        settings=settings,
    )
    assert len(hits) == 5
    assert all(h.doc_id == result.doc_id for h in hits)
    assert any("Excite" in h.text for h in hits)
