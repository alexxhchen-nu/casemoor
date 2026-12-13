"""Differential tests: domain identifier detection and redaction vs recorded legacy output.

Task 6.11 (Requirements 10.2, 10.5), switched to Oracle_Fixtures in casemoor-rename
task 3.1 (Requirements 3.1, 3.2). The legacy outputs are recorded in
``tests/fixtures/oracle/redact-*.json``; nothing here imports the legacy package.
No intended differences, so no allowlist. Redaction and detection here are not
compliance claims.
"""

from __future__ import annotations

from collections import defaultdict

import pytest
from psychtool_next.domain import redact as new
from tests.next import oracle_fixtures as oracle
from tests.next.domain_corpus import IDENTIFIER_TEXTS, NAME_SETS

# Number of comparisons the differential tests made against legacy before the legacy
# package was retired (task 3.1). The recorded fixtures must never hold fewer.
RECORDED_CASE_FLOOR = {
    "redact-redact_text": 1281,
    "redact-find_identifiers": 1281,
    "redact-gate_pii": 1281,
    "redact-restore_text": 1281,
    "redact-redact_parts": 14,
    "redact-tables": 3,
    "redact-mask_for_egress": 1281,
    "redact-output_categories": 1281,
}


def _by_names(name: str) -> dict[tuple[str, ...], list[oracle.Case]]:
    grouped: dict[tuple[str, ...], list[oracle.Case]] = defaultdict(list)
    for case in oracle.load(name):
        grouped[case.input["names"]].append(case)
    return grouped


_REDACT = _by_names("redact-redact_text")
_FIND = _by_names("redact-find_identifiers")
_GATE = _by_names("redact-gate_pii")
_RESTORE = _by_names("redact-restore_text")
_PARTS = _by_names("redact-redact_parts")
_MASK = _by_names("redact-mask_for_egress")
_CATEGORIES = _by_names("redact-output_categories")


def test_recorded_case_counts_do_not_shrink() -> None:
    for name, floor in RECORDED_CASE_FLOOR.items():
        assert len(oracle.load(name)) >= floor, name


@pytest.mark.parametrize("names", NAME_SETS, ids=repr)
def test_redact_text_find_and_gate_match_legacy(names: tuple[str, ...]) -> None:
    assert len(_REDACT[names]) >= len(IDENTIFIER_TEXTS)
    for case in _REDACT[names]:
        text = case.input["text"]
        assert oracle.encode(new.redact_text(text, known_names=names)) == case.output
    for case in _FIND[names]:
        text = case.input["text"]
        assert oracle.encode(new.find_identifiers(text, known_names=names)) == case.output, text
    for case in _GATE[names]:
        text = case.input["text"]
        assert oracle.encode(new.gate_pii(text, known_names=names)) == case.output, text
    for case in _RESTORE[names]:
        got = new.restore_text(case.input["text"], case.input["token_map"])
        assert oracle.encode(got) == case.output, case.input["text"]


@pytest.mark.parametrize("names", NAME_SETS, ids=repr)
def test_redact_parts_shares_one_counter_like_legacy(names: tuple[str, ...]) -> None:
    cases = _PARTS[names]
    assert [len(c.input["parts"]) for c in cases] == [12, 0]
    for case in cases:
        assert oracle.encode(new.redact_parts(case.input["parts"], known_names=names)) == (
            case.output
        )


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
    tables = {
        "SAFE_HARBOR_18": new.SAFE_HARBOR_18,
        "IDENTIFIER_KINDS": new.IDENTIFIER_KINDS,
        "COMPILED": [(k, p.pattern, p.flags) for k, p in new._COMPILED],
    }
    cases = oracle.load("redact-tables")
    assert {c.input for c in cases} == set(tables)
    for case in cases:
        assert oracle.encode(tables[case.input]) == case.output, case.input


@pytest.mark.parametrize("names", NAME_SETS, ids=repr)
def test_egress_helpers_match_legacy_bridge(names: tuple[str, ...]) -> None:
    for case in _MASK[names]:
        text = case.input["text"]
        assert oracle.encode(new.mask_for_egress(text, names)) == case.output, text
    for case in _CATEGORIES[names]:
        text = case.input["text"]
        assert oracle.encode(new.output_categories(text, names)) == case.output, text


def test_mask_for_egress_reports_residual_for_pre_tokenised_text() -> None:
    masked, categories, residual = new.mask_for_egress("call 555-123-4567", ())
    assert "555" not in masked
    assert categories == ("telephone",)
    assert residual == ()
