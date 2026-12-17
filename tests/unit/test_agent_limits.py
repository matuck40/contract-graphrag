"""Step and time limits per question (spec 9.1), with the scripted LLM."""

import time

import pytest
from fake_llm import ScriptedLLM, call, final
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from contract_graphrag.agent.agent import AgentLimitError, ask, build_agent, chat_model
from contract_graphrag.agent.tools import build_tools
from contract_graphrag.config import Settings


def settings(**limits) -> Settings:
    return Settings(
        _env_file=None,
        openarch_url="x",
        openarch_user="u",
        openarch_password="p",
        openai_api_key="k",
        neo4j_password="n",
        **limits,
    )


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
    with pytest.raises(AgentLimitError, match=r"0\.5 seconds"):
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


def test_one_llm_call_cannot_outlast_the_time_limit():
    # Review finding 1: the OpenAI client retries twice by default, so one
    # hung call took three times the limit. No retry, and the limit as timeout.
    model = chat_model(settings(agent_timeout_s=7))
    assert model.max_retries == 0
    assert model.request_timeout == 7


class SlowLLM(ScriptedLLM):
    """Each reply takes 0.3 seconds."""

    def _generate(self, *args, **kwargs):
        time.sleep(0.3)
        return super()._generate(*args, **kwargs)


def test_an_answer_that_arrives_just_late_is_kept():
    # Review finding 4: the final reply came after the deadline, the user got
    # 504, and the thread kept the answer the user never saw.
    s = settings(agent_recursion_limit=100, agent_timeout_s=0.1)
    agent = build_agent(tools(), s, model=SlowLLM(script=[final("Done.")]))
    assert ask(agent, "How many?", thread_id="t1", settings=s).answer == "Done."


def test_the_next_question_of_an_answered_thread_still_has_a_time_limit():
    # The saved state keeps the last answer; it must not switch the clock off.
    s = settings(agent_recursion_limit=100, agent_timeout_s=0.5)
    agent = build_agent(
        tools(), s, model=ScriptedLLM(script=[final("Done."), *loop_forever()]), checkpointer=InMemorySaver()
    )
    ask(agent, "First?", thread_id="t1", settings=s)
    with pytest.raises(AgentLimitError, match=r"0\.5 seconds"):
        ask(agent, "And now?", thread_id="t1", settings=s)
