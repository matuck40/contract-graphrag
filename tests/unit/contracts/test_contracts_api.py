"""GET /contracts/{doc_id}/passage and /pdf, with a fake OpenArch."""

from types import SimpleNamespace

import httpx2
from fastapi.testclient import TestClient

from contract_graphrag.chunks import chunk_id
from contract_graphrag.dependencies import get_clients
from contract_graphrag.main import create_app

DOC = "3bfb317e-1ba9-49d8-9021-4c368a649caa"
NAME = 'GSV "Élan", INC (1).PDF'
KEY = NAME.removesuffix(".PDF")
CHUNKS = {chunk_id(KEY, 1): "2. LAW\nNew York <b>law</b>.", chunk_id(KEY, 0): "1. FEES\nClient pays\nExcite."}


class FakeOpenArch:
    def __init__(self, name: str | None = NAME, chunks: dict | None = None, error: Exception | None = None):
        self.name, self.held, self.error = name, CHUNKS if chunks is None else chunks, error

    def file_name(self, doc_id: str) -> str | None:
        if self.error:
            raise self.error
        return self.name if doc_id == DOC else None

    def chunks(self, doc_id: str, dimensions: int) -> dict[str, str]:
        assert dimensions == 1024
        return self.held

    def pdf(self, doc_id: str, file_name: str) -> bytes:
        assert file_name == NAME
        return b"%PDF-1.4"


def client(openarch: FakeOpenArch | None = None) -> TestClient:
    app = create_app()
    clients = SimpleNamespace(openarch=openarch or FakeOpenArch(), settings=SimpleNamespace(embedding_dimensions=1024))
    app.dependency_overrides[get_clients] = lambda: clients
    return TestClient(app, raise_server_exceptions=False)


def passage(quote="Client pays Excite.", chunk=0, doc=DOC, openarch=None):
    params = {"chunk_id": chunk_id(KEY, chunk), "quote": quote}
    return client(openarch).get(f"/contracts/{doc}/passage", params=params)


def test_the_contract_comes_in_three_parts():
    response = passage()
    assert response.status_code == 200
    assert response.json() == {
        "filename": NAME,
        "before": "1. FEES\n",
        "quote": "Client pays\nExcite.",
        "after": "\n\n2. LAW\nNew York <b>law</b>.",
    }


def test_404_for_an_unknown_contract_or_a_quote_that_is_not_there():
    unknown = passage(doc="00000000-0000-0000-0000-000000000009")
    assert (unknown.status_code, unknown.json()["detail"]) == (404, "No contract has this id.")
    absent = passage(quote="Client pays Yahoo.")
    assert (absent.status_code, absent.json()["detail"]) == (404, "The contract does not hold this passage.")


def test_422_for_an_id_that_is_not_a_uuid_or_a_quote_missing_or_too_long():
    assert passage(doc="x' OR sys_id").status_code == 422
    assert passage(quote="").status_code == 422
    assert passage(quote="x" * 5000).status_code == 422


def test_503_when_openarch_is_down():
    down = FakeOpenArch(error=httpx2.ConnectError("refused"))
    assert passage(openarch=down).status_code == 503
    assert client(down).get(f"/contracts/{DOC}/pdf").status_code == 503


def test_500_when_the_stored_contract_has_a_gap():
    gap = FakeOpenArch(chunks={chunk_id(KEY, 1): "2. LAW"})
    response = passage(openarch=gap)
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal error."}


def test_the_pdf_comes_under_its_own_name():
    response = client().get(f"/contracts/{DOC}/pdf")
    assert response.status_code == 200
    assert response.content == b"%PDF-1.4"
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-content-type-options"] == "nosniff"
    # inline: the browser shows it; the name is encoded, whatever is in it.
    expected = "inline; filename*=UTF-8''GSV%20%22%C3%89lan%22%2C%20INC%20%281%29.PDF"
    assert response.headers["content-disposition"] == expected


def test_the_pdf_of_an_unknown_contract_is_404():
    assert client().get("/contracts/00000000-0000-0000-0000-000000000009/pdf").status_code == 404
