"""Print what a Deep Agents agent sends to the LLM: the system prompt and the
tool definitions, first with the defaults, then with the built-in tools
switched off as the project does. No LLM call: a fake model records what it
is given and answers "ok".

    uv run python scripts/show_agent_tools.py [--model claude-haiku-5-5]
"""

import argparse
import json

from deepagents import HarnessProfile, create_deep_agent, register_harness_profile
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field

from contract_graphrag.config import provider


class RecordingModel(BaseChatModel):
    """Stands in for the LLM: keeps the tools and messages it receives."""

    model_name: str
    seen_tools: list = Field(default_factory=list)
    seen_messages: list = Field(default_factory=list)

    def _get_ls_params(self, stop=None, **kwargs):
        # Deep Agents picks a profile by provider:model, read from here.
        return {"ls_provider": provider(self.model_name), "ls_model_name": self.model_name}

    @property
    def _llm_type(self) -> str:
        return "recording"

    def bind_tools(self, tools, **kwargs):
        # The agent calls this once per step to attach the tool definitions.
        self.seen_tools[:] = [convert_to_openai_tool(t) for t in tools]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen_messages[:] = messages
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])


# Deep Agents' own tools (files, shell, sub-agents): none of them helps to
# answer a question about contracts.
BUILT_IN = frozenset({"ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "execute", "task"})


def show(title: str, model_name: str) -> None:
    model = RecordingModel(model_name=model_name, seen_tools=[], seen_messages=[])
    agent = create_deep_agent(model=model, system_prompt="(our system prompt goes here)")
    agent.invoke({"messages": [{"role": "user", "content": "hello"}]})
    print(f"\n##### {title} #####")

    system = model.seen_messages[0].content
    print(f"=== System prompt: {len(system):,} characters ===")
    print(system)
    print(f"\n=== {len(model.seen_tools)} tools ===")
    for tool in model.seen_tools:
        fn = tool["function"]
        size = len(json.dumps(tool))
        args = ", ".join(fn["parameters"].get("properties", {}))
        print(f"- {fn['name']}({args})  [{size:,} chars]")
    total = len(system) + sum(len(json.dumps(t)) for t in model.seen_tools)
    print(f"\nSent on every step before any question: about {total:,} characters (~{total // 4:,} tokens)")


def main() -> None:
    args = argparse.ArgumentParser(description="Print what the agent sends to the LLM on every step.")
    args.add_argument("--model", default="claude-haiku-5-5")
    name = args.parse_args().model
    show("Defaults", name)
    register_harness_profile(f"{provider(name)}:{name}", HarnessProfile(excluded_tools=BUILT_IN))
    show("Built-in tools switched off", name)


if __name__ == "__main__":
    main()
