# Phase 19: Read the Source — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step. Claude writes all code and tests (dev-com-lucca plugin: `modo-dev` + `professor`).

**Goal:** on the web page, a click on a source opens the contract at the quoted passage, highlighted, with a link to the original PDF.

**Why:** the project promises answers that quote the contract. Today the page shows the quote and two ids; to check it, a reader has to find the PDF and search it by hand.

```
click on a source
   │  GET /contracts/{doc_id}/passage?chunk_id=...&quote=...
   ▼
contracts/ router ─► service ─► OpenArch: file name + every chunk of the contract
                       │  puts the chunks in order, drops the repeated text, finds the quote
                       ▼
        {filename, before, quote, after} ─► side panel, scrolled to the highlighted quote
                                             └─ "Original PDF" ─► GET /contracts/{doc_id}/pdf
```

## Global Constraints

- **Done when:** in a real browser, a click on any source opens the panel with the quote highlighted and in view; the link opens the original PDF; a contract that does not exist gives a message, not a broken panel; for the 30 contracts, the text put together holds every chunk's text; `make check` passes locally and in CI.
- **No change to the agent, its tools or the extraction,** so the measured scores stand.
- **No new dependency, no paid call, no new ingestion.**
- Contract text is shown with `textContent`, never `innerHTML` (phase 14, D3).
- English only.

## Checked before planning (2026-12-29)

- OpenArch returns every chunk of a contract in under 0.2 s, but not in order. A chunk's id is computed from the file name and the position, so the order can be worked out: 30 of 30 contracts come back exactly as they were ingested.
- `GET /api/download/{doc_id}/sysfile_blob` returns the PDF: 30 of 30 are the same bytes as the originals.
- Long sections were cut with 300 repeated characters (269 places); the repeats have to be dropped, or the reader sees them twice.

## Decisions

- **D1. The text of the contract, not the PDF, is what opens.** The text is what the quote was checked against, so the highlight is exact. The PDF is one click away. *Alternative:* open the PDF at the passage: we do not know the page of a chunk, and it would need a PDF viewer in the page.
- **D2. A side panel on the same page.** The answer stays in view next to the proof. *Alternative:* a page of its own: easier to link to, but the reader leaves the answer.
- **D3. The server finds the quote and returns the text in three parts.** The page's JavaScript has no unit tests, so the logic lives in Python. *Alternative:* return the chunks and let the page search.
- **D4. A `contracts/` package** (router, service, schemas), like the other domains.

## Tasks

### Task 1: The contract's text, put together

- [x] Test first: chunks out of order come back in order; repeated text appears once; a missing chunk is an error, not a silent gap.
- [x] Move `chunk_id` out of `ingestion/`, which the API never imports, so both sides use the same function.
- [x] `OpenArchClient` reads a contract's file name, its chunks and its PDF.
- [x] **Review:** the 30 real contracts put together and compared with the saved chunks (free).

### Task 2: The two endpoints

- [x] Test first: `GET /contracts/{doc_id}/passage` returns the three parts; a quote whose spaces differ from the text is found; 404 for an unknown contract or a quote that is not there; 422 for an id that is not a UUID; 503 with OpenArch down.
- [x] `GET /contracts/{doc_id}/pdf` returns the file under its own name.
- [x] **Review:** both endpoints called on a real contract.

### Task 3: The panel

- [x] Each source becomes a button that opens the panel; the quote is highlighted and scrolled into view; Escape and a close button close it; it fills the screen on a phone.
- [x] The ids leave the card for the panel's footer.
- [x] **Review:** in headless Chrome with a fake agent: open, close, a second source, an error, contract text holding `<img onerror>`, a narrow screen, keyboard only.

### Task 4: Docs and PR

- [x] README and `how-it-works.md` with a screenshot; the spec lists the endpoints.
- [x] `dev-com-lucca:revisor`, then the findings go to the user.
- [ ] Push and PR, only with a yes.

## Deviations and review notes

- 2026-12-29, tasks 1 to 3: the 618 chunks of the 30 contracts each in their place; the quotes of the graph's 194 clauses all found. In the browser everything listed in Task 3 holds. The text of the panel was first a live region: a screen reader would have read the whole contract aloud. It is not one now.
- The quote goes in the query string. The API's log line holds the path only, so no contract text reaches the logs.
- 2026-12-29, review of the branch by a fresh reader: 6 findings (0 critical, 1 important, 5 minor). Each fix was checked in headless Chrome the way the reviewer reproduced it.
  1. **Important.** Opening a second source gave the focus back to the first, and the page scrolled away from the click. The focus goes back only when the reader closes the panel.
  2. Chunks missing at the very end of a contract go unseen: nothing stored says how many there should be. The docs promised more than that; corrected.
  3. A quote taller than the panel opened at its middle; it opens at its beginning.
  4. Where the panel lies over the page, Tab went to buttons behind it. They are `inert` while it is open.
  5. The PDF link stayed for a contract that does not exist; it is hidden.
  6. `docs/ui-screenshot-top.png` was no longer used; removed with the user's yes.
