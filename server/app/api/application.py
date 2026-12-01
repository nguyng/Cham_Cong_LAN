"""FastAPI application bootstrap and lifecycle; MVC controllers and services handle domain endpoints."""

import logging
import secrets
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routers import ALL_ROUTERS
from app.controllers import ALL_CONTROLLER_MODULES
from app.core.config import get_settings
from app.services.discovery import discovery_server
from app.services.maintenance import cleanup_expired_records
from app.services.organization_service import validate_employee_references
from app.services.security_service import (
    expire_random_checks,
    issue_random_check,
    run_scheduled_random_check,
)
from app.services.system_admin_service import (
    ADMIN_ARCHIVED_RESOURCES,
    ADMIN_REMOVABLE_MODELS,
)
from app.websocket.manager import manager

settings = get_settings()
logger = logging.getLogger("attendance.server")
# Importing each MVC controller module registers its endpoints on the shared APIRouters.
DOMAIN_ROUTE_MODULES = ALL_CONTROLLER_MODULES


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = AsyncIOScheduler(timezone="UTC")
    if settings.environment != "test":
        discovery_server.start()
        scheduler.add_job(
            expire_random_checks,
            "interval",
            seconds=30,
            id="expire-random-checks",
            replace_existing=True,
        )
        scheduler.add_job(
            run_scheduled_random_check,
            "interval",
            minutes=settings.random_check_interval_minutes,
            jitter=max(1, settings.random_check_interval_minutes * 30),
            id="issue-random-check",
            replace_existing=True,
        )
        scheduler.add_job(
            cleanup_expired_records,
            "interval",
            hours=settings.cleanup_interval_hours,
            id="cleanup-expired-records",
            replace_existing=True,
        )
        cleanup_expired_records()
        scheduler.start()
    try:
        yield
    finally:
        if settings.environment != "test":
            scheduler.shutdown(wait=False)
            discovery_server.stop()


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=bool(settings.cors_origins),
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)


@app.exception_handler(RequestValidationError)
async def request_validation_error(_request: Request, exc: RequestValidationError):
    fields = []
    for error in exc.errors():
        location = ".".join(
            str(part) for part in error.get("loc", []) if part not in ("body", "query", "path")
        )
        message = error.get("msg", "không hợp lệ")
        fields.append(f"{location}: {message}" if location else str(message))
    detail = "Dữ liệu không hợp lệ: " + "; ".join(fields or ["vui lòng kiểm tra lại"])
    return JSONResponse(
        status_code=422,
        content=jsonable_encoder({"detail": detail, "errors": exc.errors()}),
    )


@app.exception_handler(Exception)
async def unexpected_server_error(request: Request, exc: Exception):
    error_id = secrets.token_hex(4).upper()
    logger.error(
        "Unhandled request error id=%s method=%s path=%s",
        error_id,
        request.method,
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": f"Server gặp lỗi nội bộ. Mã lỗi: {error_id}. Hãy kiểm tra cửa sổ Server."
        },
    )


for domain_router in ALL_ROUTERS:
    app.include_router(domain_router)

__all__ = [
    "ADMIN_ARCHIVED_RESOURCES",
    "ADMIN_REMOVABLE_MODELS",
    "DOMAIN_ROUTE_MODULES",
    "app",
    "expire_random_checks",
    "issue_random_check",
    "lifespan",
    "manager",
    "run_scheduled_random_check",
    "settings",
    "validate_employee_references",
]
