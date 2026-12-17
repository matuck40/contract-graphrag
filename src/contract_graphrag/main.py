"""The API (spec 6): POST /ask and GET /health.

    uv run uvicorn contract_graphrag.main:app

The app gets its services (the agent and one health check per dependency)
from `real_services` when it starts; tests hand it fakes instead.
"""

from collections.abc import Callable, Generator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass

import openai
from fastapi import FastAPI
from neo4j import GraphDatabase

from contract_graphrag.agent.agent import AgentAnswer, ask, build_agent
from contract_graphrag.agent.memory import open_checkpointer, ping_postgres
from contract_graphrag.agent.tools import build_tools
from contract_graphrag.chat.router import router as chat_router
from contract_graphrag.chat.service import BusyThreads
from contract_graphrag.config import Settings, get_settings
from contract_graphrag.exceptions import unexpected_error
from contract_graphrag.health.router import router as health_router
from contract_graphrag.openarch import OpenArchClient
from contract_graphrag.tools.timeout import TimedDriver


@dataclass
class Services:
    ask: Callable[[str, str], AgentAnswer]  # (question, thread_id) → the agent's answer
    checks: dict[str, Callable[[], None]]  # dependency name → raises if it is down


def embeddings_client(settings: Settings) -> openai.OpenAI:
    """The OpenAI client search_chunks embeds questions with: like the chat
    model, one call may last at most the time limit, with no retry."""
    return openai.OpenAI(
        api_key=settings.openai_api_key.get_secret_value(), timeout=settings.agent_timeout_s, max_retries=0
    )


def tool_deps(driver, oa: OpenArchClient, settings: Settings) -> dict:
    """What the tools need. The driver gets a time limit on each query, so a
    stuck graph query ends as GraphQueryTimeout (504) instead of hanging."""
    return {
        "driver": TimedDriver(driver, settings.neo4j_query_timeout_s),
        "oa": oa,
        "settings": settings,
        "openai_client": embeddings_client(settings),
    }


@contextmanager
def real_services() -> Generator[Services]:
    """Open every connection once, build the agent, and close them on exit."""
    settings = get_settings()
    with (
        GraphDatabase.driver(
            settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value())
        ) as driver,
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
            checks={"neo4j": driver.verify_connectivity, "openarch": oa.ping, "postgres": lambda: ping_postgres(saver)},
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """At start-up, open the real services unless create_app was given some."""
    if hasattr(app.state, "services"):  # given ones, put there by create_app
        yield
        return
    with real_services() as real:
        app.state.services = real
        yield


def create_app(services: Services | None = None) -> FastAPI:
    """The app; with no services given, the lifespan opens the real ones."""
    app = FastAPI(title="contract-graphrag", lifespan=lifespan)
    if services is not None:
        app.state.services = services
    app.state.busy = BusyThreads()
    app.include_router(chat_router)
    app.include_router(health_router)
    app.add_exception_handler(Exception, unexpected_error)
    return app


app = create_app()
