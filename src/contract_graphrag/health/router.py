"""GET /health: one check per service the agent needs."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from contract_graphrag.health.dependencies import Checks, get_checks

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health")
def get_health(checks: Annotated[Checks, Depends(get_checks)]) -> JSONResponse:
    report = {}
    for name, check in checks.items():
        try:
            check()
            report[name] = "ok"
        except Exception:  # any failure means "down" here
            log.exception("health check failed: %s", name)
            report[name] = "down"
    ok = all(state == "ok" for state in report.values())
    return JSONResponse({"status": "ok" if ok else "down", **report}, status_code=200 if ok else 503)
