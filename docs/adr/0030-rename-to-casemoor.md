# ADR 0030：產品改名為 Casemoor
日期：2026-12-13。狀態：Accepted（接受）。需求：R1.1–R1.5、R3.1–R3.5、R4.1–R4.9、R5.1–R5.4、R6.1–R6.3（`.kiro/specs/casemoor-rename/`）。
## 背景
產品名 `psychtool` 是開發期的暫名，另有私有倉庫名 `psych-tools` 與本機目錄名 `eugenia` 三種寫法並存。重建（PR #27）已讓新實作成為預設入口，舊實作（`psychtool/`、`web/`）依 ADR 0029 暫時保留。使用者決定把產品、套件、命令與設定統一命名為 Casemoor，並在改名前移除舊實作、審計公開歷史。
## 決策
產品名為 **Casemoor**。範圍如下：
- 套件與命令（R4.1）：套件 `psychtool_next` 改名為 `casemoor`；`pyproject.toml` 的專案名為 `casemoor`；入口為 `casemoor` 與 `casemoor-server`。舊入口 `psychtool-legacy*` 隨舊實作移除（R3.3）。
- 環境變數（R4.2、R4.3）：前綴改為 `CASEMOOR_`。程式碼不讀任何 `PSYCHTOOL_` 變數，也不提供別名。若啟動時設有舊前綴變數，CLI 與伺服器印出固定警告，只含變數名與其 `CASEMOOR_` 替代名，不含值，也不使用該值。不做別名的理由：別名會讓舊的設定（包括放行規則）靜默繼續生效，而警告能讓人看見並改正。
- 資料庫檔（R5.1–R5.4）：預設檔改為 `local-data/casemoor.db`，`CASEMOOR_DB_PATH` 覆寫。預設檔不存在而舊的 `local-data/psychtool_next.db` 存在時，CLI 與伺服器顯示固定提示，不開啟、不移動、不修改舊檔。`casemoor db migrate` 在唯讀檢查後把舊檔複製成 `casemoor.db`，驗證副本，保留舊檔；目標已存在則拒絕且不寫入。
- 工作階段鍵：`X-Casemoor-Token`、`casemoor-session`、`casemoor.case`。
- 品牌文字（R4.4）：啟動橫幅、儀表板標題、網頁標題與介面品牌字都寫 Casemoor，包括 ADR 0023 的固定文案「Start Casemoor」（啟動器為 `Start Casemoor.command` 與 `Start Casemoor.cmd`）。ADR 0023 的原文不改，改名後的對應文字以本 ADR 為準。
- 文件（R4.6、R4.7）：三份 README、`AGENTS.md`、`GLOSSARY.md`、`CODING_STANDARDS.md`、`REVIEW.md`、`PRODUCT.md`、`STRATEGY.md`、`HANDOFF.md`、`DESIGN.md`（只改文字）、`docs/agents/*`、`docs/solutions/*`、`references/`、`templates/`、`video/` 與本機 issue tracker 使用新名。`AGENTS.md` 描述的倉庫是公開倉庫 `alexxhchen-nu/casemoor`。
- 視覺與品牌：Oil UI 的視覺設計由使用者提供並定稿（提交 `64019ec`）：11 張 README SVG、`web2/src/styles/tokens.css`、`web2/public/favicon.svg`、`DESIGN.md` 與 win32 基線。本次改名不修改其中任何樣式、字型或版面。`AGENTS.md` 的視覺資產規則隨之更新：新圖尺寸為 hero 1200×360、workflow 1200×400、architecture 1200×520、章節橫幅 1200×112；調色板改為 Oil UI。原先「輔助文字 ≥18」的統一字號下限被廢止，因為新設計刻意用 10–14px 的等寬小標籤、藥丸標籤與註記，那條下限與設計不相容；改為遵循可讀性與 WCAG 對比度，並由 `tools/planlint/svg.py` 做靜態檢查。靜態安全規則不變：禁止 `<script>`、`foreignObject`、外部字型與網路資源，必須有 `viewBox`、圓角 `rx` 與 `<title>`。
- 舊實作退役（R3.1–R3.5）：差分與平行測試改為比對從舊實作錄下的凍結輸出（oracle fixtures，`tests/fixtures/oracle/`），不再匯入舊套件。`LegacyImporter` 仍可讀舊資料庫與 JSON 工作區，其測試使用已提交的合成舊版存儲 fixtures（`tests/fixtures/legacy_store/`）。import-linter 與 planlint 中針對舊套件的規則改為只保留仍有意義的守衛。
- 遠端改名（R6.1–R6.3）：本 ADR 所在分支先以拉取請求供使用者審閱。GitHub 倉庫改名為 `casemoor`、更新 `origin`、確認舊網址重新導向，都在使用者確認之後才做；在那之前 `origin` 仍是 `alexxhchen-nu/psychtool`。
- 不變的邊界：沒有 HIPAA 合規聲明、沒有臨床有效性或模型表現結論；只用合成資料；預設 `fake` 檔；`http` 僅限本機端點、`real` 檔對任何傳輸都拒絕非本機端點。
## 名稱搜尋的限制
改名前只查了 PyPI、npm、GitHub 與一般網頁搜尋。沒有查 USPTO、WIPO 等商標資料庫，所以這不構成名稱可用或商標可用的結論。要在公開發佈或商業使用前，另行做商標檢索。
## 公開歷史審計摘要（R1）
審計只讀，不改寫歷史。範圍是遠端所有分支與標籤可達的 110 個提交：
- gitleaks：0 個發現，使用與不使用 allowlist 都是 0。
- 標識符樣式檢查（種類見 `references/redaction.md`）：命中的都是合成佔位值。
- 受限材料檢查（見 `references/assessment-materials-boundaries.md`）：0 個。
審計輸出只記數量，不含命中值。
## 歷史記錄與舊名殘留
ADR 0001–0029、既有 `WORKLOG.md` 條目與 `docs/archive/` 保留原文，仍含舊名。另有幾類檔案必須含舊名：守衛檔（`.importlinter`、`tools/planlint/legacy_imports.py` 及其測試、`tests/next/test_import_contracts.py`，用於禁止匯入舊套件）、資料庫遷移程式與測試（要命名舊檔 `psychtool_next.db`）、舊環境變數警告的程式與測試，以及凍結的 oracle 與舊版存儲 fixtures。
## 後果
- 設有 `PSYCHTOOL_` 變數的使用者會看到警告，而且設定不再生效，須改用 `CASEMOOR_`。
- 已有 `psychtool_next.db` 的使用者須在建立 `casemoor.db` 之前執行 `casemoor db migrate`；任何命令都會建立空的 `casemoor.db`，之後須先移開它才能遷移。
- 公開倉庫網址在遠端改名後才會變；改名前文件裡的 `casemoor` 網址尚未存在。
