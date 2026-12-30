<p align="center">
  <img src="docs/brand/logo.svg" width="128" height="128" alt="contract-graphrag logo: a contract page whose lines connect to graph nodes">
</p>

<h1 align="center">contract-graphrag</h1>

<p align="center">
  <b>Ask questions across 30 commercial contracts and get answers that quote the contract text.</b><br>
  On contracts it had never seen, a knowledge graph built from them answers as well as plain RAG, for half the cost per question and half the wait.
</p>

<p align="center">
  <a href="https://github.com/matuck40/contract-graphrag/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/matuck40/contract-graphrag/ci.yml?branch=main&style=flat-square&label=CI"></a>
  <a href=".python-version"><img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776ab?style=flat-square&logo=python&logoColor=white"></a>
  <a href="https://fastapi.tiangolo.com"><img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white"></a>
  <a href="https://github.com/astral-sh/ruff"><img alt="Ruff" src="https://img.shields.io/badge/lint-Ruff-261230?style=flat-square&logo=ruff"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/matuck40/contract-graphrag?style=flat-square"></a>
</p>

<p align="center">
  <a href="#results">Results</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#get-started">Get started</a> ·
  <a href="#development">Development</a> ·
  <a href="#status-and-limits">Status and limits</a>
</p>

<p align="center">
  <img src="docs/ui-source-panel.png" alt="The web page: a question about Pennsylvania law, its answer with its sources, and one source open in its contract, the quote highlighted" width="100%">
</p>

| Unseen contracts | Cost and wait | Every quote checked | Delivery |
|---|---|---|---|
| **29 of 39** questions right, level with plain RAG (28 to 29) | **US$ 0.03** for the 39 questions and 2.9 s for a typical one, against US$ 0.06 and 5.6 s for plain RAG; the graph itself cost US$ 0.42 to build | a quote not copied word for word from a tool result is dropped; 95% of the kept ones support their claim | CI on every push, 643 offline tests, API image 495 MB, runs on local Kubernetes |

## Results

Questions with exact answers, computed from CUAD's human annotations, go to
two agents that differ only in their tools: plain RAG searches the contract
text; GraphRAG can also filter and walk a graph of the parties, laws and
clauses extracted from it. Same model (Claude Haiku 5.5), same limits, same
source check, three rounds each.

**Held-out: 30 contracts sealed until everything was frozen, measured once.**

| System | Single-passage | Cross-document | All | Sources supported | Cost per round |
|---|---|---|---|---|---|
| Plain RAG | 18 of 20 | 10 to 11 of 19 | 28 to 29 of 39 | 91 to 98% | US$ 0.06 |
| GraphRAG | 19 of 20 | 10 of 19 | **29 of 39** | 94 to 95% | US$ 0.03 |

**Development: the 30 contracts and 40 questions the fixes were chosen on.**

| System | Single-passage | Cross-document | All |
|---|---|---|---|
| Plain RAG | 19 to 20 of 20 | 9 to 10 of 20 | 28 to 29 of 40 |
| GraphRAG | 20 of 20 | 14 of 20 | 34 of 40 |

The lead of the graph on the development questions did not carry over. Part of
it may be the questions: in the first set the same companies sign several
contracts, and the graph joins them; in the held-out set no company signs two.
Part is the graph: a list is right only if complete, and the graph holds 81% of
the clauses. The cause of each wrong answer is in
[the held-out report](docs/evaluation/phase-18-heldout.md); the development
scores are in [phase 17](docs/evaluation/phase-17-claude.md), and the first
evaluation in [phase 6](docs/evaluation/phase-6-results.md). To run it again
(paid: the costs above, and a LangSmith key for the experiments):

```bash
uv run --env-file .env python scripts/evaluate.py --system graphrag
uv run --env-file .env python scripts/evaluate.py --system rag
```

## How it works

![Architecture: ingestion, query and quality](docs/architecture.svg)

Plain RAG retrieves the chunks most similar to the question, which works when
the answer sits in one passage and fails when it has to be counted, compared
or connected across contracts. Here, ingestion runs once: each PDF is cut into
chunks and indexed in OpenArch for hybrid search, and an LLM extracts the
parties, governing laws and 33 kinds of clauses into Neo4j, each fact tied to
the chunk that proves it. At question time a Deep Agents agent combines four
tools, chunk search and three fixed graph queries, and the API keeps only the
quotes it can find word for word in what the tools returned. The web page
shows each tool call as it happens, and a click on a quote opens its contract
at that passage. Conversations are saved in Postgres, every step is traced in LangSmith, and the API logs one
JSON line per event.

The design is in [docs/spec.md](docs/spec.md); how each part was built, phase
by phase, with a figure for each, is in
[docs/how-it-works.md](docs/how-it-works.md).

## Get started

Requirements: [uv](https://docs.astral.sh/uv/), Docker, an OpenAI API
key (the embeddings) and access to the Claude API: sign in with
`ant auth login` ([ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart))
or put an `ANTHROPIC_API_KEY` in `.env`. Building the graph costs about
US$ 0.24 of Claude calls, plus a little for the embeddings; a question then
costs about a tenth of a cent (US$ 0.03 for the 40 of the evaluation).

```bash
git clone https://github.com/matuck40/contract-graphrag && cd contract-graphrag
make install                                                   # dependencies and dev tools
cp .env.example .env                                           # then fill in the OpenAI key and the passwords
ant auth login                                                 # or set ANTHROPIC_API_KEY in .env
docker compose -f infra/docker-compose.yml --env-file .env up -d   # OpenArch, Neo4j, Postgres
# Download CUAD_v1.zip from https://www.atticusprojectai.org/cuad and unzip it into data/raw/
uv run python -m contract_graphrag.ingestion.ingest                # 30 contracts -> chunks in OpenArch
uv run python scripts/preview_chunks.py --all --save               # the chunks the extraction reads
uv run python -m contract_graphrag.ingestion.extraction.extract    # LLM: facts per contract
uv run python -m contract_graphrag.ingestion.extraction.clause_check   # LLM: each clause checked
uv run python -m contract_graphrag.ingestion.graph.load            # facts -> Neo4j
uv run uvicorn contract_graphrag.main:app --env-file .env          # open http://localhost:8000/
```

Every step, what it prints and what it costs, the API by `curl`, the local
Kubernetes cluster (`scripts/kind-up.sh`) and the pages that show the data:
[docs/running.md](docs/running.md).

## Development

```bash
make install      # uv sync: the dependencies and the dev tools (pytest, Ruff, ty)
make format       # rewrite the layout and sort the imports
make check        # what CI runs: Ruff lint, format check, ty, offline tests
make              # list every target
```

[Ruff](https://docs.astral.sh/ruff/) lints and formats (line length 120,
security rules on); [ty](https://docs.astral.sh/ty/) checks the type hints of
`src/`, `scripts/` and `tests/`. Every rule turned off, file or line, says why next to
it, in `pyproject.toml` or in a `# noqa` comment.

## Tests

```bash
make test               # unit tests: no network, no key, about ten seconds
make test-integration   # needs Docker running, .env and the CUAD data; paid API calls
```

The unit tests use fake OpenAI, Claude and OpenArch clients. The integration tests
run the real pipeline on a few contracts, check that a rerun changes nothing,
and that a search filtered by one contract never returns another's chunks.
The ingestion ones cost a fraction of a cent, since embeddings come from the
cache; the extraction one makes 32 LLM calls (about US$ 0.01) and fails if
a fact of the Vitamin Shoppe ground truth is missing, other than those of the
one clause the extraction is known to miss.

One unit test is a safety net for the extraction rules: it rebuilds the
ground truth from the facts a perfect LLM would return, on the real chunks,
and fails if any rule drops a true fact. Two more keep the docs honest: the
Python examples of the README and `docs/` are type-checked, and every
relative link and image in them must exist.

## Repository layout

```
src/contract_graphrag/        one folder per domain; shared pieces at the top
  main.py          FastAPI app: opens the clients, mounts the routers
  config.py        settings read from .env
  clients.py       connections opened once at start-up, closed at shutdown
  database.py      conversation memory on Postgres (LangGraph checkpointer)
  dependencies.py  what every route can ask for (FastAPI Depends)
  exceptions.py    shared errors: a service down (503), the rest (500)
  http_client.py   the one HTTP client, shared by OpenArch and OpenAI
  logs.py          JSON log lines, the request id middleware
  vector_store.py  the VectorStore interface the search depends on
  chunks.py        chunk ids and overlap, shared with the ingestion
  embeddings.py    embedding vectors from the OpenAI API
  chat/            POST /ask and /ask/stream: router, service, schemas
    agent/         the agent, its prompt, the source check
    tools/         the four agent tools, argument checks, chunk search
  contracts/       GET /contracts/{doc_id}: a contract read back, cut at a quote
  conversations/   GET /conversations/{thread_id}: repository, service, router
  health/          GET /health: one check per service
  ui/              GET /: the web page (one HTML file) that asks through /ask/stream
  graph_model/     graph schema, name normalization, quote check
  neo4j_db/        Neo4j client with a time limit on every query
  openarch/        OpenArch REST client and its VectorStore
  ingestion/       the load path, never imported by the API
    subset, parse, clean, chunking, parquet, ingest, pipeline
    extraction/    prompt, llm, facts, build, clause_check, compare, extract
    graph/         amendments, evidence, Neo4j load
  evaluation/      golden set, scoring, extraction evaluation
scripts/           chunk preview and viewer, evaluation, kind-up.sh, the phases figure
tests/             unit/ mirrors the source folders; integration/;
                   fixtures/ (the hand-written ground truth); shared fakes
infra/             docker-compose.yml, kind-config.yaml
k8s/               Kubernetes manifests: services, API, ingestion Job
Dockerfile         two images: the API (the default) and the ingestion Job
.github/           CI: tests and image build on every push
docs/              spec, how-it-works, running, results, plans, figures
```

## Status and limits

All 15 phases of [the plan](docs/spec.md#9-development-phases) are done, and so
is the move to Claude and to unseen contracts
([phases 16 to 18](docs/plans/2026-12-28-phase-16-18-claude-and-more-contracts.md)).
What it does not do, or not yet:

- **The graph does not beat plain RAG on unseen contracts.** It ties, for half
  the cost per question, and building the graph costs what about 500 questions
  save. 39 questions are few, and none of them joins several contracts of
  one company.
- **The extraction is the main source of error.** Eight of GraphRAG's ten wrong
  answers are laws or clauses the graph lacks, has wrong or has in excess.
- **A checked quote is a real quote, not proof of the claim.** The source
  check proves the text exists in the contract; whether it supports the
  answer was judged by Claude subagents (94 to 95%), not by people.
- **Local only.** One API replica on a local kind cluster; the images are not
  pushed to a registry, and a conversation's busy lock (409) lives in one
  process.
- **30 contracts, English, from CUAD.** No upload: ingestion is a script and a
  Kubernetes Job, not an endpoint.

## Data, credits and license

The contracts come from the Contract Understanding Atticus Dataset,
[CUAD v1](https://www.atticusprojectai.org/cuad), by The Atticus Project,
licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
CUAD itself is not redistributed here (download it as shown in
[Get started](#get-started)); two pieces of it are: the 33 clause category
definitions in `src/contract_graphrag/ingestion/extraction/prompt.py` and the
contract quotes in `tests/fixtures/`. They stay under CC BY 4.0. The
contracts are public SEC filings.

The code is released under the [MIT License](LICENSE).
