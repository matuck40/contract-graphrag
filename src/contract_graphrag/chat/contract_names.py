"""The name a person knows a contract by: its title and who signed it.

The sources of an answer carry a doc_id, which tells a reader nothing. After
the source check, one query reads the names from Neo4j. Not from the LLM,
which can copy a name wrong, and not through the tools: what the agent reads
stays the same. The title alone is not enough: four of the 30 contracts are called
"Sponsorship Agreement".
"""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import structlog
from neo4j import Driver, Query
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel

from contract_graphrag.chat.agent.sources import CheckedSource

log = structlog.get_logger(__name__)


class ContractName(BaseModel):
    title: str | None = None
    parties: list[str] = []


class NamedSource(CheckedSource, ContractName):
    """A checked source as the API returns it (spec 6.2): with its contract's name."""


# The doc_ids of an answer → the name of each contract found.
Names = Callable[[set[str]], dict[str, ContractName]]

_NAMES = Query(
    """
MATCH (c:Contract) WHERE c.doc_id IN $doc_ids
RETURN c.doc_id AS doc_id, c.title AS title,
  COLLECT { MATCH (p:Party)-[:PARTY_TO]->(c) RETURN p.name ORDER BY p.name } AS parties
""",
    timeout=5,  # kept by the server: a slow query is stopped there
)

# The longest the reader waits for the names. Kept on our side, because a
# frozen Neo4j keeps no limit: the driver would wait a minute or more. The
# query runs in a thread we can stop waiting for; the pool is small, so a
# frozen server cannot pile threads up.
WAIT_S = 5
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="contract-names")


def contract_names(doc_ids: set[str], *, driver: Driver) -> dict[str, ContractName]:
    """The names, or none of them if Neo4j fails or takes too long: the answer is ready and
    paid for by now, so it goes out with the ids alone."""
    if not doc_ids:
        return {}

    def read() -> list:
        # session.run, not execute_query: that one tries again for up to 30
        # seconds when Neo4j refuses the connection.
        with driver.session() as session:
            return list(session.run(_NAMES, doc_ids=sorted(doc_ids)))

    reading = _pool.submit(read)
    try:
        rows = reading.result(timeout=WAIT_S)
    except (DriverError, Neo4jError, TimeoutError) as error:
        reading.cancel()  # if it had not started yet, it never will
        log.warning("contract_names_missing", error=type(error).__name__)
        return {}
    return {row["doc_id"]: ContractName(title=row["title"], parties=row["parties"]) for row in rows}


def with_names(sources: list[CheckedSource], names: dict[str, ContractName]) -> list[NamedSource]:
    """Each source with its contract's name; title None and no parties if unknown."""
    return [NamedSource(**s.model_dump(), **names.get(s.doc_id, ContractName()).model_dump()) for s in sources]
