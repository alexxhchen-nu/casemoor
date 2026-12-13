# Requirements Document

## Introduction

This spec retires the Legacy_System, renames the product from psychtool to Casemoor, audits the public git history, and cleans up the repository. It follows the user-approved plan in `.agents/tasks/rename-to-casemoor-plan.md`, updated for the state after the rebuild (PR #27): the legacy implementation is removed before the rename (option A), the default database file becomes `casemoor.db` with a migration prompt, and the public history is audited before the remote rename.

The rebuild's guardrails stay in force: no HIPAA, clinical-validity or model-performance claims; synthetic data only; `fake` default profile; `http` loopback-only and `real` local-only rules unchanged.

## Glossary

- **Legacy_System**: The `psychtool/` package, the `web/` app and the `psychtool-legacy*` entry points.
- **Rebuilt_Package**: The `psychtool_next/` package, renamed to `casemoor/` by this spec.
- **Oracle_Fixtures**: Frozen expected outputs recorded from the Legacy_System, replacing live calls in differential and parity tests.
- **History_Audit**: A read-only scan of every commit reachable on the remote for secrets, real patient data and restricted assessment content.
- **Old_Name**: Any of `psychtool`, `Psychtool`, `PSYCHTOOL`, `psych-tools`, `psych_tool`, `psychtool_next`.
- **Historical_Record**: Existing ADRs and existing `WORKLOG.md` entries, which keep their original text.

## Requirements

### Requirement 1: Public history audit

**User Story:** As the repository owner, I want the public history checked before the rename, so that I know whether anything sensitive is already published.

#### Acceptance Criteria

1. THE History_Audit SHALL scan every commit reachable from all remote branches and tags with gitleaks and with pattern checks for identifier kinds listed in `references/redaction.md`.
2. THE History_Audit SHALL check for files whose names or content match restricted material categories in `references/assessment-materials-boundaries.md`.
3. THE History_Audit SHALL report each finding with commit, path and rule, and SHALL NOT print the matched value.
4. IF the History_Audit finds a likely secret or real data, THEN THE Rebuild SHALL stop and ask the user before any history rewrite or remote change.
5. THE History_Audit SHALL NOT rewrite history.

### Requirement 2: Repository cleanup

**User Story:** As a maintainer, I want stale files and branches removed or archived, so that the repository reflects its current state.

#### Acceptance Criteria

1. THE cleanup SHALL delete untracked scratch outputs under `.scratch/` (screenshots and loose `.txt` files) and SHALL add ignore rules so such outputs are not committed.
2. THE cleanup SHALL keep `.scratch/first-workflow/` and any path that `docs/agents/issue-tracker.md` defines as the local issue tracker.
3. THE cleanup SHALL list local and remote branches already merged into `main`, and SHALL delete them only after the user confirms the list.
4. THE cleanup SHALL move superseded plans and specs to `docs/archive/` with a note naming what superseded them, and SHALL update every link to the moved files.
5. THE cleanup SHALL NOT delete any file under `.agents/` or any file the cleanup did not create.

### Requirement 3: Retire the Legacy_System

**User Story:** As a maintainer, I want one implementation in the repository, so that the rename and future work touch a single package.

#### Acceptance Criteria

1. THE Rebuild SHALL record Oracle_Fixtures from the Legacy_System for every differential and parity test that calls legacy code, before removing it.
2. WHEN Oracle_Fixtures exist, THE differential and parity tests SHALL compare against them and SHALL NOT import the Legacy_System.
3. THE Rebuild SHALL remove `psychtool/`, `web/`, the legacy tests, the `psychtool-legacy` and `psychtool-legacy-server` entry points, and the legacy CI steps.
4. THE LegacyImporter SHALL keep reading legacy databases and JSON workspaces without importing the Legacy_System package, and its tests SHALL use committed synthetic legacy fixtures.
5. WHEN the Legacy_System is removed, THE full test suite, the import contracts and planlint SHALL pass.

### Requirement 4: Rename to Casemoor

**User Story:** As the owner, I want the product, package, commands and settings named Casemoor, so that the name is consistent everywhere.

#### Acceptance Criteria

1. THE Rebuilt_Package SHALL be named `casemoor`, the project name in `pyproject.toml` SHALL be `casemoor`, and the entry points SHALL be `casemoor` and `casemoor-server`.
2. THE environment variables SHALL use the `CASEMOOR_` prefix, and THE code SHALL NOT read any `PSYCHTOOL_` variable.
3. IF a `PSYCHTOOL_` variable is set at startup, THEN THE CLI and server SHALL print a fixed warning naming the variable and its `CASEMOOR_` replacement, and SHALL NOT use its value.
4. THE startup banner, dashboard title, web page title and UI brand text SHALL say Casemoor.
5. THE import contracts and planlint rules that guarded against the legacy package SHALL be updated or removed so that none refers to a package that no longer exists.
6. THE three READMEs, SVG assets, `AGENTS.md`, `GLOSSARY.md`, `CODING_STANDARDS.md`, `REVIEW.md`, `DESIGN.md`, `PRODUCT.md`, `STRATEGY.md`, `HANDOFF.md` and `docs/agents/*` SHALL use the new name, and Historical_Record entries SHALL keep their original text.
7. `AGENTS.md` SHALL describe the repository as the public repository `alexxhchen-nu/casemoor`.
8. THE Rebuild SHALL add an ADR recording the rename, the scope, the environment-variable decision and the limits of the name search.
9. WHEN the rename is complete, a search for Old_Name outside Historical_Record, the new ADR and archived documents SHALL return no results, and THE Quality_Gate SHALL enforce this.

### Requirement 5: Database file rename and migration prompt

**User Story:** As a user with local data, I want my existing database found after the rename, so that I do not lose work.

#### Acceptance Criteria

1. THE default database path SHALL be `local-data/casemoor.db`, and `CASEMOOR_DB_PATH` SHALL override it.
2. WHEN the default database does not exist and `local-data/psychtool_next.db` exists, THE CLI and server SHALL show a fixed message telling the user how to migrate, and SHALL NOT open, move or modify the old file.
3. THE CLI SHALL provide a migrate command that copies `psychtool_next.db` to `casemoor.db` after the read-only store check, verifies the copy, and leaves the old file in place.
4. IF the target file already exists, THEN THE migrate command SHALL refuse without writing.

### Requirement 6: Remote rename

**User Story:** As the owner, I want the GitHub repository renamed only after I review the result.

#### Acceptance Criteria

1. THE Rebuild SHALL push the rename on a branch, open a pull request, and show the diff summary and verification results to the user.
2. WHEN the user confirms, THE Rebuild SHALL rename the GitHub repository to `casemoor`, update the `origin` URL, and verify that the old URL redirects.
3. THE Rebuild SHALL record the actual commit ids and push results in `WORKLOG.md`.
