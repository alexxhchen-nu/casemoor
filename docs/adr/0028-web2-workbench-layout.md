# ADR 0028：web2 工作台版面（三區、Source／Case 頁籤、固定的單一主要動作）

日期：2026-12-13。狀態：Accepted（接受）。需求：R6.1–R6.14、R4.5（`.kiro/specs/psychtool-redesign`）。取代 ADR 0019 中桌面三欄的具體配置；ADR 0019 的原則（來源卡不是對話框、不編造頁碼、不移植匯出按鈕）不變。

## 背景

`web/` 的右欄把來源卡與建案、範本、六項工具放在一起，頁面上常同時有多個可按的主要按鈕，窄視窗下版面會被截斷。重建要有一套能以幾何斷言驗證的版面。

## 決策

`web2/` 是新的前端（React、Vite、TypeScript strict），由 `psychtool-server` 供應 `web2/dist`。版面與互動規則：

- **三區**：左側段落欄（`--rail-w` 256px）、中間編輯器、右側檢視器（`--inspector-w` 360px）。1101px 以上時殼層鎖在視窗高度內，三區各自捲動；1024px 以下段落欄改為編輯器上方的橫向條，檢視器移到編輯器下方。
- **檢視器兩個頁籤**：`Source`（選取主張或引用時顯示來源段落，編輯器保持掛載且可編輯，R6.2）與 `Case`（建立個案、加入材料）。頁籤用 roving tabindex，方向鍵、Home、End 可切換。
- **固定的 PrimaryActionBar**：任何時刻只有一個可按的主要按鈕（Prepare request、Approve request、Send once、Save section、Approve section 依流程狀態輪替，R6.6），其餘為停用的次要按鈕；按鈕列為 sticky，捲動時保持在畫面內，並附一行說明該步驟的意義（例如批准請求不是臨床批准）。
- **段落欄的列**：兩欄格線，標題在彈性欄內換行，狀態標籤固定在右側自己的欄，不掉到第二行。
- **編輯區**：預設 12 行，隨文字增高，上限由 CSS 控制。
- **隱私提示**：橫幅在可捲動區之外常駐，文字為 "Development build. Synthetic or public materials only. Not approved for real patient data."，不聲稱合規（R6.4）。
- **無匯出入口**（R6.5）、狀態以顏色加符號加文字（R6.3）、所有顏色／字級／間距來自 `web2/src/styles/tokens.css`，元件內不得有原始色碼（由 `src/no-raw-colors.test.ts` 掃描，R6.7）、字型與腳本只從本機來源載入（R6.8）、減少動態與減少透明的偏好（R6.9、R6.10）、對比與鍵盤操作（R6.11、R6.12）。
- **DESIGN.md 與 token 同步**：`python -m tools.planlint --css web2/src/styles/tokens.css` 比對（ADR 0026，R6.13）。UI 文字為英文（R6.14）。

視覺回歸比對的基準圖依平台分開存放於 `web2/e2e/baselines/<platform>/`，目前只入庫 `win32`。Linux 基準圖尚未入庫，所以 CI 的視覺步驟暫為不阻擋（`continue-on-error`），並在工作摘要警告「未驗證」。補上並審閱 Linux 基準圖後，須移除該行。

## 後果

- 版面回歸由 `layout-responsive.e2e.ts` 的幾何斷言守住，不單靠 2% 的截圖閾值（見 `docs/solutions/best-practice/visual-threshold-misses-local-layout.md`）。
- 截圖基準圖只是回歸護欄，不是畫面符合設計稿的獨立證據。
- 舊 `web/` 保留供 `psychtool-legacy-server` 使用（ADR 0029）。
