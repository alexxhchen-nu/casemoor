# ADR 0025：分層的 `psychtool_next`，以 import-linter 與型別、格式檢查強制

日期：2026-12-13。狀態：Accepted（接受）。需求：R3.1、R3.2、R3.5、R10.1。

## 背景

舊實作的規則散在 `psychtool/core`、`psychtool/gateway`、`psychtool/server` 與前端，互相匯入沒有限制。重建需要一個依賴方向固定、可由機器檢查的結構，並且不能再依賴舊套件。

## 決策

新套件 `psychtool_next` 分四層，由外到內為 `interfaces` → `adapters` → `application` → `domain`，內層不得匯入外層。契約寫在 `.importlinter`，CI 的 `quality` 工作跑 `lint-imports`：

- `layers`：四層依序，違反即失敗並指出該匯入（R3.5）。
- `domain-pure`：`domain` 不得依賴 `interfaces`、`adapters`，也不得匯入 `fastapi`、`uvicorn`、`typer`、`textual`、`rich`、`sqlite3` 或舊 `psychtool`。
- `no-legacy`：整個 `psychtool_next` 不得匯入舊 `psychtool`（R10.1）。planlint 另有 `legacy-import` 規則以 `ast` 掃描同一件事，兩道守門互相獨立。

程式碼檢查：`ruff check` 與 `ruff format --check`（規則集見 `pyproject.toml`）、`mypy` strict；前端 `web2` 用 TypeScript strict 與 ESLint（R3.1–R3.3）。依賴以 `uv.lock` 與 `web2/bun.lock` 鎖定（R3.7）。`gitleaks` 秘密掃描在 CI 獨立工作中執行（R3.8）。

舊 `psychtool/`、`tests`、`scripts`、`web`、`web2` 排除在 ruff 之外；mypy 排除舊套件、`tests/` 與 `scripts/`。

## 後果

- 新程式碼的放置位置由層決定；要跨層的需求要先在內層定義介面。
- `psychtool_next` 內曾有的 `legacy_core` 橋接已刪除，純邏輯（抽取、篩查、遮蔽、引用檢查）在 `domain` 重建；與舊實作的差異以 ADR 0024 的差分測試和有意差異記錄。
- 檢查通過只表示依賴方向與型別一致，不表示行為正確；行為由 Parity_Suite 與單元測試證明。
