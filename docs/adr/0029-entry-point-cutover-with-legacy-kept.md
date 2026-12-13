# ADR 0029：入口切換到 `psychtool_next`，保留舊入口

日期：2026-12-13。狀態：Accepted（接受）。需求：R1.4、R1.5、R7.1、R7.2、R10.5；切換提交 `46fcdb7`（分支 `redesign-impl`）。

## 背景

ADR 0024 的十二個 capability 都已設為 `new`，且各有切換前評審（ADR 0027）。使用者最常用的入口是 `psychtool` 與 `psychtool-server`，以及非技術使用者的桌面啟動器（ADR 0023）。

## 決策

`pyproject.toml` 的 console-script：

| 名稱 | 指向 | 供應的前端 |
|---|---|---|
| `psychtool` | `psychtool_next.interfaces.cli.app:app` | 無 |
| `psychtool-server` | `psychtool_next.interfaces.server.main:main` | `web2/dist` |
| `psychtool-legacy` | `psychtool.cli.app:app` | 無 |
| `psychtool-legacy-server` | `psychtool.server.main:main` | `web/dist` |

- 新入口預設仍是 `PSYCHTOOL_PROFILE=fake` 與離線 FakeTransport；`http` 與 `vertex` 要明確選擇，`ProfilePolicy` 的規則與 ADR 0022 相同（R4.8、R4.9）。
- 新伺服器的預設資料庫是 `local-data/psychtool_next.db`，與舊系統的 `local-data/psychtool.db` 分開，兩個系統不會互相寫入對方的檔案。新 CLI 與新伺服器用同一個路徑解析（`psychtool_next/adapters/store/location.py`），`PSYCHTOOL_DB_PATH` 對兩者都生效；`CaseStore` 開檔前以唯讀方式檢查，拒絕任何不是新實作資料庫的檔案（包含舊資料庫），錯誤只含類型，且不寫入該檔案。把舊資料搬進新庫用 `LegacyImporter`（`psychtool_next/adapters/legacy_import/importer.py`）；目前它是 Python API，沒有 CLI 命令。
- 新 CLI 的命令為 `case`、`material`、`claims`、`fields`、`section`、`egress`、`review`、`export`、`dash`；舊 CLI 的 `init`、`import`、`import-json`、`draft`、`eval`、`judge` 只在 `psychtool-legacy` 提供。`export` 仍只作用於 JSON 工作區（R7.3）。
- 桌面啟動器（`launchers/`）改為啟動新伺服器；Playwright 的舊 `web/` e2e 設定改為啟動 `psychtool-legacy-server`。
- 回退有三條路：把 `capabilities.json` 的值改回 `legacy`、改用 `psychtool-legacy*` 入口、或還原切換提交。舊套件與 `web/` 完整保留（R1.5）。

## 後果

- 兩套實作並存，直到另案決定移除舊套件；移除前須先處理仍依賴舊套件的差分測試（ADR 0024）。
- 舊文件中寫 `uv run psychtool-server` 供應 `web/dist` 的地方已過期，改以 `web2/dist` 為準，要看舊畫面用 `psychtool-legacy-server`。
- 切換不改變隱私邊界：沒有 HIPAA 合規聲明，沒有真實患者資料，沒有真實模型評測記錄。
