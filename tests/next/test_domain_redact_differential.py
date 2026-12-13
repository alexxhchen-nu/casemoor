"""Differential tests: domain identifier detection and redaction vs legacy (task 6.11).

Requirements 10.2, 10.5, 4.1. No intended differences, so no allowlist. Redaction
and detection here are not compliance claims.
"""

from __future__ import annotations

import pytest
from psychtool_next.domain import redact as new
from tests.next.domain_corpus import IDENTIFIER_TEXTS, NAME_SETS, fixture_texts

_ALL_TEXTS = IDENTIFIER_TEXTS + fixture_texts()


@pytest.mark.parametrize("names", NAME_SETS, ids=repr)
def test_redact_text_find_and_gate_match_legacy(names: tuple[str, ...]) -> None:
    from psychtool.core.redact import find_identifiers, gate_pii, redact_text, restore_text

    for text in _ALL_TEXTS:
        old_text, old_map = redact_text(text, known_names=names)
        new_text, new_map = new.redact_text(text, known_names=names)
        assert (new_text, new_map) == (old_text, old_map)
        assert new.find_identifiers(text, known_names=names) == find_identifiers(
            text, known_names=names
        )
        assert new.gate_pii(text, known_names=names) == gate_pii(text, known_names=names)
        assert new.restore_text(new_text, new_map) == restore_text(old_text, old_map)


@pytest.mark.parametrize("names", NAME_SETS, ids=repr)
def test_redact_parts_shares_one_counter_like_legacy(names: tuple[str, ...]) -> None:
    from psychtool.core.redact import redact_parts

    parts = list(_ALL_TEXTS[:12])
    assert new.redact_parts(parts, known_names=names) == redact_parts(parts, known_names=names)
    assert new.redact_parts([], known_names=names) == redact_parts([], known_names=names)


def test_every_identifier_kind_is_detected_somewhere_in_the_corpus() -> None:
    found = {f["category"] for t in IDENTIFIER_TEXTS for f in new.find_identifiers(t)}
    found |= {f["category"] for f in new.find_identifiers("Maria", known_names=("Maria",))}
    expected = {
        "name",
        "email",
        "url",
        "ip_address",
        "ssn",
        "telephone",
        "fax",
        "vin",
        "date",
        "age_over_89",
        "zip",
        "medical_record_number",
        "health_plan_beneficiary_number",
        "account_number",
        "certificate_license_number",
        "device_identifier",
        "geographic_subdivision",
    }
    assert expected <= found


def test_redaction_removes_identifiers_and_round_trips() -> None:
    text = "Maria Lopez, SSN 123-45-6789, phone 555-123-4567, mail a@b.io."
    redacted, token_map = new.redact_text(text, known_names=("Maria Lopez",))
    for secret in ("Maria Lopez", "123-45-6789", "555-123-4567", "a@b.io"):
        assert secret not in redacted
    assert new.restore_text(redacted, token_map) == text
    assert new.find_identifiers(redacted) == []


def test_tables_match_legacy() -> None:
    from psychtool.core import redact as old

    assert new.SAFE_HARBOR_18 == old.SAFE_HARBOR_18
    assert new.IDENTIFIER_KINDS == old.IDENTIFIER_KINDS
    assert [(k, p.pattern, p.flags) for k, p in new._COMPILED] == [
        (k, p.pattern, p.flags) for k, p in old._COMPILED
    ]


@pytest.mark.parametrize("names", NAME_SETS, ids=repr)
def test_egress_helpers_match_legacy_bridge(names: tuple[str, ...]) -> None:
    from psychtool_next.adapters import legacy_core

    for text in _ALL_TEXTS:
        assert new.mask_for_egress(text, names) == legacy_core.mask_for_egress(text, names)
        assert new.output_categories(text, names) == legacy_core.output_categories(text, names)


def test_mask_for_egress_reports_residual_for_pre_tokenised_text() -> None:
    masked, categories, residual = new.mask_for_egress("call 555-123-4567", ())
    assert "555" not in masked
    assert categories == ("telephone",)
    assert residual == ()
