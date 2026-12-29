"""How a contract is numbered in chunks: what the ingestion that cuts it and
the API that puts it back together have to agree on."""

from uuid import NAMESPACE_URL, uuid5

# Fixed namespace for chunk ids: the same (contract, position) always gives
# the same UUID, so ids stay stable across runs (the graph links facts to them).
CHUNK_NAMESPACE = uuid5(NAMESPACE_URL, "contract-graphrag/chunks")

# A long section is cut in windows; each one starts with this many of the last
# characters of the window before.
CHUNK_OVERLAP = 300


def chunk_id(contract_key: str, index: int) -> str:
    """Return the stable UUID of the chunk at this position of this contract
    (contract_key: the file name of its PDF, without the extension)."""
    return str(uuid5(CHUNK_NAMESPACE, f"{contract_key}:{index}"))
