"""Evidence spans (Requirement 10.2; legacy ADR 0014).

A :class:`Span` locates one verbatim quote inside one passage of one exact
material version. Offsets are Unicode code-point indices into that passage's
text (``0 <= start < end <= len(text)``), the same contract the frontend's
``highlightParts`` implements with ``Array.from``.

Everything here is pure and verbatim: no normalization, no strip, no repair.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from psychtool_next.domain.material import Material


@dataclass(frozen=True, slots=True)
class Span:
    """Code-point offsets of a quote inside one passage of one version."""

    material_id: str
    material_version: int
    passage_id: str
    start: int
    end: int

    def __post_init__(self) -> None:
        if self.material_version < 1:
            raise ValueError("material_version must be at least 1")
        if self.start < 0 or self.end < 0:
            raise ValueError("span offsets must not be negative")
        if self.start >= self.end:
            raise ValueError("span must satisfy start < end")


def span_text(material: Material, span: Span) -> str:
    """Return ``passage.text[start:end]``.

    Raises :class:`ValueError` for a wrong material id/version or an unknown
    passage id, and :class:`IndexError` when the end is past the stored text.
    """
    if span.material_id != material.id or span.material_version != material.version:
        raise ValueError("span does not belong to this material")
    for passage in material.passages:
        if passage.id == span.passage_id:
            if span.end > len(passage.text):
                raise IndexError("span end is out of range")
            return passage.text[span.start : span.end]
    raise ValueError("span does not belong to this material")


def verify_quote_in(
    passages_by_id: Mapping[str, str],
    material: Material,
    span: Span,
    quote: str,
) -> bool:
    """True only when ``passages_by_id[span.passage_id][start:end] == quote``.

    Takes a prebuilt ``passage_id -> text`` index so a caller checking many
    candidates builds it once per material. Never raises.
    """
    if not quote:
        return False
    if span.material_id != material.id or span.material_version != material.version:
        return False
    text = passages_by_id.get(span.passage_id)
    if text is None:
        return False
    if not (0 <= span.start < span.end <= len(text)):
        return False
    return text[span.start : span.end] == quote


def verify_quote(material: Material, span: Span, quote: str) -> bool:
    """True only when the quote matches its span verbatim; never raises."""
    return verify_quote_in(
        {passage.id: passage.text for passage in material.passages},
        material,
        span,
        quote,
    )
