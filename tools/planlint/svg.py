"""Static SVG rules (requirements 8.3, 8.4).

An SVG must have ``viewBox``, a rounded ``rx``, and a ``<title>``. It must not
contain a script, ``foreignObject``, an external font or any network reference.
The ``xmlns`` namespace URI is not a network reference.
"""

from __future__ import annotations

import re

from tools.planlint.finding import Finding

RULE_VIEWBOX = "svg-viewbox"
RULE_RX = "svg-rx"
RULE_TITLE = "svg-title"
RULE_SCRIPT = "svg-script"
RULE_FOREIGN = "svg-foreign-object"
RULE_EXTERNAL = "svg-external"

_FLAGS = re.IGNORECASE
_XMLNS = re.compile(r"""\sxmlns(?::\w+)?\s*=\s*(?:"[^"]*"|'[^']*')""", _FLAGS)
_VIEWBOX = re.compile(r"<svg\b[^>]*\sviewBox\s*=", _FLAGS)
_RX = re.compile(r"\srx\s*=", _FLAGS)
_TITLE = re.compile(r"<title\b[^>]*>[^<]*\S[^<]*</title>", _FLAGS)
_SCRIPT = re.compile(r"<script\b", _FLAGS)
_FOREIGN = re.compile(r"<foreignObject\b", _FLAGS)
_NETWORK = re.compile(r"https?://|(?<![\w:])//[\w.-]+/|@import\b|<link\b", _FLAGS)
_HREF = re.compile(r"""\b(?:xlink:)?href\s*=\s*["']\s*(?!#|data:)""", _FLAGS)
_FONT_FACE = re.compile(r"@font-face\b", _FLAGS)


def _line_of(text: str, match: re.Match[str]) -> int:
    return text.count("\n", 0, match.start()) + 1


def check_svg(text: str, path: str) -> list[Finding]:
    """Return findings for one SVG document."""
    findings: list[Finding] = []

    def add(line: int, rule: str, message: str) -> None:
        findings.append(Finding(path, line, rule, message, rule))

    if not _VIEWBOX.search(text):
        add(1, RULE_VIEWBOX, "missing viewBox on <svg>")
    if not _RX.search(text):
        add(1, RULE_RX, "missing rx (rounded corners)")
    if not _TITLE.search(text):
        add(1, RULE_TITLE, "missing non-empty <title>")
    for pattern, rule, message in (
        (_SCRIPT, RULE_SCRIPT, "<script> is not allowed"),
        (_FOREIGN, RULE_FOREIGN, "<foreignObject> is not allowed"),
        (_FONT_FACE, RULE_EXTERNAL, "@font-face is not allowed"),
        (_NETWORK, RULE_EXTERNAL, "network reference, @import or <link> is not allowed"),
        (_HREF, RULE_EXTERNAL, "href must point to an in-document #id or data: URI"),
    ):
        # Blank out xmlns values but keep newlines so line numbers stay right.
        scrubbed = _XMLNS.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
        match = pattern.search(scrubbed)
        if match is not None:
            add(_line_of(scrubbed, match), rule, message)
    return findings
