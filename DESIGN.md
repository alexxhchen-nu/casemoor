# Casemoor Workbench — Design System (`DESIGN.md`)

This document codifies the design system of the **web2 workbench** (`web2/`), the front end served for the Casemoor workspace (currently served via `psychtool-server`). When implementation and this document diverge, prefer the verified tokens and tests in `web2/src/styles/tokens.css` and `web2/e2e/`, then update this file in the same change. A drift between the token table below and `tokens.css` fails `python -m tools.planlint --css web2/src/styles/tokens.css` (ADR 0026).

The previous front end (`web/`) was removed in casemoor-rename task 3.3 and is not described here.

Product boundaries, clinical truthfulness rules, and non-goals remain governed by [`PRODUCT.md`](PRODUCT.md). Layout decisions are recorded in [ADR 0028](docs/adr/0028-web2-workbench-layout.md).

---

## 1. Visual Direction & Principles

- **Calm, flat, gallery alabaster therapeutic workbench (90/8/2 restraint):** Warm gallery alabaster surfaces (`>= 90%`, `#FDFCFA` / `#F7F6F2`) paired with deep gallery charcoal-moss (`#171916`), botanical moss (`<= 8%`, `#435A47`) for primary focus and active guidance lines, and soft sage mist (`<= 2%`, `#EEF3EE` / `#DCE6DE`) accents for low-strain reading and source verification, aligned with the `oil-oil` / `Oil UI` calm gallery aesthetic.
- **One primary action at a time:** Exactly one button is enabled and styled primary in the `PrimaryActionBar`. The flow is `Prepare request` → `Approve request` → `Send once` → `Save section` → `Approve section`; the other four are disabled secondary buttons (`web2/e2e/primary-action.e2e.ts`, requirement 6.6).
- **Source-first, never modal:** Selecting a claim or citation opens it in the `Source` tab of the right inspector while the editor stays mounted and editable (requirement 6.2).
- **Never color alone:** Every status pairs color with a glyph and a text label (`○` Empty, `!` Draft, `?` Needs review, `✓` Approved).
- **No decorative noise:** Clinical prose and the exact egress preview stay on opaque paper. Frosted glass is limited to navigation chrome and degrades to opaque surfaces under `prefers-reduced-transparency: reduce`.
- **No Export entry:** The workbench has no export button, link, or menu item (requirement 6.5; `web2/e2e/privacy-and-export.e2e.ts`, `web2/e2e/components.e2e.ts`).

---

## 2. Color and Layout Tokens (`web2/src/styles/tokens.css`)

`tokens.css` is the only stylesheet allowed to contain raw color literals; `web2/src/no-raw-colors.test.ts` scans the rest. All UI surfaces reference custom properties from `:root`.

| Token | Value | Role |
| --- | --- | --- |
| `--paper` | `#FDFCFA` | Primary surface, clinical writing field |
| `--paper2` | `#EBEAE2` | Subtle secondary surface (card footers, location pills, section rail) |
| `--paper3` | `#E3EAE6` | Hover tint, quoted passage fill, progress track |
| `--card` | `#FDFCFA` | Opaque content card (egress meta and preview) |
| `--sheet` | `#F7F6F2` | Gallery alabaster writing sheet behind the editor |
| `--card-quiet` | `#F4F6F4` | Quiet card surface |
| `--ink` | `#171916` | Primary text, privacy banner background |
| `--ink2` / `--muted` | `#525951` | Secondary text, labels, metadata |
| `--line` | `#DFDDD4` | Structural dividers and card borders |
| `--line2` | `#D4D1C6` | Stronger dividers, preview box borders |
| `--ctl` | `#6D766D` | Interactive control borders (at least 3:1 non-text contrast on paper/sheet) |
| `--accent` | `#435A47` | Active rail indicator, quote border, brand mark fill |
| `--accent-ink` | `#435A47` | AAA-verified botanical moss primary action fill and accent text on gallery paper |
| `--accent-ink-h` | `#2F4233` | Primary action hover |
| `--accent-bg` / `--accent-soft` | `#EEF3EE` | Selected or hovered row surface |
| `--ok` / `--ok-bd` / `--ok-bg` | `#2C5E3E` / `#3E7853` / `#EAF2EC` | Approved, verified, saved |
| `--chk` / `--chk-bd` / `--chk-bg` | `#7D5310` / `#9E6E0C` / `#FBF3DF` | Draft, needs review, clinician-authored, synthetic confirmation |
| `--un` / `--un-bd` / `--un-bg` | `#8F3829` / `#B64A36` / `#FBF0EC` | Empty, unverified, error banners |
| `--hl` | `#DCE6DE` | Text selection and source passage highlight |
| `--glass-surface` | `rgba(253, 252, 250, 0.82)` | Frosted chrome surface (top bar) |
| `--glass-surface-strong` | `rgba(253, 252, 250, 0.92)` | Frosted elevated chrome |
| `--glass-surface-subtle` | `rgba(247, 246, 242, 0.80)` | Secondary frosted strip |
| `--glass-blur` | `blur(18px) saturate(140%)` | Backdrop blur (removed under `prefers-reduced-transparency: reduce`) |
| `--glass-rim` | `rgba(253, 252, 250, 0.95)` | Specular top inset rim highlight |
| `--topbar-h` | `56px` | Top bar height |
| `--rail-w` | `256px` | Section rail width |
| `--inspector-w` | `360px` | Source and Case inspector width |
| `--reading-w` | `680px` | Reading width for prose |

Other tokens in `tokens.css` (type sizes in `rem` for 200% zoom, spacing `--space-1`…`--space-7`, radii) are not repeated here; the file is their source.

### Contrast Floor (enforced by `web2/e2e/contrast.e2e.ts`)
- Normal text: at least **4.5:1**.
- Large text and non-text indicators (control borders, current-item and selected-tab indicators, focus ring): at least **3.0:1**.
- Focus ring: a visible ring on `:focus-visible` for every tab stop (`web2/e2e/keyboard.e2e.ts`).

---

## 3. Typography & Origin Rules

The server sends a strict Content-Security-Policy (ADR 0011, `psychtool_next/interfaces/server/security.py`). Fonts and scripts load only from the page's own origin (requirement 6.8); fonts are bundled by Vite (SIL OFL 1.1).

- **Sans & Section Headings (`--sans`, `--serif`):** `"Allo"` (variable `.woff2` with `wght`, `ROND`, and `opsz` axes + true obliques from npm `allo-font`). Enables `"ss02" 1` (`I`/`l`/`1`/`O`/`0` clinical disambiguation), `"tnum" 1` (tabular numerals), and calm roundness `"ROND" 24`. Body `0.9375rem / 1.6`; editor prose `0.9375rem / 1.75`; headings `1.875rem–2.25rem`; labels `0.75rem–0.8125rem`.
- **Mono (`--mono`):** `"IBM Plex Mono"` (`.woff2` from `@fontsource/ibm-plex-mono`). Case IDs, source IDs, version tags, hashes, and the egress preview.
- **Tabular numerals:** `font-variant-numeric: tabular-nums` and `"tnum" 1` on counts (`.rail-count`, `.topbar-status`).
- **No component library:** web2 does not use `glisse`. Controls are native elements styled with the tokens above.

---

## 4. Layout Shell & Breakpoints

```text
[ top bar (--topbar-h) ]  Brand | Case | Status
[ privacy banner ]        Persistent development notice (outside the scroll regions)
[ workbench grid ]        section rail (--rail-w) | editor (1fr) | inspector (--inspector-w)
                          Inspector tabs: Source | Case
```

![Casemoor four-layer architecture and egress trust boundary](assets/readme/architecture.svg)

End-to-end boundaries across `web2/` and the four-layer `psychtool_next` backend (`interfaces` → `application` → `domain` ← `adapters` and `Shared Egress Gate`; ADR 0022, ADR 0025).

| Breakpoint | Behavior |
| --- | --- |
| `>= 1101px` | Shell is locked to the viewport; the three regions scroll independently in one row (`layout.e2e.ts`: three columns in one row at 1440×900 and 1280×800). |
| `<= 1100px` | Shell unlocks to page scroll; the rail and editor share one row, and the inspector spans the full width below them. |
| `1025px–1180px` | Top bar stays a single row. |
| `<= 1024px` | The grid stacks. The rail becomes a horizontal scroll-snap strip above the editor, the inspector sits below the editor, and the editor toolbar unsticks (`layout.e2e.ts`). |
| `<= 900px` | Top bar wraps with compact padding. |
| `<= 720px` | The top bar separator is hidden. |

---

## 5. Component Patterns

- **Inspector tabs (`Source` | `Case`):** A `tablist` with roving `tabindex`; Left, Right, Home and End move and activate. `Source` shows the selected claim's source passage or an empty hint; `Case` holds create-case and add-material forms. Selecting a claim or citation switches to `Source`.
- **PrimaryActionBar:** Sticky, with all five flow buttons in a fixed order and one line of hint text that states what the current step means (for example, approving a request only allows sending it and is not clinical approval). Saving is not approval.
- **Section rail rows:** A two-column grid. The title takes the flexible column and wraps inside it. The status tag sits in its own right-aligned column and never wraps to a second line. This is asserted by geometry in `web2/e2e/layout-responsive.e2e.ts`, not by screenshot alone.
- **Section editor:** A text area that starts at 12 lines (`rows={12}`) and grows with its text up to `max(30rem, 50vh)`, so the sticky action bar stays on screen.
- **Source card:** Shows only locations the material really has; never fabricates page numbers.
- **Privacy banner:** Outside the scrollable regions. Text: "Development build. Synthetic or public materials only. Not approved for real patient data." It makes no compliance claim (requirement 6.4; `web2/e2e/privacy-and-export.e2e.ts`).

---

## 6. Guardrails & Verification

- **Reduced motion and transparency:** Transitions and smooth scrolling are disabled under `prefers-reduced-motion: reduce`; glass surfaces are opaque under `prefers-reduced-transparency: reduce` (`web2/e2e/preferences.e2e.ts`).
- **Visual baselines are per platform.** Screenshot baselines live in `web2/e2e/baselines/<platform>/`. Only `win32` is committed. Font rendering differs per OS, so a platform never compares against another platform's images, and a platform with no baselines fails the visual spec. They are a regression guard, not independent evidence that the screen matches this document.
- **The visual CI step is non-blocking for now.** There are no `linux` baselines, so the CI step `Visual regression (needs linux baselines)` runs with `continue-on-error` and writes a "not verified" warning to the job summary. Create baselines by running the `ci` workflow manually with `update_baselines`, review the images, commit them, then remove `continue-on-error`.
- **Threshold:** The visual spec allows at most **2.0%** masked diff at `1440×900`, `1280×800`, and `1024×768` (`web2/src/visual-threshold.test.ts` locks the number and the viewports).
- **Required checks before shipping UI changes:**
  ```bash
  cd web2 && bun install --frozen-lockfile
  cd web2 && bun run typecheck
  cd web2 && bun run lint
  cd web2 && bun run test
  cd web2 && bun run e2e          # builds first; set PW_CHROMIUM_CHANNEL=chrome to use system Chrome
  python -m tools.planlint --css web2/src/styles/tokens.css
  ```
  - `web2/e2e/contrast.e2e.ts` must report **0 failures**.
  - On a platform without committed baselines, run `PSYCHTOOL_UPDATE_BASELINES=1` once and review the images before committing.
