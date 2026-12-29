# Phases 16 to 18: Claude as the LLM, then more contracts

> For Claude Code. Read this file and the code it names before proposing anything. Work one task at a time; each ends with a **Review** where the user approves before the next one starts. Explain each concept as it comes up: the user wants to be able to defend every choice.

**Goal:** replace OpenAI with Claude wherever the project calls an LLM, without losing the current results, and then measure the system on contracts it has never seen.

**Why:**

- One LLM vendor for the extraction and the agent, with the cost of each measured before it becomes the default.
- The README names the main weakness itself: the scores come from a dev set. Thirty unseen contracts give an honest number, which is worth more than a larger demo.

| Phase | Build | Done when |
|---|---|---|
| 16. Claude provider | Models chosen by configuration, the provider read from the model name; Claude calls in ingestion and agent | All offline tests pass with both providers; one contract and one question work on Claude |
| 17. The project on Claude | The agent and the extraction run on Haiku 5.5, on the same 30 contracts and 40 questions | Both are measured against CUAD, and Haiku is the default |
| 18. Unseen contracts | A sealed test set of 30 new CUAD contracts; the dev set grown from 30 to 100; then one evaluation of the test set with nothing tuned on it | The held-out scores are published in the README, whatever they are |

## Out of scope

- Embeddings. They stay on OpenAI `text-embedding-3-small`: Anthropic has no embedding model, and changing them means re-embedding everything. `OPENAI_API_KEY` is still required, for a few cents.
- Batch API. It halves the price, but it changes the flow of the extraction. Reconsider above 100 contracts.
- Prompt rewriting. The prompts change only if a measurement shows a reason, and never after seeing held-out results.
- An upload screen or endpoint.

## Global constraints

- **No paid call without a yes.** Before each one, state the estimated cost; after it, report the measured cost. **Stop and ask if the total of the three phases reaches US$ 40.**
- **Never overwrite the current results.** `data/interim/` is not in Git, and today `extract` writes over the graph of a contract, or deletes it when the LLM fails. Task 1 comes first for this reason.
- Keys live only in the project's `.env`, never in code, in chat, in `.zshrc` or in a commit.
- One branch per phase, from `main`. No push or merge without a yes.
- `make check` passes at the end of every task. Unit tests stay offline and free.
- Numbers in the README change only after phase 17 or 18 measures them.

## What the code does today

LLM calls, all with `LLM_MODEL=gpt-5.4-mini` and `temperature=0`:

| Where | Call | Volume |
|---|---|---|
| `ingestion/extraction/llm.py`, `extract_header` and `extract_chunk` | `client.responses.parse` | about 650 calls for 30 contracts, US$ 2.25 |
| `ingestion/extraction/llm.py`, `check_clause` | `client.responses.parse` | about 250 calls, 290k input and 13k output tokens |
| `chat/agent/agent.py`, `chat_model` | `ChatOpenAI` | 40 questions: 211k tokens (GraphRAG), 475k (plain RAG) |

The evaluation reuses `chat_model`. Its judges are Claude subagents in Claude Code, not API calls.

## What breaks if only the model name changes

Checked on 2026-12-28 on `main` at `544f2a8`, with `anthropic` 2.18.0 and `langchain-anthropic` 1.9.0, using a fake HTTP transport (no paid call), and in the Anthropic documentation. Confirm each one again before relying on it.

1. **`temperature=0` returns a 400 error** on Haiku 5.5 and Sonnet 5.6. Remove it for Claude. Runs are then less repeatable, so the evaluation needs repeated runs (D5).
2. **The agent silently gets eight extra tools.** `build_agent` registers the profile that hides Deep Agents' own tools under `openai:<model>`. With a Claude model it must be `anthropic:<model>`; otherwise nothing fails, but every step pays for about 2,600 extra tokens and the LLM sees file tools it should not use.
3. **Token counts come out too low, in the ingestion.** With prompt caching, Claude's `input_tokens` leaves out cached tokens. `MeteredClient` first has to accept the Anthropic client at all (it reads `client.responses`, which that client does not have), then add `cache_creation_input_tokens` and `cache_read_input_tokens`, and keep the three apart, because their prices differ. The agent is not affected: `ChatAnthropic` already adds the cached tokens to its `input_tokens`.
4. **Error mapping is OpenAI only.** `exceptions.py`, `chat/service.py`, `evaluation/experiment.py` and `llm.py` catch `openai.*`. Without the Anthropic equivalents, a timeout becomes a 500 instead of a 504, and a lost connection a 500 instead of a 503. An evaluation does not stop (LangSmith catches the error), but the failed question loses its reason: it is saved as "no outputs". `ChatAnthropic` raises its own classes, which inherit from the `anthropic` ones, so catching those is enough.
5. **`max_tokens` is required, and thinking counts towards it.** A cut-off answer must fail with a clear error, never be saved as a graph. `messages.parse` does not check this: an answer that stops at `max_tokens` but is valid JSON comes back as a normal result, so `stop_reason` is read first. Two more stops need the same care: `refusal` and, on Sonnet 5.6, `schema_enforcement_failed`.
6. **Growing the corpus invalidates the golden set.** "How many contracts are governed by New York law?" has another answer with 60 contracts. A golden set belongs to one fixed list of contracts.

What already works: `anthropic` uses the same `httpx2` client, so the shared HTTP client stays. The Pydantic models in `facts.py` and `ProviderStrategy(FinalAnswer)` turn into a request without changes. Saved clause verdicts are already keyed by model and prompt.

## Decisions

- **D1. The provider follows from the model name.** A `claude-*` model goes to Anthropic, any other to OpenAI, decided in one function. The agent and the extraction can then use different providers and a provider and model that do not match cannot be written. OpenAI stays as a working option, for going back. *Rejected:* one `LLM_PROVIDER` setting, which forces both onto one provider; removing OpenAI, which leaves no way back; an LLM gateway library, one more dependency for two providers.
- **D2. Ingestion uses the `anthropic` SDK; the agent uses `ChatAnthropic`.** This mirrors today's design: a direct SDK for simple calls, LangChain only where Deep Agents needs it. `llm.py` keeps its public functions, and the provider difference stays behind one small interface. *Rejected:* LangChain everywhere, which hides usage and errors in the ingestion for no gain.
- **D3. Two models can be set.** `LLM_MODEL` runs the agent; `EXTRACTION_MODEL` runs the extraction and the clause check, and has its own default. It does not fall back to `LLM_MODEL`: it also names the folder of the graphs, so changing the agent's model would silently change which graphs are read. The extraction is the main source of error and runs once; the agent runs on every question.
- **D4. Key or login, same code.** `ANTHROPIC_API_KEY` is optional. If it is set in `.env`, pass it explicitly (pydantic-settings reads `.env`, the SDK alone does not). If it is missing or empty, pass nothing, and the SDK finds the `ant auth login` credentials by itself. Containers and Kubernetes use the key.
- **D5. Three runs per system.** With no temperature control, report the three scores and their mean, never the best one.
- **D6. One model, measured against the answer key.** The project uses Haiku 5.5 for the agent and the extraction, because of its price. It is measured against CUAD: precision and recall per field for the extraction, correct answers for the agent. The project does not compare LLMs (the user's decision, 2026-12-29).
- **D7. Cache the instructions.** The extraction instructions are about 2,200 tokens (8,943 characters) sent on every chunk, roughly 80% of the input. Put `cache_control` on the system prompt; the minimum for these models is 512 tokens. Confirm with `cache_read_input_tokens > 0`.

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `LLM_MODEL` | `claude-haiku-5-5` from phase 17 | The provider follows from the name |
| `EXTRACTION_MODEL` | `claude-haiku-5-5` from phase 17 | Also names the output folder of the graphs |
| `LLM_EFFORT` | `low` | Claude only |
| `LLM_MAX_TOKENS` | `16000` | Claude only |
| `ANTHROPIC_API_KEY` | not set | Commented out in `.env.example`, with both ways to sign in explained |
| `OPENAI_API_KEY` | required | Embeddings, and the LLM when the model is an OpenAI one |

Update `.env.example`, `k8s/config.yaml`, `docs/running.md` and section 6.6 of `docs/spec.md`.

## Cost estimate

Haiku 5.5, per million tokens on 2026-12-28: US$ 0.10 input, US$ 0.50 output.

| Work | Cost |
|---|---|
| Extract 30 contracts | US$ 0.20 |
| Check their clauses | US$ 0.04 |
| One evaluation run, 40 questions, both systems | US$ 0.10 (measured in Task 6) |

The extraction row is the measured cost of one contract (31 calls) scaled to the 648 calls of 30, caching included. The check is still the first estimate. Phase 18 comes to about US$ 2 to 3.

---

## Phase 16: Claude provider

### Task 1: Protect the current results

- [x] Copy `data/interim/` to a dated backup outside the output folders and check that the file counts match.
- [x] Make the output folders depend on the extraction model (`data/interim/extractions/<model>/`), so two models never share `facts/`, `facts_checked/`, `clause_checks/` or `reports/`. Update every reader: load, clause check, evaluation and clause audit.
- [x] Write the evaluation's numbers and report into the model's folder too: today `extraction_eval` writes over `data/interim/evaluation.json` and the committed `docs/evaluation/phase-3-extraction.md`.
- [x] Move the current graphs to the `gpt-5.4-mini` folder, dates kept (`stale_checks` compares them), and check that the evaluation gives the same scores as before.
- [x] **Review:** a test shows that a failed extraction with one model leaves the other model's graph untouched.

### Task 2: Settings

- [x] Add the variables above, with validation. Treat an empty key as not set.
- [x] Tests: key set; key missing; key empty; the provider read from each model name.
- [ ] **Review:** the user explains where the credential comes from in each case.

### Task 3: Ingestion on Claude

- [x] Put the structured call behind one interface with two implementations: the current OpenAI one and `messages.create` with the schema in `output_config`.
- [x] Claude: no `temperature`, effort from settings, cached instructions, explicit `max_tokens`.
- [x] A refusal, a cut-off answer, `schema_enforcement_failed`, an invalid shape and an API error all become `ExtractionError`, naming the chunk.
- [x] Count uncached input, cache writes, cache reads and output separately.
- [x] **Review:** the same tests run against fakes of both providers.

### Task 4: Agent on Claude

- [x] `chat_model` returns `ChatOpenAI` or `ChatAnthropic`, both on the shared HTTP client, with the same time limit and no retries.
- [x] Register the harness profile for the provider in use. Test that the request holds exactly our four tools, by reading the request body.
- [x] Map Anthropic timeouts to 504 and connection errors to 503, and handle its error statuses in `run_question`, together with LangChain's `ModelRefusalError` and `StructuredOutputValidationError` (a refusal, an answer that does not fit). Test through `ChatAnthropic`, which wraps the errors.
- [x] Update `scripts/show_agent_tools.py` and the fixed cost text of `scripts/evaluate.py`.
- [x] **Review:** `make check` passes with both providers.

### Task 5: First real calls (paid, ask first)

- [x] Extract the Vitamin Shoppe contract on Claude and compare it with the ground truth of the integration test.
- [x] Ask one question of section 5.2 of the spec on Claude.
- [x] Report calls, the four token counts, cost, time, and whether the cache was read.
- [ ] **Review:** correct the cost table with these numbers before going on.

## Phase 17: The project on Claude

### Task 6: The agent, on the graph loaded until now

- [x] Run plain RAG and GraphRAG three times each with Haiku 5.5.
- [x] Report correct answers per group, supported sources, dropped sources, errors, cost, median time.
- [x] Make Haiku the default of `LLM_MODEL`.

### Task 7: The extraction

- [x] Extract and check the 30 contracts with Haiku 5.5; report precision and recall against CUAD per field.
- [x] If they are good enough, load the graph and repeat the evaluation three times. If not, fix what the errors show first.
- [x] **Review:** finish `docs/evaluation/phase-17-claude.md`. Then make Haiku the default of `EXTRACTION_MODEL`.

The judges are Claude, and now the agent is too. Report the answers scored by Python separately from those scored by the judges, and have the user read ten judged answers by hand.

## Phase 18: Unseen contracts

Resumed on 2026-12-29, after phase 17, with the user's yes.

The 510 CUAD contracts are split once, before any new one is read:

| List | Contracts | Use |
|---|---|---|
| `heldout` | 30 new ones | The test set: measured once, never tuned on |
| `dev` | the current 30 and 70 new ones | Read, measured and tuned on as often as needed |
| `reserve` | the other 380 | Not touched: a second test set when this one is spent |

*Rejected:* all 480 in the dev set. Past about 100 contracts the same errors come back, and a contract tuned on can never again give an honest number.

### Task 8: Draw the lists

- [x] Draw `heldout` first, then the 70 for `dev`, at random with a fixed seed, before reading any of them. Save the lists in the repository.
- [x] Replace the single hard-coded subset with these named lists.
- [ ] **Review:** the user approves the lists.

### Task 9: Grow the dev set, then freeze the system (paid, ask first)

- [x] Extract and check the 70 new dev contracts. Score the extraction against CUAD: this needs no golden set. (Not loaded into Neo4j: see the notes.)
- [ ] **Not done** (see the notes): generate a new golden set for the 100 contracts (the old one is only right for its 30), and measure whether answers, time and cost hold as the corpus grows.
- [x] Fix what the errors show, measuring before and after each change.
- [x] Tag the commit (`phase-18-frozen`). From here to the end of Task 11, no change to prompts, tools, rules or models.
- [x] **Review:** the user approves the frozen commit.

### Task 10: Golden set and separate data for the test set

- [x] Generate 20 single-passage and 20 cross-document questions from the CUAD annotations, only about the held-out contracts. The names in `CONTRACT_NAMES` are written by hand: draft them from the contracts and let the user check them.
- [x] If the 30 contracts cannot give 20 cross-document questions, report the number they give; do not swap contracts.
- [x] Ingest them into a separate Compose project with its own volumes, so the counts cover only these 30 contracts and the current data stays intact.
- [x] **Review:** the user checks five answers against the CUAD file.

### Task 11: The honest measure (paid, ask first)

- [x] Extraction, clause check, load, then three runs of each system.
- [x] Write `docs/evaluation/phase-18-heldout.md` with all scores and the cause of each wrong answer.
- [x] Update the README: held-out scores first, dev scores labelled as dev.
- [x] **Review:** publish the result even if it is lower than the dev score. If something is fixed afterwards, these 30 contracts become dev data too, and the next test set comes from `reserve`.

## References

- Haiku 5.5 migration: https://platform.claude.com/docs/en/models/haiku-5-5/migration-guide
- Structured outputs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs
- Prompt caching: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- Effort: https://platform.claude.com/docs/en/build-with-claude/effort
- Pricing: https://platform.claude.com/docs/en/about-claude/pricing

## Deviations and review notes

- 2026-12-28, before Task 1: the six points of "What breaks" were checked again on `main` at `544f2a8` with a fake HTTP transport. All hold; points 3 and 4 were reworded where the code behaves differently. D1 and D3 changed (no `LLM_PROVIDER`, no fallback), and Task 1 also covers the evaluation's own output.
- 2026-12-28: tasks 1 to 4 run without stopping at each Review, at the user's request. Paid calls, push and PR still wait for a yes.
- Task 1: the evaluation of the moved graphs gives the same scores as the backup, field by field; `evaluation.md` differs from the phase 3 report only in its date. The blind audit's files moved to the model's folder as well.
- Task 3: `messages.create`, not `messages.parse`: `parse` reads the JSON before `stop_reason` can be checked, and loses the token count when it fails. With no credentials at all the SDK raises `TypeError` on the first call, which stops the run at once and deletes nothing; it is left as it is, rather than failing every contract one by one. `MeteredClient` is gone: each implementation counts its own tokens. The header (about 280 tokens of instructions) is below the 512-token minimum, so its instructions are never cached; the chunk instructions are the ones that matter.
- Task 4: `ChatAnthropic` marks the prompt for the cache by itself, so the agent needs no code for it. A test also checks that each request begins with the messages of the one before: Claude ties its thinking blocks to the unchanged history. A refusal or a reply that does not fit ends a question in the evaluation with its reason; in `POST /ask` it is still a 500, as it is with OpenAI today. The Claude prices in `COST_PER_QUESTION` are estimates until Task 5.
- Task 5, 2026-12-28. The Vitamin Shoppe contract with Haiku 5.5: 31 calls, none failed, 85 s, US$ 0.009 (0.021 without the cache). Tokens: 22,137 input, 5,713 cache write, 130,703 cache read, 10,220 output. Six ground-truth facts missing, all from one clause (Uncapped Liability). "How many contracts bind Excite to an anti-assignment clause?": one call to `filter_contracts`, answered 4, the count the tool returned, with its 4 sources, for about US$ 0.001.
- 2026-12-28: phase 18 now splits CUAD into a sealed test set (30), a dev set (100) and a reserve (380), at the user's request; the old optional Task 11 became Task 9.
- 2026-12-28, review of the branch by a fresh reader: 9 findings (0 critical, 3 important, 6 minor), all fixed.
  1. A wrong key failed every contract, and each failure deleted its old graph. The fix covers more than the key: if the API gives no answer (key, credit, unknown model, service down), `RunStopped` ends the run and nothing is deleted; only an answer that cannot be used fails its one contract. One consequence: a busy API now stops a run instead of skipping a contract, so the ingestion clients retry 5 times, not 2.
  2. `LLM_MAX_TOKENS` above 21,333 made the SDK refuse the call. Claude calls now have a timeout that grows with that limit.
  3. No test held load, check and audit to the folder of `EXTRACTION_MODEL`. Now one does for each; put on `llm_model` on purpose, all three fail.
  4. The agent took an answer Claude had not finished if its JSON was valid. It is refused inside the graph, before it is saved.
  5. Saved verdicts are reused only under the same effort. The graphs' folder still does not carry the effort: trying another effort would need that first.
  6. An empty model name is refused.
  7. `ask_examples.py` writes one report per model and names the model in it.
  8. The cost per question in `evaluate.py` was called measured and was not. It now has the measured values, one per system.
  9. `clause-check.md` and `running.md` updated.
- Left as it is: a refusal, or an answer Claude did not finish, is a 500 in `POST /ask`.
- Task 6, 2026-12-29: three rounds of both systems, US$ 0.32 with an 8-question rehearsal. Results in `docs/evaluation/phase-17-claude.md`. These rounds ran on the earlier graph. Three of 240 questions were lost to a reused connection the server had already closed. A connection that drops in the first 5 seconds is now tried once more (`retry_dropped`); a timeout or a late drop is not.
- 2026-12-29: phase 17 was first planned as a comparison of LLMs, and trials with other models were run. The user dropped it: the project does not compare LLMs. This plan was rewritten, and those trials are not part of the results.
- Task 7, 2026-12-29: extraction and check US$ 0.21, three GraphRAG rounds US$ 0.08. The bar was set before the scores: a mean of 31 of 40 keeps the new graph. It got 32 in every round. Plain RAG was not repeated, since it does not read the graph. The scoring did not accept "VerticalNet Enterprises LLC", the name in the contract; corrected with a test after the results, the saved runs rescored: 34 in each GraphRAG round on the new graph, no other score changed. The ten judged answers were checked against the contracts by Claude, at the user's request, not by a person: all ten verdicts hold.
- 2026-12-29, review of the branch by a fresh reader: 6 findings (0 critical, 4 important, 2 minor), all handled.
  1. The README's "Get started" did not ask for access to Claude. It does now, with the measured costs.
  2. The results page left out the three rounds on the earlier graph and the change of the rule for keeping the new one. Both are told now.
  3. A connection that dropped late was tried again with a whole new time limit: a step could last twice the limit. Now only a drop in the first 5 seconds is tried again.
  4. The paid extraction test required every ground-truth fact, and Haiku misses the six of one clause. They are listed in the test as known; any other missing fact fails it. Improving that clause is left for later.
  5. Texts and two figures that still named the old default.
  6. The saved files keep the scores from before the correction; the results page says so.
- Task 8, 2026-12-29: the lists are in `src/contract_graphrag/ingestion/contract_lists.json`, drawn once by `draw_lists.py` with seed 18, from file names and party names only. The plan said "at random"; the draw is by company instead: contracts that share a company, by its name in CUAD, go to the same side, or the test set could hold a sibling of a contract already tuned on. Three contracts share a company with the first 30 and are dev contracts for that reason. `dev` is saved as two lists, `dev_first` (the 30 the golden set is right for) and `dev_new` (70); every command still works on `dev_first`.
- Found on the way, for Task 9: the reader of CUAD's dates fails on at least one contract outside the first 30, and the extraction evaluation matches contracts by a stricter name than `match_key`.
- Task 9, 2026-12-29: the 70 `dev_new` contracts were extracted and checked with Haiku; none failed. The date reader and the name matching are fixed, and `CONTRACT_LIST` chooses the list. Cost: US$ 0.50 measured for 54 of them and two checks; the first 16 ran in a session that ended early and its log was lost, estimated at US$ 0.15 to 0.23.

  | Field, precision / recall | first 30 | 70 new |
  |---|---|---|
  | parties | 95% / 94% | 87% / 70% |
  | agreement_date | 84% / 67% | 93% / 66% |
  | effective_date | 100% / 87% | 97% / 64% |
  | expiration_date | 100% / 25% | 90% / 22% |
  | governing_law | 100% / 92% | 89% / 82% |
  | clauses | 76% / 74% | 77% / 75% |

  The clause prompts were tuned on the first 30 and score the same on contracts they had never seen. Parties and law fall for two reasons. One is the reading of CUAD: a defined term read as a party ("Shareholder and PDMC"), a typo of the table ("Slicon Smelters"), "Ontario" against "Ontario, Canada". The other is real: contracts with many parties lose some of them (10 in the Tallgrass joint filing alone). Effective dates are missed more often, and that is real until each case is read.
- Task 9, 2026-12-29, the reading of CUAD corrected (`cuad_truth.py`), with tests from real answers: joined defined terms, sentences and blanks are no parties, two companies in one segment are two, an unquoted alias and "and its Affiliates" are not part of a name, "Ontario, Canada" is "Ontario", two laws are split. Typing errors of CUAD stay wrong. Nothing was extracted again. The 70 new: parties 87% / 70% to 90% / 78%, governing_law 89% / 82% to 100% / 90%. The first 30: parties recall 94% to 95%, the rest the same. `draw_lists.py` keeps its own copy of the old reading, so the seed still gives the saved lists; with the corrected reading, too, no company is in both the test and the dev lists.
- Task 9, 2026-12-29, the missed dates read one by one (70 `dev_new`). Of 32 missed end dates, 28 are given by the contract as a length ("sixty months from the Effective Date"), and the extraction is told to leave those empty. Of 37 missed agreement and effective dates, 21 are in the first chunks and 12 in the second half, often by the signatures, while the header is read from the first 300 characters or a little more.
- Task 9, 2026-12-29, the end date of a plain term is computed in code (`graph_model/term_end.py`, the item C left for later in phase 3), when the graphs are normalized, so nothing is extracted again. The date is marked `expiration_computed`, and the hint of `get_contract_details` says so. No date when the term hangs on an event, has two possible ends, or names a start date the graph lacks. The 70 new: 90% / 22% to 94% / 39%, seven dates more, all right. The first 30: 100% / 25% to 62% / 42%, two more right and three that differ from CUAD: twice the contract says "the day prior to the anniversary" and CUAD gives the anniversary, and once CUAD is blank though the contract says "twelve months from the date hereof". Neo4j is not reloaded yet.
- Task 9, 2026-12-29, the start dates are read in a call of their own (`extraction/dates.py`): the first 4,000 characters or more and the last three chunks with signatures, each date with a passage that shows its year. First tried by giving the header this longer text: it found the dates too, but lost companies and copied the agreement date as the effective date, so it was dropped. Two rounds on the 100 dev contracts, precision / recall:

  | Field | first 30: before | after | 70 new: before | after |
  |---|---|---|---|---|
  | agreement_date | 84% / 67% | 87% / 83%, 88% / 88% | 93% / 66% | 90% / 87%, 92% / 89% |
  | effective_date | 100% / 87% | 96% / 96%, 96% / 100% | 97% / 64% | 92% / 76%, 92% / 78% |
  | expiration_date (computed) | 62% / 42% | 67% / 50% twice | 94% / 39% | 94% / 41% twice |

  Companies do not change. Cost: US$ 0.10 for the version dropped, US$ 0.08 for the one kept. The dates of the first round, not the better one, are now in the saved graphs of the 100 dev contracts, and the local Neo4j is reloaded with the first 30: contracts with an agreement date 19 to 23, an effective date 20 to 23, an end date 3 to 9 (6 computed). The rest of the graph is the same, and the 30 free integration tests pass.
- Task 9, 2026-12-29, headers with fewer than two parties, and the final code measured whole. In 12 of the 100 development contracts the first text was a cover page, or the companies are named only where they sign. The header is now asked once more with the opening and the signature pages, and the answer with more proven parties is kept. Tried on the 12: two came back right at the first question, six at the second, four stay incomplete (two are templates with a blank side).

  All 100 extracted and checked again with the final code, in a folder apart (`data/interim/phase-18-run/final/`). Precision / recall:

  | Field | first 30, before | first 30, now | 70 new, before | 70 new, now |
  |---|---|---|---|---|
  | parties | 95% / 95% | 95% / 95% | 90% / 78% | 90% / 83% |
  | agreement date | 87% / 83% | 87% / 83% | 90% / 87% | 91% / 87% |
  | effective date | 96% / 96% | 96% / 100% | 92% / 76% | 92% / 73% |
  | expiration date | 67% / 50% | 62% / 42% | 94% / 41% | 86% / 44% |
  | governing law | 100% / 92% | 100% / 100% | 100% / 90% | 98% / 90% |
  | clauses | 76% / 74% | 77% / 82% | 77% / 75% | 77% / 85% |

  Clauses gain recall at the same precision on both lists; Uncapped Liability goes from 7 found and 4 extra to 22 and 9. The dates move a little both ways: their code did not change, the model's answers vary between runs. These are development contracts, whose errors were read to write the fixes: the held-out 30 give the number to report. Not adopted yet. Cost: US$ 0.94, and US$ 0.01 for the 12 headers.
- Task 9, 2026-12-29, the 40 questions asked three times on the reloaded graph: 34, 34, 34, the same as before, with the same six wrong (five about clauses, one about a law). The new dates change no verdict: the date questions were already right on the earlier graph. A blind judge marked the NetGrocer end date wrong ("no fixed date, the later of December 15, 1999 or ..."); the judge of the earlier rounds had accepted the same words, so both sets are counted the same way: 34, or 33 for both with the stricter reading. Cost: US$ 0.08 for the three rounds.
- Task 9, 2026-12-29, why clauses are missed, read on the 70 new contracts. Of 128 missed, 88 were never proposed by the extraction, 36 were rejected by the clause check, 4 had a quote that is not in the text. Two causes with a fix:
  1. One quote was kept per category, the first in the contract. In 28 of the 36 rejections it was not the passage CUAD marks ("Time is of the essence" as Anti-Assignment). The later quotes are now kept in the extraction's report and checked in order while the ones before them do not fit.
  2. How CUAD reads the liability categories was written in the check's instructions but not in the extraction's: 22 of the 28 liability clauses missed exclude consequential damages. Both now share one text, `CUAD_READINGS`.

  Left as they are: Volume Restriction (CUAD marks any "up to N", even photo sessions) and most extra Post-Termination Services, which are in the contract but not in CUAD.

  Measured on the 100 development contracts in a folder apart (`data/interim/phase-18-run/`), the current graphs untouched. Clauses, precision / recall:

  | | Before | Both fixes, first wording | Both fixes, narrower wording |
  |---|---|---|---|
  | first 30 | 76% / 74% | 74% / 84% | 75% / 81% |
  | 70 new | 77% / 75% | 74% / 86% | 75% / 84% |

  The first wording took any indemnity for Uncapped Liability (31 extras, from 4). The narrower one asks for an exception to a limit or words that say there is none: 15 extras, and the quotes that match CUAD now show the exception itself, where 14 of the 25 before were plain indemnities. It is the one kept, for a better proof, not for its score (F1 0.79 for both on the 70). The last column was measured with the narrower wording in the check only; the extraction it reads had the first one, so the final code still has to be measured whole.

  Not adopted yet: in this run the header of three contracts came back with one party (MFA: 1 of 19, 15 before), with the same header instructions. Recall of parties on the 70 falls from 78% to 70%. Cost: US$ 0.95 for the extraction and check, US$ 0.15 for the second check.
- Task 9, 2026-12-29, the final extraction adopted, and the 40 questions asked three times on it. The earlier results are kept in `data/interim/phase-18-run/results-before-clauses/`. The local graph was reloaded: 194 clauses, from 176. Score: 34, 34, 34, the same as before, judged blind for the answers Python cannot score. Two questions are now right (contracts under the law of Pennsylvania, Warranty Duration) and two now wrong (Audit Rights of Federated, Unlimited/All-You-Can-Eat-License): the extraction did not propose those two clauses this time, though earlier runs did. The other four wrong are the same. NetGrocer's end date is counted as right, as before. Cost: US$ 0.085.
- Task 9, 2026-12-29, two extractions joined, simulated on the saved graphs at no cost: on the 70 new, recall 85% to 87% and precision 77% to 73%. Not worth paying twice. The extraction stays as it is for the held-out test.
- Task 10, 2026-12-29, the freeze. The extraction, the clause check, the normalization, the agent's prompt and its tools stay as they are at `00e5e3e`, before any held-out answer or name was read. Until Task 11 is measured, only the code that builds the questions and points the commands at the held-out list may change.
- Task 10, 2026-12-29, the held-out questions: 39, in `docs/evaluation/golden-set-heldout.jsonl` (20 single, 19 cross-document), made with `CONTRACT_LIST=heldout`. No company signs two of these contracts, so two of the four kinds of cross-document question do not exist here: what is left is 11 counts by law and 8 lists of parties by clause. Eight of the 11 laws govern one contract only, so these counts are easier than the ones of the first 30; the two sets are not compared question by question. Rules set before any answer of the agent was seen: a redacted law, a party list with one side blank and a party list of more than 8 names make no question. The names were written from CUAD's table, without opening the contracts.
- Task 10, 2026-12-29, the first question file stays as it was. Made again today it would swap one question (the corrected reading of CUAD's parties gives one more candidate), and every score so far was measured on the saved file.
- Task 10, 2026-12-29: the user checked five answers and kept the doubtful Non-Disparagement one. The held-out contracts run in a Compose project of their own (`infra/docker-compose.heldout.yml`); the usual one is stopped, its volumes untouched.
- Task 11, 2026-12-29, measured once: GraphRAG 29, 29, 29 of 39; plain RAG 28, 29, 29. A tie; the development lead did not carry over. Clauses 81% / 81%, as on the development contracts. US$ 0.70. Results, causes and what to read with care in `docs/evaluation/phase-18-heldout.md`.
- Task 11, 2026-12-29: two corrections to the scoring after the answers were seen, both in favor of plain RAG (short names; a company named only to be excluded). Like answers judged differently were read again by one new judge. Without either change it is a tie too: 29, 28, 27 against 27, 28, 28.
- 2026-12-29, review of the branch by a fresh reader: 8 findings (0 critical, 5 important, 3 minor), all handled, after the measure.
  1. `term_end` gave a day to a mere limit ("not less than two years"), to a length that is not the term, and to "1.5 years". Fixed with tests; the end dates of the 130 contracts are the same.
  2. The results page did not say that the second judge's changes all went to GraphRAG. It does now.
  3. "Half the cost" left out the price of building the graph. It is told next to it now.
  4. Task 9 was left open with no reason given. The golden set of the 100 contracts was not made: the work went to the extraction, and the answers were measured on the first 30 only. So whether answers, time and cost hold as the corpus grows is still unknown. The frozen commit is tagged now, not at the time.
  5. `how-it-works.md`, `running.md` and the README described the extraction of phase 17.
  6. A day of the month could prove a two-digit year. Fixed with tests; none of the 288 saved date quotes changes.
  7. `view_chunks.py` mixed the lists of contracts.
  8. The judges' instructions did not have the new rule.
