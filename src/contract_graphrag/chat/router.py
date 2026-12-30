"""POST /ask and POST /ask/stream: read the request, hand it to the service."""

import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends

from contract_graphrag.chat import service
from contract_graphrag.chat.contract_names import Names
from contract_graphrag.chat.dependencies import get_ask, get_busy, get_names
from contract_graphrag.chat.schemas import AskEvent, AskRequest, AskResponse
from contract_graphrag.chat.service import Ask, BusyThreads

router = APIRouter()


# A plain `def`: FastAPI runs it in a worker thread, so a slow agent does not
# block other requests.
@router.post("/ask", response_model=AskResponse)
def post_ask(
    body: AskRequest,
    ask: Annotated[Ask, Depends(get_ask)],  # clients already inside: the caller passes only question and thread_id
    busy: Annotated[BusyThreads, Depends(get_busy)],  # the shared tracker of busy threads; the service checks it (409)
    names: Annotated[Names, Depends(get_names)],  # doc_ids → title and parties, for the sources
) -> AskResponse:
    thread_id = body.thread_id or str(uuid.uuid4())
    return service.answer_question(ask, busy, names, body.question, thread_id)


# FastAPI sends each value of a route that yields as one line of JSON.
@router.post("/ask/stream")
def post_ask_stream(
    body: AskRequest,
    ask: Annotated[Ask, Depends(get_ask)],
    busy: Annotated[BusyThreads, Depends(get_busy)],
    names: Annotated[Names, Depends(get_names)],
) -> Iterator[AskEvent]:
    thread_id = body.thread_id or str(uuid.uuid4())
    yield from service.stream_answer(ask, busy, names, body.question, thread_id)
