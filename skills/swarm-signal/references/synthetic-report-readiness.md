# v13 selected C-r3 — snapshot-based report readiness and frozen plan provenance

Actual maintenance prototype against exact v10 baseline experiment_harness.py
SHA 2701e6f283af6e14354b441202b791364ab91dd696e2a92504a0fcc2421fbdac.
No live DB, external actions, deployment, real model comparisons or certificate
changes. The harness still launches only its fixed synthetic subprocess
workers. Existing scope local_subprocess_only retained; task_kind synthetic.

Compare/export/status now use one read transaction: validate current pinned
manifest and every stored row, then compute progress, cohort, audit and paired
comparison consistently from that snapshot. Existing result digests are read
and checked, not rewritten. New DB initialization stores a separate plan SHA
anchor and manifest schema version 3 (SQL CHECK version=3). Every new row
requires plan_sha256 equal to the exact canonical registered plan. A genuine
row transferred unchanged from a different plan cannot be accepted, even if
the trial key and budget match. Missing anchor fails closed.
Historical schema 1 or 2 databases remain readable with zero migration or
write operations: provenance_status UNBOUND_LEGACY_READ_ONLY, readiness
NOT_READY even when cohort_complete is true; run explicitly rejects.
Schema 2 still requires its original manifest anchor. Schema 3 row scope has
provenance_status BOUND_PLAN_SHA256. This detects accidental corruption and
cross-plan replay, NOT a privileged attacker rewriting the entire DB and
all digests/anchors. Older runtimes cannot open schema3; rollback retains
the original historical DB or source separately, never downgrades the schema.
 Report CLI opens existing file mode=ro + query_only and never creates/migrates
a missing DB. SQLite may still coordinate WAL shared-memory sidecars.

Readiness READY only for schema3 when all exact expected mode/fixture/seed cells exist and
validate, including nonsuccess/timeout/worker-failure terminal rows. Partial
observed-only fractions remain accessible and conspicuously labeled. Full
aligned synthetic descriptive data is not a causal superiority or certificate.
Legacy modes/mode_summary/paired keys kept; per-pair speedup now null if whole
cohort partial or any paired elapsed/solution timing absent, and work differences null if
actual work incomplete. Raw observed ops lower-bound remains in old ops_used /
actual_total_operations progress fields; new actual_total_operations_complete
is null when any receipt unavailable. Unknown local timing allowed explicitly
as null without turning success into failure. Model tokens, CPU, cost always
unknown; local wall/ops descriptive only when measured and cohort complete.
No real-model, actual affordability or causal performance claims.

Stored result validation rechecks exact registered SQL identity, fixture digest,
budget, success/outcome/winner and artifact hash, process lifecycle, allocations,
known/unknown work counters and assigned-path oracle receipts. Shared hypothesis,
evidence audit and peer receipt consistency are validated against bundled
fixture semantics. Trusted worker provenance remains v10's trust boundary.
Bounds: record128KiB, manifest64KiB, entire raw cohort32MiB, JSON depth16 /
20k nodes, integers signed63-bit, exact canonical JSON, duplicate keys rejected
at all nesting, NaN/Inf rejected. SQL bounded row scan by registered cohort
(max480) and raw column sizes. No score inferred from malformed data.

Reproduce in isolated complete copied baseline scripts directory:
  python3 -B -m unittest test_v13_plan_binding test_v13_readiness_c test_experiment_harness_v09 -v
  python3 -B -m unittest discover -q
  python3 -B experiment_harness.py --report /path/to/existing-synthetic-db
  python3 -B experiment_harness.py --compare /path/to/existing-synthetic-db

F005 snapshot race independently hypothesized before peer notice; explicit
actual concurrent SQLite writer commits after reader pins manifest, export
trials/audit/comparison stays one coherent snapshot. F006 exact legitimate
wire+digest copied to wrong SQL key rejected (result/compare/export).
F007 duplicate raw JSON, off-plan, invalid budget/ops/success/mixed scope,
empty malformed process rows rejected. D 2/6 partial shared100% single0%
retains progress but NOT_READY; complete6/6 gives all0.5 and two aligned pairs.
adapter_v13_c.py directly maps actual fields; it computes no readiness or
scores. Final tests and hashes recorded separately.

F009 exact cross-plan replay and original D oracle summary forgery scripts were
rerun against C-r3: report, compare and status reject both, mutation=false.
Actual prior schema1/v10 and schema2/C-r2 subprocess-created DBs retained
complete3/3 descriptive progress, NOT_READY, blocked run and byte-identical DBs.
Original C-r2 source SHA 9a00780a907d952e23c363b025b8533e053792ed9cee547af35ebfeed6d63d41.
