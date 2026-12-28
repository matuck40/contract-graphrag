"""One structured call, the same tests for both providers (phase 16, Task 3).

The real SDK clients run over a fake HTTP transport: the request each one
sends and the answer it reads are the real ones, with no network and no cost.
"""

import json

import anthropic
import httpx2
import openai
import pytest

from contract_graphrag.config import Settings
from contract_graphrag.ingestion.extraction.facts import ClauseVerdict
from contract_graphrag.ingestion.extraction.structured import (
    ClaudeLLM,
    ExtractionError,
    OpenAILLM,
    TokenUsage,
    extraction_llm,
)

FITS = json.dumps({"reason": "it does", "fits": True})


def claude_reply(text: str, stop: str = "end_turn") -> dict:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        # Thinking is on by default: the answer is not the first block.
        "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": text}],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {
            "input_tokens": 50,
            "output_tokens": 7,
            "cache_creation_input_tokens": 300,
            "cache_read_input_tokens": 2000,
        },
    }


def openai_reply(content: dict) -> dict:
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 0,
        "model": "gpt-5.4-mini",
        "status": "completed",
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "output": [
            {"type": "message", "id": "m", "role": "assistant", "status": "completed", "content": [content]},
        ],
        # OpenAI counts the cached tokens inside input_tokens.
        "usage": {
            "input_tokens": 2350,
            "input_tokens_details": {"cached_tokens": 2000},
            "output_tokens": 7,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": 2357,
        },
    }


def openai_text(text: str) -> dict:
    return openai_reply({"type": "output_text", "text": text, "annotations": []})


class Server:
    """A fake API: always the same answer; keeps the bodies it was sent."""

    def __init__(self, reply: dict | Exception, status: int = 200):
        self.reply, self.status, self.bodies = reply, status, []
        self.http = httpx2.Client(transport=httpx2.MockTransport(self._answer))

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        self.bodies.append(json.loads(request.content))
        if isinstance(self.reply, Exception):
            raise self.reply
        return httpx2.Response(self.status, json=self.reply)


def claude(server: Server) -> ClaudeLLM:
    client = anthropic.Anthropic(api_key="k", http_client=server.http, max_retries=0)
    return ClaudeLLM(client, "claude-haiku-5-5", effort="low", max_tokens=16000)


def gpt(server: Server) -> OpenAILLM:
    return OpenAILLM(openai.OpenAI(api_key="k", http_client=server.http, max_retries=0), "gpt-5.4-mini")


def ask(llm) -> ClauseVerdict:
    return llm.parse(instructions="Check it.", text="The clause.", shape=ClauseVerdict, what="chunk c7")


BOTH = pytest.mark.parametrize("build, reply", [(claude, claude_reply), (gpt, openai_text)], ids=["claude", "openai"])


@BOTH
def test_the_answer_comes_back_in_the_shape(build, reply):
    assert ask(build(Server(reply(FITS)))) == ClauseVerdict(reason="it does", fits=True)


@BOTH
@pytest.mark.parametrize("text", ['{"reason": "it d', '{"reason": "no verdict"}'], ids=["cut", "field missing"])
def test_an_answer_that_does_not_fit_names_the_chunk(build, reply, text):
    with pytest.raises(ExtractionError, match=r"chunk c7.*ClauseVerdict"):
        ask(build(Server(reply(text))))


@BOTH
def test_an_api_error_names_the_chunk(build, reply):
    with pytest.raises(ExtractionError, match="chunk c7"):
        ask(build(Server({"error": {"type": "overloaded_error", "message": "busy"}}, status=529)))
    with pytest.raises(ExtractionError, match="chunk c7"):
        ask(build(Server(httpx2.ConnectError("down"))))


def test_a_refusal_names_the_chunk():
    refused = openai_reply({"type": "refusal", "refusal": "no"})
    with pytest.raises(ExtractionError, match=r"chunk c7.*refus"):
        ask(gpt(Server(refused)))
    with pytest.raises(ExtractionError, match=r"chunk c7.*refus"):
        ask(claude(Server(claude_reply("", stop="refusal"))))


@pytest.mark.parametrize("stop", ["max_tokens", "schema_enforcement_failed", "model_context_window_exceeded"])
def test_claude_must_finish_even_when_the_text_is_valid(stop):
    # The JSON fits the shape, so only stop_reason tells that it is not the
    # whole answer; saved, it would be a graph that silently misses facts.
    with pytest.raises(ExtractionError, match=rf"chunk c7.*{stop}"):
        ask(claude(Server(claude_reply(FITS, stop=stop))))


@BOTH
def test_the_four_token_counts_are_kept_apart(build, reply):
    # Their prices differ. Both providers end up counted the same way.
    llm = build(Server(reply(FITS)))
    ask(llm)
    ask(llm)
    writes = 300 if build is claude else 0  # OpenAI does not report or charge writes
    fresh = 50 if build is claude else 350
    assert llm.usage == TokenUsage(
        calls=2, input_tokens=2 * fresh, cache_write_tokens=2 * writes, cache_read_tokens=4000, output_tokens=14
    )


def test_claude_tokens_of_a_failed_answer_are_counted_too():
    # They were paid for. (The OpenAI SDK raises before it returns the count.)
    llm = claude(Server(claude_reply('{"reason": "it d', stop="max_tokens")))
    with pytest.raises(ExtractionError):
        ask(llm)
    assert (llm.usage.calls, llm.usage.output_tokens) == (1, 7)


def test_the_claude_request():
    server = Server(claude_reply(FITS))
    ask(claude(server))
    (body,) = server.bodies
    assert "temperature" not in body  # any value is a 400 on these models
    assert (body["model"], body["max_tokens"]) == ("claude-haiku-5-5", 16000)
    # The instructions are the same on every chunk: written to the cache once, then read.
    assert body["system"] == [{"type": "text", "text": "Check it.", "cache_control": {"type": "ephemeral"}}]
    assert body["messages"] == [{"role": "user", "content": "The clause."}]
    assert body["output_config"]["effort"] == "low"
    assert set(body["output_config"]["format"]["schema"]["properties"]) == {"reason", "fits"}


def test_the_openai_request_is_the_one_of_before():
    server = Server(openai_text(FITS))
    ask(gpt(server))
    (body,) = server.bodies
    assert (body["model"], body["temperature"]) == ("gpt-5.4-mini", 0)
    assert (body["instructions"], body["input"]) == ("Check it.", "The clause.")
    assert body["text"]["format"]["name"] == "ClauseVerdict"


@pytest.mark.parametrize("model, kind", [("claude-sonnet-5-6", ClaudeLLM), ("gpt-5.4-mini", OpenAILLM)])
def test_the_extraction_model_chooses_the_provider(model, kind):
    settings = Settings(_env_file=None, openai_api_key="k", anthropic_api_key="a", extraction_model=model)
    llm = extraction_llm(settings)
    assert isinstance(llm, kind) and llm.model == model
