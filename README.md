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

The full design is in [docs/spec.md](docs/spec.md).

## Status

| Phase | What it builds | Status |
|---|---|---|
| 1. Documents to chunks | PDF → chunks → embeddings → OpenArch, vector search | **Done** |
| 2. Chunks to facts | LLM extraction into a fixed schema, verbatim-quote check | Planned |
| 3. Facts to graph | Normalization, Neo4j load, extraction evaluation | Planned |
| 4. Graph to tools | Prebuilt Cypher queries as agent tools | Planned |
| 5. Tools to answers | Agent, conversation memory, `POST /ask` | Planned |
| 6. Answers to evidence | Golden set, plain RAG baseline, evaluation | Planned |
| 7. Delivery | Docker image, CI, local Kubernetes | Planned |
| 8. Presentation | Results table, final README | Planned |

![Development phases](docs/phases.svg)

## How phase 1 works

Our code does the parsing, chunking and embedding; OpenArch stores the
results and runs the vector search.

```
 30 CUAD contracts (PDF)
        │
        ▼
 parse      LiteParse: PDF → Markdown (no OCR; the PDFs have a text layer)
 clean      remove page numbers, repeated headers and similar layout noise
 chunk      one chunk per contract section; long sections cut at 3,000
            characters, with 300 characters of overlap
 embed      OpenAI text-embedding-3-small, 1,024 numbers per chunk;
            a local cache keyed by the chunk text avoids paying twice
 Parquet    one file per contract: chunk id, text, vector
        │
        ▼
 OpenArch   the PDF as a document, the Parquet attached to it
   ├─ MongoDB      document records (folder, contract, embeddings)
   └─ OpenSearch   the chunks and vectors, searched by similarity
        │
        ▼
 search_chunks("How can the agreement be terminated?", doc_id=...)
```

Ingesting the 30 contracts gives **618 chunks** in about 1 minute (about
2 seconds per contract). A full run costs under US$ 0.01 in OpenAI calls; a
second run makes no OpenAI call at all, because every chunk text is already
in the cache.

## Running it

Requirements: [uv](https://docs.astral.sh/uv/), Docker, and an OpenAI API key.

**1. Settings.** Copy the template and fill in the empty values (the OpenAI
key and the passwords you choose). `.env` is ignored by Git.

```bash
cp .env.example .env
```

**2. Services.** OpenArch (with MongoDB and OpenSearch), OpenSearch
Dashboards, Neo4j and Postgres:

```bash
docker compose -f infra/docker-compose.yml --env-file .env up -d
```

**3. Data.** Download `CUAD_v1.zip` from the
[CUAD page](https://www.atticusprojectai.org/cuad) and unzip it into
`data/raw/`, so that `data/raw/CUAD_v1/` exists. The 30 contracts used are
chosen by `src/contract_graphrag/ingestion/subset.py`.

**4. Ingest.**

```bash
uv sync
uv run python -m contract_graphrag.ingestion.ingest              # all 30
uv run python -m contract_graphrag.ingestion.ingest --only VITAMIN
```

It prints one line per contract (chunks, seconds) and the totals. Running it
again is safe: each contract is updated in place, never duplicated. After
sending a contract, the script checks that OpenArch's index holds exactly the
chunks sent, text by text, and reports the contract as failed if not.

**5. Search.**

```python
from openai import OpenAI
from contract_graphrag.config import get_settings
from contract_graphrag.openarch import OpenArchClient
from contract_graphrag.retrieval.search import search_chunks

settings = get_settings()
hits = search_chunks(
    "How can the agreement be terminated?",
    k=5,
    oa=OpenArchClient.from_settings(settings),
    openai_client=OpenAI(api_key=settings.openai_api_key.get_secret_value()),
    settings=settings,
)
for hit in hits:
    print(f"{hit.score:.3f}  {hit.text[:80]}")
```

Pass `doc_id=` to search a single contract.

## Looking at the results

**The chunks, before they are sent.** A local page shows every chunk of the
30 contracts with its section title and size:

```bash
uv run python scripts/preview_chunks.py --all --save   # writes data/interim/chunks/*.json
uv run python scripts/view_chunks.py                   # writes data/interim/chunks.html
open data/interim/chunks.html
```

![Chunk viewer: list of contracts](docs/images/chunk-viewer-contracts.png)

The part of a chunk that repeats the end of the previous one (the overlap)
is highlighted:

![Chunk viewer: overlap between two chunks](docs/images/chunk-viewer-overlap.png)

**The chunks, once indexed.** OpenSearch Dashboards
(http://localhost:5601, index `nuxeo_embeddings`) shows the chunks with
their contract and text (the screenshot is from phase 1, with 621 chunks; the
semicolon fix of phase 2 brought the count to 618):

![OpenSearch Dashboards: the chunks of the 30 contracts (phase 1)](docs/images/opensearch-all-chunks.png)

## Tests

```bash
uv run pytest                  # unit tests: no network, no key, under a second
uv run pytest -m integration   # needs Docker running, .env and the CUAD data
```

The unit tests use fake OpenAI and OpenArch clients. The integration tests
run the real pipeline on a few contracts, check that a rerun changes nothing,
and that a search filtered by one contract never returns another's chunks.
They cost a fraction of a cent, since embeddings come from the cache.

## Design notes

- **Chunk ids are stable UUIDs** (from the contract file name and the
  chunk's position), so phase 2 can link every extracted fact to its chunk.
- **OpenArch rules found along the way**, all recorded in the
  [phase 1 plan](docs/plans/2026-12-02-phase-1-documents-to-chunks.md):
  chunk ids are global across documents; an unreadable Parquet is indexed as
  zero rows with no error (hence the check after each contract); document
  names are cut at 100 characters.
- **Known limitations**: some layout noise remains in the text
  ("Confidential Treatment" banners, paragraphs split by page breaks), and an
  overlap can start in the middle of a word.

## Repository layout

```
src/contract_graphrag/
  ingestion/     subset, parse, clean, chunking, embeddings, parquet, ingest
  openarch.py    OpenArch REST client
  retrieval/     search_chunks
  config.py      settings read from .env
scripts/         chunk preview and viewer
tests/           unit/ and integration/
infra/           docker-compose.yml
docs/            spec, plans, images
```

## Data

Contract text from [CUAD v1](https://www.atticusprojectai.org/cuad) (The
Atticus Project), licensed under CC BY 4.0.
