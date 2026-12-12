"""``DESIGN.md`` token table against a CSS file's ``:root`` (requirement 6.13)."""

from __future__ import annotations

import re

from tools.planlint.finding import Finding

RULE_MISSING = "token-missing"
RULE_MISMATCH = "token-mismatch"
RULE_UNPARSED = "token-unparsed"

_ROW = re.compile(r"^\|(?P<names>[^|]*--[^|]*)\|(?P<values>[^|]*)\|")
_NAME = re.compile(r"`(--[\w-]+)`")
_VALUE = re.compile(r"`([^`]+)`")
_DECL = re.compile(r"(--[\w-]+)\s*:\s*([^;{}]+?)\s*(?:;|$)")
_VAR = re.compile(r"^var\(\s*(--[\w-]+)\s*\)$")
_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def normalize(value: str) -> str:
    """Lowercase and collapse whitespace so ``#FFF`` and ``#fff`` compare equal."""
    return re.sub(r"\s+", " ", value.strip().lower())


def parse_design_tokens(text: str) -> tuple[dict[str, tuple[str, int]], list[tuple[int, str]]]:
    """Parse the token table rows.

    Returns ``({name: (value, line)}, unparsed)``. A row may list several names
    and several values (same count, paired in order) or one value shared by all
    names. Rows that fit neither shape are returned as ``(line, row text)``.
    """
    tokens: dict[str, tuple[str, int]] = {}
    unparsed: list[tuple[int, str]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        match = _ROW.match(line)
        if match is None:
            continue
        names = _NAME.findall(match.group("names"))
        values = _VALUE.findall(match.group("values"))
        if not names:
            continue
        if len(values) == len(names):
            pairs = list(zip(names, values, strict=True))
        elif len(values) == 1:
            pairs = [(name, values[0]) for name in names]
        else:
            unparsed.append((number, line.strip()))
            continue
        for name, value in pairs:
            tokens[name] = (normalize(value), number)
    return tokens, unparsed


def parse_css_root(css: str) -> dict[str, tuple[str, int]]:
    """Parse custom properties of top-level ``:root`` rules.

    ``:root`` rules nested in ``@media`` are ignored. A value that is exactly
    ``var(--other)`` is resolved to the other property's value when it is
    defined at top level.
    """
    css = _COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), css)
    raw: dict[str, tuple[str, int]] = {}
    depth = 0
    selector_start = 0
    body_start = 0
    selector = ""
    for index, char in enumerate(css):
        if char == "{":
            if depth == 0:
                selector = css[selector_start:index].strip()
                body_start = index + 1
            depth += 1
        elif char == "}":
            depth = max(depth - 1, 0)
            if depth == 0:
                if selector == ":root":
                    body = css[body_start:index]
                    for decl in _DECL.finditer(body):
                        offset = body_start + decl.start()
                        raw[decl.group(1)] = (decl.group(2), css.count("\n", 0, offset) + 1)
                selector_start = index + 1
    resolved: dict[str, tuple[str, int]] = {}
    for name, (value, line) in raw.items():
        seen = {name}
        current = value
        while (ref := _VAR.match(current)) is not None and ref.group(1) in raw:
            if ref.group(1) in seen:
                break
            seen.add(ref.group(1))
            current = raw[ref.group(1)][0]
        resolved[name] = (normalize(current), line)
    return resolved


def check_tokens(
    design_text: str, css_text: str, design_path: str = "DESIGN.md", css_path: str = "tokens.css"
) -> list[Finding]:
    """Report DESIGN.md tokens that are absent from, or differ in, the CSS."""
    design, unparsed = parse_design_tokens(design_text)
    css = parse_css_root(css_text)
    findings = [
        Finding(design_path, line, RULE_UNPARSED, f"cannot pair names and values: {row}", row)
        for line, row in unparsed
    ]
    for name, (value, line) in sorted(design.items(), key=lambda item: item[1][1]):
        if name not in css:
            findings.append(
                Finding(
                    design_path, line, RULE_MISSING, f"{name} is not defined in {css_path}", name
                )
            )
        elif css[name][0] != value:
            findings.append(
                Finding(
                    design_path,
                    line,
                    RULE_MISMATCH,
                    f"{name}: DESIGN.md has '{value}', "
                    f"{css_path}:{css[name][1]} has '{css[name][0]}'",
                    name,
                )
            )
    return findings
