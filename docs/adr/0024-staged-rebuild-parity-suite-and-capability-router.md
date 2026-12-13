# ADR 0024：分階段重建，以 Parity_Suite 與 capability router 控制切換

日期：2026-12-13。狀態：Accepted（接受）。需求：R1.1–R1.5、R10.5（`.kiro/specs/psychtool-redesign`）。

## 背景

原實作（`psychtool/`、`web/`）已能運行，但分層不清、前端與後端的規則各有一份。重建若一次換掉全部，就沒有辦法證明新系統做的事和舊系統一樣，出問題時也沒有退路。

## 決策

重建分階段進行，舊系統在最終切換記錄寫入 `WORKLOG.md` 前一直可執行（R1.5）。

- **Parity_Suite**（`tests/parity/`）：先在舊系統上錄下行為，涵蓋建案、上傳、主張審閱、章節編輯、egress 與當機後恢復（R1.1）。同一套測試以環境變數 `PSYCHTOOL_IMPL=legacy|new` 選擇要打的實作，預設 `legacy`。
- **capability 與 router**：行為切成十二個 capability（`case_store`、`ingest_upload`、`claims`、`section_service`、`egress_flow`、`transports`、`citecheck`、`legacy_importer`、`server`、`cli`、`tui`、`workbench`）。`psychtool_next/capabilities.json` 記錄各自用 `legacy` 或 `new`；`CapabilityRouter`（`psychtool_next/application/capability_router.py`）在對應檢查失敗時改回 `legacy`（R1.2、R1.3）。
- **證據載入器**：`psychtool_next/application/parity_results.py` 讀 JUnit XML，依 `psychtool_next/parity_checks.json`（人寫的 capability → 測試 classname 前綴對照）判定。對照表的任何前綴沒有結果即視為紅，不會靜默變綠；skipped 也算紅（R1.4）。
- **有意差異**：新舊決定不同時，要以 strict xfail 或差分測試明確記為有意差異並附需求編號，不算失敗（R10.5）。目前記錄的有 R4.7（模型輸出含識別碼時新系統進入 blocked）、零寬字元篩查比舊系統嚴、範本 manifest 欄位型別採嚴格型別。

## 後果

- 切換是設定值，不是程式搬移；退回只要把 `capabilities.json` 的值改回 `legacy`，或改用 `psychtool-legacy` 入口（ADR 0029）。
- 沒有 parity 模組的 capability（`citecheck`、`transports`、`legacy_importer`、`tui`、`workbench`）以差分、單元與 e2e 套件為證據，對照表須明列。
- 差分測試（`citecheck`、`legacy_importer`）仍需要舊 `psychtool` 套件存在；刪除舊套件前須另案處理。
- 這套機制證明的是「與錄下的舊行為一致」，不證明那些行為本身臨床有效，也不是 HIPAA 合規證明。
