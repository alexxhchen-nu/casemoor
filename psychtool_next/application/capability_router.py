"""Per-capability routing between the legacy and new implementations.

A capability resolves to ``new`` only when it is configured ``new`` and its
latest parity result is green. Every other case resolves to ``legacy``, and the
resolution names the failed checks. Legacy is never disabled.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

Implementation = Literal["legacy", "new"]

LEGACY: Final[Implementation] = "legacy"
NEW: Final[Implementation] = "new"

NO_PARITY_RESULT: Final = "no parity result"
INVALID_SETTING: Final = "invalid setting"


@dataclass(frozen=True, slots=True)
class ParityCheck:
    """One named check from the Parity_Suite."""

    name: str
    passed: bool


@dataclass(frozen=True, slots=True)
class ParityResult:
    """Latest Parity_Suite outcome for one capability.

    A result with no checks is not green: nothing was verified.
    """

    checks: tuple[ParityCheck, ...]

    @property
    def failed_checks(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.checks if not c.passed)

    @property
    def green(self) -> bool:
        return bool(self.checks) and not self.failed_checks


@dataclass(frozen=True, slots=True)
class Resolution:
    """Routing decision for one capability."""

    capability: str
    configured: str | None
    active: Implementation
    failed_checks: tuple[str, ...] = ()
    reason: str = ""


def resolve(
    capability: str,
    settings: Mapping[str, str],
    parity: Mapping[str, ParityResult],
) -> Resolution:
    """Decide which implementation serves ``capability``."""
    configured = settings.get(capability)
    if configured is None or configured == LEGACY:
        return Resolution(capability, configured, LEGACY)
    if configured != NEW:
        return Resolution(capability, configured, LEGACY, reason=INVALID_SETTING)
    result = parity.get(capability)
    if result is None or not result.checks:
        return Resolution(capability, configured, LEGACY, reason=NO_PARITY_RESULT)
    if not result.green:
        failed = result.failed_checks
        return Resolution(
            capability,
            configured,
            LEGACY,
            failed_checks=failed,
            reason="parity failed: " + ", ".join(failed),
        )
    return Resolution(capability, configured, NEW)


class CapabilityRouter:
    """Resolves each capability against a config mapping and parity results."""

    def __init__(
        self,
        settings: Mapping[str, str],
        parity: Mapping[str, ParityResult] | None = None,
    ) -> None:
        self._settings = dict(settings)
        self._parity = dict(parity or {})

    def record_parity(self, capability: str, result: ParityResult) -> None:
        """Store the latest parity result, replacing any earlier one."""
        self._parity[capability] = result

    def resolve(self, capability: str) -> Resolution:
        return resolve(capability, self._settings, self._parity)

    def active(self, capability: str) -> Implementation:
        return self.resolve(capability).active

    def resolve_all(self) -> dict[str, Resolution]:
        return {name: self.resolve(name) for name in self._settings}
