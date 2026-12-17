"""The API (spec 6) with fake services: no agent, no database, no cost."""

import json
import threading
from contextlib import contextmanager

import httpx
import openai
import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

import contract_graphrag.api.app as app_module
from contract_graphrag.agent.agent import AgentAnswer, AgentLimitError, Source, ToolResult
from contract_graphrag.api.app import Services, create_app, embeddings_client, tool_deps
from contract_graphrag.config import Settings
from contract_graphrag.tools.timeout import GraphQueryTimeout, TimedDriver

CLAUSE = "Neither party may assign this Agreement, in whole or in part"
RESULT = ToolResult(
    tool="filter_contracts",
    content=json.dumps(
        {"count": 1, "contracts": [{"doc_id": "doc-1", "quotes": [{"chunk_id": "c1", "text": CLAUSE}]}]}
    ),
)


def answer(*sources: Source) -> AgentAnswer:
    return AgentAnswer(
        answer="One contract.", sources=list(sources), tool_calls=["filter_contracts"], tool_results=[RESULT]
    )


def ok():
    return None


def client(ask=None, **checks) -> TestClient:
    services = Services(
        ask=ask or (lambda question, thread_id: answer()),
        checks=checks or {"neo4j": ok, "openarch": ok, "postgres": ok},
    )
    return TestClient(create_app(services), raise_server_exceptions=False)


def test_ask_returns_the_spec_shape_with_checked_sources():
    seen = {}

    def ask(question, thread_id):
        seen.update(question=question, thread_id=thread_id)
        return answer(
            Source(chunk_id="c1", quote="Neither party may assign"), Source(chunk_id="c1", quote="an invented sentence")
        )

    response = client(ask).post("/ask", json={"question": "Which contracts?", "thread_id": "abc"})
    assert response.status_code == 200
    assert response.json() == {
        "answer": "One contract.",
        "thread_id": "abc",
        "sources": [{"doc_id": "doc-1", "chunk_id": "c1", "quote": "Neither party may assign"}],
    }
    assert seen == {"question": "Which contracts?", "thread_id": "abc"}


def test_a_new_thread_id_when_none_is_sent():
    body = client().post("/ask", json={"question": "Which contracts?"}).json()
    assert len(body["thread_id"]) == 36  # a UUID


def test_an_answer_whose_sources_all_fail_says_so():
    ask = lambda question, thread_id: answer(Source(chunk_id="c1", quote="an invented sentence"))  # noqa: E731 (a one-line fake)
    body = client(ask).post("/ask", json={"question": "Which contracts?"}).json()
    assert body["sources"] == []
    assert "could not be verified" in body["answer"]


@pytest.mark.parametrize("question", ["", "   ", "x" * 2001])  # spaces only: review finding 6
def test_an_empty_or_too_long_question_is_422(question):
    assert client().post("/ask", json={"question": question}).status_code == 422


def test_the_limits_are_504():
    def ask(question, thread_id):
        raise AgentLimitError("no answer within 12 steps")

    response = client(ask).post("/ask", json={"question": "Which contracts?"})
    assert response.status_code == 504
    assert "12 steps" in response.json()["detail"]


def test_an_llm_timeout_is_504_not_503():
    # Review finding 1: openai's timeout error is a kind of connection error,
    # so it fell into the 503 group; it is the time limit, so 504.
    def ask(question, thread_id):
        raise openai.APITimeoutError(request=httpx.Request("POST", "https://api.openai.com/v1/responses"))

    assert client(ask).post("/ask", json={"question": "Which contracts?"}).status_code == 504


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


def test_a_service_down_is_503():
    def ask(question, thread_id):
        raise ServiceUnavailable("Unable to connect to localhost:7687")

    assert client(ask).post("/ask", json={"question": "Which contracts?"}).status_code == 503


def test_any_other_error_is_500_with_no_detail():
    def ask(question, thread_id):
        raise KeyError("structured_response")

    response = client(ask).post("/ask", json={"question": "Which contracts?"})
    assert response.status_code == 500
    assert "structured_response" not in response.text  # details go to the logs only


def test_a_second_question_while_the_thread_is_answering_is_409():
    started, release = threading.Event(), threading.Event()

    def ask(question, thread_id):
        started.set()
        release.wait(5)
        return answer()

    api = client(ask)
    first = {}
    worker = threading.Thread(target=lambda: first.update(r=api.post("/ask", json={"question": "a", "thread_id": "t"})))
    worker.start()
    assert started.wait(5)
    try:
        assert api.post("/ask", json={"question": "b", "thread_id": "t"}).status_code == 409
        assert api.post("/ask", json={"question": "c", "thread_id": "other"}).status_code == 200
    finally:
        release.set()
        worker.join(5)
    assert first["r"].status_code == 200
    # Once the first one is done, the thread takes questions again.
    assert api.post("/ask", json={"question": "d", "thread_id": "t"}).status_code == 200


def test_a_graph_query_past_its_time_limit_is_504():
    def ask(question, thread_id):
        raise GraphQueryTimeout("a graph query did not finish within 10 s")

    response = client(ask=ask).post("/ask", json={"question": "q"})
    assert response.status_code == 504
    assert "graph" in response.json()["detail"]


def test_health_ok():
    response = client().get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "neo4j": "ok", "openarch": "ok", "postgres": "ok"}


def test_health_names_the_service_that_is_down():
    def down():
        raise ServiceUnavailable("Unable to connect")

    response = client(neo4j=down, openarch=ok, postgres=ok).get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "down", "neo4j": "down", "openarch": "ok", "postgres": "ok"}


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
# runs it at start-up. These two pin what it does before it moves (phase 9).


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
