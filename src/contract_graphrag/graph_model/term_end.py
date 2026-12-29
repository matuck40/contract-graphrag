"""The end date of a term the contract gives as a length of time.

What: term_end reads "three (3) years from the Effective Date" and returns
that day, three years after the effective date.

Why: most contracts give no calendar date for their end (spec 4.5 #11), and
the extraction is told not to guess one. The sentence and the start date are
already in the graph, so the sum needs no LLM. It is done only for a plain
term: a length, counted from a date the graph has. A term that hangs on an
event ("six months after the launch") gets None, because no date is better
than a wrong one.
"""

import calendar
import re
from datetime import date, timedelta

_NUMBERS = {
    word: number
    for number, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen twenty".split(),
        start=1,
    )
} | {"twenty-four": 24, "thirty": 30, "thirty-six": 36, "forty-eight": 48, "sixty": 60}
_ORDINALS = {
    word: number
    for number, word in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), start=1)
}

# "three (3) years", "5 years", "fifteen months", "two years (2)".
# Not the end of a longer number: "1.5 years" is not five years.
_LENGTH = r"(?<![\d.,])(?P<number>[a-z]+(?:-[a-z]+)?|\d+)(?:\s*\(\w+\))?[\s-]+(?P<unit>year|month)s?\b(?:\s*\(\d+\))?"
# The start dates a term may name, and which date of the graph each one is.
_START = (
    r"(?:the\s+)?(?:(?P<effective>effective\s+date)"
    r"|(?P<agreement>execution\s+date|date\s+hereof|date\s+first\s+(?:written|set\s+forth)\s+above"
    r"|date\s+of\s+(?:this|the)\s+agreement))"
)
_NTH = r"(?:(?P<nth>[a-z]+|\d+(?:st|nd|rd|th))(?:\s*\(\w+\))?\s+|" + _LENGTH.replace("s?\\b", "\\b") + r"\s+)"

_PLAIN_TERMS = [
    # "until the second (2nd) anniversary of the Effective Date"
    re.compile(rf"(?P<day_before>day\s+(?:prior\s+to|before)\s+)?(?:the\s+)?{_NTH}anniversary\s+of\s+{_START}", re.I),
    # "three (3) years from the Effective Date"
    re.compile(rf"\b{_LENGTH}\s+(?:from|after|following|commencing\s+on|beginning\s+on)\s+{_START}", re.I),
    # "commences on the Effective Date and continues for a period of three (3)
    # years", when nothing after the length counts it from somewhere else.
    re.compile(
        rf"\b(?:on|upon|as\s+of|with)\s+{_START}[^.;]{{0,160}}?\b(?:for|end|extend)\s+(?:an?\s+)?(?:initial\s+)?"
        rf"(?:(?:term|period)\s+of\s+)?{_LENGTH}(?!\s*(?:from|after|following|immediately|of|notice|prior)\b)",
        re.I,
    ),
]
# Two possible ends, or only a limit: the sentence does not fix the day.
_NOT_FIXED = re.compile(
    r"\b(?:earlier|later|shorter|longer|less)\s+(?:of|than)\b|\b(?:at\s+least|up\s+to|minimum|whichever)\b"
    # A length that says when the contract may be ended, not when it ends.
    r"|\b(?:may|no|not)\s+(?:\w+\s+){0,3}?terminat\w*[^.;]*?\b(?:from|after|following|prior\s+to|before|anniversary)\b",
    re.I,
)


def _add_months(start: date, months: int) -> date:
    """The same day, months later; the last day when that month is shorter."""
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    return date(year, month + 1, min(start.day, calendar.monthrange(year, month + 1)[1]))


def _months(match: re.Match) -> int | None:
    """The length of the term in months; None when its number is not one."""
    parts = match.groupdict()
    if nth := parts.get("nth"):
        years = _ORDINALS.get(nth.lower()) or int(re.sub(r"\D", "", nth) or 0)
        return years * 12 or None
    number = parts["number"].lower()
    count = int(number) if number.isdigit() else _NUMBERS.get(number)
    return count * (12 if parts["unit"].lower() == "year" else 1) if count else None


def term_end(text: str | None, *, effective_date: date | None, agreement_date: date | None) -> date | None:
    """The day a plain term ends, or None. The start must be the date the
    sentence names: an unknown Effective Date is not replaced by another."""
    if not text or _NOT_FIXED.search(text):
        return None
    ends = set()
    for match in (found for pattern in _PLAIN_TERMS for found in pattern.finditer(text)):
        months = _months(match)
        if not months:
            continue
        start = effective_date if match["effective"] else agreement_date
        if start is None:
            return None
        end = _add_months(start, months)
        ends.add(end - timedelta(days=1) if match.groupdict().get("day_before") else end)
    # Two different ends: one of the lengths is not the term, and nothing says which.
    return ends.pop() if len(ends) == 1 else None
