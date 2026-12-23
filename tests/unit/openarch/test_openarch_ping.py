"""OpenArchClient.ping, the /health probe: reads the root folder's record,
which needs a valid login."""

import httpx2
import pytest

from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.exceptions import OpenArchError


def client(status: int, seen: list) -> OpenArchClient:
    oa = OpenArchClient("http://openarch.test", "user", "password")
    oa._http = httpx2.Client(
        base_url="http://openarch.test",
        transport=httpx2.MockTransport(
            lambda request: (seen.append(request), httpx2.Response(status, json={"sys_id": "root"}))[1]
        ),
    )
    return oa


def test_ping_reads_the_root_folder():
    seen = []
    client(200, seen).ping()
    assert seen[0].url.path == "/api/documents/path/"


def test_ping_fails_on_a_bad_login():
    with pytest.raises(OpenArchError, match="401"):
        client(401, []).ping()
