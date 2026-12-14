"""ShopAssist Live FastAPI application."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.api.routes import ws as ws_routes
from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.database.session import dispose_engine, ping_database
from app.realtime.outbox_worker import run_outbox_worker
from app.services.maintenance import run_cleanup_worker

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = settings.max_upload_mb * 1024 * 1024 + 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    settings.validate_for_runtime()
    settings.ensure_runtime_dirs()
    try:
        await ping_database()
    except Exception as exc:  # noqa: BLE001
        logger.error("Database is not reachable at startup: %s", exc)
        raise

    stop = asyncio.Event()
    app.state.stop_event = stop
    tasks = [
        asyncio.create_task(run_outbox_worker(stop), name="outbox-worker"),
        asyncio.create_task(run_cleanup_worker(stop), name="cleanup-worker"),
    ]
    if settings.redis_url:
        from app.realtime.redis_bridge import start_redis_subscriber

        tasks.append(asyncio.create_task(start_redis_subscriber(stop), name="redis-subscriber"))
    logger.info("ShopAssist Live started in %s mode", settings.app_env)
    try:
        yield
    finally:
        stop.set()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await dispose_engine()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Ecommerce support chatbot with PostgreSQL-backed business answers and pgvector "
        "policy retrieval, plus authenticated realtime delivery updates. Demo data is synthetic."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

register_exception_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-CSRF-Token",
        "X-Request-ID",
        "Idempotency-Key",
    ],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()

    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_BODY_BYTES:
        return JSONResponse(
            status_code=413,
            content={
                "error": {"code": "payload_too_large", "message": "Request body is too large"},
                "request_id": request_id,
            },
        )

    response = await call_next(request)
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if request.url.path.startswith("/api") or request.url.path == "/docs":
        response.headers["Cache-Control"] = "no-store"
    if request.url.path == "/" or request.url.path.endswith(".html"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; connect-src 'self' ws: wss:; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        )
    logger.info(
        "request",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": duration_ms,
        },
    )
    return response


app.include_router(api_router)
app.include_router(ws_routes.router)


@app.get("/api", include_in_schema=False)
async def api_root() -> dict:
    return {
        "name": settings.app_name,
        "docs": "/docs",
        "websocket": "/ws/customer",
        "environment": settings.app_env,
    }


frontend = settings.frontend_path
if frontend.exists():
    app.mount("/", StaticFiles(directory=str(frontend), html=True), name="frontend")
else:  # pragma: no cover - packaging safety
    logger.warning("Frontend directory not found at %s", frontend)
