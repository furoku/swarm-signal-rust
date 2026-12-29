# Swarm Signal — Rust-first v1.1.1（繁體中文・台灣）

**讓 AI 探索不同路徑，讓有價值的失敗幫助成功。**

[English](../../README.md) · [日本語](../ja/README.md) · [한국어](../ko/README.md) · [简体中文](../zh-CN/README.md) · [繁體中文（台灣）](README.md)

![獨立探索、選擇性證據分享與獨立驗證](../../assets/swarm-overview-zh-TW.svg)

[詳細流程圖](../../assets/runtime-flow-zh-TW.svg) · [繁體中文技術文件](TECHNICAL.md)

**v1.1.1**　AGY 新增唯讀工具，檢查接續執行的歷程與申報預算。Gemini Web 新增交接檢查工具，拒絕有歧義的輸入。Youray 負責整合與驗證。 Linux x86_64 上的 571 項 Python 測試全數通過。Apple Silicon 僅進行跨目標檢查。下文的 Mac 實機結果來自 v1.1.0。 `LOCAL_DIAGNOSIS_ONLY`

## 立即試用

四個 AI 各走不同的探索路徑，就算三個失敗，只要可重現的失敗證據能協助第四個成功，探索就沒有浪費。Swarm Signal 是本機協作工具與 AI 技能：先建立獨立假設，只分享與接收者有關的新證據，記錄實際收件、採用與獨立驗證。

解壓縮 Linux x86_64 原生執行檔套件後，在根目錄執行：

```sh
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

確認畫面出現 `backend=rust`。示範是四條邏輯探索路徑的離線模擬，沒有啟動四個真實 AI，也不需要模型 API 金鑰。

從原始碼建置（Linux x86_64、Apple Silicon macOS）：

```sh
git clone https://github.com/furoku/swarm-signal-rust.git
cd swarm-signal-rust
./swarm-signal build
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

需事先具備 Rust 編譯器與系統程式庫。Linux 使用 SQLite 和 OpenSSL libcrypto；macOS 使用系統加密程式庫和 SQLite。Windows、Intel Mac 尚未驗證。原生執行檔不存在或完整性檢查失敗時，程式會停止，不會悄悄切換到 Python。若要比較舊示範，請明確執行 `./swarm-signal legacy demo --lanes 4`。

## 請 AI 使用這個技能

讓現有的授權 AI 主機讀取 [SKILL.md](../../skills/swarm-signal/SKILL.md)，若主機支援技能機制，就將它註冊為技能。

```text
使用 Swarm Signal，讀取 skills/swarm-signal/SKILL.md。
任務：[困難問題及能實際使用的成果]

先訂定獨立驗收條件、預算、期限。可行時，以同樣條件比較
單一強 AI、獨立 Best-of-N 和 Swarm。主機允許時從最多四條
獨立路徑開始，分享前保留不同假設。只向相關路徑分享
新的、可重現的證據，記錄實際收件、採用與驗證的改善。
不要過早淘汰少數假設，由獨立驗證者測試真正的成果物。
達成型工作選第一個獨立通過的方案；最佳化工作將至少五次
不同且完整的改進循環或一小時實作集中在最有效的階段。
核准的預算與停止條件優先；只累加已採用、獨立驗證的改善，
不設任意分數上限。使用 Rust CLI 進行本機認證日誌與完工驗證。
回報可用成果、證據、實測時間／費用／品質和未確認項目。
不可假裝實際啟動 AI、取得認定或完成部署。
```

這項技能不會增加帳號、外部連線、付費或啟動其他 AI 的權限。實際執行必須由既有的授權主機提供。

## Rust-first 有什麼不同？

- 原生 Rust：示範、收件／路由帳本、HMAC、認證持久日誌、限定收件者的 page/feed。
- 原生 Rust：本機通訊用戶端／伺服器、檔案認定書的發行與驗證；同時接納上限8個工作執行緒。
- 保留既有 AI 主機工作流程和規劃、評估等明確的 Python 相容工具，並非所有 Python 輔助工具都已遷移。
- `./swarm-signal ledger DB`、`serve`、`client`、`issue`、`verify` 都會執行真正的 Rust。

例如改善速度慢的瀏覽器擴充功能，讓不同路徑各自調查畫面繪製、記憶體、資料請求與其他實作方式。把可重現的瓶頸證據提供給受影響的人。傳送不等於收件，收件不等於採用，採用不等於獨立驗證。安全與回歸失敗不能用分數抵銷。

## 實測結果與限制

**真實 AI 代理的驗證範圍**　我們僅在自己的 Codex 環境中使用獨立的非公開開發版本，執行了 4 個真實 AI 代理。我們尚未在其他代理執行環境中驗證，也未驗證更多真實 AI 代理共同運作的情況。以下是公開版 v1.1.0 的 Rust 引擎運作測試及模擬 100 個參與者的合成負載測試結果。

Linux x86_64 的新入口真的執行過簽章通訊、收件者限定 feed、儲存後重新開啟、稽核、認定書發行驗證及證據竄改拒絕；既有 Python 557 項測試與獨立 Rust 對照測試通過。Apple Silicon macOS 的原生建置、公開 CLI 的8組整合檢查及可攜式中繼資料測試8/8均另外通過。

在100個合成行為者的**本機循序負載**下，可選的 recent-idle 研究模式將認證快照重建的中位數從8降至1，配對讀取速度中位數1.89倍、整體1.55倍。主機負載會影響時間。混合並行吞吐量、100／1000個真實 AI 未經驗證；預設仍是 FIFO。合成結果並非模型推論加速、費用或生產環境的保證。

[技術文件](TECHNICAL.md) · [AI 整合](../technical/AI-INTEGRATION.md) · [測試證據](../RELEASE-EVIDENCE.md) · [MIT 授權](../../LICENSE) · [第三方授權](../../THIRD-PARTY-NOTICES.md)
