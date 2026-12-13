"""Command line entry: ``python -m tools.planlint``."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from tools.planlint.adr import check_adr_sequence
from tools.planlint.claims import check_claims
from tools.planlint.finding import Finding
from tools.planlint.legacy_imports import collect_legacy_imports
from tools.planlint.links import check_language_switch, check_links
from tools.planlint.old_name import collect_old_names
from tools.planlint.readme import (
    EXPECTED_FIGURES,
    check_figures_against_sources,
    check_readme_figures,
    source_figures,
)
from tools.planlint.solutions import check_review_entries, check_solution_note
from tools.planlint.svg import check_svg
from tools.planlint.tokens import check_tokens
from tools.planlint.worklog import check_worklog

README_FILES = ("README.md", "README.zh-CN.md", "README.en.md")
BASELINE_PATH = "tools/planlint/baseline.txt"
CLAIM_FILES = (
    "README.md",
    "README.en.md",
    "README.zh-CN.md",
    "AGENTS.md",
    "DESIGN.md",
    "WORKLOG.md",
)


def parse_baseline(text: str) -> set[tuple[str, str, str]]:
    """Parse ``rule<TAB>path<TAB>key`` lines. ``#`` lines and blanks are ignored."""
    entries: set[tuple[str, str, str]] = set()
    for raw in text.splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        parts = raw.split("\t", 2)
        if len(parts) == 3:
            entries.add((parts[0], parts[1], parts[2]))
    return entries


def collect_docs(root: Path, css_path: str | None = None) -> list[Finding]:
    """README figures, links, SVG rules and (when ``css_path`` is given) tokens."""
    findings: list[Finding] = []

    def read(rel: str) -> str:
        return (root / rel).read_text(encoding="utf-8")

    readmes = {n: read(n) for n in README_FILES if (root / n).is_file()}
    findings += check_readme_figures(readmes)
    findings += check_language_switch(readmes, README_FILES)
    for name, text in readmes.items():
        findings += check_links(text, name, lambda rel: (root / rel).exists())
    source_files = (
        "references/empirical-search-ledger.json",
        "fixtures/adolescent-background.json",
        "fixtures/source-fidelity-variants.json",
        "references/assessment-evidence-matrix.md",
        "references/documentation-evidence-matrix.md",
    )
    if all((root / rel).is_file() for rel in source_files):
        findings += check_figures_against_sources(
            EXPECTED_FIGURES, source_figures(*(read(rel) for rel in source_files))
        )
    svg_dir = root / "assets" / "readme"
    if svg_dir.is_dir():
        for svg in sorted(svg_dir.glob("*.svg")):
            rel = svg.relative_to(root).as_posix()
            findings += check_svg(read(rel), rel)
    if css_path is not None and (root / "DESIGN.md").is_file() and (root / css_path).is_file():
        findings += check_tokens(read("DESIGN.md"), read(css_path), "DESIGN.md", css_path)
    return findings


def collect_solutions(root: Path, cutovers: Sequence[str] = ()) -> list[Finding]:
    """Learning_Note guards, and a WORKLOG review entry for every named cut-over."""
    findings: list[Finding] = []

    def read_guard(rel: str) -> str | None:
        target = root / rel
        return target.read_text(encoding="utf-8") if target.is_file() else None

    solutions = root / "docs" / "solutions"
    if solutions.is_dir():
        for note in sorted(solutions.rglob("*.md")):
            if note.name == "README.md":
                continue
            rel = note.relative_to(root).as_posix()
            findings += check_solution_note(note.read_text(encoding="utf-8"), rel, read_guard)
    worklog = root / "WORKLOG.md"
    if cutovers and worklog.is_file():
        findings += check_review_entries(
            dict.fromkeys(cutovers, "new"), worklog.read_text(encoding="utf-8")
        )
    return findings


def list_tracked(root: Path) -> list[str]:
    """Tracked file paths from ``git ls-files``; empty when ``root`` is not a git checkout."""
    try:
        result = subprocess.run(  # noqa: S603 - fixed argument list, no shell
            ["git", "-C", str(root), "ls-files", "-z"],  # noqa: S607
            capture_output=True,
            check=False,
        )
    except OSError:
        return []
    if result.returncode != 0:
        return []
    return [p for p in result.stdout.decode("utf-8", "replace").split("\0") if p]


def collect(root: Path, css_path: str | None = None, cutovers: Sequence[str] = ()) -> list[Finding]:
    """Run every check against the repository at ``root``."""
    findings: list[Finding] = collect_docs(root, css_path)
    adr_dir = root / "docs" / "adr"
    if adr_dir.is_dir():
        findings += check_adr_sequence(p.name for p in adr_dir.iterdir() if p.is_file())
    worklog = root / "WORKLOG.md"
    if worklog.is_file():
        findings += check_worklog(worklog.read_text(encoding="utf-8"))
    findings += collect_solutions(root, cutovers)
    findings += collect_legacy_imports(root)
    findings += collect_old_names(root, list_tracked(root))
    claim_paths = [root / name for name in CLAIM_FILES]
    if adr_dir.is_dir():
        claim_paths += sorted(adr_dir.glob("*.md"))
    for path in claim_paths:
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            findings += check_claims(path.read_text(encoding="utf-8"), rel)
    return findings


def apply_baseline(
    findings: Sequence[Finding], baseline: set[tuple[str, str, str]]
) -> tuple[list[Finding], int]:
    """Return findings not in the baseline, and the count of baselined ones."""
    kept = [f for f in findings if (f.rule, f.path, f.key) not in baseline]
    return kept, len(findings) - len(kept)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="planlint")
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("--no-baseline", action="store_true", help="ignore the baseline file")
    parser.add_argument(
        "--emit-baseline",
        action="store_true",
        help="print every current finding as baseline lines and exit 0",
    )
    parser.add_argument(
        "--css", default=None, help="CSS file whose :root tokens must match DESIGN.md"
    )
    parser.add_argument(
        "--cutover",
        action="append",
        default=[],
        metavar="NAME",
        help="name of a change being cut over; WORKLOG.md must hold a Review entry for it",
    )
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    findings = collect(root, args.css, args.cutover)

    if args.emit_baseline:
        for f in findings:
            sys.stdout.write(f"{f.rule}\t{f.path}\t{f.key}\n")
        return 0

    baseline: set[tuple[str, str, str]] = set()
    baseline_file = root / BASELINE_PATH
    if not args.no_baseline and baseline_file.is_file():
        baseline = parse_baseline(baseline_file.read_text(encoding="utf-8"))
    kept, suppressed = apply_baseline(findings, baseline)
    for f in kept:
        sys.stdout.write(f.render() + "\n")
    sys.stdout.write(f"planlint: {len(kept)} finding(s), {suppressed} baselined\n")
    return 1 if kept else 0
