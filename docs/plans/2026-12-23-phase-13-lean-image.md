# Phase 13: Lean Image — Implementation Plan

> Tasks are done one at a time, in order. Each ends with a **Review** step. Claude writes all code and tests (dev-com-lucca plugin: `modo-dev` + `professor`). The user asked on 2026-12-23 for the remaining phases to run without stopping: decisions below were taken by Claude, with the alternatives written down; commits, push, PR and merge go ahead once `make check` and CI pass.

**Goal:** An API image without the ingestion dependencies, smaller than phase 7's; the ingestion Job gets its own image; CI builds both.

**Why:** the API image carries what only ingestion uses. Measured in the phase 12 image (758 MB in phase 7): of 418 MB of Python packages, `pyarrow` takes 155 MB and `liteparse` 32 MB, and no API module imports either (`uv tree --invert`: both come from our own `pyproject.toml` only). A smaller image pulls and starts faster on a new node, and has less code that could hold a vulnerability.

```
pyproject.toml:  pyarrow, liteparse ──► dependency group "ingestion" (installed by default on a laptop)
Dockerfile:      target ingestion ──► uv sync --group ingestion ──► contract-graphrag-ingestion
                 target api (last, the default) ──► without it ──► contract-graphrag
```

## Global Constraints

- **Done when:** `docker build .` gives an API image smaller than phase 7's (758 MB), with no `pyarrow` or `liteparse` in it, that answers `/health` on Docker Compose; `docker build --target ingestion .` gives the Job's image; CI builds both and fails if the API image holds either package; `make check` passes locally and in CI.
- **No behavior change.** `uv sync` / `uv run` on a laptop still install everything, so every test and script runs as before.
- **No paid call. Cost: US$ 0.** English only.

## Decisions (taken without stopping; alternatives kept here)

- **D1. A dependency group, not an optional extra.** `[dependency-groups] ingestion = [...]` with `[tool.uv] default-groups = ["dev", "ingestion"]`: `uv sync` and `uv run` keep installing it, and only the Docker build leaves it out. *Alternative:* `[project.optional-dependencies]`: the standard for a library, but `uv run` would uninstall an extra not asked for, so every `make` target would need `--extra ingestion`.
- **D2. One Dockerfile, two targets.** The API is the last stage, so a plain `docker build .` still gives it; `--target ingestion` gives the Job's. *Alternative:* two Dockerfiles, with the build stage written twice.
- **D3. The ingestion image is named `contract-graphrag-ingestion`.** `k8s/ingest-job.yaml` and `scripts/kind-up.sh` use it.

## Tasks

### Task 1: The ingestion group

- [ ] Test first: a fresh interpreter with `pyarrow` and `liteparse` blocked imports `contract_graphrag.main` (the API needs neither).
- [ ] `pyproject.toml`: `pyarrow` and `liteparse` move to the `ingestion` group; `default-groups` keeps it on a laptop; `uv.lock` updated.
- [ ] **Review:** `make check`; `uv sync` still installs both.

### Task 2: Two image targets

- [ ] `Dockerfile`: a shared build stage for the dependencies of both; `ingestion` adds the group; `api`, last, does not.
- [ ] CI: builds both targets; checks the API image holds neither package.
- [ ] `k8s/ingest-job.yaml`, `scripts/kind-up.sh`: the ingestion image.
- [ ] **Review:** sizes before and after; the API image on Compose answers `/health`; the ingestion image imports `contract_graphrag.ingestion.pipeline`.

### Task 3: Docs

- [ ] README: status table, "How phase 13 works" with the sizes and a figure; the build commands.
- [ ] **Review:** the README read.

### Task 4: Before the PR

- [ ] `dev-com-lucca:revisor`; findings fixed with a test and written here.
- [ ] PR, CI, merge.
