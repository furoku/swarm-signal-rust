# 警告の進行と検証を読む（ローカル）
複数Swarmの全量観測（JSONL）を、元の順序で入力する。圧縮ログはまず `delta_stream.py decode` で完全復元してから使用する。観測番号は入力列の0始まりで、欠けた間の実状態を推定しない。
```sh
python scripts/warning_audit_cli.py < observation.full.jsonl
python scripts/warning_audit_cli.py --source A < observation.full.jsonl
```
結果：source alias別の警告状態遷移と、実際に読み取れた採用＋合格検証の重複しない履歴。受領と採用を区別し、未検証・却下は合格扱いしない。取得不能の時点は現在値なし、過去の観測時刻・カーソルだけ保持。名前が同じ警告・受領・検証イベントでもSwarmを越えて混ぜない。入力破損・因果関係不一致・不明なsourceはエラー。sourceを選んでも全入力の安全検査を行い、表示結果だけを限定する。通信の認証、現実世界のAIの理解や生存状況を保証する機能ではない。 
