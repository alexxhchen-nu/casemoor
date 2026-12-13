# Requirements Document

## Introduction

This spec covers a full rebuild of psychtool: the Python core and server, the CLI and Textual dashboard, the React web workbench, and the planning and quality process around them. The rebuild is staged. A new codebase is built beside the current one, and each capability moves over only after it passes the behavior checks captured from the current system. The rebuild keeps every product and privacy boundary in `AGENTS.md`, `PRODUCT.md` and ADRs 0003, 0011, 0012, 0013 and 0022. It does not add clinical claims, HIPAA claims or real patient data.

Goals:
- Plan discipline: one traceable path from ADR to requirement to test to WORKLOG entry.
- Code discipline: enforced module boundaries, typing, linting, and CI gates.
- UI: a redesigned desktop web workbench that stays within `PRODUCT.md` and keeps the verified accessibility and egress behavior.

## Glossary

- **Rebuild**: The staged replacement of the current psychtool code with a new implementation.
- **Legacy_System**: The current `psychtool/` Python package and `web/` application before cutover.
- **New_System**: The rebuilt Python package, server, CLI and web workbench.
- **Parity_Suite**: The set of characterization tests recorded against Legacy_System behavior and run against New_System.
- **Egress_Gate**: The component that prepares, previews, approves and sends a model request once.
- **Staged_Request**: A model request with an exact preview and content hash, awaiting approval.
- **Case_Store**: The persistent per-case storage for materials, claims, drafts and audit records.
- **Workbench**: The desktop web UI for case creation, source review, section editing and egress.
- **Quality_Gate**: A CI check that must pass before a change merges.
- **Boundary_Rule**: A machine-checked rule limiting which modules may import which.
- **Plan_Record**: The linked set of ADR, requirement, test and WORKLOG entry for one change.
- **Synthetic_Profile**: A runtime profile using only synthetic or public data (`fake`, `http` to localhost, `vertex`).
- **Real_Profile**: The `real` profile, which rejects any non-local endpoint for every transport.
- **Design_Tokens**: The CSS custom properties defined in `DESIGN.md`.
- **Compound_Loop**: The repeating cycle of plan, work, review and compound, where compound means recording a verified lesson in its cheapest durable form.
- **Learning_Note**: A short record in `docs/solutions/` describing a corrected assumption, its cause and the guard added.

## Requirements

### Requirement 1: Staged rebuild with behavior parity

**User Story:** As a maintainer, I want the rebuild to preserve current behavior, so that nothing safe or verified is lost.

#### Acceptance Criteria

1. THE Rebuild SHALL record a Parity_Suite from Legacy_System covering case creation, upload, claim review, section editing, egress and recovery before any Legacy_System module is removed.
2. WHEN a capability is moved to New_System, THE Rebuild SHALL run the Parity_Suite for that capability against New_System.
3. IF a Parity_Suite check fails for a moved capability, THEN THE Rebuild SHALL keep Legacy_System as the active implementation for that capability.
4. WHEN all Parity_Suite checks pass, THE Rebuild SHALL permit cutover of that capability.
5. THE Rebuild SHALL keep Legacy_System runnable until the final cutover is recorded in WORKLOG.md.

### Requirement 2: Plan discipline

**User Story:** As a maintainer, I want every change tied to a plan record, so that decisions and evidence stay traceable.

#### Acceptance Criteria

1. THE New_System repository SHALL contain an ADR for each architectural decision, numbered in sequence.
2. WHEN a change alters behavior, THE Plan_Record SHALL link an ADR or requirement, at least one test, and a WORKLOG entry.
3. WHEN a pull request is opened, THE Quality_Gate SHALL fail if a changed behavior has no linked requirement identifier.
4. THE WORKLOG.md entry for each substantive change SHALL contain a full timestamp with time zone, the executing model name, the change, the verification actually run, and open items.
5. IF a document states a test count, coverage figure or compliance claim without evidence run in the same change, THEN THE Quality_Gate SHALL fail.
6. THE Quality_Gate SHALL verify that README.md, README.zh-CN.md and README.en.md agree on every figure listed in AGENTS.md.
7. THE Quality_Gate SHALL fail if any relative link or `img src` in the three README files does not resolve to an existing file.

### Requirement 3: Code discipline

**User Story:** As a developer, I want enforced standards, so that the code stays consistent and safe to change.

#### Acceptance Criteria

1. THE New_System Python code SHALL pass a configured linter and formatter with no violations.
2. THE New_System Python code SHALL pass static type checking in strict mode.
3. THE New_System web code SHALL pass TypeScript strict compilation and ESLint with no errors.
4. THE Boundary_Rule SHALL forbid domain modules from importing server, CLI, TUI or gateway modules.
5. IF a module violates a Boundary_Rule, THEN THE Quality_Gate SHALL fail and report the offending import.
6. THE Quality_Gate SHALL run backend tests, frontend unit tests, build and end-to-end tests on every pull request.
7. THE New_System SHALL pin dependencies with lockfiles for both Python and web packages.
8. THE New_System SHALL contain no secrets or real patient data, and THE Quality_Gate SHALL run a secret scan.

### Requirement 4: Privacy and egress invariants

**User Story:** As a clinical trainee, I want model requests to be previewed and approved before sending, so that I control what leaves the system.

#### Acceptance Criteria

1. THE Egress_Gate SHALL parse uploaded files and process identifiers before persistence and before any model call.
2. WHEN a Staged_Request is prepared, THE Egress_Gate SHALL expose the exact redacted content, destination, source versions and content hash.
3. THE Egress_Gate SHALL treat prepare, approve and send as three separate actions.
4. WHEN a Staged_Request is sent, THE Egress_Gate SHALL send exactly the content matching the approved hash.
5. IF the content of a Staged_Request changes after approval, THEN THE Egress_Gate SHALL invalidate the approval.
6. WHEN a Staged_Request has been sent, THE Egress_Gate SHALL refuse a second send of the same request.
7. IF delivery is uncertain or output is blocked, THEN THE Egress_Gate SHALL refuse resend of the same request.
8. WHILE the active profile is Real_Profile, THE Egress_Gate SHALL reject any non-local endpoint for every transport.
9. WHILE the active profile is a Synthetic_Profile using the `http` transport, THE Egress_Gate SHALL reject any non-local endpoint.
10. THE New_System SHALL default to the `fake` profile with the offline FakeTransport.
11. THE New_System SHALL NOT claim HIPAA compliance, clinical validity or model performance in any UI text, documentation or log.

### Requirement 5: Case data and drafts

**User Story:** As a clinical trainee, I want drafts and approvals kept separate and scoped to a case, so that unreviewed text is never treated as approved.

#### Acceptance Criteria

1. THE Case_Store SHALL isolate materials, claims, drafts and outputs per case.
2. WHEN a model output is returned, THE Case_Store SHALL save it as an unsaved draft without an approval state.
3. WHEN a section is edited after approval, THE Case_Store SHALL reset that section's approval.
4. WHEN a user explicitly saves a section, THE Case_Store SHALL persist the text and record an audit entry.
5. IF an upload is not a UTF-8 `.txt` or `.md` file or exceeds 10 MiB, THEN THE Workbench SHALL reject it with a fixed type-only message.
6. THE Case_Store SHALL migrate existing Legacy_System data without loss, and THE Rebuild SHALL verify the migration on the synthetic fixtures.
7. THE Case_Store SHALL persist, per case, material titles, providers, dates and paragraph text, claim attribution and category, evidence links, sentences, the claims cited by each section, and prior versions of materials and claims.
8. WHEN a section is saved, THE Case_Store SHALL write the section and its audit entry in one transaction.
9. WHEN a Legacy_System request in state `approved` is imported, THE Case_Store SHALL import it as `prepared` so that a person approves it again.
10. IF a Legacy_System field has no place in the Case_Store schema, THEN THE LegacyImporter SHALL abort the import and name the field, instead of dropping it.

### Requirement 6: Redesigned Workbench

**User Story:** As a clinical trainee, I want a clear, calm workbench for source-traceable writing, so that I can review claims and edit sections with confidence.

#### Acceptance Criteria

1. THE Workbench SHALL present a three-region desktop layout: section rail, section editor, and source inspector.
2. WHEN a user selects a claim or citation, THE Workbench SHALL show the source in the inspector while keeping the editor mounted and editable.
3. THE Workbench SHALL show each status as color plus glyph plus text label.
4. THE Workbench SHALL keep a persistent privacy notice visible outside the scrollable area.
5. THE Workbench SHALL provide no export entry point.
6. WHILE an egress or save flow is active, THE Workbench SHALL show exactly one enabled primary action.
7. THE Workbench SHALL define all colors, type and spacing as Design_Tokens and SHALL NOT use raw color values in components.
8. THE Workbench SHALL load all fonts and scripts from its own origin.
9. WHERE `prefers-reduced-motion` is set, THE Workbench SHALL disable transitions and smooth scrolling.
10. WHERE `prefers-reduced-transparency` is set, THE Workbench SHALL render opaque surfaces.
11. THE Workbench SHALL meet contrast of at least 4.5:1 for normal text and 3:1 for large text and control borders.
12. THE Workbench SHALL be fully operable by keyboard with a visible focus ring.
13. WHEN `DESIGN.md` and the Design_Tokens diverge, THE Quality_Gate SHALL fail until both match.
14. THE Workbench SHALL use English UI text.

### Requirement 7: CLI and dashboard continuity

**User Story:** As a developer, I want the CLI and Textual dashboard to keep working, so that existing workflows and demos are not broken.

#### Acceptance Criteria

1. THE New_System SHALL provide the `psychtool` and `psychtool-server` entry points.
2. WHEN the CLI starts, THE New_System SHALL show the startup banner.
3. THE CLI export command SHALL operate on JSON workspaces only and SHALL NOT be presented as a web feature.
4. THE New_System SHALL keep `scripts/demo.py` free of a default third-party endpoint.

### Requirement 8: Documentation honesty

**User Story:** As a reader, I want documents that state only verified facts, so that I am not misled about capability.

#### Acceptance Criteria

1. THE New_System documentation SHALL distinguish implemented capability from design goals.
2. THE New_System documentation SHALL NOT state a test pass count unless verified in the same change.
3. WHEN a README figure changes, THE Rebuild SHALL update the source file first and then all three README files in the same change.
4. THE README SVG assets SHALL be static, contain a `viewBox`, `rx` corners and a `<title>`, and contain no script, `foreignObject` or external resource.

### Requirement 9: Compound engineering loop

**User Story:** As a maintainer, I want each change to follow plan, work, review and compound steps, so that every lesson becomes a lasting guard.

#### Acceptance Criteria

1. WHEN a behavior change is started, THE Rebuild SHALL have a Plan_Record for it before implementation begins.
2. WHEN the implementation of a capability is complete, THE Rebuild SHALL run a code review and record its findings in WORKLOG.md before cutover of that capability.
3. IF a review or verification corrects a wrong assumption or finds a real defect, THEN THE Rebuild SHALL record the lesson as a test, a lint rule or a Learning_Note.
4. WHEN a Learning_Note is added, THE Quality_Gate SHALL verify that it names the guard that now enforces the lesson.
5. IF a capability has no recorded review, THEN THE Quality_Gate SHALL block its cutover.

### Requirement 10: Self-contained New_System with capability parity

**User Story:** As a maintainer, I want the New_System to run without the Legacy_System code, so that cutover is complete and the old package can be retired.

#### Acceptance Criteria

1. THE New_System SHALL NOT import the Legacy_System `psychtool` package, and THE Quality_Gate SHALL fail on any such import.
2. THE New_System SHALL provide candidate claim extraction with source spans, category suggestion, protected-content screening, identifier redaction and report template loading with the same outputs as the Legacy_System on the synthetic fixtures.
3. THE New_System SHALL provide the citation check and the Summary recommendation guard with the same accept and refuse decisions as the Legacy_System on the synthetic fixtures, and SHALL refuse without rewriting the text.
4. THE New_System SHALL provide the local `http` transport and the `vertex` transport, each gated by ProfilePolicy before any request is built.
5. IF a Legacy_System decision differs from the New_System decision on a fixture, THEN THE Rebuild SHALL record the difference as an intentional change with its requirement, or fix the New_System.
6. THE New_System CLI SHALL provide commands to add a material and a claim through the same application use cases as the server.