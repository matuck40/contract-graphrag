"""Fakes for the API tests: services with no agent, no database, no cost."""

import json

from fastapi.testclient import TestClient

from contract_graphrag.agent.agent import AgentAnswer, Source, ToolResult
from contract_graphrag.main import Services, create_app

CLAUSE = "Neither party may assign this Agreement, in whole or in part"
RESULT = ToolResult(
    tool="filter_contracts",
    content=json.dumps(
        {"count": 1, "contracts": [{"doc_id": "doc-1", "quotes": [{"chunk_id": "c1", "text": CLAUSE}]}]}
    ),
)


def answer(*sources: Source) -> AgentAnswer:
    return AgentAnswer(
        answer="One contract.", sources=list(sources), tool_calls=["filter_contracts"], tool_results=[RESULT]
    )


def ok():
    return None


def client(ask=None, **checks) -> TestClient:
    services = Services(
        ask=ask or (lambda question, thread_id: answer()),
        checks=checks or {"neo4j": ok, "openarch": ok, "postgres": ok},
    )
    return TestClient(create_app(services), raise_server_exceptions=False)
