<!-- architect-team:readme-theme=mono -->

<div align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="psychtool — source-traceable clinical writing workspace with an evidence index card">
</div>

[简体中文](README.zh-CN.md) | **English** | [繁體中文](README.md)

<div id="overview"></div>
<p align="center">
  <img src="./assets/readme/sec-01-what-this-is.svg" width="100%" alt="01 · 这是什么 / WHAT THIS IS">
</p>

psychtool is a clinical writing workspace that helps individuals write reports; its target user is a clinical trainee without a technical background. It solves the core problem: **how to turn scattered materials into a report draft while preserving who said what, in which setting, when, and with what certainty** — instead of generating fluent prose first and retrofitting citations.

Psychological assessment reports, clinical case reports, progress notes, and academic papers are all in scope long-term; clinical writing comes first. The first validation scenario is deliberately narrower: **organizing synthetic adolescent background material**, with no diagnosis, test interpretation, or treatment decisions. The adolescent and neuropsych emphasis is a design choice; institutional AI policy remains unconfirmed.

<div id="current-state"></div>
<p align="center">
  <img src="./assets/readme/sec-02-current-state.svg" width="100%" alt="02 · 当前状态 / CURRENT STATE">
</p>

**The core application is implemented and runnable.** The default entry points `psychtool` and `psychtool-server` now run the rebuilt `psychtool_next` package, and the server serves the `web2` workbench; `psychtool-legacy` and `psychtool-legacy-server` still run the previous implementation (the `psychtool` package and `web/`, ADR 0029). The new CLI commands are `case`, `material`, `claims`, `fields`, `section`, `egress`, `review`, `export` and `dash`, plus a textual dashboard and a colorful startup banner; `init`, `import`, `import-json`, `draft`, `eval` and `judge` exist only in `psychtool-legacy`. The local web workbench covers creating a case, uploading or pasting `.txt` / `.md`, and egress. The default is the offline FakeTransport (`PSYCHTOOL_PROFILE=fake`). `http` and `vertex` open a network connection only when chosen explicitly. The repository has no reviewable record of a real-model evaluation, so it does not state conclusions such as “no fabrication” or “no cross-case leakage.” Whether tests pass is defined by CI (`pytest`, `bun test`, and e2e); this page does not cite a pass count that was not checked for this change. Server-side PDF/scan import is still unimplemented (ADR 0012, ticket 12).

The repository holds requirements and boundaries, official privacy-source research, empirical evidence matrices, development specs and tickets, two sets of original synthetic training materials, and the runnable CLI and local web workbench above. Detailed research documents are primarily in Simplified Chinese.

**What the rebuild changed.** These are the changes a user or developer can see; the ADRs hold the details:

- Layered package: `psychtool_next` has four layers, `interfaces`, `adapters`, `application` and `domain`. Import-linter contracts enforce the dependency direction and forbid importing the old `psychtool` package (ADR 0025).
- Staged cutover: each of twelve capabilities was set to `new` after its Parity_Suite checks, and the old entry points are kept so a capability can fall back (ADR 0024, 0029).
- `web2` workbench: the desktop layout has three regions, section rail | editor | inspector, and the inspector has Source and Case tabs. The primary action bar stays on screen and exactly one primary button is enabled at any time. The status tag in each rail row sits in a right-aligned column. The editor starts at 12 lines and grows with its text. A development-build privacy notice is always visible (ADR 0028, [DESIGN.md](DESIGN.md)).
- Shared egress request builder: the CLI and the server use the same code for protected-content screening, masking and request assembly.
- Transports: `http` accepts only a local endpoint and `vertex` is for the synthetic tier only. Both pass the same `ProfilePolicy` before a request is built, and the `real` profile refuses a non-local endpoint on every transport (ADR 0022).

**Quality checks.** These checks exist in the repository and CI; no pass counts are given here, and results are whatever the run shows: `ruff` (lint and format), `mypy` strict, import-linter contracts (layers, domain purity, no import of the old package), `planlint` (ADR numbering, WORKLOG fields, unverified claims, README figures and links, SVG rules, and design tokens when run with `--css web2/src/styles/tokens.css`; ADR 0026), `gitleaks` secret scan, the Parity_Suite (`tests/parity`), differential tests against the old implementation, and `web2` TypeScript, ESLint, unit tests and Playwright e2e.

**Browser application (local prototype).** In addition to the CLI, the repository contains a local browser prototype: create a synthetic case, paste synthetic text (rule-based candidate extraction), approve generation requests through the egress gateway, save the output as a section, and find it again after reload. **It uses the offline FakeTransport (`PSYCHTOOL_PROFILE=fake`) by default — no network, no API key.** Vertex AI Gemini is used only when the `vertex` profile is chosen explicitly; the Google AI Studio path is always refused. `http` is an opt-in OpenAI-compatible transport: it refuses a non-local endpoint for both the synthetic tier and `real`. The `real` profile forces `data_tier=real` and refuses a non-local endpoint on every transport; there is no BAA flag that can allow cloud egress. That refusal is not a claim of HIPAA compliance. The only supported non-local cloud path is the explicitly chosen `vertex` profile (ADR 0022). `scripts/demo.py` has no default third-party endpoint: if `PSYCHTOOL_BASE_URL` is unset, or the URL is not local, the script does not send, even when an API key and `--synthetic-auto` are present. The prototype is **not HIPAA compliant**, as the persistent in-page banner states; use synthetic data only.

Material upload (ADR 0012): M1 accepts only `.txt` / `.md` (UTF-8, up to 10 MiB); scans and images get a fixed explanation (no OCR on the server); before the first upload, each case requires a one-time confirmation that only synthetic or separately approved materials are used. Protected test content blocking (ADR 0013): paragraphs that look like test items, norms or scoring rules are held back before any write (never stored, never sent to the model; the audit log records only a count and a hash; a checker failure rejects the whole upload), with no release path in M1.
Evidence view (ADR 0014): the Evidence panel lists, on demand, full sentences extracted verbatim from the case's materials (with source material, version and paragraph); clicking an item shows the exact location in the source text. This is a checklist for the clinician's review, not a conclusion, and it is never written into the report automatically.
Evidence categories (ADR 0015): each item carries a rule-based suggested category with a one-sentence reason quoting the matched source keyword (provider role recorded separately); evidence is persisted, and her category/role corrections survive rule re-runs via stable location-derived ids — still suggestions for her review, never a verdict.
Dimension mapping (ADR 0016): dimension names come only from the list she uploaded (`kind=dims`); the product has no built-in official list or criteria text. Unsure matches are marked “Needs review” and never a guessed dimension. Every dimension view shows “This is not a diagnosis. The diagnosis is yours.” Her Confirm / Change / “Wrong, no dimension” choices persist on stable ids. Audit rows record only the allowlisted value she picked (a category key, a role key, or a dimension id) — never her text.
Claim sources (ADR 0017): sentence evidence is the only source a claim cites — the `claim_evidence` junction table (schema v7) links each claim to the same-case active evidence rows behind it, with cross-case citation structurally blocked by foreign keys; the v6→v7 migration links existing evidence only and never invents any.
Correction cascade (ADR 0018): when her category or dimension correction actually changes the effective value, citing verified claims return to pending, approved sections citing those claims return to Needs review, and unsent egress requests referencing the evidence are invalidated — all inside one SQLite transaction; saved claim and section text is never rewritten, and sent requests are never touched.
Three-column workspace (ADR 0019; the `web2` layout is in ADR 0028): the desktop layout is sections | draft | source card, using the GitBook theme and status shapes from the prototype. The right-column card shows only locations the material really has (never an invented page number); the draft editor stays visible. The prototype export control is not ported. A correction toast always says how many sections were returned to Needs review, including zero.
Section editing (ADR 0020): a generated draft lands unsaved in the editor with its source claims attached; after a successful save, reopening or reloading shows the saved text. Diagnosis, impression and recommendation sections are written only by the clinician: they are never sent to the model and never auto-filled. The draft view has one primary action at a time. The screenshot-diff threshold is 2%.
Sentence citations (ADR 0021): every factual sentence in a draft points at the evidence it used; unsourced sentences are marked Unverified with a wavy underline and can be marked My judgment. A Summary draft that contains diagnostic or recommendation wording is refused, never silently rewritten.

The server/browser path stores cases in a **single SQLite database** (overridable via `PSYCHTOOL_DB_PATH`; ADR 0010), with composite primary keys and foreign keys enforcing per-case isolation at the database layer. The ADR 0005 JSON workspaces remain the format for CLI export and the old evaluation pipeline. The new server's default database is `local-data/psychtool_next.db` under the repository root; the old implementation uses `local-data/psychtool.db`, and neither writes to the other's file. The new CLI and the new server share one path resolver (`psychtool_next/adapters/store/location.py`): both default to `local-data/psychtool_next.db` under the repository root regardless of the working directory, and `PSYCHTOOL_DB_PATH` overrides it for both. `CaseStore` inspects a file read-only before opening it: a file that is not a new-implementation database (for example the old implementation's `local-data/psychtool.db`, another SQLite file, or a non-SQLite file) is refused with a fixed, type-only error, and is neither written to nor migrated. To read old-implementation data into the new database, use `LegacyImporter` (`psychtool_next/adapters/legacy_import/importer.py`); it is a Python API only and has no CLI command. Import an existing JSON workspace into the old implementation's database:

```bash
uv run psychtool-legacy import-json fixtures/case_a001   # import the synthetic sample case (--db selects the database path)
```

Start the new workbench (the default entry point; the server serves `web2/dist`, so build it first):

```bash
cd web2 && bun install --frozen-lockfile && bun run build   # build the web2 workbench
cd .. && uv run psychtool-server                             # open http://127.0.0.1:8000
```

Start the old implementation (serves `web/dist`). Both default to port 8000, so do not start them together, or choose another port with `PSYCHTOOL_PORT`:

```bash
cd web && bun install && bun run build   # build the old frontend
cd .. && uv run psychtool-legacy-server  # open http://127.0.0.1:8000
```

**Starting without the command line (ADR 0023).** After the deployer has installed a checkout with `uv` or a `.venv`, a non-technical user can double-click `launchers/Start Psychtool.command` (macOS) or `launchers/Start Psychtool.cmd` (Windows). The shortcut starts the local server (now the new `psychtool-server`, which serves `web2/dist`, so the deployer must build web2 first) and opens the browser. If the writing workspace is not running, the page explains that she should double-click Start Psychtool and reload, or ask the person who installed it. If the computer is offline, or a section cannot be saved, the page uses the fixed Q5 wording (see ADR 0023). This has been script-tested on Linux; a real Finder/Explorer double-click, macOS Gatekeeper, and Windows SmartScreen have not been verified.

**Local security baseline (ADR 0011).** The server binds to loopback only (a non-loopback `PSYCHTOOL_HOST` refuses to start); every start mints a session token that all `/api/*` routes (except `GET /api/health`) require via `X-Psychtool-Token`; every response carries a strict CSP and hardening headers; startup self-checks refuse a database inside a cloud-sync folder (disk encryption warns only). The audit trail is an append-only, hash-chained `audit_log` table inside SQLite, written in the same transaction as the state change. **Dev note**: pages served by the server itself carry the token automatically; when using the Vite dev server of the old `web/` frontend, set the same `PSYCHTOOL_SESSION_TOKEN` (≥32 chars) for both the backend and the frontend proxy, or the API answers 401. The `web2` token is injected into the page by the server, and a page served by the Vite dev server has no token, so verify `web2` through the server-served `web2/dist`.

Tests (tests for both implementations live in one `tests/` tree; `tests/next` and `tests/parity` belong to the new one):

```bash
uv run --extra dev pytest -q                          # backend (both implementations; incl. tests/parity and tests/next)
uv run --extra dev ruff check && uv run --extra dev mypy && uv run --extra dev lint-imports   # lint, types, import contracts
uv run --extra dev python -m tools.planlint           # document and plan checks
cd web2 && bun install --frozen-lockfile && bun run typecheck && bun run lint && bun run test   # web2 types, lint, unit tests
cd web2 && bunx playwright install chromium && bun run e2e   # web2 end-to-end (builds first, served by the new server; visual baselines exist for win32 only)
cd web && bun test && bun run build                   # old frontend unit tests + build
cd web && bunx playwright install chromium && bun run e2e   # old frontend end-to-end (starts psychtool-legacy-server)
```

**M1 acceptance (PT-15).** The report is [docs/archive/m1-acceptance-report.md](docs/archive/m1-acceptance-report.md) (42 of 48 PRD acceptance criteria are in M1; R12 and R14, six criteria, are M2). Run the developer spot-check checklist on synthetic data (the script belongs to the old implementation and uses the `psychtool` package; this is not the still-Open PRD §5 product-success gate, and it does not write a report export):

```bash
uv run --extra dev python scripts/spotcheck.py
```

<div id="first-workflow"></div>
<p align="center">
  <img src="./assets/readme/sec-03-first-workflow.svg" width="100%" alt="03 · 首个工作流 / FIRST WORKFLOW">
</p>

Implemented (CLI command surface):

<div align="center">
  <img src="./assets/readme/workflow.svg" width="100%" alt="Five-step workflow: materials, claim ledger, sourced draft, human review gate, export; editing a source invalidates prior verification">
</div>

<div id="evidence"></div>
<p align="center">
  <img src="./assets/readme/sec-04-evidence.svg" width="100%" alt="04 · 现有证据 / EVIDENCE">
</p>

- **OpenAlex retrieval.** Four query passes returned **35 deduplicated candidate records**; caveats in [references/empirical-research.md](references/empirical-research.md).
- **Reviewed studies.** **9 studies** received substantive review (4 on child/adolescent assessment, 5 on AI clinical documentation). One study observed that an extract-facts-then-generate configuration *increased* major errors — so this project **does not assume multi-step is safer** and will compare single-step vs staged generation. Details and access boundaries: [references/empirical-research.md](references/empirical-research.md).
- **Synthetic training cases.** [fixtures/adolescent-background.json](fixtures/adolescent-background.json) contains **2 original synthetic cases** with paragraph-level source locators for traceability and case-isolation checks.
- **Source-fidelity variants.** [fixtures/source-fidelity-variants.json](fixtures/source-fidelity-variants.json) holds **3 paired variants** (missing-vs-negation, third-person attribution, concision–omission) with expected behavior.

The literature informs design judgments; it does not demonstrate that this project reduces errors or saves time. There is no model-output performance conclusion on record.

<div id="reading-order"></div>
<p align="center">
  <img src="./assets/readme/sec-05-reading-order.svg" width="100%" alt="05 · 阅读顺序 / READING ORDER">
</p>

| Step | Document | What it establishes |
|---|---|---|
| 1 | [Clinical requirements and constraints](docs/clinical-requirements.md) | Users, scope, review responsibility, privacy constraints |
| 3 | [Empirical research entry](references/empirical-research.md) | Retrieval coverage, reviewed evidence, access limits |
| 4 | [First workflow spec](docs/archive/first-workflow-spec.md) | End-to-end behavior and acceptance conditions |
| 5 | [M1 acceptance report](docs/archive/m1-acceptance-report.md) | M1 AC matrix, R7 internal checklist, spot-check script, and NOT VERIFIED |

More entry points: [HHS source ledger](references/hhs-sources.md) · [Skills and tools register](docs/skills-and-tools.md) · [SPEC 0001](docs/archive/specs/0001-first-workflow-cli.md) · [ADRs](docs/adr/) · [Tickets](.scratch/first-workflow/issues/)

<div id="privacy"></div>
<p align="center">
  <img src="./assets/readme/sec-06-privacy.svg" width="100%" alt="06 · 隐私边界 / PRIVACY">
</p>

- All current materials are synthetic, publicly sourced, or developer notes; no real patient data is included.
- The server/browser path implements case isolation (SQLite composite keys and foreign keys), an append-only audit log, and an egress gate for model requests. These controls are not proof of HIPAA compliance. Temp files, backups, and exported copies remain **boundaries to implement and verify**. The web UI has no report-export control (browser export is M2); CLI `export` applies only to JSON workspaces.
- Local execution, encryption, or a passing tool check alone does not establish HIPAA compliance. Source review: [references/privacy-research.md](references/privacy-research.md); not legal advice.
- DSM access should go through authorized library entry points; APA and Pearson terms restrict AI use — reading access does not grant app ingestion rights. .

<div id="next-steps"></div>
<p align="center">
  <img src="./assets/readme/sec-07-next-steps.svg" width="100%" alt="07 · 下一步 / NEXT STEPS">
</p>

1. Run `judge` (per-claim semantic support, separate judge slot) against a real model, and keep a reviewable record in the repository. No such record exists now.
2. Browser report export (M2; the M1 web UI has no export control).
3. Server-side PDF/scan import (local Indra OCR, see [references/ocr-tooling.md](references/ocr-tooling.md), ticket 12). The web path currently rejects those suffixes and does not run OCR.
4. Only after evaluation passes, assess whether to adopt Harness² for workflow optimization and whether to ingest licensed reference materials.
5. Review and commit the Linux `web2` visual baselines. Only `win32` baselines exist, so the CI visual step is non-blocking for now and writes a "not verified" warning to the job summary; remove its `continue-on-error` once the baselines are committed.
6. Differential tests (citation check, legacy import) still need the old `psychtool` package; removing that package needs a separate decision.
7. HIPAA-related vendor and BAA review, user authentication (auth) and role-based access control (RBAC) are not done; there is only the loopback-only bind and a session token minted at each start.
8. `LegacyImporter` has no CLI entry point yet.

<div id="limitations"></div>
<p align="center">
  <img src="./assets/readme/sec-08-limitations.svg" width="100%" alt="08 · 局限 / LIMITATIONS">
</p>

Institutional AI policy, the student's device and preferences remain unknown; evidence review depth was limited by access conditions and no exhaustive errata sweep was performed; no license file is included — **all rights reserved**. Document structure was validated against local rendering only.
