"""What GET /conversations/{thread_id} needs: the thread's saved messages,
read before the route runs. Tests replace `get_clients` with
`app.dependency_overrides`."""

import logging
from typing import Annotated

from fastapi import Depends
from langchain_core.messages import AnyMessage

from contract_graphrag.clients import Clients
from contract_graphrag.conversations import repository
from contract_graphrag.conversations.exceptions import ConversationNotFound
from contract_graphrag.dependencies import get_clients
from contract_graphrag.exceptions import SERVICE_ERRORS, ServiceDown

log = logging.getLogger(__name__)


def valid_conversation(thread_id: str, clients: Annotated[Clients, Depends(get_clients)]) -> list[AnyMessage]:
    """The messages saved under `thread_id` (the path's); 404 when there are
    none, 503 when Postgres is down."""
    try:
        # If Postgres came up after the API, its tables are created now.
        clients.saver.ensure_tables()
        saved = repository.messages(clients.agent, thread_id)
    except SERVICE_ERRORS as error:
        log.exception("Postgres is down")
        raise ServiceDown() from error
    if saved is None:
        raise ConversationNotFound(thread_id)
    return saved
