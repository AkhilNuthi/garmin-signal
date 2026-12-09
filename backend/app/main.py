from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from . import auth, config, mcp_server, scheduler, settings_store
from .api import ROUTERS
from .database import init_db
from .llm.warmup import warm_up_in_background
from .observability import configure_logging, logger

configure_logging()

STATIC_DIR = Path(__file__).resolve().parent / "static"
MCP_MOUNTS = {"/mcp": mcp_server.MCPMount(mcp_server.build_mcp("live")),
              "/mcp-demo": mcp_server.MCPMount(mcp_server.build_mcp("demo"))}


class SPAStaticFiles(StaticFiles):
    """Serve the built frontend, falling back to index.html for client-side routes like /journal."""

    async def get_response(self, path: str, scope: Scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or path.startswith("api") or "." in Path(path).name:
                raise
            return await super().get_response("index.html", scope)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    auth.reset_password_if_requested()
    try:  # the ML worker reads its token from this file on the shared volume
        settings_store.write_ml_token_file()
    except OSError as exc:
        logger.warning("could not write the ML token file", extra={"error_type": type(exc).__name__})
    task = scheduler.start()
    warm_up_in_background()
    async with AsyncExitStack() as stack:
        for mount in MCP_MOUNTS.values():
            await stack.enter_async_context(mount.running())
        yield
    if task:
        task.cancel()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Garmin Signal API",
        version=config.APP_VERSION,
        description="Private, local-first Garmin analytics: journal, training, recovery and the step expedition.",
        lifespan=lifespan,
    )
    # Added first so it runs inside CORS (preflights and 401s still get CORS headers) and diagnostics.
    app.middleware("http")(auth.require_session)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_diagnostics(request: Request, call_next):
        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            route = getattr(request.scope.get("route"), "path", "/unmatched")
            logger.error("request failed", extra={"request_id": request_id, "method": request.method, "route": route, "status_code": 500,
                                                  "duration_ms": round((time.perf_counter() - started) * 1000, 2), "error_type": type(exc).__name__})
            raise
        # Log the route template, never the concrete path (it can contain activity IDs or dates).
        route = getattr(request.scope.get("route"), "path", "/unmatched")
        response.headers["X-Request-ID"] = request_id
        logger.info("request complete", extra={"request_id": request_id, "method": request.method, "route": route,
                                               "status_code": response.status_code, "duration_ms": round((time.perf_counter() - started) * 1000, 2)})
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Leave out the echoed input: it can hold NaN/Infinity, which JSON can't encode (a 422 would become a 500).
        detail = [{k: v for k, v in error.items() if k in ("type", "loc", "msg")} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": detail})

    for router in ROUTERS:
        app.include_router(router)
    for path, mount in MCP_MOUNTS.items():
        app.mount(path, mount)
    if STATIC_DIR.exists():
        app.mount("/", SPAStaticFiles(directory=STATIC_DIR, html=True), name="web")
    return app


app = create_app()
