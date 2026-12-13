"""Fixtures for the Parity_Suite. See tests/parity/README.md."""

from __future__ import annotations

import pytest

from tests.parity.harness import Harness, make_harness


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return make_harness(tmp_path, monkeypatch)


@pytest.fixture
def client(harness):
    return harness.new_client()
