"""The names of the contracts behind an answer's sources: a fake driver, no Neo4j."""

import threading
import time
from contextlib import nullcontext
from types import SimpleNamespace
from typing import cast

import pytest
from neo4j import Driver
from neo4j.exceptions import ClientError, ServiceUnavailable

from contract_graphrag.chat import contract_names as contract_names_module
from contract_graphrag.chat.contract_names import ContractName, contract_names


def driver_that(run) -> Driver:
    return cast(Driver, SimpleNamespace(session=lambda: nullcontext(SimpleNamespace(run=run))))


def test_each_contract_gets_its_title_and_parties():
    row = {"doc_id": "d1", "title": "Sponsorship Agreement", "parties": ["Excite, Inc.", "N2K Inc."]}
    names = contract_names({"d1"}, driver=driver_that(lambda query, doc_ids: [row]))
    assert names == {"d1": ContractName(title="Sponsorship Agreement", parties=["Excite, Inc.", "N2K Inc."])}


@pytest.mark.parametrize("error", [ServiceUnavailable("down"), ClientError("too slow")])
def test_neo4j_failing_gives_no_names_and_no_error(error):
    def run(query, doc_ids):
        raise error

    assert contract_names({"d1"}, driver=driver_that(run)) == {}


def test_a_frozen_neo4j_does_not_hold_the_answer(monkeypatch):
    # It takes the connection and never replies: the query's own timeout is
    # kept by the server, so it does not help here.
    monkeypatch.setattr(contract_names_module, "WAIT_S", 0.05)
    thaw = threading.Event()

    def frozen(query, doc_ids):
        thaw.wait(2)
        return []

    start = time.monotonic()
    names = contract_names({"d1"}, driver=driver_that(frozen))
    waited = time.monotonic() - start
    thaw.set()
    assert names == {} and waited < 1


def test_no_source_means_no_query():
    assert contract_names(set(), driver=cast(Driver, None)) == {}
