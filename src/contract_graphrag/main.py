"""The API (spec 6): POST /ask and /ask/stream, GET /conversations/{thread_id}, GET /contracts/{doc_id}
and GET /health, and the web page at GET /.

    uv run uvicorn contract_graphrag.main:app

The lifespan opens the connections once at start-up (clients.py); each
endpoint gets what it needs through `Depends`, and tests replace those with
`app.dependency_overrides`.
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from contract_graphrag import clients
from contract_graphrag.chat.config import get_chat_settings
from contract_graphrag.chat.router import router as chat_router
from contract_graphrag.chat.service import BusyThreads
from contract_graphrag.contracts.router import router as contracts_router
from contract_graphrag.conversations.router import router as conversations_router
from contract_graphrag.exceptions import unexpected_error
from contract_graphrag.health.router import router as health_router
from contract_graphrag.logs import configure_logging, log_requests
from contract_graphrag.ui.router import router as ui_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Open the connections at start-up and close them at shutdown."""
    with clients.open_clients() as opened:
        app.state.clients = opened
        yield
        # A question whose reader left still has to end and be saved, and the
        # server waits only for open requests.
        await asyncio.to_thread(app.state.busy.wait_all, get_chat_settings().agent_timeout_s)


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(title="contract-graphrag", lifespan=lifespan)
    app.state.busy = BusyThreads()
    app.include_router(chat_router)
    app.include_router(conversations_router)
    app.include_router(contracts_router)
    app.include_router(health_router)
    app.include_router(ui_router)
    app.add_exception_handler(Exception, unexpected_error)
    app.middleware("http")(log_requests)  # a request id on every line
    return app


app = create_app()
