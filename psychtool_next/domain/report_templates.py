"""Report template manifest model and validation (Requirement 10.2).

Pure: this module parses manifest text and checks it against the template
Markdown text it is given. Reading the files is the job of
``psychtool_next.adapters.report_template_files``.

Deliberate difference from the legacy pydantic model (Requirement 10.5, narrow):
types are checked strictly. The legacy loader coerced values such as the string
``"true"`` to a boolean; this one rejects them with ``TemplateError``. Every
manifest the legacy loader accepts in ``templates/`` loads identically.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

_ID_RE: Final = re.compile(r"^[a-z][a-z0-9_]*$")
_TEMPLATE_ID_RE: Final = re.compile(r"^[a-z][a-z0-9_-]*$")
_PLACEHOLDER_RE: Final = re.compile(r"\{\{\s*([a-z][a-z0-9_]*)\s*\}\}")

CONTENT_TYPES: Final = frozenset(
    {
        "fixed_text",
        "field_input",
        "source_fact",
        "clinical_interpretation",
        "diagnostic_conclusion",
        "recommendation",
        "score_table",
    }
)
REVIEW_GATES: Final = frozenset({"standard", "licensed_clinician"})

# R9-AC3: these content types name sections only the clinician may write. The
# review gate is about approval, not authorship, so it does not widen this set.
CLINICIAN_AUTHORED_CONTENT_TYPES: Final = frozenset({"diagnostic_conclusion", "recommendation"})


class TemplateError(ValueError):
    """A manifest or its files are invalid."""


@dataclass(frozen=True, slots=True)
class TemplateField:
    id: str
    label: str
    required: bool
    review_required: bool


@dataclass(frozen=True, slots=True)
class TemplateSection:
    id: str
    title: str
    level: int
    required: bool
    content_types: tuple[str, ...]
    allowed_sources: tuple[str, ...]
    review_gate: str


@dataclass(frozen=True, slots=True)
class ReportTemplate:
    template_id: str
    version: int
    report_type: str
    title: str
    source_snapshot: str
    markdown_file: str
    fields: tuple[TemplateField, ...]
    sections: tuple[TemplateSection, ...]


def _mapping(value: object, what: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise TemplateError(f"{what} must be an object")
    return value


def _str(data: Mapping[str, object], key: str, what: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise TemplateError(f"{what}.{key} must be a string")
    return value


def _int(data: Mapping[str, object], key: str, what: str, default: int | None = None) -> int:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise TemplateError(f"{what}.{key} must be an integer")
    return value


def _bool(data: Mapping[str, object], key: str, what: str) -> bool:
    value = data.get(key, False)
    if not isinstance(value, bool):
        raise TemplateError(f"{what}.{key} must be a boolean")
    return value


def _str_list(data: Mapping[str, object], key: str, what: str, *, required: bool) -> list[str]:
    if key not in data and not required:
        return []
    value = data.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise TemplateError(f"{what}.{key} must be a list of strings")
    return [str(item) for item in value]


def _items(data: Mapping[str, object], key: str) -> list[Mapping[str, object]]:
    value = data.get(key)
    if not isinstance(value, list):
        raise TemplateError(f"{key} must be a list")
    return [_mapping(item, f"{key} item") for item in value]


def _field(data: Mapping[str, object]) -> TemplateField:
    field_id = _str(data, "id", "field")
    if not _ID_RE.match(field_id):
        raise TemplateError("field id is malformed")
    return TemplateField(
        id=field_id,
        label=_str(data, "label", "field"),
        required=_bool(data, "required", "field"),
        review_required=_bool(data, "review_required", "field"),
    )


def _section(data: Mapping[str, object]) -> TemplateSection:
    section_id = _str(data, "id", "section")
    if not _ID_RE.match(section_id):
        raise TemplateError("section id is malformed")
    level = _int(data, "level", "section", default=1)
    if not 1 <= level <= 3:
        raise TemplateError("section level must be 1 to 3")
    content_types = _str_list(data, "content_types", "section", required=True)
    if not set(content_types) <= CONTENT_TYPES:
        raise TemplateError("section content type is unknown")
    gate = data.get("review_gate", "standard")
    if not isinstance(gate, str) or gate not in REVIEW_GATES:
        raise TemplateError("section review_gate is unknown")
    return TemplateSection(
        id=section_id,
        title=_str(data, "title", "section"),
        level=level,
        required=_bool(data, "required", "section"),
        content_types=tuple(content_types),
        allowed_sources=tuple(_str_list(data, "allowed_sources", "section", required=False)),
        review_gate=gate,
    )


def parse_manifest(manifest_text: str) -> ReportTemplate:
    """Parse and validate manifest JSON text (shape, ids, uniqueness only).

    Raises :class:`TemplateError` (a ``ValueError``) on any problem; invalid JSON
    raises ``json.JSONDecodeError``, also a ``ValueError``.
    """
    data = _mapping(json.loads(manifest_text), "manifest")
    template_id = _str(data, "template_id", "manifest")
    if not _TEMPLATE_ID_RE.match(template_id):
        raise TemplateError("template_id is malformed")
    version = _int(data, "version", "manifest")
    if version < 1:
        raise TemplateError("version must be at least 1")
    fields = tuple(_field(item) for item in _items(data, "fields"))
    sections = tuple(_section(item) for item in _items(data, "sections"))
    if len({f.id for f in fields}) != len(fields):
        raise TemplateError("template field ids must be unique")
    if len({s.id for s in sections}) != len(sections):
        raise TemplateError("template section ids must be unique")
    return ReportTemplate(
        template_id=template_id,
        version=version,
        report_type=_str(data, "report_type", "manifest"),
        title=_str(data, "title", "manifest"),
        source_snapshot=_str(data, "source_snapshot", "manifest"),
        markdown_file=_str(data, "markdown_file", "manifest"),
        fields=fields,
        sections=sections,
    )


def validate_template_content(
    template: ReportTemplate, markdown: str | None, *, source_snapshot_present: bool
) -> None:
    """Check the template against its Markdown text. ``None`` means the file is missing."""
    if markdown is None or not source_snapshot_present:
        raise TemplateError("template markdown and source snapshot must exist")
    declared = {f.id for f in template.fields}
    used = set(_PLACEHOLDER_RE.findall(markdown))
    undeclared = sorted(used - declared)
    unused = sorted(declared - used)
    if undeclared:
        raise TemplateError(f"undeclared placeholders: {undeclared}")
    if unused:
        raise TemplateError(f"declared fields not used by markdown: {unused}")
    for section in template.sections:
        if f"<!-- section:{section.id} -->" not in markdown:
            raise TemplateError(f"missing section marker: {section.id}")


def parse_template(
    manifest_text: str, markdown: str | None, *, source_snapshot_present: bool
) -> ReportTemplate:
    """Parse a manifest and validate it against its Markdown text."""
    template = parse_manifest(manifest_text)
    validate_template_content(template, markdown, source_snapshot_present=source_snapshot_present)
    return template


def is_clinician_authored_section(section: TemplateSection) -> bool:
    """True when the clinician writes the section and the model never does (R9-AC3)."""
    return any(ct in CLINICIAN_AUTHORED_CONTENT_TYPES for ct in section.content_types)


def manifest_as_dict(template: ReportTemplate) -> dict[str, object]:
    """An API-safe manifest without local file names."""
    return {
        "template_id": template.template_id,
        "version": template.version,
        "report_type": template.report_type,
        "title": template.title,
        "fields": [
            {
                "id": f.id,
                "label": f.label,
                "required": f.required,
                "review_required": f.review_required,
            }
            for f in template.fields
        ],
        "sections": [
            {
                "id": s.id,
                "title": s.title,
                "level": s.level,
                "required": s.required,
                "content_types": list(s.content_types),
                "allowed_sources": list(s.allowed_sources),
                "review_gate": s.review_gate,
            }
            for s in template.sections
        ],
    }
