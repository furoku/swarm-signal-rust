# Optional lossless observation stream
The existing observer is unchanged. To encode one bounded observer session:
```sh
python scripts/multiswarm_observe.py --source alpha=/path/a.sqlite --source beta=/path/b.sqlite --iterations 100 --interval .5 | python scripts/delta_stream.py encode > observation.delta.jsonl
python scripts/delta_stream.py decode < observation.delta.jsonl > observation.full.jsonl
```
Each encoder/decoder is scoped to one session, starting with a self-contained record. Store and replay in order. Never concatenate independent sessions without a separate decoder/reset. Decode validates input; malformed records exit nonzero, with earlier valid records already written. A missing or interrupted stream is not a complete observation; source status and exact times (including historical last-known evidence) survive reconstruction. This filter does not transmit, authenticate, manage agents or assert remote state. Raw full JSON output remains default. Use short evidence only, never private reasoning/secrets. 
