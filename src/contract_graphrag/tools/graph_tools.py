"""The graph tools of the agent (spec 5, tools 2-4): fixed Cypher on Neo4j.

Each tool checks its arguments first (inputs.py), then runs one fixed query
with the values as parameters; the LLM never writes Cypher. The answer is a
Pydantic model: model_dump(mode="json") is exactly what the LLM will read.
"""

from datetime import date

from neo4j import Driver
from pydantic import BaseModel

from contract_graphrag.tools.inputs import ToolInputError, check_doc_id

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
