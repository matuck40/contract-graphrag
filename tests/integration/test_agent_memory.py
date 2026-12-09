"""Conversation memory in the real Postgres, with the scripted LLM: no
OpenAI call, no cost. Each test uses its own thread_id and deletes it."""

import uuid

import pytest
from fake_llm import ScriptedLLM, final
from langgraph.checkpoint.serde import jsonplus

from contract_graphrag.agent.agent import ask, build_agent
from contract_graphrag.agent.memory import open_checkpointer
from contract_graphrag.config import get_settings

pytestmark = pytest.mark.integration


@pytest.fixture
def thread():
    thread_id = f"test-{uuid.uuid4()}"
    yield thread_id
    with open_checkpointer(get_settings()) as saver:
        saver.delete_thread(thread_id)


def contents(call) -> list[str]:
    return [m.content for m in call]


def test_the_second_question_sees_the_first(thread):
    settings = get_settings()
    llm = ScriptedLLM(script=[final("Three contracts."), final("Two of them.")])
    with open_checkpointer(settings) as saver:
        agent = build_agent([], settings, model=llm, checkpointer=saver)
        ask(agent, "How many contracts bind Excite?", thread_id=thread)
        ask(agent, "And which are under New York law?", thread_id=thread)
    second = contents(llm.sent[1])
    assert "How many contracts bind Excite?" in second
    assert any("Three contracts." in c for c in second)  # its own earlier answer


def test_memory_survives_a_restart(thread):
    # The reason for Postgres: the API can stop and start again.
    settings = get_settings()
    llm = ScriptedLLM(script=[final("Three contracts."), final("Two of them.")])
    with open_checkpointer(settings) as saver:
        ask(build_agent([], settings, model=llm, checkpointer=saver), "How many contracts bind Excite?", thread_id=thread)
    with open_checkpointer(settings) as saver:  # a new connection, a new agent
        ask(build_agent([], settings, model=llm, checkpointer=saver), "And under New York law?", thread_id=thread)
    assert "How many contracts bind Excite?" in contents(llm.sent[1])


def test_another_thread_starts_empty(thread):
    settings = get_settings()
    other = f"{thread}-other"
    llm = ScriptedLLM(script=[final("Three contracts."), final("Not found in the contracts.")])
    try:
        with open_checkpointer(settings) as saver:
            agent = build_agent([], settings, model=llm, checkpointer=saver)
            ask(agent, "How many contracts bind Excite?", thread_id=thread)
            ask(agent, "And under New York law?", thread_id=other)
        assert "How many contracts bind Excite?" not in contents(llm.sent[1])
    finally:
        with open_checkpointer(settings) as saver:
            saver.delete_thread(other)


def test_our_answer_type_is_allowed_in_the_checkpoint(thread, caplog, recwarn, monkeypatch):
    # LangGraph will refuse to load types it was not told about (a saved
    # checkpoint could otherwise make Python build any object).
    # It warns once per process: forget earlier warnings so this test sees its own.
    monkeypatch.setattr(jsonplus, "_warned_unregistered_types", set())
    settings = get_settings()
    llm = ScriptedLLM(script=[final("Three contracts."), final("Two of them.")])
    with open_checkpointer(settings) as saver:
        agent = build_agent([], settings, model=llm, checkpointer=saver)
        ask(agent, "How many contracts bind Excite?", thread_id=thread)
        ask(agent, "And under New York law?", thread_id=thread)  # loads the saved FinalAnswer
    said = caplog.text + " ".join(str(w.message) for w in recwarn)
    assert "unregistered type" not in said
