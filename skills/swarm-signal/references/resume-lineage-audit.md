# 再開系譜・重複・初回地点・申告予算の読み取り専用監査

共有ファイルロック JSONL 台帳（`release` / `join` / `pull` / `begin` / `submit` / `stop`）の運用記録を、既存台帳を改変せずに構造監査する補助ツール。共通の認証付き検証ゲート（`./swarm-signal verify`）を置き換え・迂回しない。

```sh
python3 -B skills/swarm-signal/scripts/resume_lineage_audit.py \
  skills/swarm-signal/scripts/test_fixtures/synthetic_resume_lineage_example.jsonl \
  --cpu-limit-ms 20000 --max-trials 2
```

## 監査対象（4軸）

1. **受領・再開の構造的系譜・整合性・個別受領証明の分離（非過大認定）**:
   - `begin` 時に事前 `join`、アクターごとの連番 `trial_index`（`1, 2, ...`）、**同一アクター自身**による前回提出後・今回開始前の実在 `pull`（`receipt_pull_seq`）を検証する。受領違反・非連番試行・未 `join` 開始があるチェックポイントは `candidate_integrity_valid: false`, `lineage_valid: false` とし、有効な受領系譜および準拠順位に含めない。
   - `begin` の採用先・採用 SHA、登録済みベースライン／チェックポイント、`submit` の `base_ref`・`base_sha`・`trial_index`・（存在すれば）`begin_seq`、さらに昇格チェックポイントの `artifact_sha256` 存在と `outcome == "accepted"` を照合する。欠測 SHA 同士は一致とみなさず、不整合・欠測・矛盾昇格は有効系譜および準拠順位から除外し、`_trace_lineage` は不整合ノードで親リンク探索を打ち切る。
   - **個別受領確認の厳密条件（順序だけでは確認済みにしない）**: 他アクター作成のチェックポイントについて、① 対象地点の作成が参照 `pull` より前である順序条件に加え、② その同一人の有効 `pull` ペイロード内の許可構造（`global_best`、`own_best`、`received_peer_failures`／`latest_peer_failures` 内の有効直前地点、`received_refs`）の**同一要素単位**に対象の明示 `(ref, sha)` 組が一致するときのみ `RECORDED_PULL_REF_SHA_MATCH`（`receipt_of_adopted_ref_confirmed: true`）とする。内容欠測（`UNCONFIRMED_PULL_PAYLOAD_MISSING`）、別地点（`UNCONFIRMED_PULL_REF_NOT_IN_PAYLOAD`）、異なる SHA（`UNCONFIRMED_PULL_SHA_MISMATCH`）、別要素同士を合成しないと一致しない場合（`UNCONFIRMED_PULL_CROSS_ITEM_MISMATCH`）、および `pull` 後作成地点の直接採用（`UNCONFIRMED_ADOPTED_CREATED_AFTER_PULL`）はいずれも未確認（`false`）として分離記録する。`failed_sha` は有効直前地点とみなさない。
   - 台帳上の実地点採用、記録上の個別受領確認、認知（`receipt_comprehension_verified: false`）、因果（`causal_credit: 0`, `causal_effect_verified: false`）の 4 者を明確に分離する。
2. **既知重複の作成者照合分類と厳格型検査**:
   - `skipped_duplicate` を `RETURNED_BASE_UNCHANGED`、`MATCHED_OWN_PRIOR_ACCEPTED`、`MATCHED_PEER_PRIOR_ACCEPTED`、`REPEAT_KNOWN_BAD`、`REPEAT_BASELINE`、`OTHER_DUPLICATE` に分離する。ログ上の SHA 一致のみからは独立再到達か流用かを断定しない。
   - `promoted`・`skipped_duplicate` は厳格な真偽値型のみを受け付ける（文字列 `"false"` 等は拒否）。
3. **初回地点相違の分離と系譜への波及**:
   - 各アクターの初回試行（`trial_index == 1`）を `BASELINE_INDEPENDENT` と `PEER_INHERITED_INITIAL` に分類し、初回地点逸脱で生成されたチェックポイントおよびその全子孫へ `initial_point_divergence_in_lineage` を伝播して各最良候補への影響を明示する。
4. **申告 CPU・壁時計予算（厳密比較・欠測未知分離・当該試行 vs 全系譜分離）**:
   - 任意指定の `--cpu-limit-ms` / `--wall-limit-ms` / `--max-trials` に対し、丸め落ちを防ぐ厳密 `Decimal` マイクロ秒比較と切り上げ整数表現（`ROUND_CEILING`）を用いる（例：`20000.0005 ms` は 20 秒超過として検出）。
   - `mono_ns` 等の時刻欠測は上限内とみなさず `UNKNOWN_MISSING` として分離する。
   - 全受理最良（`raw_best`）、整合性有効かつ当該試行単体が申告予算適合の最良（`trial_declared_budget_compliant_best`）、整合性有効かつ有効系譜・全祖先ともに申告予算適合の最良（`lineage_declared_budget_compliant_best`）の 3 者を並置する。

## 制約と非認定境界

- すべての出力レポートは `certification_status: "UNVERIFIED"`, `comparison_certified: false`, `verification_certified: false`, `policy_compliance_verified: false`, `automatic_stop_allowed: false` を固定する。
- `RECORDED_PULL_REF_SHA_MATCH` は台帳上の同一要素 `(ref, sha)` 記録一致であり、受領者の理解・認知や因果効果の証明ではない。
- 申告 CPU 時間・壁時計時間は台帳の自己申告値（`CALLER_DECLARED_UNVERIFIED`）であり、OS 隔離計測やプロバイダ証明ではない。
- 合成フィクスチャの通過はコード動作の回帰確認であり、実 AI 実行や共通認定の証明ではない。
