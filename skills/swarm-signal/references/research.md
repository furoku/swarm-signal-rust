# 調査メモ（2026-12-26）

目的：エージェント間通信を全体で観測可能にし、多数の独立した探索が失敗しても証拠を残し、目的に到達した解を採用する設計の参考にする。以下は論文著者が報告した結果で、こちらで独立再現したものではない。

| 研究・一次情報 | 何がわかったか | 採用方針 |
|---|---|---|
| [ScaleMAS / Substrate-Centric Coordination](https://arxiv.org/abs/2610.16120), 2026-10-12, preprint | 非同期エージェントが共有データストアへ参照付きメッセージを投稿・検索・閲覧する。検索量を最大K件に制限し、著者らは4タスクで128エージェントまでのスケールと途中脱落への耐性を報告。 | 主軸。耐久ログ・参照・関連検索。128の結果を1000へ無条件外挿しない。 |
| [Polyphonic Agents](https://arxiv.org/abs/2612.30761), 2026-12-18, preprint | 異なる方向で探索し、予定された候補交換で選択的に採用・合成。著者は8種類のFrontierCS/FrontierORタスクで既存方式を上回ったと報告。早期の一斉共有と途中採点による剪定は有望解を失うことがある。 | 多様性の保持、短い独立探索→検証済み候補の選択的共有。単純淘汰は避ける。 |
| [Decentralized Agent Swarms: How Do Agents Communicate and Coordinate?](https://arxiv.org/abs/2612.31265), 2026-12-18, preprint/WIP | 最大8コーディングエージェント、5ベンチマーク。共有ワークスペースで最大2倍のスコア、明示的な所有/停止ルールでトークン33%超削減と報告。通信量や競合作業だけでは累積成果にならない。 | 同一成果への競争・協働を区別、共有成果物と停止条件を測定。 |
| [SpecLM / Breaking the Dependency Wall](https://arxiv.org/abs/2612.30721), 2026-11-04, preprint | 未完成ドラフトを使った投機実行、上流の更新差分伝達。4エージェントで複数タスクの2.34x/1.75x/2.50x速度向上、別ハーネスCodexで1.62xと報告。 | 依存のある案件だけ限定的な先行実行を試す。版と差分を追跡・不整合の再検証。 |
| [RAPS](https://arxiv.org/abs/2602.08009), 2026-12-03 v3, preprint | 意図に基づくpublish-subscribe、変化する購読、信頼度を使った異常ノード隔離。5つの実験で評価。 | ルーティング、異常検出の参考。信頼度スコアだけを成果の正しさにしない。 |
| [Continuous Improvement and Parallel Autonomous Exploration](https://arxiv.org/abs/2608.04341), 2026-08-05, workshop/preprint | ホールドアウトデータの報酬で独立探索を継続。製品マッチング1タスクの実証。5エージェントが単体より多様な解を探索。 | 予測プログラム等、明確な評価器を持つプロジェクトに適合。 |
| [Google Research: Scaling agent systems](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/), 2026-01-28 | 180構成で、並列可能な仕事では有利、逐次仕事では悪化し得ると報告。 | 強い単体を常に比較対象とする。 |

## 基盤候補

- [NATS JetStream](https://docs.nats.io/concepts/jetstream)：耐久配信、リプレイ、購読者カーソル。実装候補。少数実験の段階はローカルの軽量ログ＋状態投影と比較。
- [OpenAI Agents SDK tracing](https://openai.github.io/openai-agents-python/tracing/)：手渡し、ツール、ガードレールやカスタムイベントを記録。必要に応じてトレースのメタデータだけ取り込み、開示・課金・個人情報・ZDR条件を守る。
- [Dapr Agents core concepts](https://docs.dapr.io/developing-ai/dapr-agents/dapr-agents-core-concepts/)：メッセージベース、耐久ワークフロー、サブスクリプションの比較候補。
- どの基盤も、成功判定器・予算・停止信号・候補IDの一意性は別に設計する。

## v0.1 の模擬試験

固定の合成データで、1000レーン（999の失敗、最後の1候補）を単一プロセスに記録して再生。失敗証拠保持、同一イベント重複排除、自己検証否認、判定未達の不成功、予算到達停止、後続候補で勝者を上書きしないことを6つのテストで確認。1件の状態通知を全レーンへ放送すれば1000×999=999,000配送、1回だけ共有ログへ出版すれば1000書込（読む回数、検索、通信量は別であり、同種の実測比較ではない）。ライブ通信・LLM・実モデル能力は無計測。

次の実案件は同一目的・予算・固定テストで単体/通信なし並列/共有層ありを1→4→8から比較する。有力な新研究は採用候補とするが、結果が出なければ採用せず規模も増やさない。
