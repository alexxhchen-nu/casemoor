"""Upload ingestion use case (R4.1, R5.5; ADR 0012, ADR 0013).

Order of work for one upload:

1. the per-case synthetic confirmation gate;
2. type and size validation, then UTF-8 decoding (no OCR, ever);
3. paragraph split and the protected test-content screen (fail closed);
4. identifier processing;
5. only then the first persistence call.

No model or transport is reachable from this module. Every rejection is an
:class:`UploadRejected` carrying an allowlisted reason code and a fixed
message. A message never contains the filename, the file content, a blocked
passage or an exception text.

The screen, the identifier processor and the store come in through Protocols,
so this layer imports neither adapters nor interfaces.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePath
from typing import Final, Protocol

MAX_UPLOAD_BYTES: Final = 10 * 1024 * 1024
TEXT_SUFFIXES: Final = frozenset({".txt", ".md"})
SCAN_SUFFIXES: Final = frozenset({".pdf", ".png", ".jpg", ".jpeg"})

MATERIAL_KINDS: Final = frozenset({"case", "dims"})
_MATERIAL_ID_RE: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PARAGRAPH_SPLIT_RE: Final = re.compile(r"\n\s*\n")

CONFIRMATION_REQUIRED: Final = "confirmation_required"
TOO_LARGE: Final = "too_large"
UNSUPPORTED_TYPE: Final = "unsupported_type"
SCAN_NOT_SUPPORTED: Final = "scan_not_supported"
NOT_UTF8: Final = "not_utf8"
EMPTY: Final = "empty"
INVALID_MATERIAL: Final = "invalid_material"
PROTECTED_CONTENT: Final = "protected_content"
PROTECTED_CHECK_FAILED: Final = "protected_check_failed"
IDENTIFIER_CHECK_FAILED: Final = "identifier_check_failed"

# Fixed rejection vocabulary. Nothing user-supplied is ever interpolated.
UPLOAD_MESSAGES: Final[Mapping[str, str]] = {
    CONFIRMATION_REQUIRED: (
        "Confirm that this case contains synthetic or public material only, then try again."
    ),
    TOO_LARGE: "The file is too large. The limit is 10 MiB (10,485,760 bytes).",
    UNSUPPORTED_TYPE: "Only .txt and .md files are supported. Upload a .txt or .md file.",
    SCAN_NOT_SUPPORTED: (
        "Scanned PDFs and images are not supported in this version. Upload a .txt or .md file."
    ),
    NOT_UTF8: "The file is not valid UTF-8 text. Save it as UTF-8 and try again.",
    EMPTY: "The file contains no text.",
    INVALID_MATERIAL: "The material id must be a short anonymous slug.",
    PROTECTED_CONTENT: (
        "Paragraphs were held back: they appear to contain test items, norms or "
        "scoring rules. They were not added to this case and will never be sent "
        "to the AI assistant."
    ),
    PROTECTED_CHECK_FAILED: (
        "The upload could not be checked for protected test content, so it was "
        "rejected. Nothing was stored. Try again; if it keeps failing, contact support."
    ),
    IDENTIFIER_CHECK_FAILED: (
        "The upload could not be checked for identifiers, so it was rejected. "
        "Nothing was stored. Try again; if it keeps failing, contact support."
    ),
}


class UploadRejected(ValueError):
    """An upload rejection: an allowlisted ``reason`` plus its fixed message."""

    def __init__(self, reason: str) -> None:
        if reason not in UPLOAD_MESSAGES:
            raise ValueError("unknown upload rejection reason")
        self.reason = reason
        super().__init__(UPLOAD_MESSAGES[reason])


@dataclass(frozen=True, slots=True)
class IdentifierFinding:
    """A type-only identifier finding. Carries no matched text."""

    category: str
    label: str


@dataclass(frozen=True, slots=True)
class IdentifierOutcome:
    """Result of identifier processing over an ordered list of texts.

    ``redacted`` is aligned one-to-one with the input texts. ``token_map``
    belongs in the case database only.
    """

    redacted: tuple[str, ...]
    token_map: Mapping[str, str]
    findings: tuple[IdentifierFinding, ...]


class ContentScreen(Protocol):
    """Protected test-content screen. Any exception means the upload is suspect."""

    def blocked_indexes(self, texts: Sequence[str]) -> Sequence[int]:
        """Indexes into ``texts`` that look like test items, norms or scoring rules."""
        ...


class IdentifierProcessor(Protocol):
    """Finds and replaces identifiers. Must be local, with no model access."""

    def process(self, texts: Sequence[str]) -> IdentifierOutcome:
        """Process ``texts`` with one shared token counter."""
        ...


@dataclass(frozen=True, slots=True)
class ProcessedMaterial:
    """Everything the store receives, all of it already processed."""

    material_id: str
    kind: str
    title: str
    provider: str
    date: str
    passages: tuple[str, ...]
    redacted_title: str
    redacted_provider: str
    redacted_date: str
    redacted_passages: tuple[str, ...]
    token_map: Mapping[str, str]
    blocked_count: int
    blocked_hash: str | None


class UploadStore(Protocol):
    """Persistence for ingested material. Every call is a write."""

    def persist_material(self, case_id: str, material: ProcessedMaterial) -> int:
        """Store the material and return its version number."""
        ...

    def record_protected_block(
        self, case_id: str, material_id: str, blocked_hash: str, blocked_count: int
    ) -> None:
        """Audit an all-blocked upload. No material row is created."""
        ...


@dataclass(frozen=True, slots=True)
class UploadRequest:
    """One upload. ``case_synthetic_confirmed`` is the per-case confirmation state."""

    case_id: str
    material_id: str
    filename: str
    data: bytes
    title: str
    provider: str
    date: str
    case_synthetic_confirmed: bool
    kind: str = "case"


@dataclass(frozen=True, slots=True)
class UploadResult:
    """Outcome of an accepted upload. Contains no file content."""

    material_id: str
    version: int
    passage_count: int
    blocked_count: int
    findings: tuple[IdentifierFinding, ...]
    requires_human_review: bool = True


def decode_upload(filename: str, data: bytes) -> str:
    """Validate type and size and decode UTF-8 (optional BOM). Never runs OCR."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadRejected(TOO_LARGE)
    suffix = PurePath(filename).suffix.lower()
    if suffix in SCAN_SUFFIXES:
        raise UploadRejected(SCAN_NOT_SUPPORTED)
    if suffix not in TEXT_SUFFIXES:
        raise UploadRejected(UNSUPPORTED_TYPE)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadRejected(NOT_UTF8) from None
    if not text.strip():
        raise UploadRejected(EMPTY)
    return text


def split_paragraphs(text: str, *, kind: str = "case") -> list[str]:
    """Blank-line blocks for case material; one non-empty line each for ``dims``."""
    pattern = re.compile(r"\n") if kind == "dims" else _PARAGRAPH_SPLIT_RE
    blocks = (block.strip() for block in pattern.split(text))
    return [block for block in blocks if block]


class IngestUpload:
    """Validate, screen and process an upload, then persist it."""

    def __init__(
        self, *, store: UploadStore, screen: ContentScreen, identifiers: IdentifierProcessor
    ) -> None:
        self._store = store
        self._screen = screen
        self._identifiers = identifiers

    def execute(self, request: UploadRequest) -> UploadResult:
        if not request.case_synthetic_confirmed:
            raise UploadRejected(CONFIRMATION_REQUIRED)
        if request.kind not in MATERIAL_KINDS or not _MATERIAL_ID_RE.fullmatch(request.material_id):
            raise UploadRejected(INVALID_MATERIAL)
        text = decode_upload(request.filename, request.data)
        paragraphs = split_paragraphs(text, kind=request.kind)
        if not paragraphs:
            raise UploadRejected(EMPTY)

        try:
            blocked = set(self._screen.blocked_indexes(paragraphs))
        except Exception:
            # Fail closed (ADR 0013): a screen that errors rejects the whole upload.
            raise UploadRejected(PROTECTED_CHECK_FAILED) from None
        kept = tuple(p for i, p in enumerate(paragraphs) if i not in blocked)
        blocked_texts = [p for i, p in enumerate(paragraphs) if i in blocked]
        blocked_hash = (
            hashlib.sha256("\n\n".join(blocked_texts).encode("utf-8")).hexdigest()
            if blocked_texts
            else None
        )

        if not kept:
            # All blocked. Identifier processing has nothing to process; only the
            # audit write happens, and only after the screen has finished.
            self._store.record_protected_block(
                request.case_id, request.material_id, blocked_hash or "", len(blocked_texts)
            )
            raise UploadRejected(PROTECTED_CONTENT)

        parts = (request.title, request.provider, request.date, *kept)
        try:
            outcome = self._identifiers.process(parts)
            if len(outcome.redacted) != len(parts):
                raise ValueError("identifier outcome is not aligned with its input")
        except Exception:
            raise UploadRejected(IDENTIFIER_CHECK_FAILED) from None

        material = ProcessedMaterial(
            material_id=request.material_id,
            kind=request.kind,
            title=request.title,
            provider=request.provider,
            date=request.date,
            passages=kept,
            redacted_title=outcome.redacted[0],
            redacted_provider=outcome.redacted[1],
            redacted_date=outcome.redacted[2],
            redacted_passages=outcome.redacted[3:],
            token_map=outcome.token_map,
            blocked_count=len(blocked_texts),
            blocked_hash=blocked_hash,
        )
        version = self._store.persist_material(request.case_id, material)
        return UploadResult(
            material_id=request.material_id,
            version=version,
            passage_count=len(kept),
            blocked_count=len(blocked_texts),
            findings=outcome.findings,
        )
