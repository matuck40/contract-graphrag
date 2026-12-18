"""Every Neo4j query of the tools has a time limit (phase 7), so a stuck
query cannot hold a question forever. Offline: a fake driver."""

import pytest
from neo4j import Query
from neo4j.exceptions import Neo4jError

from contract_graphrag.neo4j_db.client import TimedDriver
from contract_graphrag.neo4j_db.exceptions import GraphQueryTimeout

TIMED_OUT = "Neo.ClientError.Transaction.TransactionTimedOutClientConfiguration"


class FakeDriver:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.queries = []

    def execute_query(self, query, **params):
        self.queries.append((query, params))
        if self.error:
            raise self.error
        return "records"

    def verify_connectivity(self):
        return "connected"


def test_each_query_is_sent_with_the_time_limit():
    fake = FakeDriver()
    assert TimedDriver(fake, timeout_s=10).execute_query("MATCH (n) RETURN n", doc_id="d1") == "records"
    query, params = fake.queries[0]
    assert isinstance(query, Query)
    assert query.text == "MATCH (n) RETURN n" and query.timeout == 10
    assert params == {"doc_id": "d1"}


def test_a_query_past_the_limit_raises_a_clear_error():
    error = Neo4jError._hydrate_neo4j(code=TIMED_OUT, message="timed out")
    with pytest.raises(GraphQueryTimeout, match="10 s"):
        TimedDriver(FakeDriver(error), timeout_s=10).execute_query("MATCH (n) RETURN n")


def test_other_neo4j_errors_are_not_hidden():
    error = Neo4jError._hydrate_neo4j(code="Neo.ClientError.Statement.SyntaxError", message="bad")
    with pytest.raises(Neo4jError, match="bad"):
        TimedDriver(FakeDriver(error), timeout_s=10).execute_query("MATCH (n RETURN n")


def test_the_rest_of_the_driver_works_as_before():
    assert TimedDriver(FakeDriver(), timeout_s=10).verify_connectivity() == "connected"
