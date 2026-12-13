"""Section state: editing clears approval (R5.3; Property 13; ADR 0020).

Pure code: no I/O, no imports from outer layers. Storage is another task;
``save()`` here only sets the state's ``saved`` flag.

Rules preserved from the legacy section module:
- A changed text clears approval and marks the section unsaved. Setting the
  same text again changes nothing.
- A section cannot be approved while its text is empty.
- A ``licensed_clinician`` section needs a non-empty reviewer to be approved.
- Model output arrives as an unsaved, unapproved draft (R5.2), and never
  inherits the approval of earlier text.
- Diagnostic-impression and recommendation sections are written by the
  clinician only; generation for them is refused with a fixed reason.

New in this module: ``approve()`` also requires the section to be saved.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final, Literal

ReviewGate = Literal["standard", "licensed_clinician"]

# Section keys of the intake-report template that only the clinician writes.
CLINICIAN_AUTHORED_KEYS: Final[frozenset[str]] = frozenset(
    {"clinical_impressions", "recommendations"}
)
# Template content types that make a section clinician-written (R9-AC3 in legacy).
CLINICIAN_AUTHORED_CONTENT_TYPES: Final[frozenset[str]] = frozenset(
    {"diagnostic_conclusion", "recommendation"}
)

REASON_CLINICIAN_AUTHORED: Final = "clinician_authored_section_not_generated"
REASON_NOT_SAVED: Final = "section_not_saved"
REASON_EMPTY_TEXT: Final = "section_text_empty"
REASON_REVIEWER_REQUIRED: Final = "reviewer_required"


class SectionError(ValueError):
    """A section operation was refused. ``reason`` is a fixed code, never input text."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class GenerationRefused(SectionError):
    """Generation was requested for a clinician-written section."""

    def __init__(self) -> None:
        super().__init__(REASON_CLINICIAN_AUTHORED)


def is_clinician_authored(key: str, content_types: frozenset[str] | None = None) -> bool:
    """True when the clinician alone writes this section.

    ``content_types`` is optional; when given, a diagnostic conclusion or a
    recommendation content type also qualifies. The review gate never does.
    """
    if key in CLINICIAN_AUTHORED_KEYS:
        return True
    return bool(content_types and content_types & CLINICIAN_AUTHORED_CONTENT_TYPES)


def check_generation(key: str, content_types: frozenset[str] | None = None) -> str | None:
    """Return the fixed refusal reason for ``key``, or None when generation is allowed."""
    if is_clinician_authored(key, content_types):
        return REASON_CLINICIAN_AUTHORED
    return None


@dataclass(frozen=True)
class SectionState:
    """Immutable state of one report section."""

    key: str
    text: str = ""
    saved: bool = False
    approved: bool = False
    reviewer: str | None = None
    review_gate: ReviewGate = "standard"

    def edit(self, new_text: str) -> SectionState:
        """Return the state after an edit. Identical text is a no-op."""
        if new_text == self.text:
            return self
        return replace(self, text=new_text, saved=False, approved=False, reviewer=None)

    def save(self) -> SectionState:
        """Mark the current text as saved. Approval is neither granted nor cleared."""
        if self.saved:
            return self
        return replace(self, saved=True)

    def approve(self, reviewer: str | None = None) -> SectionState:
        """Approve a saved, non-empty section; ``licensed_clinician`` needs a reviewer."""
        if not self.saved:
            raise SectionError(REASON_NOT_SAVED)
        if not self.text.strip():
            raise SectionError(REASON_EMPTY_TEXT)
        name = (reviewer or "").strip()
        if self.review_gate == "licensed_clinician" and not name:
            raise SectionError(REASON_REVIEWER_REQUIRED)
        return replace(self, approved=True, reviewer=name or None)

    @property
    def status(self) -> Literal["empty", "draft", "approved"]:
        """Legacy-compatible status label."""
        if self.approved:
            return "approved"
        return "draft" if self.text.strip() else "empty"


def draft_from_model_output(
    key: str,
    text: str,
    *,
    review_gate: ReviewGate = "standard",
    content_types: frozenset[str] | None = None,
) -> SectionState:
    """Build the state for generated text: unsaved and unapproved (R5.2).

    A fresh state is returned, so no earlier approval carries over. Refuses
    clinician-written sections with ``GenerationRefused``.
    """
    if check_generation(key, content_types) is not None:
        raise GenerationRefused
    return SectionState(key=key, text=text, review_gate=review_gate)
