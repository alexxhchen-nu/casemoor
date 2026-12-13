"""API tests for the New_System server (task 7.1; R4.2, R5.5, R6.8).

Example-based, through ``TestClient`` on a temp database. No socket is opened: the
model transport is a recorder. Synthetic data only.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from psychtool_next.adapters.store import CaseStore
from psychtool_next.domain.egress import EgressState
from psychtool_next.interfaces.server import ConfigError, ServerConfig, create_app, load_config
from psychtool_next.interfaces.server import main as server_main
from psychtool_next.interfaces.server.security import CSP

LOCAL = "http://127.0.0.1:11434/v1"
CASE = "case-a"
PHONE = "312-555-0142"
TOKEN = "t" * 40


class Recorder:
    """Records every call; replies with ``reply`` or raises ``error``."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.reply = "Synthetic model reply."
        self.error: Exception | None = None

    def send(self, destination: str, content: str) -> str:
        self.calls.append((destination, content))
        if self.error is not None:
            raise self.error
        return self.reply


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "next.db"


def _config(db: Path, recorder: Recorder, **over: Any) -> ServerConfig:
    base: dict[str, Any] = {
        "db_path": db,
        "profile": "real",
        "transport": "http",
        "base_url": LOCAL,
        "model": "local-model",
        "session_token": TOKEN,
        "web_dist": None,
        "transports": {"http": recorder},
    }
    return ServerConfig(**(base | over))


def _client(app: Any, **kwargs: Any) -> TestClient:
    return TestClient(
        app,
        base_url="http://127.0.0.1",
        headers={"X-Psychtool-Token": TOKEN},
        **kwargs,
    )


@pytest.fixture
def client(db: Path, recorder: Recorder) -> TestClient:
    return _client(create_app(_config(db, recorder)))


def _paste(client: TestClient, text: str | None = None) -> None:
    assert client.post("/api/workspaces", json={"case_id": CASE}).status_code == 201
    response = client.post(
        f"/api/workspaces/{CASE}/materials/paste",
        json={
            "material_id": "m1",
            "title": "Synthetic note",
            "provider": "synthetic author",
            "date": "2026-10-05",
            "synthetic_confirmed": True,
            "text": text or f"Synthetic participant A reported poor sleep. Call {PHONE}.",
        },
    )
    assert response.status_code == 200, response.text


def _claim(client: TestClient) -> dict[str, Any]:
    _paste(client)
    suggestions = client.get(
        f"/api/workspaces/{CASE}/materials/m1/suggestions",
        params={"provider_role": "self_report"},
    ).json()
    response = client.post(f"/api/workspaces/{CASE}/claims", json=suggestions[0])
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _prepare(client: TestClient) -> dict[str, Any]:
    claim = _claim(client)
    response = client.post(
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
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _path(prepared: dict[str, Any], tail: str = "") -> str:
    return f"/api/workspaces/{CASE}/egress/{prepared['request_id']}{tail}"


def _approve(client: TestClient, prepared: dict[str, Any]) -> Any:
    return client.post(
        _path(prepared, "/approve"),
        json={"content_hash": prepared["content_hash"], "reviewer": "reviewer-1"},
    )


def _status(client: TestClient, prepared: dict[str, Any]) -> str:
    return str(client.get(_path(prepared)).json()["status"])


# --- defaults and configuration (R4.8, R4.9) -----------------------------------------------


def test_default_config_is_the_offline_fake_profile() -> None:
    config = load_config({})
    assert (config.profile, config.transport, config.base_url) == ("fake", "fake", "")
    config.validate()


@pytest.mark.parametrize("transport", ["fake", "http", "vertex"])
def test_real_profile_refuses_a_non_local_endpoint_for_every_transport(
    db: Path, recorder: Recorder, transport: str
) -> None:
    with pytest.raises(ConfigError):
        create_app(_config(db, recorder, transport=transport, base_url="https://example.com/v1"))


def test_a_config_swapped_to_a_non_local_endpoint_is_refused_at_prepare(
    db: Path, recorder: Recorder
) -> None:
    app = create_app(_config(db, recorder))
    client = _client(app)
    claim = _claim(client)
    app.state.config = _config(db, recorder, base_url="https://example.com/v1")
    response = client.post(
        f"/api/workspaces/{CASE}/egress/prepare",
        json={
            "template_id": "intake-report",
            "template_version": 1,
            "section_id": "history",
            "claim_ids": [claim["id"]],
            "purpose": "section_generation",
        },
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "model network access forbidden"}
    assert recorder.calls == []


def test_a_config_swapped_to_a_refused_transport_is_refused_at_send(
    db: Path, recorder: Recorder
) -> None:
    app = create_app(_config(db, recorder))
    client = _client(app)
    prepared = _prepare(client)
    _approve(client, prepared)
    # Same endpoint, model and tier, so only the ProfilePolicy check can stop this send.
    app.state.config = _config(
        db, recorder, transport="carrier-pigeon", transports={"carrier-pigeon": recorder}
    )
    response = client.post(_path(prepared, "/send"))
    assert response.status_code == 403
    assert response.json() == {"detail": "model network access forbidden"}
    assert recorder.calls == []
    assert _status(client, prepared) == "approved"


def test_main_refuses_a_non_loopback_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PSYCHTOOL_HOST", "0.0.0.0")  # noqa: S104 - the refusal under test
    with pytest.raises(SystemExit) as exit_info:
        server_main.main()
    assert exit_info.value.code == 2


# --- security (ADR 0011, ADR 0012) --------------------------------------------------------------


def test_every_response_carries_the_security_headers(client: TestClient) -> None:
    response = client.get("/api/workspaces")
    csp = response.headers["content-security-policy"]
    assert csp == CSP
    for directive in (
        "script-src 'self'",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "style-src 'self' 'unsafe-inline'",
    ):
        assert directive in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_api_needs_the_session_token_and_a_loopback_host(db: Path, recorder: Recorder) -> None:
    app = create_app(_config(db, recorder))
    bare = TestClient(app, base_url="http://127.0.0.1")
    denied = bare.get("/api/workspaces")
    assert denied.status_code == 401
    assert denied.headers["content-security-policy"] == CSP
    assert bare.get("/api/health").status_code == 200
    rebinding = TestClient(
        app, base_url="http://evil.example", headers={"X-Psychtool-Token": TOKEN}
    )
    assert rebinding.get("/api/workspaces").status_code == 400


def test_unhandled_error_is_a_type_only_500_with_headers(db: Path, recorder: Recorder) -> None:
    app = create_app(_config(db, recorder))

    @app.get("/api/boom")
    def boom() -> None:
        raise RuntimeError("secret-marker-9137")

    response = _client(app, raise_server_exceptions=False).get("/api/boom")
    assert response.status_code == 500
    assert response.json() == {"detail": "internal error"}
    assert "secret-marker-9137" not in response.text
    assert response.headers["content-security-policy"] == CSP


def test_there_is_no_export_route(client: TestClient) -> None:
    paths = {getattr(route, "path", "") for route in client.app.routes}  # type: ignore[attr-defined]
    assert not [p for p in paths if "export" in p.lower()]
    assert client.get(f"/api/workspaces/{CASE}/export").status_code == 404


def test_built_web_app_is_served_with_the_session_token(db: Path, recorder: Recorder) -> None:
    dist = db.parent / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html><head></head><body>app</body></html>", "utf-8")
    web = TestClient(create_app(_config(db, recorder, web_dist=dist)), base_url="http://127.0.0.1")
    page = web.get("/some/route")
    assert page.status_code == 200
    assert f'content="{TOKEN}"' in page.text
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["content-security-policy"] == CSP
    assert web.get("/api/nope").status_code in {401, 404}


# --- uploads (R6.8) -------------------------------------------------------------------------------


def _upload(client: TestClient, filename: str, data: bytes) -> Any:
    return client.post(
        f"/api/workspaces/{CASE}/materials",
        data={"material_id": "m2", "title": "t", "provider": "p", "date": "2026-10-05"},
        files={"file": (filename, data, "application/octet-stream")},
    )


@pytest.mark.parametrize(
    ("filename", "data", "status", "reason"),
    [
        ("scan.pdf", b"%PDF-1.4", 400, "scan_not_supported"),
        ("notes.docx", b"ZEBRA-MARKER", 400, "unsupported_type"),
        ("bad.txt", b"\xff\xfe\x00ZEBRA-MARKER", 400, "not_utf8"),
        ("empty.txt", b"", 400, "empty"),
    ],
)
def test_rejected_uploads_have_fixed_type_only_bodies(
    client: TestClient, filename: str, data: bytes, status: int, reason: str
) -> None:
    _paste(client)
    response = _upload(client, filename, data)
    assert response.status_code == status
    assert set(response.json()) == {"detail", "reason"}
    assert response.json()["reason"] == reason
    assert "ZEBRA-MARKER" not in response.text
    assert [m["id"] for m in client.get(f"/api/workspaces/{CASE}/materials").json()] == ["m1"]


def test_upload_size_limit_is_ten_mebibytes(client: TestClient) -> None:
    _paste(client)
    limit = 10 * 1024 * 1024
    assert _upload(client, "big.txt", b"a" * (limit + 1)).status_code == 413
    assert _upload(client, "ok.md", b"a" * limit).status_code == 200


def test_markdown_upload_is_accepted(client: TestClient) -> None:
    _paste(client)
    response = _upload(client, "note.md", b"# Synthetic heading\n\nSynthetic paragraph.")
    assert response.status_code == 200
    assert response.json()["material"]["id"] == "m2"


# --- egress (R4.2-R4.7) -----------------------------------------------------------------------------


def test_prepare_returns_exact_redacted_payload_destination_versions_and_hash(
    client: TestClient, db: Path, recorder: Recorder
) -> None:
    prepared = _prepare(client)
    assert prepared["status"] == "prepared"
    assert prepared["provider_base_url"] == LOCAL
    assert PHONE not in prepared["preview"]
    assert "[[TELEPHONE_" in prepared["preview"]
    assert [(r["kind"], r["version"]) for r in prepared["source_refs"]] == [("claim", 1)]
    with CaseStore(db) as store:
        stored = store.get_staged(CASE, prepared["request_id"])
    assert stored is not None
    assert json.loads(stored.content)["messages"][0]["content"] == prepared["preview"]
    assert prepared["content_hash"] == hashlib.sha256(stored.content.encode()).hexdigest()
    assert stored.destination == LOCAL
    assert recorder.calls == []


def test_approve_is_separate_and_does_not_send(client: TestClient, recorder: Recorder) -> None:
    prepared = _prepare(client)
    assert client.post(_path(prepared, "/send")).status_code == 409
    approved = _approve(client, prepared)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert recorder.calls == []


def test_send_is_one_shot_and_delivers_the_previewed_payload(
    client: TestClient, recorder: Recorder
) -> None:
    prepared = _prepare(client)
    _approve(client, prepared)
    sent = client.post(_path(prepared, "/send"))
    assert sent.status_code == 200
    assert sent.json()["text"] == "Synthetic model reply."
    assert [json.loads(c[1]) for c in recorder.calls] == [
        {"model": "local-model", "messages": [{"role": "user", "content": prepared["preview"]}]}
    ]
    assert recorder.calls[0][0] == LOCAL
    assert client.post(_path(prepared, "/send")).status_code == 409
    assert len(recorder.calls) == 1


def test_wrong_hash_invalidates_and_blocks_send(client: TestClient, recorder: Recorder) -> None:
    prepared = _prepare(client)
    response = client.post(
        _path(prepared, "/approve"), json={"content_hash": "0" * 64, "reviewer": "reviewer-1"}
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "egress approval rejected"}
    assert _status(client, prepared) == "invalidated"
    assert client.post(_path(prepared, "/send")).status_code == 409
    assert recorder.calls == []


def test_send_recomputes_the_hash_and_refuses_edited_content(
    client: TestClient, db: Path, recorder: Recorder
) -> None:
    prepared = _prepare(client)
    _approve(client, prepared)
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE staged_requests SET content = content || ' ' WHERE id = ?",
        (prepared["request_id"],),
    )
    conn.commit()
    conn.close()
    assert client.post(_path(prepared, "/send")).status_code == 409
    assert recorder.calls == []
    assert _status(client, prepared) == "invalidated"


def test_send_of_content_that_is_no_longer_json_invalidates_without_a_500(
    client: TestClient, db: Path, recorder: Recorder
) -> None:
    prepared = _prepare(client)
    _approve(client, prepared)
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE staged_requests SET content = 'not json' WHERE id = ?", (prepared["request_id"],)
    )
    conn.commit()
    conn.close()
    response = client.post(_path(prepared, "/send"))
    assert response.status_code == 409
    assert response.json() == {"detail": "egress request state conflict"}
    assert "not json" not in response.text
    assert recorder.calls == []
    conn = sqlite3.connect(db)
    state = conn.execute(
        "SELECT state FROM staged_requests WHERE id = ?", (prepared["request_id"],)
    ).fetchone()[0]
    conn.close()
    assert state == "drafted"


def test_transport_failure_is_uncertain_and_refuses_resend(
    client: TestClient, recorder: Recorder
) -> None:
    recorder.error = TimeoutError("provider timeout")
    prepared = _prepare(client)
    _approve(client, prepared)
    failed = client.post(_path(prepared, "/send"))
    assert failed.status_code == 502
    assert failed.json() == {"detail": "model request failed"}
    assert _status(client, prepared) == "send_interrupted"
    assert client.post(_path(prepared, "/send")).status_code == 409
    assert len(recorder.calls) == 1


def test_blocked_output_is_withheld_and_refuses_resend(
    client: TestClient, recorder: Recorder
) -> None:
    recorder.reply = "Reach the client at person@example.com or 312-555-9999."
    prepared = _prepare(client)
    _approve(client, prepared)
    response = client.post(_path(prepared, "/send"))
    assert response.status_code == 422
    assert response.json() == {"detail": "model output blocked"}
    assert "person@example.com" not in response.text
    assert _status(client, prepared) == "blocked"
    assert client.post(_path(prepared, "/send")).status_code == 409
    assert len(recorder.calls) == 1


def test_startup_moves_an_interrupted_send_to_uncertain(
    client: TestClient, db: Path, recorder: Recorder
) -> None:
    prepared = _prepare(client)
    _approve(client, prepared)
    with CaseStore(db) as store:
        store.set_staged_state(CASE, prepared["request_id"], EgressState.SENDING)
    restarted = _client(create_app(_config(db, recorder)))
    assert _status(restarted, prepared) == "send_interrupted"
    assert restarted.post(_path(prepared, "/send")).status_code == 409
    assert recorder.calls == []


def test_egress_error_bodies_do_not_echo_input(client: TestClient) -> None:
    prepared = _prepare(client)
    bad = client.post(
        _path(prepared, "/approve"),
        json={"content_hash": prepared["content_hash"], "synthetic_auto_reason": "marker-xyz"},
    )
    assert bad.status_code == 400
    for secret in ("marker-xyz", PHONE, prepared["preview"]):
        assert secret not in bad.text
