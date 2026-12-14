# The contract-graphrag image: the API by default; the ingestion Job runs the
# same image with another command. Build: docker build -t contract-graphrag .

# --- Build stage: install the locked dependencies and our package with uv ---
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.12.24 /uv /bin/uv
WORKDIR /app
# Compile to bytecode now (faster start); copy files instead of linking, since
# the cache is not kept; use the image's Python, never download another.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

# Dependencies first, in their own layer: it is rebuilt only when the lock
# file changes, not on every code change.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Then our package, installed as a normal (not editable) package, so the
# final stage needs the virtual environment only.
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# --- Final stage: Python, the virtual environment, a non-root user ---
FROM python:3.12-slim
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build --chown=app:app /app/.venv /app/.venv
# Logs go out at once (kubectl logs), not held in a buffer.
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
CMD ["uvicorn", "contract_graphrag.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
