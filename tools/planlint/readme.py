"""README figure agreement (requirements 2.6, 8.3).

The three READMEs must state the same figures, and those figures must match
the source files under ``references/`` and ``fixtures/``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping

from tools.planlint.finding import Finding

RULE_MISSING = "readme-figure-missing"
RULE_DISAGREE = "readme-figure-disagree"
RULE_EXPECTED = "readme-figure-expected"
RULE_SOURCE = "readme-figure-source"

#: Figures required by AGENTS.md.
EXPECTED_FIGURES: dict[str, int] = {
    "queries": 4,
    "deduped": 35,
    "studies": 9,
    "assessment": 4,
    "documentation": 5,
    "cases": 2,
    "variants": 3,
}

_WORDS = {
    **{c: i for i, c in enumerate("零一二三四五六七八九十")},
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_NUM = r"(\d+|[一二三四五六七八九十]|one|two|three|four|five|six|seven|eight|nine|ten)"

# One pattern per figure, covering the zh-Hant, zh-Hans and English wording.
_FIGURE_PATTERNS: dict[str, re.Pattern[str]] = {
    "queries": re.compile(_NUM + r"\s*(?:次查[询詢]|quer(?:y|ies)\b)", re.IGNORECASE),
    "deduped": re.compile(r"\*\*" + _NUM + r"\s*(?:筆|条|條|deduplicated)", re.IGNORECASE),
    "studies": re.compile(r"\*\*" + _NUM + r"\s*(?:項研究|项研究|studies)\*\*", re.IGNORECASE),
    "assessment": re.compile(_NUM + r"\s*(?:項兒童|项儿童|on child)", re.IGNORECASE),
    "documentation": re.compile(_NUM + r"\s*(?:項\s*AI|项\s*AI|on AI)", re.IGNORECASE),
    "cases": re.compile(r"\*\*" + _NUM + r"\s*(?:例|original)", re.IGNORECASE),
    "variants": re.compile(r"\*\*" + _NUM + r"\s*(?:組|组|paired)", re.IGNORECASE),
}


def _to_int(token: str) -> int:
    lowered = token.lower()
    return int(lowered) if lowered.isdigit() else _WORDS[lowered]


def extract_figures(text: str) -> dict[str, int]:
    """Return the first number found for each figure; absent figures are omitted."""
    found: dict[str, int] = {}
    for name, pattern in _FIGURE_PATTERNS.items():
        match = pattern.search(text)
        if match is not None:
            found[name] = _to_int(match.group(1))
    return found


def check_readme_figures(
    texts: Mapping[str, str],
    expected: Mapping[str, int] = EXPECTED_FIGURES,
) -> list[Finding]:
    """Check every figure in each README against ``expected`` and across READMEs.

    ``texts`` maps a README path to its text.
    """
    findings: list[Finding] = []
    per_file = {path: extract_figures(text) for path, text in texts.items()}
    for path, figures in sorted(per_file.items()):
        for name, want in expected.items():
            got = figures.get(name)
            if got is None:
                findings.append(Finding(path, 1, RULE_MISSING, f"figure '{name}' not found", name))
            elif got != want:
                findings.append(
                    Finding(
                        path,
                        1,
                        RULE_EXPECTED,
                        f"figure '{name}' is {got}, AGENTS.md requires {want}",
                        name,
                    )
                )
    for name in expected:
        values = {path: f[name] for path, f in per_file.items() if name in f}
        if len(set(values.values())) > 1:
            detail = ", ".join(f"{p}={v}" for p, v in sorted(values.items()))
            first = sorted(values)[0]
            findings.append(
                Finding(first, 1, RULE_DISAGREE, f"figure '{name}' differs: {detail}", name)
            )
    return findings


def source_figures(
    ledger_json: str,
    cases_json: str,
    variants_json: str,
    assessment_matrix: str,
    documentation_matrix: str,
) -> dict[str, int]:
    """Count the figures from their source files' contents."""
    ledger = json.loads(ledger_json)
    assessment = len(set(re.findall(r"^\|\s*(A\d+)\.", assessment_matrix, re.MULTILINE)))
    documentation = len(set(re.findall(r"^\|\s*(D\d+)\s*\|", documentation_matrix, re.MULTILINE)))
    return {
        "queries": len(ledger["query_runs"]),
        "deduped": int(ledger["unique_records"]),
        "assessment": assessment,
        "documentation": documentation,
        "studies": assessment + documentation,
        "cases": len(json.loads(cases_json)["cases"]),
        "variants": len(json.loads(variants_json)["variants"]),
    }


def check_figures_against_sources(
    expected: Mapping[str, int], sources: Mapping[str, int]
) -> list[Finding]:
    """Report each required figure whose source-file count differs."""
    findings: list[Finding] = []
    for name, want in expected.items():
        got = sources.get(name)
        if got != want:
            findings.append(
                Finding(
                    "references",
                    1,
                    RULE_SOURCE,
                    f"figure '{name}': source files give {got}, required {want}",
                    name,
                )
            )
    return findings
