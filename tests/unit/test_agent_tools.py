"""The phase 4 functions as LangChain tools: the LLM sees only its own
arguments, reads the docstring, gets JSON back, and reads input errors as
text. No network: the clients are never called here."""

import inspect
import json

import pytest
from pydantic import BaseModel

from contract_graphrag.chat.agent.tools import build_tools
from contract_graphrag.chat.tools import TOOLS
from contract_graphrag.chat.tools.inputs import ToolInputError

DEPS = {"driver": object(), "oa": object(), "openai_client": object(), "settings": object()}


def schema(tool) -> dict:
    return tool.tool_call_schema.model_json_schema()


def test_one_tool_per_function_with_the_same_name():
    assert [t.name for t in build_tools(DEPS)] == [f.__name__ for f in TOOLS]


def test_the_llm_sees_only_its_own_arguments():
    tools = {t.name: t for t in build_tools(DEPS)}
    assert list(schema(tools["filter_contracts"])["properties"]) == [
        "party",
        "clause_category",
        "side",
        "jurisdiction",
        "expires_before",
        "expires_after",
        "limit",
    ]
    assert list(schema(tools["search_chunks"])["properties"]) == ["query", "k", "doc_id"]
    assert schema(tools["get_contract_details"])["required"] == ["doc_id"]
    for tool in tools.values():
        assert not {"driver", "oa", "openai_client", "settings"} & set(schema(tool)["properties"])


def test_the_description_is_the_docstring():
    # Without the code's indentation: the LLM reads plain lines.
    for tool, function in zip(build_tools(DEPS), TOOLS, strict=True):
        assert tool.description == inspect.cleandoc(function.__doc__)


# A stand-in with the same shape as the phase 4 tools: the LLM's arguments,
# then the clients after `*`.
class Answer(BaseModel):
    party: str
    count: int


def count_contracts(party: str, limit: int = 20, *, driver) -> Answer:
    """Count the contracts of a party."""
    if party == "Exite":
        raise ToolInputError("Unknown party 'Exite'. Closest names: Excite, Inc.")
    if party == "boom":
        raise RuntimeError("Neo4j is down")
    assert driver is DEPS["driver"]  # the bound client reaches the function
    return Answer(party=party, count=3)


def test_the_answer_is_the_json_of_the_model():
    [tool] = build_tools(DEPS, functions=[count_contracts])
    assert json.loads(tool.invoke({"party": "Excite, Inc."})) == {"party": "Excite, Inc.", "count": 3}


def test_an_input_error_is_text_the_llm_can_read():
    [tool] = build_tools(DEPS, functions=[count_contracts])
    assert tool.invoke({"party": "Exite"}) == "Error: Unknown party 'Exite'. Closest names: Excite, Inc."


def test_any_other_error_is_not_hidden():
    [tool] = build_tools(DEPS, functions=[count_contracts])
    with pytest.raises(RuntimeError, match="Neo4j is down"):
        tool.invoke({"party": "boom"})
