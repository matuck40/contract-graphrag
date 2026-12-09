"""Conversation memory: LangGraph's checkpointer on the Compose Postgres.

LangGraph saves the conversation of each thread_id after every graph step
and loads it again when the next question of that thread arrives (spec 5.4).
The agent never calls it as a tool; it is handed to build_agent.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from contract_graphrag.config import Settings

# Our own classes that end up in a checkpoint: the structured answer is saved
# with the conversation. LangGraph only rebuilds classes it was told about
# (a checkpoint row could otherwise make Python build any object), and will
# refuse unlisted ones in a future version.
SAVED_TYPES = [("contract_graphrag.agent.agent", "FinalAnswer"), ("contract_graphrag.agent.agent", "Source")]


@contextmanager
def open_checkpointer(settings: Settings) -> Iterator[PostgresSaver]:
    """A checkpointer on POSTGRES_URL, its tables created if missing; the
    connections close when the `with` block ends.

    It holds a pool of connections, not one: the pool checks a connection
    before lending it and replaces a broken one, so a Postgres restart costs
    one failed question at most, not every question until the API restarts.
    It also lets two threads' questions use Postgres at the same time."""
    if settings.postgres_url is None:
        raise RuntimeError("POSTGRES_URL is not set: the agent's memory needs Postgres (see .env.example)")
    # The same connection options as PostgresSaver.from_conn_string, which
    # cannot take a serializer.
    options = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}
    with ConnectionPool(settings.postgres_url.get_secret_value(), kwargs=options, min_size=1, max_size=4,
                        check=ConnectionPool.check_connection) as pool:
        saver = PostgresSaver(pool, serde=JsonPlusSerializer(allowed_msgpack_modules=SAVED_TYPES))
        saver.setup()  # creates or migrates the checkpoint tables; safe to run every time
        yield saver


def ping_postgres(saver: PostgresSaver) -> None:
    """Raise unless Postgres answers, on a connection from the saver's pool
    (the API's /health)."""
    with saver.conn.connection() as conn:
        conn.execute("SELECT 1")
