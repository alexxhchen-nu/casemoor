"""Transports: ``http`` (loopback) and ``vertex`` (ADR 0022) (R10.4, R4.8, R4.9).

Every test runs behind a socket guard: a real connect fails the test. Network
calls are made through a recording client, so the order of events (policy
check, then client, then request) can be asserted.
"""

from __future__ import annotations

import json
import socket
import sqlite3
import sys
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from psychtool_next.adapters.store import CaseStore, NewParagraph
from psychtool_next.adapters.transports import (
    ENV_VERTEX_ACCESS_TOKEN,
    FakeTransport,
    HttpTransport,
    TransportRefused,
    UnknownTransport,
    VertexTransport,
    build_transport,
    is_vertex_endpoint,
    preflight,
    vertex_openapi_base_url,
)
from psychtool_next.adapters.transports import client as client_module
from psychtool_next.adapters.transports import http as http_module
from psychtool_next.adapters.transports import vertex as vertex_module
from psychtool_next.domain.egress import (
    DeliveryUncertainError,
    EgressHashMismatchError,
    EgressState,
)
from psychtool_next.interfaces.cli import egress_flow as cli_flow
from psychtool_next.interfaces.cli.settings import Settings, load_settings
from psychtool_next.interfaces.server import ConfigError, ServerConfig, create_app, load_config

CASE = "case-a"
LOCAL = "http://127.0.0.1:11434/v1"
VERTEX_URL = vertex_openapi_base_url("proj-1", "us-central1")
TOKEN = "ya29.synthetic-token"  # noqa: S105 - synthetic test value
OK_REPLY = json.dumps({"choices": [{"message": {"content": "Synthetic model reply."}}]}).encode()
ENVELOPE = json.dumps({"model": "m", "messages": [{"role": "user", "content": "x"}]})
SESSION = "t" * 40


# --- socket guard ----------


@pytest.fixture(autouse=True)
def socket_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail on any real connect or name lookup.

    ``socket.socketpair`` on Windows connects a loopback pair for the asyncio
    loop that ``TestClient`` starts. That in-process call is the only exemption.
    """
    original_connect = socket.socket.connect

    def _blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a real network call was attempted")

    def guarded_connect(self: socket.socket, address: Any) -> Any:
        if sys._getframe(1).f_code.co_name in {"socketpair", "_fallback_socketpair"}:
            return original_connect(self, address)
        return _blocked()

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked)
    monkeypatch.delenv(ENV_VERTEX_ACCESS_TOKEN, raising=False)


def test_the_socket_guard_blocks_a_real_request() -> None:
    with pytest.raises(AssertionError, match="real network call"):
        urllib.request.urlopen(LOCAL, timeout=1)


# --- recording client ----------


class Recorder:
    """Records events and requests; stands in for the HTTP client."""

    def __init__(self) -> None:
        self.events: list[str] = []
        self.posts: list[dict[str, Any]] = []
        self.reply: bytes = OK_REPLY
        self.error: Exception | None = None

    def factory(self) -> Recorder:
        self.events.append("client_built")
        return self

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body: bytes,
        timeout: float,
        max_bytes: int,
    ) -> bytes:
        self.events.append("post")
        self.posts.append(
            {
                "url": url,
                "headers": dict(headers),
                "body": body,
                "timeout": timeout,
                "max_bytes": max_bytes,
            }
        )
        if self.error is not None:
            raise self.error
        return self.reply


@pytest.fixture
def rec() -> Recorder:
    return Recorder()


@pytest.fixture
def spy_policy(monkeypatch: pytest.MonkeyPatch, rec: Recorder) -> None:
    """Record every ``ProfilePolicy`` check in the same event list as the client."""
    for module in (http_module, vertex_module):
        real = module.check

        def spied(profile: str, transport: str, endpoint: str, _real: Any = real) -> Any:
            rec.events.append("policy")
            return _real(profile, transport, endpoint)

        monkeypatch.setattr(module, "check", spied)


def _vertex(rec: Recorder, profile: str = "vertex", token: str | None = TOKEN) -> VertexTransport:
    def provider() -> str:
        rec.events.append("token")
        if token is None:
            raise AssertionError("token provider must not be reached")
        return token

    return VertexTransport(profile=profile, token_provider=provider, client_factory=rec.factory)


# --- http transport ----------


def test_http_checks_policy_before_the_client_and_posts_the_content_unchanged(
    rec: Recorder, spy_policy: None
) -> None:
    transport = HttpTransport("local-key", profile="real", client_factory=rec.factory)
    assert transport.send(LOCAL, ENVELOPE) == "Synthetic model reply."
    assert rec.events == ["policy", "client_built", "post"]
    post = rec.posts[0]
    assert post["url"] == LOCAL + "/chat/completions"
    assert post["body"] == ENVELOPE.encode()
    assert post["headers"]["Authorization"] == "Bearer local-key"
    assert post["timeout"] == 120
    assert post["max_bytes"] == 1024 * 1024


@pytest.mark.parametrize("profile", ["fake", "vertex", "real"])
@pytest.mark.parametrize(
    "endpoint",
    ["https://example.com/v1", VERTEX_URL, "http://localhost.evil.test/v1", "http://[::2]/v1"],
)
def test_http_refuses_every_non_loopback_endpoint_in_every_profile(
    rec: Recorder, spy_policy: None, profile: str, endpoint: str
) -> None:
    transport = HttpTransport(profile=profile, client_factory=rec.factory)
    with pytest.raises(TransportRefused):
        transport.send(endpoint, ENVELOPE)
    assert rec.events == ["policy"]


def test_http_default_profile_is_the_strictest(rec: Recorder) -> None:
    with pytest.raises(TransportRefused) as refused:
        HttpTransport(client_factory=rec.factory).send("https://example.com/v1", ENVELOPE)
    assert refused.value.reason == "real_profile_non_local_endpoint"
    assert rec.events == []


def test_http_refuses_a_header_injecting_key(rec: Recorder) -> None:
    transport = HttpTransport("k\r\nX-Evil: 1", profile="fake", client_factory=rec.factory)
    with pytest.raises(TransportRefused):
        transport.send(LOCAL, ENVELOPE)
    assert rec.events == []


# --- vertex transport ----------


def test_vertex_checks_policy_before_token_client_and_request(
    rec: Recorder, spy_policy: None
) -> None:
    assert _vertex(rec).send(VERTEX_URL, ENVELOPE) == "Synthetic model reply."
    assert rec.events == ["policy", "token", "client_built", "post"]
    post = rec.posts[0]
    assert post["url"] == VERTEX_URL + "/chat/completions"
    assert post["body"] == ENVELOPE.encode()
    assert post["headers"]["Authorization"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize("endpoint", [VERTEX_URL, "https://example.com/v1", LOCAL])
def test_vertex_in_the_real_profile_makes_zero_calls(
    rec: Recorder, spy_policy: None, endpoint: str
) -> None:
    transport = _vertex(rec, profile="real", token=None)
    if endpoint == LOCAL:
        # A loopback endpoint passes policy, so the Vertex host check refuses it.
        with pytest.raises(TransportRefused) as refused:
            transport.send(endpoint, ENVELOPE)
        assert refused.value.reason == "not_a_vertex_endpoint"
        assert rec.events == ["policy"]
        return
    with pytest.raises(TransportRefused) as refused:
        transport.send(endpoint, ENVELOPE)
    assert refused.value.reason == "real_profile_non_local_endpoint"
    assert rec.events == ["policy"]
    assert rec.posts == []


@pytest.mark.parametrize(
    ("endpoint", "reason"),
    [
        ("https://example.com/v1", "not_a_vertex_endpoint"),
        ("https://generativelanguage.googleapis.com/v1beta/openai", "ai_studio_endpoint_forbidden"),
        ("https://aistudio.google.com/x", "ai_studio_endpoint_forbidden"),
        (VERTEX_URL.replace("https://", "http://"), "not_a_vertex_endpoint"),
        ("https://evil.test/v1beta/openai/", "ai_studio_endpoint_forbidden"),
        (VERTEX_URL.replace("https://", "https://user:pw@"), "not_a_vertex_endpoint"),
        (VERTEX_URL.replace("https://", "https://x.test@"), "not_a_vertex_endpoint"),
        ("https://aiplatform.googleapis.com.evil.test/v1", "not_a_vertex_endpoint"),
        ("", "not_a_vertex_endpoint"),
    ],
)
def test_vertex_refuses_ai_studio_and_non_vertex_endpoints(
    rec: Recorder, endpoint: str, reason: str
) -> None:
    with pytest.raises(TransportRefused) as refused:
        _vertex(rec, token=None).send(endpoint, ENVELOPE)
    assert refused.value.reason == reason
    assert rec.posts == []
    assert "client_built" not in rec.events


def test_vertex_without_a_token_fails_closed_and_never_probes_credentials(
    rec: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "does-not-exist.json")
    transport = VertexTransport(profile="vertex", client_factory=rec.factory)
    for value in (None, "", "   "):
        if value is None:
            monkeypatch.delenv(ENV_VERTEX_ACCESS_TOKEN, raising=False)
        else:
            monkeypatch.setenv(ENV_VERTEX_ACCESS_TOKEN, value)
        with pytest.raises(TransportRefused) as refused:
            transport.send(VERTEX_URL, ENVELOPE)
        assert refused.value.reason == "vertex_access_token_missing"
    assert rec.events == []
    assert not any(name.startswith(("google.auth", "google.oauth2")) for name in sys.modules)


@pytest.mark.parametrize("token", ["", "   "])
def test_vertex_fails_closed_when_an_injected_provider_returns_a_blank_token(
    rec: Recorder, token: str
) -> None:
    with pytest.raises(TransportRefused) as refused:
        _vertex(rec, token=token).send(VERTEX_URL, ENVELOPE)
    assert refused.value.reason == "vertex_access_token_missing"
    assert rec.events == ["token"]
    assert rec.posts == []


def test_vertex_reads_the_token_when_it_sends_and_keeps_it_out_of_repr(
    rec: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = VertexTransport(profile="vertex", client_factory=rec.factory)
    monkeypatch.setenv(ENV_VERTEX_ACCESS_TOKEN, TOKEN)
    transport.send(VERTEX_URL, ENVELOPE)
    assert rec.posts[0]["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in repr(transport)
    assert TOKEN not in str(vars(transport))


def test_vertex_refuses_a_token_that_could_inject_headers(rec: Recorder) -> None:
    with pytest.raises(TransportRefused):
        _vertex(rec, token="abc\r\nX-Evil: 1").send(VERTEX_URL, ENVELOPE)  # noqa: S106
    assert rec.posts == []


def test_vertex_url_helper_composes_regional_and_global_hosts() -> None:
    regional = vertex_openapi_base_url("proj-1", "europe-west4")
    assert regional.endswith("/v1/projects/proj-1/locations/europe-west4/endpoints/openapi")
    assert is_vertex_endpoint(regional)
    assert "://aiplatform." in vertex_openapi_base_url("proj-1", "global")
    for project, location in [("a/../b", "us-central1"), ("p", "us@evil.test"), ("", "x")]:
        with pytest.raises(TransportRefused):
            vertex_openapi_base_url(project, location)


# --- ambiguous results ----------


@pytest.mark.parametrize(
    "failure",
    [
        TimeoutError(),
        OSError("connection reset"),
        b"not json",
        json.dumps({"choices": []}).encode(),
        json.dumps({"choices": [{"message": {"content": 7}}]}).encode(),
        b"x" * (1024 * 1024 + 1),
    ],
)
def test_timeouts_and_unreadable_replies_are_uncertain_without_leaking(
    rec: Recorder, failure: Exception | bytes
) -> None:
    if isinstance(failure, Exception):
        rec.error = failure
    else:
        rec.reply = failure
    with pytest.raises(DeliveryUncertainError) as uncertain:
        _vertex(rec).send(VERTEX_URL, ENVELOPE)
    assert TOKEN not in str(uncertain.value)
    assert uncertain.value.__cause__ is None
    assert len(rec.posts) == 1  # no retry


def test_the_default_client_never_follows_a_redirect() -> None:
    handler = client_module._NoRedirect()
    request = urllib.request.Request(LOCAL)
    assert handler.redirect_request(request, None, 302, "Found", None, "http://x.test/") is None  # type: ignore[arg-type]


# --- selection ----------


def test_build_transport_selects_by_name_and_builds_nothing_else() -> None:
    assert isinstance(build_transport("fake", profile="fake"), FakeTransport)
    assert isinstance(build_transport("http", profile="fake"), HttpTransport)
    assert isinstance(build_transport("vertex", profile="vertex"), VertexTransport)
    with pytest.raises(UnknownTransport):
        build_transport("carrier-pigeon", profile="fake")


def test_preflight_ignores_a_transport_without_a_readiness_check() -> None:
    preflight(FakeTransport(), "http://localhost/fake-transport")


# --- egress integration (CLI path, real CaseStore) ----------


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "cases.db"
    with CaseStore(path) as store:
        store.create_case(CASE, "Case A", synthetic_confirmed_at="2026-01-01T00:00:00+00:00")
        store.add_material(
            CASE,
            id="m1",
            version=1,
            kind="case",
            text_hash="h",
            title="Interview",
            provider="self",
            date="2026-01-02",
            paragraphs=[NewParagraph(text="Sleep is hard.")],
        )
        store.add_claim(
            CASE, id="c1", material_id="m1", span=(0, 14), text="Sleep is hard.", status="pending"
        )
    return path


def _settings(db: Path, profile: str = "vertex", transport: str = "vertex") -> Settings:
    base = VERTEX_URL if transport == "vertex" else LOCAL
    return Settings(profile=profile, transport=transport, base_url=base, db_path=db)


def _approved(db: Path, settings: Settings, request_id: str = "r1") -> None:
    with CaseStore(db) as store:
        staged = cli_flow.prepare_request(store, settings, CASE, request_id, ["c1"], "Write it.")
        cli_flow.approve_request(store, CASE, request_id, staged.content_hash, "rev1")


def _state(db: Path, request_id: str = "r1") -> EgressState:
    with CaseStore(db) as store:
        record = store.get_staged(CASE, request_id)
        assert record is not None
        return record.state


def _send(db: Path, settings: Settings, transport: Any, request_id: str = "r1") -> Any:
    with CaseStore(db) as store:
        return cli_flow.send_request(
            store, settings, CASE, request_id, "background", transport=transport
        )


def test_vertex_send_reaches_sent_once_and_a_second_send_makes_no_call(
    db: Path, rec: Recorder, spy_policy: None
) -> None:
    settings = _settings(db)
    _approved(db, settings)
    rec.events.clear()
    result = _send(db, settings, _vertex(rec))
    assert result.state is EgressState.SENT
    assert result.text == "Synthetic model reply."
    # CLI policy gate and the transport's own check both ran before the client.
    assert rec.events.index("policy") < rec.events.index("client_built")
    assert len(rec.posts) == 1
    with pytest.raises(cli_flow.EgressRefused):
        _send(db, settings, _vertex(rec))
    assert len(rec.posts) == 1


def test_a_timeout_is_uncertain_and_is_never_resent(db: Path, rec: Recorder) -> None:
    settings = _settings(db)
    _approved(db, settings)
    rec.error = TimeoutError()
    assert _send(db, settings, _vertex(rec)).state is EgressState.UNCERTAIN
    assert _state(db) is EgressState.UNCERTAIN
    rec.error = None
    with pytest.raises(cli_flow.EgressRefused):
        _send(db, settings, _vertex(rec))
    assert len(rec.posts) == 1


def test_a_blocked_output_is_withheld_and_never_resent(db: Path, rec: Recorder) -> None:
    settings = _settings(db)
    _approved(db, settings)
    leaky = {"choices": [{"message": {"content": "Contact me at someone@example.org"}}]}
    rec.reply = json.dumps(leaky).encode()
    result = _send(db, settings, _vertex(rec))
    assert result.state is EgressState.BLOCKED
    assert result.text is None
    with pytest.raises(cli_flow.EgressRefused):
        _send(db, settings, _vertex(rec))
    assert len(rec.posts) == 1


def test_content_changed_after_approval_resets_to_drafted_with_zero_calls(
    db: Path, rec: Recorder
) -> None:
    settings = _settings(db)
    _approved(db, settings)
    with CaseStore(db) as store:
        conn = sqlite3.connect(db)
        conn.execute("UPDATE staged_requests SET content = 'changed' WHERE id = 'r1'")
        conn.commit()
        conn.close()
        flow = cli_flow._flow(store)
        with pytest.raises(EgressHashMismatchError):
            flow.send(
                CASE,
                "r1",
                transport=_vertex(rec),
                output_check=cli_flow.basic_output_check,
                transport_name="vertex",
            )
    assert rec.events == []
    assert _state(db) is EgressState.DRAFTED


def test_real_profile_refuses_every_transport_with_zero_calls(db: Path, rec: Recorder) -> None:
    for transport, endpoint in (("vertex", VERTEX_URL), ("http", "https://example.com/v1")):
        settings = Settings("real", transport, endpoint, db)
        with CaseStore(db) as store, pytest.raises(cli_flow.EgressRefused):
            cli_flow.prepare_request(store, settings, CASE, "rx", ["c1"], "x")
    with CaseStore(db) as store:
        assert store.list_staged(CASE) == []
    assert rec.events == []


def test_destination_swapped_to_remote_after_approval_is_refused_under_real(
    db: Path, rec: Recorder
) -> None:
    _approved(db, _settings(db, profile="vertex"))
    conn = sqlite3.connect(db)
    conn.execute("UPDATE staged_requests SET destination = ? WHERE id = 'r1'", (VERTEX_URL,))
    conn.commit()
    conn.close()
    with pytest.raises(cli_flow.EgressRefused, match="real_profile_non_local_endpoint"):
        _send(db, Settings("real", "vertex", VERTEX_URL, db), _vertex(rec, profile="real"))
    assert rec.events == []
    assert _state(db) is EgressState.APPROVED


def test_missing_token_refuses_before_the_claim_and_keeps_the_request_approved(
    db: Path, rec: Recorder
) -> None:
    settings = _settings(db)
    _approved(db, settings)
    transport = VertexTransport(profile="vertex", client_factory=rec.factory)
    with pytest.raises(cli_flow.EgressRefused, match="vertex_access_token_missing"):
        _send(db, settings, transport)
    assert rec.events == []
    assert _state(db) is EgressState.APPROVED


def test_cli_selects_the_new_transports(db: Path) -> None:
    assert isinstance(cli_flow.select_transport(_settings(db)), VertexTransport)
    assert isinstance(cli_flow.select_transport(_settings(db, "fake", "http")), HttpTransport)
    settings = load_settings(
        {
            "PSYCHTOOL_PROFILE": "vertex",
            "PSYCHTOOL_VERTEX_PROJECT": "proj-1",
            "PSYCHTOOL_VERTEX_LOCATION": "us-central1",
        }
    )
    assert settings.base_url == VERTEX_URL


# --- server wiring (vertex no longer returns 503) ----------


def _server_config(db: Path, **over: Any) -> ServerConfig:
    """``db`` is a path that does not exist yet (the server creates the case)."""
    base: dict[str, Any] = {
        "db_path": db,
        "profile": "vertex",
        "transport": "vertex",
        "base_url": VERTEX_URL,
        "model": "gemini-synthetic",
        "session_token": SESSION,
        "web_dist": None,
    }
    return ServerConfig(**(base | over))


def _server_approved(client: TestClient) -> dict[str, Any]:
    assert client.post("/api/workspaces", json={"case_id": CASE}).status_code == 201
    paste = {
        "material_id": "m1",
        "title": "Synthetic note",
        "provider": "synthetic author",
        "date": "2026-10-05",
        "synthetic_confirmed": True,
        "text": "Synthetic participant A reported poor sleep.",
    }
    assert client.post(f"/api/workspaces/{CASE}/materials/paste", json=paste).status_code == 200
    suggestion = client.get(
        f"/api/workspaces/{CASE}/materials/m1/suggestions",
        params={"provider_role": "self_report"},
    ).json()[0]
    claim = client.post(f"/api/workspaces/{CASE}/claims", json=suggestion).json()
    prepared = client.post(
        f"/api/workspaces/{CASE}/egress/prepare",
        json={
            "template_id": "intake-report",
            "template_version": 1,
            "section_id": "history",
            "claim_ids": [claim["id"]],
            "instructions": "Write the background section.",
            "purpose": "section_generation",
        },
    )
    assert prepared.status_code == 200, prepared.text
    body: dict[str, Any] = prepared.json()
    approve = client.post(
        f"/api/workspaces/{CASE}/egress/{body['request_id']}/approve",
        json={"content_hash": body["content_hash"], "reviewer": "reviewer-1"},
    )
    assert approve.status_code == 200, approve.text
    return body


@pytest.fixture
def patched_post(monkeypatch: pytest.MonkeyPatch, rec: Recorder) -> Recorder:
    """Route the built-in client's POST to the recorder; no socket is involved."""

    def post(self: Any, url: str, **kwargs: Any) -> bytes:
        return rec.post(url, **kwargs)

    monkeypatch.setattr(client_module.UrllibClient, "post", post)
    return rec


def _server_client(config: ServerConfig) -> TestClient:
    return TestClient(
        create_app(config),
        base_url="http://127.0.0.1",
        headers={"X-Psychtool-Token": SESSION},
    )


def _send_path(prepared: dict[str, Any]) -> str:
    return f"/api/workspaces/{CASE}/egress/{prepared['request_id']}/send"


def test_server_vertex_send_works_with_a_mocked_client(
    tmp_path: Path, patched_post: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_VERTEX_ACCESS_TOKEN, TOKEN)
    client = _server_client(_server_config(tmp_path / "server.db"))
    prepared = _server_approved(client)
    response = client.post(_send_path(prepared))
    assert response.status_code == 200, response.text
    assert response.json()["text"] == "Synthetic model reply."
    assert len(patched_post.posts) == 1
    assert patched_post.posts[0]["url"] == VERTEX_URL + "/chat/completions"
    assert client.post(_send_path(prepared)).status_code == 409
    assert len(patched_post.posts) == 1


def test_server_vertex_without_a_token_fails_closed_and_stays_approved(
    tmp_path: Path, patched_post: Recorder
) -> None:
    client = _server_client(_server_config(tmp_path / "server.db"))
    prepared = _server_approved(client)
    response = client.post(_send_path(prepared))
    assert response.status_code == 503
    assert response.json() == {"detail": "model transport unavailable"}
    assert patched_post.events == []
    status = client.get(f"/api/workspaces/{CASE}/egress/{prepared['request_id']}").json()
    assert status["status"] == "approved"


def test_server_refuses_a_non_vertex_url_for_the_vertex_transport(
    tmp_path: Path, patched_post: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_VERTEX_ACCESS_TOKEN, TOKEN)
    client = _server_client(
        _server_config(tmp_path / "server.db", base_url="https://example.com/v1")
    )
    prepared = _server_approved(client)
    assert client.post(_send_path(prepared)).status_code == 403
    assert patched_post.events == []


def test_server_timeout_is_a_502_and_never_resent(
    tmp_path: Path, patched_post: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_VERTEX_ACCESS_TOKEN, TOKEN)
    patched_post.error = TimeoutError()
    client = _server_client(_server_config(tmp_path / "server.db"))
    prepared = _server_approved(client)
    assert client.post(_send_path(prepared)).status_code == 502
    assert client.post(_send_path(prepared)).status_code == 409
    assert len(patched_post.posts) == 1


def test_server_real_profile_never_builds_a_vertex_server() -> None:
    with pytest.raises(ConfigError, match="real_profile_non_local_endpoint"):
        create_app(_server_config(Path("unused.db"), profile="real"))


def test_server_config_composes_the_vertex_url_from_project_and_location() -> None:
    config = load_config(
        {
            "PSYCHTOOL_PROFILE": "vertex",
            "PSYCHTOOL_VERTEX_PROJECT": "proj-1",
            "PSYCHTOOL_VERTEX_LOCATION": "us-central1",
        }
    )
    assert (config.transport, config.base_url) == ("vertex", VERTEX_URL)
    config.validate()
    with pytest.raises(ConfigError):
        load_config(
            {
                "PSYCHTOOL_PROFILE": "vertex",
                "PSYCHTOOL_VERTEX_PROJECT": "a/b",
                "PSYCHTOOL_VERTEX_LOCATION": "us-central1",
            }
        )


def test_a_token_is_never_part_of_the_config_or_its_repr() -> None:
    config = _server_config(Path("x.db"))
    assert not hasattr(config, "vertex_token")
    assert ENV_VERTEX_ACCESS_TOKEN.lower() not in repr(config).lower()
