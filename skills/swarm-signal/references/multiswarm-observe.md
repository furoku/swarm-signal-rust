# 複数Swarmの通信を観測する
同一の許可済みローカル環境で独立した RoutedReceiptLedger ファイルを複数登録し、既存 isolated_snapshot と観測APIに基づき source-local の表示をまとめる。元DBを直接開いて更新せず安定コピーを使う。記録が取得不能なら current=null、last_known は別時刻の歴史として保持。source間でIDが同名でも混同しない。
実行例（同一ローカル環境にある、自分が読み取りを許可された既存route台帳を指定）：
    python scripts/multiswarm_observe.py --source A=/path/to/a.sqlite --source B=/path/to/b.sqlite --iterations 60 --interval 0.5
出力は各サンプルのJSON行。source aliasを付けた offers/receipts/adoptions/verdicts/warnings/counts/cursor と観測時刻を持つ。warning の eligible_receipts に null があればその対象の実受領が未記録。受領は適用・独立検証と別。adoptionsとverdictsは正確な同一sourceの対応を確認。2台をグローバルに同時スナップショットしたとはいえず、AIホスト稼働状態、遠隔ネットワーク、権限、起動・停止を保証しない。route台帳のみ対応し、contestやreplica DBは別既存CLIで確認。観測周期・回数は上限付き。取得不能の源を他の源が新鮮に見せない。
