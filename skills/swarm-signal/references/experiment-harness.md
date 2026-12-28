# Local experiment harness

Use the Python API in `scripts/experiment_harness.py`; no arbitrary command interface or remote calls. A database stores its fixed plan and fixture semantics, and the first completed record for each mode/fixture/seed. Reopening with a conflicting plan fails. Exact trial retries return the immutable result.

Example plan: `dict(fixtures=["linear","branch","empty","fail","stall"], seeds=[1,2], lanes=4, total_ops=64, timeout_seconds=2, max_parallel=4, output_cap=1024)`.

- Run modes single, independent and shared for each planned fixture and seed. Shared mode records independent hypotheses in an actual local EvidenceBus, publishes examined indices, then passes a peer payload to a separate worker. The worker skips known peer indices and emits the received digest. The audit retains events and confirmed messages.
- Trial deadline includes process startup, coordination, search and cleanup. Output is bounded per pipe; a compact examined-bitmask receipt fits the 128-byte minimum. A failed or killed worker with no valid receipt has unknown work, not zero work: `ops_used` sums known operations and `ops_unknown_upper_bound` conservatively accounts for allocated unknown work. Total work upper bound is their sum. Paid model cost is unavailable.
- The coordinator validates each receipt against the assigned search prefix and independently checks the oracle before a candidate can be accepted. Failure, timeout, budget exhaustion and no-solution remain distinct. Actual subprocess exit is recorded only after waiting, and no stop is fabricated when a child already finished.
- `compare()` summarizes success fractions and successful latency separately; paired comparisons need all three modes. Numeric speedup is absent if any paired trial failed. `export_report()` includes audit hashes, fixture versions, host and explicit local-only limitations.

This is a deterministic local search experiment, not evidence about remote AI intelligence, actual model cost, or general superiority of swarm coordination.
