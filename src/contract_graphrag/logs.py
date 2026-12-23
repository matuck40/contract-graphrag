"""Structured logs for the API (phase 12): one JSON line per event.

A log service (Datadog, Loki, CloudWatch) searches fields, not sentences, so
every line is a JSON object: `event` says what happened, and the other keys
say about what (`thread_id`, `status`...). Values bound to the request
(`request_id`, `thread_id`) are added to every line written while it runs,
through contextvars. The standard `logging` of the libraries and of uvicorn
goes through the same renderer, so the whole output has one format.
"""

import logging
import sys

import structlog

# Run on every line, from structlog or from the standard library: the bound
# request values, the level, the logger's name and a UTC timestamp.
SHARED: list = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
]


def configure_logging(level: int = logging.INFO) -> None:
    """Send every log line to stderr as JSON. Safe to call more than once:
    the root handler is replaced, not added."""
    structlog.configure(
        processors=[*SHARED, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=SHARED,  # lines from the standard library get the same fields
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.dict_tracebacks,  # an exception becomes a field, not extra lines
            structlog.processors.JSONRenderer(),
        ],
    )
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # uvicorn brings its own handlers: its lines go to ours instead.
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    # The request middleware writes the one access line (plan D3).
    logging.getLogger("uvicorn.access").disabled = True
    # One INFO line per outgoing HTTP call (OpenArch, OpenAI) is noise here;
    # their failures still show, as warnings or as our own error events.
    for name in ("httpx2", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
