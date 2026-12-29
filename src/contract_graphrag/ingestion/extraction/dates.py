"""The agreement date and the effective date, read on their own.

What: opening_and_signatures picks the opening of the contract and its signature pages,
and with_dates puts the dates read there into the header, each only if the
passage that gives it is in that text and shows its year.

Why a call of its own: the header reads the first 300 characters or a little
more, and 33 of the 37 dates it missed in the dev contracts were further on
(phase 18, Task 9). Giving the header the longer text found the dates, but
made it lose companies, so the two questions are asked apart.
"""

import re
from datetime import date

from contract_graphrag.graph_model.quotes import quote_in_chunk
from contract_graphrag.ingestion.extraction.facts import ContractDates, ContractHeader

OPENING_MIN_CHARS = 4000
SIGNATURE_CHUNKS = 3  # the last ones: an earlier match is seldom the signature page
_SIGNATURE = re.compile(r"in witness whereof|\bby:|/s/|authori[sz]ed (?:signatory|representative)", re.I)
# An effective date is proven by a passage about when the agreement starts.
_START_WORDS = re.compile(r"\b(?:effective|effect|force|commenc\w*|begin\w*|start\w*|as of)\b", re.I)


def opening_and_signatures(chunks: list[dict]) -> list[dict]:
    """The first chunks, until they hold OPENING_MIN_CHARS, then the last
    chunks after them that hold signatures."""
    size, end = 0, 0
    while end < len(chunks) and size < OPENING_MIN_CHARS:
        size += len(chunks[end]["text"])
        end += 1
    signatures = [chunk for chunk in chunks[end:] if _SIGNATURE.search(chunk["text"])]
    return chunks[:end] + signatures[-SIGNATURE_CHUNKS:]


def _shows_year(year: int, quote: str) -> bool:
    """True if the quote has the year, in full ("2012") or in two digits
    where a year is written ("5/17/12", "17-May-12", "'98", "May 17, 12"):
    the 12 of "December 12, 1998" is a day."""
    short = f"{year % 100:02d}"
    written = rf"(?:\d[/.-]\d{{1,2}}[/.-]|[a-z][-/]|['’]|[a-z]\.?\s\d{{1,2}},\s?){short}"  # noqa: RUF001 (curly apostrophe)
    return re.search(rf"(?<!\d){year}(?!\d)|{written}(?!\d)", quote, re.I) is not None


def _proven(day: date | None, quote: str | None, read: list[dict]) -> bool:
    """True if the quote is in the text read and shows the year of the date."""
    if day is None or not quote or not any(quote_in_chunk(quote, chunk["text"]) for chunk in read):
        return False
    return _shows_year(day.year, quote)


def with_dates(header: ContractHeader, dates: ContractDates, chunks: list[dict]) -> ContractHeader:
    """The header with the dates that are proven; a date not proven leaves
    the header's own as it is."""
    read = opening_and_signatures(chunks)
    found: dict[str, date | None] = {}
    if _proven(dates.agreement_date, dates.agreement_quote, read):
        found["agreement_date"] = dates.agreement_date
    quote = dates.effective_quote or ""
    # "effective as of the date first written above" shows no year: it is
    # proven when it gives the agreement date, itself proven.
    by_reference = (
        dates.effective_date is not None
        and dates.effective_date == found.get("agreement_date")
        and any(quote_in_chunk(quote, chunk["text"]) for chunk in read)
    )
    if _START_WORDS.search(quote) and (by_reference or _proven(dates.effective_date, quote, read)):
        found["effective_date"] = dates.effective_date
    return header.model_copy(update=found)
