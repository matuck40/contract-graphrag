# contract-graphrag

GraphRAG over commercial contracts. The claim under test: on questions whose
answer is spread across several contracts ("which contracts are governed by
New York law, and with whom?"), a knowledge graph built from the contracts
answers better than plain RAG, and every answer cites the chunks it came from.

Plain RAG retrieves the chunks most similar to the question. That works when
the answer sits in one passage and fails when it has to be counted, compared
or connected across documents. GraphRAG extracts entities and relations from
every chunk once, at ingestion, and lets the agent combine chunks with graph
facts at question time.

![Architecture: ingestion, query and quality](docs/architecture.svg)

The full design is in [docs/spec.md](docs/spec.md).

## Development

```bash
make install      # uv sync: the dependencies and the dev tools (pytest, Ruff, ty)
make format       # rewrite the layout and sort the imports
make check        # what CI runs: Ruff lint, format check, ty, offline tests
make              # list every target
```

[Ruff](https://docs.astral.sh/ruff/) lints and formats (line length 120,
security rules on); [ty](https://docs.astral.sh/ty/) checks the type hints of
`src/` and `scripts/`. Every rule turned off, file or line, says why next to
it, in `pyproject.toml` or in a `# noqa` comment.

## Tests

```bash
make test               # unit tests: no network, no key, about ten seconds
make test-integration   # needs Docker running, .env and the CUAD data; paid API calls
```

The unit tests use fake OpenAI and OpenArch clients. The integration tests
run the real pipeline on a few contracts, check that a rerun changes nothing,
and that a search filtered by one contract never returns another's chunks.
The ingestion ones cost a fraction of a cent, since embeddings come from the
cache; the extraction one makes 31 LLM calls (about US$ 0.075) and fails if
any fact of the Vitamin Shoppe ground truth is missing.

One unit test is a safety net for the extraction rules: it rebuilds the
ground truth from the facts a perfect LLM would return, on the real chunks,
and fails if any rule drops a true fact.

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
  embeddings.py    embedding vectors from the OpenAI API
  chat/            POST /ask: router, service, schemas
    agent/         the agent, its prompt, the source check
    tools/         the four agent tools, argument checks, chunk search
  conversations/   GET /conversations/{thread_id}: repository, service, router
  health/          GET /health: one check per service
  ui/              GET /: the web page (one HTML file) that asks through /ask
  graph_model/     graph schema, name normalization, quote check
  neo4j_db/        Neo4j client with a time limit on every query
  openarch/        OpenArch REST client and its VectorStore
  ingestion/       the load path, never imported by the API
    subset, parse, clean, chunking, parquet, ingest, pipeline
    extraction/    prompt, llm, facts, build, clause_check, compare, extract
    graph/         amendments, evidence, Neo4j load
  evaluation/      golden set, scoring, extraction evaluation
scripts/           chunk preview and viewer, evaluation, kind-up.sh
tests/             unit/ mirrors the source folders; integration/;
                   fixtures/ (the hand-written ground truth); shared fakes
infra/             docker-compose.yml, kind-config.yaml
k8s/               Kubernetes manifests: services, API, ingestion Job
Dockerfile         two images: the API (the default) and the ingestion Job
.github/           CI: tests and image build on every push
docs/              spec, plans, images
```

## Data and license

The contracts come from the Contract Understanding Atticus Dataset,
[CUAD v1](https://www.atticusprojectai.org/cuad), by The Atticus Project,
licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
CUAD itself is not redistributed here (download it as shown in "Running
it"); two pieces of it are: the 33 clause category definitions in
`src/contract_graphrag/ingestion/extraction/prompt.py` and the contract quotes in
`tests/fixtures/`. They stay under CC BY 4.0. The contracts are public SEC
filings.

The code is released under the [MIT License](LICENSE).
