"""Tests for the extraction scores (phase 3, Task 6, spec 8.3 measurement 1).

Precision: of the facts extracted, the share CUAD also has.
Recall: of the facts CUAD has, the share extracted.
Both are summed over all contracts first (micro-average), then divided.
"""

import json
from types import SimpleNamespace

from contract_graphrag.evaluation import extraction_eval
from contract_graphrag.evaluation.extraction_eval import duplicate_candidates, score
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.subset import list_keys, match_key


def test_score_counts():
    pairs = [
        # (extracted, truth) for two contracts, one field
        ({"clauses": {"A", "B", "C"}}, {"clauses": {"A", "B"}}),  # tp 2, fp 1
        ({"clauses": {"D"}}, {"clauses": {"D", "E"}}),  # tp 1, fn 1
    ]
    s = score(pairs)["clauses"]
    assert (s["tp"], s["fp"], s["fn"]) == (3, 1, 1)
    assert s["precision"] == 0.75 and s["recall"] == 0.75


def test_score_with_nothing_to_find_is_none_not_a_crash():
    s = score([({"governing_law": set()}, {"governing_law": set()})])["governing_law"]
    assert s["precision"] is None and s["recall"] is None


def test_extracted_value_where_cuad_has_none_counts_against_precision():
    s = score([({"expiration_date": {"2001-11-19"}}, {"expiration_date": set()})])["expiration_date"]
    assert (s["tp"], s["fp"], s["fn"]) == (0, 1, 0)


def test_duplicate_candidates():
    names = ["Excite, Inc.", "Excite Holdings, Inc.", "NetGrocer, Inc.", "VerticalNet, Inc.", "Verticalnet Inc"]
    pairs = duplicate_candidates(names)
    assert ("Excite Holdings, Inc.", "Excite, Inc.") in pairs  # one name contains the other
    assert all("NetGrocer, Inc." not in pair for pair in pairs)
    # Same key ("verticalnet") is already one node after normalization: not a candidate.
    assert all(set(pair) != {"VerticalNet, Inc.", "Verticalnet Inc"} for pair in pairs)


def test_the_evaluation_writes_only_in_the_models_folder(tmp_path, monkeypatch):
    # Phase 16, Task 1: evaluating a second model wrote over the numbers of
    # the first one and over the committed phase 3 report.
    monkeypatch.chdir(tmp_path)
    run = tmp_path / "data/interim/extractions/model-b"
    name = min(list_keys("dev_first"))
    graph = ContractGraph.model_validate(
        {
            "contracts": [{"doc_id": "X", "title": "T"}],
            "parties": [],
            "clauses": [],
            "jurisdictions": [],
            "relationships": [],
        }
    )
    for folder in ("facts", "facts_checked"):
        (run / folder).mkdir(parents=True)
        (run / folder / f"{name}.json").write_text(graph.model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(
        extraction_eval, "get_settings", lambda: SimpleNamespace(extraction_model="model-b", contract_list="dev_first")
    )
    monkeypatch.setattr(extraction_eval, "cuad_rows", lambda: {match_key(name): {}})
    monkeypatch.setattr(extraction_eval, "truth_for", lambda row: {field: set() for field in extraction_eval.FIELDS})
    before = set(tmp_path.rglob("*"))

    extraction_eval.main()

    assert set(tmp_path.rglob("*")) - before == {run / "evaluation.json", run / "evaluation.md"}
    assert json.loads((run / "evaluation.json").read_text())["model"] == "model-b"
