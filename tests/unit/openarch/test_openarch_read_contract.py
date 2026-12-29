"""What the OpenArch client reads to show a contract: its file name, its
chunks and its PDF."""

import json

import httpx2
import pytest

from contract_graphrag.openarch.client import MAX_CHUNKS, OpenArchClient
from contract_graphrag.openarch.exceptions import OpenArchError

DOC = "3bfb317e-1ba9-49d8-9021-4c368a649caa"


def client_with(answer: httpx2.Response) -> tuple[OpenArchClient, list[httpx2.Request]]:
    sent: list[httpx2.Request] = []
    http = httpx2.Client(transport=httpx2.MockTransport(lambda request: (sent.append(request), answer)[1]))
    return OpenArchClient("http://openarch.test", "user", "password", http=http), sent


def test_the_file_name_is_the_full_one():
    oa, _ = client_with(httpx2.Response(200, json={"sys_name": "cut", "sysfile_blob": {"filename": "A, B (1).PDF"}}))
    assert oa.file_name(DOC) == "A, B (1).PDF"


def test_no_file_name_for_an_unknown_document_or_one_without_a_file():
    assert client_with(httpx2.Response(404))[0].file_name(DOC) is None
    assert client_with(httpx2.Response(200, json={"sys_name": "contracts"}))[0].file_name(DOC) is None


def test_another_error_is_not_read_as_unknown():
    with pytest.raises(OpenArchError):
        client_with(httpx2.Response(500))[0].file_name(DOC)


def test_every_chunk_of_the_contract_is_asked_for():
    hit = {"sysembed_id": "c1", "sysembed_text": "Fees."}
    oa, sent = client_with(httpx2.Response(200, json={"embeddings": [hit]}))
    assert oa.chunks(DOC, dimensions=4) == {"c1": "Fees."}
    body = json.loads(sent[0].content)
    assert body["limit"] == MAX_CHUNKS
    assert len(body["vector"]) == 4 and any(body["vector"])
    assert DOC in body["query"]


def test_the_pdf_is_asked_by_its_name():
    oa, sent = client_with(httpx2.Response(200, content=b"%PDF-1.4"))
    assert oa.pdf(DOC, "A/B, (1).PDF") == b"%PDF-1.4"
    assert sent[0].url.raw_path.decode() == f"/api/download/{DOC}/sysfile_blob/A%2FB%2C%20%281%29.PDF"
