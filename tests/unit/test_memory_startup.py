"""The API must start while Postgres is still down (phase 7: in Kubernetes
every pod starts at once). Offline: nothing listens on port 1."""

import time

import psycopg
import pytest

from contract_graphrag.agent.memory import LazyPostgresSaver, open_checkpointer, ping_postgres
from contract_graphrag.config import Settings

DOWN = "postgresql://graphrag:x@127.0.0.1:1/graphrag"  # connection refused at once


def settings() -> Settings:
    return Settings(
        _env_file=None,
        openarch_url="x",
        openarch_user="u",
        openarch_password="p",
        openai_api_key="k",
        neo4j_password="n",
        postgres_url=DOWN,
    )


def test_the_checkpointer_opens_while_postgres_is_down():
    start = time.monotonic()
    with open_checkpointer(settings(), connect_timeout_s=0.5) as saver:
        assert time.monotonic() - start < 5  # it does not wait for Postgres
        # The health check says "down" quickly instead of hanging.
        with pytest.raises(psycopg.OperationalError):
            ping_postgres(saver, timeout_s=0.5)


class Counting(LazyPostgresSaver):
    """setup() fails while Postgres is "down", then counts the real runs."""

    def __init__(self, failures: int):
        super().__init__(conn=None)
        self.failures = failures
        self.runs = 0

    def setup(self):
        if self.failures:
            self.failures -= 1
            raise psycopg.OperationalError("connection refused")
        self.runs += 1


def test_the_tables_are_set_up_once_postgres_answers_and_only_once():
    saver = Counting(failures=2)
    for _ in range(2):
        with pytest.raises(psycopg.OperationalError):
            saver.ensure_tables()
    saver.ensure_tables()
    saver.ensure_tables()
    assert saver.runs == 1
