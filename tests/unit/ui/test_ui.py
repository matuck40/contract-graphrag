"""GET /: the web page that asks through POST /ask/stream (phases 14 and 20)."""

from api_fakes import client
from fake_clients import unused_clients

from contract_graphrag.chat.agent.tools import build_tools
from contract_graphrag.config import Settings
from contract_graphrag.contracts.exceptions import ContractNotFound


def test_the_page_is_served_at_the_root():
    response = client().get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<form" in response.text


def test_the_page_asks_through_the_api():
    api = client()
    assert 'fetch("/ask/stream"' in api.get("/").text
    assert "/ask/stream" in api.get("/openapi.json").json()["paths"]


def test_the_page_never_writes_markup_from_the_answer():
    # Decision D3: answers and quotes come from a model and from contracts;
    # textContent shows them as text, innerHTML would run a tag inside them.
    page = client().get("/").text
    assert "innerHTML" not in page
    assert "outerHTML" not in page
    assert "insertAdjacentHTML" not in page


def test_the_page_is_not_part_of_the_api_schema():
    paths = client().get("/openapi.json").json()["paths"]
    assert "/" not in paths


def test_the_page_names_the_contract_of_each_source():
    page = client().get("/").text
    assert "source.title" in page
    assert "source.parties" in page


def test_a_source_opens_its_contract():
    page = client().get("/").text
    assert "/passage?" in page
    assert "/pdf" in page
    # The routes the page calls exist, by these names.
    paths = client().get("/openapi.json").json()["paths"]
    assert {"/contracts/{doc_id}/passage", "/contracts/{doc_id}/pdf"} <= set(paths)


def test_the_page_knows_the_message_of_an_unknown_contract():
    # It hides the PDF link by this text: the two must not drift apart.
    assert ContractNotFound().detail in client().get("/").text


def test_the_page_has_words_for_every_tool_and_filter():
    # A new tool, or a filter with a new name, must not reach the reader raw or unseen.
    page = client().get("/").text
    tools = {t.name: t for t in build_tools(unused_clients(Settings(_env_file=None, openai_api_key="k")))}
    for name in tools:
        assert f'tool === "{name}"' in page
    for field in set(tools["filter_contracts"].args) - {"limit"}:
        assert f"input.{field}" in page
