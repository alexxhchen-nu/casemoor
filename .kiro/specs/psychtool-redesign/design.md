# Design Document

## Overview

The rebuild is staged, not a big-bang replacement. The New_System is built in a new package tree beside the Legacy_System. A Parity_Suite recorded from the Legacy_System decides when each capability can cut over. This is the one deliberate departure from a literal "full rewrite". The repo handles clinical-adjacent data boundaries, and a flag-day rewrite would risk silently dropping the egress and privacy invariants that `AGENTS.md` makes core.

Key decisions:
- **Stack stays Python 3.12 + TypeScript.** Existing ADRs 0002 and 0009 hold. Changing languages adds risk with no requirement behind it. If the user wants a language change, that needs a new ADR first.
- **Layered Python core with enforced boundaries.** `domain` (pure) → `application` (use cases) → `adapters` (store, transports) → `interfaces` (server, CLI, TUI). Imports flow inward only, checked by `import-linter`.
- **Egress as an explicit state machine.** `drafted → prepared → approved → sending → sent | uncertain | blocked`. No transition back to `sending` from `sent`, `uncertain` or `blocked`.
- **Design tokens as the single UI source.** One `tokens.css` file, a generated token table in `DESIGN.md`, and a test that compares them.
- **Plan discipline as code.** A `tools/planlint` package checks WORKLOG entries, ADR numbering, README figure agreement, links, SVG rules and forbidden claims.
- **Tooling:** ruff, mypy `--strict`, import-linter, pytest + Hypothesis, gitleaks; TypeScript `strict`, ESLint, Vitest/bun test, fast-check, Playwright.

## Architecture

```mermaid
flowchart TD
  subgraph Interfaces
    WEB[React Workbench]
    API[FastAPI server]
    CLI[Typer CLI]
    TUI[Textual dashboard]
  end
  subgraph Application
    UC[Use cases: cases, claims, sections, egress]
  end
  subgraph Domain
    DOM[Entities, egress state machine, redaction rules, profile policy]
  end
  subgraph Adapters
    STORE[SQLite Case_Store]
    TR[Transports: fake, http-local, vertex]
    LEG[Legacy importer]
  end
  WEB --> API
  API --> UC
  CLI --> UC
  TUI --> UC
  UC --> DOM
  UC --> STORE
  UC --> TR
  LEG --> STORE
```

Staged cutover: a `capability_router` reads a per-capability setting (`legacy` or `new`). Cutover requires the Parity_Suite result for that capability to be green. Failure leaves `legacy` active (R1.3).

Proposed layout:

```text
psychtool_next/
  domain/        pure types, egress state machine, profile policy
  application/   use cases
  adapters/      store/, transports/, legacy_import/
  interfaces/    server/, cli/, tui/
tools/planlint/  plan and doc checks
web2/            new workbench (tokens.css, components, e2e)
tests/parity/    recorded legacy behavior
```

## Components and Interfaces

**Domain**
- `EgressRequest` state machine: `prepare(content) -> Staged`, `approve(staged) -> Approved`, `send(approved, transport) -> Outcome`. `send` recomputes the hash of the current content and compares it to the approved hash (R4.4, R4.5).
- `ProfilePolicy.check(profile, transport, endpoint) -> Allowed | Rejected`. Real_Profile rejects non-local endpoints for every transport; `http` rejects non-local in all profiles; `vertex` is allowed only in a Synthetic_Profile (R4.8, R4.9).
- `SectionState`: `edit()` clears approval; `approve()` requires a saved state (R5.3).

**Application**
- `IngestUpload`: validate type and size, process identifiers, then persist (R4.1, R5.5).
- `StoreModelOutput`: always writes an unsaved, unapproved draft (R5.2).
- `SaveSection`: persists text plus audit entry (R5.4).

**Adapters**
- `CaseStore` over SQLite with the case id in every key (R5.1).
- `LegacyImporter` reads Legacy_System workspaces and writes the new schema (R5.6).

**Interfaces**
- FastAPI routes return the exact preview and hash for staged requests. Errors for uploads carry a type-only message and never echo content.
- CLI keeps `psychtool` and `psychtool-server` entry points and the banner (R7).

**Web workbench**
- Regions: `SectionRail`, `SectionEditor`, `SourceInspector`, `PrivacyBanner`.
- `StatusTag` renders glyph + color + label for Empty, Draft, Needs review, Approved.
- `PrimaryActionBar` computes the single enabled primary action from flow state (R6.6).
- `tokens.css` defines all colors, type and spacing; components reference only `var(--…)`. The visual direction continues the paper-and-ink palette in `DESIGN.md`, refined for clearer hierarchy: larger section title scale, quieter rail, tighter inspector header. Final values land in `tokens.css` and are mirrored into `DESIGN.md` by a generator.

**planlint**
- Compound_Loop support: `docs/solutions/` holds Learning_Notes (front matter: `lesson`, `guard`). planlint verifies that each note's `guard` points to an existing test or lint rule (R9.4), and that each capability marked `new` in the router has a review entry in WORKLOG.md (R9.2, R9.5). The plan, work, review and compound steps are run with the compound-engineering skills (ce-plan, ce-work, ce-code-review, ce-compound); only their outputs are checked by the repo.
- Checks: ADR sequence, WORKLOG entry fields, README figure agreement, relative links and `img src`, SVG static rules, forbidden claim phrases, unverified test-count claims, `DESIGN.md` ↔ `tokens.css` agreement.

## Data Models

```text
Case(id, name, created_at)
Material(id, case_id, version, kind, text_hash)
Claim(id, case_id, material_id, span, text, status)
Section(id, case_id, key, text, saved, approval, updated_at)
StagedRequest(id, case_id, content, content_hash, destination,
              source_versions, state)
AuditEntry(id, case_id, action, at, actor)
WorklogEntry(timestamp_tz, model, change, verification, open_items)
```

Egress states: `drafted, prepared, approved, sending, sent, uncertain, blocked`. Terminal: `sent, uncertain, blocked`.

## Error Handling

- Upload rejection: fixed type-only message, no file content in message or log (R5.5).
- Hash mismatch at send: reject, set state back to `drafted`, require new prepare (R4.5).
- Transport timeout or ambiguous result: state `uncertain`, resend disabled (R4.7).
- Output blocked by policy: state `blocked`, resend disabled.
- Parity failure: capability stays on `legacy`; the router reports which check failed.
- Migration error: abort without writing a partial store; report counts of items read vs written.
- planlint failures print file, line and rule id.

## Testing Strategy

- **Property-based:** Hypothesis (Python) and fast-check (TypeScript), at least 100 iterations each. Each property below maps to one test tagged `Feature: psychtool-redesign, Property N`.
- **Example/e2e:** Playwright for layout, source-inspector behavior, single primary action, no export entry, privacy notice, keyboard path, contrast (axe), reduced motion/transparency, and visual diff within the existing ≤2.0% threshold.
- **Example (Compound_Loop):** planlint fixtures for a note with a missing guard, and a router config with `new` but no review entry (R9.1–R9.5). These are fixed-case checks, so no property test is added.
- **Smoke:** CI file contents, lockfiles, entry points, strict type and lint runs, secret scan.
- **Parity:** `tests/parity` recorded from Legacy_System, run against both implementations.
- No test counts are written into documents unless run in the same change (R2.5, R8.2).

## Correctness Properties

### Property 1: ADR numbering is contiguous

*For any* set of ADR filenames, the checker accepts the set if and only if the numeric prefixes are unique and run from 0001 with no gaps.

**Validates: Requirements 2.1**

### Property 2: WORKLOG entries require all fields

*For any* WORKLOG entry, the validator accepts it if and only if it has a timezone-bearing timestamp, a model name, a change, a verification record and an open-items field.

**Validates: Requirements 2.4**

### Property 3: Unverified claims are rejected

*For any* document text, the claims linter flags it if it contains a test-count, coverage, HIPAA-compliance, clinical-validity or model-performance claim without same-change evidence, and passes text that contains none.

**Validates: Requirements 2.5, 4.11, 8.2**

### Property 4: README figure agreement and link resolution

*For any* trio of README contents, the checker reports a failure if and only if a required figure differs between files or a relative link or `img src` does not resolve.

**Validates: Requirements 2.6, 2.7**

### Property 5: Import boundaries

*For any* import graph over the module layers, the boundary checker reports exactly the edges that point from an inner layer to an outer layer.

**Validates: Requirements 3.4, 3.5**

### Property 6: Upload processing precedes persistence and model calls

*For any* accepted upload, the recorded call order shows identifier processing before the first store write and before any transport call.

**Validates: Requirements 4.1**

### Property 7: Preview equals payload

*For any* prepared request, the exposed preview content equals the payload that would be sent, and the exposed hash equals the hash of that content.

**Validates: Requirements 4.2, 4.4**

### Property 8: Send requires approval and a matching hash

*For any* sequence of prepare, approve, mutate and send actions, a send reaches the transport if and only if the request was approved and its current content hash equals the approved hash.

**Validates: Requirements 4.3, 4.5**

### Property 9: Terminal egress states refuse resend

*For any* request in state `sent`, `uncertain` or `blocked`, a further send is rejected and the transport is not called.

**Validates: Requirements 4.6, 4.7**

### Property 10: Endpoint policy

*For any* profile, transport and endpoint URL, the policy allows a non-local endpoint only for the `vertex` transport in a Synthetic_Profile, and rejects non-local endpoints in all other combinations.

**Validates: Requirements 4.8, 4.9**

### Property 11: Case isolation

*For any* two distinct cases and any operations performed on one, reads for the other return unchanged results.

**Validates: Requirements 5.1**

### Property 12: Model output becomes an unapproved unsaved draft

*For any* model output stored into any section, the resulting section is unsaved and unapproved, regardless of prior approval.

**Validates: Requirements 5.2**

### Property 13: Editing clears approval

*For any* approved section and any edit that changes its text, the section's approval is cleared.

**Validates: Requirements 5.3**

### Property 14: Save round trip

*For any* section text, saving then reading returns the same text and adds one audit entry.

**Validates: Requirements 5.4**

### Property 15: Upload rejection leaks no content

*For any* file whose type is not `.txt`/`.md`, whose bytes are not valid UTF-8, or whose size exceeds 10 MiB, the upload is rejected and the message does not contain any substring of the file content.

**Validates: Requirements 5.5**

### Property 16: Legacy migration round trip

*For any* valid Legacy_System workspace, importing it into the new store and exporting it back yields an equivalent workspace.

**Validates: Requirements 5.6**

### Property 17: Design tokens match DESIGN.md

*For any* token set, the comparer reports a mismatch if and only if `tokens.css` and the `DESIGN.md` token table differ in name or value.

**Validates: Requirements 6.13**

### Property 18: SVG static rules

*For any* SVG document, the checker accepts it if and only if it has a `viewBox`, `rx`, and `<title>` and contains no script, `foreignObject`, external font or network reference.

**Validates: Requirements 8.4**
