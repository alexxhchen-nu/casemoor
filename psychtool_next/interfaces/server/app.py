"""FastAPI application factory (task 7.1; R4.2, R5.5, R6.8).

``create_app(config)`` builds the local API on the v2 ``CaseStore``. The config is
validated first, so a profile, transport and endpoint that ``ProfilePolicy``
refuses never produces a running server. The config lives in ``app.state.config``
and is read on every request.

Security (ADR 0011): loopback Host check, per-start session token on ``/api/*``,
strict headers on every response including the fixed 500. Errors use fixed,
type-only bodies (ADR 0012): no upload content, exception text or secret reaches a
response or a log. There is deliberately no Export route.

When ``web2/dist`` holds a build, it is served as static files, and the SPA shell
is rendered per request with the session token injected and ``Cache-Control:
no-store``.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from psychtool_next import __version__
from psychtool_next.interfaces.server import routes_cases, routes_egress, routes_sections
from psychtool_next.interfaces.server.config import ServerConfig
from psychtool_next.interfaces.server.context import egress_flow, open_store
from psychtool_next.interfaces.server.security import (
    LocalSecurityASGI,
    inject_session_meta,
    new_session_token,
)

logger = logging.getLogger("psychtool")


def create_app(config: ServerConfig | None = None) -> FastAPI:
    """Build the app. Raises ``ConfigError`` when the configuration is refused."""
    config = config or ServerConfig()
    config.validate()
    config.db_path.parent.mkdir(parents=True, exist_ok=True)
    token = config.session_token or new_session_token()

    app = FastAPI(title="psychtool", version=__version__)
    app.state.config = config
    app.state.session_token = token

    # A request left in ``sending`` by a crash becomes ``uncertain`` before serving.
    with open_store(config) as store:
        egress_flow(store).recover_interrupted()

    _wrap_stack(app, token)

    @app.exception_handler(RequestValidationError)
    async def request_validation_error(request: Request, exc: Exception) -> JSONResponse:
        _ = request, exc
        return JSONResponse(status_code=400, content={"detail": "invalid request"})

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        """Catch-all (ADR 0012): a fixed body, and only the exception type is logged."""
        _ = request
        logger.error("unhandled error: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "internal error"})

    app.include_router(routes_cases.router)
    app.include_router(routes_sections.router)
    app.include_router(routes_egress.router)
    _mount_spa(app, config.web_dist, token)
    return app


def _wrap_stack(app: FastAPI, token: str) -> None:
    """Put the security wrapper outside Starlette's error middleware.

    ``add_middleware`` places user middleware inside ``ServerErrorMiddleware``, whose
    fixed 500 is sent through the original ``send`` and would miss the headers.
    """
    original_build = app.build_middleware_stack

    def build():  # type: ignore[no-untyped-def]
        return LocalSecurityASGI(original_build(), token)

    app.build_middleware_stack = build  # type: ignore[method-assign]


def _mount_spa(app: FastAPI, dist: Path | None, token: str) -> None:
    if dist is None or not (dist / "index.html").is_file():
        return
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    def index() -> HTMLResponse:
        shell = (dist / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(
            inject_session_meta(shell, token), headers={"Cache-Control": "no-store"}
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> Response:
        # Unknown API paths get a JSON 404, never the SPA shell.
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(dist.resolve()):
            if candidate.name == "index.html":
                return index()
            return FileResponse(candidate)
        return index()
