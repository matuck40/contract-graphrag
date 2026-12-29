"""The agent: Deep Agents with the four tools, our system prompt and a
structured final answer.

`create_deep_agent` builds the LangGraph graph (model ⇄ tools); we choose
the model, the tools, the prompt and the answer's shape. `ask` runs the
graph once for one question and returns what the API needs.
"""

import time
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2
import openai
from deepagents import HarnessProfile, create_deep_agent, register_harness_profile
from langchain.agents.middleware import ModelRequest, ModelResponse, wrap_model_call
from langchain.agents.structured_output import ProviderStrategy
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphRecursionError
from pydantic import BaseModel, Field, SecretStr

from contract_graphrag.chat.agent.prompt import SYSTEM_PROMPT
from contract_graphrag.chat.config import ChatSettings
from contract_graphrag.config import Settings, provider

# Deep Agents' own tools (files, shell, sub-agents). None of them helps with
# contracts, and their definitions cost about 2,600 tokens on every step
# (scripts/show_agent_tools.py), so the LLM is not shown them.
BUILT_IN_TOOLS = frozenset({"ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "execute", "task"})


class AgentLimitError(RuntimeError):
    """The question ran past the step or time limit (the API answers 504)."""


class IncompleteAnswerError(RuntimeError):
    """Claude stopped before the end of its answer; the message says why."""


class Source(BaseModel):
    chunk_id: str = Field(description="The chunk_id of the passage, as a tool returned it.")
    quote: str = Field(description="One sentence or less, copied word for word from that passage.")


class FinalAnswer(BaseModel):
    """The shape the LLM must end with (structured output)."""

    answer: str = Field(description="The answer, or a statement that it was not found in the contracts.")
    sources: list[Source] = Field(description="Every passage the answer relies on; empty if not found.")


class ToolResult(BaseModel):
    tool: str
    content: str  # the text the LLM read: the tool's JSON or an "Error: ..." line


class AgentAnswer(BaseModel):
    answer: str
    sources: list[Source]  # as the LLM wrote them; checked later (agent/sources.py)
    tool_calls: list[str]  # tool names in the order they were called: the path
    # Every tool result of the thread, earlier questions too: the LLM sees
    # them all and may cite any (the prompt says "in this conversation").
    tool_results: list[ToolResult]


class Step(BaseModel):
    """One tool call, as the LLM asked for it."""

    tool: str
    input: dict[str, Any]


# Told of each step just before its tool runs.
OnStep = Callable[[Step], None]


def chat_model(settings: Settings, timeout_s: float, http: httpx2.Client) -> ChatOpenAI | ChatAnthropic:
    """The chat model of LLM_MODEL, on the shared HTTP client `http`: OpenAI
    or Claude, by the model's name. One call may last at most the time limit
    (`timeout_s`): the client's own retries (two by default) would make a hung
    call last three times as long, so there are none (see retry_dropped)."""
    if provider(settings.llm_model) == "openai":
        return ChatOpenAI(
            model=settings.llm_model,
            temperature=0,
            timeout=timeout_s,
            max_retries=0,
            api_key=settings.openai_api_key.get_secret_value(),
            http_client=http,
        )
    # No temperature: these models answer any value but the default with a 400.
    return ChatAnthropic(
        model=settings.llm_model,
        effort=settings.llm_effort,
        max_tokens=settings.llm_max_tokens,
        timeout=timeout_s,
        max_retries=0,
        http_client=http,
        # Empty means no key: the SDK then finds an `ant auth login` sign-in.
        api_key=settings.anthropic_api_key or SecretStr(""),
    )


@wrap_model_call
def complete_answers_only(request: ModelRequest, handler: Callable[[ModelRequest], ModelResponse]) -> ModelResponse:
    """Refuse a reply Claude did not finish, even if its JSON is valid: only
    stop_reason tells. Checked inside the graph, so the reply is not saved in
    the conversation and no half-written tool call runs. (OpenAI's replies
    have no stop_reason: they pass.)"""
    response = handler(request)
    stop = response.result[-1].response_metadata.get("stop_reason")
    if stop not in (None, "end_turn", "tool_use"):
        raise IncompleteAnswerError(f"the model stopped at {stop}, no complete answer")
    return response


RETRY_WINDOW_S = 5


@wrap_model_call
def retry_dropped(request: ModelRequest, handler: Callable[[ModelRequest], ModelResponse]) -> ModelResponse:
    """One more call when the connection drops in the first seconds; then the
    error goes on (503). The second call has a whole time limit of its own, so
    after a late drop it could make the step last twice the limit."""
    start = time.monotonic()
    try:
        return handler(request)
    except (openai.APITimeoutError, anthropic.APITimeoutError):
        raise  # also a connection error for both SDKs, but not a drop
    except (openai.APIConnectionError, anthropic.APIConnectionError):
        if time.monotonic() - start > RETRY_WINDOW_S:
            raise
    return handler(request)


def build_agent(
    tools: list[BaseTool],
    settings: Settings,
    *,
    model: BaseChatModel,
    checkpointer: BaseCheckpointSaver | None = None,
    system_prompt: str = SYSTEM_PROMPT,
):
    """The compiled graph. `model` is chat_model(...) in the API, a scripted
    LLM in tests. Without a checkpointer there is no memory. `system_prompt`
    changes only for the plain RAG baseline (phase 6)."""
    # Deep Agents looks the profile up by provider:model when the graph is
    # built. A key that does not match is not an error: its own tools would
    # just join ours (test_agent_claude.py).
    name = f"{provider(settings.llm_model)}:{settings.llm_model}"
    register_harness_profile(name, HarnessProfile(excluded_tools=BUILT_IN_TOOLS))
    return create_deep_agent(
        model=model,
        tools=tools,
        system_prompt=system_prompt,
        # The last reply must be JSON in this shape, enforced by the provider itself.
        response_format=ProviderStrategy(FinalAnswer),
        middleware=[retry_dropped, complete_answers_only],
        checkpointer=checkpointer,
    )


def _answered(state: dict) -> bool:
    """True when this step was the final answer: the last message is the LLM's
    reply with no tool call. (structured_response alone is not enough: the
    saved state keeps the previous question's answer.)"""
    last = state["messages"][-1]
    return isinstance(last, AIMessage) and not last.tool_calls and "structured_response" in state


def ask(agent, question: str, thread_id: str, limits: ChatSettings, on_step: OnStep = lambda step: None) -> AgentAnswer:
    """Run the graph once (one question) in the conversation `thread_id`,
    within the step and time limits (spec 9.1)."""
    steps = limits.agent_recursion_limit
    seconds = limits.agent_timeout_s
    deadline = time.monotonic() + seconds
    state: dict = {}
    told = None  # the last LLM message whose tool calls were told
    try:
        # stream() hands over the state after every graph step, so the clock is
        # checked between steps; a step itself is bounded by the LLM's timeout.
        # LangGraph counts the steps and stops at recursion_limit.
        for state in agent.stream(
            {"messages": [HumanMessage(question)]},
            config={"configurable": {"thread_id": thread_id}, "recursion_limit": steps},
            stream_mode="values",
        ):
            # A final answer that arrives late is still kept: it is saved in the
            # thread already, and throwing it away would leave the thread
            # remembering a reply the user never saw.
            if time.monotonic() > deadline and not _answered(state):
                raise AgentLimitError(f"no answer within {seconds:g} seconds")
            # The graph hands over the LLM's tool calls before it runs them. A
            # middleware's step gives the same last message again: told once.
            last = state["messages"][-1]
            if isinstance(last, AIMessage) and last.id != told:
                told = last.id
                for tool_call in last.tool_calls:
                    on_step(Step(tool=tool_call["name"], input=tool_call["args"]))
    except GraphRecursionError as error:
        # The step limit can fire on a middleware's step after the final
        # answer: that answer is kept too, for the same reason.
        if not (state and _answered(state)):
            raise AgentLimitError(f"no answer within {steps} steps") from error
    # A stop can leave a tool call without its answer in the saved state; the
    # next question of the thread repairs it (Deep Agents' PatchToolCalls).
    # The state holds the whole conversation; this question's part starts at
    # its own (last) human message.
    messages = state["messages"]
    start = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    turn = messages[start:]
    final: FinalAnswer = state["structured_response"]
    return AgentAnswer(
        answer=final.answer,
        sources=final.sources,
        tool_calls=[c["name"] for m in turn if isinstance(m, AIMessage) for c in m.tool_calls],
        tool_results=[ToolResult(tool=m.name, content=m.content) for m in messages if isinstance(m, ToolMessage)],
    )
