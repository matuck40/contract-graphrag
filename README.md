# contract-graphrag

GraphRAG over commercial contracts: a knowledge graph built from the contracts
answers questions that cross several contracts better than plain RAG.
See [docs/spec.md](docs/spec.md) for the full specification.

## Reviewing the chunks

Each contract is parsed, cleaned and cut into chunks (one per section, at most
3,000 characters, 300 characters of overlap). To look at the chunks of the 30
contracts in a browser:

```bash
uv run python scripts/preview_chunks.py --all --save   # writes data/interim/chunks/*.json
uv run python scripts/view_chunks.py                   # writes data/interim/chunks.html
open data/interim/chunks.html
```

The page lists the contracts and shows each chunk with its section title, size
and full text:

![Chunk viewer: list of contracts](docs/images/chunk-viewer-contracts.png)

The part of a chunk that repeats the end of the previous one (the overlap) is
highlighted:

![Chunk viewer: overlap between two chunks](docs/images/chunk-viewer-overlap.png)

## Ingesting the contracts

With Docker Compose running (`infra/`) and the keys in `.env` (see
`.env.example`), one command sends the 30 contracts to OpenArch: each PDF,
its chunks and their OpenAI embeddings, ready for vector search.

```bash
uv run python -m contract_graphrag.ingestion.ingest              # all 30
uv run python -m contract_graphrag.ingestion.ingest --only VITAMIN
```

Running it again is safe: documents are updated in place, and chunk texts
already embedded are not sent to OpenAI again. After a run, OpenSearch
Dashboards (http://localhost:5601) shows the 621 chunks in the index:

![OpenSearch Dashboards: the 621 chunks of the 30 contracts](docs/images/opensearch-all-chunks.png)

Contract text from [CUAD v1](https://www.atticusprojectai.org/cuad) (The Atticus
Project), licensed under CC BY 4.0.
