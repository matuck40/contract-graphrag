"""GET /health: one check per service the agent needs."""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health")
def get_health(request: Request) -> JSONResponse:
    report = {}
    for name, check in request.app.state.services.checks.items():
        try:
            check()
            report[name] = "ok"
        except Exception:  # any failure means "down" here
            log.exception("health check failed: %s", name)
            report[name] = "down"
    ok = all(state == "ok" for state in report.values())
    return JSONResponse({"status": "ok" if ok else "down", **report}, status_code=200 if ok else 503)
