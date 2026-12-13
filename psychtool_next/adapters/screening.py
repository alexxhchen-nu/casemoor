"""Screening and identifier processing for uploads, over the rebuilt domain modules.

These two classes satisfy the ``ContentScreen`` and ``IdentifierProcessor``
Protocols of ``IngestUpload``. They call ``psychtool_next.domain`` only; the
legacy bridge is not involved. Both are local and pure: no model, no network.
"""

from __future__ import annotations

from collections.abc import Sequence

from psychtool_next.application.ingest_upload import IdentifierFinding, IdentifierOutcome
from psychtool_next.domain.protected import find_protected
from psychtool_next.domain.redact import find_identifiers, redact_parts

__all__ = ["LocalIdentifierProcessor", "ProtectedContentScreen"]


class ProtectedContentScreen:
    """``ContentScreen`` over the protected test-content matcher."""

    def blocked_indexes(self, texts: Sequence[str]) -> Sequence[int]:
        return find_protected(list(texts))


class LocalIdentifierProcessor:
    """``IdentifierProcessor`` over the identifier masking rules.

    The first ``metadata_parts`` texts are metadata (title, provider, date). They
    are masked, but findings are reported over the remaining passage texts only.
    Findings carry the category and label, never the matched text.
    """

    def __init__(self, known_names: Sequence[str] = (), *, metadata_parts: int = 3) -> None:
        self._names = tuple(known_names)
        self._metadata_parts = metadata_parts

    def process(self, texts: Sequence[str]) -> IdentifierOutcome:
        redacted, token_map = redact_parts(list(texts), known_names=self._names)
        body = "\n\n".join(texts[self._metadata_parts :])
        findings = tuple(
            IdentifierFinding(category=str(hit["category"]), label=str(hit["label"]))
            for hit in find_identifiers(body, known_names=self._names)
        )
        return IdentifierOutcome(
            redacted=tuple(redacted), token_map=dict(token_map), findings=findings
        )
