"""ADR filename sequence check (requirement 2.1)."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable

from tools.planlint.finding import Finding

RULE_NAME = "adr-name"
RULE_DUPLICATE = "adr-duplicate"
RULE_GAP = "adr-gap"

_ADR_NAME = re.compile(r"^(\d{4})-[^/\\]+\.md$")


def check_adr_sequence(filenames: Iterable[str], directory: str = "docs/adr") -> list[Finding]:
    """Require unique four-digit prefixes running from 0001 with no gaps.

    ``filenames`` are base names inside the ADR directory. Non-``.md`` files
    are ignored; a ``.md`` file without a four-digit prefix is reported.
    """
    findings: list[Finding] = []
    by_number: dict[int, list[str]] = defaultdict(list)
    for name in sorted(set(filenames)):
        if not name.lower().endswith(".md"):
            continue
        match = _ADR_NAME.match(name)
        if match is None:
            findings.append(
                Finding(
                    f"{directory}/{name}",
                    1,
                    RULE_NAME,
                    "ADR file name must look like NNNN-title.md",
                    name,
                )
            )
            continue
        by_number[int(match.group(1))].append(name)

    for number, names in sorted(by_number.items()):
        if len(names) > 1:
            findings.append(
                Finding(
                    f"{directory}/{names[1]}",
                    1,
                    RULE_DUPLICATE,
                    f"prefix {number:04d} is used by {', '.join(names)}",
                    f"{number:04d}",
                )
            )

    if by_number:
        present = set(by_number)
        for number in range(1, max(present) + 1):
            if number not in present:
                findings.append(
                    Finding(
                        directory,
                        1,
                        RULE_GAP,
                        f"missing ADR number {number:04d}",
                        f"{number:04d}",
                    )
                )
    return findings
