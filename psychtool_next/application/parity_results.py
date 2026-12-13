"""Parity results for the capability router, read from JUnit XML (R1.2, R1.4, R10.5).

``pytest --junitxml`` (and Playwright's ``junit`` reporter) write one XML file per
run. ``psychtool_next/parity_checks.json`` maps each capability to the test class
names (prefixes) that check it. A capability is green only when every mapped
prefix matched at least one test and none of the matched tests failed, errored or
was skipped. A strict ``xfail`` is an intentional difference recorded under
Requirement 10.5; it is listed apart and does not count as a failure.

``python -m psychtool_next.application.parity_results JUNIT...`` prints the
routing decision for every capability in ``capabilities.json`` and exits 1 when a
capability set to ``new`` would not resolve to ``new``.
"""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from psychtool_next.application.capability_router import (
    CapabilityRouter,
    ParityCheck,
    ParityResult,
)

PACKAGE_DIR: Final = Path(__file__).resolve().parents[1]
CAPABILITIES_PATH: Final = PACKAGE_DIR / "capabilities.json"
CHECKS_PATH: Final = PACKAGE_DIR / "parity_checks.json"

PASSED: Final = "passed"
FAILED: Final = "failed"
XFAIL: Final = "xfail"
SKIPPED: Final = "skipped"


@dataclass(frozen=True, slots=True)
class Outcome:
    """One test case from a JUnit file."""

    classname: str
    name: str
    status: str

    @property
    def node(self) -> str:
        return f"{self.classname}::{self.name}"


def load_mapping(path: Path) -> dict[str, list[str]]:
    """Read a ``{key: [str, ...]}`` or ``{key: str}`` JSON object. Anything else is refused."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path.name}: expected a JSON object")
    out: dict[str, list[str]] = {}
    for key, value in raw.items():
        if isinstance(value, str):
            out[str(key)] = [value]
        elif isinstance(value, list) and all(isinstance(v, str) for v in value):
            out[str(key)] = list(value)
        else:
            raise ValueError(f"{path.name}: bad value for {key}")
    return out


def load_capabilities(path: Path = CAPABILITIES_PATH) -> dict[str, str]:
    """``{capability: "legacy" | "new"}`` as the router and planlint read it."""
    return {name: values[0] for name, values in load_mapping(path).items() if len(values) == 1}


def parse_junit(path: Path) -> list[Outcome]:
    root = ET.parse(path).getroot()  # noqa: S314 - local file written by our own test run
    outcomes: list[Outcome] = []
    for case in root.iter("testcase"):
        status = PASSED
        for child in case:
            if child.tag in {"failure", "error"}:
                status = FAILED
            elif child.tag == "skipped":
                kind = child.get("type", "")
                status = XFAIL if kind == "pytest.xfail" else SKIPPED
        outcomes.append(Outcome(case.get("classname", ""), case.get("name", ""), status))
    return outcomes


def results_from_outcomes(
    outcomes: Sequence[Outcome], checks: Mapping[str, Sequence[str]]
) -> dict[str, ParityResult]:
    """Group outcomes by capability. A prefix that matched nothing is a failed check."""
    results: dict[str, ParityResult] = {}
    for capability, prefixes in checks.items():
        rows: list[ParityCheck] = []
        for prefix in prefixes:
            matched = [o for o in outcomes if o.classname.startswith(prefix)]
            if not matched:
                rows.append(ParityCheck(f"{prefix}: no results", False))
                continue
            rows += [ParityCheck(o.node, o.status in {PASSED, XFAIL}) for o in matched]
        results[capability] = ParityResult(tuple(rows))
    return results


def intentional_differences(outcomes: Sequence[Outcome]) -> list[str]:
    """Strict xfail tests: differences recorded on purpose (R10.5), not failures."""
    return sorted(o.node for o in outcomes if o.status == XFAIL)


def main(argv: Sequence[str] | None = None) -> int:
    paths = [Path(a) for a in (sys.argv[1:] if argv is None else argv)]
    if not paths:
        sys.stdout.write(
            "usage: python -m psychtool_next.application.parity_results JUNIT_XML...\n"
        )
        return 2
    outcomes = [o for path in paths for o in parse_junit(path)]
    results = results_from_outcomes(outcomes, load_mapping(CHECKS_PATH))
    configured = load_capabilities()
    router = CapabilityRouter(configured, results)
    unmet = 0
    for name in sorted(configured):
        res = router.resolve(name)
        count = len(results[name].checks) if name in results else 0
        line = f"{name}: configured={res.configured} active={res.active} checks={count}"
        sys.stdout.write(line + (f" reason={res.reason}" if res.reason else "") + "\n")
        if res.configured == "new" and res.active != "new":
            unmet += 1
    for node in intentional_differences(outcomes):
        sys.stdout.write(f"intentional difference (xfail, R10.5): {node}\n")
    return 1 if unmet else 0


if __name__ == "__main__":
    raise SystemExit(main())
