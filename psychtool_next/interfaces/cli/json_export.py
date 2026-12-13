"""Export a draft from an ADR 0005 JSON workspace (R7.3).

This works on JSON workspace directories only (``meta.json`` plus
``drafts/<id>.v<n>.json``). It does not read the SQLite store and is not a web
feature. The draft text is written verbatim with a source index; no model is
called. Messages are fixed strings and never echo draft text or file names.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

META_FILENAME: Final = "meta.json"
DRAFTS_DIR: Final = "drafts"
EXPORT_LOG: Final = "exports.log"
_DRAFT_ID_RE: Final = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class ExportError(Exception):
    """Export refused. ``str(exc)`` is a fixed message."""


@dataclass(frozen=True, slots=True)
class SourceRef:
    claim_id: str
    source_document_id: str
    source_version: int
    source_passage_id: str
    statement: str


@dataclass(frozen=True, slots=True)
class DraftExport:
    draft_id: str
    version: int
    case_id: str
    text: str
    sources: tuple[SourceRef, ...]


def _field(data: dict[str, Any], name: str, kind: type) -> Any:
    value = data.get(name)
    if not isinstance(value, kind) or isinstance(value, bool):
        raise ExportError("draft file is not a valid JSON workspace draft")
    return value


def load_draft(workspace: Path, draft_id: str) -> DraftExport:
    if not _DRAFT_ID_RE.fullmatch(draft_id):
        raise ExportError("draft id must be letters, digits, - and _ (1-64 characters)")
    if not (workspace / META_FILENAME).is_file():
        raise ExportError("export works on JSON workspaces only (no meta.json found)")
    drafts = workspace / DRAFTS_DIR
    pattern = re.compile(rf"^{re.escape(draft_id)}\.v(\d+)\.json$")
    versions = sorted(
        int(m.group(1)) for f in drafts.glob(f"{draft_id}.v*.json") if (m := pattern.match(f.name))
    )
    if not versions:
        raise ExportError("no such draft in this JSON workspace")
    path = drafts / f"{draft_id}.v{versions[-1]}.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ExportError("draft file could not be read as JSON") from None
    if not isinstance(raw, dict):
        raise ExportError("draft file is not a valid JSON workspace draft")
    citations = _field(raw, "citations", list)
    sources = []
    for item in citations:
        if not isinstance(item, dict):
            raise ExportError("draft file is not a valid JSON workspace draft")
        sources.append(
            SourceRef(
                claim_id=_field(item, "claim_id", str),
                source_document_id=_field(item, "source_document_id", str),
                source_version=_field(item, "source_version", int),
                source_passage_id=_field(item, "source_passage_id", str),
                statement=_field(item, "statement", str),
            )
        )
    return DraftExport(
        draft_id=_field(raw, "id", str),
        version=_field(raw, "version", int),
        case_id=_field(raw, "case_id", str),
        text=_field(raw, "text", str),
        sources=tuple(sources),
    )


def render(draft: DraftExport) -> str:
    lines = [draft.text, "", "## 来源索引", ""]
    lines += [
        f"- [{s.claim_id}] {s.source_document_id} v{s.source_version} "
        f"段落 {s.source_passage_id}：{s.statement}"  # noqa: RUF001
        for s in draft.sources
    ]
    return "\n".join(lines)


def export_draft(workspace: Path, draft_id: str, target: Path) -> DraftExport:
    draft = load_draft(workspace, draft_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render(draft), encoding="utf-8")
    entry = {
        "draft_id": draft_id,
        "target": str(target),
        "at": datetime.now(UTC).isoformat(),
    }
    with (workspace / EXPORT_LOG).open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return draft
