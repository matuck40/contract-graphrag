"""POST /ask: read the request, hand it to the service."""

import uuid

from fastapi import APIRouter, Request

from contract_graphrag.chat import service
from contract_graphrag.chat.schemas import AskRequest, AskResponse

router = APIRouter()


# A plain `def`: FastAPI runs it in a worker thread, so a slow agent does not
# block other requests.
@router.post("/ask", response_model=AskResponse)
def post_ask(body: AskRequest, request: Request) -> AskResponse:
    thread_id = body.thread_id or str(uuid.uuid4())
    state = request.app.state
    return service.answer_question(state.services.ask, state.busy, body.question, thread_id)
