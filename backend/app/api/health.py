import logging
import time
from typing import Any

from backend.app.core.database import engine
from backend.app.core.redis import redis_health_check
from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import text

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])

_START_TIME = time.monotonic()


async def _check_database() -> dict[str, Any]:
    try:
        start = time.perf_counter()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        latency = round((time.perf_counter() - start) * 1000, 2)
        return {"status": "up", "latency_ms": latency}
    except Exception as exc:
        logger.error("Database health check failed: %s", exc)
        return {"status": "down", "latency_ms": -1}


async def _check_redis() -> dict[str, Any]:
    status = await redis_health_check()
    if status == "disabled":  # USE_REDIS=false is a valid single-node setup
        return {"status": "disabled"}
    return {"status": "up" if status == "connected" else "down"}


def _overall_status(checks: dict[str, Any]) -> str:
    statuses = [c.get("status", "unknown") for c in checks.values() if c.get("status") != "disabled"]
    if all(s == "up" for s in statuses):
        return "healthy"
    if any(s == "down" for s in statuses):
        return "unhealthy"
    return "degraded"


@router.get("")
async def health_liveness(request: Request) -> dict[str, Any]:
    return {
        "status": "healthy",
        "version": request.app.version,
        "uptime_seconds": round(time.monotonic() - _START_TIME, 1),
    }


@router.get("/ready")
async def health_readiness(request: Request) -> dict[str, Any]:
    checks = {
        "database": await _check_database(),
        "redis": await _check_redis(),
    }
    overall = _overall_status(checks)
    if overall != "healthy":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": overall,
                "version": request.app.version,
                "uptime_seconds": round(time.monotonic() - _START_TIME, 1),
                "checks": checks,
            },
        )
    return {
        "status": overall,
        "version": request.app.version,
        "uptime_seconds": round(time.monotonic() - _START_TIME, 1),
        "checks": checks,
    }


@router.get("/detailed")
async def health_detailed(request: Request) -> dict[str, Any]:
    checks = {
        "database": await _check_database(),
        "redis": await _check_redis(),
    }
    return {
        "status": _overall_status(checks),
        "version": request.app.version,
        "uptime_seconds": round(time.monotonic() - _START_TIME, 1),
        "checks": checks,
    }
