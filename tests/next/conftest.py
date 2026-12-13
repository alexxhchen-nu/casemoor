"""Session guard: the committed legacy-store fixtures must not change while tests run."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from tests.next.legacy_fixtures import fingerprint


@pytest.fixture(scope="session", autouse=True)
def _legacy_store_fixtures_unchanged() -> Iterator[None]:
    before = fingerprint()
    assert before, "no legacy-store fixtures found"
    yield
    assert fingerprint() == before, "a test modified a committed legacy-store fixture"
