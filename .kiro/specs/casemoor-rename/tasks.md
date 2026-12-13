# Implementation Plan: casemoor-rename

## Overview

Audit, clean up, retire the legacy implementation, then rename to Casemoor. All work is on branch `rename/casemoor`. Two steps need the user's confirmation during execution: deleting merged branches (2.3) and renaming the GitHub repository (6.2).

## Tasks

- [x] 1. Audit the public history
  - [x] 1.1 Scan every remote commit with gitleaks and identifier and restricted-material pattern checks, report commit, path and rule without values, and stop for the user if anything is found
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

- [x] 2. Clean up the repository
  - [x] 2.1 Delete untracked scratch outputs under `.scratch/` and add ignore rules, keeping `.scratch/first-workflow/` and `.agents/`
    - _Requirements: 2.1, 2.2, 2.5_
  - [x] 2.2 Move superseded plans and specs to `docs/archive/` with a superseded-by note and update every link to them
    - _Requirements: 2.4, 2.5_
  - [x] 2.3 List branches merged into `main`, ask the user to confirm, then delete the confirmed ones locally and on the remote
    - _Requirements: 2.3_

- [x] 3. Retire the legacy implementation
  - [x] 3.1 Record Oracle_Fixtures from the legacy code for every differential and parity test that calls it, and switch those tests to the fixtures
    - _Requirements: 3.1, 3.2_
  - [x] 3.2 Commit synthetic legacy store fixtures and switch LegacyImporter tests to them
    - _Requirements: 3.4_
  - [x] 3.3 Remove `psychtool/`, `web/`, legacy tests, legacy entry points, the parity implementation switch, the capability router and legacy CI steps, and keep all checks green
    - _Requirements: 3.3, 3.5_

- [x] 4. Checkpoint: single implementation
  - Ensure the full suite, parity, import contracts, planlint and web2 e2e pass; ask the user if questions arise.

- [x] 5. Rename to Casemoor
  - [x] 5.1 Rename `psychtool_next` to `casemoor`, the project and entry points, the `CASEMOOR_` variables with a fixed warning for `PSYCHTOOL_` variables, and brand text in banner, dashboard and web2
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_
  - [x] 5.2 Change the default database to `local-data/casemoor.db` with a migration prompt and a `casemoor db migrate` command that copies and verifies
    - _Requirements: 5.1, 5.2, 5.3, 5.4_
  - [x] 5.3 Rename in documents and SVG assets, correct the repository description in `AGENTS.md`, keep Historical_Record text, and add the rename ADR
    - _Requirements: 4.6, 4.7, 4.8_
  - [x] 5.4 Add a planlint rule that forbids Old_Name outside Historical_Record, the rename ADR and archived documents
    - _Requirements: 4.9_

- [ ] 6. Ship
  - [ ] 6.1 Push the branch, open a PR, wait for CI and report the diff summary and verification results
    - _Requirements: 6.1, 6.3_
  - [ ] 6.2 After user confirmation, rename the GitHub repository, update `origin`, verify the redirect, merge and record results
    - _Requirements: 6.2, 6.3_

## Notes

- History is never rewritten by this spec. If the audit finds sensitive content, the user decides what to do.
- Linux visual baselines and the optional property tests from `psychtool-redesign` remain open and are not part of this spec.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["2.1", "2.2"] },
    { "id": 2, "tasks": ["2.3", "3.1", "3.2"] },
    { "id": 3, "tasks": ["3.3"] },
    { "id": 4, "tasks": ["4"] },
    { "id": 5, "tasks": ["5.1"] },
    { "id": 6, "tasks": ["5.2", "5.3"] },
    { "id": 7, "tasks": ["5.4"] },
    { "id": 8, "tasks": ["6.1"] },
    { "id": 9, "tasks": ["6.2"] }
  ]
}
```
