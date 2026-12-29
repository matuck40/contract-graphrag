"""Tests for the second pass that checks each extracted clause (phase 3, Task 6b).

The audit of Task 6 found that most clauses CUAD does not have were wrong
labels ("Nothing in this Agreement is intended to confer benefits ... other
than the parties" filed as Third Party Beneficiary). The check asks one
small yes/no question per clause and drops the clauses that do not fit.
The LLM is a fake with the interface of structured.py: no network, no cost.
"""

import json
import os

import pytest

from contract_graphrag.graph_model.schema import ContractGraph, clause_id
from contract_graphrag.ingestion.extraction.clause_check import (
    CHECK_PROMPT_ID,
    check_contract,
    check_file,
    drop_clauses,
    stale_checks,
)
from contract_graphrag.ingestion.extraction.facts import ClauseVerdict
from contract_graphrag.ingestion.extraction.llm import check_clause
from contract_graphrag.ingestion.extraction.prompt import (
    CATEGORY_DEFINITIONS,
    CHECK_INSTRUCTIONS,
    CHUNK_INSTRUCTIONS,
    CUAD_READINGS,
)
from contract_graphrag.ingestion.extraction.structured import ExtractionError, RunStopped, TokenUsage

KEY = "TEST_CONTRACT"
TPB = clause_id(KEY, "Third Party Beneficiary")
TFC = clause_id(KEY, "Termination For Convenience")
PASSAGE_1 = "Nothing in this Agreement is intended to confer benefits upon any person other than the parties."
PASSAGE_2 = "Either party may terminate this Agreement upon ninety (90) days written notice."


def _graph() -> ContractGraph:
    """One contract, two parties, two clauses, each binding and benefiting both."""
    clauses = [(TPB, "Third Party Beneficiary", PASSAGE_1, "c1"), (TFC, "Termination For Convenience", PASSAGE_2, "c2")]
    rels = [{"type": "PARTY_TO", "source": p, "target": KEY, "chunk_id": "c0", "role": p} for p in ("A Inc.", "B Inc.")]
    for cid, _, _, chunk in clauses:
        rels.append({"type": "HAS_CLAUSE", "source": KEY, "target": cid, "chunk_id": chunk})
        for rel_type in ("BINDS", "BENEFITS"):
            rels += [{"type": rel_type, "source": cid, "target": p, "chunk_id": chunk} for p in ("A Inc.", "B Inc.")]
    return ContractGraph.model_validate(
        {
            "contracts": [{"doc_id": KEY, "title": "Test"}],
            "parties": [{"name": "A Inc."}, {"name": "B Inc."}],
            "clauses": [{"clause_id": c, "category": cat, "text": t, "chunk_id": ch} for c, cat, t, ch in clauses],
            "relationships": rels,
        }
    )


CHUNKS: list[dict] = [
    {"id": "c0", "index": 0, "section": None, "text": "This Agreement is between A Inc. and B Inc."},
    {"id": "c1", "index": 1, "section": None, "text": "16. GENERAL. " + PASSAGE_1},
    {"id": "c2", "index": 2, "section": None, "text": "9. TERM. " + PASSAGE_2},
]


class ScriptedLLM:
    """Answers fits=True or False by category; records what was sent.
    With fail_on, the call about that category fails."""

    def __init__(self, rejected=frozenset(), *, model="m", effort=None, fail_on=None, error=ExtractionError):
        self.model, self.effort, self.usage, self.error = model, effort, TokenUsage(), error
        self.rejected, self.fail_on, self.calls = rejected, fail_on, []

    def parse(self, *, instructions, text, shape, what):
        self.calls.append({"instructions": instructions, "text": text, "shape": shape})
        if self.fail_on is not None and self.fail_on in text:
            raise self.error(f"{what}: scripted failure")
        return ClauseVerdict(fits=not any(category in text for category in self.rejected), reason="scripted")


def test_check_clause_sends_category_definition_quote_and_passage():
    llm = ScriptedLLM()
    verdict = check_clause(_graph().clauses[0], CHUNKS[1]["text"], llm)
    assert verdict.fits is True
    (call,) = llm.calls
    assert call["instructions"] == CHECK_INSTRUCTIONS
    assert call["shape"] is ClauseVerdict
    for part in ("Third Party Beneficiary", CATEGORY_DEFINITIONS["Third Party Beneficiary"], PASSAGE_1, "16. GENERAL"):
        assert part in call["text"]


def test_check_instructions_name_the_near_misses_found_in_the_audit():
    text = CHECK_INSTRUCTIONS.lower()
    assert "other than the parties" in text  # a disclaimer is not Third Party Beneficiary
    assert "non-exclusive" in text  # is not Exclusivity
    assert "force majeure" in text and "insolvency" in text  # are not Termination For Convenience


def test_a_failed_check_names_the_clause():
    with pytest.raises(ExtractionError, match="Third Party Beneficiary"):
        check_clause(_graph().clauses[0], "text", ScriptedLLM(fail_on="Third Party Beneficiary"))


def test_drop_clauses_removes_the_clause_and_its_edges():
    out = drop_clauses(_graph(), {TPB})
    assert [c.category for c in out.clauses] == ["Termination For Convenience"]
    assert all(TPB not in (r.source, r.target) for r in out.relationships)
    # Everything else stays: parties, PARTY_TO, the other clause's 5 edges.
    counts = out.counts()
    assert (counts["Party"], counts["PARTY_TO"], counts["HAS_CLAUSE"], counts["BINDS"], counts["BENEFITS"]) == (
        2,
        2,
        1,
        2,
        2,
    )


def test_drop_nothing_keeps_the_graph():
    assert drop_clauses(_graph(), set()) == _graph()


def test_check_contract_drops_rejected_and_records_every_verdict():
    llm = ScriptedLLM({"Third Party Beneficiary"})
    graph, verdicts = check_contract(_graph(), CHUNKS, llm)
    assert [c.category for c in graph.clauses] == ["Termination For Convenience"]
    assert [(v["category"], v["fits"]) for v in verdicts] == [
        ("Third Party Beneficiary", False),
        ("Termination For Convenience", True),
    ]
    # The record keeps the dropped quote, so nothing is lost from the file.
    assert verdicts[0]["quote"] == PASSAGE_1 and verdicts[0]["chunk_id"] == "c1"
    json.dumps(verdicts)  # written to a file as is


def test_check_contract_reuses_saved_verdicts_without_calling():
    _, saved = check_contract(_graph(), CHUNKS, ScriptedLLM({"Third Party Beneficiary"}))
    llm = ScriptedLLM()  # would say yes to everything
    graph, verdicts = check_contract(_graph(), CHUNKS, llm, saved=saved)
    assert llm.calls == []
    assert verdicts == saved
    assert [c.category for c in graph.clauses] == ["Termination For Convenience"]


def test_saved_verdict_from_another_prompt_is_asked_again():
    # A changed prompt can change the answer: its old verdicts are not reused.
    _, saved = check_contract(_graph(), CHUNKS, ScriptedLLM())
    assert all(v["prompt"] == CHECK_PROMPT_ID for v in saved)
    saved = [{**v, "prompt": "older"} for v in saved]
    llm = ScriptedLLM()
    check_contract(_graph(), CHUNKS, llm, saved=saved)
    assert len(llm.calls) == 2


def test_check_instructions_follow_cuad_liability_conventions():
    # Found in the first check: CUAD files these under the liability
    # categories, the literal reading of the questions did not.
    text = CHECK_INSTRUCTIONS.lower()
    assert "consequential" in text  # excluding these damages is Cap On Liability
    assert "indemn" in text  # an indemnity with no limit is Uncapped Liability
    assert "when in doubt" not in text  # made the check drop true clauses


def test_saved_verdict_for_another_quote_is_asked_again():
    _, saved = check_contract(_graph(), CHUNKS, ScriptedLLM())
    saved[0] = {**saved[0], "quote": "an older quote"}
    llm = ScriptedLLM()
    check_contract(_graph(), CHUNKS, llm, saved=saved)
    assert len(llm.calls) == 1


def test_check_file_reads_the_latest_extraction(tmp_path):
    # Each step reads the output of the step before and writes its own folder:
    # a new extraction is checked, never an old copy of it.
    dirs = {name: tmp_path / name for name in ("facts_dir", "chunks_dir", "checks_dir", "out_dir")}
    for folder in dirs.values():
        folder.mkdir()
    (dirs["chunks_dir"] / "X.json").write_text(json.dumps(CHUNKS))
    raw = dirs["facts_dir"] / "X.json"

    raw.write_text(_graph().model_dump_json())
    check_file("X.json", ScriptedLLM(), **dirs)
    first = ContractGraph.model_validate_json((dirs["out_dir"] / "X.json").read_text())
    assert len(first.clauses) == 2

    # The extraction runs again and finds only one clause.
    raw.write_text(drop_clauses(_graph(), {TPB}).model_dump_json())
    check_file("X.json", ScriptedLLM(), **dirs)
    second = ContractGraph.model_validate_json((dirs["out_dir"] / "X.json").read_text())
    assert [c.category for c in second.clauses] == ["Termination For Convenience"]
    # The extraction's own output is never changed by the check.
    assert ContractGraph.model_validate_json(raw.read_text()) == drop_clauses(_graph(), {TPB})
    assert len(json.loads((dirs["checks_dir"] / "X.json").read_text())) == 1


def test_stale_checks_names_checked_graphs_older_than_or_without_an_extraction(tmp_path):
    # Review finding 3: a failed re-extraction deletes facts/X.json but left
    # facts_checked/X.json, which the load then read as current.
    facts, checked = tmp_path / "facts", tmp_path / "checked"
    facts.mkdir()
    checked.mkdir()
    for name in ("ok.json", "old.json"):
        (facts / name).write_text("{}")
        (checked / name).write_text("{}")
    (checked / "orphan.json").write_text("{}")
    os.utime(checked / "old.json", (1, 1))  # checked long before its extraction
    assert stale_checks(facts, sorted(checked.glob("*.json"))) == ["old.json", "orphan.json"]


def _dirs(tmp_path):
    dirs = {name: tmp_path / name for name in ("facts_dir", "chunks_dir", "checks_dir", "out_dir")}
    for folder in dirs.values():
        folder.mkdir()
    (dirs["chunks_dir"] / "X.json").write_text(json.dumps(CHUNKS))
    (dirs["facts_dir"] / "X.json").write_text(_graph().model_dump_json())
    return dirs


def test_verdicts_paid_for_are_kept_when_a_later_call_fails(tmp_path):
    # Review finding 6: a failure on clause 2 lost the verdict of clause 1.
    dirs = _dirs(tmp_path)
    failing = ScriptedLLM(fail_on="Termination For Convenience")
    with pytest.raises(ExtractionError):
        check_file("X.json", failing, **dirs)
    saved = json.loads((dirs["checks_dir"] / "X.json").read_text())
    assert [v["category"] for v in saved] == ["Third Party Beneficiary"]
    assert not (dirs["out_dir"] / "X.json").exists()  # no checked graph from a half check

    llm = ScriptedLLM()
    check_file("X.json", llm, **dirs)
    assert len(llm.calls) == 1  # only the clause not answered yet


def test_saved_verdict_from_another_model_is_asked_again():
    _, saved = check_contract(_graph(), CHUNKS, ScriptedLLM())
    assert all(v["model"] == "m" for v in saved)
    llm = ScriptedLLM(model="other")
    check_contract(_graph(), CHUNKS, llm, saved=saved)
    assert len(llm.calls) == 2


def test_saved_verdict_from_another_effort_is_asked_again():
    _, saved = check_contract(_graph(), CHUNKS, ScriptedLLM(effort="low"))
    same, other = ScriptedLLM(effort="low"), ScriptedLLM(effort="high")
    check_contract(_graph(), CHUNKS, same, saved=saved)
    check_contract(_graph(), CHUNKS, other, saved=saved)
    assert (len(same.calls), len(other.calls)) == (0, 2)


def test_verdicts_saved_before_the_effort_was_kept_are_still_reused():
    # The gpt-5.4-mini verdicts: OpenAI is sent no effort.
    _, saved = check_contract(_graph(), CHUNKS, ScriptedLLM())
    old = [{k: v for k, v in verdict.items() if k != "effort"} for verdict in saved]
    llm = ScriptedLLM()
    check_contract(_graph(), CHUNKS, llm, saved=old)
    assert llm.calls == []


def test_a_stopped_run_keeps_the_paid_verdicts_and_the_checked_graph(tmp_path):
    dirs = _dirs(tmp_path)
    (dirs["out_dir"] / "X.json").write_text("the last good check")
    with pytest.raises(RunStopped):
        check_file("X.json", ScriptedLLM(fail_on="Termination For Convenience", error=RunStopped), **dirs)
    assert len(json.loads((dirs["checks_dir"] / "X.json").read_text())) == 1
    assert (dirs["out_dir"] / "X.json").read_text() == "the last good check"


# A second quote of the same category, found later in the contract, that
# concerns A Inc. only.
OTHER = {
    "category": "Third Party Beneficiary",
    "quote": "Affiliates of A Inc. may enforce this Agreement",
    "chunk_id": "c3",
    "binds": [],
    "benefits": ["A Inc."],
}
CHUNKS_4 = [*CHUNKS, {"id": "c3", "index": 3, "section": None, "text": OTHER["quote"] + "."}]


def test_when_the_first_quote_is_rejected_the_next_one_is_checked():
    # 28 of the 36 clauses the check lost on the 70 new contracts had a wrong
    # passage as their first quote ("Time is of the essence" as Anti-Assignment).
    graph, verdicts = check_contract(_graph(), CHUNKS_4, ScriptedLLM({PASSAGE_1}), others=[OTHER])
    (tpb,) = [c for c in graph.clauses if c.category == "Third Party Beneficiary"]
    assert (tpb.text, tpb.chunk_id) == (OTHER["quote"], "c3")
    assert [(v["quote"], v["fits"]) for v in verdicts] == [
        (PASSAGE_1, False),
        (OTHER["quote"], True),
        (PASSAGE_2, True),
    ]
    # Every edge comes from a quote that was not rejected.
    edges = {
        (r.type, r.target if r.source == TPB else r.source, r.chunk_id)
        for r in graph.relationships
        if TPB in (r.source, r.target)
    }
    assert edges == {("HAS_CLAUSE", KEY, "c3"), ("BENEFITS", "A Inc.", "c3")}


def test_the_other_quotes_cost_nothing_when_the_first_one_fits():
    llm = ScriptedLLM()
    graph, _ = check_contract(_graph(), CHUNKS_4, llm, others=[OTHER])
    assert graph == _graph()
    assert len(llm.calls) == 2


def test_a_clause_with_every_quote_rejected_is_dropped():
    graph, verdicts = check_contract(_graph(), CHUNKS_4, ScriptedLLM({"Third Party Beneficiary"}), others=[OTHER])
    assert [c.category for c in graph.clauses] == ["Termination For Convenience"]
    assert [v["fits"] for v in verdicts] == [False, False, True]


def test_check_file_takes_the_other_quotes_from_the_extraction_report(tmp_path):
    dirs = _dirs(tmp_path)
    (dirs["chunks_dir"] / "X.json").write_text(json.dumps(CHUNKS_4))
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "X.json").write_text(json.dumps({"other_quotes": [OTHER]}))
    check_file("X.json", ScriptedLLM({PASSAGE_1}), reports_dir=reports, **dirs)
    graph = ContractGraph.model_validate_json((dirs["out_dir"] / "X.json").read_text())
    assert OTHER["quote"] in [c.text for c in graph.clauses]


def test_a_report_without_other_quotes_still_checks(tmp_path):
    # Reports written before the other quotes were kept, or no report at all.
    dirs = _dirs(tmp_path)
    reports = tmp_path / "reports"
    reports.mkdir()
    assert len(check_file("X.json", ScriptedLLM(), reports_dir=reports, **dirs)) == 2
    (reports / "X.json").write_text(json.dumps({"kept": 3}))
    assert len(check_file("X.json", ScriptedLLM(), reports_dir=reports, **dirs)) == 2


def test_the_extraction_and_the_check_read_the_categories_the_same_way():
    # The check knew that excluding consequential damages is a Cap On
    # Liability; the extraction did not, and never proposed those clauses.
    assert CUAD_READINGS in CHECK_INSTRUCTIONS
    assert CUAD_READINGS in CHUNK_INSTRUCTIONS


def test_a_plain_indemnity_is_not_uncapped_liability():
    # Read as one, it gave 19 of the 33 extra Uncapped Liability clauses of the
    # 100 development contracts.
    assert "A plain promise to indemnify" in CUAD_READINGS
