"""The graph tools on the two-contract test graph (see conftest.py), where
every right answer is known in advance."""

import uuid

import pytest

from contract_graphrag.tools.graph_tools import get_contract_details
from contract_graphrag.tools.inputs import ToolInputError

pytestmark = pytest.mark.integration


# --- get_contract_details ---------------------------------------------------


def test_contract_details_of_vitamin_shoppe(driver, tool_graph):
    details = get_contract_details(tool_graph.vitamin_id, driver=driver)
    n = tool_graph.name

    assert details.doc_id == tool_graph.vitamin_id
    assert details.title == "Sponsorship Agreement"
    assert str(details.agreement_date) == "1998-09-23"
    assert details.expiration_date is None
    assert details.jurisdiction == n("California")
    assert {(p.name, p.role) for p in details.parties} == {
        (n("Excite, Inc."), "Excite"),
        (n("Vitamin Shoppe Industries Inc."), "Client"),
    }
    assert sorted(c.category for c in details.clauses) == [
        "Anti-Assignment", "Cap On Liability", "License Grant", "Uncapped Liability",
    ]
    anti = next(c for c in details.clauses if c.category == "Anti-Assignment")
    assert anti.text.startswith("Neither party may assign")
    assert anti.chunk_id == n("60e0caa2-6f15-5582-9d8d-ce4573ca80ce")
    assert sorted(anti.binds) == sorted(anti.benefits) == sorted([n("Excite, Inc."), n("Vitamin Shoppe Industries Inc.")])
    assert details.amends == [] and details.amended_by == []


def test_contract_details_one_sided_clause(driver, tool_graph):
    details = get_contract_details(tool_graph.second_id, driver=driver)
    non_compete = next(c for c in details.clauses if c.category == "Non-Compete")
    assert non_compete.binds == [tool_graph.name("Acme Search Corp.")]
    assert non_compete.benefits == [tool_graph.name("Excite, Inc.")]


def test_contract_details_answer_is_json_ready(driver, tool_graph):
    data = get_contract_details(tool_graph.vitamin_id, driver=driver).model_dump(mode="json")
    assert data["agreement_date"] == "1998-09-23"  # dates as ISO text for the LLM


def test_contract_details_unknown_contract(driver, tool_graph):
    with pytest.raises(ToolInputError, match="No contract"):
        get_contract_details(str(uuid.uuid4()), driver=driver)


def test_contract_details_bad_doc_id_never_reaches_neo4j(driver):
    with pytest.raises(ToolInputError, match="doc_id"):
        get_contract_details("x' OR 1=1", driver=driver)
