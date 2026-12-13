"""Differential tests: domain report template loading vs legacy (task 6.11).

Requirements 10.2, 10.5. The only intended difference is ALLOWLIST below: strict
manifest types (a narrow fail-closed tightening, Requirement 10.5). Everything
else must match the legacy loader.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from psychtool_next.adapters import report_template_files as files
from psychtool_next.domain import report_templates as new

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


def _outcome(call: Any) -> tuple[str, str]:
    try:
        call()
    except KeyError as error:
        return "KeyError", str(error)
    except ValueError as error:
        return "ValueError", str(error)
    return "ok", ""


def test_real_template_matches_legacy_field_for_field() -> None:
    from psychtool.core.report_templates import (
        is_clinician_authored_section,
        load_template,
        manifest_as_dict,
    )

    old = load_template("intake-report")
    got = files.load_template("intake-report")
    assert new.manifest_as_dict(got) == manifest_as_dict(old)
    assert (got.source_snapshot, got.markdown_file) == (old.source_snapshot, old.markdown_file)
    assert [s.id for s in got.sections] == [s.id for s in old.sections]
    assert [new.is_clinician_authored_section(s) for s in got.sections] == [
        is_clinician_authored_section(s) for s in old.sections
    ]
    assert [s.review_gate for s in got.sections] == [s.review_gate for s in old.sections]


def test_list_templates_matches_legacy() -> None:
    from psychtool.core.report_templates import list_templates, manifest_as_dict

    assert [new.manifest_as_dict(t) for t in files.list_templates()] == [
        manifest_as_dict(t) for t in list_templates()
    ]


def test_manifest_omits_local_file_names() -> None:
    public = new.manifest_as_dict(files.load_template("intake-report"))
    assert "source_snapshot" not in public
    assert "markdown_file" not in public


@pytest.mark.parametrize("template_id", ["nope", "../intake-report", ""])
def test_unknown_template_raises_key_error_like_legacy(template_id: str) -> None:
    from psychtool.core.report_templates import load_template

    old = _outcome(lambda: load_template(template_id))
    got = _outcome(lambda: files.load_template(template_id))
    assert got == old
    assert got[0] == "KeyError"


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


@pytest.mark.parametrize("name", sorted(_MUTATIONS))
def test_manifest_mutations_match_legacy(name: str, tmp_path: Path) -> None:
    from psychtool.core.report_templates import load_template, manifest_as_dict

    directory = _copy_templates(tmp_path)
    _edit(directory, _MUTATIONS[name])
    old = _outcome(lambda: load_template("intake-report", templates_dir=directory))
    got = _outcome(lambda: files.load_template("intake-report", templates_dir=directory))
    if name in ALLOWLIST:
        assert old[0] == "ok", "allowlisted case must still be accepted by legacy"
        assert got[0] == "ValueError", "the rebuilt parser must reject it (Requirement 10.5)"
        return
    assert got[0] == old[0]
    if old[0] == "ok":
        assert new.manifest_as_dict(
            files.load_template("intake-report", templates_dir=directory)
        ) == (manifest_as_dict(load_template("intake-report", templates_dir=directory)))
    else:
        assert old[0] == "ValueError"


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
    from psychtool.core.report_templates import load_template

    directory = _copy_templates(tmp_path)
    _edit(directory, _MUTATIONS[name])
    for call in (
        lambda: load_template("intake-report", templates_dir=directory),
        lambda: files.load_template("intake-report", templates_dir=directory),
    ):
        outcome = _outcome(call)
        assert outcome[0] == "ValueError"
        assert fragment in outcome[1]


@pytest.mark.parametrize("missing", ["Intake Report Template.md", "Intake Report Template.txt"])
def test_missing_companion_file_matches_legacy(missing: str, tmp_path: Path) -> None:
    from psychtool.core.report_templates import load_template

    directory = _copy_templates(tmp_path)
    (directory / missing).unlink()
    old = _outcome(lambda: load_template("intake-report", templates_dir=directory))
    got = _outcome(lambda: files.load_template("intake-report", templates_dir=directory))
    assert got == old == ("ValueError", "template markdown and source snapshot must exist")


def test_invalid_json_and_non_object_raise_value_error(tmp_path: Path) -> None:
    from psychtool.core.report_templates import load_template

    directory = _copy_templates(tmp_path)
    path = directory / "intake-report.template.json"
    for body in ("{not json", "[]", ""):
        path.write_text(body, encoding="utf-8")
        assert _outcome(lambda: load_template("intake-report", templates_dir=directory))[0] == (
            "ValueError"
        )
        assert (
            _outcome(lambda: files.load_template("intake-report", templates_dir=directory))[0]
            == "ValueError"
        )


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
