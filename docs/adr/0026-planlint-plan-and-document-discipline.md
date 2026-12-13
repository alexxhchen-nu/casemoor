# ADR 0026：planlint，計畫與文件紀律的機器檢查

日期：2026-12-13。狀態：Accepted（接受）。需求：R2.1、R2.4–R2.7、R6.13、R8.2、R8.4、R9.4、R9.5、R10.1。

## 背景

「每個決策有 ADR、每次進展有 WORKLOG、文件只寫已驗證的事」若只靠記得，很快就會失守。舊 README 與 HANDOFF 在入口切換前就已過期過一次。

## 決策

`tools/planlint`（`python -m tools.planlint`）是靜態檢查，CI 的 `quality` 工作每次執行。它檢查：

- **ADR 編號**：`docs/adr/` 的四位數前綴唯一、從 0001 起無缺號（R2.1）。
- **WORKLOG 欄位**：每則 `## ` 條目有含時區的完整時間戳、`**執行模型**`、變更、實際核驗結果與未解決事項（R2.4）。
- **未驗證聲明**：README、`AGENTS.md`、`DESIGN.md`、`WORKLOG.md` 與 ADR 中，宣稱 HIPAA 合規、臨床有效、模型性能、測試通過數或覆蓋率的行，若同一行沒有「反引號命令加結果」或明示的證據標記，且不是否定句，就報錯（R2.5、R8.2）。這是啟發式檢查，偏向漏報而非誤報。
- **README 一致性**：三份 README 的圖表數字相互一致、與 `AGENTS.md` 要求的數字一致，並與 `references/`、`fixtures/` 的來源檔計數一致（R2.6）；相對連結與 `img src` 必須存在、語言切換連結齊全（R2.7）；`assets/readme/*.svg` 必須靜態、有 `viewBox`、`rx`、`<title>`，無腳本、`foreignObject` 與外部資源（R8.4）。
- **設計 token**：加上 `--css web2/src/styles/tokens.css` 時，比對 `DESIGN.md` 的 token 表與 CSS `:root`（R6.13）。
- **Learning_Note 守衛**與**切換前評審**：`docs/solutions/` 的每則筆記必須指向實際存在的守衛（R9.4）；`capabilities.json` 中設為 `new` 的 capability 必須在 WORKLOG 有 `Review:` 條目（R9.5）。
- **舊套件匯入**：禁止 `psychtool_next` 匯入舊 `psychtool`（R10.1）。

既有的舊 WORKLOG 條目與少數舊行不符合新規則，記在 `tools/planlint/baseline.txt`；歷史條目不改寫，新條目不得加入基線。

## 後果

- 寫文件時，數字與狀態聲明要嘛附上本次執行過的命令與結果，要嘛不寫。
- 啟發式的聲明檢查會放過換句話說的違規；它是輔助，不取代審閱。
- 基線只減不增；修正來源後要從基線移除對應條目。
