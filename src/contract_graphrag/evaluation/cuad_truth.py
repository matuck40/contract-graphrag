"""CUAD answers and extracted graphs as comparable sets of facts.

What: truth_for reads one row of master_clauses.csv, facts_for reads one
contract graph, and both return the same shape: per field, a set of
normalized values ("parties" -> {"excite", "vitamin shoppe industries"},
"agreement_date" -> {"1998-09-23"}, "clauses" -> {"Anti-Assignment", ...}).

Why: CUAD is a table, our extraction is a graph; comparing sets of facts
field by field is what spec 8.3 asks for (precision and recall per field).
CUAD does not say whom a clause binds or benefits, so BINDS/BENEFITS cannot
be scored here; only the hand-written Vitamin Shoppe graph checks those.
"""

import re
from datetime import date

from contract_graphrag.graph_model.normalize import jurisdiction_name, party_key
from contract_graphrag.graph_model.schema import CLAUSE_CATEGORIES, ContractGraph

FIELDS = ("parties", "agreement_date", "effective_date", "expiration_date", "governing_law", "clauses")

# CUAD column for each single-value field.
_DATE_COLUMNS = {
    "agreement_date": "Agreement Date-Answer",
    "effective_date": "Effective Date-Answer",
    "expiration_date": "Expiration Date-Answer",
}


def _cuad_date(text: str) -> set[str]:
    """{"1998-09-23"} from "9/23/98"; an empty answer is no fact (empty set).

    Two-digit years below 50 are 20xx: CUAD contracts run from 1997 to 2020.
    """
    match = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})\s*", text)
    if not match:
        return set()
    month, day, year = (int(g) for g in match.groups())
    if year < 100:
        year += 2000 if year < 50 else 1900
    try:
        return {date(year, month, day).isoformat()}
    except ValueError:  # one row of CUAD has a date that does not exist
        return set()


# A parenthesis holding a defined term ("Client", "Party A"): CUAD's alias.
# One without quotes, as in "Fonterra (USA) Inc.", is part of the name.
_DEFINED_TERM = re.compile(r'\([^()]*["“”][^()]*(?:\)|$)')  # straight or curly quotes
# A defined term with no parenthesis around it: 'Excite, Inc."Excite"'.
_BARE_TERM = re.compile(r'["“][^"“”]*["”]')
# A segment that only lists defined terms ("Party A, Party B, Party C").
_TERM_LIST = re.compile(r"^(?:party\s+\w+[\s,]*(?:and\s+)?)+$", re.I)

# A segment that says what the parties are called, not who they are.
_SENTENCE = re.compile(r"^each\b|\breferred to\b", re.I)
_AFFILIATES = re.compile(r"\s+and its affiliates$", re.I)
# "Kes 7 Capital Inc. and Bloom Burton & Co. Ltd.": two companies, because
# there is a legal form on both sides of the "and".
_LEGAL_FORM = r"\b(?:inc|ltd|llc|corp|plc|l\.?p|l\.l\.c)\b\.?"
_TWO_COMPANIES = re.compile(rf"^(.+{_LEGAL_FORM})\s+and\s+(.+{_LEGAL_FORM})$", re.I)


def _without_alias(name: str) -> str:
    """'Geno Auriemma (Auriemma)' -> 'Geno Auriemma': a last parenthesis that
    only repeats words of the name is an alias CUAD left without quotes."""
    match = re.fullmatch(r"(.+?)\s*\(([^()]+)\)", name)
    if match and set(match[2].lower().split()) <= set(match[1].lower().split()):
        return match[1]
    return name


def cuad_parties(text: str) -> set[str]:
    """Party keys from 'Excite, Inc. ("Excite"); Vitamin ... ("Client")'.

    Defined terms are removed before splitting on ";", because CUAD sometimes
    writes a ";" inside one ('("VNE"; collectively with VNI, "VERT")').
    Typing errors of CUAD are left as they are.
    """
    terms = {party_key(term.strip('"“” ,.')) for term in _BARE_TERM.findall(text)}
    while (stripped := _DEFINED_TERM.sub("", text)) != text:
        text = stripped
    text = _BARE_TERM.sub("", text)

    names: list[str] = []
    for part in text.split(";"):
        name = _without_alias(_AFFILIATES.sub("", part.strip(" ,")))
        if not re.search(r"[^\W_]", name) or _TERM_LIST.match(name) or _SENTENCE.search(name):
            continue  # a blank ("[]"), a list of defined terms, or a sentence
        two = _TWO_COMPANIES.match(name)
        names += two.groups() if two else [name]

    def only_terms(name: str) -> bool:
        """ "SutroVax and Sutro": the parties already named, by their terms."""
        parts = {party_key(part) for part in re.split(r"\s+and\s+", name)}
        return len(parts) > 1 and parts <= terms

    return {party_key(name) for name in names if not only_terms(name)}


def _law_names(text: str) -> set[str]:
    """{"Ontario"} from "Ontario, Canada"; two laws are separated by ";"."""
    laws = (re.sub(r",\s*Canada$", "", law.strip()) for law in text.split(";"))
    return {jurisdiction_name(law) for law in laws if law}


def truth_for(row: dict[str, str]) -> dict[str, set[str]]:
    """The facts CUAD annotates for one contract, per field."""
    return {
        "parties": cuad_parties(row.get("Parties-Answer", "")),
        **{field: _cuad_date(row.get(column, "")) for field, column in _DATE_COLUMNS.items()},
        "governing_law": _law_names(row.get("Governing Law-Answer", "")),
        "clauses": {c for c in CLAUSE_CATEGORIES if row.get(f"{c}-Answer", "").strip() == "Yes"},
    }


def facts_for(graph: ContractGraph) -> dict[str, set[str]]:
    """The same fields, read from one contract's graph."""
    (contract,) = graph.contracts  # one contract per graph (AMENDS stubs are not added here)

    def day(value: date | None) -> set[str]:
        return {value.isoformat()} if value else set()

    return {
        "parties": {party_key(p.name) for p in graph.parties},
        "agreement_date": day(contract.agreement_date),
        "effective_date": day(contract.effective_date),
        "expiration_date": day(contract.expiration_date),
        "governing_law": {law for j in graph.jurisdictions for law in _law_names(j.name)},
        "clauses": {c.category for c in graph.clauses},
    }
