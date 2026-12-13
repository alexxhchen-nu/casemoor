# Parity_Suite

Characterization tests first recorded against the Legacy_System (`psychtool/`,
FastAPI app in `psychtool/server/app.py`). They assert the recorded contract as
literals through the HTTP API and a few core functions. Since casemoor-rename
task 3.1 they run against the New_System (`psychtool_next`) by default.
Spec: `.kiro/specs/psychtool-redesign`, Requirement 1.1.

Capabilities covered, one file each:

| File | Capability |
|---|---|
| `test_parity_case_creation.py` | case creation, id validation, synthetic confirmation, case isolation |
| `test_parity_upload.py` | `.txt`/`.md` upload, paste, type-only rejections, identifier findings |
| `test_parity_claim_review.py` | claim suggestions, accepting claims, evidence choices, correction cascade |
| `test_parity_section_editing.py` | section save, versions, approval reset on edit, citecheck |
| `test_parity_egress.py` | prepare, approve, send once, hash and tier gates, output block, audit order |
| `test_parity_recovery.py` | stale send lock recovery after a crash during send |

## Run

```powershell
uv sync --frozen --extra dev
.\.venv\Scripts\python.exe -m pytest tests/parity -q
```

The default is the New_System through its adapter in `harness.py`.
`PSYCHTOOL_IMPL=legacy` still selects the Legacy_System adapter, but only until
casemoor-rename task 3.3 removes it with `psychtool/`; it is not part of any
default run. The one intentional difference (R4.7, model output with
identifiers) is a normal assertion of the new behaviour (state `blocked`, resend
refused) and is skipped on the legacy adapter. It is recorded in `WORKLOG.md`.

Any value other than `new` or `legacy` is rejected as a usage error.

## Rules

- Synthetic data only. Material text comes from `fixtures/case_a001/materials`
  or short inline synthetic strings. No real data.
- No network. `Harness.configure_egress` points the server at a loopback URL
  and replaces the model transport with a recorder.
- Each test uses its own temporary SQLite database (`PSYCHTOOL_DB_PATH`).
- Tests reach an implementation only through `harness.py`. Legacy-only steps
  (seeding a verified claim, reading audit action names, simulating a crash,
  running startup recovery) live there, so a New_System adapter implements
  the same few methods.
- These tests record current behavior. A failing parity test against the
  New_System means a behavior difference to review, not a reason to edit the
  expected value.

## Recording results for the capability router (R1.2, R1.4)

`psychtool_next/parity_checks.json` maps each capability to the JUnit
`classname` prefixes that are its evidence; `psychtool_next/capabilities.json`
holds the setting (`legacy` or `new`). Generated XML goes to `.context/parity/`,
which is git-ignored. Do not commit it.

```powershell
.\.venv\Scripts\pytest tests/parity -q --junitxml=.context/parity/parity-new.xml
.\.venv\Scripts\pytest tests/next tests/planlint -q --junitxml=.context/parity/next.xml
cd web2; $env:PLAYWRIGHT_JUNIT_OUTPUT_NAME='..\.context\parity\workbench-e2e.xml'
bunx playwright test --reporter=list,junit; cd ..
.\.venv\Scripts\python -m psychtool_next.application.parity_results .context/parity/parity-new.xml .context/parity/next.xml .context/parity/workbench-e2e.xml
```

The last command prints the routing decision per capability and exits 1 when a
capability set to `new` would fall back to `legacy`. A mapped prefix with no
results, or any failed, errored or skipped test, makes the capability red.

| Capability | Evidence (module prefixes) | Kind |
|---|---|---|
| `case_store` | `test_parity_case_creation`; `tests/next/test_case_store*` | parity + unit |
| `ingest_upload` | `test_parity_upload`; `test_ingest_upload` | parity + unit |
| `claims` | `test_parity_claim_review`; `test_server_claim_status` | parity + unit |
| `section_service` | `test_parity_section_editing`; `test_section_state`; `test_next_sections` | parity + unit |
| `egress_flow` | `test_parity_egress`, `test_parity_recovery`; `test_egress_machine`, `test_egress_request_shared` | parity + unit |
| `server` | all six parity modules; `test_server_api` | parity + API |
| `transports` | `test_transports`, `test_profile_policy` | no parity module; unit/contract suites |
| `citecheck` | `test_domain_citecheck_differential`, `..._ts_consistency` | no parity module; differential against recorded legacy fixtures (`tests/fixtures/oracle/`) and TS |
| `legacy_importer` | `test_legacy_import` | no parity module; import tests (needs the legacy package) |
| `cli` | `test_next_cli`, `test_cli_material_claims`, `test_demo_script` | no parity module; CLI tests |
| `tui` | `test_tui` | no parity module; textual tests |
| `workbench` | `web2/e2e/*.e2e.ts` (Playwright JUnit) | no parity module; browser e2e |

`test_model_output_with_identifiers_is_blocked_without_echo` (R4.7) was a strict
xfail on the New_System, an intentional difference under Requirement 10.5. It is
now an ordinary passing test, so the loader no longer lists any xfail.
