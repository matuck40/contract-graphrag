"""Extract contracts end to end: saved chunks -> LLM facts -> checked graph.

This module chains the phase-2 steps for one contract at a time:
    chunks JSON -> extract_header (pass 1) -> extract_chunk on every chunk
    (pass 2) -> build_contract_graph -> facts/<contract>.json, in the
    folder of the extraction model (run_dirs.py)

Run it from the repository root (needs the key of the provider of
EXTRACTION_MODEL and the chunks saved by `scripts/preview_chunks.py --all --save`):
    uv run python -m contract_graphrag.ingestion.extraction.extract --only VITAMIN

Why a whole contract fails at once: if the LLM fails on one chunk, the graph
would silently miss that chunk's facts, so nothing is written for that
contract and the run ends with exit code 1.
"""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from pydantic import ValidationError

from contract_graphrag.config import get_settings
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.extraction.build import BuildReport, build_contract_graph, preamble, proven_parties
from contract_graphrag.ingestion.extraction.dates import opening_and_signatures, with_dates
from contract_graphrag.ingestion.extraction.llm import extract_chunk, extract_dates, extract_header
from contract_graphrag.ingestion.extraction.run_dirs import run_dirs
from contract_graphrag.ingestion.extraction.structured import ExtractionError, RunStopped, StructuredLLM, extraction_llm
from contract_graphrag.ingestion.subset import saved_files

CHUNKS_DIR = Path("data/interim/chunks")  # written by phase 1, the same for every model


def load_chunks(path: Path) -> list[dict]:
    """The chunks of one contract, in contract order."""
    chunks = json.loads(path.read_text(encoding="utf-8"))
    return sorted(chunks, key=lambda chunk: chunk["index"])


def extract_contract(chunks_path: Path, llm: StructuredLLM) -> tuple[ContractGraph, BuildReport]:
    """The checked graph of one contract and the report of dropped facts.

    The file name (without .json) is the contract key, the same key phase 1
    used for the chunk ids. Raises ExtractionError, naming the chunk, if
    the LLM fails on any chunk.
    """
    chunks = load_chunks(chunks_path)
    if not chunks:
        raise ValueError(f"{chunks_path.name}: no chunks")
    # Pass 1: parties, title and dates from the preamble: chunk 0, joined with
    # the next chunks when chunk 0 is only a heading ("# EXHIBIT 10.1").
    pre = preamble(chunks)
    header = extract_header(pre, llm)
    # A contract has at least two parties. With fewer, the preamble was a cover
    # page or the names are where the parties sign: ask once more, with both.
    # Not the first choice: the longer text made other headers lose companies.
    if proven_parties(header, pre) < 2:
        longer = opening_and_signatures(chunks)
        second = extract_header(longer, llm)
        if proven_parties(second, longer) > proven_parties(header, pre):
            header, pre = second, longer
    # The two start dates are asked apart, with more text and the signature pages.
    header = with_dates(header, extract_dates(opening_and_signatures(chunks), llm), chunks)
    # Pass 2: every chunk, the first one included, told who the parties are.
    facts = {chunk["id"]: extract_chunk(chunk, header.parties, llm) for chunk in chunks}
    try:
        return build_contract_graph(chunks_path.stem, chunks, header, facts, header_chunks=pre)
    except ValidationError as error:
        # ContractGraph rejected the merged facts: this contract fails, named,
        # and a batch run goes on with the next one.
        raise ExtractionError(f"{chunks_path.stem}: the graph is invalid: {error}") from error


def extract_to_file(
    chunks_path: Path, llm: StructuredLLM, *, out_dir: Path, report_dir: Path | None = None
) -> tuple[ContractGraph, BuildReport]:
    """Extract one contract and write its graph to out_dir/<contract>.json
    (and, if report_dir is given, its quote-check report to report_dir).

    If the LLM's answer cannot be used, the contract's old output is removed
    before the error is raised again, so a graph from an earlier run never
    looks current. RunStopped removes nothing: the API gave no answer.
    """
    out = out_dir / chunks_path.name
    report_out = report_dir / chunks_path.name if report_dir else None
    try:
        graph, report = extract_contract(chunks_path, llm)
    except ExtractionError:
        out.unlink(missing_ok=True)
        if report_out:
            report_out.unlink(missing_ok=True)
        raise
    out.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    if report_out:
        report_out.parent.mkdir(parents=True, exist_ok=True)  # report_dir
        report_out.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return graph, report


def pending(paths: list[Path], out_dir: Path) -> list[Path]:
    """The chunk files whose contract has no graph in out_dir yet (--skip-existing)."""
    return [path for path in paths if not (out_dir / path.name).exists()]


def print_report(graph: ContractGraph, report: BuildReport) -> None:
    counts = graph.counts()
    print("  " + ", ".join(f"{name} {n}" for name, n in counts.items()))
    dropped = len(report.discarded_quotes) + len(report.unknown_parties) + len(report.value_mismatches)
    print(f"  facts kept {report.kept}, dropped {dropped}")
    for title, items in (
        ("quote not in its chunk", report.discarded_quotes),
        ("unknown party", report.unknown_parties),
        ("value not in its quote", report.value_mismatches),
        ("kept, quote does not name it", report.weak_quotes),
    ):
        for item in items:
            print(f"    {title}: {item}")


def main() -> None:
    # Command-line options: which contracts to extract.
    args = argparse.ArgumentParser(description="Extract graph facts from saved contract chunks.")
    args.add_argument("--only", help="extract only contracts whose file name contains this text")
    args.add_argument(
        "--skip-existing",
        action="store_true",
        help="leave out contracts that already have a graph (no LLM cost for them)",
    )
    opts = args.parse_args()

    settings = get_settings()
    paths = saved_files(CHUNKS_DIR, settings.contract_list)
    if opts.only:
        paths = [p for p in paths if opts.only.upper() in p.name.upper()]
    if not paths:
        raise SystemExit(
            f"No chunks match {opts.only!r} in {CHUNKS_DIR}" if opts.only else f"No chunks in {CHUNKS_DIR}"
        )
    dirs = run_dirs(settings.extraction_model)
    if opts.skip_existing:
        paths = pending(paths, dirs.facts)
        if not paths:
            raise SystemExit(f"Every selected contract already has a graph in {dirs.facts}")

    # One LLM for the whole run, built from .env; it counts its tokens.
    llm = extraction_llm(settings)

    failures = 0
    dirs.facts.mkdir(parents=True, exist_ok=True)
    for path in paths:
        print(path.stem)
        try:
            graph, report = extract_to_file(path, llm, out_dir=dirs.facts, report_dir=dirs.reports)
        except ExtractionError as error:
            # No graph for this contract (a partial one would look complete).
            failures += 1
            print(f"  FAILED: {error}")
            continue
        except RunStopped as error:
            raise SystemExit(
                f"  STOPPED: {error}\nThis contract and the ones after it keep the graphs they had; {llm.usage}"
            ) from error
        print_report(graph, report)

    print(
        f"\n{len(paths) - failures} contracts written to {dirs.facts}, {failures} failed; "
        f"model {llm.model}, {llm.usage}"
    )
    # Exit code 1 tells a script or CI that something went wrong.
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
