"""What POST /ask and POST /ask/stream receive and send back (spec 6)."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from contract_graphrag.chat.contract_names import NamedSource


class AskRequest(BaseModel):
    # Spaces are stripped first, so a question of spaces only is empty (422).
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    thread_id: str | None = None  # same thread_id = same conversation


class AskResponse(BaseModel):
    answer: str
    sources: list[NamedSource]
    thread_id: str


# The lines of POST /ask/stream: steps, then one answer or one error.


class StepEvent(BaseModel):
    """The agent is about to run a tool with this input."""

    type: Literal["step"] = "step"
    tool: str
    input: dict[str, Any]


class AnswerEvent(AskResponse):
    type: Literal["answer"] = "answer"


class ErrorEvent(BaseModel):
    """The status is already sent when an error happens, so the one POST /ask
    would have answered with comes here."""

    type: Literal["error"] = "error"
    status: int
    detail: str


AskEvent = Annotated[StepEvent | AnswerEvent | ErrorEvent, Field(discriminator="type")]
