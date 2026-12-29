"""The agent on Claude (phase 16, Task 4): the real ChatAnthropic over a fake
HTTP transport, so the requests checked here are the ones it really sends."""

import json
from itertools import pairwise

import anthropic
import httpx2
import pytest
from api_fakes import client
from fake_clients import unused_clients
from http_fakes import Server, claude_reply
from langchain_anthropic import ChatAnthropic
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from contract_graphrag.chat.agent.agent import IncompleteAnswerError, ask, build_agent, chat_model
from contract_graphrag.chat.agent.tools import build_tools
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.config import Settings
from contract_graphrag.conversations.service import turns
from contract_graphrag.evaluation.experiment import run_question

SETTINGS = Settings(_env_file=None, openai_api_key="k", anthropic_api_key="a", llm_model="claude-haiku-5-5")
ANSWER = json.dumps({"answer": "Three contracts.", "sources": []})


@tool
def filter_contracts(party: str) -> str:
    """Count the contracts of a party."""
    return '{"count": 3}'


def agent_on(server: Server, tools=None, **kwargs):
    model = chat_model(SETTINGS, 7, server.http)
    return build_agent(tools or [filter_contracts], SETTINGS, model=model, **kwargs)


def test_the_model_name_chooses_the_chat_model():
    http = httpx2.Client()
    claude = chat_model(SETTINGS, 7, http)
    assert isinstance(claude, ChatAnthropic)
    assert claude._client._client is http  # the shared HTTP client
    assert (claude._client.timeout, claude._client.max_retries) == (7, 0)
    gpt = Settings(_env_file=None, openai_api_key="k", llm_model="gpt-5.4-mini")
    assert isinstance(chat_model(gpt, 7, http), ChatOpenAI)


def test_without_a_key_the_sdk_uses_the_sign_in(monkeypatch):
    # ANTHROPIC_AUTH_TOKEN stands in for the `ant auth login` sign-in: both
    # are what the SDK looks for once it has no key.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "signed-in")
    seen = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.headers.get("x-api-key"), request.headers.get("authorization")))
        return httpx2.Response(200, json=claude_reply("ok"))

    no_key = Settings(_env_file=None, openai_api_key="k", llm_model="claude-haiku-5-5")
    chat_model(no_key, 7, httpx2.Client(transport=httpx2.MockTransport(answer))).invoke("Hi")
    assert seen == [(None, "Bearer signed-in")]


def test_the_request_holds_only_our_four_tools():
    # Deep Agents looks its settings up by provider:model. Under the wrong
    # provider nothing fails: eight file tools join ours, on every step.
    server = Server(claude_reply(ANSWER))
    ask(agent_on(server, build_tools(unused_clients(SETTINGS))), "Hi?", "t1", DEFAULT_LIMITS)
    (body,) = server.bodies
    assert sorted(t["name"] for t in body["tools"]) == [
        "filter_contracts",
        "get_contract_details",
        "get_graph_context",
        "search_chunks",
    ]
    assert "temperature" not in body  # a 400 on these models
    assert body["max_tokens"] == 16000
    assert body["output_config"]["effort"] == "low"
    assert set(body["output_config"]["format"]["schema"]["properties"]) == {"answer", "sources"}


def test_a_tool_round_and_a_second_question_keep_the_history_unchanged():
    # Claude ties its thinking blocks to everything sent before them, so each
    # request must begin with the messages of the one before.
    server = Server(claude_reply(tool={"name": "filter_contracts", "input": {"party": "Excite"}}), claude_reply(ANSWER))
    agent = agent_on(server, checkpointer=InMemorySaver())
    first = ask(agent, "How many contracts bind Excite?", "t1", DEFAULT_LIMITS)
    assert (first.answer, first.tool_calls) == ("Three contracts.", ["filter_contracts"])
    ask(agent, "Are you sure?", "t1", DEFAULT_LIMITS)

    def bare(value):
        # cache_control may move to the newest message: it is not content.
        if isinstance(value, dict):
            return {k: bare(v) for k, v in value.items() if k != "cache_control"}
        return [bare(v) for v in value] if isinstance(value, list) else value

    def as_blocks(message):
        content = message["content"]
        return {**message, "content": [{"type": "text", "text": content}] if isinstance(content, str) else content}

    sent = [[bare(as_blocks(m)) for m in body["messages"]] for body in server.bodies]
    assert len(sent) == 3
    for earlier, later in pairwise(sent):
        assert later[: len(earlier)] == earlier
    assert [body["system"] for body in server.bodies[1:]] == [server.bodies[0]["system"]] * 2
    assert "thinking" in [block["type"] for block in sent[1][1]["content"]]  # sent back as it came

    # GET /conversations reads the saved answers past the thinking blocks.
    saved = agent.get_state({"configurable": {"thread_id": "t1"}}).values["messages"]
    assert [t.answer for t in turns(saved, lambda doc_ids: {})] == ["Three contracts.", "Three contracts."]


@pytest.mark.parametrize(
    "error, status", [(httpx2.ReadTimeout("slow"), 504), (httpx2.ConnectError("down"), 503)], ids=["timeout", "down"]
)
def test_a_claude_timeout_is_504_and_a_lost_connection_503(error, status):
    agent = agent_on(Server(error))
    api = client(lambda question, thread_id: ask(agent, question, thread_id, DEFAULT_LIMITS))
    assert api.post("/ask", json={"question": "Which contracts?"}).status_code == status


def test_a_dropped_connection_is_tried_once_more():
    # A reused connection the server had already closed: 3 of 240 questions
    # were lost to it in the first Haiku rounds (phase 17).
    dropped = httpx2.RemoteProtocolError("Server disconnected without sending a response.")
    server = Server(dropped, claude_reply(ANSWER))
    assert ask(agent_on(server), "How many?", "t1", DEFAULT_LIMITS).answer == "Three contracts."
    assert len(server.bodies) == 2


@pytest.mark.parametrize("error, calls", [(httpx2.ConnectError("down"), 2), (httpx2.ReadTimeout("slow"), 1)])
def test_a_service_down_fails_after_two_calls_and_a_timeout_after_one(error, calls):
    # A timeout tried again would last twice the time limit.
    server = Server(error)
    with pytest.raises(anthropic.APIConnectionError):
        ask(agent_on(server), "How many?", "t1", DEFAULT_LIMITS)
    assert len(server.bodies) == calls


def test_a_connection_that_drops_late_is_not_tried_again(monkeypatch):
    # Review finding 3: the second call has a whole time limit of its own, so
    # a drop near the end made one step last almost twice the limit. With the
    # window at 0 seconds, any drop is a late one.
    monkeypatch.setattr("contract_graphrag.chat.agent.agent.RETRY_WINDOW_S", 0, raising=False)
    server = Server(httpx2.RemoteProtocolError("Server disconnected without sending a response."))
    with pytest.raises(anthropic.APIConnectionError):
        ask(agent_on(server), "How many?", "t1", DEFAULT_LIMITS)
    assert len(server.bodies) == 1


@pytest.mark.parametrize("stop", ["max_tokens", "schema_enforcement_failed", "model_context_window_exceeded"])
def test_an_answer_claude_did_not_finish_is_neither_given_nor_saved(stop):
    # The JSON is valid: only stop_reason tells that it is not the whole answer.
    agent = agent_on(Server(claude_reply(ANSWER, stop=stop)), checkpointer=InMemorySaver())
    with pytest.raises(IncompleteAnswerError, match=stop):
        ask(agent, "How many?", "t1", DEFAULT_LIMITS)
    saved = agent.get_state({"configurable": {"thread_id": "t1"}}).values["messages"]
    assert [m.type for m in saved] == ["human"]


ERROR = {"type": "error", "error": {"type": "error", "message": "busy"}}


@pytest.mark.parametrize(
    "server",
    [
        Server(ERROR, status=429),
        Server(ERROR, status=400),
        Server(ERROR, status=529),
        Server(httpx2.ReadTimeout("slow")),
        Server(claude_reply("", stop="refusal")),
        Server(claude_reply('{"answer": "Thr', stop="max_tokens")),
        Server(claude_reply(ANSWER, stop="schema_enforcement_failed")),
    ],
    ids=["rate limit", "bad request", "overloaded", "timeout", "refusal", "cut off", "not the schema"],
)
def test_a_failed_question_keeps_its_reason_in_the_evaluation(server):
    agent = agent_on(server)
    out = run_question(lambda question: ask(agent, question, "t1", DEFAULT_LIMITS), "Anything?")
    assert out["answer"] is None and out["error"]
