# Phase 17: the project on Claude

The agent runs on Claude Haiku 5.5. In progress: the graph extracted with Haiku is measured below, but the agent has not answered on it yet.

This page measures the system against the CUAD answer key. It does not compare LLMs.

## The agent: plain RAG and GraphRAG

The 40 questions, tools, prompts and limits of [phase 6](phase-6-results.md), three rounds of each system. The graph is the one loaded until now, extracted in phase 3. These questions are a dev set: earlier fixes were chosen on them.

| GraphRAG | Single-passage | Cross-document | All | Sources supported | Sources dropped | Errors | Cost | Median latency |
|---|---|---|---|---|---|---|---|---|
| Round 1 | 19 of 20 | 13 of 20 | 32 of 40 | 91% | 2 | 1 | US$ 0.03 | 4.2 s |
| Round 2 | 20 | 13 | 33 | 93% | 3 | 0 | US$ 0.03 | 4.5 s |
| Round 3 | 19 | 13 | 32 | 96% | 5 | 1 | US$ 0.03 | 4.3 s |

| Plain RAG | Single-passage | Cross-document | All | Sources supported | Sources dropped | Errors | Cost | Median latency |
|---|---|---|---|---|---|---|---|---|
| Round 1 | 19 of 20 | 9 of 20 | 28 of 40 | 100% | 4 | 0 | US$ 0.07 | 5.8 s |
| Round 2 | 20 | 9 | 29 | 95% | 2 | 1 | US$ 0.08 | 5.9 s |
| Round 3 | 19 | 10 | 29 | 98% | 7 | 0 | US$ 0.07 | 5.1 s |

Experiments in LangSmith:

- Round 1: `graphrag-claude-haiku-5-5-3d8ec40-4dae18b5`, `rag-claude-haiku-5-5-3d8ec40-b85b8ad2`
- Round 2: `graphrag-claude-haiku-5-5-3d8ec40-5be59ed9`, `rag-claude-haiku-5-5-3d8ec40-c9f68509`
- Round 3: `graphrag-claude-haiku-5-5-3d8ec40-46b49221`, `rag-claude-haiku-5-5-3d8ec40-34b5c99c`

### What this shows

- **GraphRAG answers about 4 questions more than plain RAG,** all of them cross-document, for less than half the cost.
- **The same seven cross-document questions fail in every round, and all seven come from the graph.** Compared with CUAD, it has a clause too many or too few in each:

  | Clause asked about | In the graph |
  |---|---|
  | Revenue/Profit Sharing (Excite) | one too many: Vitamin Shoppe |
  | Volume Restriction (Premier Nutrition) | one too many: BellRing Brands |
  | No-Solicit Of Customers | one too many: CyberShop |
  | Competitive Restriction Exception | missing: NetGrocer, e-centives |
  | Irrevocable Or Perpetual License | missing: Cardlytics |
  | Unlimited/All-You-Can-Eat License | missing: VerticalNet and Converge |
  | Warranty Duration | missing: Cardlytics, VerticalNet and Converge |

  Every other cross-document question is answered. What is left to improve is the extraction, not the agent.

## The extraction

The 30 contracts, extracted and checked with Haiku 5.5 on 2026-12-29, field by field against CUAD (`extraction_eval`). Vitamin Shoppe's facts are those of phase 16. The other 29 and all checks: 837 calls, US$ 0.21, no contract failed.

| Field | Precision | Recall | Matched | Extra | Missed |
|---|---|---|---|---|---|
| parties | 95% | 94% | 59 | 3 | 4 |
| agreement_date | 84% | 67% | 16 | 3 | 8 |
| effective_date | 100% | 87% | 20 | 0 | 3 |
| expiration_date | 100% | 25% | 3 | 0 | 9 |
| governing_law | 100% | 92% | 22 | 0 | 2 |
| clauses | 76% | 74% | 134 | 42 | 48 |

- **What it extracts is mostly right; what it misses is the weak side,** above all expiration dates (3 of 12), agreement dates and clauses.
- **The two missed laws** are the People's Republic of China (a Leju contract) and Pennsylvania (VerticalNet and Converge).

## Read with care

- **The three errors are dropped connections, not answers.** Each failed in 0.04 s or less, on a call to Anthropic, with "server disconnected". They count as wrong, as in phase 6. Two of them are the only single-passage questions GraphRAG missed. A dropped connection is now tried once more.
- **The judges are Claude, and so is the agent.** Python alone, with no judge, scored 22, 23 and 22 of 30 GraphRAG answers right.
- **"Sources supported" is the softest number.** Six judges worked in parallel and did not treat cut-off quotes the same way: one supported every source it read.
- **One lenient call:** for the Bank of America and Cardlytics agreement date, some answers give the right date and add that an addendum says another. The judges took them as correct.
