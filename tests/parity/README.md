# Parity_Suite

Characterization tests first recorded against the Legacy_System (the `psychtool/`
package, removed in casemoor-rename task 3.3). They assert the recorded contract
as literals through the HTTP API and a few core functions, and run against the
rebuilt implementation (`psychtool_next`) only.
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

The adapter in `harness.py` wraps `psychtool_next`. There is no implementation
switch. The one intentional difference from the removed legacy system (R4.7,
model output with identifiers) is a normal assertion of the new behaviour (state
`blocked`, resend refused). It is recorded in `WORKLOG.md`.

## Rules

- Synthetic data only. Material text comes from `fixtures/case_a001/materials`
  or short inline synthetic strings. No real data.
- No network. `Harness.configure_egress` points the server at a loopback URL
  and replaces the model transport with a recorder.
- Each test uses its own temporary SQLite database (`PSYCHTOOL_DB_PATH`).
- Tests reach the implementation only through `harness.py`. Steps with no HTTP
  route (seeding a verified claim, reading audit action names, simulating a
  crash, running startup recovery) live there.
- These tests record the contract. A failing parity test means a behavior
  difference to review, not a reason to edit the expected value.
