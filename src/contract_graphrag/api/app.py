"""The API (spec 6): POST /ask and GET /health.

    uv run uvicorn contract_graphrag.api.app:app

The app gets its services (the agent and one health check per dependency)
from `real_services` when it starts; tests hand it fakes instead.
"""

import logging
import threading
import uuid
from typing import Annotated
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass

import httpx
import openai
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from neo4j import GraphDatabase
from neo4j.exceptions import ServiceUnavailable, SessionExpired
from pydantic import BaseModel, StringConstraints

from contract_graphrag.agent.agent import AgentAnswer, AgentLimitError, ask, build_agent
from contract_graphrag.agent.memory import open_checkpointer, ping_postgres
from contract_graphrag.agent.sources import CheckedSource, check_sources
from contract_graphrag.agent.tools import build_tools
from contract_graphrag.config import Settings, get_settings
from contract_graphrag.openarch import OpenArchClient, OpenArchError
from contract_graphrag.tools.timeout import GraphQueryTimeout, TimedDriver

log = logging.getLogger(__name__)

# A dependency that cannot be reached: Neo4j, OpenArch, Postgres, or the
# OpenAI API itself. The client gets 503 ("try again later"), not 500.
SERVICE_ERRORS = (ServiceUnavailable, SessionExpired, psycopg.OperationalError, httpx.TransportError,
                  OpenArchError, openai.APIConnectionError)

UNVERIFIED = "\n\n(The sources given for this answer could not be verified, so none is shown.)"


@dataclass
class Services:
    ask: Callable[[str, str], AgentAnswer]  # (question, thread_id) → the agent's answer
    checks: dict[str, Callable[[], None]]  # dependency name → raises if it is down


class AskRequest(BaseModel):
    # Spaces are stripped first, so a question of spaces only is empty (422).
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    thread_id: str | None = None  # same thread_id = same conversation


class AskResponse(BaseModel):
    answer: str
    sources: list[CheckedSource]
    thread_id: str


def embeddings_client(settings: Settings) -> openai.OpenAI:
    """The OpenAI client search_chunks embeds questions with: like the chat
    model, one call may last at most the time limit, with no retry."""
    return openai.OpenAI(api_key=settings.openai_api_key.get_secret_value(),
                         timeout=settings.agent_timeout_s, max_retries=0)


def tool_deps(driver, oa: OpenArchClient, settings: Settings) -> dict:
    """What the tools need. The driver gets a time limit on each query, so a
    stuck graph query ends as GraphQueryTimeout (504) instead of hanging."""
    return {"driver": TimedDriver(driver, settings.neo4j_query_timeout_s), "oa": oa, "settings": settings,
            "openai_client": embeddings_client(settings)}


@contextmanager
def real_services() -> Iterator[Services]:
    """Open every connection once, build the agent, and close them on exit."""
    settings = get_settings()
    with (
        GraphDatabase.driver(settings.neo4j_uri,
                             auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value())) as driver,
        open_checkpointer(settings) as saver,
    ):
        oa = OpenArchClient.from_settings(settings)
        agent = build_agent(build_tools(tool_deps(driver, oa, settings)), settings, checkpointer=saver)

        def ask_with_memory(question: str, thread_id: str) -> AgentAnswer:
            # If Postgres came up after the API, its tables are created now.
            saver.ensure_tables()
            return ask(agent, question, thread_id, settings)

        yield Services(
            ask=ask_with_memory,
            checks={"neo4j": driver.verify_connectivity, "openarch": oa.ping,
                    "postgres": lambda: ping_postgres(saver)},
        )


def create_app(services: Services | None = None) -> FastAPI:
    """The app; with no services given, real_services() opens them at startup."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if services is not None:  # given ones are already in app.state
            yield
            return
        with real_services() as real:
            app.state.services = real
            yield

    app = FastAPI(title="contract-graphrag", lifespan=lifespan)
    if services is not None:
        app.state.services = services
    # Threads answering right now. Two runs on one thread would each save over
    # the other's memory, so a second question waits for the first (409).
    # One process only: several API workers would need a shared lock.
    busy: set[str] = set()
    busy_lock = threading.Lock()

    # A plain `def`: FastAPI runs it in a worker thread, so a slow agent does
    # not block other requests.
    @app.post("/ask", response_model=AskResponse)
    def post_ask(request: AskRequest) -> AskResponse:
        thread_id = request.thread_id or str(uuid.uuid4())
        with busy_lock:
            if thread_id in busy:
                raise HTTPException(409, "This conversation is still answering a question; try again when it is done.")
            busy.add(thread_id)
        try:
            result = app.state.services.ask(request.question, thread_id)
        except (AgentLimitError, GraphQueryTimeout) as error:
            raise HTTPException(504, f"The agent stopped: {error}.") from error
        except openai.APITimeoutError as error:
            # Checked before SERVICE_ERRORS: openai counts a timeout as a
            # connection error, but it is the time limit (spec 6.4).
            raise HTTPException(504, "The agent stopped: the language model did not answer in time.") from error
        except SERVICE_ERRORS as error:
            log.exception("a service is down")
            raise HTTPException(503, "A service the agent needs is unavailable; try again later.") from error
        finally:
            with busy_lock:
                busy.discard(thread_id)

        kept, dropped = check_sources(result.sources, result.tool_results)
        for reason in dropped:
            log.warning("source dropped (thread %s): %s", thread_id, reason)
        text = result.answer + (UNVERIFIED if result.sources and not kept else "")
        return AskResponse(answer=text, sources=kept, thread_id=thread_id)

    @app.get("/health")
    def get_health() -> JSONResponse:
        report = {}
        for name, check in app.state.services.checks.items():
            try:
                check()
                report[name] = "ok"
            except Exception:  # any failure means "down" here
                log.exception("health check failed: %s", name)
                report[name] = "down"
        ok = all(state == "ok" for state in report.values())
        return JSONResponse({"status": "ok" if ok else "down", **report}, status_code=200 if ok else 503)

    @app.exception_handler(Exception)
    async def unexpected(request, error: Exception) -> JSONResponse:
        # Details go to the logs (and LangSmith), never to the client (spec 6.4).
        log.exception("unexpected error on %s", request.url.path, exc_info=error)
        return JSONResponse({"detail": "Internal error."}, status_code=500)

    return app


app = create_app()
