"""Structured logs (phase 12): one JSON line per event, read back from the
real output (stderr)."""

import json
import logging

import structlog

from contract_graphrag.logs import configure_logging


def lines(captured: str) -> list[dict]:
    return [json.loads(line) for line in captured.splitlines() if line.strip()]


def test_a_structlog_event_is_one_json_line(capfd):
    configure_logging()
    structlog.get_logger("contract_graphrag.test").info("source_dropped", thread_id="abc", reason="quote not found")
    [line] = lines(capfd.readouterr().err)
    assert line["event"] == "source_dropped"
    assert line["thread_id"] == "abc" and line["reason"] == "quote not found"
    assert line["level"] == "info" and line["logger"] == "contract_graphrag.test"
    assert line["timestamp"].endswith("Z")  # UTC, ISO 8601


def test_a_standard_logging_line_is_json_too(capfd):
    # Libraries (and uvicorn) log with the standard library: same format.
    configure_logging()
    logging.getLogger("some.library").warning("connection lost to %s", "neo4j")
    [line] = lines(capfd.readouterr().err)
    assert line["event"] == "connection lost to neo4j"
    assert line["level"] == "warning" and line["logger"] == "some.library"


def test_an_exception_is_kept_in_the_line(capfd):
    configure_logging()
    try:
        raise KeyError("structured_response")
    except KeyError:
        structlog.get_logger("contract_graphrag.test").exception("unexpected_error")
    [line] = lines(capfd.readouterr().err)
    assert line["event"] == "unexpected_error"
    assert "KeyError" in json.dumps(line["exception"])


def test_uvicorn_access_lines_are_off():
    # The request middleware writes the one access line (plan D3).
    configure_logging()
    assert logging.getLogger("uvicorn.access").disabled


def test_one_line_per_outgoing_http_call_is_not_logged(capfd):
    configure_logging()
    logging.getLogger("httpx2").info('HTTP Request: POST https://api.openai.com "HTTP/1.1 200 OK"')
    assert capfd.readouterr().err == ""
