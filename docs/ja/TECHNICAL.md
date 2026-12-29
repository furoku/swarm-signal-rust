# Rust-first 技術ガイド（日本語） · v1.1.1

Linux x86_64でPython試験571件に合格しました。Apple Silicon向けはクロスチェックのみです。以下のMac実機の結果はv1.1.0の記録です。 `LOCAL_DIAGNOSIS_ONLY`

[README](README.md) · [原生CLI全仕様（英語）](../technical/RUST-FIRST.md) · [開発・検証根拠](../RELEASE-EVIDENCE.md)

![詳細図解](../../assets/runtime-flow-ja.svg)

## 現行のRust入口

ローカルのデモ、受領・ルーティング台帳、正規化JSON／HMAC、認証付きSQLite WAL永続ログ、対象別page/feed、完了監査、ローカル通信のサーバー／クライアント、認定ファイル発行・検証はRustネイティブです。計画・評価・実行ホスト連携などのPython補助ツールは明示的な互換機能です。実行ファイルがない場合は止まり、自動でPythonに切り替えません。

```sh
./swarm-signal doctor
./swarm-signal demo --lanes 4
./swarm-signal build  # source-only checkout, existing Rust required
python3 -B tools/native-ledger-rust/tests/public_cli_smoke.py
```

- `ledger DB_PATH` はJSON-linesの入出力。通常台帳と認証付きジャーナルは別DBにする。
- `serve DB MANIFEST_JSON BASE64_KEYS_JSON` はローカル限定。READYに実ポートを返す。受入上限8、絶対期限あり。各アクターには個別の鍵のみを渡す。
- `client MANIFEST_JSON ACTOR_KEY_JSON ACTOR PORT` にappend/events/feedのJSONを渡す。署名済み要求・応答はmanifest、actor、接続ごとのchallengeに結びつく。
- `issue` / `verify` は実際の成果物、SHA-256名で保管した証拠ファイル、独立した検証鍵、実行IDを照合。既存出力を上書きせず、実行IDと証拠の一致時だけ認定。詳細引数は[CLI仕様](../technical/RUST-FIRST.md)を参照。
- 応答が確認できない場合はUNKNOWN。書込みがないと断定せず、状態を照合し同一署名封筒だけを冪等に再試行する。
- キャッシュはパス・スキーマ・データ版を確認して無効化する。recent-idleは任意の研究モード、既定FIFOのまま。100合成アクター逐次比較1.89倍read、1.55倍全体、混合並列負荷未測定。

Linux x86_64およびApple Silicon macOSのネイティブ実動を確認。Intel Mac／Windowsは未検証。実AIの起動、ネットワーク越しの身元確認、TLSや実運用の保証は提供しない。鍵や私的証拠を共有・公開しない。

---

## 以下は旧Python製品の詳細な設計・互換資料（歴史的）

旧仕様・旧実行例を参照できますが、現行の既定導入と完了認定は上のRust入口を使ってください。過去のパッケージ生成手順、版・検証証拠は当時の範囲に限られ、現行リリースの根拠ではありません。

# Swarm Signal 技術資料・AI導入ガイド

本文の245項目ZIPのhashは過去の検証用コード版です。現行5言語の製品アーカイブは独自のSOURCE-MANIFEST.jsonを使用します（[製品基準](../RELEASE-EVIDENCE.md)）。

**製品 v1.0.0｜非公開のソースベースライン**

[日本語 README](README.md) · [英語版アーキテクチャ](../technical/architecture.md) · [英語版AI導入ガイド](../technical/AI-INTEGRATION.md) · [スキル本体](../../skills/swarm-signal/SKILL.md)

本資料は、Swarm Signal の仕組みを正確に理解したい開発者、AIアシスタント、実行ホストの運用担当向けです。使い方だけでなく、認証、証拠、停止、計測、任意の高速化機能が、何を保証し何を保証しないかを説明します。

Swarm Signal は、独立したAI探索を組織し、探索者間で証拠を維持する方法です。移植可能な指示スキル、ローカルPythonツール、任意の診断・高速化ツールからなります。**AIモデル、エージェント起動装置、クラウドサービス、ホスティング基盤、エージェントを作るMCPサーバーではありません。** 実装済みインターフェース、試作、合成実験の実測、将来の構想を区別します。製品版1.0.0と、既存プラグインマニフェスト10.0.0は別のバージョン軸です。

## 第1部　アーキテクチャ

### 1. 設計の目的

難問を複数の方法で探索すると、先に失敗した方法の情報も、その失敗を繰り返すはずだった仲間の役に立ちます。しかし、入力、条件、版、証拠が曖昧な失敗情報は、有効な反証とはいえません。すべての情報を全員に配信すると、独立した探索が早く同じ方向に収束してしまい、読む時間やトークンが増えます。あらゆる小さな判断を上下関係で承認する手順も、作業を遅くします。

この設計では次を重視します。

- 探索の幅を保つ：他レーンの情報に触れる前に、各探索者が独立した初期仮説を記録する。
- 短く再現可能な証拠を選択的に共有する。少数意見や重大な警告は速やかに伝え、許可された受領者の範囲を越えない。
- 同一条件下で確認済みの失敗と、まだ試していない新しい仮説を区別する。多数決は証明ではない。
- 候補成果物と、受け取った証拠が実際に及ぼした影響を別の検証者が評価する。根拠ある不採用も正当な結果である。
- 目標達成型では受入条件を固定し、最初の合格候補を選ぶ。最適化型では、依頼者の資源制約内で改善の継続を判断する。
- 収束後も証拠を保持し、実際に安全で権限のある範囲で、重複するホスト実行を止める。

目的は**使える成果物を得ること**です。イベントを増やすこと、テストを無目的に増やすこと、探索者自身の採点を上げることが目的ではありません。

### 2. 構成と実装の境界

![独立探索、証拠の選択的共有、独立検証](../../assets/swarm-overview-ja.svg)

```text
                      実行権限のあるホスト／運営者
                  目標、入力、評価、時間、費用、権限
                                  |
                 ホスト自身の機能で探索者を起動
                                  |
         +------------------------+------------------------+
         |                        |                        |
        探索A                    探索B                    探索C …
      独立作業領域              独立作業領域             独立作業領域
      自分の仮説                自分の仮説               自分の仮説
         +----------------- 関連する証拠のみ ----------------+
                                  |
                ローカル認証通信／信頼された台帳運営者
                    署名イベント、宛先、実際の受領
                                  |
                   証拠保管               独立検証者
                 正確なSHA-256          実際の試験・判定
                           \               /
                         完了ゲート／認定アダプタ
                                  |
                  ホスト固有の停止／承認済み統合・公開
```

図は構成要素間の関係であり、配備済みネットワークの図ではありません。同梱の認証通信はローカルループバックTCPです。複数ホストにまたがるAIの起動、遠隔通信、外部成果物保管、キャンセルはホストが別途提供します。経路を計画したことや概要を計算したことは、外部メッセージを届けた事実ではありません。

| 層 | 実装済みの入口 | 保証の境界 |
|---|---|---|
| 方法・ワークフロー | [SKILL.md](../../skills/swarm-signal/SKILL.md)、[ホスト運営](../../skills/swarm-signal/references/host-operator.md)、[選択的共有](../../skills/swarm-signal/references/selective-sharing.md) | 移植可能な指示。AIの推論やツール権限を強制する機能ではない。 |
| ライフサイクル・証拠・競争 | [signal_demo.py](../../skills/swarm-signal/scripts/signal_demo.py)、[durable_signal.py](../../skills/swarm-signal/scripts/durable_signal.py)、[evidence_bus.py](../../skills/swarm-signal/scripts/evidence_bus.py)、[competition_run.py](../../skills/swarm-signal/scripts/competition_run.py) | ローカルの基本機能。自己報告だけで暗号学的認定はできない。 |
| 認証付き完了 | [auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py)、[journal_gate.py](../../skills/swarm-signal/scripts/journal_gate.py)、[completion_gate.py](../../skills/swarm-signal/scripts/completion_gate.py)、[certificate_gate.py](../../skills/swarm-signal/scripts/certificate_gate.py) | 指定された認証付き完了プロトコルの判定。 |
| 通信と表示・取得 | [transport_gate.py](../../skills/swarm-signal/scripts/transport_gate.py)、[receipt_ledger.py](../../skills/swarm-signal/scripts/receipt_ledger.py)、[route_ledger.py](../../skills/swarm-signal/scripts/route_ledger.py)、[ready_probe.py](../../skills/swarm-signal/scripts/ready_probe.py) | ローカル通信・受領台帳・経路情報の投影。遠隔サービスやホスト全体のACLではない。 |
| 証拠の来歴・閲覧範囲 | [failure_card_v2.py](../../skills/swarm-signal/scripts/failure_card_v2.py)、[failure_link_audit.py](../../skills/swarm-signal/scripts/failure_link_audit.py)、[evidence_scope_gate.py](../../skills/swarm-signal/scripts/evidence_scope_gate.py)、[recipient_eligibility.py](../../skills/swarm-signal/scripts/recipient_eligibility.py)、[recipient_batch.py](../../skills/swarm-signal/scripts/recipient_batch.py) | 信頼されたホストの助言的事前確認と監査の組合せ。実際の閲覧・身元の証明ではない。 |
| 失敗情報共有の補助 | [failure-exchange](../../tools/failure-exchange/README.md)、[priority_delivery.py](../../tools/failure-exchange/priority_delivery.py) | 任意の運営支援・計画。配送、受領、停止を推定しない。 |
| 観測・実行支援 | [swarm_cli.py](../../skills/swarm-signal/scripts/swarm_cli.py)、[multiswarm_observe.py](../../skills/swarm-signal/scripts/multiswarm_observe.py)、[process_supervisor.py](../../skills/swarm-signal/scripts/process_supervisor.py) | ローカル観測と、所有する直接子プロセスの操作。AIホスティングではない。 |
| 任意の高速化・診断 | [native route](../../tools/native-route/README.md)、[preflight](../../tools/swarm-preflight/README.md)、[pods](../../tools/pod-coordinator/README.md) | ローカルRust経路投影、固定版のソース診断（後述の版不一致に注意）、助言的なグループ化。Python台帳が正本。 |
| 実験設計・評価 | [real_trial_plan.py](../../skills/swarm-signal/scripts/real_trial_plan.py)、[evaluation_catalog.py](../../skills/swarm-signal/scripts/evaluation_catalog.py)、[coverage_audit.py](../../skills/swarm-signal/scripts/coverage_audit.py)、[usage_receipts.py](../../skills/swarm-signal/scripts/usage_receipts.py)、[evaluation_policy.py](../../skills/swarm-signal/scripts/evaluation_policy.py) | 計画、記録入力、証拠を検査する。実試行の実施そのものを証明しない。 |

単一の常駐サービスとして全部をインストールすることを前提にしていません。すべての実行基盤にすべての補助機能が統合されているわけでもありません。案件に必要な最小の構成を使います。

### 3. イベント形式と完了認定

[イベント層の設計](../../skills/swarm-signal/references/event-layer.md) は開始、進捗、ハートビート、依存関係、候補、検証、失敗、停止などを扱う広い設計です。ローカル試作は、そのうち限られた部分を実装しています。この設計例と、認定プロトコルに使用できる厳密な署名イベント形式を混同しないでください。

認証付き完了認定では、`completion_gate.py` の具体的なスキーマが正本です。

**マニフェストの例**

```json
{
  "run_id": "example-run",
  "workers": ["explorer-a", "explorer-b"],
  "verifiers": ["independent-verifier"],
  "criteria": ["fixed-regression-suite", "acceptance-check"],
  "candidate_worker": "explorer-a"
}
```

この5キーがマニフェストの厳密なフィールドです。異なる探索者を2人以上、異なる検証者を1人以上置き、両グループは重複させません。認定対象の候補担当 `candidate_worker` をマニフェストで固定します。単一の候補認定は、多数の候補を競わせる汎用レジストリではありません。多数候補は競争ライフサイクルで評価し、認定用にあらかじめ宣言したマニフェストを用意するか、事前宣言方針が変わる場合は別runとします。勝った結果に合わせてマニフェストを後から作り替えてはいけません。

各イベントには共通キー `id`、`run_id`、`actor`、`kind` が厳密に必要です。さらに次のイベント種別ごとのキーが加わります。

| 種別 | 追加フィールド | 発行者と意味 |
|---|---|---|
| `hypothesis` | `text` | 各探索者が一度。全探索者の仮説がすべてのofferより先。 |
| `offer` | `fact`, `evidence_sha256`, `recipients` | 探索者。固有のfact IDと登録済みの他探索者からなる空でない受領者集合。 |
| `receipt` | `offer` | 宛先となった探索者が実際に取得した後のみ発行。offer/受領者の組ごとに一度。 |
| `disposition` | `receipt`, `artifact_sha256`, `outcome`, `reason` | 受領者。結果は `adopted` または `rejected`。成果物と根拠を結び付ける。 |
| `verdict` | `disposition`, `artifact_sha256`, `passed`, `evidence_sha256` | 登録済み独立検証者。処理判断を根拠に基づき明示的に検証。 |
| `candidate` | `artifact_sha256` | 指定された候補担当。すべての宛先付き義務が解消・独立検証済みで、最低1件の受信offerあり。 |
| `final_verify` | `candidate`, `artifact_sha256`, `checks`, `evidence_sha256` | 独立検証者。正確な成果物と宣言済みの全チェックに明示合格。 |

構造的なゲート合格、署名イベントの受理、有効な認定証は別の段階です。完了監査は構造・役割・参照を確認します。認証は署名済み履歴を確認します。認定アダプタはさらに実際の成果物と証拠ファイル、期待するrun IDを必要とします。検証者は実物を検査・試験しなければなりません。ハッシュはバイトの一致を確かめるもので、主張内容の正しさを証明しません。

コード上の上限は成果物1MiB、イベント10,000件、宛先付き義務 `10000 // 3` 件です。受領者ごとにreceipt・disposition・verdictが必要なため、上限内にすべてのイベントが収まらなければ有効な取り組みであっても認定できない場合があります。この上限をAIの同時実行能力とはみなしません。認定に合わせて義務を削除したり宛先を偽ったりしてはいけません。

**一つの失敗を再現する例：** スケジューラの改善を独立に探索するAとBがいるとします。Bがオフライン目的関数の下で、期限が先の警告よりも直近期限の一般行を先に実行することで有利になる反例を見つけた場合、正確な最小入力、期待値、実際の失敗、版、証拠SHA-256を記録し、関係する許可済みレーンにだけ送ります。Aは実際に読み、受領し、反例を試験し、変更したか独立に既に解決していたかを記録します。検証者はAの実成果物と判断を検証します。Aが受信前に同じ事実を独立発見していたなら、重複であって他者の改善寄与ではありません。このオフライン反例は運用警告の優先ポリシーを変更する権限を意味しません。

### 4. 認証、永続履歴、通信

v1署名エンベロープのフィールドは `event`、`sequence`、`previous`、`mac` です。HMAC-SHA256の入力は、固定ドメイン `swarm-signal/envelope/v1`、正規化したマニフェストのSHA-256、event、整数sequence、前のエンベロープのダイジェストからなる正規化UTF-8 JSONです。キーの順序をソートし、コンパクトな区切りを用い、非有限数を許さず、JSONのサイズ等を検査します。厳密な実装は [auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py) を参照してください。

- 検証者も含む各actorに異なる32バイト以上のランダム鍵を用意します。共用鍵やHMAC上同等の鍵は拒否します。鍵の所有は人間またはモデルの独立した身元証明ではありません。
- 最初のsequenceは1、previousは64文字のゼロです。次のエンベロープは直前の正規化エンベロープ全体のSHA-256につながります。異なる内容でのsequenceやevent IDの再利用は無害な重複ではありません。
- SQLite の `Journal` は署名イベント、actorごとのsequence、連続した確定順、未解消の欠落、マニフェストと鍵の結合メタデータを保存します。台帳全体の確定証拠は、信頼済みactor鍵からドメイン分離して導出したHMAC素材で順序付き履歴を結びます。データベースに生の鍵は保存しません。サーバー・台帳の運営者は検証素材にアクセスできる信頼境界内の役割です。
- 永続化された欠落は、欠けている元の署名済みエンベロープを正確に復旧します。拒否されたイベントは受領済みではありません。同一エンベロープの重複は2件目ではありません。
- 履歴確認やキャッシュ最適化は不正状態で拒否する設計です。ただし、外部チェックポイントや独立した保管履歴がなければ、正常な履歴末尾の削除を一般的に検知できるわけではありません。鍵を持つ特権主体は互いに敵対する場合まで隔離されていません。外部に根を持つ透明性ログではありません。

`transport_gate.Server` はローカルループバック上で待ち受けます。 `Client` は別ドメイン文字列とチャレンジで要求を署名し、応答を検証します。通信は**認証付きですが暗号化通信ではありません**。外部ネットワークに公開したり、未審査のサービスとしてトンネルで接続したりしないでください。入力制約、操作期限、actor情報を検査します。実際のローカルTCP・別プロセスでの合成データを使った試験があります。

`client.events(cursor, limit)` は元の全履歴の取得仕様を維持します。任意の `client.feed(cursor=None, limit=100)` では、actor自身の記録、宛先となったoffer、関連するreceipt/disposition/verdict、run全体結果を選択できます。検証者は全体を見ます。opaque cursor（中身を利用者が変更しない位置情報）はマニフェスト、actor、順序付きの履歴に結び付けられます。返されたcursorを安全に保持して次の要求に渡し、拒否時は履歴を飛ばさず調査します。

feedは既存信頼モデル内の通信最適化であり、**後付けのアクセス制御ではありません**。全履歴を読む権限やデータベースへの直接アクセスがある探索者は他の記録を閲覧できる場合があります。feed取得は受領確認や全履歴の監査の代わりではありません。

ローカルループバックが利用できない場合、共有ワークスペースで信頼された単一書き手が同じ署名台帳に記録し、実際にポーリングする代替手段があります。これを遠隔輸送と呼びません。ローカルの永続台帳・競争DBのバックアップにはSQLiteの整合した手順を使い、稼働中のDB本体だけコピーしてWALを落とす方法は避けます。

詳しくは [認定ワークフロー](../../skills/swarm-signal/references/certified-workflow.md)、[通信試験](../../skills/swarm-signal/scripts/test_transport_gate.py)。

### 5. 証拠と閲覧範囲

以下を分けて答えます。

1. **何が観測されたか：** 方法、条件、成果物の版、再現できる観測結果、証拠SHA-256、信頼状態。未再現の観測は仮説として扱う。
2. **誰への共有が許可されたか：** ホストが別に確認・固定した証拠範囲と明示的な宛先。重要だから、または探索者が主張したからという理由で範囲を広げない。
3. **何が実際に受領・処理されたか：** 宛先ごとの署名済みreceipt、成果物に結び付いたdisposition、独立verdict。経路計画と通知は受領の代わりではない。
4. **証拠は正しいか・役立ったか：** 成果物や実験を独立に確認し、独立発見と他者からの採用を区別する。単に受信しただけで因果関係を加点しない。

任意の [scope gate](../../skills/swarm-signal/scripts/evidence_scope_gate.py) は次を扱います。

- `PUBLIC`：このrunの登録actor（インターネット公開ではない）。
- `RECIPIENT_LIMITED`：宣言された受領者、所有者、監査を担う検証者。
- `AUDIT_ONLY`：検証者。

マニフェスト、所有者、証拠ダイジェスト、正規化したscopeダイジェストを結び付けます。ホストは期待する正規化ダイジェストを要求者から独立に固定し、身元を認証し、実バイトを供給する必要があります。pin欠落、証拠不一致、未登録要求、scope競合では閲覧・配送適格性を許可しません。必須警告というラベルも範囲を広げません。競合は権限を持つ運営者へエスカレーションします。

[失敗カード監査](../../skills/swarm-signal/scripts/failure_link_audit.py) は、証拠記録を署名済みofferと受領者義務に結び付けます。`recipient_eligibility.review_recipient(...)` は一致する署名リンクを選び、ローカルscope事前確認を行います。

`recipient_batch.review_batch(data, keys, queries)` は、信頼されたホストが渡す一つの**不変の署名済みスナップショット**に対する任意の高速化です。`queries` は組込みlist（最大1,000件）、各要素は以下の5項目を持つtuple/listです。

1. offer ID
2. 独立に認証済みの受領者
3. 別に信頼済みのscope
4. ホストが固定したscopeのSHA-256
5. hexで表した証拠バイト

0件でも完全な監査を一度実行し、正確なリンクを索引化します。各受領者について、所有者、scope、pin、payloadの検査は省略しません。結果は入力の順序と重複を保ちます。新しいスナップショットまたは鍵集合では再監査が必要です。古い結果を権限としてキャッシュしてはいけません。

事前確認の状態名は、意図的に `READ_PREFLIGHT_PASSED_UNVERIFIED` または `UNKNOWN` です。身元、実際の閲覧・受領の確証ではなく、自動停止、放送、因果的な得点を許可しません。運営者は個人に適切な結果だけを返し、複数照会の入力、他人の結果、鍵、監査履歴を他の受領者に共有しません。[バッチの契約](../../skills/swarm-signal/references/recipient-batch.md)。

**失敗証拠の交換・訂正：** 任意の [failure-exchange試作](../../tools/failure-exchange/README.md) は信頼された運営者向けのインメモリ助言機能であり、正本台帳ではありません。署名経路はrun、マニフェストハッシュ、受領者、scopeダイジェスト、確定したoffer ID、payloadダイジェストを厳密に結合します。合成モードは明示的に別です。報告、立会い、受領の署名は別ドメインと異なる有効鍵を用います。訂正は独立に立ち会い確認され、元の生産者が署名し、revisionを増やし、有効な以前のIDを参照し、正確なscopeを保持します。以前の受領者には訂正が必要です。過去情報を持たない新しい受領者は警告を提示できますが、先行証拠を得るまで助言を保留します。中央役が全検証鍵束を一般探索者に渡すことは禁じます。

同一証拠は重複として扱い、相反する観測は少数派であっても残します。独立の署名で再現された、方法・条件・版が一致する**同じ失敗の再実行**だけを避けます。一件の正確な失敗で探索者全体や仮説の種類、別の課題を否定しません。

### 6. 優先計画・停止・改善寄与

任意の `priority_delivery.plan` は、認証済みの経路wire、宣言したローカルtickの到着と期限（含む）、容量、任意のhorizonを受け取ります。最大10,000行、wire入力合計32MiB。混ざったコンテキスト、内容の矛盾する重複経路を拒否し、厳密に同一なデータのみ重複排除します。予定済みslotと、受領状態不明の明示的なpendingメタデータを返します。I/Oは行わず、配送を記録せず、停止権限も与えません。[独立検査ガード](../../tools/failure-exchange/deadline_plan_guard.py) がslot制約を検査します。実験スケジューラにはwireや鍵を渡さず、メタデータのみを提供します。

- `legacy`（既定）：必須警告優先。次に最短期限、経過時間、安定したダイジェスト順。
- `warning_deadline_fast`（任意）：期限内に間に合う警告を期限で優先し、期限超過警告も保持。すべての必須警告が一般行より優先される。
- `deadline_experimental`（任意、**オフライン比較限定**）：期限内警告数、期限内一般行数、警告遅延の少なさ、一般行遅延の少なさの順で辞書式に最適化。期限切れ警告より先に一般行を置く場合がある。本番の警告ポリシーとしては許可されていない。大ブロックの有界ヒューリスティックに普遍的最適性は主張しない。

ローカル競争は固定の受入閾値を満たした独立検証済み候補を一つ選び、新規の論理作業を停止できます。しかし**実AIが停止した証拠にはなりません**。ホスト固有のキャンセル・終了確認を観測し、遅れて届く成果・利用量を保持し、状態不明の場合に二重実行しないでください。

[ProcessSupervisor](../../skills/swarm-signal/scripts/process_supervisor.py) は、明示的に起動し自らが所有する直接のローカル子プロセスのみを監視します。AI起動機能、子孫プロセス全体の制御機能、サンドボックスではありません。shell解釈なしの明示argvを受け取りますが、それによって未知の実行ファイルが安全になるわけではありません。

成果評価は架空の100点満点で打ち止めにせず、証拠ベースの加点とします。ただし必須の安全性・受入条件は必須のまま、得点と分けます。目的と比較基準を先に固定し、独立検証を通り採用された改善を加算します。自己申告、待機時間、重複情報、人数だけでは加点しません。大きな最適化では最も効果のある工程に、最低5回の完了した独立改善ループまたは実働1時間を集中することを推奨します。依頼者の期限・予算・停止条件を守り、簡単な仕事を無理に延ばさないでください。[評価ポリシー](../../skills/swarm-signal/references/evaluation-policy.md)。

### 7. 大規模化の実測と限界

探索者の多様性には価値がある一方、資源も消費します。総計算量を増やすと発見確率を上げられることがありますが、総予算一定のまま探索者を増やしすぎると各探索が浅くなります。必要な比較は強い単体、独立Best-of-N、同数・同条件の選択的共有型です。通信の高速化はAIの成績向上とは同じではありません。

| 結果 | 実際に測ったもの | まだ確立していないもの |
|---|---|---|
| 1,000論理レーン | 単一プロセスの合成イベントと別途ローカル投影・SQLite試験 | 実AI1,000体の同時稼働 |
| 任意の受領者バッチ | 合成100受領者・202照会を実際のPythonで計算。中央値：元の完全監査反復5.885225546秒→採用バッチ0.052289204秒、出力一致。別の1,000照会負荷では単一走査型約0.727秒→採用バッチ約0.135秒 | AI推論速度・推論費用、実際の閲覧、外部プロバイダアクセス、実AI100体、共有の因果効果 |
| 警告スケジューリング | 固定合成236ケースで、期限内の計画警告数11,766→15,583（warning-fast）。期限内一般行8,528は同数。実プログラム品質・計時 | 通知配送・WAN SLA・あらゆる遅延の改善・推論費用 |
| scoped feed | 合成20actorで実際のローカルTCPフレーミング。762,040→107,722B、別fixture 809,175→186,968B。全履歴API維持 | WANの削減量、外部サービス容量、機密性 |
| 任意の観測pods | 合成100actorでルート流入380,665→4,377B。効率化star比較の総通信419,157→428,159B、壁時計時間増加 | システム全体の必然的な高速化・低費用化 |
| 合成難問探索 | 固定評価回数・計算量の比較で一部の品質改善・失敗の再実行削減、一部で頭打ち・多様性低下 | 一般のLLM成功率・普遍的倍率 |

実際の保守課題でも、ホスト自身の独立AI候補が実コードを改善しました。期限スケジューラは、単体・独立・共有の3条件から13候補実装を固定し、236のハードチェックと172の小規模厳密ケースに全候補合格。複数条件が同じ最高固定品質に到達しました。最後の繰返し計時で採用実装のローカル負荷実行は約0.658秒、単一候補3.296秒、同最高品質の独立計時比較候補1.036秒でした。共有された「予約の余裕」の知見は一つの候補の隔離fixtureを改善しましたが、全体に及ぼす因果効果は確立していません。別の共有された構造的仕組みは品質を維持した一方、計時を悪化させました。中立・否定的結果も重要で、普遍的なSwarmの優位性を示すものではありません。

最終の受領者バッチ試験は、ホスト実行された独立4実装と強いローカル比較候補を比較しました。同じ275共通チェックに全候補が合格し、同じ回答を返しました。選択バッチは監査の反復計算を削減しました。これは有用なソフトウェア改善ですが、この比較的単純な課題におけるAI間通信の利点は証明していません。

正確なプロバイダモデル版、推論トークン、プロバイダ費用、同等条件の実AI20/50/100体試行は未確立です。[難問探索の証拠と限界](../hard-problem-scaling-evidence.md)、[release evidence](../RELEASE-EVIDENCE.md)、[変更履歴](../../CHANGELOG.md)、[規模ベンチマーク](../../tools/scale-bench/README.md) を確認してください。初期の失敗学習、多様な探索、効率的な経路の将来効果は仮説で、コードの計時、検査済みの仕様、限られた実保守試行とは分けます。本番準備、利用者の採用、実AI1,000体を実証した内容ではありません。

### 8. バージョン、互換性、ソース完全性

- **製品v1.0.0**：非公開ベースラインの製品・文書版です。既存プラグインメタデータ10.0.0を維持し、歴史的な互換経路の基準はv1.5.9です。以前の認定証やアーカイブは、変更された成果物を認定できません。
- 既定は標準ライブラリ中心のPython。主な実測環境はLinux/POSIX Python 3.12。一部型構文はPython 3.10以上を要します。独立試験した任意Rust経路・preflight経路はLinux x86_64向けです。macOS/Windowsや別ホスト全般の動作は確認されていません。既定のPython利用でRust導入は不要。
- **Rust preflightラッパーは最終スナップショットの現行ピンに一致していません。** 旧63ファイルのスクリプトmanifestが埋め込まれていますが、最終受領バッチパッケージには147件が記録されています。最終manifest SHA-256は `28cc9d5b7d5c13e01286dfaad774570d200634f2c505a93c47829a0bc7c7b850`、ラッパー埋込みは `e2a5767bf8f714412a0ab57587d69c3d6dae07450f3daf3cc53106d87873619f`。不一致で拒否する設計であり、この完全な版用に検証済みではありません。不一致を迂回したり、ハッシュだけを変えたりしないでください。別にレビューしたmanifest/定数の更新、正確な新ソースの独立試験が必要です。
- 任意のnative投影は未対応条件・エラーで正確なPython計算に戻ります。ビルドmanifestのハッシュはローカル完全性確認であり、コード署名や身元証明ではありません。receipt registryは2〜100探索者、別のauth/認定マニフェストは履歴上限内でグループ最大10,000名。クラウド推奨並列数ではありません。
- 旧 `events()` と単一受領者照会APIは維持されています。scoped feed、batchは追加機能です。最適化のため経路、DBスキーマ、既存権限、必須警告を勝手に変更しないでください。実移行前に既存DBをバックアップ・試験します。歴史的試作の全DBがダウングレード互換である保証はありません。
- 固定検証済みソース専用ZIP SHA-256：`2a7195195781d5d63eda80d56760a4dff36fdc95bd517c7c0c8aa43a5bc5c28c`。主回帰557件、抽出スモーク47件、failure-exchange 39件が合格（それぞれ違う試験範囲であり、独立実AI試行数ではない）。このハッシュは固定ZIPそのものを識別し、文書追加後のツリーを認定するものではありません。古いmanifestは当時の固定入力にだけ有効です。
- 決定的な [release evidence](../RELEASE-EVIDENCE.md) は、レビュー済み許可リストから正確なパス・長さ・ハッシュを検査します。許可があれば新パッケージを再構築し独立検証します。完全性一致は配布、インストール、ライセンス付与を意味しません。

### 9. 将来の設計課題

長期構想には永続的な遠隔イベントブローカー、外部成果物保管、バックプレッシャー（処理能力超過の抑制）、独立した認証鍵管理、ホストをまたぐ失敗・停止の確認、広い規模での実モデル・時間・実費比較があります。これらは別の実装・認可課題です。ローカルHMAC台帳、論理actor模型、ホスト能力の宣言、Rust投影ベンチマークから、本番実装を推論してはいけません。

複数の手法に本当に異なる利点がありそうな難問を選びます。最小の有用なSwarmを他方式と比較し、実測した品質、信頼性、やり直しの節約が資源投入を正当化するときに探索幅を広げます。Swarm数の最大化ではなく、問題の解決が目的です。

---

## 第2部　AIへの導入とローカル再現手順

AIアシスタント、ホスト運営者、開発者向けのガイドです。最初はスキルの指示だけで始められます。Pythonツール、ローカル認証通信、認定、任意の高速化は、段階的に必要なところまで組み合わせます。すべての課題に全部は必要ありません。

### 1. 30秒で導入する

所有者から許可された非公開リポジトリのコピー、または正確に承認されたソースアーカイブを取得してください。一般公開、ライセンス付与、ホストへの何らかのインストール許可を仮定しません。 `skills/swarm-signal/SKILL.md` を開き、使用するAIに従ってもらいます。

**ソースを読めるAIに、次をコピーしてください。**

> `skills/swarm-signal/SKILL.md`、`docs/ja/TECHNICAL.md`（英語の正本：`docs/technical/AI-INTEGRATION.md`）と関連資料を読み、**［具体的な難しい課題］**を、現在の権限、予算、期限内で解いてください。まず成果物、受入試験、比較基準を固定します。このホストが本当に対応する独立実行枠・通信ツールを確認します。独立探索が役立つ場合は、他のレーンと共有する前に、それぞれから異なる初期仮説を取得します。各レーンに隔離作業領域を与え、多様なアプローチを保ってください。短く再現できる新しい失敗や重大な証拠のみ、fact IDと証拠ハッシュを付け、関係する許可済み受領者へ送ります。実際の受領、独立発見との重複、変更、独立検証、保留を区別してください。同じ固定試験で実成果物を評価し、目標達成型なら最初の合格候補を採用、最適化型なら根拠と予算が許す間だけ改善してください。無許可のAI起動、課金、公開、裏付けのない認定報告は行わないでください。最良の使える成果、独立検証、実測値、不明点を返します。ホストで認証付き台帳・認定ゲートを動かせない場合は、成功の擬装をせず **UNVERIFIED** と表示してください。

指示だけによる導入も正当な使い方です。独立探索者を起動する機能がないAIは、一つの独立に試験できる成果を作るか、Swarmの設計を手伝えます。同じAIが文章で複数の案を作ったことを、複数の独立AIが実行したとは言わないでください。

### 2. 実行ホストに応じて最小構成を選ぶ

| ホストにすでにある機能 | 使うもの | 報告できること |
|---|---|---|
| テキスト/ファイルを読むAIだけ | スキル、固定受入条件、誰から得たか明確な証拠 | 方法の支援、実際の単独作業。UNVERIFIED。実行者・受領の捏造は禁止。 |
| 許可済み独立AI起動ツール | ホスト固有の起動、隔離領域、必要な直接通信、独立検証 | 実際に観測したAI起動と成果。会話だけでは認定不可。 |
| ローカルPython＋信頼できる共有領域 | Python補助、信頼された台帳運営者、署名イベント記録、ポーリング | ローカル記録、観測された実読取り・受領。遠隔通信ではない。 |
| 同一マシンのTCPループバック＋信頼できる運営者 | `transport_gate.Server`、`Client`、認証台帳、独立検証者、認定CLI | 全条件合格時、その正確なrunの認定。遠隔停止・採用は別確認。 |
| 既存Linux x86_64 Rustコンパイラ | 独立確認後の任意native経路投影、Pythonへのfallback | 測定条件内でのローカル投影の性能。AI速度ではない。 |

Codexなどスキルに対応したAIでは、ホスト公式のスキル登録方法を使うか、許可されたフォルダを手動で参照してください。登録機能がなくても、プロンプトとファイルの参照だけで使えます。

Gemini/Antigravity、ChatGPT、Claudeなどの提供するツール、クオータ、セキュリティ制限、通信機能はそれぞれ異なります。このリポジトリに特定プロバイダ用のインストールコマンド、AI起動MCP、認証情報はなく、全ホスト互換保証もありません。存在しないプラグイン登録API、クラウドURL、自動設定を作り出さないでください。本資料への対応だけを目的とする無許可のツールチェーン導入、永続サービス有効化、新しいアカウント接続は行いません。

### 3. Pythonのみでローカルデモを試す

所有者が承認済みソースツリーを提供し、そのルートにいる前提です。既存のPython 3.10以上を使います。主な歴史的環境はLinux/POSIX Python 3.12です。基本コードは標準ライブラリを使用します。

```sh
python3 --version
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

一つのプロセスで4つの**論理**レーンのイベントと収束のふるまいをシミュレートします。AIモデルは呼出しません。実際のSwarm容量の証明でもありません。より大きい論理シミュレーションは任意です。

```sh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 1000
```

ローカル回帰試験はレビュー済みソースの作業コピーで実行し、本番データを使いません。

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest discover -q
)
```

一部試験は一時SQLite DB、サブプロセス、実ループバックソケットを意図的に使います。ホストが許可していなければ、許可された試験の一部だけを実行し、検査を無効化したり全件合格と報告したりしないでください。デモに本番の鍵や非公開証拠を入力しません。

**検証済みソース専用ZIPを受け取った場合**

独立に信頼済みのレビュー済みbuilderと、所有者が許可したアーカイブを使います。実際のアーカイブパスを指定してください（公開ダウンロードとして同梱されていません）。固定アーカイブのSHA-256は `2a7195195781d5d63eda80d56760a4dff36fdc95bd517c7c0c8aa43a5bc5c28c` です。異なる承認済み成果物なら、その期待ダイジェストを別に確認し、すべての製品コピーにこのハッシュが適用されると考えないでください。

信頼済み `package_builder.py` とZIPがあるディレクトリで、次を実行します。

```sh
python3 -B package_builder.py verify package.zip
python3 -B package_builder.py smoke package.zip
mkdir swarm-signal-fresh
python3 -B package_builder.py extract package.zip swarm-signal-fresh
cd swarm-signal-fresh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

新しい空の展開先を使います。ダイジェストやパッケージ完全性一致は、コード署名、配備権限、ライセンス付与とは異なります。smokeコマンドはPythonのaudit hookでソケット・サブプロセス操作を阻止して、固定ローカル試験の一部を実行します（OSのネットワーク名前空間ではありません）。[release evidence](../RELEASE-EVIDENCE.md)。歴史的なmanifestと試験報告は正確なソーススナップショットにのみ適用されます。

### 4. 実AIの実行条件を固定する

起動前に、過剰な管理工程を増やすのではなく、短い計画書を作ります。例えば：

```text
目的：適格性や出力を変えずに、ローカルのスケジューラ実行を速くする。
入力：許可済みソースSHAと固定fixture。
成果物：隔離worktree内の試験済みパッチ1件。
必須条件：出力完全一致、入力変更なし、全セキュリティ検査維持。
評価：同等品質で実プログラム時間を短縮。
比較：強い単体、独立Best-of-N、同予算の選択的共有型。
予算：所有者が認めた同時実行数、壁時計時間、モデル・資源上限。
探索者：独立手法・別作業領域、独立検証者1名。
停止：実合格、予算・期限、禁止操作、検証済み重複。
証拠：ソースSHA、正確なfixture、コマンド、出力、計測範囲、受領ID。
```

これは人間向け計画例であり、パーサーのJSON形式ではありません。正式な計画検査は任意です。実際の形式に従い、信頼された運営者が用意した入力ファイルで以下のCLIを使用できます。

```sh
python3 -B skills/swarm-signal/scripts/real_trial_plan.py plan.json --matrix
python3 -B skills/swarm-signal/scripts/evaluation_catalog.py catalog.json
python3 -B skills/swarm-signal/scripts/coverage_audit.py audit-input.json
python3 -B skills/swarm-signal/scripts/usage_receipts.py usage-input.json
```

厳密なフィールド、合成入力例は各実装と試験を参照：
[計画検査](../../skills/swarm-signal/scripts/test_real_trial_plan.py)、
[カタログ](../../skills/swarm-signal/scripts/test_evaluation_catalog.py)、
[計測範囲](../../skills/swarm-signal/scripts/test_coverage_audit.py)、
[利用量](../../skills/swarm-signal/scripts/test_usage_receipts.py)。

有効な計画は実行許可ではありません。申告された記録がすべて揃っていることも、実試行を独立に測定した証拠にはなりません。

**探索者への指示例**

同じ固定課題・必須条件を全レーンに伝え、他者の発見を共有する**前**に、それぞれ独立した初期仮説を要求し、実際の回答を記録します。

> 固定した課題を独立に探索してください。他の解法を読む前に、独自の初期仮説、選んだ方法、意図した反証試験だけを送ってください。割り当てられた隔離領域で作業し、他レーンや隠された評価fixtureは読みません。再現可能な新しい失敗を発見したら、正確で短い入力・構成、期待と実際のふるまい、版・ハッシュ、影響境界を送り、不確実性も明記します。ソースコードや私的データを全体配信しません。許可済みの他レーンの事実を実際に受領したら、受領を記録して試験し、独立発見との重複、不採用、採用のいずれかを明示します。その結果と試験名を最終成果物SHAに結び付けます。異なる未検証手法の探索を続け、実際に許可された停止条件でのみ停止します。証拠、限界、測れた資源使用量を報告します。

ホスト固有の許可済みツールで起動と通信を行い、返された実job IDと範囲を保持します。レーン名は実際に稼働中のホストworkerの代わりではありません。起動結果が不明なら、再起動前にホストへ照会します。不確かな要求を何度もクリック・再試行してjobを増やさないでください。

**人・ホスト間で転送する事実カードの例**

```text
Run: 固定run ID
Fact: 固有で安定したfact ID | revision: 1
方法・条件・成果物版: 正確な範囲
観測された失敗: 期待値との差、最小の再現例
証拠SHA-256・許可された参照: 実バイト
信頼状態: 観測済み／独立再現済み
受領者: 正確な許可済みレーンID
警告: 必須／一般。その根拠
```

この例は人が読める記録票であり、署名付きイベント形式ではありません。

受領者は実際の到着・受領、試験コマンドと結果、変更または重複、最終成果物SHA、独立検証者の結果を記録します。短い状態通知は受領の代わりではありません。訂正は以前の証拠を保持し、以前のrevisionを明示します。黙って履歴を書き換えてはいけません。必須警告の宛先に許可がなければscope競合となります。許可された運営者へ伝え、自動放送はしません。

### 5. 任意：ローカル認証通信を組み込む

[認定ワークフロー](../../skills/swarm-signal/references/certified-workflow.md) と第1部の「イベント形式と完了認定」（正本：[厳密なイベント契約](../technical/architecture.md#3-two-event-lifecycles-not-one-universal-schema)）を読みます。`skills/swarm-signal/scripts` 以下のコードを、そのディレクトリまたは明示的な `PYTHONPATH` からホストのローカルプロセスにimportできます。インストールは不要です。

次の一時的な合成ハーネスは、実際のPythonインターフェースを使用します。**単一プロセス内の2クライアントID**、使い捨てランダム鍵、実ループバック通信、合成証拠ファイルの実読取りを扱います。モデルは起動せず、独立した鍵管理、最終verdict、認定証を生成しません。

ローカルソケット・一時ファイル使用が許可されている場合のみ実行してください。ソースルートから：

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

例では意図的に運営者がすべてのダミー鍵を所持します。実統合では別々のランダム鍵を生成し、各actorに割当てた鍵のみを承認済みのシークレット経路で渡します。全検証素材は信頼された台帳運営者が保持し、認定署名鍵はさらに独立管理します。本物の鍵、監査履歴、私的成果物、未加工ログ、会社情報、内部の思考過程をプロンプト、ソース管理、一般共有領域に置いてはいけません。

**実イベントの受け渡し・復旧**

- 正確なrun、actor、受領者、証拠バイトを認証・確認します。各actor固有のsequenceとpreviousで実際のイベントを署名し、再送できるように送信前の正確なエンベロープを保持します。
- append結果 `ACCEPTED` は台帳の受理であって他者の受領ではありません。`DUPLICATE` は同一イベントが既に存在する状態で、2件目に数えません。`GAP` は先行イベントの欠落（pendingを含む場合あり）です。元の欠落した署名イベントを順に再送します。`REJECTED` は呼出し・記録が失敗、または検証不能です。別の身元を作ったり受領を捏造したりせず、調査します。
- feed取得成功は観測された応答です。実際の受領を記録できるのは宛先本人です。返されたopaque cursorをそのまま保持・再利用します。不一致や台帳変更時は、観測を保存して調査します。承認済み再送・復旧で検証済み履歴が回復するまで履歴を飛ばさないでください。
- 同じローカルループバックを共有できないローカルプロセスでは、許可済みの信頼された運営者が `Journal.append` を使い、永続化された署名イベントと作業領域ベースのポーリングで進められます。直接インターフェースは [journal_gate.py](../../skills/swarm-signal/scripts/journal_gate.py) を参照してください（transport clientとは異なります）。これを実TCP通信、マシン間認証とは呼びません。
- scoped feedは通信最適化であり、全イベントログやDBの許可済み読取者から隔離する機能ではありません。広いログへ機密証拠を置き、filterだけで保護しないでください。[scope preflight](../technical/architecture.md#5-evidence-and-scope)。

既存のループバック通信・認定の重点試験：

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_transport_gate test_recipient_feed test_auth_gate test_journal_gate test_certificate_gate
)
```

実際のローカル操作と合成証拠を使います。合格で確認するのはコードのふるまいであり、新しい実AI runではありません。

### 6. 実際の証拠だけで認定を発行・検証する

認証プロトコルを実行し、offerの実際の受領、各判断の独立検証、正確なfinished artifactを確認できるホストに限り、認定済み完了を報告できます。共有前にrunのマニフェストを固定し、すべての宛先付き義務を満たします。適切な共有証拠がなくても成果物として成功する仕事はあり、そのような場合、特定の認定ゲートは利用不能のままでも構いません。形式を満たすため受領や合格verdictを作り出さないでください。

実ファイルは制限された運営者の専用領域に用意します。

| ファイル | 内容・制約 |
|---|---|
| `manifest.json` | 正確なrunと役割。[スキーマ](../technical/architecture.md#3-two-event-lifecycles-not-one-universal-schema) を参照。 |
| `journal.sqlite` | 実際に存在する永続化済みの認証台帳。 |
| `keys.json` | 登録actor ID → hex鍵の完全な対応。信頼された台帳・認定運営者のみアクセス可能。 |
| `verifier.hex` | 独立した認定用hex鍵。32バイト以上で、他のactor鍵とHMAC上同等ではないこと。 |
| `candidate.bin` | 実際の完成成果物。空ではなく最大1MiB。署名済みcandidate、関連disposition/verdictのダイジェストと一致すること。 |
| `evidence/` | 実際に参照された証拠のバイト。ファイル名は小文字のSHA-256のみ。拡張子なし、シンボリックリンクなし、余分な項目なし。各ファイルは空でなく最大1MiB、合計16MiB以下。ファイル名だけでなく内容と試験を確認する。 |
| `completion.json` | 新規で別の認定証出力パス。入力、証拠、SQLite補助ファイル、既存の認定証を上書きしたり同じ実体への参照にしたりしない。 |

ソースルートから、例の名前を制限された運営領域の実際の承認済みパスに置き換え、次の正確なCLIを実行します。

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

期待run、正確な成果物、証拠、台帳の照合に対し検証者管理下の終了コード0と `{"status":"PASS"}` が確認された場合だけ、ワークフローの状態を **CERTIFIED** とします。このゲートが保証するのは信頼境界内の特定の構造と認証付き再現です。実際の独立モデル稼働、理解、プロバイダ請求、外部権限、後日の公開、キャンセル成功までは証明しません。以前のrunの認定証を流用しないでください。

コアゲートは実際に記録されたofferを検査しますが、本来存在すべき未記録の全警告まで知りません。必須警告の期待受領者ペアを独立に宣言する運用では、ホストが固定した期待計画に対して任意の [warning reconciliation](../../skills/swarm-signal/scripts/warning_reconciliation.py) と [expected completion guard](../../skills/swarm-signal/scripts/expected_completion_guard.py) を使ってください。構造認定はこのカバレッジ確認の代わりになりません。保留、未送信、不明義務はそのまま明示します。

本物の入力を用意できない場合も有用な成果を返し、認定は **UNVERIFIED** とします。入力があって検証失敗した場合は阻害条件を報告し、履歴の書き換え、検査削除、受入基準の引き下げは行いません。

### 7. 任意の追加機能は別に検証する

**失敗情報交換とローカル優先計画**

信頼された運営役の助言用試作です。ソースの作業用コピーから個別に検査します。

```sh
(
  cd tools/failure-exchange
  export PYTHONPATH="$PWD/../../skills/swarm-signal/scripts"
  python3 -B tests.py
  python3 -B -m unittest -v test_priority_delivery test_deadline_plan_guard test_warning_deadline_strategy test_deadline_experimental
)
```

このコマンドでは明示 `PYTHONPATH` が必要です。任意の `benchmark.py` は合成データを使います。ネットワークやAI性能を推定してはいけません。任意戦略の評価をするとき以外は既定 `legacy` を維持します。

`warning_deadline_fast` は必須警告の優先を維持し、`deadline_experimental` はオフライン比較限定で、期限切れ警告より一般行を先にすることがあります。どちらも実際の受領者を変えず、私的証拠を読まず、メッセージを届けず、停止権限を追加しません。[failure exchange](../../tools/failure-exchange/README.md)。

**受領対象者適格性のバッチ**

信頼済みホストのコードは次を使用できます。

```python
from recipient_batch import review_batch

# data, operator_keys and each query are prepared by an authorized,
# trusted host using actual signed data and independently authenticated inputs.
# Every query is (offer_id, recipient, scope, expected_scope_sha256, payload_hex).
results = review_batch(data, operator_keys, queries)
```

変数はすべて権限のある運営者が用意します。身元を推測したり他人の認証情報を入力したりしてはいけません。完全な不変監査スナップショットを一度確認し、個別のscope/payloadをそれぞれ独立に検査します。呼出し元に該当する結果だけを返します。`READ_PREFLIGHT_PASSED_UNVERIFIED` は閲覧・実配送を証明しません。既存の単一照会APIも維持されています。

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_recipient_eligibility test_recipient_batch
)
```

[正確なバッチ契約](../../skills/swarm-signal/references/recipient-batch.md)。

**任意のnative経路投影**

既定PythonでRustは不要です。信頼済みの既存Linux x86_64 Rustコンパイラがあり、レビュー済みの使い捨てソースコピーでnativeコードをビルドする権限がある場合のみ：

```sh
sh tools/native-route/build.sh
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/opt_in_test.py
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/cap100_contract.py
```

`SWARM_NATIVE_ROUTE=1` は、その呼出しに限り任意機能を有効にします。指定なしではPythonが既定です。未対応制限やエラー時、厳密なPython投影へ戻ります。バイナリのハッシュだけで信頼性を判断しないでください。[native-route契約](../../tools/native-route/README.md)。

任意のRust **preflightラッパーは、この完全なスナップショットに対応する現行版ではありません**。埋込みピンは旧63ファイルPythonソースmanifestを指しますが、最終受領バッチパッケージには再生成した147件のスクリプトmanifestがあります。不一致時に拒否する設計です。歴史的な [preflight手順](../../tools/swarm-preflight/README.md) は一致するピンに対するオフラインビルド・診断です。この拡大したスナップショットを認定済みとするためには利用できません。別途承認・レビューによるmanifest、埋込みSHA/件数の更新、正確な新ソースの試験が必要です。Python既定は使用可能です。不一致の迂回は禁止です。

**任意の観測pods**

正確な許可済み受領者をpodにグループ化することで、ルート観測者への負荷を減らせる場合がありますが、公表用合成比較ではシステム全体のシリアライズ済み通信量が増えました。別の経路ACLや実配送の証明ではありません。実測の主要なボトルネックがルート負荷であり、証拠の取得を維持できる場合のみ使います。

```sh
(
  cd tools/pod-coordinator
  python3 -B -m unittest -v
  python3 -B benchmark_pods.py
)
```

[pod設計と制限](../../tools/pod-coordinator/README.md)。

### 8. 効果を仮定せず実測する

真剣な比較試行では次を固定します。

- 同じ成果物・ソースと問題難度。
- 同じ受入試験、別の未見ケース、評価者、評価予算。
- 可能な限り同一のモデル版、資源・時間予算、ツール権限。
- 独立した正確な実行順またはペア比較手順。
- 計画された全試行。失敗、中止、タイムアウトも分母に含む。

単体、独立Best-of-N、共有型の3条件を使います。独立探索者は共有前に初期仮説を固定します。関連する新規証拠と警告のみ送り、独立発見との重複、不採用、独立確認された有効変更、保留を区別します。利用可能なら通信payload、実配送、処理を記録します。

成果物品質・受入合格率と、実行時間・独立合格までの時間・モデル/検証/運営の総資源・見積額/実費・本人の手動介入を分けて報告します。ローカルソフトウェア計測ではCPU時間と壁時計時間・メモリ、負荷条件、ハードウェア、反復回数、比較対象、範囲を記載します。ローカル実行時間をLLM推論費用に換算しません。非勝者の探索が有用な証拠を残すことがあるため、実測された寄与で分類し、非勝者全員を浪費とみなしません。

ローカルの合成負荷だけを計測する再現コマンド（ソースルート）：

```sh
python3 -B tools/scale-bench/transport/bench_transport.py --source-dir skills/swarm-signal/scripts --repeats 3 > transport.json
python3 -B tools/scale-bench/supervisor/bench_supervisor.py --source-dir skills/swarm-signal/scripts --repeats 3 > supervisor.json
python3 -B tools/scale-bench/evidence/benchmark.py --base skills/swarm-signal/scripts > evidence.json
```

許可された作業領域で一つずつ実行します。出力ファイルは計測データを含むことがあります。失敗と欠測をすべて読み、異なる母数を同一のものとして比較しないでください。[ベンチマークの範囲](../../tools/scale-bench/README.md)、第1部「大規模化の実測と限界」（[正本](../technical/architecture.md#7-scale-overhead-and-what-the-evidence-means)）。

### 9. トラブル時の対処・正直な代替手段

| 症状 | 確認・次の行動 |
|---|---|
| worker起動ツールや空き枠がない | スキルを単独作業または計画作成に使う。架空worker、新規アカウント、制限超過は禁止。 |
| failure-exchangeのimport失敗 | 上述のリポジトリ相対 `PYTHONPATH` を明示。パッケージの導入は不要。 |
| ローカルソケット・サブプロセスが拒否される | 許可済みプロンプト・共有ワークスペース手法または許可済み試験へ。利用不能な通信試験を報告し、サンドボックスを回避しない。 |
| actor・manifest・鍵が不一致、エンベロープに未知フィールドがある | run ID、正確なmanifest、actor鍵管理、正規化ダイジェスト、イベント形式を確認する。元イベントを保持し、矛盾した身元を作らない。 |
| 台帳が欠落または破損状態で開く | 信頼された運営者が元の署名履歴を厳密に復旧。保管整合性とソースを調査する。合格させるため稼働台帳を削除・再作成しない。 |
| feed cursorが拒否される | actor/run、前回のopaque cursor、履歴を確認。検証可能な履歴を復旧し、不明ページを飛ばさない。 |
| offer計画・送信済みだが受領確認なし | pending/unknownのまま。ホストの冪等手順でのみ再試行し、実際の受領者のackを観測する。 |
| 証拠範囲・payloadが取得できない | 適格性不明。正当なホスト固定scopeと実バイトを取得。警告は権限を上書きしない。 |
| 認定issue/verifyがBLOCKED | pending欠落、実成果物ダイジェスト、全宣言基準、宛先全員のreceipt/disposition/verdict、厳密な証拠集合と鍵、独立認定鍵、期待run IDを点検。真正の確認が成立するまでUNVERIFIED。 |
| nativeソース・成果物、preflightが不一致 | Python既定へ。未検証バイナリをloadせずピンを迂回しない。preflightは別途レビュー済み再生成が必要。 |
| 勝者は決まったがホスト状態不明 | 正確な実job IDを記録し、ホストを照会、承認済み固有手段で停止。停止済みと仮定せず、重複開始・公開報告もしない。 |
| トークン・費用・プロバイダ版が不明 | UNKNOWNと理由を記録。測定済みの部分集計を分ける。ゼロを代入しない。 |
| AIを増やしても成果が改善しない | 独立性、課題難度、固定予算での深さ、通信負荷、次の効果的仮説を見直す。実測で最良の手法を使う。 |

互換性のある既存のローカル**競争データベース**（任意のjournalファイルではない）を運用中であれば、読取り専用CLIで観測投影を確認できます。

```sh
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact report
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact pending
```

実パスに置き換えます。このCLIは存在しないDBを作りません。限定的な `--redact` はgoal・evidence・summary文字列を隠すだけなので、出力する前に機密情報を確認してください。ローカル完全性・観測であり、全体監査や外部ホストの状態ではありません。[イベント層設計とCLI](../../skills/swarm-signal/references/event-layer.md)。

### 10. 有用な成果でrunを終える

簡潔な完了報告には以下を含めてください。

```text
成果物：実物の所在と正確なSHA-256。
状態：利用可能／阻害あり／保留。CERTIFIEDまたはUNVERIFIEDを別記。
受入：実検証者、固定試験、合格・失敗根拠。
寄与：有用な独立発見、採用した他レーン証拠、重複、
      不採用・不明・保留の事実。
計測：比較基準、品質、実測時間・資源、欠測値。
実ホスト：worker ID、観測した停止・残り作業。
次の行動：承認済み統合、または具体的な残る阻害要因。
```

技術的成功と公開・外部連絡・本番変更・ライセンス・支出を分け、それぞれ所有者の承認範囲内で行います。このソース内のツールは、それらの権限を自動的に付与しません。

使える結果が必要な範囲で検証され、依頼者に渡ったら、手法は目的を果たしました。得点を上げることや人数を正当化することだけを理由に続けないでください。

---

[日本語README](README.md) · [技術アーキテクチャ正本（English）](../technical/architecture.md) · [AI導入ガイド正本（English）](../technical/AI-INTEGRATION.md)
