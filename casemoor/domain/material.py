"""Material and passage value types used by evidence extraction.

Pure value objects, rebuilt from the legacy workspace models (task 6.11,
Requirement 10.2). No I/O and no storage concerns.

Deliberate difference from the legacy pydantic models: instances are frozen and
``Material.passages`` is a tuple, so a material cannot change under an
extractor. The ``provider`` rule is unchanged: it is stripped and must not be
empty.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Passage:
    """One block of source text with a stable id inside its material version."""

    id: str
    text: str


@dataclass(frozen=True, slots=True)
class Material:
    """One immutable version of one source material."""

    id: str
    case_id: str
    version: int
    title: str
    provider: str
    date: str
    passages: tuple[Passage, ...]
    # ADR 0016: "case" (clinical source material) or "dims" (the clinician's own
    # dimension list, never an evidence source).
    kind: str = "case"

    def __post_init__(self) -> None:
        stripped = self.provider.strip()
        if not stripped:
            raise ValueError("provider must not be empty")
        object.__setattr__(self, "provider", stripped)
