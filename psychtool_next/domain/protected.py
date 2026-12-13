"""Protected test-content screen (Requirement 10.2; R13; legacy ADR 0013).

English terms use word boundaries (so "normal", "abnormal" and "enormous" never
match); Chinese terms match as plain substrings. Matching is case-insensitive and
runs on NFKC-normalized copies of the text, so full-width letters and
ideographic spaces match their ASCII forms. Format characters (Unicode category
Cf: zero-width space, soft hyphen, word joiner, BOM and so on) are also removed in
a second copy, so "n<ZWSP>orm table" matches. The unremoved copy is still matched
too, because Cf characters are not word characters and so keep acting as word
boundaries ("the<ZWSP>norm table"). A passage is protected when either copy matches.
This is stricter than the legacy screen, which lets both pass (deliberate
difference, R13). Stored text stays untouched.

Fail closed (R13-AC2): :func:`filter_protected_passages` turns any exception from
the screen into ``ProtectedContentError("protected_check_failed")``, so a caller
rejects the whole upload and never stores unchecked text. There is no release or
override path.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Sequence
from typing import Final

from psychtool_next.domain.material import Passage

_PATTERNS: Final = (
    r"\btest (?:item|question)s?\b",
    r"\bnorms?\b",
    r"\bnorm(?:ative)? tables?\b",
    r"\bscoring (?:rules?|keys?|criteria)\b",
    r"\bconversion tables?\b",
    r"\braw[- ]score tables?\b",
    # Chinese terms: substring matching (no \b in Chinese text).
    "原题",
    "常模",
    "计分规则",
    "评分标准",
    "换算表",
)

_PROTECTED_RE: Final = re.compile("|".join(_PATTERNS), re.IGNORECASE)

PROTECTED_CONTENT_REASON: Final = "protected_content"
PROTECTED_CHECK_FAILED_REASON: Final = "protected_check_failed"
PROTECTED_CONTENT_MESSAGE: Final = (
    "Paragraphs were held back: they appear to contain test items, norms or "
    "scoring rules. They were not added to this case and will never be sent "
    "to the AI assistant. A way to request release will come in a later version."
)
PROTECTED_CHECK_FAILED_MESSAGE: Final = (
    "The upload could not be checked for protected test content, so it was "
    "rejected. Nothing was stored. Try again; if it keeps failing, contact support."
)


class ProtectedContentError(ValueError):
    """An R13 upload rejection: an allowlisted ``reason`` plus fixed text."""

    def __init__(self, reason: str) -> None:
        if reason not in (PROTECTED_CONTENT_REASON, PROTECTED_CHECK_FAILED_REASON):
            raise ValueError(f"unknown protected-content reason: {reason!r}")
        self.reason = reason
        message = (
            PROTECTED_CONTENT_MESSAGE
            if reason == PROTECTED_CONTENT_REASON
            else PROTECTED_CHECK_FAILED_MESSAGE
        )
        super().__init__(message)


def _normalize_for_matching(text: str) -> str:
    """NFKC-normalize a copy of the text for matching only."""
    return unicodedata.normalize("NFKC", text)


def _matching_views(text: str) -> tuple[str, str]:
    """NFKC copy, plus the same copy with format characters (Cf) removed."""
    normalized = _normalize_for_matching(text)
    stripped = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
    return normalized, stripped


def is_protected(text: str) -> bool:
    """True when one passage's text matches the protected-content screen."""
    return any(_PROTECTED_RE.search(view) is not None for view in _matching_views(text))


def find_protected(passages: Sequence[str]) -> list[int]:
    """Indexes (into the caller's list) of passages matching the screen."""
    return [index for index, text in enumerate(passages) if is_protected(text)]


def is_protected_text(text: str) -> bool:
    """Same as :func:`is_protected`; name kept from the legacy bridge."""
    return is_protected(text)


def filter_protected_passages(
    passages: Sequence[Passage],
) -> tuple[list[Passage], int, str | None]:
    """Drop passages matching the screen; fail closed on any checker error.

    Kept passages are renumbered contiguously from ``p001`` so stored ids line up
    with the text actually stored. Returns ``(kept, blocked_count, blocked_hash)``;
    the hash is sha256 of the blocked texts joined with a blank line, or None when
    nothing was blocked.

    Raises :class:`ProtectedContentError` (``protected_check_failed``) when the
    screen itself errors; the caller must write nothing in that case.
    """
    try:
        blocked_indexes = find_protected([passage.text for passage in passages])
    except Exception:
        raise ProtectedContentError(PROTECTED_CHECK_FAILED_REASON) from None
    if not blocked_indexes:
        return list(passages), 0, None
    blocked = set(blocked_indexes)
    kept = [
        Passage(id=f"p{position:03d}", text=passage.text)
        for position, passage in enumerate(
            (p for i, p in enumerate(passages) if i not in blocked), start=1
        )
    ]
    blocked_hash = hashlib.sha256(
        "\n\n".join(passages[i].text for i in blocked_indexes).encode("utf-8")
    ).hexdigest()
    return kept, len(blocked_indexes), blocked_hash
