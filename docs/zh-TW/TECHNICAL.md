# Rust-first 技術文件（繁體中文・台灣） · v1.1.1

Linux x86_64 上的 571 項 Python 測試全數通過。Apple Silicon 僅進行跨目標檢查。下文的 Mac 實機結果來自 v1.1.0。 `LOCAL_DIAGNOSIS_ONLY`

[README](README.md) · [原生 CLI 完整規格](../technical/RUST-FIRST.md) · [測試證據](../RELEASE-EVIDENCE.md)

![詳細流程圖](../../assets/runtime-flow-zh-TW.svg)

## 現行 Rust 入口

示範、收件／路由帳本、規範 JSON/HMAC、認證 SQLite WAL 持久日誌、限定收件者的 page/feed、完工稽核、本機通訊用戶端／伺服器、檔案認定書發行與驗證皆由原生 Rust 執行。規劃、評估與主機整合的 Python 工具仍是明確相容功能，不會悄悄回退。

```sh
./swarm-signal doctor
./swarm-signal demo --lanes 4
./swarm-signal build  # source-only checkout, existing Rust required
python3 -B tools/native-ledger-rust/tests/public_cli_smoke.py
```

- `ledger DB_PATH`：JSON-lines 輸入／輸出。一般帳本與認證日誌需不同檔案。
- `serve DB MANIFEST_JSON BASE64_KEYS_JSON`：本機回環，輸出 READY 的連接埠，接納上限8，絕對期限。
- `client MANIFEST_JSON ACTOR_KEY_JSON ACTOR PORT`：append/events/feed JSON 請求，簽章綁定 manifest、actor、每個連線的 challenge。各行為者僅持有自己的金鑰。
- `issue` / `verify`：使用實際成果物、證據位元組、獨立驗證金鑰及執行ID。拒絕覆寫既有輸出。[詳細參數](../technical/RUST-FIRST.md)。
- 無法驗證回應時是 UNKNOWN，不代表肯定沒有寫入；先比對日誌，再只重試同一個簽章封套，保留冪等性。
- 快取檢查路徑、schema、資料版本。recent-idle 是可選的研究模式，預設 FIFO；100位合成行為者循序負載讀取1.89倍、整體1.55倍，混合並行吞吐量未驗證。

Linux x86_64 及 Apple Silicon macOS 核心功能各自原生實測。Intel Mac、Windows、100／1000個真實AI、遠端身分、TLS及生產效能未確認。請勿公開真實金鑰或私人證據。

---

## 以下為舊 Python 產品的詳細設計與相容文件（歷史參考）

保留舊有設計及範例，現行預設入口與本機認定請採用上方 Rust CLI。舊版封裝及驗證數據僅代表當時的範圍。

# Swarm Signal 技術架構與 AI 整合指南

文中 245 項 ZIP 的雜湊屬於先前基準測試原始碼；目前五語言產品封存使用獨立的 SOURCE-MANIFEST.json（[產品基準](../RELEASE-EVIDENCE.md)）。

**產品 v1.0.0 · 私人原始碼基準版本**

[繁體中文介紹](README.md) · [English architecture](../technical/architecture.md) · [English AI integration](../technical/AI-INTEGRATION.md) · [Skill 規範](../../skills/swarm-signal/SKILL.md)

Swarm Signal 用於組織 AI 的獨立探索，讓探索者交換並保留可查證的證據。內容包括可攜式 Skill、Python 本機工具，以及選用的加速、診斷工具。它**不是**模型、代理啟動器、雲端服務、託管平台，也不是建立 AI 代理的 MCP 伺服器。產品 v1.0.0 與沿用的外掛 manifest 10.0.0 是兩個不同的版本軸。以下分別說明正式實作的介面、本機原型、合成測試和未完成的部署設計。

## 第一部：技術架構

### 1. 為什麼需要這種架構？

一道難題有多條探索路徑時，第一個失敗的方法可能很快幫助其他探索者避免重複踩坑。但只有明確的輸入、條件、版本和可重現證據才能產生這種價值。全面廣播會耗用閱讀、推論和通訊資源，還可能讓探索路徑太快趨於一致；每件小事都等待主管核准，也會拖慢工作。

Swarm Signal 的設計原則：

- 在跨路徑交流前，先留下各自的初始獨立假設，保留廣度與少數意見。
- 有選擇地交換簡短的新證據；必要警告優先送往有權接收的對象，不擴張授權範圍。
- 僅在完全相同的條件下判定證據重複；多數意見不是證明，未試過的方法不是已失敗的方法。
- 透過獨立驗證者檢查候選成果和收到的證據帶來的實際變更。合理拒絕與採用同樣需要驗證。
- 事先固定接受條件，目標達成型任務選第一個合格成果，最佳化型任務依品質改善、預算與期限收斂。
- 保留證據，透過主機獲准的原生機制停止不再需要的實際工作，確認停止狀態。

最終要交付可用的結果，不是增加事件數、測試數或 AI 自己給的分數。

### 2. 系統分層

```text
授權主機／專案擁有者：固定任務、輸入、評估方式、預算、權限
                      │ 主機使用自身能力啟動代理
          ┌───────────┼───────────┐
        探索 A       探索 B       探索 C...
       獨立假設      獨立假設      獨立假設
       獨立工作區    獨立工作區    獨立工作區
          └───────相關新證據───────┘
                      │
          本機認證傳輸／受信任日誌操作者
          簽署的有序事件、定向提議、實際接收回覆
                      │
          證據儲存            獨立驗證者
          SHA-256             實際測試與判定
                └──── 完成閘門 ────┘
                      │
             完成憑證／主機原生停止機制
                      │
             另外獲准的整合、部署或發布
```

圖示是架構關係，不是部署拓樸。內建認證通訊為本機 loopback TCP；跨主機代理啟動、遠端網路、工作區外的證據儲存及取消工作由主機另外提供。計算路由或摘要不代表已送出訊息。

| 層級 | 主要實作 | 範圍與限制 |
|---|---|---|
| 工作方法 | [SKILL.md](../../skills/swarm-signal/SKILL.md)、[主機操作](../../skills/swarm-signal/references/host-operator.md)、[選擇性分享](../../skills/swarm-signal/references/selective-sharing.md) | 可攜式指引，不能強制模型思考，也不授予新權限 |
| 基本事件、證據、競爭 | [signal_demo.py](../../skills/swarm-signal/scripts/signal_demo.py)、[durable_signal.py](../../skills/swarm-signal/scripts/durable_signal.py)、[evidence_bus.py](../../skills/swarm-signal/scripts/evidence_bus.py)、[competition_run.py](../../skills/swarm-signal/scripts/competition_run.py) | 本機事件與競爭元件，自我回報不等於密碼學認定 |
| 認證完成 | [auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py)、[journal_gate.py](../../skills/swarm-signal/scripts/journal_gate.py)、[completion_gate.py](../../skills/swarm-signal/scripts/completion_gate.py)、[certificate_gate.py](../../skills/swarm-signal/scripts/certificate_gate.py) | 指定認證完成協定的權威實作 |
| 通訊與投影 | [transport_gate.py](../../skills/swarm-signal/scripts/transport_gate.py)、[receipt_ledger.py](../../skills/swarm-signal/scripts/receipt_ledger.py)、[route_ledger.py](../../skills/swarm-signal/scripts/route_ledger.py)、[ready_probe.py](../../skills/swarm-signal/scripts/ready_probe.py) | 本機傳輸、接收紀錄、路由投影；不是遠端服務或全主機 ACL |
| 證據來源、權限 | [failure_card_v2.py](../../skills/swarm-signal/scripts/failure_card_v2.py)、[failure_link_audit.py](../../skills/swarm-signal/scripts/failure_link_audit.py)、[evidence_scope_gate.py](../../skills/swarm-signal/scripts/evidence_scope_gate.py)、[recipient_eligibility.py](../../skills/swarm-signal/scripts/recipient_eligibility.py)、[recipient_batch.py](../../skills/swarm-signal/scripts/recipient_batch.py) | 受信任主機的預檢與稽核，不能證明已存取或真實身分 |
| 失敗交換 | [failure exchange](../../tools/failure-exchange/README.md)、[priority_delivery.py](../../tools/failure-exchange/priority_delivery.py) | 選用的協調建議及排程，不推定收件或停止 |
| 觀察與執行輔助 | [swarm_cli.py](../../skills/swarm-signal/scripts/swarm_cli.py)、[multiswarm_observe.py](../../skills/swarm-signal/scripts/multiswarm_observe.py)、[process_supervisor.py](../../skills/swarm-signal/scripts/process_supervisor.py) | 本機狀態觀察、自行啟動的直接子行程控制；非 AI 託管 |
| 加速、診斷、分組 | [native route](../../tools/native-route/README.md)、[preflight](../../tools/swarm-preflight/README.md)、[pods](../../tools/pod-coordinator/README.md) | 選用 Rust 路由投影、版本固定的診斷或觀察分組；Python 日誌仍為權威 |
| 實驗設計與評估 | [real_trial_plan.py](../../skills/swarm-signal/scripts/real_trial_plan.py)、[evaluation_catalog.py](../../skills/swarm-signal/scripts/evaluation_catalog.py)、[coverage_audit.py](../../skills/swarm-signal/scripts/coverage_audit.py)、[usage_receipts.py](../../skills/swarm-signal/scripts/usage_receipts.py)、[evaluation_policy.py](../../skills/swarm-signal/scripts/evaluation_policy.py) | 驗證計畫及證據輸入，不證明真實試驗已執行 |

採用適合任務的最小組件，不是全套安裝為常駐服務，也不宣稱所有組件都已整合到每個執行平台。

### 3. 事件生命週期：區分一般模型和認證協定

[事件層設計](../../skills/swarm-signal/references/event-layer.md) 描述開始、進度、心跳、依賴、候選成果、失敗、驗證與停止。本機原型如 `signal_demo.py` 實作其中有限的範圍，用於模擬或觀察；其設計範例不能直接當作認證事件格式。

認證流程以 `completion_gate.py` 的具體規格為準。Manifest 範例：

```json
{
  "run_id": "example-run",
  "workers": ["explorer-a", "explorer-b"],
  "verifiers": ["independent-verifier"],
  "criteria": ["fixed-regression-suite", "acceptance-check"],
  "candidate_worker": "explorer-a"
}
```

Manifest 必須恰有上述欄位。至少兩位不同的探索者、一位不同且獨立的驗證者，兩組不能重疊。候選成果指定探索者 `candidate_worker` 必須預先固定。多候選競爭不能用單一候選憑證替代；先依競爭流程評估，再按預先註冊的規格進行憑證驗證，規則改變時另開新的 run ID，不能事後為勝者拼湊 manifest。

每筆事件必須恰有共用欄位 `id`、`run_id`、`actor`、`kind`，以及所屬種類的附加欄位：

| kind | 附加欄位 | 發送者與意義 |
|---|---|---|
| `hypothesis` | `text` | 每位探索者恰一次；所有假設先於 offer |
| `offer` | `fact`, `evidence_sha256`, `recipients` | 探索者發出唯一事實 ID，明列非空且有效的其他探索者集合 |
| `receipt` | `offer` | 指定接收方實際收到後發出；每對 offer／接收者恰一次 |
| `disposition` | `receipt`, `artifact_sha256`, `outcome`, `reason` | 接收方記錄 adopted 或 rejected 並綁定成果雜湊及理由 |
| `verdict` | `disposition`, `artifact_sha256`, `passed`, `evidence_sha256` | 登記的獨立驗證者判定處理是否正當 |
| `candidate` | `artifact_sha256` | Manifest 指定探索者，須先完成全部指定義務的獨立驗證，且至少一筆收到的 offer |
| `final_verify` | `candidate`, `artifact_sha256`, `checks`, `evidence_sha256` | 獨立驗證者檢查精確成果及所有宣告條件，均明確通過 |

單純結構通過不等於事件已簽署或憑證有效。完成閘門檢查角色、結構及參照，認證層驗證簽署歷程，憑證轉接器需要實際成果和證據、預期的 run ID。雜湊只證明位元組相同，實質內容必須由驗證者查驗。

完成閘門限制成果 1 MiB、事件 10,000 筆、接收者義務 `10000 // 3` 筆；每位接收者各需 receipt、disposition、verdict。這些是程式上限，不是營運代理容量。合法工作可能因實際事件超限而無法認定；不能刪除義務或偽造接收對象以通過。

**例：** 排程器的 B 路徑發現：在離線比較目標中，較晚到期的警告可以等待即將到期的一般項目。B 提供精確雙資料列反例、目標、觀察差異與 SHA-256，只讓相關且獲准的 A 路徑取得。A 實際讀取後發出回覆、執行測試，並註明是否改變方法。獨立驗證者檢查 A 的實物；若 A 先行獨立發現同一事實，記為重複，不能算作同儕貢獻。此離線結果不改變實際警告政策。

### 4. 認證、持久日誌與本機傳輸

v1 envelope 欄位：`event`、`sequence`、`previous`、`mac`。HMAC-SHA256 輸入為 UTF-8 正規化 JSON，包含固定 domain `swarm-signal/envelope/v1`、manifest SHA-256、事件物件、整數序號及前一 envelope 雜湊。正規化會排序鍵、使用緊湊分隔符號、拒絕非有限數值、限制 JSON 輸入。詳見 [auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py)。

- 每個角色（含驗證者）各用獨立、至少 32 位元組的隨機金鑰。重複或 HMAC 等效的金鑰會被拒絕；持有金鑰不證明真實人員身分。
- 第一序號為 1，前一雜湊為 64 個零，之後連到整個前一正規化 envelope 的 SHA-256。衝突的序號或事件 ID 不是無害重送。
- SQLite Journal 保留簽署事件、角色個別序列、連續提交順序、缺口、manifest 和金鑰綁定中繼資料。日誌整體 commit proof 綁定有序歷史，使用從受信任角色金鑰衍生且 domain-separated 的 HMAC。資料庫不儲存原始金鑰，伺服器／日誌操作者在信任邊界內。
- 缺口必須用原本完全相同的已簽署 envelope 補上；拒絕不是接收，完全相同的重送也不是第二筆事件。
- 無外部檢查點或獨立留存歷史時，末端一段有效歷程遭刪除未必可偵測。具金鑰的特權人員沒有敵對隔離；不是外部錨定的透明日誌服務。

`transport_gate.Server` 使用本機 loopback，`Client` 以不同 domain、challenge 簽署請求及驗證回應，並限制解析大小、操作期限與角色。傳輸層有認證但**未加密**，不可直接對外開放或用未審查的通道引入遠端網路。測試是實際本機 TCP、分離行程及合成資料。

舊 `client.events(cursor, limit)` 完整歷史語意不改。選用的 `client.feed(cursor=None, limit=100)` 僅選入角色自己的紀錄、指定給它的 offer、相關回覆和判定及執行結果；驗證者檢視完整歷史。不透明 cursor 綁定 manifest、角色和排序後前綴。保留並重用回傳的 cursor，拒絕時查因，勿直接跳過。這是相關性流量最佳化，**不是 ACL 改造**；若角色本來有完整讀取權或資料庫權限，仍可能存取其他紀錄。feed page 不能代替收件或完整稽核。

若本機 loopback 不可用，可以透過獲准的共用工作區、單一可信 writer 和實際輪詢操作簽署日誌，不能冒稱遠端傳輸。備份 SQLite 應採一致性備份方式，不能只複製運作中的主檔而省略 WAL。詳見[認證工作流程](../../skills/swarm-signal/references/certified-workflow.md)。

### 5. 證據、權限與批次查詢

分清：①實際觀察什麼，精確方法、條件、版本、SHA-256 及可信度；②誰獲准取得，獨立由主機固定範圍；③誰實際讀取並處理，保留簽署回覆、成果綁定處理紀錄與驗證判定；④證據是否真實有用，以獨立測試重現。

[scope gate](../../skills/swarm-signal/scripts/evidence_scope_gate.py) 支援三種分類：
- `PUBLIC`：只表示此 run 的已登記角色，**不是對網際網路公開**。
- `RECIPIENT_LIMITED`：宣告接收方、擁有者以及驗證者稽核對象。
- `AUDIT_ONLY`：驗證者限定。

主機獨立於請求方驗證身分、事先固定正規化範圍的預期雜湊，提供實際證據位元組，並綁定 manifest、擁有者、證據 digest 及範圍 digest。缺少 pin、證據不一致、未登記請求、範圍衝突不能獲准。必要警告也不擴張權限，衝突轉交有權操作者。

[failure_link_audit.py](../../skills/swarm-signal/scripts/failure_link_audit.py) 把證據與簽署 offer／接收對象義務綁定。`recipient_eligibility.review_recipient(...)` 選出符合的簽署連結後預檢。`recipient_batch.review_batch(data, keys, queries)` 則為可信主機對同一份**不可變的**已簽署稽核快照進行選用的最佳化。

- queries 為最多 1,000 筆的內建 list，每筆五個位置參數的內建 tuple/list：offer ID、獨立認證的 recipient、另行可信的 scope、主機固定 scope SHA-256、十六進位（hex）證據內容。
- 完整快照一次稽核，即使 0 筆也會稽核；索引精確連結，每筆仍檢查 owner、scope、pin 和 payload。順序、重複查詢、單筆判定語意不變，新快照或金鑰需重新稽核；不將過往結果快取成權限。
- 正面結果叫 `READ_PREFLIGHT_PASSED_UNVERIFIED`，否則為 `UNKNOWN`，不證明身分、實際讀取、接收或貢獻，不准自動停止和廣播。只回傳該接收者的個別結果，不提供整批輸入、其他結果、金鑰、歷史。格式錯誤引發 ValueError，不交付部分結果。

參考[批次規格](../../skills/swarm-signal/references/recipient-batch.md)。

選用的 [failure-exchange 原型](../../tools/failure-exchange/README.md) 是可信的記憶體內建議工具，非權威日誌。簽署路由綁定 run、manifest hash、接收者、範圍 digest、已 commit offer ID、payload digest；合成模式明確不同。報告、見證及收訖簽署使用不同 domain 與有效金鑰。修正需經獨立見證、原提供者簽署、版本遞增、參照仍有效的舊證據且範圍一致。原接收方需收到修正；無歷史的新接收方可看到警告，但取得前案證據以前不得提出建議。中央角色不分享完整驗證金鑰。

相同證據去重，衝突事實仍保留。只能避免在匹配方法、條件、版本且經獨立簽署重現的完全相同失敗；不能因單一反例排除整位探索者、不同假設或任務。

### 6. 排程、停止與貢獻衡量

`priority_delivery.plan` 輸入認證路由資料、非負本機 tick 到達與含終點的期限、容量與選用 horizon。最多 10,000 列、路由內容合計 32 MiB；拒絕混合 context 和衝突重複，只去除完全相同項目。回傳計畫排程和明列 pending 中繼資料，接收狀態未知；無 I/O、無實送，不授予停止權。[deadline_plan_guard.py](../../tools/failure-exchange/deadline_plan_guard.py) 獨立檢查時槽約束；實驗排程器只取得中繼資料，不看金鑰或認證路由內容。

- `legacy`（預設）：必要警告優先，再依最早期限、時間、穩定 digest。
- `warning_deadline_fast`（選用）：尚可準時的警告依期限優先，保留逾期警告，所有必要警告仍先於一般項目。
- `deadline_experimental`（選用、**僅離線比較**）：依字典序最大化準時警告數、準時一般項目數、減少警告和一般項目拖延時間。可能把一般項目置於逾期警告前，不是實際警告政策的授權；較大區塊採有限啟發式方法，未證明全域最優。

本機競爭可選一位獨立驗證合格的勝者、阻止新的邏輯工作，但不證明實際模型已停止。主機透過原生取消功能觀察真實回覆、保留延遲結果和實耗資源，狀態不明不可重複執行。`ProcessSupervisor` 僅管理自己明確啟動的本機直接子行程；不是 AI 啟動器、後代行程控制器或沙箱。明確 argv 無 shell 解譯也不保證未知可執行檔安全。

基於證據累加的分數不設任意 100 分上限；必要安全/接受檢查與分數獨立。只有獨立驗證且實際採用的改善才加分，不能加計自評、閒置、重複事實和代理數目。大規模最佳化時將資源投入影響最大的階段，Skill 建議至少 5 次完成的獨立改善迴圈或 1 小時實際工作，仍服從使用者期限、預算、停止條件，不是延長簡單任務的理由。[評估原則](../../skills/swarm-signal/references/evaluation-policy.md)。

### 7. 實測成果、限制和版本完整性

比較強單一 AI、獨立 Best-of-N、同等條件下的選擇性分享，才可能判斷效益。更多探索通常需要更多資源，固定預算下每人的探索深度可能降低，傳輸加速不保證模型品質改善。

| 結果 | 實測的內容 | 尚未證實 |
|---|---|---|
| 1,000 邏輯探索單位 | 單行程合成事件模擬、本機投影與 SQLite 測試 | 1,000 真實 AI 同時運作 |
| 選用 recipient batch | 合成 100 接收者、202 查詢，實際本機 Python 中位數：原單筆完整稽核 5.885225546 秒→0.052289204 秒，輸出完全一致；1,000 查詢壓力：單掃描最佳化約 0.727 秒、採用批次約 0.135 秒 | 推論速度、費用、真實讀取、100 個 AI 或因果貢獻 |
| 警告排程 | 固定 236 合成案例，legacy 準時警告 11,766→15,583（warning-fast），一般項目 8,528 不變 | 通知送達 SLA、全面改善拖延或模型費用 |
| Scoped feed | 合成 20 角色、實際本機 TCP 應用 framing：762,040→107,722 bytes，另一案例809,175→186,968；保有完整 API | WAN 實績、遠端容量、機密性 |
| Pods 觀察分組 | 100 模擬角色，root ingress 380,665→4,377 bytes；整體有效星狀流量 419,157→428,159 bytes 且 wall time 增加 | 整體速度或成本必然改善 |
| 合成難題搜尋 | 固定評估／運算預算，有時提升品質、減少重複，有時飽和或多樣性減少 | 通用 LLM 的成功率或固定倍率 |

實際維護試驗也使用原生獨立 AI 候選方案改善程式：截止期限排程器鎖定 single、independent、sharing 共 13 版，全部通過 236 項硬條件和 172 項微型精確案例。多組達到同一最高固定總品質，選定版在最終重複測速的本機壓力時間約 0.658 秒，一個單體版 3.296 秒、最佳品質的獨立測速對照 1.036 秒。共享的 reservation-slack 新發現改善其中一個獨立啟發式 fixture，但不能確認整體因果，另一架構機制保留品質卻增加時間。應保留這些中性和負面結果。

批次試驗比較四個原生獨立實作及強本機對照，275 項共同檢查全通過且結果一致。本機重複稽核顯著縮短，不證明簡單任務的跨代理交流必有好處。未建立精確供應商模型 revision、token、模型成本、可比較的真實 20/50/100-agent 試驗。請參考[難題比較證據](../hard-problem-scaling-evidence.md)、[release evidence](../RELEASE-EVIDENCE.md)、[變更履歷](../../CHANGELOG.md)、[規模測試](../../tools/scale-bench/README.md)。

- Python 預設只需標準函式庫；歷史測試在 Linux/POSIX Python 3.12，部分型別語法需 3.10+。Rust 路由與 preflight 的已測歷史平台為 Linux x86_64，未普遍驗證 macOS、Windows 或其他主機。
- 這個完整基準的 Rust preflight wrapper 仍固定舊 63 檔 manifest，新批次封裝包含 147 script entries。新 manifest SHA-256 `28cc9d5b7d5c13e01286dfaad774570d200634f2c505a93c47829a0bc7c7b850`，wrapper 內嵌 `e2a5767bf8f714412a0ab57587d69c3d6dae07450f3daf3cc53106d87873619f`，兩者不符必須 fail closed。不能聲稱是完整新版已驗證的 preflight，不可繞過、不只重算一個 hash；另行審查更新 manifest、常數及精確測試。Python 預設仍可用。
- 選用 native projection 遇不支援限制或錯誤時使用正確的 Python fallback。本機完整性比對不等於程式碼簽署。Receipt registry 2–100 workers，另有 auth／certificate manifest 最多 10,000 名稱及有界歷史限制，非雲端建議並行量。
- 舊 events() 及單查詢 API 保留，feed/batch 為新增功能。不能為最佳化變更權限、必要警告、舊路由或 schema；真實遷移先備份並測試資料庫，並非每個歷史原型都相容降版。
- 固定 source-only ZIP SHA-256 `2a7195195781d5d63eda80d56760a4dff36fdc95bd517c7c0c8aa43a5bc5c28c`：557 主要測試、47 解壓縮冒煙測試及 39 failure-exchange 測試通過。不同測試範圍非真實 AI 試驗數；此 SHA 為原固定封裝，不代表後續新增文件的目錄。[release evidence](../RELEASE-EVIDENCE.md) 驗證 allowlist、路徑、長度及雜湊，不授予安裝、發布或授權條款。

未來若導入遠端持久事件 broker、外部 artifact store、backpressure、獨立金鑰保管、跨主機故障和取消驗證、擴大真實模型/時間/成本比較，分別需要工程與授權；現有本機證據不能證明已具備這些生產環境能力。

---

## 第二部：AI 整合實務

### 8. 三十秒開始

先取得擁有者授權的私人儲存庫或確切批准封裝。開啟 [SKILL.md](../../skills/swarm-signal/SKILL.md)，依既有工具的 Skill 登記方法加入，或直接請 AI 讀取檔案。複製以下提示詞，填入難題：

> 閱讀 `skills/swarm-signal/SKILL.md`、`docs/zh-TW/TECHNICAL.md` 和相關文件。請在既有權限、費用與期限內解決 **[我的難題]**。先固定交付物、接受測試及對照基準，確認主機實際支援的獨立探索者及通訊方式。若平行探索有用，請每個路徑先留下不同的獨立假設再交換證據，保持隔離工作區。只對相關獲准接收者提供新的可重現失敗和重要證據、事實 ID、雜湊；紀錄實際收訖、重複、變更、獨立驗證和待確認事項。用固定測試評估實際成果；目標達成型任務選第一個合格成果，最佳化型只在證據及預算支持時繼續。不擅自啟動代理、花費、發布或做無根據的認定。回傳最好可用成果及獨立驗證、實際量測和未知項目；主機無法使用認證日誌/憑證閘門則標示 UNVERIFIED。

| 主機原有能力 | 使用方式 | 可以宣稱什麼 |
|---|---|---|
| 只讀文字或檔案 | Skill 和固定接受條件，實際個人工作或計畫 | UNVERIFIED；不可想像多位 AI 或收訖 |
| 已授權獨立代理工具 | 原生啟動、隔離工作區、定向通訊及獨立驗證 | 有實際觀察才能稱已啟動、已有結果，聊天不等於認定 |
| 本機 Python 及可信共用區 | 簽署事件 append、日誌操作者及實際輪詢 | 本機紀錄、實際讀取/收訖，非遠端網路 |
| 同機 loopback TCP | Server/Client、認證日誌、獨立驗證和 CLI | 完全符合才可對指定 run 認定；實際遠端取消/採用另行判定 |
| 已有可信 Linux x86_64 Rust compiler | 選用 native route，驗證後才啟用 | 實測本機投影效能，不是模型加速 |

Codex 或支援 Skill 的其他助理使用各自既有文件所述的登記方式。Gemini/Antigravity、ChatGPT、Claude 等平台的工具、額度、安全限制和能力各異；不保證全面相容，不提供供應商專用安裝指令、啟動代理 MCP、憑證或安裝 API。不只是同個模型寫出不同角色就算獨立 AI，不為遵循文件擅自安裝工具鏈、啟用常駐服務或連接新帳號。

### 9. Python 本機示範及封裝檢查

以下假設位於已批准原始碼根目錄且有既存 Python 3.10+。基本程式使用標準函式庫。

```sh
python3 --version
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

四個邏輯路徑在同一行程模擬事件與收斂，不呼叫模型。也可執行 1,000 個邏輯路徑：

```sh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 1000
```

在受審查的拋棄式原始碼副本中執行迴歸測試：

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest discover -q
)
```

部分測試會建立暫時 SQLite、子行程、實際 loopback socket。若主機未授權，只執行允許的測試，不關閉其他檢查後聲稱整套通過。示範不使用生產金鑰或私人證據。

若收到 source-only ZIP，先獨立確認擁有者提供的正確 digest 和可信的 `package_builder.py`。上述封裝 SHA 僅對固定版本；其他合法封裝向可信來源取得其 digest，不是公開下載。從包含已審查 builder 與 ZIP 的目錄執行，使用新空目標資料夾：

```sh
python3 -B package_builder.py verify package.zip
python3 -B package_builder.py smoke package.zip
mkdir swarm-signal-fresh
python3 -B package_builder.py extract package.zip swarm-signal-fresh
cd swarm-signal-fresh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

smoke 執行固定本機測試子集，Python audit hooks 阻擋 socket/subprocess 活動，不是作業系統網路 namespace。檢查符合不代表程式碼簽署、部署權限、軟體授權。[release evidence](../RELEASE-EVIDENCE.md)。

### 10. 實際平行探索前固定規格

簡單的工作表如下（供人或 AI 閱讀，**不是 parser JSON schema**）：

```text
目標：降低本機排程器的執行時間，不變更資格判定或輸出。
輸入：授權原始碼 SHA 與固定 fixture。
交付：隔離工作區內經測試的一個修補。
硬條件：輸出完全一致、不變動輸入、保留所有安全檢查。
最佳化：同等品質下實際程式時間減少。
比較：強單體、獨立 Best-of-N、同等預算的分享組。
預算：擁有者批准的並行上限、wall time、模型資源。
人員：不同假設及隔離工作區；獨立評估者。
停止：實際合格、預算/期限、禁止操作或已驗證的重複工作。
證據：來源 SHA、fixture、指令、輸出、量測範圍、收訖 ID。
```

有可信主機按實際格式提供的輸入時，可選用：

```sh
python3 -B skills/swarm-signal/scripts/real_trial_plan.py plan.json --matrix
python3 -B skills/swarm-signal/scripts/evaluation_catalog.py catalog.json
python3 -B skills/swarm-signal/scripts/coverage_audit.py audit-input.json
python3 -B skills/swarm-signal/scripts/usage_receipts.py usage-input.json
```

參考 [plan tests](../../skills/swarm-signal/scripts/test_real_trial_plan.py)、[catalog tests](../../skills/swarm-signal/scripts/test_evaluation_catalog.py)、[coverage tests](../../skills/swarm-signal/scripts/test_coverage_audit.py)、[usage tests](../../skills/swarm-signal/scripts/test_usage_receipts.py)。計畫格式通過不等於授權執行；完整自報不代表獨立實測。

給每位探索者的共同任務須先固定，再要求獨立回答，**先回覆初始假設才轉發同儕事實**：

> 獨立調查指定任務；在讀取其他答案以前，只提出不同的初始假設、選用方法和試圖推翻假設的測試。在指定隔離區工作，不檢視其他路徑或保留測試。新反例請附精確最小輸入、期望/觀察結果、版本/hash、影響範圍、不確定性，勿廣播程式碼或私人資料。收到獲准的同儕證據時，留下實際收訖，測試、判定重複/拒絕/採用，將結果及具名測試綁到最終成果 SHA。保留未測的其他方法，到真正獲准的停止條件才停止並回報證據、限制及資源量測。

使用主機原生工具啟動/通訊，保存真實 job ID 和範圍。lane 標籤不是執行中的 worker。啟動結果不明要先向主機查詢，不反覆點擊或重試未知的請求。

人類可讀的事實轉發格式（非簽署 schema）：

```text
Run：<固定 run ID>
Fact：<唯一穩定事實 ID> | revision: 1
方法／條件／成果版本：<精確範圍>
觀察到的失敗：<預期與實際、最小重現>
證據 SHA-256／核准參照：<實際位元組>
可信度：已觀察或已獨立重現
Recipients：<已授權的精確 lane IDs>
Warning：必要／一般及理由
```

接收者留下真實收訖、測試命令與結果、改變或重複、最終 SHA 及獨立判定。短狀態通知不是收訖。修正保留舊證據並標註被取代的 revision；必要警告若範圍衝突，轉給有權的操作者處理，不能自動廣播。

### 11. 選用的認證本機傳輸

模組可從 `skills/swarm-signal/scripts` 目錄匯入，或對該本機行程設定 `PYTHONPATH`。不必安裝。先讀[認證工作流程](../../skills/swarm-signal/references/certified-workflow.md)。以下暫時性合成測試用一個行程中的兩個 client 身分、隨機一次性金鑰、真正 loopback 及合成檔讀取來示範實際 Python 介面；不啟動模型、不建立獨立金鑰保管、不發 final verdict、不簽發完成憑證。僅在允許本機 socket 和暫時檔案時執行：

```sh
PYTHONPATH="$PWD/skills/swarm-signal/scripts" python3 -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from secrets import token_bytes

from auth_gate import sign_envelope, envelope_digest
from transport_gate import Server, Client

manifest = {
    "run_id": "local-demo-not-an-ai-trial",
    "workers": ["lane-a", "lane-b"],
    "verifiers": ["verifier"],
    "criteria": ["actual-test-required"],
    "candidate_worker": "lane-b",
}
keys = {a: token_bytes(32) for a in
        manifest["workers"] + manifest["verifiers"]}
chains = {a: (0, "0" * 64) for a in manifest["workers"]}

with TemporaryDirectory() as tmp:
    path = Path(tmp)
    evidence = path / "fixture.txt"
    evidence.write_bytes(b"synthetic scheduler counterexample")
    digest = sha256(evidence.read_bytes()).hexdigest()

    server = Server(path / "journal.sqlite", manifest, keys)
    address = server.start()
    try:
        clients = {a: Client(address, manifest, a, keys[a])
                   for a in manifest["workers"]}

        def emit(actor, kind, event_id, **fields):
            seq, previous = chains[actor]
            event = dict(id=event_id, run_id=manifest["run_id"],
                         actor=actor, kind=kind, **fields)
            envelope = sign_envelope(manifest, event, seq + 1,
                                     previous, keys[actor])
            answer = clients[actor].append(envelope)
            assert answer["status"] == "ACCEPTED", answer["status"]
            chains[actor] = (seq + 1, envelope_digest(envelope))

        emit("lane-a", "hypothesis", "ha", text="synthetic method A")
        emit("lane-b", "hypothesis", "hb", text="synthetic method B")
        emit("lane-a", "offer", "offer-1", fact="demo-fact",
             recipients=["lane-b"], evidence_sha256=digest)

        page = clients["lane-b"].feed(cursor=None, limit=100)
        assert page["status"] == "OK"
        offer = next(e["event"] for e in page["events"]
                     if e["event"]["id"] == "offer-1")
        assert "lane-b" in offer["recipients"]
        assert sha256(evidence.read_bytes()).hexdigest() == offer["evidence_sha256"]
        emit("lane-b", "receipt", "receipt-1", offer=offer["id"])

        next_page = clients["lane-b"].feed(cursor=page["cursor"], limit=100)
        assert next_page["status"] == "OK"
        print("Local synthetic offer/receipt round-trip; NOT CERTIFIED.")
    finally:
        server.stop()
PY
```

操作者在範例中故意保管所有假金鑰。真實整合時為每位角色生成不同隨機金鑰，經批准秘密通道只交付指定角色的金鑰。完整驗證材料由可信日誌操作者保管，憑證金鑰另行保管。不得將真實金鑰、完整稽核歷程、私人資料、原始日誌或內部公司資訊放入 prompt、版本庫或一般共用區。

實際傳輸及恢復：
- 正確認證 run、actor、recipient 和證據位元組；角色用自己的序號、前 envelope digest 簽署實際事件，發送前保存原始 envelope 以供重播。
- `ACCEPTED` 表示日誌已接受，不是對方收訖；`DUPLICATE` 是同一事件，不能再計數；`GAP` 是缺少前序，按序重播原已簽署事件；`REJECTED` 表示失敗或無法驗證，停止查因，不改身分或偽造回覆。
- 成功 feed page 是已觀察回應，只有指定接收方可記錄真實收訖。保存並重用不透明 cursor；不符時保留現況，透過授權重播/恢復可信前綴。
- 無 loopback 時可由獲准操作者用 `Journal.append` 及共用區輪詢（直接介面見 `journal_gate.py`），不是實際 TCP 或跨主機認證。
- Scoped feed 是流量選擇，不替換完整 reader 的權限；不要把秘密寫入廣泛可讀的日誌，再以過濾器當保護。

既有傳輸與認證測試：

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_transport_gate test_recipient_feed test_auth_gate test_journal_gate test_certificate_gate
)
```

### 12. 只對真實成果與證據申請認定

準備限制存取的操作者工作區，放入真實資料：
- `manifest.json`：預先固定 run 與角色。
- `journal.sqlite`：真正持久化的已認證日誌。
- `keys.json`：精確登記的角色 ID 至 hex 金鑰對應，僅可信操作者持有。
- `verifier.hex`：獨立憑證 key，至少 32 bytes，與 actor keys 非 HMAC 等效。
- `candidate.bin`：實際成果，非空、最多 1 MiB；雜湊須符合已簽署 candidate 及相關 disposition/verdict。
- `evidence/`：參照的真實證據，檔名只有小寫 SHA-256（無副檔名、符號連結或多餘檔案），單個非空 ≤1 MiB、合計 ≤16 MiB。
- `completion.json`：獨立新輸出路徑，不覆蓋、不與輸入、證據、SQLite sidecar 或既存憑證別名相同。

由獨立驗證者實際查驗內容。從原始碼根目錄執行以下命令，將路徑替換為實際批准工作區和預定 run：

```sh
python3 -B skills/swarm-signal/scripts/certificate_gate.py issue \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json

python3 -B skills/swarm-signal/scripts/certificate_gate.py verify \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json --expected-run YOUR_FIXED_RUN_ID
```

只有驗證者控制的零 exit 和 `{"status":"PASS"}`，且精確 run、實物、雜湊、日誌及條件吻合，才能稱 **CERTIFIED**。結構及認證重播不證明真實獨立推論、理解、帳單、外部權限、部署或實際停止。不得拿過往 run 的憑證替代。

核心閘門針對已記錄 offer，而非所有本應存在卻未記錄的警告。獨立聲明的必要警告對象，可使用 [warning reconciliation](../../skills/swarm-signal/scripts/warning_reconciliation.py) 與 [expected completion guard](../../skills/swarm-signal/scripts/expected_completion_guard.py) 比對主機固定的預期計畫。不能以憑證替代涵蓋性檢查。沒送出、待回覆、未知義務保留，缺少真實認證輸入時仍交付可用成品，標示 **UNVERIFIED**；失敗則報告原因，不改寫歷史、降低接受門檻或刪除檢查。

### 13. 選用工具應各自驗證

**失敗交換及本機排程**。由受審查的臨時原始碼副本執行：

```sh
(
  cd tools/failure-exchange
  export PYTHONPATH="$PWD/../../skills/swarm-signal/scripts"
  python3 -B tests.py
  python3 -B -m unittest -v test_priority_delivery test_deadline_plan_guard test_warning_deadline_strategy test_deadline_experimental
)
```

這裡需要明確的 `PYTHONPATH`。benchmark.py 是合成資料，不代表網路或模型性能。實際預設保持 legacy；warning_deadline_fast 保持所有必要警告優先，deadline_experimental 僅離線比較，可能逾期警告後置。它們不傳送訊息、不改接收者、不讀私人證據、不授予停止權。

**批次資格預檢**。僅在可信主機提供實際認證輸入時使用：

```python
from recipient_batch import review_batch

# data, operator_keys and each query are prepared by an authorized,
# trusted host using actual signed data and independently authenticated inputs.
# Every query is (offer_id, recipient, scope, expected_scope_sha256, payload_hex).
results = review_batch(data, operator_keys, queries)
```

不填入猜測身分或其他人的金鑰。完整快照一次稽核，各筆仍單獨檢查；回傳對應接收者結果，不證明實際存取。舊單筆 API 不變。

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_recipient_eligibility test_recipient_batch
)
```

**Rust native route projection**。Python 預設不需要 Rust。若已有受信任 Linux x86_64 Rust 工具鏈、可拋棄且受審查的原始碼副本，以及編譯權限：

```sh
sh tools/native-route/build.sh
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/opt_in_test.py
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/cap100_contract.py
```

SWARM_NATIVE_ROUTE=1 只對該次執行選用 native，未設定回 Python；超限或錯誤回到正確 Python projection。雜湊不是程式碼簽署。[native route 規格](../../tools/native-route/README.md)。本版本 **Rust preflight wrapper 已知 pin 不符**：63 檔舊 pin 與 147 script entries 新 manifest 不同，不能用歷史 [preflight 操作](../../tools/swarm-preflight/README.md) 證明新版完整性；另行授權審查與更新後須重新獨立驗證，勿繞過。

**Pods 觀察分組**。合法接收者的分組可減少 root-observer 負載，但合成測試的總序列化流量增加。不是 router ACL 或送達證明；只有實際 root 瓶頸明確且完整證據仍可取回時才使用：

```sh
(
  cd tools/pod-coordinator
  python3 -B -m unittest -v
  python3 -B benchmark_pods.py
)
```

### 14. 實測效益，而不是想像效益

固定同樣來源/成果與任務難度、接受測試及另外的保留案例、評估者和評估預算、可行時模型/版本、時間和資源預算、工具權限、獨立排序或成對試驗；分母涵蓋所有原計畫試驗，包含失敗、取消和逾時。Single、Best-of-N、sharing 三組皆先鎖定獨立假設，記錄真實共享的 payload、收訖、採用、拒絕、重複、未知。

品質、合格率、wall time、獨立通過時間、模型/驗證/協調總資源、估計與實際金額、人工介入分開報告。本機 benchmark 加上 CPU、記憶體、工作量、硬體、重複次數、比較對照及範圍。不得把程式秒數換算成 LLM 推論成本。非勝者可能提供重要證據，不要一律當浪費。

本機合成測試可重現指令（原始碼根目錄，在授權 scratch 區一次執行一項）：

```sh
python3 -B tools/scale-bench/transport/bench_transport.py --source-dir skills/swarm-signal/scripts --repeats 3 > transport.json
python3 -B tools/scale-bench/supervisor/bench_supervisor.py --source-dir skills/swarm-signal/scripts --repeats 3 > supervisor.json
python3 -B tools/scale-bench/evidence/benchmark.py --base skills/swarm-signal/scripts > evidence.json
```

結果檔含量測資料，檢查所有失敗和缺值，不直接比較不同分母。[scale bench](../../tools/scale-bench/README.md)。

### 15. 排除問題與誠實的替代方案

| 症狀 | 檢查與對策 |
|---|---|
| 無 worker 工具/可用名額 | 用單一 AI 完成有用工作或提供計畫，不假裝多代理、開新帳號或超限 |
| failure-exchange import 失敗 | 使用上述原始碼相對 PYTHONPATH，無需安裝 |
| 本機 socket/子行程被拒 | 使用批准的 prompt、共用工作區或測試子集；報告傳輸不可用，不繞過沙箱 |
| actor/manifest/金鑰/schema 不符 | 核對 run、固定 manifest、actor key 保管、canonical digest；保存原事件，不製造衝突身分 |
| 日誌有缺口/損毀 | 由可信操作者恢復精確簽署前綴，查儲存一致性和來源；不刪重建現役日誌求通過 |
| Cursor 拒絕 | 查 actor/run、原不透明 cursor 與歷史，恢復已驗證前綴，不跳過未知頁 |
| Offer 已規劃或發送、無回覆 | 狀態 pending/unknown，僅依主機冪等重試方式等真實回覆 |
| Scope/payload 不足 | UNKNOWN，取得可信固定範圍與實際證據；警告不越權 |
| Certificate BLOCKED | 查缺口、實物雜湊、全部條件、各 recipient 的 receipt/disposition/verdict、證據集、金鑰、獨立憑證 key 及 run ID；真實認定前維持 UNVERIFIED |
| Native/preflight pin 不符 | Python 預設，不執行未驗證 binary 或繞過 pin；preflight 另行審查更新 |
| 已選勝者但主機停止未知 | 記錄真實 job ID，查實況，透過授權原生功能停止；不宣稱部署或停止，不重複啟動 |
| Token、成本、模型 revision 缺值 | UNKNOWN 並記原因，已實測小計另報，不能當 0 |
| 加人未改善 | 重新評估獨立性、難度、固定預算深度、通訊成本和下一個高價值假設，選實測最適方案 |

有相容既存的本機 **competition database**（非任意 Journal）時可以使用唯讀 CLI 觀察投影：

```sh
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact report
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact pending
```

替換真實路徑；不存在不會建立資料庫。有限的 redact 隱藏 goal/evidence/summary 字串而非全面匿名化，分享前須檢查敏感資訊。這是本機觀察，不是全域稽核或遠端主機實況。

### 16. 以可用成果結束

```text
成果：實際交付物與精確 SHA-256。
狀態：可用／受阻／待確認；CERTIFIED 或 UNVERIFIED 另列。
接受條件：實際驗證人、固定測試、通過與失敗證據。
貢獻：獨立新發現、採用的同儕事實、重複、拒絕與未知。
量測：具名對照、品質、實際時間／資源、缺失值。
主機實況：worker IDs、實際停止或剩餘工作。
下一步：授權整合或明確剩餘阻礙。
```

發布、外部聯絡、生產變更、授權條款、支出與技術成功分開，由擁有者批准。原始碼內工具不自動授予權限。交付符合目的且適當驗證的可用成果後就應結束，不為了加分或證明代理數量而續跑。

[回到繁體中文 README](README.md) · [English 技術架構](../technical/architecture.md) · [English AI 整合](../technical/AI-INTEGRATION.md)
