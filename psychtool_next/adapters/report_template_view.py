"""Template views for the local web server, over the rebuilt template modules.

``load_template_view`` reads one template from the ``templates`` directory
(``report_template_files``) and returns the narrow shape the routes need.
``template_manifests`` lists API-safe manifests. Both are local file reads only.
"""

from __future__ import annotations

from dataclasses import dataclass

from psychtool_next.adapters.report_template_files import list_templates, load_template
from psychtool_next.domain.report_templates import (
    TemplateError,
    is_clinician_authored_section,
    manifest_as_dict,
)

__all__ = [
    "TemplateNotFound",
    "TemplateSection",
    "TemplateView",
    "load_template_view",
    "template_manifests",
]


class TemplateNotFound(LookupError):
    """No template with this id."""


@dataclass(frozen=True, slots=True)
class TemplateSection:
    id: str
    title: str
    required: bool
    review_gate: str
    clinician_authored: bool


@dataclass(frozen=True, slots=True)
class TemplateView:
    template_id: str
    version: int
    sections: tuple[TemplateSection, ...]


def load_template_view(template_id: str) -> TemplateView:
    try:
        template = load_template(template_id)
    except (KeyError, FileNotFoundError, ValueError, TemplateError, OSError):
        raise TemplateNotFound("template not found") from None
    return TemplateView(
        template_id=template.template_id,
        version=template.version,
        sections=tuple(
            TemplateSection(
                id=s.id,
                title=s.title,
                required=s.required,
                review_gate=s.review_gate,
                clinician_authored=is_clinician_authored_section(s),
            )
            for s in template.sections
        ),
    )


def template_manifests() -> list[dict[str, object]]:
    return [manifest_as_dict(t) for t in list_templates()]
