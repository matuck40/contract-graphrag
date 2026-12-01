# contract-graphrag: spec (draft)

## 1. Problem

Legal analysts answer questions over hundreds of contracts: who signed what,
which agreements expire when, which clauses repeat across counterparties.
Many of these questions depend on facts spread across many documents and
many entities.

Plain RAG retrieves the top-k chunks most similar to the question. That works
when the answer lives in one passage, but fails on questions that aggregate,
count or connect facts across documents, because no single chunk holds the
answer. Putting every document in the prompt would work, but it is expensive
and does not scale.

GraphRAG adds a knowledge graph built once at ingestion: entities and
relations extracted from every chunk, each linked to its source chunk.
At question time the agent combines retrieved chunks with graph facts,
which cost no LLM tokens to traverse.

Success criterion: on the CUAD golden set, split into single-passage and
cross-document questions, GraphRAG matches plain RAG on the first group
and beats it on the second, with every answer citing its source chunks.

## 2. Scope (v1)

v1 must prove one claim end to end: on cross-document questions, GraphRAG
answers better than plain RAG, and every answer cites its sources.

### In
- Data: 20 to 30 contracts from CUAD v1 (PDF), with the CUAD annotations as ground truth.
- Ingestion as a script: LiteParse (PDF to Markdown), OpenArch (chunks and
  embeddings), LLM extraction with a fixed schema, normalization, upsert to Neo4j.
- Provenance: every relation stores the ID of its source chunk; extracted facts
  whose quote does not appear verbatim in the chunk are discarded.
- Agent (Deep Agents) with three tools: vector search on OpenArch, prebuilt
  Cypher queries on Neo4j, conversation memory on Postgres.
- REST API: POST /ask returns an answer and its sources.
- Evaluation: CUAD golden set split into single-passage and cross-document
  questions, plain RAG vs GraphRAG, results and traces in LangSmith.
- Delivery: Docker images on local Kubernetes, GitHub Actions running pytest
  and building the image.

### Out (and why)
- SharePoint connector: files are read from a local folder; the result is the same.
- User interface: the API is tested through Swagger and curl.
- Text-to-Cypher: the agent only calls prebuilt queries, which are predictable.
- Vector search on graph nodes: v1 enters the graph by entity name; node
  embeddings are v2.
- Keyword search (BM25) and hybrid ranking: tuning for after the first
  measurement, unless OpenArch already provides it.
- Per-user permissions: every user sees every document.
- Async ingestion (Redis, queues): ingestion runs as a one-off script.
- Conflict rules across documents: the agent shows both versions with their
  sources; "latest document wins" is v2.

## 3. Architecture

See `architecture.drawio` (C4 level 2).

## 4. Graph schema

The knowledge graph is a property graph in Neo4j: nodes and relationships, both
carrying properties. The schema is fixed. The extraction LLM may only create the
node labels, relationship types and properties below, and the Python validation
layer (Pydantic) rejects anything else before it reaches Neo4j.

### 4.1 Diagram

![Graph data model](graph-model.svg)

### 4.2 Nodes

| Node | Represents | Properties | CUAD source | Unique key |
|---|---|---|---|---|
| `Contract` | One contract document (one PDF) | `doc_id` (OpenArch document ID), `title`, `contract_type`, `agreement_date`, `effective_date`, `expiration_date` (null when the term is not a calendar date), `term_text`, `auto_renew`, `notice_period_days` | Document Name, Agreement Date, Effective Date, Expiration Date, Renewal Term, Notice Period to Terminate Renewal | `doc_id` |
| `Party` | A company or person that signs a contract | `name` (normalized), `aliases` | Parties | `name` |
| `Clause` | One rule inside a contract | `clause_id`, `category` (one of the 33 CUAD clause categories), `text` (verbatim quote), `chunk_id` | The 33 clause categories (Non-Compete, Exclusivity, License Grant, Cap on Liability, ...) | `clause_id` |
| `Jurisdiction` | The law that governs the contract | `name` (normalized, e.g. "New York") | Governing Law | `name` |

### 4.3 Relationships

Every relationship stores `chunk_id`, the chunk it was extracted from.

| Relationship | From → To | Extra properties | Meaning | Example (Excite / Vitamin Shoppe sponsorship) |
|---|---|---|---|---|
| `PARTY_TO` | Party → Contract | `role` | The party signed the contract under this role | Vitamin Shoppe is `PARTY_TO {role: "Client"}` |
| `HAS_CLAUSE` | Contract → Clause | | The contract contains this clause | The contract has a Cap on Liability clause |
| `BINDS` | Clause → Party | | The clause imposes an obligation or restriction on the party | Anti-Assignment binds both parties |
| `BENEFITS` | Clause → Party | | The clause grants a right or protection to the party | The User Data license benefits Excite |
| `GOVERNED_BY` | Contract → Jurisdiction | | The contract is interpreted under this law | Governed by California law |
| `AMENDS` | Contract → Contract | | The newer document changes the older one | Federated Second Amendment amends the Services Agreement |

Mutual clauses (both parties bound and both protected) get one `BINDS` and one
`BENEFITS` edge per party. A party the clause does not mention gets no edge.

### 4.4 Allowed triples

`(Party)-[:PARTY_TO]->(Contract)`, `(Contract)-[:HAS_CLAUSE]->(Clause)`,
`(Clause)-[:BINDS]->(Party)`, `(Clause)-[:BENEFITS]->(Party)`,
`(Contract)-[:GOVERNED_BY]->(Jurisdiction)`, `(Contract)-[:AMENDS]->(Contract)`.
Neo4j does not enforce triples; the Python layer does. Neo4j enforces only the
uniqueness constraints in 4.2.

### 4.5 Design decisions

| # | Decision | Choice | Why | Alternative rejected |
|---|---|---|---|---|
| 1 | What becomes a node | Things shared across contracts that someone will want to cross (parties, laws, clauses) | Cross-document questions become graph traversals | Everything as contract properties: no traversal, the graph adds nothing over RAG |
| 2 | Dates and terms | Properties of `Contract` | A date describes one contract and connects to nothing; filtering a property is direct | `Date` nodes |
| 3 | Clauses | `Clause` node with the verbatim quote | Keeps the proof for citation and lets the clause point to the parties it binds or benefits | 33 booleans on `Contract` (`has_non_compete`): loses the quote and the direction |
| 4 | Clause category | Property of `Clause` | Filtering by category answers "which contracts have X" | Shared `ClauseType` nodes: one more hop with no gain |
| 5 | Governing law | `Jurisdiction` node | Normalization in one place ("NY", "State of New York" → one node); 81 of 510 contracts share New York | Property of `Contract`: equally valid, the weakest choice in the model |
| 6 | Clause direction | `BINDS` and `BENEFITS`, both for mutual clauses | Answers "in which contracts did company X accept a non-compete" | Clause without direction; `RESTRICTS` (misleading for licenses) |
| 7 | Party role | Property of `PARTY_TO` | The same company is Licensor in one contract and Licensee in another | Role on `Party` |
| 8 | Aliases | Resolved inside each contract | "Client" or "the Company" means a different party in each contract | Global alias table |
| 9 | Provenance | `chunk_id` on every relationship and clause | Citations in answers, verbatim-quote check at ingestion, link between RAG chunks and graph facts | None |
| 10 | Versions | `AMENDS` between contracts | Real case in CUAD (Federated: agreement, amendment, second amendment) | Treat amendments as unrelated contracts |
| 11 | Expiration | `term_text` always, `expiration_date` only when computable | Most CUAD expirations are relative ("ten years from the Effective Date") or event-based | Force a date |
| 12 | Coverage | Only what CUAD annotates | Every extracted fact can be scored against ground truth | Products, territories, amounts: no ground truth in v1 |

### 4.6 Worked example

The Excite / Vitamin Shoppe sponsorship agreement (CUAD) produces 1 `Contract`,
2 `Party`, 1 `Jurisdiction` and 4 `Clause` nodes, connected by 21 relationships:
2 `PARTY_TO`, 1 `GOVERNED_BY`, 4 `HAS_CLAUSE` and 14 `BINDS`/`BENEFITS`.
Its term ends after a redacted number of ad impressions, so `expiration_date`
is null and `term_text` holds the clause.

## 5. Agent tools

(to do)

## 6. API

(to do)

## 7. Evaluation

(to do)

## 8. Plan by day

(to do)
