"""Read report templates from the repository ``templates`` directory.

The only file access for templates. Parsing and validation are the pure functions
in ``psychtool_next.domain.report_templates``. Same signatures and exceptions as
the legacy loader: ``KeyError`` for an unknown id, ``ValueError`` for an invalid
template, ``OSError`` for an unreadable file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from psychtool_next.domain.report_templates import (
    ReportTemplate,
    parse_manifest,
    validate_template_content,
)

TEMPLATES_DIR: Final = Path(__file__).resolve().parents[2] / "templates"
_SUFFIX: Final = ".template.json"


def load_template(template_id: str, *, templates_dir: Path = TEMPLATES_DIR) -> ReportTemplate:
    path = Path(templates_dir) / f"{template_id}{_SUFFIX}"
    if not path.is_file():
        raise KeyError(f"unknown report template: {template_id}")
    template = parse_manifest(path.read_text(encoding="utf-8-sig"))
    markdown_path = path.parent / template.markdown_file
    source_path = path.parent / template.source_snapshot
    markdown = (
        markdown_path.read_text(encoding="utf-8")
        if markdown_path.is_file() and source_path.is_file()
        else None
    )
    validate_template_content(template, markdown, source_snapshot_present=source_path.is_file())
    return template


def list_templates(*, templates_dir: Path = TEMPLATES_DIR) -> list[ReportTemplate]:
    return [
        load_template(path.name.removesuffix(_SUFFIX), templates_dir=templates_dir)
        for path in sorted(Path(templates_dir).glob(f"*{_SUFFIX}"))
    ]
