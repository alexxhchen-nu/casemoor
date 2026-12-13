# Casemoor — Session Handoff (`HANDOFF.md`)

- **Updated:** 2026-12-13 (task 10.2 of the `psychtool-redesign` spec)
- **Repository / Branch:** `alexxhchen-nu/casemoor` (formerly `alexxhchen-nu/psychtool`; renamed 2026-12-13, rename task 6.2; the old URL redirects while the old name is not reused), branch `redesign-impl`. The entry-point cutover is commit `46fcdb7`. This branch is not merged to `main` and nothing in this update was committed or pushed by the task that wrote it.
- **Scope:** The default entry points now run the rebuilt package (now `casemoor`) and serve the `web2` workbench. The previous implementation (the old package directory and `web/`) was removed in casemoor-rename task 3.3; the last commit that has it is `5e3f197`. Sections 1 to 3 below describe the removed `web/` front end as of `67fde15` and are kept as history. Their commands and paths no longer exist, and they were not re-run for this update.

---

## 0. How to Run Now

Entry points (`pyproject.toml`, ADR 0029):

| Command | Runs | Front end |
| --- | --- | --- |
| `uv run casemoor` | rebuilt CLI (`casemoor`) | none |
| `uv run casemoor-server` | rebuilt server (`casemoor`) | `web2/dist` |

Run the new workbench. The server serves `web2/dist` only after it is built:

```bash
cd web2 && bun install --frozen-lockfile && bun run build
cd .. && uv run casemoor-server        # http://127.0.0.1:8000
```

- The default profile is `fake` (offline FakeTransport). `http` and `vertex` need explicit settings and obey `ProfilePolicy` (ADR 0022).
- Database path: the new CLI and the new server use one resolver (`casemoor/adapters/store/location.py`). Both default to `local-data/casemoor.db` under the repository root, whatever the working directory, and `CASEMOOR_DB_PATH` overrides it for both. If only a database from before the rename exists, both print a fixed notice; `casemoor db migrate` copies it to `casemoor.db` and leaves the old file in place. The removed old server used another file name. `CaseStore` checks a file read-only before opening it and refuses any file that is not a new-implementation store (such as the old database) with a fixed, type-only error, without writing to it.
- New CLI commands: `case`, `material`, `claims`, `fields`, `section`, `egress`, `review`, `export`, `dash`. `init`, `import`, `import-json`, `draft`, `eval`, `judge` existed only in the removed implementation.
- `scripts/demo.py` runs over `casemoor` (no default third-party endpoint). `scripts/spotcheck.py` and `scripts/seed_demo.py` drove the removed package and were deleted with it.
- The old data can be read into the new database with `LegacyImporter` (`casemoor/adapters/legacy_import/importer.py`). It has no CLI command.
- Desktop launchers in `launchers/` start the new `casemoor-server`, so `web2/dist` must be built first.

Checks that exist (run them; this file records no results):

```bash
uv run --extra dev ruff check && uv run --extra dev ruff format --check && uv run --extra dev mypy && uv run --extra dev lint-imports
uv run --extra dev python -m tools.planlint
uv run --extra dev python -m tools.planlint --css web2/src/styles/tokens.css
uv run --extra dev pytest -q
cd web2 && bun run typecheck && bun run lint && bun run test
cd web2 && bunx playwright install chromium && bun run e2e     # PW_CHROMIUM_CHANNEL=chrome uses system Chrome
```

Open items for the next session:

1. Linux visual baselines for `web2` are not committed (only `web2/e2e/baselines/win32/`). The CI visual step has `continue-on-error` and warns "not verified". To create them, run the `ci` workflow manually with `update_baselines`, review the images, commit them, then remove `continue-on-error`.
2. Not done: HIPAA vendor/BAA review, authentication (auth) and role-based access control (RBAC). The only access control is the loopback bind and the per-start session token.
3. Twelve Windows-only failures in the full backend run were recorded in `WORKLOG.md` (task 10.1, part 2), before the legacy tests were removed (casemoor-rename task 3.3). After the removal the full run has one failure on Windows: `tests/test_launcher.py::test_command_script_is_executable_and_unix_line_endings`. `core.autocrlf=true` checks `launchers/Start Casemoor.command` out with CRLF although the blob is LF. Neither has been confirmed on Linux CI.

---

## 1. Previous `web/` State (Committed & Pushed to `origin/main`, history)

| Commit | Summary |
| --- | --- |
| `5004144` | Polished desktop workbench chrome: single-row `56px` `.topbar`, grouped `.case-actions`, sticky `.editor-toolbar`, two-line `.claim-row`, deduplicated `SourceCard` location. |
| `d32a28d` | Polished Upload, Paste, Evidence, Dimensions, Intake, and Egress drawer layouts. |
| `69cb53c` | Refined `1024px` and `720px` narrow-viewport section rail and topbar spacing. |
| `590167c` | Added [`DESIGN.md`](DESIGN.md) codifying tokens, breakpoints, component patterns, and test guardrails. |
| `8d48d76` | Added self-hosted `geist@^1.9.2` (`Geist` + `Geist Mono` variable `.woff2`) bundled locally via Vite. |
| `cb4ae82` | Installed `glisse@^1.0.1` (MIT), updated CSP `style-src` to `'self' 'unsafe-inline'` (see [`docs/adr/0011-local-security-baseline-and-audit-log.md`](docs/adr/0011-local-security-baseline-and-audit-log.md)), and upgraded core chrome & `SourceCard` to Glisse. |
| `67fde15` | Completed full Glisse migration across `web/src/App.tsx` and all `web/src/components/*` (`Glass`, `Button`, `Select`, `Input`, `Checkbox`, `Progress`), unified `--lg-fill: var(--accent-ink)` on `.app-shell`, fixed topbar `<Select>` chevron padding, and resolved Glisse idle GPU pre-warm (`liftAhead`) contrast interference. |

### Native HTML Intentionally Retained
- `<textarea>` (section editor, paste text, claim text, identifying names) and `<input type="file">` (upload material, upload dimension list) — Glisse does not provide these controls.
- Semantic clickable text/row items: `.section-link`, `.claim-source`, `.evidence-item`, and inline superscript `.cite` markers.
- Clinical writing paper (`.section-canvas`, `.editor-input`, `.egress-preview`, `.egress-meta`) remains **100% opaque `#FFFFFF`**.

---

## 2. Verified Checks for the Old `web/` (Recorded on `67fde15`; History, Not Re-run Here)

- `cd web && npm run build`: **pass** (`tsc -b && vite build`)
- `cd web && bun test`: **236 pass / 0 fail** (16 files)
- `uv run --all-extras pytest tests/test_security.py -q`: **40 passed** (1 warning)
- `cd web && PW_CHROMIUM_CHANNEL=chrome npx playwright test`:
  - Full 33-test suite: 32 passed on first run; `e2e/contrast.e2e.ts` failed only on Glisse's idle `inert` pre-warm clone (`liftAhead`).
  - After CSS fix in `67fde15`, re-ran `e2e/contrast.e2e.ts`, `e2e/security.e2e.ts`, `e2e/visual.e2e.ts`: **3 passed**
    - `contrast.e2e.ts`: **201 measured, 0 failures**, min `3.1:1`
    - `security.e2e.ts`: **0 CSP console errors**, strict headers verified
    - `visual.e2e.ts`: `1440×900` **1.03%**, `1280×800` **1.10%**, `1024×768` **1.77%** (all ≤ 2.0% threshold)
- Live `1440×900` visual inspection completed for both main three-column workspace and expanded Glisse drawer.

---

## 3. Environment & Toolchain Gotchas

- **Installing frontend dependencies in `web2/`:** `bun install --frozen-lockfile` (CI does the same; `web2/bun.lock` is committed).
- **Installing frontend dependencies in `web/`:** CI runs `bun install --frozen-lockfile` there. `web/bun.lock` includes `geist` (`^1.9.2`) and `glisse` (`^1.0.1`), and that frozen install completes without lockfile changes. Do not use `npm install --no-package-lock` for this tree. (`bun test` works normally.)
- **Running Python tests:** Always use `uv run --all-extras pytest` (bare `uv run pytest` lacks `fastapi`).
- **Running Playwright E2E (old `web/`, removed; history only):** Set `PW_CHROMIUM_CHANNEL=chrome` (uses system Chrome). Stop any running server on port `8000` first, because Playwright's `webServer` starts the removed legacy server entry point on `127.0.0.1:8000` with `reuseExistingServer: false`. The `web2` e2e starts the new server on port 4181 (`CASEMOOR_E2E_PORT` overrides it); free that port first.
- **Glisse + `contrast.js` notes:**
  - `--lg-fill` must be set on `.app-shell` (not only `:root`) so it overrides Glisse's `:where([data-theme=light])` default `#007aff`.
  - Filled Glisse buttons must specify explicit hex `background-color` (`var(--accent-ink)` / `var(--accent-ink-h)`) rather than Glisse's `color-mix()` hover, because `web/scripts/contrast.js` only parses `rgb()`/`rgba()`.
  - `.lg-button:not(:active):not([data-pressed]) > [inert][aria-hidden="true"] { visibility: hidden; }` prevents Glisse's 4-frame `opacity: 0.02` idle pre-warm clone from triggering false contrast failures without affecting active press animations.

---

## 4. Product & Compliance Guardrails (Do Not Regress)

These apply to both front ends. The `web2` guards are `web2/e2e/privacy-and-export.e2e.ts` (privacy banner, no export), `web2/e2e/primary-action.e2e.ts` (one enabled primary action) and `web2/src/no-raw-colors.test.ts`; the file names below are the old `web/` guards.

- Prototype is **not HIPAA compliant** and not connected to a real clinical model. Keep `.privacy-banner` visible on every screen: outside the workspace scroller on the desktop shell, and pinned when the page itself scrolls.
- Never add an Export button or menu entry (Q7, enforced by `web/tests/export-ui.test.ts` and `web/e2e/workspace.e2e.ts`).
- Keep **Prepare / Approve / Send** strictly separate in `EgressReviewPanel`, and enforce **one enabled `.primary-button` at a time** in `.section-canvas` (`web/e2e/section-edit.e2e.ts`).
- `SourceCard` sits beside the editor above 1280px and spans the full width under the editor at 1280px and below. It is never a modal overlay and never fabricates page numbers.

---

## 5. Suggested Next Steps

1. **Do not start a live model or M2 until the user explicitly prioritizes one named item.** M2 includes export. The no-export rule in section 4 stays in force until that prioritization names export. If a named item is prioritized, keep the exact egress preview, redaction gate, and audit log intact.
2. **Optional layout check, unstarted until the user prioritizes mobile.** Verify `prefers-reduced-transparency: reduce` and narrow layouts at `720px` with Glisse drawers. Do not add a dark theme as part of that check.
3. **README sync** (only when user-facing product capabilities or counts change): update `README.md`, `README.zh-CN.md`, and `README.en.md` together per [`AGENTS.md`](AGENTS.md).
