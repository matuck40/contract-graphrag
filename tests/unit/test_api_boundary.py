"""The API never imports the ingestion side: what runs before the API
(ingestion, extraction, graph loading) is not needed to answer a question."""

import subprocess
import sys

# The ingestion side; extraction/ and graph/ move under ingestion/ in Task 7.
INGESTION_SIDE = ("contract_graphrag.ingestion", "contract_graphrag.extraction", "contract_graphrag.graph")


def test_the_api_loads_without_the_ingestion_side():
    # A fresh interpreter: in this one, other tests may have imported them already.
    # Importing main loads everything the API uses, module by module.
    code = (
        "import sys, contract_graphrag.main;"
        # A package and its modules: "graph" or "graph.x", never "graph_model".
        f"side = {INGESTION_SIDE!r};"
        "print(sorted(m for m in sys.modules if any(m == p or m.startswith(p + '.') for p in side)))"
    )
    command = [sys.executable, "-c", code]
    out = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603 (our own interpreter, a fixed string)
    assert out.stdout.strip() == "[]"
