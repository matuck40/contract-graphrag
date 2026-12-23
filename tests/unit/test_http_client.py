"""The one HTTP client of the API (phase 11): who holds it, and that it closes."""

from contextlib import contextmanager, nullcontext

import httpx2
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import SecretStr

from contract_graphrag import clients
from contract_graphrag.chat.agent.agent import chat_model
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.clients import embeddings_client
from contract_graphrag.config import Settings
from contract_graphrag.database import PostgresSettings
from contract_graphrag.http_client import open_http_client
from contract_graphrag.neo4j_db.config import Neo4jSettings
from contract_graphrag.openarch.config import OpenArchSettings

SETTINGS = Settings(_env_file=None, openai_api_key="k")


def test_the_client_closes_when_the_block_ends():
    with open_http_client() as http:
        assert isinstance(http, httpx2.Client) and not http.is_closed
    assert http.is_closed


def test_the_openai_clients_use_the_given_http_client():
    http = httpx2.Client()
    assert embeddings_client(SETTINGS, 7, http)._client is http
    assert chat_model(SETTINGS, 7, http).root_client._client is http


class FakeSaver(InMemorySaver):
    """Postgres's place: the agent needs a real checkpointer class."""

    def ensure_tables(self):
        pass


def test_the_api_opens_one_http_client_and_closes_it_at_shutdown(monkeypatch):
    # Every external service is faked except the HTTP client itself; the
    # Neo4j driver connects only when used, so none is reached here.
    monkeypatch.setattr(clients, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(clients, "get_chat_settings", lambda: DEFAULT_LIMITS)
    monkeypatch.setattr(
        clients, "get_neo4j_settings", lambda: Neo4jSettings(_env_file=None, neo4j_password=SecretStr("p"))
    )
    monkeypatch.setattr(
        clients,
        "get_openarch_settings",
        lambda: OpenArchSettings(
            _env_file=None, openarch_url="http://openarch.test", openarch_user="u", openarch_password=SecretStr("p")
        ),
    )
    monkeypatch.setattr(
        clients, "get_postgres_settings", lambda: PostgresSettings(_env_file=None, postgres_url=SecretStr("x"))
    )

    @contextmanager
    def no_postgres(settings):
        with nullcontext(FakeSaver()) as saver:
            yield saver

    monkeypatch.setattr(clients, "open_checkpointer", no_postgres)

    with clients.open_clients() as opened:
        assert opened.openarch._http is opened.http  # OpenArch uses the shared client
        assert not opened.http.is_closed
    assert opened.http.is_closed  # closed when the lifespan ends
