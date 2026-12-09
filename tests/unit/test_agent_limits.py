"""Step and time limits per question (spec 9.1), with the scripted LLM."""

import time

import pytest
from fake_llm import ScriptedLLM, call, final
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from contract_graphrag.agent.agent import AgentLimitError, ask, build_agent
from contract_graphrag.agent.tools import build_tools
from contract_graphrag.config import Settings


def settings(**limits) -> Settings:
    return Settings(_env_file=None, openarch_url="x", openarch_user="u", openarch_password="p",
                    openai_api_key="k", neo4j_password="n", **limits)


class Count(BaseModel):
    count: int


def slow_count(party: str, *, driver) -> Count:
    """Count contracts, slowly."""
    time.sleep(0.2)
    return Count(count=3)


def tools():
    return build_tools({"driver": None}, functions=[slow_count])


def loop_forever(n=50):
    # An LLM that never stops asking for the tool.
    return [call("slow_count", call_id=f"call_{i}", party="Excite") for i in range(n)]


def test_it_stops_after_the_step_limit():
    s = settings(agent_recursion_limit=6, agent_timeout_s=60)
    agent = build_agent(tools(), s, model=ScriptedLLM(script=loop_forever()))
    with pytest.raises(AgentLimitError, match="6 steps"):
        ask(agent, "How many?", thread_id="t1", settings=s)


def test_it_stops_after_the_time_limit():
    s = settings(agent_recursion_limit=100, agent_timeout_s=0.5)
    agent = build_agent(tools(), s, model=ScriptedLLM(script=loop_forever()))
    started = time.monotonic()
    with pytest.raises(AgentLimitError, match="0.5 seconds"):
        ask(agent, "How many?", thread_id="t1", settings=s)
    assert time.monotonic() - started < 0.5 + 0.5  # at most one step over


def test_the_conversation_goes_on_after_a_stop():
    # A stop can leave a tool call without its answer in the saved state;
    # the next question of the same thread must still work.
    s = settings(agent_recursion_limit=6, agent_timeout_s=60)
    llm = ScriptedLLM(script=[*loop_forever(3), final("Three contracts.")])
    agent = build_agent(tools(), s, model=llm, checkpointer=InMemorySaver())
    with pytest.raises(AgentLimitError):
        ask(agent, "How many?", thread_id="t1", settings=s)
    assert ask(agent, "How many, again?", thread_id="t1", settings=s).answer == "Three contracts."
