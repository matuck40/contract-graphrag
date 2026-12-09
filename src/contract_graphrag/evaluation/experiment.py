"""The pieces of a phase 6 experiment that need no network.

What: the golden set as LangSmith examples; one question run through an
agent, with its sources checked and any failure kept as an answer of None;
the items handed to the subagent judges; their verdicts as LangSmith
feedback. scripts/evaluate.py wires them to the real clients.

Why: the evaluation must score a failure as a wrong answer, not stop on
it (plan, Review Focus 6), and the subagents must see only checked sources,
the ones the user would see.
"""

from collections.abc import Callable

from openai import APITimeoutError

from contract_graphrag.agent.agent import AgentAnswer, AgentLimitError
from contract_graphrag.agent.sources import check_sources
from contract_graphrag.api.app import SERVICE_ERRORS

DATASET_NAME = "contract-graphrag-golden"


def examples(golden: list[dict]) -> list[dict]:
    """Golden-set lines as LangSmith examples: the question goes in, the
    golden answer is the reference, the id and group are metadata."""
    return [
        {
            "inputs": {"question": q["question"]},
            "outputs": {"answer": q["answer"], "answer_kind": q["answer_kind"], "contracts": q["contracts"]},
            "metadata": {"id": q["id"], "group": q["group"], "type": q["type"]},
        }
        for q in golden
    ]


def pick(every: list, order: list[str], limit: int | None) -> list:
    """The examples in golden-set order (`order`: the ids as in the file),
    or `limit` of them taken from both groups in turn. The file already
    takes the question types in turn, so a short run mixes them too."""
    position = {id_: i for i, id_ in enumerate(order)}
    ordered = sorted(every, key=lambda e: position[e.metadata["id"]])
    if not limit:
        return ordered
    single = [e for e in ordered if e.metadata["group"] == "single"]
    cross = [e for e in ordered if e.metadata["group"] == "cross"]
    return [e for pair in zip(single, cross) for e in pair][:limit]


def run_question(ask: Callable[[str], AgentAnswer], question: str) -> dict:
    """One question through one agent. A limit, a timeout or a service down
    is an answer of None with the error: scored wrong, never retried."""
    try:
        result = ask(question)
    except (AgentLimitError, APITimeoutError, *SERVICE_ERRORS) as error:
        return {"answer": None, "sources": [], "dropped": 0, "tool_calls": [],
                "error": f"{type(error).__name__}: {error}"}
    kept, dropped = check_sources(result.sources, result.tool_results)
    return {
        "answer": result.answer,
        "sources": [s.model_dump() for s in kept],
        "dropped": len(dropped),
        "tool_calls": result.tool_calls,
        "error": None,
    }


def experiment_prefix(system: str, model: str, commit: str) -> str:
    """'rag-gpt-5.4-mini-a4ea399': which system, model and code ran."""
    return f"{system}-{model}-{commit}"


def subagent_items(rows: list[dict]) -> list[dict]:
    """What the subagent judges get (docs/evaluation/judge-instructions.md):
    each answer Python could not score, and each answer with sources.
    A failed run (answer None) is already wrong and has no sources."""
    items = []
    for row in rows:
        outputs, example = row["outputs"], row["example"]
        if outputs["answer"] is None:
            continue
        needs_answer = row["python"]["score"] is None
        needs_sources = bool(outputs["sources"])
        if not (needs_answer or needs_sources):
            continue
        items.append({
            "example_id": example["id"],
            "run_id": row["run_id"],
            "question": example["question"],
            "golden_answer": example["answer"],
            "golden_contracts": example["contracts"],
            "answer": outputs["answer"],
            "sources": outputs["sources"],
            "judge": "both" if needs_answer and needs_sources else "answer" if needs_answer else "sources",
        })
    return items


def feedback_items(verdicts: list[dict]) -> list[dict]:
    """The subagents' verdicts as LangSmith feedback on each run: `correct`
    where they judged the answer, `source_support` (the share of supported
    sources, measurement 3) where they judged the sources."""
    items = []
    for verdict in verdicts:
        if verdict.get("correct") is not None:
            items.append({"run_id": verdict["run_id"], "key": "correct",
                          "score": int(verdict["correct"]), "comment": verdict["reason"]})
        sources = verdict.get("sources") or []
        if sources:
            share = sum(s["supported"] for s in sources) / len(sources)
            comment = " | ".join(f"{s['chunk_id']}: {s['reason']}" for s in sources)
            items.append({"run_id": verdict["run_id"], "key": "source_support",
                          "score": share, "comment": comment})
    return items
