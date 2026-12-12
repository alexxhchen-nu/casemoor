"""Relative link and ``img src`` resolution (requirements 2.6, 2.7)."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Iterable
from urllib.parse import unquote

from tools.planlint.finding import Finding

RULE_BROKEN = "link-broken"
RULE_ESCAPE = "link-escapes-root"
RULE_SWITCH = "link-language-switch"

_FENCE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_MD_LINK = re.compile(r"\]\(\s*(<[^>]*>|[^)\s]*)[^)]*\)")
_HTML_ATTR = re.compile(r"""\b(?:src|href)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
_EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.IGNORECASE)


def extract_targets(text: str) -> list[tuple[int, str]]:
    """Return ``(line, target)`` for markdown links and HTML ``src``/``href``.

    Fenced code blocks and inline code are skipped.
    """
    targets: list[tuple[int, str]] = []
    in_fence = False
    for number, raw in enumerate(text.splitlines(), start=1):
        if _FENCE.match(raw):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = _INLINE_CODE.sub("", raw)
        for match in _MD_LINK.finditer(line):
            targets.append((number, match.group(1).strip("<>")))
        for match in _HTML_ATTR.finditer(line):
            targets.append((number, match.group(1) or match.group(2) or ""))
    return targets


def check_links(text: str, path: str, exists: Callable[[str], bool]) -> list[Finding]:
    """Report relative targets in ``text`` that do not resolve.

    ``path`` is the posix path of the document relative to the repository root.
    ``exists`` takes a posix path relative to the root and says whether a file
    or directory is there. URLs, ``mailto:`` and pure ``#anchor`` targets are
    not checked.
    """
    findings: list[Finding] = []
    base = posixpath.dirname(path)
    for line, target in extract_targets(text):
        if not target or target.startswith("#") or _EXTERNAL.match(target):
            continue
        bare = unquote(re.split(r"[#?]", target, maxsplit=1)[0])
        if not bare:
            continue
        resolved = posixpath.normpath(posixpath.join(base, bare))
        if resolved == ".." or resolved.startswith("../"):
            findings.append(
                Finding(path, line, RULE_ESCAPE, f"target leaves the repository: {target}", target)
            )
        elif not exists(resolved):
            findings.append(
                Finding(path, line, RULE_BROKEN, f"target does not exist: {target}", target)
            )
    return findings


def check_language_switch(texts: dict[str, str], names: Iterable[str]) -> list[Finding]:
    """Each README must link to every other README in ``names`` (base names)."""
    wanted = list(names)
    findings: list[Finding] = []
    for path, text in sorted(texts.items()):
        own = posixpath.basename(path)
        linked = {posixpath.basename(unquote(t.split("#")[0])) for _, t in extract_targets(text)}
        for other in wanted:
            if other != own and other not in linked:
                findings.append(
                    Finding(path, 1, RULE_SWITCH, f"missing language-switch link to {other}", other)
                )
    return findings
