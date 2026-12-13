# Implementation Plan: psychtool-redesign

## Overview

Staged rebuild in Python 3.12 and TypeScript. The New_System is built in `psychtool_next/`, `tools/planlint/` and `web2/` beside the Legacy_System. Capabilities cut over one at a time after the Parity_Suite passes. Optional tasks (`*`) are property tests; core tasks are required.

## Tasks

- [x] 1. Record the legacy parity baseline
  - [x] 1.1 Record Parity_Suite tests in `tests/parity/` against the Legacy_System for case creation, upload, claim review, section editing, egress and recovery, using synthetic fixtures only
    - _Requirements: 1.1_
  - [x] 1.2 Build the `capability_router` with per-capability `legacy` or `new` settings, falling back to `legacy` when a parity check fails
    - _Requirements: 1.2, 1.3, 1.4, 1.5_

- [x] 2. Set up tooling and quality gates
  - [x] 2.1 Configure ruff, mypy strict, pytest, Hypothesis and gitleaks in `pyproject.toml`; keep `uv.lock` pinned and the `psychtool` and `psychtool-server` entry points
    - _Requirements: 3.1, 3.2, 3.7, 3.8, 7.1_
  - [x] 2.2 Configure TypeScript strict, ESLint, fast-check and Playwright in `web2/`; keep the bun lockfile
    - _Requirements: 3.3, 3.7_
  - [x] 2.3 Update `.github/workflows/ci.yml` to run lint, types, import boundaries, planlint, secret scan, backend tests, frontend tests, build and e2e on every pull request
    - _Requirements: 3.6, 3.8, 2.3_

- [x] 3. Build planlint and import boundaries
  - [x] 3.1 Implement ADR sequence, WORKLOG field and unverified-claim checks in `tools/planlint/`
    - _Requirements: 2.1, 2.4, 2.5, 4.11, 8.2_
  - [ ]* 3.2 Write property tests for ADR numbering, WORKLOG entries and unverified claims
    - **Property 1: ADR numbering is contiguous**
    - **Property 2: WORKLOG entries require all fields**
    - **Property 3: Unverified claims are rejected**
    - **Validates: Requirements 2.1, 2.4, 2.5, 4.11, 8.2**
  - [x] 3.3 Implement README figure agreement, relative link and `img src` resolution, SVG static rules, and `DESIGN.md` to `tokens.css` comparison
    - _Requirements: 2.6, 2.7, 6.13, 8.3, 8.4_
  - [ ]* 3.4 Write property tests for README agreement and links, token matching, and SVG rules
    - **Property 4: README figure agreement and link resolution**
    - **Property 17: Design tokens match DESIGN.md**
    - **Property 18: SVG static rules**
    - **Validates: Requirements 2.6, 2.7, 6.13, 8.4**
  - [x] 3.5 Add import-linter contracts for domain, application, adapters and interfaces layers
    - _Requirements: 3.4, 3.5_
  - [ ]* 3.6 Write a property test for import-boundary detection
    - **Property 5: Import boundaries**
    - **Validates: Requirements 3.4, 3.5**

  - [x] 3.7 Add `docs/solutions/` and planlint checks that each Learning_Note names an existing guard and that each `new` capability has a review entry in WORKLOG.md
    - _Requirements: 9.1, 9.3, 9.4, 9.5_

- [x] 4. Implement the domain layer
  - [x] 4.1 Implement the egress state machine with prepare, approve and send, hash check at send, and terminal states
    - _Requirements: 4.2, 4.3, 4.4, 4.5, 4.6, 4.7_
  - [ ]* 4.2 Write property tests for preview equality, approval and hash gating, and terminal-state refusal
    - **Property 7: Preview equals payload**
    - **Property 8: Send requires approval and a matching hash**
    - **Property 9: Terminal egress states refuse resend**
    - **Validates: Requirements 4.2, 4.3, 4.4, 4.5, 4.6, 4.7**
  - [x] 4.3 Implement `ProfilePolicy` with the real, synthetic `http` and `vertex` rules and the `fake` default
    - _Requirements: 4.8, 4.9, 4.10_
  - [ ]* 4.4 Write a property test for endpoint policy
    - **Property 10: Endpoint policy**
    - **Validates: Requirements 4.8, 4.9**
  - [x] 4.5 Implement section state so that editing clears approval
    - _Requirements: 5.3_
  - [ ]* 4.6 Write a property test for approval reset on edit
    - **Property 13: Editing clears approval**
    - **Validates: Requirements 5.3**

- [x] 5. Checkpoint: domain and tooling
  - Ensure lint, type checks, planlint and domain tests pass; ask the user if questions arise.

- [x] 6. Implement application and adapters
  - [x] 6.1 Implement the SQLite `CaseStore` with the case id in every key
    - _Requirements: 5.1_
  - [ ]* 6.2 Write a property test for case isolation
    - **Property 11: Case isolation**
    - **Validates: Requirements 5.1**
  - [x] 6.3 Implement `IngestUpload` with type and size validation, type-only errors and identifier processing before persistence
    - _Requirements: 4.1, 5.5_
  - [ ]* 6.4 Write property tests for upload ordering and rejection without content leakage
    - **Property 6: Upload processing precedes persistence and model calls**
    - **Property 15: Upload rejection leaks no content**
    - **Validates: Requirements 4.1, 5.5**
  - [x] 6.5 Implement `StoreModelOutput` and `SaveSection` with audit entries
    - _Requirements: 5.2, 5.4_
  - [ ]* 6.6 Write property tests for unapproved draft storage and save round trip
    - **Property 12: Model output becomes an unapproved unsaved draft**
    - **Property 14: Save round trip**
    - **Validates: Requirements 5.2, 5.4**
  - [x] 6.7 Implement `LegacyImporter` and verify it on the synthetic fixtures
    - _Requirements: 5.6_
  - [x] 6.9 Extend the `CaseStore` schema to v2 so every legacy field in the importer's `unmapped` list has a place (material metadata and paragraph text, claim attribution and category, evidence, evidence links, sentences, dimensions, section cited claims and review fields, prior versions), with a migration from v1, and write each section and its audit entry in one transaction
    - _Requirements: 5.1, 5.6, 5.7, 5.8_
  - [x] 6.10 Update `LegacyImporter` to map every field through schema v2, import `approved` requests as `prepared`, abort naming any field that still has no place, and add a v2 migration test from a v1 store
    - _Requirements: 5.6, 5.9, 5.10_
  - [x] 6.11 Rebuild in `psychtool_next/domain` the pure logic that `adapters/legacy_core.py` borrows from the legacy package (claim extraction with spans and evidence ids, category and role suggestion, protected-content screening, identifier detection and redaction, report template loading), with differential tests against the legacy functions on the synthetic fixtures
    - _Requirements: 10.2, 10.5, 4.1_
  - [x] 6.12 Rebuild the citation check and the Summary recommendation guard in `psychtool_next/domain`, keeping the narrowed referral stems and the refuse-without-rewrite rule, with differential tests against legacy `citecheck` including the false-positive phrases recorded in ADR 0021
    - _Requirements: 10.3, 10.5_
  - [x] 6.13 Replace the `legacy_core` bridge with the rebuilt modules, delete `psychtool_next/adapters/legacy_core.py`, drop the `psychtool.*` mypy override, and add an import-linter contract and a planlint rule that forbid any import of the legacy `psychtool` package from `psychtool_next`
    - _Requirements: 10.1, 3.4_
  - [ ]* 6.8 Write a property test for the migration round trip
    - **Property 16: Legacy migration round trip**
    - **Validates: Requirements 5.6**

- [x] 7. Implement interfaces
  - [x] 7.1 Build the FastAPI server with exact preview and hash responses, same-origin CSP and type-only upload errors
    - _Requirements: 4.2, 5.5, 6.8_
  - [x] 7.2 Build the Typer CLI and Textual dashboard with the startup banner, JSON-only export, and `scripts/demo.py` without a default third-party endpoint
    - _Requirements: 7.2, 7.3, 7.4_
  - [x] 7.3 Implement the local `http` transport and the `vertex` transport in `psychtool_next/adapters/transports/`, each calling `ProfilePolicy` before building a request, with mocked-client tests and a socket guard, and no ADC probing or token in config
    - _Requirements: 10.4, 4.8, 4.9_
  - [x] 7.4 Add `material add` and `claims add` to the new CLI through `IngestUpload` and the claim use cases, and wire the rebuilt screening and redaction
    - _Requirements: 10.6, 4.1_

- [x] 8. Checkpoint: backend parity
  - Run the Parity_Suite against the New_System backend; ensure all tests pass and ask the user if questions arise.

- [x] 9. Build the redesigned Workbench
  - [x] 9.1 Create `tokens.css`, the app shell with three regions, the persistent privacy banner, and no export entry
    - _Requirements: 6.1, 6.4, 6.5, 6.7, 6.8, 6.9, 6.10, 6.14_
  - [x] 9.2 Build `StatusTag`, `SectionRail`, `SectionEditor`, `SourceInspector` and `PrimaryActionBar`
    - _Requirements: 6.2, 6.3, 6.6_
  - [x] 9.3 Wire case creation, upload, claim review, section edit and the prepare, approve, send flow to the server
    - _Requirements: 6.2, 6.6, 4.3_
  - [x] 9.4 Write Playwright tests for layout, source inspector, single primary action, no export, privacy banner, keyboard path, contrast, reduced motion and transparency, and visual diff
    - _Requirements: 6.1, 6.2, 6.4, 6.5, 6.6, 6.9, 6.10, 6.11, 6.12_

- [x] 10. Cutover and documentation
  - [x] 10.1 Switch each capability to `new` in the router after its parity checks pass and record each cutover
    - _Requirements: 1.2, 1.4_
  - [x] 10.2 Update `DESIGN.md`, the three README files, ADRs and `WORKLOG.md` with only verified facts
    - _Requirements: 2.2, 2.4, 8.1, 8.2, 8.3_

  - [x] 10.3 For each capability before cutover, run a code review, record findings in WORKLOG.md, and add a test, lint rule or Learning_Note for every corrected assumption
    - _Requirements: 9.2, 9.3_

- [~] 11. Final checkpoint
  - Run all Quality_Gate checks and the Parity_Suite; ensure everything passes and ask the user if questions arise.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1", "2.2"] },
    { "id": 1, "tasks": ["1.2", "2.3", "3.1", "3.3", "3.5", "3.7", "4.1", "4.3", "4.5", "6.1"] },
    { "id": 2, "tasks": ["3.2", "3.4", "3.6", "4.2", "4.4", "4.6", "6.2"] },
    { "id": 3, "tasks": ["5", "6.3", "6.5", "6.7"] },
    { "id": 4, "tasks": ["6.4", "6.6", "6.9", "9.1"] },
    { "id": 5, "tasks": ["6.10", "7.1", "7.2", "9.2"] },
    { "id": 6, "tasks": ["6.8", "8", "9.3"] },
    { "id": 7, "tasks": ["9.4", "6.11", "7.3"] },
    { "id": 8, "tasks": ["6.12", "7.4"] },
    { "id": 9, "tasks": ["6.13"] },
    { "id": 10, "tasks": ["10.3"] },
    { "id": 11, "tasks": ["10.1", "10.2"] },
    { "id": 12, "tasks": ["11"] }
  ]
}
```
