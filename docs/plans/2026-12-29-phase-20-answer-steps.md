# Phase 20: Watch the Answer Being Built — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step. Claude writes all code and tests (dev-com-lucca plugin: `modo-dev` + `professor`).

**Goal:** while the agent works, the page shows each step as it happens ("Filtering contracts: Excite, Inc., Anti-Assignment"), and keeps the steps with the answer.

**Why:** today the page says "the agent is working" and then the answer appears. That the system is an agent, choosing between a graph and a text search, cannot be seen; nor can a reader tell how an answer was reached.

```
browser ── POST /ask/stream ──► worker thread: the same agent, the same checks
   ▲                                   │  on each step
   │                                   ▼
   └── one JSON line at a time ◄──── queue
        {"type": "step", "tool": "filter_contracts", "input": {"party": "Excite, Inc."}}
        {"type": "step", "tool": "search_chunks", "input": {"query": "..."}}
        {"type": "answer", "answer": "...", "sources": [...], "thread_id": "..."}
```

## Global Constraints

- **Done when:** in a real browser, each step shows before its tool finishes; the answer and its sources come as they do now; an error in the middle (504, 503, 500) shows its message after the steps already seen; `POST /ask` answers exactly as before; `make check` passes locally and in CI.
- **No change to the prompt, the tools, the model or the limits,** so the measured scores stand.
- **No new dependency.** Built and tested with a fake agent, at no cost. One real question at the end, about US$ 0.001, only with a yes.
- Text from the model is shown with `textContent`, never `innerHTML` (phase 14, D3).
- English only.

## Checked before planning (2026-12-29)

- The graph gives its state after each step, and the call of a tool shows before the tool runs: the loop in `ask` already receives it, and drops it.
- The API sends pieces as they are made: three pieces 0.6 s apart arrived 0.6 s apart, through the logging middleware.
- In the 601 saved GraphRAG answers on Haiku, a question takes 1 or 2 tool calls in 85% of the cases, and 6 at most: few lines to show.

## Decisions

- **D1. The steps are streamed, not the words of the answer.** The answer is JSON that is checked before it is shown: a source that cannot be proven is dropped, and the answer may then carry a warning. Showing words before the check would show what may be taken back.
- **D2. A second endpoint, `POST /ask/stream`; `POST /ask` stays.** Scripts, the tests and any client of the API keep one plain JSON answer. Both call the same service function.
- **D3. One JSON object per line (NDJSON), read with `fetch`.** *Alternative:* Server-Sent Events: the browser's `EventSource` cannot send a POST, so the page would read the stream by hand anyway, with a longer format.
- **D4. The agent runs in a thread of its own and the steps go through a queue.** If the reader closes the page, the question still ends and is saved, and the conversation is freed, as today. *Alternative:* a generator that runs the agent while it is read: simpler, but a closed page could leave the conversation locked.
- **D5. An error after the first byte cannot change the status, which is already 200.** It comes as a last line, `{"type": "error", "status": 504, "detail": "..."}`, with the text `POST /ask` gives. An invalid question is still a 422.
- **D6. The page writes the sentence of each step,** from the tool's name and its input; the API sends data. A tool the page does not know is shown by its name.

## Tasks

### Task 1: The agent tells its steps

- [x] Test first: `ask` calls `on_step` once per tool call, before the tool runs, with the tool's name and input; two calls in one step give two; a follow-up does not repeat the steps of the question before; without `on_step` nothing changes.
- [x] **Review:** the existing tests of `ask` pass untouched.

### Task 2: `POST /ask/stream`

- [x] Test first: steps, then the answer, one JSON per line; 409, 503, 504 and 500 as an error line with the detail of `POST /ask`; 422 as a status; the conversation is freed after an error and when the reader leaves; the log lines keep their `request_id` and `thread_id`, and never hold the input of a tool.
- [x] **Review:** with a slow fake agent, the lines arrive one at a time.

### Task 3: The page

- [x] The steps appear under the question as they happen, the current one marked; with the answer they fold into "How it was found: 2 steps".
- [x] A connection lost in the middle says so.
- [x] **Review:** in headless Chrome with a slow fake agent: steps in order, an error after a step, a lost connection, HTML in a tool's input, a phone's width, a second question.

### Task 4: Docs and PR

- [x] README, `how-it-works.md`, spec.
- [x] `dev-com-lucca:revisor`, then the findings go to the user.
- [x] One real question, push and PR: each only with a yes.

## Deviations and review notes

- 2026-12-29, Task 2: FastAPI sends a route that yields as JSON Lines by itself, so nothing was written by hand for D3; the media type is `application/jsonl`.
- Task 2: the `request` log line of a stream is written when the stream starts, so its time says nothing. `ask_answered` now has `duration_ms`.
- Task 3: from the second question on, the steps appeared behind the question bar. The last question now has room to scroll to the top of the screen.
- 2026-12-29, review of the branch by a fresh reader: 5 findings (0 critical, 1 important, 4 minor), all fixed.
  1. **Important.** If the page was closed and the API then stopped, the question was lost: the server waits only for open requests. The shutdown now waits for the questions still being answered, before it closes the clients.
  2. A search step with no `query` showed "undefined".
  3. The test of the reader who leaves did not check that the conversation is freed; it does.
  4. The docs did not say that the `request` log line of a stream is always a 200.
  5. Two sentences still said that the page asks through `POST /ask`, or left the new endpoint out.
- 2026-12-29, one real question on the page: one step (`filter_contracts`) after 3 s, the answer with 4 checked sources after 8.5 s; the 4 contracts are the ones the graph holds.
