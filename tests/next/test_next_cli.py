"""Example tests for the rebuilt CLI (R7.2, R7.3; R4.3, R4.8, R4.9, R4.10)."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest
from typer.testing import CliRunner

from psychtool_next.adapters.store import CaseStore, NewParagraph
from psychtool_next.domain.egress import EgressState
from psychtool_next.interfaces.cli import egress_flow
from psychtool_next.interfaces.cli.app import app
from psychtool_next.interfaces.cli.banner import COMMANDS, LOGO, render_banner
from psychtool_next.interfaces.cli.settings import load_settings

runner = CliRunner()
CASE = "case-a"
_ENV = (
    "PSYCHTOOL_PROFILE",
    "PSYCHTOOL_TRANSPORT",
    "PSYCHTOOL_BASE_URL",
    "PSYCHTOOL_DB_PATH",
    "PSYCHTOOL_MODEL",
    "NO_COLOR",
)


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in _ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PSYCHTOOL_DB_PATH", str(tmp_path / "cases.db"))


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


def _invoke(*args: str) -> tuple[int, str, str]:
    result = runner.invoke(app, list(args))
    return result.exit_code, result.stdout, result.stderr


def _hash(out: str) -> str:
    match = re.search(r"^hash: ([0-9a-f]{64})$", out, re.MULTILINE)
    assert match
    return match.group(1)


def _staged_state(db: Path, request_id: str) -> EgressState:
    with CaseStore(db) as store:
        record = store.get_staged(CASE, request_id)
        assert record is not None
        return record.state


# --- banner (R7.2) -------------------------------------------------------------------


def test_bare_invocation_shows_plain_banner_when_not_a_terminal() -> None:
    code, out, _ = _invoke()
    assert code == 0
    assert LOGO in out
    assert "psychtool v" in out
    assert "data_tier: synthetic" in out
    assert COMMANDS in out
    assert "\x1b[" not in out


def test_real_profile_banner_warns_and_uses_real_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PSYCHTOOL_PROFILE", "real")
    _, out, _ = _invoke()
    assert "data_tier: real" in out
    assert "网络调用已禁用" in out


def test_color_banner_has_ansi_and_plain_banner_has_none() -> None:
    assert "\x1b[" in render_banner("fake", use_color=True)
    assert "\x1b[" not in render_banner("fake", use_color=False)


def test_subcommand_output_has_no_banner() -> None:
    code, out, _ = _invoke("case", "list")
    assert code == 0
    assert "psychtool v" not in out
    assert LOGO not in out


def test_no_dash_flag_drops_the_dashboard_hint() -> None:
    _, with_hint, _ = _invoke()
    _, without_hint, _ = _invoke("--no-dash")
    assert "dash" in with_hint.splitlines()[-1]
    assert "打开仪表盘" not in without_hint


# --- settings and profile default (R4.10) -----------------------------------------------


def test_profile_and_transport_default_to_fake() -> None:
    settings = load_settings({})
    assert settings.profile == "fake"
    assert settings.transport == "fake"


def test_unknown_profile_and_transport_fall_back_to_fake() -> None:
    settings = load_settings({"PSYCHTOOL_PROFILE": "cloud", "PSYCHTOOL_TRANSPORT": "carrier"})
    assert (settings.profile, settings.transport) == ("fake", "fake")


# --- cases, claims, sections, fields ---------------------------------------------------


def test_case_create_and_list() -> None:
    code, out, _ = _invoke("case", "create", "case-b", "--name", "B", "--confirm-synthetic")
    assert code == 0
    assert "created case case-b" in out
    _, listing, _ = _invoke("case", "list")
    assert "case-b\tB\tsynthetic_confirmed=yes" in listing


def test_duplicate_case_is_a_fixed_error(db: Path) -> None:
    code, _, err = _invoke("case", "create", CASE)
    assert code == 1
    assert err.startswith("Error:")


def test_material_and_claim_listing_and_status(db: Path) -> None:
    _, materials, _ = _invoke("material", "list", CASE)
    assert "m1\tv1\tcase\tself\t2026-01-02\tInterview" in materials
    _, claims, _ = _invoke("claims", "list", CASE)
    assert claims.strip() == "c1\tpending\tSleep is hard."
    code, _, _ = _invoke("claims", "status", CASE, "c1", "verified")
    assert code == 0
    _, claims, _ = _invoke("claims", "list", CASE)
    assert claims.startswith("c1\tverified")
    code, _, err = _invoke("claims", "status", CASE, "c1", "bogus")
    assert code == 1
    assert "status must be one of" in err


def test_fields_set_and_list(db: Path) -> None:
    code, _, _ = _invoke("fields", "set", CASE, "--name", "Zed", "--name", "Amy")
    assert code == 0
    _, out, _ = _invoke("fields", "list", CASE)
    assert out.split() == ["Amy", "Zed"]


def test_section_save_show_list_and_review(db: Path, tmp_path: Path) -> None:
    text_file = tmp_path / "s.txt"
    text_file.write_text("Background text.", encoding="utf-8")
    code, out, _ = _invoke("section", "save", CASE, "background", "--file", str(text_file))
    assert code == 0
    assert "approved: no" in out
    _, shown, _ = _invoke("section", "show", CASE, "background")
    assert shown.strip() == "Background text."
    _, listing, _ = _invoke("section", "list", CASE)
    assert listing.strip() == "background\tsaved"
    _, summary, _ = _invoke("review", CASE)
    data = json.loads(summary)
    assert data["claims"] == {"pending": 1}
    assert data["sections"] == {"saved": 1}


def test_review_of_unknown_case_fails(db: Path) -> None:
    code, _, err = _invoke("review", "nope")
    assert code == 1
    assert "case does not exist" in err


# --- egress: three separate commands (R4.2-R4.7) --------------------------------------------


def _prepare(db: Path, request_id: str = "r1") -> str:
    code, out, err = _invoke(
        "egress",
        "prepare",
        CASE,
        request_id,
        "--claim-id",
        "c1",
        "--instructions",
        "Write one background paragraph.",
    )
    assert code == 0, err
    return out


def test_prepare_shows_exact_content_destination_sources_and_hash(db: Path) -> None:
    out = _prepare(db)
    assert "state: prepared" in out
    assert "destination: http://localhost/fake-transport" in out
    assert "sources: c1 v1" in out  # keyed by claim id, as on the server
    assert "[c1] source m1 v1" in out
    assert "Sleep is hard." in out
    with CaseStore(db) as store:
        record = store.get_staged(CASE, "r1")
        assert record is not None
        assert record.content_hash == _hash(out)
        assert record.state is EgressState.PREPARED
        assert store.get_section(CASE, "background") is None


def test_approve_does_not_send_and_send_is_one_shot(db: Path) -> None:
    digest = _hash(_prepare(db))
    code, out, _ = _invoke("egress", "approve", CASE, "r1", "--hash", digest, "--reviewer", "rev1")
    assert code == 0
    assert "not sent" in out
    assert _staged_state(db, "r1") is EgressState.APPROVED
    with CaseStore(db) as store:
        assert store.get_section(CASE, "background") is None

    code, out, _ = _invoke("egress", "send", CASE, "r1", "--section", "background")
    assert code == 0
    assert "state: sent" in out
    assert _staged_state(db, "r1") is EgressState.SENT
    with CaseStore(db) as store:
        section = store.get_section(CASE, "background")
        assert section is not None
        assert (section.saved, section.approval) == (False, False)
        assert section.claim_ids == ()

    code, _, err = _invoke("egress", "send", CASE, "r1", "--section", "background")
    assert code == 1
    assert "requires an approved request (state: sent)" in err


def test_send_before_approve_is_refused(db: Path) -> None:
    _prepare(db)
    code, _, err = _invoke("egress", "send", CASE, "r1", "--section", "background")
    assert code == 1
    assert "state: prepared" in err
    assert _staged_state(db, "r1") is EgressState.PREPARED


def test_wrong_hash_invalidates_the_request(db: Path) -> None:
    _prepare(db)
    code, _, err = _invoke(
        "egress", "approve", CASE, "r1", "--hash", "0" * 64, "--reviewer", "rev1"
    )
    assert code == 1
    assert "approval rejected" in err
    assert _staged_state(db, "r1") is EgressState.DRAFTED
    code, _, err = _invoke(
        "egress", "approve", CASE, "r1", "--hash", "0" * 64, "--reviewer", "rev1"
    )
    assert code == 1
    assert "requires a prepared request" in err


def test_reviewer_must_be_a_short_id(db: Path) -> None:
    digest = _hash(_prepare(db))
    code, _, err = _invoke(
        "egress", "approve", CASE, "r1", "--hash", digest, "--reviewer", "Dr. Real Name"
    )
    assert code == 1
    assert "reviewer must be a short id" in err
    assert _staged_state(db, "r1") is EgressState.PREPARED


def test_content_edited_after_approval_is_not_sent(db: Path) -> None:
    digest = _hash(_prepare(db))
    _invoke("egress", "approve", CASE, "r1", "--hash", digest, "--reviewer", "rev1")
    conn = sqlite3.connect(db)
    conn.execute("UPDATE staged_requests SET content = content || ' extra' WHERE id = 'r1'")
    conn.commit()
    conn.close()
    code, _, err = _invoke("egress", "send", CASE, "r1", "--section", "background")
    assert code == 1
    assert "does not match its hash" in err
    assert _staged_state(db, "r1") is EgressState.APPROVED
    with CaseStore(db) as store:
        assert store.get_section(CASE, "background") is None


def test_clinician_authored_section_is_refused_before_sending(db: Path) -> None:
    digest = _hash(_prepare(db))
    _invoke("egress", "approve", CASE, "r1", "--hash", digest, "--reviewer", "rev1")
    code, _, err = _invoke("egress", "send", CASE, "r1", "--section", "recommendations")
    assert code == 1
    assert "written by the clinician" in err
    assert _staged_state(db, "r1") is EgressState.APPROVED


def test_prepare_with_unknown_claim_is_refused(db: Path) -> None:
    code, _, err = _invoke(
        "egress", "prepare", CASE, "r1", "--claim-id", "zz", "--instructions", "x"
    )
    assert code == 1
    assert "does not exist" in err
    with CaseStore(db) as store:
        assert store.list_staged(CASE) == []


# --- profile policy before any transport (R4.8, R4.9) -----------------------------------------


@pytest.mark.parametrize(
    ("env", "reason"),
    [
        (
            {"PSYCHTOOL_TRANSPORT": "http", "PSYCHTOOL_BASE_URL": "https://example.com/v1"},
            "http_transport_non_local_endpoint",
        ),
        (
            {
                "PSYCHTOOL_PROFILE": "real",
                "PSYCHTOOL_TRANSPORT": "http",
                "PSYCHTOOL_BASE_URL": "https://example.com/v1",
            },
            "real_profile_non_local_endpoint",
        ),
        (
            {
                "PSYCHTOOL_PROFILE": "real",
                "PSYCHTOOL_TRANSPORT": "vertex",
                "PSYCHTOOL_BASE_URL": "https://vertex.example/v1",
            },
            "real_profile_non_local_endpoint",
        ),
        ({"PSYCHTOOL_TRANSPORT": "http"}, "http_transport_non_local_endpoint"),
    ],
)
def test_prepare_refuses_non_local_endpoints_before_staging(
    db: Path, monkeypatch: pytest.MonkeyPatch, env: dict[str, str], reason: str
) -> None:
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    code, _, err = _invoke(
        "egress", "prepare", CASE, "r1", "--claim-id", "c1", "--instructions", "x"
    )
    assert code == 1
    assert reason in err
    assert "example.com" not in err
    with CaseStore(db) as store:
        assert store.list_staged(CASE) == []


def test_local_http_is_allowed_by_policy_and_uses_the_http_transport(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PSYCHTOOL_TRANSPORT", "http")
    monkeypatch.setenv("PSYCHTOOL_BASE_URL", "http://127.0.0.1:11434/v1")
    calls: list[str] = []

    def post(self: object, url: str, **kwargs: object) -> bytes:
        calls.append(url)
        return b'{"choices": [{"message": {"content": "Synthetic reply."}}]}'

    monkeypatch.setattr("psychtool_next.adapters.transports.client.UrllibClient.post", post)
    digest = _hash(_prepare(db))
    _invoke("egress", "approve", CASE, "r1", "--hash", digest, "--reviewer", "rev1")
    code, _, _ = _invoke("egress", "send", CASE, "r1", "--section", "background")
    assert code == 0
    assert calls == ["http://127.0.0.1:11434/v1/chat/completions"]
    assert _staged_state(db, "r1") is EgressState.SENT


def test_send_rechecks_policy_when_the_profile_changes(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PSYCHTOOL_TRANSPORT", "http")
    monkeypatch.setenv("PSYCHTOOL_BASE_URL", "http://localhost:8000/v1")
    digest = _hash(_prepare(db))
    _invoke("egress", "approve", CASE, "r1", "--hash", digest, "--reviewer", "rev1")
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE staged_requests SET destination = 'https://example.com/v1' WHERE id = 'r1'"
    )
    conn.commit()
    conn.close()
    code, _, err = _invoke("egress", "send", CASE, "r1", "--section", "background")
    assert code == 1
    assert "http_transport_non_local_endpoint" in err
    assert _staged_state(db, "r1") is EgressState.APPROVED


# --- uncertain and blocked outcomes -------------------------------------------------------------


class _Failing:
    def send(self, destination: str, content: str) -> str:
        raise TimeoutError


class _Leaky:
    def send(self, destination: str, content: str) -> str:
        return "Contact me at someone@example.org"


def _approved(db: Path) -> None:
    digest = _hash(_prepare(db))
    code, _, _ = _invoke("egress", "approve", CASE, "r1", "--hash", digest, "--reviewer", "rev1")
    assert code == 0


def test_transport_failure_is_uncertain_and_cannot_be_resent(db: Path) -> None:
    _approved(db)
    with CaseStore(db) as store:
        result = egress_flow.send_request(
            store, load_settings(), CASE, "r1", "background", transport=_Failing()
        )
        assert result.state is EgressState.UNCERTAIN
        with pytest.raises(egress_flow.EgressRefused):
            egress_flow.send_request(store, load_settings(), CASE, "r1", "background")
        assert store.get_section(CASE, "background") is None


def test_output_with_an_identifier_is_blocked_and_withheld(db: Path) -> None:
    _approved(db)
    with CaseStore(db) as store:
        result = egress_flow.send_request(
            store, load_settings(), CASE, "r1", "background", transport=_Leaky()
        )
        assert result.state is EgressState.BLOCKED
        assert result.text is None
        assert result.blocked_categories == ("email",)
        assert store.get_section(CASE, "background") is None


# --- export: JSON workspaces only (R7.3) ----------------------------------------------------------


def _json_workspace(root: Path) -> Path:
    ws = root / "ws"
    (ws / "drafts").mkdir(parents=True)
    (ws / "meta.json").write_text(json.dumps({"case_id": CASE}), encoding="utf-8")
    draft = {
        "id": "d1",
        "case_id": CASE,
        "version": 1,
        "claim_ids": ["c1"],
        "text": "Draft body [c1]",
        "citations": [
            {
                "claim_id": "c1",
                "source_document_id": "doc-1",
                "source_version": 1,
                "source_passage_id": "p001",
                "statement": "Sleep is hard.",
            }
        ],
    }
    (ws / "drafts" / "d1.v1.json").write_text(json.dumps(draft), encoding="utf-8")
    return ws


def test_export_writes_draft_and_source_index_from_a_json_workspace(tmp_path: Path) -> None:
    ws = _json_workspace(tmp_path)
    out = tmp_path / "report.md"
    code, stdout, err = _invoke("export", str(ws), "--draft-id", "d1", "--out", str(out))
    assert code == 0, err
    assert "preview:" in stdout
    body = out.read_text(encoding="utf-8")
    assert body.startswith("Draft body [c1]")
    assert "## 来源索引" in body
    assert "- [c1] doc-1 v1 段落 p001：Sleep is hard." in body
    assert (ws / "exports.log").read_text(encoding="utf-8").count("\n") == 1


def test_export_refuses_a_directory_that_is_not_a_json_workspace(tmp_path: Path, db: Path) -> None:
    code, _, err = _invoke(
        "export", str(tmp_path), "--draft-id", "d1", "--out", str(tmp_path / "x.md")
    )
    assert code == 1
    assert "JSON workspaces only" in err
    code, _, err = _invoke("export", str(db), "--draft-id", "d1", "--out", str(tmp_path / "x.md"))
    assert code == 1
    assert not (tmp_path / "x.md").exists()


def test_export_rejects_a_draft_id_that_escapes_the_drafts_folder(tmp_path: Path) -> None:
    ws = _json_workspace(tmp_path)
    code, _, err = _invoke(
        "export", str(ws), "--draft-id", "../meta", "--out", str(tmp_path / "x.md")
    )
    assert code == 1
    assert "draft id must be" in err


def test_export_help_says_json_workspaces_only_and_not_web() -> None:
    _, out, _ = _invoke("export", "--help")
    flat = " ".join(out.split())
    assert "JSON workspaces only" in flat
    assert "web workbench has no export" in flat
