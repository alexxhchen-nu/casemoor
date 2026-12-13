"""Entry point: ``python -m casemoor.interfaces.server.main``.

Binds a loopback address only (ADR 0011): any other ``CASEMOOR_HOST`` refuses to
start. An unknown profile or transport, or an endpoint the profile policy refuses,
also refuses to start. The session token is never printed.

uvicorn logs the traceback of an exception that escapes the app, and that text can
quote request data. ``main`` therefore runs uvicorn with a filter that reduces such
records to the exception type name (ADR 0012).

The ``casemoor-server`` console script points here (cutover, task 10.1). The
legacy server and its console script were removed in casemoor-rename task 3.3.
"""

from __future__ import annotations

import copy
import logging
import os
import sys
from typing import Any

import uvicorn

from casemoor.adapters.store.location import announce_previous_store
from casemoor.config_env import warn_old_env
from casemoor.interfaces.server.app import create_app
from casemoor.interfaces.server.config import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    LOOPBACK_HOSTS,
    ConfigError,
    load_config,
)

MIN_PORT = 1
MAX_PORT = 65535


class TypeOnlyErrorFilter(logging.Filter):
    """Reduce a record that carries a traceback to the exception class name."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info:
            exc_type = record.exc_info[0]
            record.msg = f"unhandled error: {getattr(exc_type, '__name__', 'unknown')}"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
        return True


def _log_config() -> dict[str, Any]:
    config = copy.deepcopy(uvicorn.config.LOGGING_CONFIG)
    config.setdefault("filters", {})["type_only_errors"] = {
        "()": "casemoor.interfaces.server.main.TypeOnlyErrorFilter"
    }
    handlers = config.get("handlers", {})
    loggers = config.get("loggers", {})
    parts = ["uvicorn", "error"]
    names: list[str] = []
    while parts:
        names = list(loggers.get(".".join(parts), {}).get("handlers", []))
        if names:
            break
        parts.pop()
    for name in names:
        if name in handlers:
            handlers[name].setdefault("filters", []).append("type_only_errors")
    return config


def _refuse(message: str) -> SystemExit:
    print(f"refusing to start: {message}", file=sys.stderr)
    return SystemExit(2)


def main() -> None:
    warn_old_env()
    announce_previous_store()
    host = os.environ.get("CASEMOOR_HOST", DEFAULT_HOST)
    if host not in LOOPBACK_HOSTS:
        raise _refuse("CASEMOOR_HOST is not a loopback address; the API binds loopback only")
    try:
        port = int(os.environ.get("CASEMOOR_PORT", str(DEFAULT_PORT)))
    except ValueError:
        raise _refuse("CASEMOOR_PORT is not a port") from None
    if not MIN_PORT <= port <= MAX_PORT:
        raise _refuse("CASEMOOR_PORT is out of range")
    try:
        app = create_app(load_config())
    except ConfigError as error:
        raise _refuse(f"configuration refused ({error.reason})") from None
    uvicorn.run(app, host=host, port=port, log_config=_log_config())


if __name__ == "__main__":
    main()
