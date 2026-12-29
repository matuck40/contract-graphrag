"""A saved conversation as the client saw it: each question with its answer
and sources, checked again with the rules of POST /ask (spec 6.4).

The agent saves the LLM's answer before the source check, so the check runs
again here: a quote /ask dropped is not shown now either. The agent's tool
calls stay out: the client never saw them.
"""

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage

from contract_graphrag.chat.agent.agent import FinalAnswer, ToolResult
from contract_graphrag.chat.agent.sources import CheckedSource, check_sources, shown_answer
from contract_graphrag.chat.contract_names import Names, with_names
from contract_graphrag.conversations.schemas import Turn


def _split(messages: list[AnyMessage]) -> list[tuple[HumanMessage, list[AnyMessage]]]:
    """Each question with the messages that came after it, up to the next question."""
    parts: list[tuple[HumanMessage, list[AnyMessage]]] = []
    for message in messages:
        if isinstance(message, HumanMessage):
            parts.append((message, []))
        elif parts:
            parts[-1][1].append(message)
    return parts


def _final_answer(after: list[AnyMessage]) -> FinalAnswer | None:
    """The turn's answer: its last message, when it is the LLM's reply with no
    tool call (the JSON of FinalAnswer). None when /ask gave none
    (a limit, a service down, an error)."""
    last = after[-1] if after else None
    if isinstance(last, AIMessage) and not last.tool_calls:
        return FinalAnswer.model_validate_json(last.text)
    return None


def turns(messages: list[AnyMessage], names: Names) -> list[Turn]:
    """The saved messages of one thread as turns, in the order they were asked."""
    found: list[tuple[str, str | None, list[CheckedSource]]] = []
    tool_results: list[ToolResult] = []
    for question, after in _split(messages):
        # As in /ask: a source may quote anything the tools returned in the
        # conversation so far, earlier questions included.
        tool_results += [ToolResult(tool=m.name or "", content=m.text) for m in after if isinstance(m, ToolMessage)]
        final = _final_answer(after)
        if final is None:
            found.append((question.text, None, []))
            continue
        kept, _ = check_sources(final.sources, tool_results)
        found.append((question.text, shown_answer(final.answer, final.sources, kept), kept))
    # One lookup for the whole conversation.
    known = names({s.doc_id for _, _, kept in found for s in kept})
    return [Turn(question=q, answer=a, sources=with_names(kept, known)) for q, a, kept in found]
