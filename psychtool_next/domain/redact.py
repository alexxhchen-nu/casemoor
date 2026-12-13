"""Reversible identifier redaction (Requirement 10.2, 4.1; legacy redaction rules).

A data-driven, regex-based detector for the machine-detectable HIPAA Safe Harbor
identifier kinds. It has no network, no persistence and no dependency on other
layers. Detection covers only what a pattern can see; ``name`` is detected from
the caller-supplied ``known_names`` list alone. Neither detection nor masking is a
compliance claim (AGENTS.md).

Operations:

- :func:`redact_parts` / :func:`redact_text`: replace identifiers with
  ``[[KIND_n]]`` tokens and return the token map. The map must never leave the
  machine.
- :func:`restore_text`: substitute tokens back from a token map.
- :func:`find_identifiers` / :func:`gate_pii`: report identifiers in text.
- :func:`mask_for_egress` / :func:`output_categories`: the two helpers the egress
  path uses, same signatures as the legacy bridge.

The pattern table is the extension point: append ``(kind, regex)`` to ``_PATTERNS``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final

SAFE_HARBOR_18: Final[tuple[tuple[str, str], ...]] = (
    ("name", "Names"),
    ("geographic_subdivision", "Geographic subdivisions smaller than a state"),
    ("date", "Dates (other than year) and ages over 89"),
    ("telephone", "Telephone numbers"),
    ("fax", "Fax numbers"),
    ("email", "Electronic mail addresses"),
    ("ssn", "Social security numbers"),
    ("medical_record_number", "Medical record numbers"),
    ("health_plan_beneficiary_number", "Health plan beneficiary numbers"),
    ("account_number", "Account numbers"),
    ("certificate_license_number", "Certificate/license numbers"),
    ("vehicle_identifier", "Vehicle identifiers and serial numbers"),
    ("device_identifier", "Device identifiers and serial numbers"),
    ("url", "Web URLs"),
    ("ip_address", "Internet Protocol addresses"),
    ("biometric_identifier", "Biometric identifiers"),
    ("full_face_photo", "Full-face photographs and comparable images"),
    ("other_unique_identifier", "Other unique identifying characteristics"),
)

IDENTIFIER_KINDS: Final[dict[str, str]] = {
    **dict(SAFE_HARBOR_18),
    "age_over_89": "Ages over 89",
    "vin": "Vehicle identification numbers",
    "zip": "ZIP codes",
}

# Ordered (kind, regex). The most distinctive patterns run first so that, for
# example, a social security number is not re-labelled a phone number.
_PATTERNS: Final[tuple[tuple[str, str], ...]] = (
    ("email", r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ("url", r"\b(?:https?://|www\.)[^\s<>()\"']+"),
    ("ip_address", r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    ("ssn", r"\b\d{3}-\d{2}-\d{4}\b"),
    (
        "telephone",
        r"(?<!\w)(?:\+?\d{1,2}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)",
    ),
    ("fax", r"(?i)\bfax\s*(?:number|no\.?|#)?\s*:?\s*(\+?\d[\d\s.-]{6,}\d)\b"),
    ("vin", r"\b[A-HJ-NPR-Z0-9]{17}\b"),
    (
        "date",
        r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}"
        r"|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"
        r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
        r"\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{2,4})\b",
    ),
    ("age_over_89", r"\b(?:9[0-9]|1[0-4][0-9])\s*(?:years?|yrs?\.?|y\.?o\.?)\b"),
    ("zip", r"\b\d{5}(?:-\d{4})?\b"),
    (
        "medical_record_number",
        r"(?i)\b(?:MRN|medical\s+record)\s*(?:#|number|no\.?)?\s*:?\s*[A-Z0-9-]{4,}\b",
    ),
    (
        "health_plan_beneficiary_number",
        r"(?i)\b(?:member|beneficiary|subscriber)\s*(?:id|#|number|no\.?)?\s*:?\s*\d[\d-]{3,}\b",
    ),
    ("account_number", r"(?i)\baccount\s*(?:#|number|no\.?)?\s*:?\s*\d[\d-]{3,}\b"),
    (
        "certificate_license_number",
        r"(?i)\b(?:license|lic\.|certificate|cert\.)\s*(?:#|number|no\.?)?\s*:?\s*[A-Z0-9-]{4,}\b",
    ),
    (
        "device_identifier",
        r"(?i)\b(?:device|serial|IMEI|MAC)\s*(?:#|id|no\.?)?\s*:?\s*[A-Z0-9:-]{4,}\b",
    ),
    ("geographic_subdivision", r"\b[A-Z][a-z]+(?:[\s.]+[A-Z][a-z]+)*,\s*[A-Z]{2}\b"),
)

_COMPILED: Final[tuple[tuple[str, re.Pattern[str]], ...]] = tuple(
    (kind, re.compile(regex)) for kind, regex in _PATTERNS
)

_TOKEN_RE: Final = re.compile(r"\[\[([A-Z_]+)_(\d+)\]\]")


def _name_regex(known_names: Sequence[str]) -> re.Pattern[str] | None:
    names = "|".join(re.escape(n) for n in known_names if n and n.strip())
    if not names:
        return None
    return re.compile(rf"\b(?:{names})\b", re.IGNORECASE)


def redact_parts(
    parts: Sequence[str], *, known_names: Sequence[str] = ()
) -> tuple[list[str], dict[str, str]]:
    """Redact each string with one shared token counter and one token map.

    A later part cannot reuse a token number already assigned in an earlier part.
    """
    token_map: dict[str, str] = {}
    counter = 0
    name_re = _name_regex(known_names)

    def apply(text: str) -> str:
        nonlocal counter

        redacted = text
        if name_re is not None:

            def name_repl(match: re.Match[str]) -> str:
                nonlocal counter
                token = f"[[NAME_{counter}]]"
                counter += 1
                token_map[token] = match.group(0)
                return token

            redacted = name_re.sub(name_repl, redacted)
        for kind, pattern in _COMPILED:

            def repl(match: re.Match[str], kind: str = kind) -> str:
                nonlocal counter
                token = f"[[{kind.upper()}_{counter}]]"
                counter += 1
                token_map[token] = match.group(0)
                return token

            redacted = pattern.sub(repl, redacted)
        return redacted

    return [apply(part) for part in parts], token_map


def redact_text(text: str, *, known_names: Sequence[str] = ()) -> tuple[str, dict[str, str]]:
    """Replace identifiers with ``[[KIND_n]]`` tokens; return ``(text, token_map)``."""
    redacted, token_map = redact_parts([text], known_names=known_names)
    return redacted[0], token_map


def restore_text(text: str, token_map: dict[str, str]) -> str:
    """Substitute ``[[KIND_n]]`` tokens back to their original values."""

    def repl(match: re.Match[str]) -> str:
        return token_map.get(match.group(0), match.group(0))

    return _TOKEN_RE.sub(repl, text)


def _finding(kind: str, value: str) -> dict[str, str]:
    return {"category": kind, "label": IDENTIFIER_KINDS.get(kind, kind), "value": value}


def find_identifiers(text: str, *, known_names: Sequence[str] = ()) -> list[dict[str, str]]:
    """Report identifiers found in ``text`` (an empty list means none detected)."""
    findings: list[dict[str, str]] = []
    name_re = _name_regex(known_names)
    if name_re is not None:
        findings.extend(_finding("name", m.group(0)) for m in name_re.finditer(text))
    for kind, pattern in _COMPILED:
        findings.extend(_finding(kind, m.group(0)) for m in pattern.finditer(text))
    return findings


def gate_pii(text: str, *, known_names: Sequence[str] = ()) -> list[dict[str, str]]:
    """Output-side re-identification scan; returns findings (empty means pass)."""
    return find_identifiers(text, known_names=known_names)


def mask_for_egress(
    text: str, known_names: Sequence[str]
) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    """Mask ``text`` for a model request.

    Returns ``(masked, categories_masked, residual_categories)``. Residual
    categories are identifier kinds still found in the masked text; a non-empty
    result means the request must not be prepared.
    """
    masked, token_map = redact_text(text, known_names=tuple(known_names))
    categories: set[str] = set()
    for token in token_map:
        if token.startswith("[[") and token.endswith("]]"):
            body = token[2:-2].rsplit("_", 1)[0]
            categories.add(body.lower())
    residual = tuple(sorted({f["category"] for f in find_identifiers(masked)}))
    return masked, tuple(sorted(categories)), residual


def output_categories(text: str, known_names: Sequence[str]) -> list[str]:
    """Identifier categories found in model output (empty means clean)."""
    return sorted({f["category"] for f in gate_pii(text, known_names=tuple(known_names))})
