"""Category and role suggestion rules (Requirement 10.2; legacy ADR 0015).

Every evidence item gets one suggested category and a short reason, for the
clinician's judgement and never as a conclusion. The keyword tables are the
legacy ``rule-1`` tables: plain alternation, first match wins, case-insensitive,
matched directly against the stored quote so each keyword is a verbatim
substring of the source text.

Invariants:

- the reason quotes the exact matched keyword (capped at 40 characters) and the
  whole reason stays within 140 characters;
- when no keyword matches, the suggestion is ``uncategorized``, never a guess and
  never ``other`` (``other`` is only for the clinician to choose);
- role is separate from category; with no matching keyword it is ``to_confirm``.
"""

from __future__ import annotations

import re
from typing import Final, NamedTuple

# Bumped whenever the keyword tables change; persisted on every evidence row.
RULES_VERSION: Final = "rule-1"

CATEGORY_KEYS: Final[frozenset[str]] = frozenset(
    {
        "family_history",
        "medical_history",
        "test_results",
        "behavioral_observations",
        "development_school",
        "daily_living",
        "other",
        "uncategorized",
    }
)
ROLE_KEYS: Final[frozenset[str]] = frozenset(
    {"school", "caregiver", "medical_record", "clinician", "client", "to_confirm"}
)

MAX_KEYWORD_LENGTH: Final = 40
MAX_REASON_LENGTH: Final = 140

UNCATEGORIZED_REASON: Final = (
    "No words in the text indicate a category, so the system does not choose for you."
)
ROLE_CONFIRM_REASON: Final = "Nothing in the text says who provided it; please confirm."
CLINICIAN_CATEGORY_REASON: Final = "You chose this category."
CLINICIAN_ROLE_REASON: Final = "You chose this source role."


class CategoryRule(NamedTuple):
    key: str
    label: str
    pattern: re.Pattern[str]


class RoleRule(NamedTuple):
    key: str
    label: str
    pattern: re.Pattern[str]


class CategorizeRules(NamedTuple):
    """One versioned rule set; tests swap it to prove ids survive a rules change."""

    version: str
    categories: tuple[CategoryRule, ...]
    roles: tuple[RoleRule, ...]


def _kw(alternation: str) -> re.Pattern[str]:
    return re.compile(f"(?:{alternation})", re.IGNORECASE)


_CATEGORY_TABLE: Final[tuple[tuple[str, str, re.Pattern[str]], ...]] = (
    (
        "family_history",
        "Family history",
        _kw(
            r"\b(father|uncle|aunt|grand(mother|father|parents?)|siblings?|brother"
            r"|sister|cousin|family history)\b"
            r"|舅舅|姑姑|叔叔|外公|外婆|爷爷|奶奶|家族|亲属"
        ),
    ),
    (
        "medical_history",
        "Medical history",
        _kw(
            r"\b(hospital\w*|medication|medicine|allerg\w*|surgery|premature"
            r"|clinic|head injury|seizures?)\b"
            r"|医院|住院|早产|服药|过敏|手术|病史"
        ),
    ),
    (
        "test_results",
        "Test results",
        _kw(r"\b(index|scores?|percentile|standard score|scaled score)\b|指数|分数|百分位|得分"),
    ),
    (
        "behavioral_observations",
        "Behavioral observations",
        _kw(r"\b(during testing|observed|testing session|in the session)\b|测评中|施测|观察到"),
    ),
    (
        "development_school",
        "Development & school",
        _kw(
            r"\b(school|teacher\w*|class(room)?|grades?|homework|read\w*|spell\w*"
            r"|writ\w*|math|walk\w*|talk\w*|speech)\b"
            r"|学校|老师|成绩|作业|阅读|朗读|年级|上课|课堂"
        ),
    ),
    (
        "daily_living",
        "Daily living & function",
        _kw(
            r"\b(sleep\w*|asleep|bed(time)?|friends?|classmates|peers|chores"
            r"|meals?|phone|routine|mood|irritable|dress\w*)\b"
            r"|睡|吃饭|朋友|同学|家务|自理|作息|手机|心情"
        ),
    ),
)

_ROLE_TABLE: Final[tuple[tuple[str, str, re.Pattern[str]], ...]] = (
    ("school", "School", _kw(r"\bteacher|\bschool\b|老师|学校|班主任")),
    (
        "caregiver",
        "Caregiver",
        _kw(
            r"\b(mother|father|parent|caregiver|grandparent)s? (reports?|says|said|notes?)\b"
            r"|母亲称|父亲称|家长"
        ),
    ),
    ("medical_record", "Medical record", _kw(r"\bmedical record|\bhospital record|病历")),
    ("clinician", "Clinician", _kw(r"\bduring testing\b|\bobserved\b|测评中|施测|观察到")),
    # Only the bare "I" is case-sensitive; the other client keywords are not.
    (
        "client",
        "Client",
        re.compile(
            r"\bthe client says\b|\bclient reports\b|(?-i:\bI\b)|来访者说",
            re.IGNORECASE,
        ),
    ),
)


def default_rules() -> CategorizeRules:
    """The built-in ``rule-1`` tables."""
    return CategorizeRules(
        version=RULES_VERSION,
        categories=tuple(CategoryRule(*row) for row in _CATEGORY_TABLE),
        roles=tuple(RoleRule(*row) for row in _ROLE_TABLE),
    )


def _keyword_in(pattern: re.Pattern[str], quote: str) -> str | None:
    match = pattern.search(quote)
    return None if match is None else match.group(0)


def suggest_category(quote: str, rules: CategorizeRules | None = None) -> tuple[str, str, str]:
    """Suggest ``(key, label, reason)`` for one verbatim quote.

    First matching table row wins. No match gives ``uncategorized`` with the
    fixed reason; the rules never emit ``other``.
    """
    rules = rules or default_rules()
    for rule in rules.categories:
        keyword = _keyword_in(rule.pattern, quote)
        if keyword is None:
            continue
        shown = keyword[:MAX_KEYWORD_LENGTH]
        reason = f"The text mentions “{shown}”, which relates to “{rule.label}”."
        return rule.key, rule.label, reason[:MAX_REASON_LENGTH]
    return "uncategorized", "Uncategorized", UNCATEGORIZED_REASON


def suggest_role(quote: str, rules: CategorizeRules | None = None) -> tuple[str, str, str]:
    """Suggest ``(key, label, reason)`` for who provided the text."""
    rules = rules or default_rules()
    for rule in rules.roles:
        keyword = _keyword_in(rule.pattern, quote)
        if keyword is None:
            continue
        shown = keyword[:MAX_KEYWORD_LENGTH]
        reason = f"The text says “{shown}”."
        return rule.key, rule.label, reason[:MAX_REASON_LENGTH]
    return "to_confirm", "To confirm", ROLE_CONFIRM_REASON


def evidence_labels() -> tuple[dict[str, str], dict[str, str]]:
    """Display labels for category and role keys, including fallback keys."""
    rules = default_rules()
    categories = {rule.key: rule.label for rule in rules.categories}
    categories["uncategorized"] = "Uncategorized"
    categories["other"] = "Other"
    roles = {rule.key: rule.label for rule in rules.roles}
    roles["to_confirm"] = "To confirm"
    return categories, roles
