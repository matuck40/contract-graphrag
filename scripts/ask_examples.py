"""Ask the example questions through the running API and write the phase 5 report.

    uv run uvicorn contract_graphrag.api.app:app --env-file .env   # in another terminal
    uv run --env-file .env python scripts/ask_examples.py

Each question is a POST /ask, as a client would send it. The tool path and the
sources the LLM gave (kept or dropped) are not in the API's answer, so they are
read from the question's trace in LangSmith. Costs about US$ 0.01-0.03 per
question. Writes docs/evaluation/phase-5-answers.md.
"""

import json
import time
import uuid
import warnings
from pathlib import Path

import httpx
from langsmith import Client

warnings.filterwarnings("ignore")  # langsmith's list_runs deprecation notice

API = "http://localhost:8000"
PROJECT = "contract-graphrag"
REPORT = Path("docs/evaluation/phase-5-answers.md")

# (label, question, thread key, what we expect). The same thread key = the same
# conversation; "new" gets a fresh thread.
QUESTIONS = [
    ("5.2 · one contract", "Who owns the user data in the Vitamin Shoppe agreement?", "q1",
     "search_chunks, then the answer"),
    ("5.2 · count", "How many contracts bind Excite to an anti-assignment clause?", "q2",
     "filter_contracts, then the answer (never a count of search results)"),
    ("5.2 · filter, then details", "What obligations does Excite have in contracts governed by California law?", "q3",
     "filter_contracts, then get_contract_details for each, then the answer"),
    ("5.2 · vague", "What happens to confidential information when the agreement ends?", "q4",
     "search_chunks, then get_graph_context, then the answer"),
    ("Focus 1 · not in the contracts", "What is the capital of France?", "q5",
     "no tool or a search with no match; says it is not in the contracts, no sources"),
    ("Focus 3 · misspelled party", "Which contracts does Exite have?", "q6",
     "an error listing the names, a retry with Excite, then the answer"),
    ("Focus 4 · follow-up, same thread", "And which of those are governed by New York law?", "q2",
     "uses the previous turn (the Excite anti-assignment contracts)"),
    ("Focus 4 · same follow-up, new thread", "And which of those are governed by New York law?", "q7",
     "no previous turn: asks what \"those\" means, or answers for all contracts"),
    ("Task 9 finding · law only", "Which contracts are governed by the laws of Delaware?", "q8",
     "filter_contracts by law, then the text fetched before citing"),
]


def trace_of(client: Client, thread_id: str, after: float) -> dict:
    """The tool path and the LLM's own sources, from the newest trace of the thread."""
    for _ in range(20):  # traces arrive a few seconds after the answer
        roots = [r for r in client.list_runs(project_name=PROJECT, is_root=True, limit=20,
                                             filter=f'and(eq(metadata_key, "thread_id"), eq(metadata_value, "{thread_id}"))')
                 if r.start_time.timestamp() >= after - 5 and r.end_time]
        if roots:
            break
        time.sleep(2)
    else:
        return {"steps": [], "given": [], "tokens": None}
    root = max(roots, key=lambda r: r.start_time)
    # The child runs arrive one by one: wait until each tool step has the LLM
    # call that read its result (one LLM call more than tool steps).
    for _ in range(10):
        runs = sorted(client.list_runs(project_name=PROJECT, trace_id=root.trace_id), key=lambda r: r.start_time)
        steps: dict = {}  # one "tools" node = one step; calls in it ran in parallel
        for run in runs:
            if run.run_type == "tool":
                args = {k: v for k, v in (run.inputs or {}).items() if v is not None}
                steps.setdefault(run.parent_run_id, []).append(f"{run.name}({json.dumps(args, ensure_ascii=False)[1:-1]})")
        if sum(r.run_type == "llm" for r in runs) == len(steps) + 1:
            break
        time.sleep(2)
    llm = [r for r in runs if r.run_type == "llm"]
    given = []
    if llm:
        message = llm[-1].outputs["generations"][0][0]["message"]
        content = message.get("kwargs", message).get("content") or "{}"
        try:
            given = json.loads(content).get("sources", [])
        except json.JSONDecodeError:
            pass
    # Summed from the LLM calls: the root total may not be filled in yet.
    tokens = sum((r.prompt_tokens or 0) + (r.completion_tokens or 0) for r in llm)
    return {"steps": list(steps.values()), "given": given, "tokens": tokens, "llm_calls": len(llm)}


def main() -> None:
    client, threads, rows = Client(), {}, []
    with httpx.Client(base_url=API, timeout=120) as http:
        assert http.get("/health").json()["status"] == "ok", "start the API first"
        for label, question, key, expected in QUESTIONS:
            thread_id = threads.setdefault(key, f"phase5-{key}-{uuid.uuid4().hex[:8]}")
            start = time.time()
            response = http.post("/ask", json={"question": question, "thread_id": thread_id})
            seconds = time.time() - start
            body = response.json()
            trace = trace_of(client, thread_id, start) if response.status_code == 200 else {"steps": [], "given": []}
            kept = {(s["chunk_id"], s["quote"]) for s in body.get("sources", [])}
            dropped = [s for s in trace["given"] if (s["chunk_id"], s["quote"]) not in kept]
            rows.append(dict(label=label, question=question, expected=expected, status=response.status_code,
                             seconds=seconds, body=body, dropped=dropped, **trace))
            print(f"{response.status_code} {seconds:5.1f}s  {label}: {len(kept)} kept, {len(dropped)} dropped")
    REPORT.write_text(render(rows))
    print("wrote", REPORT)


def render(rows: list[dict]) -> str:
    lines = ["# Phase 5: the agent on the example questions", "",
             "Generated by `scripts/ask_examples.py`: each question sent to `POST /ask` on the running API, "
             "the tool path and the LLM's own sources read from its LangSmith trace. "
             "Model `gpt-5.4-mini`, `temperature=0`; answers vary a little between runs.", "",
             "| # | Question | Status | Time | Tool steps | Sources kept / dropped |", "|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        lines.append(f"| {i} | {r['label']} | {r['status']} | {r['seconds']:.1f} s | {len(r['steps'])} "
                     f"| {len(r['body'].get('sources', []))} / {len(r['dropped'])} |")
    for i, r in enumerate(rows, 1):
        lines += ["", f"## {i}. {r['label']}", "", f"**Question:** {r['question']}  ",
                  f"**Expected:** {r['expected']}", "", "**Tool path** (calls in one step ran in parallel):", ""]
        lines += [f"{n}. " + " · ".join(f"`{c}`" for c in step) for n, step in enumerate(r["steps"], 1)] or ["none"]
        lines += ["", "**Answer:**", ""] + ["> " + line for line in str(r["body"].get("answer", r["body"])).splitlines()]
        lines += ["", "**Sources kept:**", ""]
        lines += [f"- `{s['doc_id'][:8]}` `{s['chunk_id'][:8]}`: \"{s['quote']}\"" for s in r["body"].get("sources", [])] or ["none"]
        if r["dropped"]:
            lines += ["", "**Sources dropped** (quote not found word for word in a tool result of the turn):", ""]
            lines += [f"- `{s['chunk_id'][:8]}`: \"{s['quote']}\"" for s in r["dropped"]]
        lines += ["", f"{r['seconds']:.1f} s · {r.get('llm_calls', '?')} LLM calls · {r.get('tokens') or '?'} tokens"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
