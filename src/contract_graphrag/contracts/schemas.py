"""What GET /contracts/{doc_id}/passage sends back (spec 6.7)."""

from pydantic import BaseModel


class Passage(BaseModel):
    """A whole contract, cut at a quote: before + quote + after is its text."""

    filename: str
    before: str
    quote: str  # as the contract writes it, line breaks included
    after: str
