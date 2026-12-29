"""GET /contracts/{doc_id}/passage and /pdf: a source of an answer, read in
its contract (phase 19)."""

from pathlib import PurePath
from typing import Annotated
from urllib.parse import quote as url_quote

from fastapi import APIRouter, Depends, Query, Response

from contract_graphrag.contracts import service
from contract_graphrag.contracts.dependencies import StoredContract, stored_contract
from contract_graphrag.contracts.exceptions import PassageNotFound
from contract_graphrag.contracts.schemas import Passage

router = APIRouter(
    prefix="/contracts/{doc_id}",
    responses={
        404: {"description": "No such contract, or no such passage in it"},
        503: {"description": "OpenArch is down"},
    },
)


# Plain `def`s: the OpenArch client is synchronous, so FastAPI runs them in
# worker threads instead of blocking the server.
@router.get("/passage", summary="Read a contract, cut at a quote")
def get_passage(
    contract: Annotated[StoredContract, Depends(stored_contract)],
    chunk_id: str,
    quote: Annotated[str, Query(min_length=1, max_length=4000)],  # a chunk has at most 3,000 characters
) -> Passage:
    text = service.join_chunks(PurePath(contract.filename).stem, contract.chunks())
    found = service.find_passage(text, chunk_id, quote)
    if found is None:
        raise PassageNotFound()
    before, as_written, after = found
    return Passage(filename=contract.filename, before=before, quote=as_written, after=after)


@router.get("/pdf", summary="The contract's original PDF", response_class=Response)
def get_pdf(contract: Annotated[StoredContract, Depends(stored_contract)]) -> Response:
    headers = {
        # inline: shown in the browser. The name is encoded, so no character
        # of it can end the header early.
        "Content-Disposition": f"inline; filename*=UTF-8''{url_quote(contract.filename, safe='')}",
        "X-Content-Type-Options": "nosniff",  # a PDF, whatever its bytes look like
    }
    return Response(contract.pdf(), media_type="application/pdf", headers=headers)
