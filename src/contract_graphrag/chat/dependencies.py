"""What POST /ask needs, given by FastAPI at each request (`Depends`).

Tests replace these with `app.dependency_overrides`.
"""

from typing import Annotated

from fastapi import Depends, Request

from contract_graphrag.chat.agent.agent import AgentAnswer, OnStep, ask
from contract_graphrag.chat.contract_names import ContractName, Names, contract_names
from contract_graphrag.chat.service import Ask, BusyThreads
from contract_graphrag.clients import Clients
from contract_graphrag.dependencies import get_clients


def get_busy(request: Request) -> BusyThreads:
    """The one lock of the app: every request shares it, or 409 never fires."""
    return request.app.state.busy


def get_ask(clients: Annotated[Clients, Depends(get_clients)]) -> Ask:
    """The agent with its memory: one question in one conversation."""

    def ask_with_memory(question: str, thread_id: str, on_step: OnStep) -> AgentAnswer:
        # If Postgres came up after the API, its tables are created now.
        clients.saver.ensure_tables()
        return ask(clients.agent, question, thread_id, clients.limits, on_step)

    return ask_with_memory


def get_names(clients: Annotated[Clients, Depends(get_clients)]) -> Names:
    """The lookup of contract names, on the app's Neo4j driver."""

    def names(doc_ids: set[str]) -> dict[str, ContractName]:
        return contract_names(doc_ids, driver=clients.driver)

    return names
