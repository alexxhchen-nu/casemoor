"""Stable evidence identity (Requirement 10.2; legacy ADR 0017).

The id is derived from the evidence's location only (case, material, material
version, passage, code-point span), never from rules, categories or quotes, so
a stored id survives a rules change and the same sentence always gets the same
id. The scheme is byte-for-byte the legacy one so existing stored ids stay valid.
"""

from __future__ import annotations

import hashlib


def evidence_id(
    case_id: str,
    material_id: str,
    material_version: int,
    passage_id: str,
    start: int,
    end: int,
) -> str:
    """Stable id derived from the location only (never rules or category)."""
    payload = "\x1f".join(
        (case_id, material_id, str(material_version), passage_id, str(start), str(end))
    )
    return "ev_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
