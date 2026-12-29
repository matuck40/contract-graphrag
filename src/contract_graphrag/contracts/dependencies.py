"""What the /contracts routes need: the contract the path names, checked and
ready to be read. Tests replace `get_clients` with `app.dependency_overrides`."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends

from contract_graphrag.clients import Clients
from contract_graphrag.contracts.exceptions import ContractNotFound
from contract_graphrag.dependencies import get_clients
from contract_graphrag.exceptions import SERVICE_ERRORS, ServiceDown
from contract_graphrag.openarch.client import OpenArchClient

log = structlog.get_logger(__name__)


@contextmanager
def _reading() -> Generator[None]:
    """OpenArch out of reach is a 503, with the cause in the logs."""
    try:
        yield
    except SERVICE_ERRORS as error:
        log.exception("service_down")
        raise ServiceDown() from error


@dataclass
class StoredContract:
    """One contract in OpenArch, known to exist."""

    doc_id: str
    filename: str
    openarch: OpenArchClient
    dimensions: int  # of the vectors its chunks are indexed by

    def chunks(self) -> dict[str, str]:
        with _reading():
            return self.openarch.chunks(self.doc_id, self.dimensions)

    def pdf(self) -> bytes:
        with _reading():
            return self.openarch.pdf(self.doc_id, self.filename)


def stored_contract(doc_id: UUID, clients: Annotated[Clients, Depends(get_clients)]) -> StoredContract:
    """The contract of the path; 404 when there is none, 422 (from the type)
    when the id is not a UUID."""
    with _reading():
        filename = clients.openarch.file_name(str(doc_id))
    if filename is None:
        raise ContractNotFound()
    return StoredContract(str(doc_id), filename, clients.openarch, clients.settings.embedding_dimensions)
