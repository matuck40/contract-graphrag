"""Check every extracted clause with one small question (phase 3, Task 6b).

Run (after the extraction, before the load and the evaluation):
    uv run python -m contract_graphrag.ingestion.extraction.clause_check [--only TEXT]

What: for each clause in a contract graph, the LLM is asked whether the
passage it came from answers its CUAD category's question with yes. A clause
that does not fit is dropped from the graph with its HAS_CLAUSE, BINDS and
BENEFITS edges. In the folder of the extraction model (run_dirs.py), reads
the graphs of the extraction (facts/), writes the checked graphs to
facts_checked/ (what the load and the evaluation read) and every verdict,
with its quote and reason, to clause_checks/. The extraction's own output is never changed,
so a new extraction is always the input of the next check.

Why: the first evaluation (Task 6) counted many clauses CUAD does not have.
An audit by independent judges found about two in three were wrong labels:
a clause on the same topic, or one saying the opposite ("nothing in this
Agreement is intended to confer benefits ... other than the parties" filed
as Third Party Beneficiary). Asking one question about one clause costs far
less than extracting again (the passage and one definition, an answer of one
sentence), and saved verdicts are reused, so a re-run costs nothing.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from contract_graphrag.config import get_settings
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.extraction.extract import CHUNKS_DIR, load_chunks
from contract_graphrag.ingestion.extraction.llm import check_clause
from contract_graphrag.ingestion.extraction.prompt import CHECK_INSTRUCTIONS
from contract_graphrag.ingestion.extraction.run_dirs import run_dirs
from contract_graphrag.ingestion.extraction.structured import ExtractionError, RunStopped, StructuredLLM, extraction_llm
from contract_graphrag.ingestion.subset import saved_files

# Which instructions gave a verdict: a saved verdict is reused only under the
# same instructions, since new ones can change the answer.
CHECK_PROMPT_ID = hashlib.sha256(CHECK_INSTRUCTIONS.encode()).hexdigest()[:12]


class CheckFailed(ExtractionError):
    """The LLM failed on one clause; verdicts holds the answers already paid for."""

    def __init__(self, error: ExtractionError | RunStopped, verdicts: list[dict]):
        super().__init__(str(error))
        self.verdicts = verdicts


def drop_clauses(graph: ContractGraph, clause_ids: set[str]) -> ContractGraph:
    """The graph without these clauses and without every edge that touches them."""
    data = graph.model_dump()
    data["clauses"] = [c for c in data["clauses"] if c["clause_id"] not in clause_ids]
    data["relationships"] = [
        r for r in data["relationships"] if r["source"] not in clause_ids and r["target"] not in clause_ids
    ]
    return ContractGraph.model_validate(data)


def check_contract(
    graph: ContractGraph, chunks: list[dict], llm: StructuredLLM, *, saved: list[dict] | None = None
) -> tuple[ContractGraph, list[dict]]:
    """(the graph without the clauses that do not fit, one verdict per clause).

    A saved verdict is reused when its clause has the same id and quote and
    it came from the same instructions, model and effort; otherwise the clause is
    asked again. Raises CheckFailed, with the verdicts so far, if a call fails.
    """
    passages = {chunk["id"]: chunk["text"] for chunk in chunks}
    known = {
        (v["clause_id"], v["quote"]): v
        for v in saved or []
        if v.get("prompt") == CHECK_PROMPT_ID and v.get("model") == llm.model and v.get("effort") == llm.effort
    }
    verdicts = []
    for clause in graph.clauses:
        verdict = known.get((clause.clause_id, clause.text))
        if verdict is None:
            try:
                answer = check_clause(clause, passages[clause.chunk_id], llm)
            except (ExtractionError, RunStopped) as error:
                raise CheckFailed(error, verdicts) from error
            verdict = {
                "clause_id": clause.clause_id,
                "category": clause.category,
                "quote": clause.text,
                "chunk_id": clause.chunk_id,
                "fits": answer.fits,
                "reason": answer.reason,
                "prompt": CHECK_PROMPT_ID,
                "model": llm.model,
                "effort": llm.effort,
            }
        verdicts.append(verdict)
    rejected = {str(v["clause_id"]) for v in verdicts if not v["fits"]}
    return drop_clauses(graph, rejected), verdicts


def stale_checks(facts_dir: Path, checked_paths: list[Path]) -> list[str]:
    """Checked graphs that do not match the extraction: no extracted graph
    any more (its re-extraction failed), or an older check than the
    extraction. The load and the evaluation refuse to read them."""
    stale = []
    for checked in checked_paths:
        extracted = facts_dir / checked.name
        if not extracted.exists() or checked.stat().st_mtime < extracted.stat().st_mtime:
            stale.append(checked.name)
    return stale


def check_file(
    name: str,
    llm: StructuredLLM,
    *,
    facts_dir: Path,
    checks_dir: Path,
    out_dir: Path,
    chunks_dir: Path = CHUNKS_DIR,
) -> list[dict]:
    """Check one contract: facts_dir/name in, out_dir/name and checks_dir/name
    out; returns the verdicts. If the LLM fails on a clause, the verdicts
    already paid for are saved, no checked graph is written, and the
    error goes on to the caller: CheckFailed, or RunStopped as it came."""
    checks = checks_dir / name
    saved = json.loads(checks.read_text(encoding="utf-8")) if checks.exists() else []
    graph = ContractGraph.model_validate_json((facts_dir / name).read_text(encoding="utf-8"))
    try:
        checked, verdicts = check_contract(graph, load_chunks(chunks_dir / name), llm, saved=saved)
    except CheckFailed as failed:
        # Keep the new answers and the older ones for the clauses not reached.
        answered = {(v["clause_id"], v["quote"]) for v in failed.verdicts}
        kept = failed.verdicts + [v for v in saved if (v["clause_id"], v["quote"]) not in answered]
        checks.write_text(json.dumps(kept, indent=2), encoding="utf-8")
        if isinstance(failed.__cause__, RunStopped):
            raise failed.__cause__ from None
        raise
    checks.write_text(json.dumps(verdicts, indent=2), encoding="utf-8")
    (out_dir / name).write_text(checked.model_dump_json(indent=2), encoding="utf-8")
    return verdicts


def main() -> None:
    args = argparse.ArgumentParser(description="Check every extracted clause against its CUAD category.")
    args.add_argument("--only", help="check only contracts whose file name contains this text")
    opts = args.parse_args()

    settings = get_settings()
    dirs = run_dirs(settings.extraction_model)
    names = [p.name for p in saved_files(dirs.facts, settings.contract_list)]
    if opts.only:
        names = [n for n in names if opts.only.upper() in n.upper()]
    if not names:
        raise SystemExit(f"No contract graphs in {dirs.facts}: run the extraction first")

    llm = extraction_llm(settings)
    dirs.checks.mkdir(parents=True, exist_ok=True)
    dirs.checked.mkdir(parents=True, exist_ok=True)

    failures = dropped = total = 0
    for name in names:
        try:
            verdicts = check_file(
                name,
                llm,
                facts_dir=dirs.facts,
                checks_dir=dirs.checks,
                out_dir=dirs.checked,
            )
        except ExtractionError as error:
            # No checked graph for this contract: a stale one would look current.
            (dirs.checked / name).unlink(missing_ok=True)
            failures += 1
            print(f"{Path(name).stem}\n  FAILED: {error}")
            continue
        except RunStopped as error:
            raise SystemExit(
                f"{Path(name).stem}\n  STOPPED: {error}\n"
                f"Verdicts already given are saved: run it again to go on. {llm.usage}"
            ) from error
        rejected = [v for v in verdicts if not v["fits"]]
        dropped, total = dropped + len(rejected), total + len(verdicts)
        print(f"{Path(name).stem}: {len(verdicts) - len(rejected)} of {len(verdicts)} clauses kept")
        for v in rejected:
            print(f"  dropped {v['category']}: {v['reason']}")

    print(f"\n{dropped} of {total} clauses dropped, {failures} contracts failed; model {llm.model}, {llm.usage}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
