"""The API never imports the ingestion side: what runs before the API
(ingestion, extraction, graph loading) is not needed to answer a question."""

import subprocess
import sys

# The ingestion side: one package, with extraction/ and graph/ inside it.
INGESTION = "contract_graphrag.ingestion"


def test_the_api_loads_without_the_ingestion_side():
    # A fresh interpreter: in this one, other tests may have imported them already.
    # Importing main loads everything the API uses, module by module.
    code = (
        "import sys, contract_graphrag.main;"
        # The package and its modules: "ingestion" or "ingestion.x", nothing else.
        f"p = {INGESTION!r};"
        "print(sorted(m for m in sys.modules if m == p or m.startswith(p + '.')))"
    )
    command = [sys.executable, "-c", code]
    out = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603 (our own interpreter, a fixed string)
    assert out.stdout.strip() == "[]"
