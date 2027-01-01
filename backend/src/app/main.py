"""The HTTP API. Run with: python -m app.main"""

import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth import RateLimiter
from app.config import Settings, get_settings
from app.db import assert_safe_role, make_engine, transaction
from app.decisions import Decisions
from app.logs import log, request_id, setup_logging
from app.models import WorkerHeartbeat
from app.routes import router

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
}


class TooLarge(Exception):
    pass


class Edge:
    """Outermost layer: request id, one log line per request, security headers, and a body
    size limit that counts bytes as they arrive rather than trusting Content-Length."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rid = uuid.uuid4().hex
        token = request_id.set(rid)
        started = time.monotonic()
        status = 500
        responded = False
        seen = 0
        upload = scope["path"].endswith("/resumes") and scope["method"] == "POST"
        limit = self.settings.max_upload_bytes if upload else self.settings.max_json_bytes

        async def limited() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    raise TooLarge
            return message

        async def decorated(message: Message) -> None:
            nonlocal status, responded
            if message["type"] == "http.response.start":
                status, responded = message["status"], True
                headers = list(message["headers"])
                present = {name.lower() for name, _ in headers}
                for name, value in HEADERS.items():
                    if name.lower().encode() not in present:
                        headers.append((name.lower().encode(), value.encode()))
                headers.append((b"x-request-id", rid.encode()))
                message["headers"] = headers
            await send(message)

        try:
            declared = dict(scope["headers"]).get(b"content-length", b"0")
            if declared.isdigit() and int(declared) > limit:
                raise TooLarge
            await self.app(scope, limited, decorated)
        except TooLarge:
            if not responded:
                size = f"{limit // (1024 * 1024)} MB" if upload else f"{limit // 1024} KB"
                reply = JSONResponse({"detail": f"Too large. The limit is {size}."}, 413)
                await reply(scope, receive, decorated)
        finally:
            log.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status,
                    "ms": round((time.monotonic() - started) * 1000),
                },
            )
            request_id.reset(token)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    if not settings.database_url_app:
        raise SystemExit("DATABASE_URL_APP is required")
    engine = make_engine(settings.database_url_app, settings.db_pool_size)
    assert_safe_role(engine)
    decisions = Decisions(engine, settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        decisions.close()
        engine.dispose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.engine = engine
    app.state.decisions = decisions
    app.state.limiter = RateLimiter()
    app.include_router(router, prefix="/api")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        checks = {"database": False, "worker": False}
        try:
            with transaction(engine) as session:
                age = session.scalar(
                    select(func.extract("epoch", func.now() - func.max(WorkerHeartbeat.seen_at)))
                )
            checks = {"database": True, "worker": age is not None and age < 30}
        except SQLAlchemyError:
            log.warning("readiness check could not reach the database")
        return JSONResponse(checks, 200 if all(checks.values()) else 503)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        # Say which field is wrong, never echo the value: it can be personal data.
        fields = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "problem": e["msg"]}
            for e in error.errors()
        ]
        return JSONResponse({"detail": "Check the highlighted fields.", "fields": fields}, 422)

    @app.exception_handler(Exception)
    async def crashed(_: Request, error: Exception) -> JSONResponse:
        log.error("unhandled error", exc_info=error)
        return JSONResponse({"detail": "Something went wrong on our side. Try again."}, 500)

    app.add_middleware(Edge, settings=settings)
    return app


def main() -> None:
    setup_logging()
    settings = get_settings()
    uvicorn.run(
        create_app(settings),
        host=settings.api_host,
        port=settings.api_port,
        access_log=False,
        log_config=None,
        server_header=False,
        proxy_headers=False,
        timeout_graceful_shutdown=5,
    )


if __name__ == "__main__":
    main()
