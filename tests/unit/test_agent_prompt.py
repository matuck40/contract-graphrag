"""The system prompt: sent first in every LLM call (never saved in the
conversation), so it stays short and keeps the rules the answer depends on."""

from contract_graphrag.agent.prompt import SYSTEM_PROMPT
from contract_graphrag.tools import TOOLS


def test_it_is_short():
    # It travels with every step of every question: about 4 characters a token.
    assert len(SYSTEM_PROMPT) <= 2_400


def test_it_names_every_tool():
    for tool in TOOLS:
        assert tool.__name__ in SYSTEM_PROMPT


def test_it_says_how_to_cite():
    text = SYSTEM_PROMPT.lower()
    assert "word for word" in text  # the quote is checked against the tool results
    assert "chunk_id" in text
    assert "only" in text and "tool" in text  # cite only what a tool returned


def test_it_says_what_to_do_when_nothing_is_found():
    assert "not found" in SYSTEM_PROMPT.lower()
