"""Example tests for the endpoint policy (R4.8, R4.9)."""

from __future__ import annotations

import pytest

from psychtool_next.domain.profile_policy import (
    DEFAULT_PROFILE,
    DEFAULT_TRANSPORT,
    Allowed,
    ProfilePolicy,
    Rejected,
    is_local_endpoint,
)

VERTEX_URL = "https://us-central1-aiplatform.googleapis.com/v1/projects/p/locations/l"

LOCAL = [
    "http://localhost:8000/v1",
    "http://LOCALHOST/v1",
    "https://localhost",
    "http://127.0.0.1:11434/v1",
    "http://127.1.2.3/v1",
    "http://[::1]:8000/v1",
]

NOT_LOCAL = [
    "",
    "   ",
    "localhost",
    "http://localhost@evil.com/v1",
    "http://localhost:80@evil.com/v1",
    "http://evil.com\\@localhost/v1",
    "http://localhost.evil.com/v1",
    "http://localhost./v1",
    "http://127.0.0.1./v1",
    "http://2130706433/v1",
    "http://0x7f000001/v1",
    "http://0177.0.0.1/v1",
    "http://127.1/v1",
    "http://[::ffff:127.0.0.1]/v1",
    "http://[::1%25eth0]/v1",
    "http://[::1/v1",
    "http://localhost:notaport/v1",
    "http://localhost:99999/v1",
    "http://0.0.0.0/v1",
    "http://10.0.0.1/v1",
    "http://127.0.0.1\n.evil.com/v1",
    "ftp://localhost/v1",
    "file://localhost/etc",
    "//localhost/v1",
    "http:///v1",
    VERTEX_URL,
]


def test_defaults_are_fake() -> None:
    assert DEFAULT_PROFILE == "fake"
    assert DEFAULT_TRANSPORT == "fake"


@pytest.mark.parametrize("url", LOCAL)
def test_loopback_urls_are_local(url: str) -> None:
    assert is_local_endpoint(url)


@pytest.mark.parametrize("url", NOT_LOCAL)
def test_tricky_urls_are_not_local(url: str) -> None:
    assert not is_local_endpoint(url)


def test_non_string_is_not_local() -> None:
    assert not is_local_endpoint(None)  # type: ignore[arg-type]


@pytest.mark.parametrize("profile", ["fake", "vertex", "real"])
@pytest.mark.parametrize("transport", ["fake", "http", "vertex"])
@pytest.mark.parametrize("url", LOCAL)
def test_local_endpoint_allowed_everywhere(profile: str, transport: str, url: str) -> None:
    assert ProfilePolicy.check(profile, transport, url) == Allowed()


@pytest.mark.parametrize("transport", ["fake", "http", "vertex"])
@pytest.mark.parametrize("url", [VERTEX_URL, "http://evil.com/v1", "http://localhost@evil.com"])
def test_real_profile_rejects_non_local_on_every_transport(transport: str, url: str) -> None:
    result = ProfilePolicy.check("real", transport, url)
    assert isinstance(result, Rejected)
    assert result.reason == "real_profile_non_local_endpoint"


@pytest.mark.parametrize("profile", ["fake", "vertex"])
@pytest.mark.parametrize("url", [VERTEX_URL, "http://evil.com/v1", "http://localhost@evil.com"])
def test_synthetic_http_rejects_non_local(profile: str, url: str) -> None:
    result = ProfilePolicy.check(profile, "http", url)
    assert isinstance(result, Rejected)
    assert result.reason == "http_transport_non_local_endpoint"


@pytest.mark.parametrize("profile", ["fake", "vertex"])
def test_vertex_transport_allows_cloud_in_synthetic(profile: str) -> None:
    assert ProfilePolicy.check(profile, "vertex", VERTEX_URL) == Allowed()


def test_fake_transport_rejects_non_local() -> None:
    assert isinstance(ProfilePolicy.check("fake", "fake", VERTEX_URL), Rejected)


@pytest.mark.parametrize("url", NOT_LOCAL)
def test_real_rejects_every_non_local_variant(url: str) -> None:
    assert isinstance(ProfilePolicy.check("real", "vertex", url), Rejected)


@pytest.mark.parametrize("url", NOT_LOCAL)
def test_http_rejects_every_non_local_variant(url: str) -> None:
    assert isinstance(ProfilePolicy.check("fake", "http", url), Rejected)


def test_unknown_profile_or_transport_fails_closed() -> None:
    assert ProfilePolicy.check("prod", "vertex", VERTEX_URL) == Rejected("unknown_profile")
    assert ProfilePolicy.check("fake", "grpc", "http://localhost") == Rejected(
        "unknown_transport"
    )
    assert isinstance(ProfilePolicy.check("", "", ""), Rejected)
