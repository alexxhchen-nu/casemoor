"""Unverified-claim linter (requirements 2.5, 4.11, 8.2).

A line is flagged when it claims HIPAA compliance, clinical validity, model
performance, a test pass count or coverage, unless it carries same-change
evidence or the claim is negated.

Evidence means, on the same line, either a backticked command followed by an
arrow or colon (a recorded command result) or an explicit evidence marker such as
"Evidence:" (Chinese forms with a full-width colon are accepted too). Negation
means a negation word in the same clause (clauses end at sentence-ending
punctuation or a line break). This is a heuristic: a negation word anywhere in
the clause suppresses the finding, which favors false negatives over false
alarms on policy text such as "不得声称 HIPAA 合规".
"""

from __future__ import annotations

import re

from tools.planlint.finding import Finding

RULE_HIPAA = "claim-hipaa"
RULE_CLINICAL = "claim-clinical"
RULE_PERFORMANCE = "claim-performance"
RULE_TEST_COUNT = "claim-test-count"
RULE_COVERAGE = "claim-coverage"

_FLAGS = re.IGNORECASE

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        RULE_HIPAA,
        re.compile(
            r"HIPAA\s*(?:合規|合规|compliant|compliance|certified|認證|认证)|符合\s*HIPAA",
            _FLAGS,
        ),
    ),
    (
        RULE_CLINICAL,
        re.compile(
            r"臨床有效|临床有效|clinically\s+valid|clinical\s+validity|臨床驗證|临床验证",
            _FLAGS,
        ),
    ),
    (
        RULE_PERFORMANCE,
        re.compile(
            r"(?:準確率|准确率|精確率|精确率|召回率|\baccuracy\b|\bF1\b|\brecall\b|\bprecision\b)\D{0,10}\d"
            r"|outperform|state-of-the-art|模型性能(?:優|优|達|达)",
            _FLAGS,
        ),
    ),
    (
        RULE_TEST_COUNT,
        re.compile(
            r"\d+\s*(?:pass(?:ed)?\b|tests?\s+pass(?:ed)?\b|通過|通过)|(?:測試|测试)通[過过]\s*\d+",
            _FLAGS,
        ),
    ),
    (
        RULE_COVERAGE,
        re.compile(
            r"(?:覆蓋率|覆盖率|coverage)\D{0,10}\d+(?:\.\d+)?\s*%"
            r"|\d+(?:\.\d+)?\s*%\s*(?:覆蓋|覆盖|coverage)",
            _FLAGS,
        ),
    ),
)

_EVIDENCE = re.compile(
    r"`[^`]+`\s*(?:→|->|=>|[:\uff1a])|(?:證據|证据|evidence)\s*[:\uff1a]", _FLAGS
)
_NEGATION = re.compile(
    r"不得|不能|不會|不会|不是|不|没有|沒有|未|無|无|尚未|禁止|非"
    r"|\bnot\b|\bno\b|\bnever\b|\bwithout\b|\bcannot\b|n't\b",
    _FLAGS,
)
_CLAUSE_END = re.compile(r"[。\uff1b;!?\uff01\uff1f]|\.(?:\s|$)")


def _clauses(line: str) -> list[str]:
    return [part for part in _CLAUSE_END.split(line) if part.strip()]


def check_claims(text: str, path: str) -> list[Finding]:
    """Flag unverified, un-negated claims. Code fences are skipped."""
    findings: list[Finding] = []
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence or _EVIDENCE.search(line):
            continue
        for clause in _clauses(line):
            if _NEGATION.search(clause):
                continue
            for rule, pattern in _PATTERNS:
                match = pattern.search(clause)
                if match is not None:
                    findings.append(
                        Finding(
                            path,
                            number,
                            rule,
                            f"unverified claim without same-change evidence: {match.group(0)!r}",
                            line.strip(),
                        )
                    )
    return findings
