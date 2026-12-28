# 分散Swarmの共有通信層

## アーキテクチャ

目標・評価仕様・予算 → 札（run_id、task_id、仮説、権限） → 独立Swarm/レーン。
各レーンはイベント収集基盤へ状態だけをpublishし、関連トピックをsubscribeする。共有層は耐久イベントログ＋成果物参照＋検索インデックス。観測者が全体の時系列、依存関係、候補比較、稼働状況を表示する。評価器は候補を検証し、勝者レジストリが独立合格を確定する。観測者は指揮官ではない。

- 観測と制御を分ける：全員の発言を読む一つのLLMを中心に置かない。機械可読イベントで全体状態を集約する。運用者は絞り込み、依存グラフと候補ベンチマークで詳細を読む。
- 低遅延通信はtopic別pub/sub、重要イベントは耐久ログ（再生可）。全員が同じログの全文を読む設計は避ける。1件あたり最大K件の関連証拠検索、アクセス制御、要約の更新条件、backpressure。
- ハートビートにはTTL、イベントには発生時刻と受信時刻。時計ずれ、取得遅延、欠落があれば不明と表示。リアルタイムとは更新遅延のSLOを定めることであって瞬時の全知ではない。
- 各Swarmのローカル作業領域を分離。候補のコード/ファイルは保存・SHA等で同一性を確認し、参照を共有する。共有コードを同時に本番へ書かない。

## イベント契約（例）

```json
{"schema_version":1,"event_id":"run-1:lane-7:42","run_id":"run-1","swarm_id":"branch-b","agent_id":"lane-7","task_id":"goal-1","type":"candidate","sequence":42,"occurred_at":"2027-01-04T01:00:00Z","actor_role":"explorer","hypothesis":"cache-only","parents":["run-1:lane-2:18"],"visibility":"private_project","candidate_id":"sha256:...","evidence_refs":["artifact:..."],"summary":"候補を隔離環境で作成","usage":{"tokens":1200,"cost_estimate":0.02},"status":"pending_verification"}
```

型: run.started, agent.started, heartbeat, message.sent, message.received, progress, dependency.added, candidate, validation.requested, validation.passed, validation.failed, failure, winner.selected, stop.requested, stop.acknowledged, run.finished, budget.exceeded。通信イベントはfrom/to/topic/correlation_idを持たせる。秘密や個人情報を本文・エラー・計測属性に書かない。権限の異なるプロジェクトのイベントを混ぜない。リアルタイム観測は公開された操作・状態・成果のみ、内部思考を取得する必要はない。

イベントIDは再試行で変えない。重複は同一内容を一度だけ投影、同ID異内容はエラー。永続化確認と購読者処理確認は別。順序は送信元sequenceと依存参照で補い、受信順だけで因果関係を決めない。ログから投影を再構築できるようにする。通信断時は状態unknown、期限後にlease失効。権限失効と勝者確定はCAS/トランザクションで直列化。取消処理にidempotency keyを付ける。実行中ツールを止められない場合、結果が出るまで再送せず失敗・成功を区別。新規実行を抑止し残り停止ACKを追跡する。

## 収束方式

候補の採点は固定の外部評価器、合格は達成条件の証明、self-reportでは不十分。独立検証役が同一候補ハッシュ、ベースライン、結果根拠を記録する。複数が同時合格なら受理トランザクション順または事前に決めた同点ルール。勝者変更は別run。途中の点が低いだけのレーンは即淘汰しない。最低限の探索資源を配ること、多様な仮説を保持することも成功確率に影響する。定期的な候補交換は評価結果や差分だけに絞り、独立性を壊さない。

## 実行基盤の候補

- 単一環境の初回：SQLite（WALのあるデータベース）、append-only JSONL、成果物ディレクトリ、時系列投影。プロセスが異なる場合の排他と復旧のテストが必要。
- 複数実行環境：NATS JetStream等の耐久pub/sub + 成果物ストア + 状態DBの候補を比較。JetStreamはat-least-onceであるためアプリ側の重複排除必須。公開されていない/使用できない実行環境を接続したとみなさない。
- OpenTelemetry/各SDKトレースは観測アダプター候補。トレースだけで配信・永続・停止は実現しない。はじめは秘密を含まないメタ情報のみ収集。
- 既存のCodex/AGY/Gemini Webは利用できる実際の送信・状態APIだけ接続可能。繰り返し手動ポーリングはリアルタイム通知ではない。権限やコストやプラットフォームの同時実行数を必ず尊重。ライブ環境の利用は別途明示的に承認された範囲内。

## 最初の実験と合否

ユーザーの既存サービスの変更を伴わない、既存テストのある予測モデル競争や低コストコード最適化を選ぶ。固定テスト・SHA、ベースライン、成功基準と最大計算予算を開始前に確定。単体、独立4〜8、イベント共有4〜8を比較。失敗の再利用率、成功までの暦時間、費用、失敗率、通信負担、停止率を評価。実際に改善したときだけ規模を増やす。1000仮想レーンの模擬イベント成功は1000LLMの実行可否を保証しない。

## v0.2 ローカル実装の観測・停止
`scripts/signal_demo.py` は単一プロセスの厳格なローカルイベント台帳。分散サーバーではない。イベントはJSON値のみ、worker:sequenceと正整数sequence、非負整数units、候補・検証の証拠を検証し、拒否したイベントで状態を部分変更しない。正規化JSONで同一イベントを識別し、同IDの異なる内容は拒否する。到着順で採用・停止を確定し、送信元sequenceの欠番は別に観測する。

- `ledger.status()`: highest_sequence、gaps、gap_counts、gaps_truncated、workers、pending_stop、stop_reason、units。欠番表示は各worker最大1024件、全体4096件、実数はgap_counts。切り詰めを「欠番なし」と誤解しない。
- `stop_requested` は停止要求、`pending_stop` は既知の稼働中レーン。停止済みと記録できるのは停止要求後の既知レーンからのACKや終端イベントを受けたときだけ。停止後の新規開始は実行レーンに追加されず監査に残る。遅着通信は費用に反映する。
- `ledger.snapshot()` と `Ledger.replay(snapshot)` で到着順・元予算を保存・再現。保存チェックポイントは信用せず、イベントから投影を再構築する。
- 検証: `cd scripts && python -m unittest -v`。合成デモは `python scripts/signal_demo.py --lanes 1000`。実AI通信・実キャンセルや分散耐久性の保証ではない。

## v0.3 ローカル複数プロセスの耐久台帳（SQLite案）
同じローカルSQLiteファイルを、各プロセスが独自に接続して操作します。WAL + FULL同期で、イベントの受理・重複/衝突検出・勝者の確定を、書き込みロック内で直列化します。読み出しは一貫したDBトランザクションで行います。内部に別の正本は作らず、v0.2のイベントログを増分再生します。

```python
from durable_signal import DurableLedger
from signal_demo import event
with DurableLedger("local-events.sqlite", budget=100) as ledger:
    ledger.append(event("lane-a", "started", 1))
    page = ledger.events_after(cursor=0, limit=100)
    committed_events = page["events"]
    next_cursor = page["next_cursor"]
    view = ledger.status()
```

- 再起動後に budget を省略した接続は既存値を継承。明示された異なる予算（Noneを含む）は拒否。cursor は永続のコミット順の排他的ページ位置、空ページでは元cursorを返す。limitは1〜10,000件。重複・拒否されたイベントにはcursorを割り当てません。
- 同じファイルへの並行書き込みで、先に確定した勝者を後着の検証が書き換えません。停止要求、未停止レーン、遅延した利用量は既存の定義を維持。実際の停止確認や外部実行の停止は別の問題です。
- WALが利用可能なローカルディスクを使用し、プロセスごとに接続を開閉。ネットワークファイルシステム、多ホスト分散、外部broker、秘密データへのアクセス制御を実証したものではありません。DBファイルを運用中に独立コピーせず、バックアップにはSQLiteの整合したバックアップ手段を使用してください。
- 通常のローカル検証: `cd scripts && python -B -m unittest -v`。

### v0.4: indexed local evidence bus
`scripts/evidence_bus.py` provides `EvidenceBus(path, budget=...)` on the same WAL
file; omitted budget inherits the stored value. `publish(worker,sequence,topic,summary,evidence,units=0,parents=())`
appends a canonical message to the durable ledger. Topic is exact, summary/evidence
are bounded strings, and parent IDs are bounded metadata, not an assertion that
the parent exists. `hypothesis(worker,sequence,text)` commits the worker's first
hypothesis; exact replay is a no-op, any distinct replacement is rejected.
`search(worker,topic,query='',limit=10)` requires that committed hypothesis, excludes
the caller's own evidence, and considers only the specified topic. For nonempty
queries rank is the number of distinct Unicode case-folded word tokens found in
summary or evidence; zero matches are omitted; ties (and empty query) use newest
cursor first. Query/hypothesis text is limited to 2,000 characters. Search limits
are 1–50; poll and observe limits are 1–10,000, default 100.
`poll(topic,cursor=0,limit=100)` returns an exclusive chronological page of
topic evidence; an empty page can advance across unrelated committed events.
`observe(cursor=0,limit=100)` returns all events in original cursor order,
including non-evidence lifecycle messages, without a hypothesis. Both return
`{"events":[{"cursor":int,"event":dict}], "next_cursor":int}`.
Use independent connections per process, and close or use a context manager.
SQLite expression indexes cover exact topic/cursor and unique hypothesis worker;
search ranks only matching topic rows, not the global event stream. No new
dependencies beyond Python and SQLite JSON functions. This is cooperative
local exchange, not an identity/security boundary; callers with direct database
or inherited ledger access can inspect raw records. It does not dispatch real
agents, provide a remote broker, or enforce genuine independent thought.

## v0.5 固定ルーブリックで成果物を競争
`scripts/competition_run.py` の CompetitionRun は、固定された目標、lane、独立verifier、合格criteria、予算をローカル1 DBに保存する。候補をbytes（最大1MiB）で登録しSHA-256を計算。登録済みの独立評価者が同一候補SHA・全criteriaのbool結果と証拠を提示した場合のみに勝者を確定し、再検証で勝者を上書きしない。保存済み成果物を検証トランザクション内でも再ハッシュし、改変・不正な結果を状態変更なしに拒否。予算到達は新規作業停止のしきい値であって、有料APIの実請求の上限を保証しない。停止後も遅着した実費・本当の停止ACKは記録する。信頼済みローカルライターを前提とする。独立評価者の提出が真実かを自動保証せず、外部アプリへの公開・実行を自動承認しない。

### v0.6: local process supervisor
`ProcessSupervisor(run, max_parallel=4, max_output_bytes=65536,
stop_grace_seconds=.2)` accepts an open `CompetitionRun` owned by its caller.
`spawn(lane, argv, sequence=1, cwd=None, timeout=None)` records dispatch then
starts an explicit argv list without shell interpretation and returns the PID.
Do not supply untrusted commands or execute candidate artifacts. Failure to
start raises the original error and records a failed dispatch (snapshot PID 0
means no child was created). Duplicate/capacity or stopped-run dispatches reject.
`poll()` reconciles observed exits, deadlines, and a competition stop;
`snapshot()` is a detached view without reconciliation. Each stream is drained
concurrently and captures at most the configured byte prefix; truncation flags
identify incomplete output. `stop(lane)` requests termination (not an
acknowledgment); `stop_all()` requests only this supervisor's active children.
After the configured grace interval, a still-running requested child is killed.
`run_until_idle(timeout=5)` returns false on timeout, not a fabricated stop
receipt; terminal ledger events follow observed direct-child exit/reap, and
stop_ack is only recorded if the competition has actually requested stop.
`close()` and context exit reap owned direct children and leave the caller's
ledger open. A failed/timeout/manual-stopped child otherwise records failure.
POSIX pipes and process handles are used; no shell, sandbox, network policy,
remote process control, descendant termination, or protection against malicious
commands is provided. If descendants hold inherited pipes open after direct
child exit, the drain is cut off rather than waiting indefinitely.

### v0.8: read-only operator CLI
Run `python swarm_cli.py --db PATH status` using an existing competition
database, or `sources --now 120.0` for a replica. Competition commands:
`status`, `lanes`, `budget`, `pending`, `candidates`, `winner`,
`timeline`, `failures`, `proof --candidate ID`, `audit`, `report`.
`timeline` accepts `--lane`, `--kind`, `--candidate`; timeline/failures
and `replica-timeline [--source ID]` accept `--cursor` and `--limit`
(1–1000, default 100). Competition timeline cursor advances over examined
rows even if no filter matches. Replica source-filter cursor is source-local.
Output is deterministic JSON; exit 2 means invalid arguments, exit 1 means
unavailable or invalid database. Each command uses SQLite mode=ro,
query_only and a single transaction, never the writing constructors. The
projection checks canonical metadata, typed identity, cursor continuity,
registered roles and exact criteria; artifacts use bounded strict base64,
size and SHA-256 checks and are never returned as raw bytes.
`--redact` hides goal, evidence and summary strings only, not general PII.
This is local read-only integrity checking, not cryptographic authentication
of all metadata, external authorization or proof of real agent execution.

Read-only observation copies a stable byte extent of both the selected DB and
its WAL to a private temporary directory before SQLite opens it. It does not
open SQLite against source files, avoiding creation or mutation of source WAL
and SHM sidecars. Identity, size, modification/change timestamps are compared
before, during and after copying; concurrent mutation triggers a bounded
retry or an unavailable-database error. The snapshot relies on ordinary local
filesystem metadata and SQLite's own WAL recovery, not immutable mode on a
live file, cryptographic filesystem authenticity or indefinite retry.
