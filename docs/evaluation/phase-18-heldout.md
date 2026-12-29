# Phase 18: contracts the system had never seen

The honest measure: 30 CUAD contracts drawn before any tuning, kept sealed until the extraction, the prompts and the tools were frozen, and measured once, on 2026-12-29. Everything runs on Claude Haiku 5.5 and is scored against the CUAD answer key.

**Result: plain RAG and GraphRAG tie, at about 29 of 39.** The lead GraphRAG had on the development questions (34 against 29 of 40) did not appear here. What stays is the price and speed of a question: half the cost, half the waiting time. The graph has a price of its own, paid once: US$ 0.42 for these 30 contracts, which the cheaper answers pay back after about 500 questions.

## The agents

39 questions, made from CUAD's table by fixed rules (`golden-set-heldout.jsonl`): 20 on one contract, 19 across contracts. Three rounds of each system.

| System | Round | Single-passage | Cross-document | All | Sources supported | Sources dropped | Errors | Cost | Median latency |
|---|---|---|---|---|---|---|---|---|---|
| Plain RAG | 1 | 18 of 20 | 10 of 19 | 28 of 39 | 91% | 8 | 1 | US$ 0.07 | 5.6 s |
| Plain RAG | 2 | 18 | 11 | 29 | 98% | 8 | 0 | US$ 0.06 | 5.5 s |
| Plain RAG | 3 | 18 | 11 | 29 | 94% | 7 | 0 | US$ 0.05 | 5.6 s |
| GraphRAG | 1 | 19 of 20 | 10 of 19 | 29 of 39 | 95% | 2 | 0 | US$ 0.03 | 3.0 s |
| GraphRAG | 2 | 19 | 10 | 29 | 94% | 1 | 0 | US$ 0.03 | 2.9 s |
| GraphRAG | 3 | 19 | 10 | 29 | 95% | 1 | 0 | US$ 0.02 | 2.8 s |

Experiments in LangSmith: `graphrag-claude-haiku-5-5-91300d0-` `02993c56`, `8fd6c9ea`, `8fa0e87b`; `rag-claude-haiku-5-5-91300d0-` `ce363ac3`, `cc958233`, `033c42c8`.

By kind of cross-document question, right in rounds 1, 2 and 3:

| Kind | Questions | Plain RAG | GraphRAG |
|---|---|---|---|
| How many contracts are governed by a law | 11 | 8, 9, 9 | 9, 9, 9 |
| Which parties are in a contract with a clause | 8 | 2, 2, 2 | 1, 1, 1 |

### Why the lead is gone

- **These cross-document questions are not the same mix.** In the first set the same companies sign several contracts, and questions such as "how many contracts bind Excite to..." need facts joined across them. No company signs two of these 30, so those questions do not exist here. Eight of the 11 laws govern a single contract, which a text search finds as well as a graph does.
- **A list is right only if it is complete.** One clause missing from the graph, or one too many, makes the whole answer wrong, and the graph holds 81% of CUAD's clauses. The agent used the graph as it is: every wrong list repeats what the graph holds.
- Which of the two weighs more cannot be told from this set.

### The wrong answers of GraphRAG

The same ten questions fail in every round.

| Question | Cause |
|---|---|
| New York law: 8, not 9 | the MetLife contract has two laws in its text; the extraction kept Delaware, which came first |
| Minnesota law: none, not 1 | the law was found, but the quote given for it does not speak of law, and the quote check dropped it |
| Joint IP Ownership | 2TheMart and i-Escrow never extracted; Telkom and SAP extracted, then rejected by the clause check, which saw a cut-off passage |
| Liquidated Damages | Dova and Valeant never extracted |
| Source Code Escrow | Garman and Sparkling extracted, then rejected by the clause check |
| Affiliate License-Licensor | Array and Ono, and Goosehead, never extracted |
| Most Favored Nation | Ashworth and Marathon never extracted; iVillage extracted, then rejected by the clause check |
| No-Solicit Of Customers | one clause too many: AT&T and Commnet |
| Non-Disparagement | never extracted. A doubtful key: CUAD marks a right to terminate over scandalous behavior |
| When 2TheMart and i-Escrow expires | the agent says one year from the launch date, as the contract does; CUAD counts the year from the agreement date |

Eight of the ten come from the graph; the last two are open to argument, and count as wrong all the same.

### The wrong answers of plain RAG

| Question | Rounds | Cause |
|---|---|---|
| New York (6 of 9), California (5 of 6) | all | the search returns the best passages, not every contract |
| Texas: 2, not 3 | 1 | took a state addendum of the Goosehead franchise for its governing law |
| No-Solicit Of Employees, Liquidated Damages, Joint IP Ownership | all | found some of the contracts, not all; in round 1 the Joint IP question ran out of steps |
| Affiliate License-Licensor, Most Favored Nation, Non-Disparagement | all | the passages were not found, or not recognized as the clause; of the licensors, one round found Honeywell and Garrett only |
| Post-Termination Services of Depomed and King | all | describes the payments after the end, but says there is no such clause |
| When 2TheMart and i-Escrow expires | all | as above |

## The extraction

30 contracts, 1,493 chunks, none failed: 1,894 calls, US$ 0.42. The development contracts are the 100 the extraction was tuned on.

| Field, precision / recall | Dev, first 30 | Dev, 70 more | **Held-out 30** |
|---|---|---|---|
| clauses | 77% / 82% | 77% / 85% | **81% / 81%** |
| parties | 95% / 95% | 90% / 83% | **86% / 69%** |
| governing law | 100% / 100% | 98% / 90% | **96% / 89%** |
| agreement date | 87% / 83% | 91% / 87% | **90% / 86%** |
| effective date | 96% / 100% | 92% / 73% | **92% / 69%** |
| expiration date | 62% / 42% | 86% / 44% | **80% / 31%** |

- **Clauses, laws and agreement dates hold** at the level of the 70 development contracts: no sign that they were fitted to them.
- **Parties fall,** mostly in two joint filing agreements, where 14 of the 24 missed names are.
- **Expiration dates stay weak:** 4 of 13.

## Read with care

- **The scoring was corrected after the answers were seen, in favor of plain RAG.** It did not know "Garman", "Sparkling" and "TELKOM", the names the contracts themselves use, and it counted a company named only to be excluded as part of the answer. Both are fixed for both systems, with tests: a list that has every company and others too now goes to the judges. On the saved development runs of phases 17 and 18 this changes no score: every extra company there is named as an answer.
- **The judges disagreed on like answers.** Two questions got different verdicts from different judges for answers that say the same. One new judge, who was not told which system wrote what, read all the answers to those two together, and to three more whose verdicts were mixed or missing; those verdicts count. The rule was set before the verdicts were seen. They turned three answers from wrong to right, all three of GraphRAG: Ashworth's agreement date in round 3 and Rubio's effective date in rounds 2 and 3. Plain RAG's answers to both were already right.
- **It is a tie at every step,** but the steady 29 of GraphRAG comes from the second judge:

  | | Plain RAG | GraphRAG |
  |---|---|---|
  | First scores | 27, 28, 28 | 29, 28, 27 |
  | After both changes | 28, 29, 29 | 29, 29, 29 |

- **Six right answers of each system are lenient.** On the agreement date of Ashworth and the effective date of Rubio's, the answers give the date in the key under another label. A strict reading takes two points from every round of both systems.
- **The judges are Claude, and so is the agent.** No person has checked these verdicts.
- **39 questions are few:** a difference of one or two says nothing. The rounds repeat the same questions, so they show the noise of the agent, not of the choice of questions.
- **The questions were drawn from CUAD's table by rule, not picked.** One law is redacted in its contract and gave no question. The user checked five answers against CUAD's passages; the doubtful Non-Disparagement one was kept.
- **The code measured is the one tagged `phase-18-frozen`.** A review of the code, after the measure, found two flaws in how dates are read (an end date computed from a mere limit, a day of the month taken for a year). They are fixed; on the saved data of the 130 contracts neither changes a date, so the scores stand.
- **These 30 contracts are used up.** If anything is changed because of this page, they become development data, and the next honest measure needs contracts from the `reserve` list, which has not been opened.

Cost of the whole measure: US$ 0.70 (extraction and check 0.42, plain RAG 0.18, GraphRAG 0.08, embeddings 0.01).
