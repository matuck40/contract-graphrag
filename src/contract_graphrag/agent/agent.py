"""The agent: Deep Agents with the four tools, our system prompt and a
structured final answer.

`create_deep_agent` builds the LangGraph graph (model ⇄ tools); we choose
the model, the tools, the prompt and the answer's shape. `ask` runs the
graph once for one question and returns what the API needs.
"""

from deepagents import HarnessProfile, create_deep_agent, register_harness_profile
from langchain.agents.structured_output import ProviderStrategy
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from pydantic import BaseModel, Field

from contract_graphrag.agent.prompt import SYSTEM_PROMPT
from contract_graphrag.config import Settings

# Deep Agents' own tools (files, shell, sub-agents). None of them helps with
# contracts, and their definitions cost about 2,600 tokens on every step
# (scripts/show_agent_tools.py), so the LLM is not shown them.
BUILT_IN_TOOLS = frozenset({"ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "execute", "task"})


class Source(BaseModel):
    chunk_id: str = Field(description="The chunk_id of the passage, as a tool returned it.")
    quote: str = Field(description="One sentence or less, copied word for word from that passage.")


class FinalAnswer(BaseModel):
    """The shape the LLM must end with (OpenAI structured output)."""

    answer: str = Field(description="The answer, or a statement that it was not found in the contracts.")
    sources: list[Source] = Field(description="Every passage the answer relies on; empty if not found.")


class ToolResult(BaseModel):
    tool: str
    content: str  # the text the LLM read: the tool's JSON or an "Error: ..." line


class AgentAnswer(BaseModel):
    answer: str
    sources: list[Source]  # as the LLM wrote them; checked later (agent/sources.py)
    tool_calls: list[str]  # tool names in the order they were called: the path
    tool_results: list[ToolResult]  # this question's only


def build_agent(tools: list[BaseTool], settings: Settings, *, model: BaseChatModel | None = None,
                checkpointer: BaseCheckpointSaver | None = None):
    """The compiled graph. `model` is for tests (a scripted LLM); by default
    the OpenAI model of LLM_MODEL. Without a checkpointer there is no memory."""
    if model is None:
        model = ChatOpenAI(model=settings.llm_model, temperature=0,
                           api_key=settings.openai_api_key.get_secret_value())
    # Deep Agents looks the profile up by provider:model when the graph is built.
    register_harness_profile(f"openai:{settings.llm_model}", HarnessProfile(excluded_tools=BUILT_IN_TOOLS))
    return create_deep_agent(
        model=model,
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        # The last reply must be JSON in this shape, enforced by OpenAI itself.
        response_format=ProviderStrategy(FinalAnswer),
        checkpointer=checkpointer,
    )


def ask(agent, question: str, thread_id: str) -> AgentAnswer:
    """Run the graph once (one question) in the conversation `thread_id`."""
    state = agent.invoke(
        {"messages": [HumanMessage(question)]},
        config={"configurable": {"thread_id": thread_id}},
    )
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
        tool_results=[ToolResult(tool=m.name, content=m.content) for m in turn if isinstance(m, ToolMessage)],
    )
