"""Tests for extracting one whole contract (Task 6), with a fake LLM.

The fake has the interface of structured.py and answers with facts written
by hand, so these tests need no network, no key and cost nothing. They check
the order of the calls (the header first, then every chunk) and that the
answers reach the graph. The real calls are tested in test_structured.py.
"""

import json
import sys
from datetime import date
from types import SimpleNamespace

import pytest

from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.extraction import extract
from contract_graphrag.ingestion.extraction.extract import extract_contract, extract_to_file
from contract_graphrag.ingestion.extraction.facts import (
    ChunkFacts,
    ClauseFact,
    ContractDates,
    ContractHeader,
    JurisdictionFact,
    PartyFact,
)
from contract_graphrag.ingestion.extraction.structured import ExtractionError, RunStopped, TokenUsage
from contract_graphrag.ingestion.subset import match_key

KEY = "vitaminshoppe-test"
CHUNKS: list[dict] = [
    {
        "id": "c0",
        "index": 0,
        "section": None,
        "text": 'Sponsorship Agreement between Excite, Inc. ("Excite") and Vitamin Shoppe Industries Inc. ("Client").',
    },
    {
        "id": "c1",
        "index": 1,
        "section": "16. GENERAL",
        "text": "Neither party may assign this Agreement. "
        "This Agreement is governed by the laws of the State of California.",
    },
]
HEADER = ContractHeader(
    title="Sponsorship Agreement",
    contract_type="Sponsorship",
    agreement_date=None,
    effective_date=None,
    parties=[
        PartyFact(name="Excite, Inc.", role="Excite", aliases=["Excite"], quote='Excite, Inc. ("Excite")'),
        PartyFact(
            name="Vitamin Shoppe Industries Inc.",
            role="Client",
            aliases=["Client"],
            quote='Vitamin Shoppe Industries Inc. ("Client")',
        ),
    ],
    quote="Sponsorship Agreement between Excite, Inc.",
)
CHUNK_1_FACTS = ChunkFacts(
    clauses=[
        ClauseFact(
            category="Anti-Assignment",
            quote="Neither party may assign this Agreement.",
            binds=["Excite", "Client"],
            benefits=["Excite", "Client"],
        )
    ],
    jurisdiction=JurisdictionFact(name="California", quote="the laws of the State of California"),
    term=None,
)
NO_FACTS = ChunkFacts(clauses=[], jurisdiction=None, term=None)


class FakeLLM:
    """Has the interface of structured.py: the header for the header shape,
    otherwise the facts of the chunk whose text is in the input."""

    effort = None
    dates = ContractDates(agreement_date=None, agreement_quote=None, effective_date=None, effective_quote=None)

    def __init__(self, model="m"):
        self.model, self.usage = model, TokenUsage()
        self.calls = []  # (shape, text) of each call, in order

    def parse(self, *, instructions, text, shape, what):
        self.calls.append((shape, text))
        if shape is ContractHeader:
            return HEADER
        if shape is ContractDates:
            return self.dates
        return CHUNK_1_FACTS if CHUNKS[1]["text"] in text else NO_FACTS


class FailingLLM(FakeLLM):
    def parse(self, *, instructions, text, shape, what):
        raise ExtractionError(f"{what}: scripted failure")


class NoAnswerLLM(FakeLLM):
    def parse(self, *, instructions, text, shape, what):
        raise RunStopped(f"{what}: wrong key")


def write_chunks(tmp_path):
    path = tmp_path / f"{KEY}.json"
    path.write_text(json.dumps(CHUNKS), encoding="utf-8")
    return path


def test_header_and_dates_first_then_every_chunk(tmp_path):
    llm = FakeLLM()
    extract_contract(write_chunks(tmp_path), llm)

    shapes = [shape for shape, _ in llm.calls]
    assert shapes == [ContractHeader, ContractDates, ChunkFacts, ChunkFacts]
    assert CHUNKS[0]["text"] in llm.calls[0][1]  # the header reads the first chunk


def test_answers_reach_the_graph(tmp_path):
    graph, report = extract_contract(write_chunks(tmp_path), FakeLLM())

    assert graph.contracts[0].doc_id == KEY  # the file name is the contract key
    assert {p.name for p in graph.parties} == {"Excite, Inc.", "Vitamin Shoppe Industries Inc."}
    assert [c.category for c in graph.clauses] == ["Anti-Assignment"]
    assert [j.name for j in graph.jurisdictions] == ["California"]
    assert report.discarded_quotes == [] and report.value_mismatches == []


def test_the_dates_read_on_their_own_reach_the_graph(tmp_path):
    chunks = [*CHUNKS, {"id": "c2", "index": 2, "section": None, "text": "EXCITE, INC.\nBy: ____ Date: 9/23/98"}]
    path = tmp_path / f"{KEY}.json"
    path.write_text(json.dumps(chunks), encoding="utf-8")
    llm = FakeLLM()
    llm.dates = ContractDates(
        agreement_date=date(1998, 9, 23), agreement_quote="Date: 9/23/98", effective_date=None, effective_quote=None
    )
    graph, _ = extract_contract(path, llm)

    assert graph.contracts[0].agreement_date == date(1998, 9, 23)
    assert "Date: 9/23/98" in llm.calls[1][1]  # the signature page was read


def test_failed_contract_removes_its_old_output(tmp_path):
    # A graph left from an earlier run would look current after a failed
    # run (review finding 10), so the old file goes before the error is raised.
    out_dir = tmp_path / "facts"
    out_dir.mkdir()
    old = out_dir / f"{KEY}.json"
    old.write_text("{}", encoding="utf-8")

    with pytest.raises(ExtractionError):
        extract_to_file(write_chunks(tmp_path), FailingLLM(), out_dir=out_dir)
    assert not old.exists()


def test_successful_contract_writes_its_graph(tmp_path):
    out_dir = tmp_path / "facts"
    out_dir.mkdir()
    extract_to_file(write_chunks(tmp_path), FakeLLM(), out_dir=out_dir)
    saved = ContractGraph.model_validate_json((out_dir / f"{KEY}.json").read_text(encoding="utf-8"))
    assert [c.category for c in saved.clauses] == ["Anti-Assignment"]


def test_invalid_graph_fails_only_that_contract(tmp_path, monkeypatch):
    # Any graph the schema rejects must become an ExtractionError naming the
    # contract, so the batch run reports it and goes on (findings 1 and 6).
    def invalid_build(*args, **kwargs):
        ContractGraph.model_validate({"contracts": "not a list"})

    monkeypatch.setattr(extract, "build_contract_graph", invalid_build)
    with pytest.raises(ExtractionError, match=KEY):
        extract_contract(write_chunks(tmp_path), FakeLLM())


def test_report_is_written_to_the_report_dir(tmp_path):
    # Phase 3 needs the quote-check numbers of every contract (share of facts
    # discarded); the report goes to its own folder, because the load reads
    # every .json in the facts folder as a graph.
    out_dir, report_dir = tmp_path / "facts", tmp_path / "reports"
    out_dir.mkdir()
    extract_to_file(
        write_chunks(tmp_path),
        FakeLLM(),
        out_dir=out_dir,
        report_dir=report_dir,
    )
    saved = json.loads((report_dir / f"{KEY}.json").read_text(encoding="utf-8"))
    assert saved["kept"] > 0 and saved["discarded_quotes"] == []
    assert sorted(p.name for p in out_dir.iterdir()) == [f"{KEY}.json"]  # only the graph


def test_skip_existing_keeps_only_contracts_without_a_graph(tmp_path):
    # --skip-existing: a contract that already has a graph costs no LLM call.
    out_dir = tmp_path / "facts"
    out_dir.mkdir()
    (out_dir / "done.json").write_text("{}", encoding="utf-8")
    paths = [tmp_path / "done.json", tmp_path / "todo.json"]
    assert extract.pending(paths, out_dir) == [tmp_path / "todo.json"]


def test_header_reads_the_whole_preamble(tmp_path):
    # Task 5b: a heading-only chunk 0 must not hide the parties in chunk 1.
    chunks = [
        {"id": "h0", "index": 0, "section": None, "text": "# EXHIBIT 10.1"},
        *[{**c, "index": c["index"] + 1} for c in CHUNKS],
    ]
    path = tmp_path / f"{KEY}.json"
    path.write_text(json.dumps(chunks), encoding="utf-8")
    llm = FakeLLM()
    extract_contract(path, llm)

    header_input = llm.calls[0][1]
    assert "# EXHIBIT 10.1" in header_input and CHUNKS[0]["text"] in header_input


class CoverPageLLM(FakeLLM):
    """Sees one party, or none, in a cover page; both once it reads the text that names them."""

    def __init__(self, first: list[PartyFact], second: list[PartyFact]):
        super().__init__()
        self.answers = [first, second]

    def parse(self, *, instructions, text, shape, what):
        answer = super().parse(instructions=instructions, text=text, shape=shape, what=what)
        return answer.model_copy(update={"parties": self.answers.pop(0)}) if shape is ContractHeader else answer


def _cover_page(tmp_path):
    """A cover long enough to be the whole preamble, then the contract."""
    cover = {"id": "h0", "index": 0, "section": None, "text": "# EXHIBIT 10.1 " + "Text omitted and filed apart. " * 12}
    path = tmp_path / f"{KEY}.json"
    path.write_text(json.dumps([cover, *[{**c, "index": c["index"] + 1} for c in CHUNKS]]), encoding="utf-8")
    return path


def test_a_header_with_fewer_than_two_parties_is_asked_again_with_more_text(tmp_path):
    # 12 of the 100 development contracts had fewer than two parties: the
    # preamble was a cover page, or the companies are named where they sign.
    llm = CoverPageLLM([], HEADER.parties)
    graph, _ = extract_contract(_cover_page(tmp_path), llm)
    headers = [text for shape, text in llm.calls if shape is ContractHeader]
    assert len(headers) == 2
    assert CHUNKS[0]["text"] not in headers[0] and CHUNKS[0]["text"] in headers[1]
    assert {p.name for p in graph.parties} == {"Excite, Inc.", "Vitamin Shoppe Industries Inc."}
    # The chunks are read with the parties of the second answer.
    assert all("Vitamin Shoppe Industries Inc." in text for shape, text in llm.calls if shape is ChunkFacts)


def test_parties_the_checks_would_drop_do_not_count_as_found(tmp_path):
    # The cover names neither company: two parties returned, none proven.
    llm = CoverPageLLM(HEADER.parties, HEADER.parties)
    graph, _ = extract_contract(_cover_page(tmp_path), llm)
    assert len(graph.parties) == 2


def test_the_first_header_stays_when_the_second_finds_no_more_parties(tmp_path):
    first = [HEADER.parties[0].model_copy(update={"name": "EXHIBIT 10.1", "quote": "# EXHIBIT 10.1"})]
    graph, _ = extract_contract(_cover_page(tmp_path), CoverPageLLM(first, [HEADER.parties[1]]))
    assert [p.name for p in graph.parties] == ["EXHIBIT 10.1"]


def _run_extract(monkeypatch, llm) -> str | int | None:
    """The extract command for one model, with a fake LLM; its exit code."""
    settings = SimpleNamespace(extraction_model=llm.model, contract_list="dev_first")
    # The made-up contract of these tests stands for the whole list.
    monkeypatch.setattr("contract_graphrag.ingestion.subset.list_keys", lambda name: {match_key(KEY)})
    monkeypatch.setattr(extract, "get_settings", lambda: settings)
    monkeypatch.setattr(extract, "extraction_llm", lambda settings: llm)
    monkeypatch.setattr(sys, "argv", ["extract"])
    with pytest.raises(SystemExit) as stop:
        extract.main()
    return stop.value.code


def test_a_failed_extraction_leaves_the_other_models_graph_untouched(tmp_path, monkeypatch):
    # A failure deletes the contract's old graph on purpose (see above). With
    # one folder for every model, it deleted a graph another model had made
    # and been paid for (phase 16, Task 1).
    monkeypatch.chdir(tmp_path)  # the command reads and writes data/ from the current folder
    interim = tmp_path / "data/interim"
    (interim / "chunks").mkdir(parents=True)
    write_chunks(interim / "chunks")

    assert _run_extract(monkeypatch, FakeLLM("model-a")) == 0
    saved = {p: p.read_bytes() for p in interim.rglob("*.json")}
    assert len(saved) == 3  # the chunks, the graph and its report

    assert _run_extract(monkeypatch, FailingLLM("model-b")) == 1
    assert {p: p.read_bytes() for p in interim.rglob("*.json")} == saved


def test_a_run_with_no_answers_deletes_nothing(tmp_path, monkeypatch):
    # Review of phase 16, finding 1: a wrong key failed every contract, and
    # each failure deleted a graph already paid for.
    monkeypatch.chdir(tmp_path)
    interim = tmp_path / "data/interim"
    (interim / "chunks").mkdir(parents=True)
    write_chunks(interim / "chunks")
    assert _run_extract(monkeypatch, FakeLLM("model-a")) == 0
    saved = {p: p.read_bytes() for p in interim.rglob("*.json")}

    assert "wrong key" in str(_run_extract(monkeypatch, NoAnswerLLM("model-a")))
    assert {p: p.read_bytes() for p in interim.rglob("*.json")} == saved
