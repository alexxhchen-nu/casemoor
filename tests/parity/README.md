# Parity_Suite

Characterization tests recorded against the Legacy_System (`psychtool/`,
FastAPI app in `psychtool/server/app.py`). They record what the current
system does through its HTTP API and a few core functions, so the same tests
can later run against the New_System. Spec: `.kiro/specs/psychtool-redesign`,
Requirement 1.1.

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

Select the implementation with `PSYCHTOOL_IMPL`:

- `legacy` (default): runs against the Legacy_System in process.
- `new`: every test is skipped with a stated reason until the New_System
  adapter exists. Wire it in `NewHarness` form inside `harness.py`
  (`make_harness`) when the New_System server is built (task 7.1).

Any other value is rejected as a usage error.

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
