"""BagFlow API application factory.

Wires routers, problem-envelope error handling, correlation IDs, and —
when BROKER_BACKEND=memory — the embedded consumer task so a single
process demonstrates the whole pipeline (spec 01, dev mode).
"""

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from bagflow.shared.config import get_settings
from bagflow.shared.errors import ApiError, problem_body

log = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from bagflow.shared.broker import init_broker
        from bagflow.shared.db import create_schema, init_engine
        from bagflow.shared.logging import configure_logging
        from bagflow.shared.payload_store import init_payload_store

        configure_logging(settings.log_level, service="api")
        init_engine(
            settings.database_url,
            in_memory_shared=":memory:" in settings.database_url,
        )
        if settings.auto_create_schema:
            await create_schema()
        init_payload_store(
            settings.payload_store,
            payload_dir=settings.payload_dir,
            s3_endpoint=settings.s3_endpoint,
            s3_bucket=settings.s3_bucket,
            s3_access_key=settings.s3_access_key,
            s3_secret_key=settings.s3_secret_key,
        )
        broker = init_broker(settings.broker_backend, settings.broker_bootstrap)

        tasks: list[asyncio.Task] = []
        if settings.embedded_consumer and settings.broker_backend == "memory":
            from bagflow.apps.consumer.main import run as run_consumer
            from bagflow.apps.worker.main import run as run_worker

            tasks.append(asyncio.create_task(run_consumer(broker)))
            tasks.append(asyncio.create_task(run_worker(broker)))
            log.info("embedded consumer + worker started (memory broker)")
        from bagflow.modules.system.sse import wire_broker

        tasks.append(await wire_broker(broker))
        yield
        for t in tasks:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass

    app = FastAPI(title="BagFlow API", version="0.1.0", lifespan=lifespan)

    from fastapi.middleware.cors import CORSMiddleware

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next):
        request.state.correlation_id = request.headers.get("X-Request-ID") or (
            f"req-{uuid.uuid4().hex[:12]}"
        )
        # Rate limits (09 §11): per-credential 300 req/min on user
        # endpoints (source ingest is exempt — it has its own
        # event-volume bucket), and a strict per-IP guard on login.
        if settings.rate_limit_enabled:
            from bagflow.shared.ratelimit import get_rate_limiter
            from bagflow.shared.security import hash_token

            path = request.url.path
            key: str | None = None
            limit = settings.rate_limit_user_per_minute
            if path == "/api/v1/auth/login":
                key = f"login:{request.client.host if request.client else '-'}"
                limit = settings.rate_limit_strict_per_minute
            elif auth := request.headers.get("Authorization"):
                if not path.startswith("/api/v1/integrations/events"):
                    key = f"cred:{hash_token(auth)}"
            if key:
                try:
                    get_rate_limiter().check_window(
                        key, limit=limit, window_s=60.0
                    )
                except ApiError as exc:
                    return JSONResponse(
                        status_code=exc.status,
                        content=problem_body(
                            exc.code, exc.message,
                            request.state.correlation_id, exc.details,
                        ),
                        headers={
                            "Retry-After": str(exc.details["retry_after_seconds"])
                        },
                    )
        import time

        from bagflow.shared import metrics

        t0 = time.perf_counter()
        response = await call_next(request)
        metrics.HTTP_REQUESTS.labels(
            request.method, f"{response.status_code // 100}xx"
        ).inc()
        metrics.HTTP_LATENCY.labels(request.method).observe(
            time.perf_counter() - t0
        )
        response.headers["X-Request-ID"] = request.state.correlation_id
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        headers = {}
        if exc.details.get("retry_after_seconds"):
            headers["Retry-After"] = str(exc.details["retry_after_seconds"])
        return JSONResponse(
            status_code=exc.status,
            content=problem_body(
                exc.code, exc.message, getattr(request.state, "correlation_id", "-"), exc.details
            ),
            headers=headers,
        )

    from bagflow.modules.analytics.routes import router as analytics_router
    from bagflow.modules.cases.routes import router as cases_router
    from bagflow.modules.flights.routes import router as flights_router
    from bagflow.modules.identity.auth import router as auth_router
    from bagflow.modules.ingestion.manual import router as manual_router
    from bagflow.modules.ingestion.routes import router as ingestion_router
    from bagflow.modules.journey.routes import router as journey_router
    from bagflow.modules.risk.routes import router as risk_router
    from bagflow.modules.system.admin import router as admin_router
    from bagflow.modules.system.sse import router as sse_router

    app.include_router(auth_router)
    app.include_router(ingestion_router)
    app.include_router(flights_router)
    app.include_router(journey_router)
    app.include_router(risk_router)
    app.include_router(cases_router)
    app.include_router(analytics_router)
    app.include_router(manual_router)
    app.include_router(admin_router)
    app.include_router(sse_router)

    @app.get("/health/live")
    async def live() -> dict:
        return {"status": "ok"}

    @app.get("/metrics")
    async def metrics_endpoint():
        """Prometheus scrape (doc 15). Ops surface — no auth."""
        from bagflow.shared.metrics import render

        body, ctype = render()
        from fastapi.responses import Response

        return Response(content=body, media_type=ctype)

    @app.get("/health/ready")
    async def ready() -> dict:
        from sqlalchemy import text

        from bagflow.shared.db import get_engine

        try:
            async with get_engine().connect() as conn:
                await conn.execute(text("SELECT 1"))
            return {"status": "ok"}
        except Exception as e:
            return JSONResponse(status_code=503, content={"status": "degraded", "detail": str(e)})

    return app


app = create_app()
