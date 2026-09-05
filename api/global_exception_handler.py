"""Unified Global Exception Handler for Nivara SaaS API."""

import logging
from datetime import datetime, timezone
from typing import Any, Dict
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.errors import (
    AccountingError,
    AuditIntegrityError,
    ConfidenceGateError,
    ControllerStateError,
    ImmutabilityError,
    NivaraError,
    PeriodLockError,
    ReconciliationError,
    TaxEngineError,
    TaxonomyError,
)

logger = logging.getLogger("nivara.api.exceptions")

ERROR_CODE_MAP = {
    PeriodLockError: ("PERIOD_LOCKED", status.HTTP_409_CONFLICT),
    ControllerStateError: ("INVALID_STATE_TRANSITION", status.HTTP_400_BAD_REQUEST),
    AccountingError: ("ACCOUNTING_INVARIANT_VIOLATION", 422),
    ImmutabilityError: ("IMMUTABILITY_VIOLATION", status.HTTP_400_BAD_REQUEST),
    TaxonomyError: ("TAXONOMY_RESOLUTION_FAILED", 422),
    ConfidenceGateError: ("CONFIDENCE_GATE_ERROR", 422),
    TaxEngineError: ("TAX_CALCULATION_ERROR", 422),
    ReconciliationError: ("RECONCILIATION_FAILED", 422),
    AuditIntegrityError: ("AUDIT_INTEGRITY_COMPROMISED", status.HTTP_409_CONFLICT),
    NivaraError: ("FINANCIAL_CONTROLLER_ERROR", status.HTTP_400_BAD_REQUEST),
}


def register_exception_handlers(app: FastAPI) -> None:
    """Register custom exception handlers on FastAPI application."""

    @app.exception_handler(NivaraError)
    async def nivara_error_handler(request: Request, exc: NivaraError):
        correlation_id = request.headers.get("X-Correlation-ID") or f"err_{uuid4().hex[:10]}"
        exc_type = type(exc)
        error_code, status_code = ERROR_CODE_MAP.get(exc_type, ("FINANCIAL_CONTROLLER_ERROR", status.HTTP_400_BAD_REQUEST))

        msg = str(exc)
        logger.warning(
            f"[{error_code}] {msg} | path={request.url.path} | corr_id={correlation_id}"
        )

        return JSONResponse(
            status_code=status_code,
            content={
                "error_code": error_code,
                "message": msg,
                "detail": msg,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "correlation_id": correlation_id,
                "path": request.url.path,
            },
            headers={"X-Correlation-ID": correlation_id},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        correlation_id = request.headers.get("X-Correlation-ID") or f"err_{uuid4().hex[:10]}"
        errors = exc.errors()
        logger.info(f"Validation error on {request.url.path}: {errors}")

        return JSONResponse(
            status_code=422,
            content={
                "error_code": "REQUEST_VALIDATION_ERROR",
                "message": "Input validation failed",
                "detail": errors,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "correlation_id": correlation_id,
            },
            headers={"X-Correlation-ID": correlation_id},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        correlation_id = request.headers.get("X-Correlation-ID") or f"err_{uuid4().hex[:10]}"
        detail_msg = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error_code": f"HTTP_{exc.status_code}",
                "message": detail_msg,
                "detail": exc.detail,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "correlation_id": correlation_id,
            },
            headers=getattr(exc, "headers", None) or {"X-Correlation-ID": correlation_id},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        correlation_id = request.headers.get("X-Correlation-ID") or f"err_{uuid4().hex[:10]}"
        logger.exception(f"Unhandled 500 error on {request.url.path}: {str(exc)}")

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error_code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected internal server error occurred. Our engineering team has been alerted.",
                "detail": "Internal server error",
                "correlation_id": correlation_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            headers={"X-Correlation-ID": correlation_id},
        )
