"""The phase 4 functions as LangChain tools for the agent.

Each phase 4 tool takes the LLM's arguments first and its clients after `*`
(`driver`, `oa`, ...). Here the clients are bound once, so the JSON Schema
the LLM reads holds only its own arguments, and the docstring is the
description it reads to choose a tool.
"""

import inspect
from collections.abc import Callable

from langchain_core.tools import BaseTool, StructuredTool

from contract_graphrag.chat.tools import TOOLS
from contract_graphrag.chat.tools.inputs import ToolInputError
from contract_graphrag.chat.tools.text_tools import search_chunks


def _as_tool(function: Callable, deps: dict, description: str | None = None) -> BaseTool:
    signature = inspect.signature(function)
    # Keyword-only parameters are the clients; the rest belong to the LLM.
    llm_params = [p for p in signature.parameters.values() if p.kind != p.KEYWORD_ONLY]
    bound = {p.name: deps[p.name] for p in signature.parameters.values() if p.kind == p.KEYWORD_ONLY}

    def run(**kwargs) -> str:
        try:
            result = function(**kwargs, **bound)
        except ToolInputError as error:
            # A bad value from the LLM: it reads the message and can retry.
            # Any other error is a bug or a service down and must not be hidden.
            return f"Error: {error}"
        return result.model_dump_json()

    # LangChain builds the schema from the signature and type hints of `run`:
    # give it the LLM's parameters only.
    # ty cannot follow this signature trick; phase 9 replaces _as_tool with @tool.
    # Every tool in TOOLS has a docstring: test_tool_descriptions checks it.
    run.__signature__ = signature.replace(parameters=llm_params, return_annotation=str)  # ty: ignore[missing-attribute] (functions accept it)
    run.__annotations__ = {p.name: p.annotation for p in llm_params} | {"return": str}
    return StructuredTool.from_function(
        func=run,
        name=function.__name__,  # ty: ignore[missing-attribute] (TOOLS holds functions)
        description=description or inspect.cleandoc(function.__doc__),  # ty: ignore[invalid-argument-type] (tools have docstrings)
    )


# ty: the list of four different signatures is a list of Callable all the same.
def build_tools(deps: dict, functions: list[Callable] = TOOLS) -> list[BaseTool]:  # ty: ignore[invalid-parameter-default] (see above)
    """The tools with their clients bound. `deps` maps a client's parameter
    name (`driver`, `oa`, `openai_client`, `settings`) to the object."""
    return [_as_tool(function, deps) for function in functions]


# search_chunks as the plain RAG baseline sees it: its docstring without the
# sentence that sends the LLM to filter_contracts and get_contract_details,
# tools the baseline does not have.
BASELINE_SEARCH_DESCRIPTION = """\
Find contract passages by meaning and wording (hybrid search over all contracts).

Args:
    query: The question, or the words to look for, in English.
    k: How many passages to return, 1 to 10.
    doc_id: Search inside one contract only: a doc_id returned by an earlier search.

Returns the passages best first, each with text, chunk_id (cite it), doc_id
and a rank score: higher is better, about 0.01 to 0.03, not a similarity."""


def build_baseline_tools(deps: dict) -> list[BaseTool]:
    """The plain RAG baseline's only tool: search_chunks (spec 8.3)."""
    return [_as_tool(search_chunks, deps, BASELINE_SEARCH_DESCRIPTION)]
