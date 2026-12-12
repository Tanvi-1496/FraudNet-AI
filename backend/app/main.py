"""FastAPI application entry point."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.db import SessionLocal
from app.engine import engine
from app.routers import accounts, alerts, auth, cases, dashboard, graph, models_lab, rings, system, transactions

settings = get_settings()
logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("fraudnet.api")


def _load_engine() -> None:
    try:
        with SessionLocal() as db:
            engine.load(db)
    except FileNotFoundError:
        log.error("Model artifacts missing - run `python -m app.cli bootstrap` first")
    except Exception:  # pragma: no cover - logged for operators
        log.exception("Engine failed to load")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.load_engine_on_startup:
        threading.Thread(target=_load_engine, daemon=True).start()  # API answers /health while models load
    yield


app = FastAPI(
    title="FraudNet AI API",
    version="1.0.0",
    description="Explainable fraud-ring detection on transaction graphs. All bundled data is **synthetic**.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("X-Request-ID", uuid.uuid4().hex[:12])
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api"):
        log.info("%s %s %s %.0fms rid=%s", request.method, request.url.path, response.status_code, ms, rid)
    return response


def _error(status_code: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": {"code": code, "message": message, "details": details}})


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    codes = {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        413: "payload_too_large",
        422: "validation_error",
        503: "unavailable",
    }
    return JSONResponse(
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
        content={"error": {"code": codes.get(exc.status_code, "error"), "message": str(exc.detail), "details": None}},
    )


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    details = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return _error(422, "validation_error", "Request validation failed", details)


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):  # pragma: no cover
    log.exception("Unhandled error")
    return _error(500, "internal_error", "An unexpected error occurred")


for r in (auth, dashboard, transactions, accounts, graph, rings, models_lab, alerts, cases, system):
    app.include_router(r.router)
