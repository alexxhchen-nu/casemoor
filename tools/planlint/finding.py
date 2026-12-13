"""Shared finding type for planlint checks."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    """One rule violation.

    ``key`` identifies the violation independent of line numbers (an ADR file
    name, a WORKLOG heading, or a stripped claim line), so a baseline entry
    survives edits elsewhere in the file.
    """

    path: str
    line: int
    rule: str
    message: str
    key: str

    def render(self) -> str:
        if not self.message:
            return f"{self.path}:{self.line}: {self.rule}"
        return f"{self.path}:{self.line}: {self.rule}: {self.message}"
