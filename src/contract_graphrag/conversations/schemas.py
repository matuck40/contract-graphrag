"""What GET /conversations/{thread_id} sends back (spec 6.4)."""

from pydantic import BaseModel

from contract_graphrag.chat.agent.sources import CheckedSource


class Turn(BaseModel):
    """One question with the answer and sources POST /ask gave."""

    question: str
    answer: str | None  # None: the agent stopped before answering (504)
    sources: list[CheckedSource]


class Conversation(BaseModel):
    thread_id: str
    turns: list[Turn]
