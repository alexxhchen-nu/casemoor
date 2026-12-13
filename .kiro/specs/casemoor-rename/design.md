# Design Document

## Overview

Four stages run in order, each on its own commits on one branch `rename/casemoor`:

1. **Audit** the public history (read-only). Stop and ask if anything sensitive is found.
2. **Clean up**: scratch files, ignore rules, archive superseded docs, list merged branches (delete only after confirmation).
3. **Retire legacy**: freeze legacy outputs into Oracle_Fixtures, switch differential and parity tests to them, remove `psychtool/`, `web/` and legacy entry points, keep LegacyImporter working on committed synthetic legacy fixtures.
4. **Rename**: `psychtool_next` → `casemoor`, `PSYCHTOOL_*` → `CASEMOOR_*` with a warning for old variables, database file `casemoor.db` with a migration prompt and command, docs and assets, then a planlint rule that forbids the old name outside Historical_Record.

The remote repository is renamed last, after the user reviews the PR.

Key decisions:
- **Oracle_Fixtures before removal.** Differential tests currently call legacy functions. Their outputs are recorded once into JSON under `tests/fixtures/oracle/` and compared byte-for-byte. Recording uses the same corpus the tests use today, so coverage does not shrink.
- **Parity suite after legacy.** `tests/parity` keeps running against the rebuilt server only; the `PSYCHTOOL_IMPL` switch is removed. The one intentional difference (R4.7 blocked state) becomes a normal assertion of the new behaviour.
- **Capability router.** With one implementation, `capabilities.json` and the router no longer choose anything. They are removed together with the planlint review-entry check's dependency on them; the review rule stays for future work by reading WORKLOG only. This is recorded in the rename ADR.
- **Old variables warn, never apply.** Silently ignoring `PSYCHTOOL_PROFILE=real` would downgrade safety only if the new default were less safe; the default is `fake`, so the risk is a user believing a setting is active. A fixed warning removes that confusion.
- **Database migration copies, never moves.** The old file is left untouched; the copy is verified with the read-only store check and a row-count comparison.
- **Old-name guard.** A new planlint rule scans tracked files for Old_Name, excluding `docs/adr/0001`–`0029`, `WORKLOG.md` entries dated before the rename, `docs/archive/`, the rename ADR and `tools/planlint/baseline.txt`.

## Architecture

```mermaid
flowchart LR
  A[History audit] -->|clean or user ok| B[Cleanup]
  B --> C[Record oracle fixtures]
  C --> D[Remove legacy]
  D --> E[Rename package, env, DB, docs]
  E --> F[PR + CI]
  F -->|user confirms| G[gh repo rename]
```

## Components and Interfaces

- `tools/history_audit/` (script, not shipped): runs `gitleaks git --log-opts=--all` and pattern checks over `git log --all -p`, prints `commit path rule` only.
- `tests/fixtures/oracle/*.json` + `tests/oracle_record.py` (one-time recorder, deleted with legacy) .
- `tests/fixtures/legacy_store/`: committed synthetic legacy SQLite v9 and JSON workspace files for LegacyImporter tests.
- `casemoor/adapters/store/location.py`: default `local-data/casemoor.db`, `CASEMOOR_DB_PATH`, `detect_previous_store()`.
- `casemoor/interfaces/cli`: `casemoor db migrate` command; startup warning for `PSYCHTOOL_*`.
- `tools/planlint/old_name.py`: Old_Name guard.

## Data Models

Oracle fixture file: `{"function": str, "cases": [{"input": ..., "output": ...}]}`; inputs and outputs are synthetic.

## Error Handling

- Audit findings never echo the matched value.
- Migration refuses if the target exists, if the source fails the store check, or if row counts differ after copy; it never deletes the source.
- Old-variable warning text is fixed and names only the variable.

## Testing Strategy

Example-based tests for the migration command, the warning, the location resolver and the planlint rule; mutation checks with `python -B` on the migration refusal and the old-variable non-use. Full suite, parity, web2 e2e and CI must pass after each stage. No property tests are added in this spec.
