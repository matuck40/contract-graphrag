# Phase 17: the project on Claude

The agent, the extraction and the clause check run on Claude Haiku 5.5. This page measures them against the CUAD answer key, on the 30 contracts and 40 questions of [phase 6](phase-6-results.md). It does not compare LLMs.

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

## The agent: plain RAG and GraphRAG

Three rounds of each system, with the tools, prompts and limits of phase 6; GraphRAG on the graph above. These questions are a dev set: earlier fixes were chosen on them.

| GraphRAG | Single-passage | Cross-document | All | Sources supported | Sources dropped | Errors | Cost | Median latency |
|---|---|---|---|---|---|---|---|---|
| Round 1 | 20 of 20 | 14 of 20 | 34 of 40 | 95% | 2 | 0 | US$ 0.03 | 4.7 s |
| Round 2 | 20 | 14 | 34 | 94% | 1 | 0 | US$ 0.03 | 4.1 s |
| Round 3 | 20 | 14 | 34 | 94% | 3 | 0 | US$ 0.03 | 4.5 s |

These scores are after one correction to the scoring; before it, every GraphRAG round had 32 (12 cross-document). See "Read with care".

| Plain RAG | Single-passage | Cross-document | All | Sources supported | Sources dropped | Errors | Cost | Median latency |
|---|---|---|---|---|---|---|---|---|
| Round 1 | 19 of 20 | 9 of 20 | 28 of 40 | 100% | 4 | 0 | US$ 0.07 | 5.8 s |
| Round 2 | 20 | 9 | 29 | 95% | 2 | 1 | US$ 0.08 | 5.9 s |
| Round 3 | 19 | 10 | 29 | 98% | 7 | 0 | US$ 0.07 | 5.1 s |

Experiments in LangSmith:

- Round 1: `graphrag-claude-haiku-5-5-2978d84-59fc3d09`, `rag-claude-haiku-5-5-3d8ec40-b85b8ad2`
- Round 2: `graphrag-claude-haiku-5-5-2978d84-6d027649`, `rag-claude-haiku-5-5-3d8ec40-c9f68509`
- Round 3: `graphrag-claude-haiku-5-5-2978d84-05f536a0`, `rag-claude-haiku-5-5-3d8ec40-34b5c99c`

### What this shows

- **GraphRAG answers 5 or 6 questions more than plain RAG,** nearly all of them cross-document, for less than half the cost.
- **The same six cross-document questions fail in every round, and all six come from the graph:**

  | Question about | Why it fails |
  |---|---|
  | Contracts under Pennsylvania law | the law of the VerticalNet and Converge contract was found, but the quote given for it does not speak of law, and the quote check dropped it |
  | Revenue/Profit Sharing (Excite) | one clause too many: Vitamin Shoppe |
  | Volume Restriction (Premier Nutrition) | one clause too many: BellRing Brands |
  | No-Solicit Of Customers | clauses too many: Vitamin Shoppe, Bravatek, CyberShop |
  | Competitive Restriction Exception | missing in N2K and e-centives, one too many in Vitamin Shoppe |
  | Warranty Duration | missing in two Cardlytics contracts |

### The graph before this one

The same agent first answered three rounds on the earlier graph: 32, 33 and 32 of 40, with two answers lost to dropped connections. When the new graph was kept, it scored 32, 32 and 32: level with the earlier one, not better. The plan said to keep the earlier graph if the new one was worse; that rule was replaced, before the new scores were seen, by a bar of 31. The lead of the new graph, 34 in each round, appeared only with the correction described below.

### Read with care

- **The scoring was corrected after the results were seen.** It only knew a company by CUAD's misspelling, "Vertical Enterprises", and marked wrong the name in the contract, "VerticalNet Enterprises LLC". Two questions turned right in each GraphRAG round (32 to 34). The same correction was applied to the saved runs of plain RAG, of phase 6 and of the earlier graph: none of their scores changed. The saved files and LangSmith keep the scores from before it.
- **The one error of plain RAG is a dropped connection,** before the agent tried those once more.
- **The judges are Claude, and so is the agent.** Python alone, with no judge, scored 23 of 29, 23 of 29 and 23 of 28 GraphRAG answers right.
- **No person has checked the judges yet.** Ten of the 11 answers of round 1 whose correctness the judges decided, drawn at random, were checked again by Claude against the text of the contracts: all ten verdicts hold. One right answer carries a wrong detail that the judge did not mention: it says Bank of America signed on both 11/4/10 and 11/8/10, and the second signature is Cardlytics'.
- **"Sources supported" is the softest number:** the judges worked in parallel and did not treat cut-off quotes the same way.
