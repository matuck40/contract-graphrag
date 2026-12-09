"""The phase 4 functions as LangChain tools for the agent.

Each phase 4 tool takes the LLM's arguments first and its clients after `*`
(`driver`, `oa`, ...). Here the clients are bound once, so the JSON Schema
the LLM reads holds only its own arguments, and the docstring is the
description it reads to choose a tool.
"""

import inspect
from collections.abc import Callable

from langchain_core.tools import BaseTool, StructuredTool

from contract_graphrag.tools import TOOLS
from contract_graphrag.tools.inputs import ToolInputError


def _as_tool(function: Callable, deps: dict) -> BaseTool:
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
    run.__signature__ = signature.replace(parameters=llm_params, return_annotation=str)
    run.__annotations__ = {p.name: p.annotation for p in llm_params} | {"return": str}
    return StructuredTool.from_function(
        func=run, name=function.__name__, description=inspect.cleandoc(function.__doc__)
    )


def build_tools(deps: dict, functions: list[Callable] = TOOLS) -> list[BaseTool]:
    """The tools with their clients bound. `deps` maps a client's parameter
    name (`driver`, `oa`, `openai_client`, `settings`) to the object."""
    return [_as_tool(function, deps) for function in functions]
