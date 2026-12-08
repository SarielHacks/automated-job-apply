"""FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import models  # noqa: F401  # register model metadata
from app.api.router import api_router
from app.services.scheduler_service import scheduler_service
from app.utils.logging_config import configure_logging

configure_logging()
logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    scheduler_service.start()
    try:
        yield
    finally:
        scheduler_service.shutdown(wait=False)


app = FastAPI(
    title="Job Assistant",
    version="0.2.0",
    description="Local-first job search and resume intelligence API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    if not isinstance(detail, str):
        detail = str(detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": detail,
            "error_code": f"http_{exc.status_code}",
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    logger.info("Request validation failed (%s issue(s))", len(exc.errors()))
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Request validation failed.",
            "error_code": "validation_error",
            "issues": [
                {"loc": list(item.get("loc", [])), "msg": item.get("msg"), "type": item.get("type")}
                for item in exc.errors()
            ],
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected server error occurred.",
            "error_code": "internal_error",
        },
    )
