# 計測カバレッジ監査
実際の試行開始前に `real_trial_plan.py` で計画を固定し、実行ごとの正式な使用量記録・評価結果・本人介入を確保する。取得できない値は理由付きnullにする。予測や小計を実測総量にしない。

```sh
python3 -B skills/swarm-signal/scripts/coverage_audit.py docs/v100/coverage-fixture/synthetic-fixture.json
```

入力は version=1, plan=real_trial_plan v3の原本, trials=試行行。詳細項目は [固定契約](../../../docs/RELEASE-EVIDENCE.md)。試行ごとの usage は v14の生の使用量ledgerであり、加工済み集計表ではない。計画・試行・実行のdigest、探索レーン、検証役・運営役を結ぶ。異なる実行で同じprovider/request IDまたはprovider/receipt IDが計上された場合は拒否。同じ実行での真正な再送は既存v14検証に従う。どの試行が欠測、未実行、失敗、中止、タイムアウトかをすべての計画セルの分母に残す。

完全な申告上の探索・検証・使用量がなければ、予算判定はUNKNOWN。計測済み小計は別欄で保持。固定時間は同一run clockの厳密なnsと計画msで判定。比較条件の申告上の値が確認できても、外部提供元の実測証明、真正な独立検証、料金、政策準拠の認定ではない。COMPLETE_DECLARED_UNVERIFIEDも、実案件の勝敗や成功率の比較を認定しない。実測証拠は別途独立検証が必要。提供元トークンや実モデルを取得できないときはUNKNOWNのまま残し、合成CPU上の数字で置き換えない。
