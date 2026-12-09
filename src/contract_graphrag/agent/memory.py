"""Conversation memory: LangGraph's checkpointer on the Compose Postgres.

LangGraph saves the conversation of each thread_id after every graph step
and loads it again when the next question of that thread arrives (spec 5.4).
The agent never calls it as a tool; it is handed to build_agent.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg import Connection
from psycopg.rows import dict_row

from contract_graphrag.config import Settings

# Our own classes that end up in a checkpoint: the structured answer is saved
# with the conversation. LangGraph only rebuilds classes it was told about
# (a checkpoint row could otherwise make Python build any object), and will
# refuse unlisted ones in a future version.
SAVED_TYPES = [("contract_graphrag.agent.agent", "FinalAnswer"), ("contract_graphrag.agent.agent", "Source")]


@contextmanager
def open_checkpointer(settings: Settings) -> Iterator[PostgresSaver]:
    """A checkpointer on POSTGRES_URL, its tables created if missing; the
    connection closes when the `with` block ends."""
    if settings.postgres_url is None:
        raise RuntimeError("POSTGRES_URL is not set: the agent's memory needs Postgres (see .env.example)")
    # The same connection options as PostgresSaver.from_conn_string, which
    # cannot take a serializer.
    with Connection.connect(settings.postgres_url.get_secret_value(),
                            autocommit=True, prepare_threshold=0, row_factory=dict_row) as conn:
        saver = PostgresSaver(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=SAVED_TYPES))
        saver.setup()  # creates or migrates the checkpoint tables; safe to run every time
        yield saver
