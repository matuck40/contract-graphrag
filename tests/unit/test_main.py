"""The app as a whole: start-up (lifespan), the 500 handler, the wiring of the tools."""

from contextlib import contextmanager

from api_fakes import answer, client, ok
from fastapi.testclient import TestClient

import contract_graphrag.main as app_module
from contract_graphrag.config import Settings
from contract_graphrag.main import Services, create_app, embeddings_client, tool_deps
from contract_graphrag.tools.timeout import TimedDriver


def test_any_other_error_is_500_with_no_detail():
    def ask(question, thread_id):
        raise KeyError("structured_response")

    response = client(ask).post("/ask", json={"question": "Which contracts?"})
    assert response.status_code == 500
    assert "structured_response" not in response.text  # details go to the logs only


def test_the_embeddings_client_has_the_same_limit():
    client_ = embeddings_client(
        Settings(
            _env_file=None,
            openarch_url="x",
            openarch_user="u",
            openarch_password="p",
            openai_api_key="k",
            neo4j_password="n",
            agent_timeout_s=7,
        )
    )
    assert client_.max_retries == 0 and client_.timeout == 7


def test_the_tools_get_the_driver_with_the_query_time_limit():
    # Review finding 2 (phase 7): the API must hand the tools the timed driver,
    # not the plain one; a stuck graph query then ends as GraphQueryTimeout.
    settings = Settings(
        _env_file=None,
        openarch_url="x",
        openarch_user="u",
        openarch_password="p",
        openai_api_key="k",
        neo4j_password="n",
        neo4j_query_timeout_s=3,
    )
    plain_driver = object()
    deps = tool_deps(plain_driver, oa="oa", settings=settings)
    assert isinstance(deps["driver"], TimedDriver)
    assert deps["driver"].timeout_s == 3
    assert deps["oa"] == "oa" and deps["settings"] is settings and "openai_client" in deps


# The lifespan runs only when the client is used in a `with` block, as uvicorn
# runs it at start-up.


def test_given_services_are_used_and_the_real_ones_are_not_opened(monkeypatch):
    def no_real_services():
        raise AssertionError("the real services were opened")

    monkeypatch.setattr(app_module, "real_services", no_real_services)
    services = Services(ask=lambda question, thread_id: answer(), checks={"neo4j": ok})
    with TestClient(create_app(services)) as started:
        assert started.get("/health").json() == {"status": "ok", "neo4j": "ok"}


def test_with_no_services_the_lifespan_opens_and_closes_the_real_ones(monkeypatch):
    events = []
    services = Services(ask=lambda question, thread_id: answer(), checks={"postgres": ok})

    @contextmanager
    def fake_real_services():
        events.append("opened")
        yield services
        events.append("closed")

    monkeypatch.setattr(app_module, "real_services", fake_real_services)
    app = create_app()
    assert events == []  # nothing opens before start-up
    with TestClient(app) as started:
        assert events == ["opened"]
        assert app.state.services is services
        assert started.get("/health").json() == {"status": "ok", "postgres": "ok"}
    assert events == ["opened", "closed"]
