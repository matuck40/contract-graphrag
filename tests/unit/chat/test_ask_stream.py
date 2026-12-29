"""POST /ask/stream (spec 6.8): the steps as they happen, then the answer."""

import json
import threading

import pytest
from api_fakes import NAMES, answer, client
from neo4j.exceptions import ServiceUnavailable

from contract_graphrag.chat import service
from contract_graphrag.chat.agent.agent import AgentLimitError, Source, Step
from contract_graphrag.chat.schemas import ErrorEvent, StepEvent
from contract_graphrag.chat.service import BusyThreads

FILTER = Step(tool="filter_contracts", input={"party": "Excite, Inc."})
SEARCH = Step(tool="search_chunks", input={"query": "assignment"})


def stream(api, **body):
    response = api.post("/ask/stream", json={"question": "Which contracts?", "thread_id": "abc"} | body)
    assert response.status_code == 200
    return [json.loads(line) for line in response.text.splitlines()]


def test_the_steps_then_the_answer_of_post_ask():
    api = client(lambda q, t: answer(Source(chunk_id="c1", quote="Neither party may assign")), steps=[FILTER, SEARCH])
    *steps, last = stream(api)
    assert steps == [
        {"type": "step", "tool": "filter_contracts", "input": {"party": "Excite, Inc."}},
        {"type": "step", "tool": "search_chunks", "input": {"query": "assignment"}},
    ]
    assert last == {"type": "answer"} | api.post("/ask", json={"question": "q", "thread_id": "abc"}).json()


def test_a_new_thread_id_when_none_is_sent():
    assert len(stream(client(), thread_id=None)[-1]["thread_id"]) == 36


@pytest.mark.parametrize(
    "error", [AgentLimitError("no answer within 12 steps"), ServiceUnavailable("no route"), KeyError("secret")]
)
def test_an_error_is_the_last_line_with_what_post_ask_says(error):
    def ask(question, thread_id):
        raise error

    api = client(ask, steps=[FILTER])
    step, last = stream(api)
    plain = api.post("/ask", json={"question": "q", "thread_id": "abc"})
    assert step["type"] == "step"
    assert last == {"type": "error", "status": plain.status_code, "detail": plain.json()["detail"]}
    # The conversation takes questions again: another error, not a 409.
    assert stream(api)[-1]["status"] == plain.status_code


def test_an_invalid_question_is_still_422():
    assert client().post("/ask/stream", json={"question": " "}).status_code == 422


def test_a_step_is_sent_while_the_agent_still_works():
    release = threading.Event()

    def ask(question, thread_id, on_step):
        on_step(FILTER)
        assert release.wait(5)
        return answer()

    events = service.stream_answer(ask, BusyThreads(), lambda ids: NAMES, "q", "abc")
    try:
        assert next(events) == StepEvent(tool="filter_contracts", input={"party": "Excite, Inc."})
        assert not release.is_set()  # the step came, and the agent is not done
    finally:
        release.set()
    assert [e.type for e in events] == ["answer"]


def test_a_reader_who_leaves_does_not_stop_the_question():
    release, busy = threading.Event(), BusyThreads()

    def ask(question, thread_id, on_step):
        on_step(FILTER)
        assert release.wait(5)
        return answer()

    def names(ids):
        return NAMES

    events = service.stream_answer(ask, busy, names, "q", "abc")
    next(events)
    events.close()  # what the server does when the page is closed
    # Still answering: a second question waits, as with POST /ask.
    [refused] = service.stream_answer(ask, busy, names, "q", "abc")
    assert isinstance(refused, ErrorEvent) and refused.status == 409
    assert not busy.wait_all(timeout_s=0.05)
    release.set()
    assert busy.wait_all(timeout_s=5)  # it ended, and freed its conversation
    assert [e.type for e in service.stream_answer(ask, busy, names, "q", "abc")] == ["step", "answer"]


def test_the_schema_describes_the_lines():
    operation = client().get("/openapi.json").json()["paths"]["/ask/stream"]["post"]
    assert "application/jsonl" in operation["responses"]["200"]["content"]
