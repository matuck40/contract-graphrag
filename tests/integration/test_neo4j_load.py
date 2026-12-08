"""Integration test for the Neo4j load: MERGE makes a reload safe.

Needs the Docker Compose services running:
    docker compose -f infra/docker-compose.yml --env-file .env up -d
Run with:
    uv run pytest -m integration -v

It loads the Vitamin Shoppe ground truth (spec 4.6) into the real Neo4j.
Every node key gets the prefix "test-<random id>", so the run never touches
real contracts, and everything with that prefix is deleted at the end.
Counts are compared as "after minus before" for the same reason.
"""

import uuid
from pathlib import Path

import pytest
from neo4j import GraphDatabase

from contract_graphrag.config import get_settings
from contract_graphrag.extraction.schema import ContractGraph, Relationship
from contract_graphrag.graph.neo4j_load import create_constraints, graph_counts, load_amends, load_contract

pytestmark = pytest.mark.integration  # every test in this file is "integration"

FIXTURE = Path(__file__).parents[1] / "fixtures" / "vitamin_shoppe_expected.json"


@pytest.fixture
def driver():
    settings = get_settings()
    with GraphDatabase.driver(
        settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value())
    ) as drv:
        create_constraints(drv)
        yield drv


@pytest.fixture
def prefix(driver):
    """A unique prefix for this test's node keys; its nodes are deleted after."""
    value = f"test-{uuid.uuid4().hex[:8]}"
    yield value
    driver.execute_query(
        "MATCH (n) WHERE any(k IN [n.doc_id, n.name, n.clause_id] WHERE k STARTS WITH $p) DETACH DELETE n",
        p=value,
    )


def _prefixed(prefix: str) -> ContractGraph:
    """The Vitamin Shoppe fixture with every node key prefixed (edges follow)."""
    graph = ContractGraph.model_validate_json(FIXTURE.read_text())
    data = graph.model_dump(mode="json")
    keys = ([c["doc_id"] for c in data["contracts"]] + [p["name"] for p in data["parties"]]
            + [c["clause_id"] for c in data["clauses"]] + [j["name"] for j in data["jurisdictions"]])
    new = {key: f"{prefix}-{key}" for key in keys}
    for c in data["contracts"]:
        c["doc_id"] = new[c["doc_id"]]
    for p in data["parties"]:
        p["name"] = new[p["name"]]
    for c in data["clauses"]:
        c["clause_id"] = new[c["clause_id"]]
    for j in data["jurisdictions"]:
        j["name"] = new[j["name"]]
    for r in data["relationships"]:
        r["source"], r["target"] = new[r["source"]], new[r["target"]]
    return ContractGraph.model_validate(data)


def _delta(after: dict[str, int], before: dict[str, int]) -> dict[str, int]:
    return {key: after[key] - before[key] for key in after}


def test_load_twice_gives_same_counts(driver, prefix):
    graph = _prefixed(prefix)
    before = graph_counts(driver)

    load_contract(driver, graph)
    load_contract(driver, graph)  # MERGE: the second load adds nothing

    # Spec 4.6: 1 contract, 2 parties, 4 clauses, 1 jurisdiction, 23 relationships.
    assert _delta(graph_counts(driver), before) == graph.counts()


def test_reload_with_fewer_clauses_removes_the_old_ones(driver, prefix):
    graph = _prefixed(prefix)
    before = graph_counts(driver)
    load_contract(driver, graph)

    # A new extraction of the same contract without one clause category.
    dropped = graph.clauses[0].clause_id
    smaller = graph.model_copy(
        update={
            "clauses": graph.clauses[1:],
            "relationships": [r for r in graph.relationships if dropped not in (r.source, r.target)],
        }
    )
    load_contract(driver, smaller)

    # The dropped clause and its edges are gone; nothing else changed.
    assert _delta(graph_counts(driver), before) == ContractGraph.model_validate(smaller.model_dump()).counts()


def test_amends_edge_is_loaded(driver, prefix):
    # Two contracts already in Neo4j; the AMENDS edge goes between them after.
    for key in ("base", "amendment"):
        load_contract(driver, ContractGraph(contracts=[{"doc_id": f"{prefix}-{key}", "title": key}]))
    before = graph_counts(driver)["AMENDS"]

    rel = Relationship(type="AMENDS", source=f"{prefix}-amendment", target=f"{prefix}-base", chunk_id="c0")
    load_amends(driver, [rel])
    load_amends(driver, [rel])  # MERGE again: still one edge

    assert graph_counts(driver)["AMENDS"] - before == 1
