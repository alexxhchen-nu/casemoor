"""Per-request helpers: one store per request, bound to one case.

SQLite connections stay in the thread that opened them, so each route opens its
own ``CaseStore`` inside its (threadpool) call and closes it before returning.
The configuration is read from ``app.state.config`` on every request, so a test
or a future settings route can replace it without rebuilding the app.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException, Request

from psychtool_next.adapters.store import (
    CaseRecord,
    CaseStore,
    InvalidIdentifierError,
    StagedHistoryRecord,
)
from psychtool_next.application.egress_flow import EgressFlow
from psychtool_next.interfaces.server.config import ServerConfig

ACTOR = "clinician"


def config_of(request: Request) -> ServerConfig:
    config = request.app.state.config
    assert isinstance(config, ServerConfig)  # noqa: S101 - set by create_app
    return config


@contextmanager
def open_store(config: ServerConfig) -> Iterator[CaseStore]:
    store = CaseStore(config.db_path)
    try:
        yield store
    finally:
        store.close()


def egress_flow(store: CaseStore) -> EgressFlow:
    return EgressFlow(store, history=lambda **fields: StagedHistoryRecord(**fields))


def bound_case(store: CaseStore, case_id: str) -> CaseRecord:
    """The case, or 400 for a malformed id and 404 for an unknown one."""
    try:
        record = store.get_case(case_id)
    except InvalidIdentifierError:
        raise HTTPException(status_code=400, detail="invalid case id") from None
    if record is None:
        raise HTTPException(status_code=404, detail="case not found")
    return record
