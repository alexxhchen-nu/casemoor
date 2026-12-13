"""Differential tests: domain report template loading vs recorded legacy output (task 6.11).

Requirements 10.2, 10.5; switched to Oracle_Fixtures in casemoor-rename task 3.1
(Requirements 3.1, 3.2). The legacy outputs are in ``tests/fixtures/oracle/templates-*.json``
and nothing here imports the legacy package. The only intended difference is ALLOWLIST
below: strict manifest types (a narrow fail-closed tightening, Requirement 10.5).
Everything else must match the recorded legacy loader.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from psychtool_next.adapters import report_template_files as files
from psychtool_next.domain import report_templates as new
from tests.next import oracle_fixtures as oracle

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "templates"

# Intended differences (Requirement 10.5): the legacy pydantic model coerced
# these wrong-typed manifest values, the rebuilt parser rejects them.
ALLOWLIST = {"required_as_string", "version_as_numeric_string"}


def _copy_templates(tmp_path: Path) -> Path:
    target = tmp_path / "templates"
    shutil.copytree(TEMPLATES, target)
    return target


def _edit(directory: Path, mutate: Any) -> None:
    path = directory / "intake-report.template.json"
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    mutate(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def _outcome(call: Any, *, message: bool = True) -> Any:
    """Encoded result of ``call`` or an ``$error`` record (KeyError, ValueError, IndexError)."""
    return oracle.outcome(call, message=message)


# Number of comparisons the differential tests made against legacy before the legacy
# package was retired (task 3.1). The recorded fixtures must never hold fewer.
RECORDED_CASE_FLOOR = {
    "templates-load_template_real": 1,
    "templates-list_templates": 1,
    "templates-load_template_unknown": 3,
    "templates-manifest_mutations": 16,
    "templates-manifest_error_messages": 5,
    "templates-missing_companion_file": 2,
    "templates-invalid_manifest_json": 3,
}


def test_recorded_case_counts_do_not_shrink() -> None:
    for name, floor in RECORDED_CASE_FLOOR.items():
        assert len(oracle.load(name)) >= floor, name


def test_real_template_matches_legacy_field_for_field() -> None:
    (case,) = oracle.load("templates-load_template_real")
    got = files.load_template(case.input)
    view = {
        "manifest": new.manifest_as_dict(got),
        "files": (got.source_snapshot, got.markdown_file),
        "section_ids": [s.id for s in got.sections],
        "clinician_authored": [new.is_clinician_authored_section(s) for s in got.sections],
        "review_gates": [s.review_gate for s in got.sections],
    }
    assert oracle.encode(view) == case.output


def test_list_templates_matches_legacy() -> None:
    (case,) = oracle.load("templates-list_templates")
    assert oracle.encode([new.manifest_as_dict(t) for t in files.list_templates()]) == case.output


def test_manifest_omits_local_file_names() -> None:
    public = new.manifest_as_dict(files.load_template("intake-report"))
    assert "source_snapshot" not in public
    assert "markdown_file" not in public


_UNKNOWN = oracle.load("templates-load_template_unknown")


@pytest.mark.parametrize("template_id", [c.input for c in _UNKNOWN])
def test_unknown_template_raises_key_error_like_legacy(template_id: str) -> None:
    expected = {c.input: c.output for c in _UNKNOWN}[template_id]
    got = _outcome(lambda: files.load_template(template_id))
    assert got == expected
    assert got["$error"] == "KeyError"


def _dup_sections(data: dict[str, Any]) -> None:
    data["sections"][1]["id"] = data["sections"][0]["id"]


def _dup_fields(data: dict[str, Any]) -> None:
    data["fields"][1]["id"] = data["fields"][0]["id"]


def _bad_section_id(data: dict[str, Any]) -> None:
    data["sections"][0]["id"] = "Bad-Id"


def _bad_content_type(data: dict[str, Any]) -> None:
    data["sections"][0]["content_types"] = ["mystery"]


def _bad_gate(data: dict[str, Any]) -> None:
    data["sections"][0]["review_gate"] = "nobody"


def _bad_level(data: dict[str, Any]) -> None:
    data["sections"][0]["level"] = 4


def _bad_version(data: dict[str, Any]) -> None:
    data["version"] = 0


def _bad_template_id(data: dict[str, Any]) -> None:
    data["template_id"] = "Bad Id"


def _missing_title(data: dict[str, Any]) -> None:
    del data["title"]


def _extra_key_ignored(data: dict[str, Any]) -> None:
    data["extra"] = {"anything": 1}
    data["sections"][0]["note"] = "ignored"


def _default_level_and_gate(data: dict[str, Any]) -> None:
    data["sections"][0].pop("level", None)
    data["sections"][0].pop("review_gate", None)
    data["sections"][0].pop("allowed_sources", None)


def _undeclared_field(data: dict[str, Any]) -> None:
    data["fields"].pop()


def _unused_field(data: dict[str, Any]) -> None:
    data["fields"].append({"id": "extra_field", "label": "Extra"})


def _missing_marker(data: dict[str, Any]) -> None:
    data["sections"].append({"id": "no_marker", "title": "X", "content_types": ["fixed_text"]})


def _required_as_string(data: dict[str, Any]) -> None:
    data["fields"][0]["required"] = "true"


def _version_as_numeric_string(data: dict[str, Any]) -> None:
    data["version"] = "2"


_MUTATIONS = {
    "duplicate_section_ids": _dup_sections,
    "duplicate_field_ids": _dup_fields,
    "bad_section_id": _bad_section_id,
    "bad_content_type": _bad_content_type,
    "bad_review_gate": _bad_gate,
    "bad_level": _bad_level,
    "bad_version": _bad_version,
    "bad_template_id": _bad_template_id,
    "missing_title": _missing_title,
    "extra_keys_ignored": _extra_key_ignored,
    "defaults_applied": _default_level_and_gate,
    "undeclared_placeholder": _undeclared_field,
    "unused_field": _unused_field,
    "missing_section_marker": _missing_marker,
    "required_as_string": _required_as_string,
    "version_as_numeric_string": _version_as_numeric_string,
}


_MUTATION_OUTCOMES = {c.input: c.output for c in oracle.load("templates-manifest_mutations")}


@pytest.mark.parametrize("name", sorted(_MUTATIONS))
def test_manifest_mutations_match_legacy(name: str, tmp_path: Path) -> None:
    old = _MUTATION_OUTCOMES[name]
    directory = _copy_templates(tmp_path)
    _edit(directory, _MUTATIONS[name])
    try:
        template = files.load_template("intake-report", templates_dir=directory)
    except ValueError:
        got: Any = {"result": "error", "kind": "ValueError"}
    else:
        got = {"result": "ok", "manifest": oracle.encode(new.manifest_as_dict(template))}
    if name in ALLOWLIST:
        assert old["result"] == "ok", "allowlisted case must still be accepted by legacy"
        assert got["kind"] == "ValueError", "the rebuilt parser must reject it (Requirement 10.5)"
        return
    assert got == old


@pytest.mark.parametrize(
    ("name", "fragment"),
    [
        ("duplicate_section_ids", "template section ids must be unique"),
        ("duplicate_field_ids", "template field ids must be unique"),
        ("undeclared_placeholder", "undeclared placeholders: ['methods_used']"),
        ("unused_field", "declared fields not used by markdown: ['extra_field']"),
        ("missing_section_marker", "missing section marker: no_marker"),
    ],
)
def test_error_messages_keep_the_legacy_wording(name: str, fragment: str, tmp_path: Path) -> None:
    recorded = {c.input: c.output for c in oracle.load("templates-manifest_error_messages")}[name]
    directory = _copy_templates(tmp_path)
    _edit(directory, _MUTATIONS[name])
    for outcome in (
        recorded,
        _outcome(lambda: files.load_template("intake-report", templates_dir=directory)),
    ):
        assert outcome["$error"] == "ValueError"
        assert fragment in outcome["message"]


@pytest.mark.parametrize("missing", ["Intake Report Template.md", "Intake Report Template.txt"])
def test_missing_companion_file_matches_legacy(missing: str, tmp_path: Path) -> None:
    old = {c.input: c.output for c in oracle.load("templates-missing_companion_file")}[missing]
    directory = _copy_templates(tmp_path)
    (directory / missing).unlink()
    got = _outcome(lambda: files.load_template("intake-report", templates_dir=directory))
    expected = {"$error": "ValueError", "message": "template markdown and source snapshot must exist"}
    assert got == old == expected


def test_invalid_json_and_non_object_raise_value_error(tmp_path: Path) -> None:
    directory = _copy_templates(tmp_path)
    path = directory / "intake-report.template.json"
    cases = oracle.load("templates-invalid_manifest_json")
    assert [c.input for c in cases] == ["{not json", "[]", ""]
    for case in cases:
        path.write_text(case.input, encoding="utf-8")
        assert case.output == {"$error": "ValueError"}
        got = _outcome(
            lambda: files.load_template("intake-report", templates_dir=directory), message=False
        )
        assert got == case.output


def test_manifest_with_bom_loads(tmp_path: Path) -> None:
    directory = _copy_templates(tmp_path)
    path = directory / "intake-report.template.json"
    path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert files.load_template("intake-report", templates_dir=directory).template_id == (
        "intake-report"
    )


def test_pure_parse_template_needs_no_files() -> None:
    manifest = (TEMPLATES / "intake-report.template.json").read_text(encoding="utf-8-sig")
    markdown = (TEMPLATES / "Intake Report Template.md").read_text(encoding="utf-8")
    template = new.parse_template(manifest, markdown, source_snapshot_present=True)
    assert template.version == 1
    with pytest.raises(new.TemplateError, match="must exist"):
        new.parse_template(manifest, None, source_snapshot_present=True)
    with pytest.raises(new.TemplateError, match="must exist"):
        new.parse_template(manifest, markdown, source_snapshot_present=False)


def test_clinician_authored_sections_follow_content_types_not_gate() -> None:
    template = files.load_template("intake-report")
    authored = {s.id for s in template.sections if new.is_clinician_authored_section(s)}
    assert authored == {"clinical_impressions", "recommendations"}
    gated = {s.id for s in template.sections if s.review_gate == "licensed_clinician"}
    assert authored < gated
