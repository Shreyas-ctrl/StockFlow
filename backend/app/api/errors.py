"""Uniform exception handling for the API.

Every error leaves the service as the same envelope shape so clients have one code
path. Domain errors keep their declared HTTP status; unexpected errors become 500
with the details hidden from the client (but logged).
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import DomainError
from app.core.logging import request_id_ctx

logger = logging.getLogger("app.api.errors")


def _envelope(
    *, code: str, message: str, status: int, details: list[dict[str, Any]] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
                "request_id": request_id_ctx.get(),
            }
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return _envelope(
            code=exc.code,
            message=exc.message,
            status=exc.http_status,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(part) for part in error.get("loc", [])),
                "message": error.get("msg", "invalid value"),
                "type": error.get("type"),
            }
            for error in exc.errors()
        ]
        return _envelope(
            code="validation_error",
            message="Request validation failed",
            status=422,
            details=details,
        )

    @app.exception_handler(IntegrityError)
    async def _integrity_error(_: Request, exc: IntegrityError) -> JSONResponse:
        logger.warning("database integrity error: %s", exc.orig)
        return _envelope(
            code="conflict",
            message="The request conflicts with existing data",
            status=409,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        return _envelope(code=code, message=str(exc.detail), status=exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error: %s", exc)
        return _envelope(
            code="internal_error",
            message="An unexpected error occurred",
            status=500,
        )
