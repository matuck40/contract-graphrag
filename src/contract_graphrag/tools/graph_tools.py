"""The graph tools of the agent (spec 5, tools 2-4): fixed Cypher on Neo4j.

Each tool checks its arguments first (inputs.py), then runs one fixed query
with the values as parameters; the LLM never writes Cypher. The answer is a
Pydantic model: model_dump(mode="json") is exactly what the LLM will read.
"""

from datetime import date

from neo4j import Driver
from pydantic import BaseModel

from contract_graphrag.tools.inputs import (
    ToolInputError,
    check_clause_category,
    check_date,
    check_doc_id,
    check_limit,
    check_side,
    match_jurisdiction,
    match_party,
)

# --- get_contract_details ---------------------------------------------------


class PartyRole(BaseModel):
    name: str
    role: str | None  # how this contract calls the party ("Client", "Provider")


class ClauseFacts(BaseModel):
    category: str
    text: str  # the verbatim quote
    chunk_id: str  # where the quote is, for citing
    binds: list[str]  # parties the clause obliges
    benefits: list[str]  # parties the clause protects


class ContractRef(BaseModel):
    doc_id: str
    title: str


class ContractDetails(BaseModel):
    doc_id: str
    title: str
    # Neo4j keeps no null properties: a property set to null is simply not
    # there, so each optional field needs "= None" for when its key is missing.
    contract_type: str | None = None
    agreement_date: date | None = None
    effective_date: date | None = None
    expiration_date: date | None = None
    term_text: str | None = None
    auto_renew: bool | None = None
    notice_period_days: int | None = None
    jurisdiction: str | None
    parties: list[PartyRole]
    clauses: list[ClauseFacts]
    amends: list[ContractRef]  # older contracts this one changes
    amended_by: list[ContractRef]  # newer contracts that change this one


# One query: the contract node, then each list from its own COLLECT { }
# subquery, which runs once per contract and returns a list (empty if none).
_DETAILS = """
MATCH (c:Contract {doc_id: $doc_id})
RETURN c {.*} AS contract,
  COLLECT { MATCH (p:Party)-[r:PARTY_TO]->(c) RETURN {name: p.name, role: r.role} } AS parties,
  COLLECT { MATCH (c)-[:HAS_CLAUSE]->(k:Clause)
            RETURN {category: k.category, text: k.text, chunk_id: k.chunk_id,
                    binds: COLLECT { MATCH (k)-[:BINDS]->(b:Party) RETURN b.name },
                    benefits: COLLECT { MATCH (k)-[:BENEFITS]->(b:Party) RETURN b.name }} } AS clauses,
  COLLECT { MATCH (c)-[:GOVERNED_BY]->(j:Jurisdiction) RETURN j.name } AS laws,
  COLLECT { MATCH (c)-[:AMENDS]->(o:Contract) RETURN {doc_id: o.doc_id, title: o.title} } AS amends,
  COLLECT { MATCH (o:Contract)-[:AMENDS]->(c) RETURN {doc_id: o.doc_id, title: o.title} } AS amended_by
"""


def get_contract_details(doc_id: str, *, driver: Driver) -> ContractDetails:
    """Everything the graph holds about one contract (description: Task 7)."""
    doc_id = check_doc_id(doc_id)  # a bad id stops here, before Neo4j
    records = driver.execute_query(_DETAILS, doc_id=doc_id).records
    if not records:
        raise ToolInputError(f"No contract with doc_id {doc_id}: use a doc_id returned by another tool.")
    row = records[0]
    return ContractDetails(
        **row["contract"],  # doc_id, title, dates... (extra properties are ignored)
        jurisdiction=row["laws"][0] if row["laws"] else None,
        parties=sorted(row["parties"], key=lambda p: p["name"]),
        clauses=sorted(row["clauses"], key=lambda k: k["category"]),  # same order on every call
        amends=row["amends"],
        amended_by=row["amended_by"],
    )


# --- filter_contracts -------------------------------------------------------


class ContractMatch(BaseModel):
    doc_id: str
    title: str
    counterparties: list[str]  # the other parties (all of them if no party was given)
    jurisdiction: str | None = None
    clause_chunk_ids: list[str]  # where the matching clauses are; empty without a clause filter


class FilterResult(BaseModel):
    count: int  # every matching contract, also those beyond `limit`
    contracts: list[ContractMatch]  # the first `limit` ones, by title


# A clause "matches" when it has the category (if given) and binds or
# benefits the party (if side is given). Used twice below: to choose the
# contracts and to list the chunks of their matching clauses.
_CLAUSE_MATCHES = """
  ($category IS NULL OR k.category = $category)
  AND ($side IS NULL
       OR ($side = 'BINDS' AND EXISTS { (k)-[:BINDS]->(:Party {name: $party}) })
       OR ($side = 'BENEFITS' AND EXISTS { (k)-[:BENEFITS]->(:Party {name: $party}) }))
"""

# One query: each filter set to null is switched off by "$x IS NULL OR ...".
# Dates are ISO text in the graph, so text comparison orders them; a contract
# with no expiration_date fails both date filters (null compares to nothing).
_FILTER = f"""
MATCH (c:Contract)
WHERE ($party IS NULL OR EXISTS {{ (:Party {{name: $party}})-[:PARTY_TO]->(c) }})
  AND ($jurisdiction IS NULL OR EXISTS {{ (c)-[:GOVERNED_BY]->(:Jurisdiction {{name: $jurisdiction}}) }})
  AND ($expires_before IS NULL OR c.expiration_date < $expires_before)
  AND ($expires_after IS NULL OR c.expiration_date > $expires_after)
  AND (($category IS NULL AND $side IS NULL)
       OR EXISTS {{ MATCH (c)-[:HAS_CLAUSE]->(k:Clause) WHERE {_CLAUSE_MATCHES} }})
WITH c ORDER BY c.title, c.doc_id
WITH collect(c) AS matched
RETURN size(matched) AS count,
  [c IN matched[0..$limit] | {{
     doc_id: c.doc_id,
     title: c.title,
     counterparties: [(p:Party)-[:PARTY_TO]->(c) WHERE p.name <> coalesce($party, '') | p.name],
     jurisdiction: head([(c)-[:GOVERNED_BY]->(j:Jurisdiction) | j.name]),
     clause_chunk_ids: CASE WHEN $category IS NULL AND $side IS NULL THEN []
                       ELSE [(c)-[:HAS_CLAUSE]->(k:Clause) WHERE {_CLAUSE_MATCHES} | k.chunk_id] END
  }}] AS contracts
"""


def _known_parties(driver: Driver) -> dict[str, list[str]]:
    """Every Party name with its aliases, for match_party."""
    records = driver.execute_query("MATCH (p:Party) RETURN p.name AS name, coalesce(p.aliases, []) AS aliases").records
    return {r["name"]: r["aliases"] for r in records}


def _known_jurisdictions(driver: Driver) -> list[str]:
    return [r["name"] for r in driver.execute_query("MATCH (j:Jurisdiction) RETURN j.name AS name").records]


def filter_contracts(
    party: str | None = None,
    clause_category: str | None = None,
    side: str | None = None,
    jurisdiction: str | None = None,
    expires_before: str | None = None,
    expires_after: str | None = None,
    limit: int = 20,
    *,
    driver: Driver,
) -> FilterResult:
    """Count and list the contracts that pass every given filter (description: Task 7)."""
    # Check every value first; names become the exact spelling of the graph.
    if party is not None:
        party = match_party(party, _known_parties(driver))
    if jurisdiction is not None:
        jurisdiction = match_jurisdiction(jurisdiction, _known_jurisdictions(driver))
    category = check_clause_category(clause_category) if clause_category is not None else None
    side = check_side(side, party)
    before = check_date(expires_before, "expires_before")
    after = check_date(expires_after, "expires_after")
    limit = check_limit(limit)

    row = driver.execute_query(
        _FILTER,
        party=party,
        jurisdiction=jurisdiction,
        category=category,
        side=side,
        expires_before=before.isoformat() if before else None,  # same text form as the graph
        expires_after=after.isoformat() if after else None,
        limit=limit,
    ).records[0]
    return FilterResult(count=row["count"], contracts=row["contracts"])
