# Optional native route projection — candidate
Source-only overlay for extracted Swarm Signal tree. Exact base archive
SHA-256 `aac805dfa26c964c962843bfc7a28a6bc000d5a31d2379d13a83b5c8f18f015b`
(v1.5.9). The Python authenticated durable journal remains authoritative.
No native auth replacement, no release/deployment or real-agent-scale claim.

From the extracted integrated tree root:
```sh
sh tools/native-route/build.sh       # optional; existing Rust compiler required
SWARM_NATIVE_ROUTE=1 python tools/native-route/tests/opt_in_test.py
SWARM_NATIVE_ROUTE=1 python tools/native-route/tests/cap100_contract.py
```
Default without `SWARM_NATIVE_ROUTE=1` is unchanged Python ranking. No Rust
installation or additional path/configuration necessary for existing users.
Build detects Linux x86_64 and uses an already-installed rustc (override only
if genuinely needed via RUSTC). Build outputs are relative to this directory
(`build/`), and the adapter in skills/swarm-signal/scripts finds them directly.
Trusted package build manifest checks library SHA-256/ABI/target before loading;
not code signing. Source-only overlay deliberately excludes build/evidence logs.

Native projection uses std-only Rust score buckets and exact bounded prefix;
the Python journal commits receipts, counts and replay. Atomic rollback discards
the derived view. Native status exposes active/fallback/reason. >63 distinct
subscribed topics or tags (one reserved unknown bit), missing/unsupported
library, 100,000 facts, 2 million postings/receipts, 32 session handles or
projection errors fall back to exact Python algorithm, never truncate a result.
Mixed actual 4–20 workload end-to-end evidence means do not make native default;
strong larger scale projection and actual SQLite CPU improvement in some tested
workloads. No actual 1000-agent evidence. This native C ABI is local trusted code.

Receipt routing registration cap candidate is **2–100 workers** (one exact source
change 8 -> 100), verifier cap unchanged 1–1000. Existing legitimate 4–8 runs
retain semantics. Separate signed auth/completion manifest groups in base v1.5.9
allow up to 10,000 names; journal event limit is 10,000. Those are not measured
agent capacity, and this overlay does not alter them. Rust internal maximum
constant is not a supported actor capacity; current tested scope up to 100
synthetic receipt workers, no real AI agents.

`SWARM_BASE_ZIP` is optional only for verifying byte-exact cap diff against the
original archive file; normal integrated tests and build do not require it.
