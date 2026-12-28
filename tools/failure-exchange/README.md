# 7.0 candidate C: early failure evidence exchange

Independent local prototype, no change to 1.5.9 authentication or completion.
Run using the installed Swarm Signal scripts as the authoritative authentication and journal layer:

    PYTHONPATH="$PWD/../../skills/swarm-signal/scripts" python3 -B tests.py
    PYTHONPATH="$PWD/../../skills/swarm-signal/scripts" python3 -B benchmark.py

Each recipient constructs an Advisor with local_lane fixed; central advisors cannot advise or ingest, local advisors cannot centrally publish. Per-recipient route HMAC binds exact run, manifest hash, recipient, scope digest, committed offer ID and payload digest. No receipt is inferred from outbound planning. Production defaults require a committed authenticated Journal offer matching the exact full recipient set on sender and recipient. Synthetic mode must be explicitly enabled and uses no offer ID.

The advisory record binds method, exact failure conditions, artifact version,
observation, independently reproducible evidence digest, claimed confidence,
rare-warning marker and correction revision. HMAC report/witness/receipt
domains are separate; effective HMAC keys are distinct. Reproduction bytes
must match the signed observation's evidence; independently executed
verification remains a human/host trust boundary, not established by HMAC.

Exact identical evidence is deduplicated, but distinct observations remain
in conflict regardless of majority count. Avoid only an exact failed repeat
with independently signed reproduction and matching method, conditions,
version. Never eliminate a worker or an untested hypothesis. A correction
must be independently witnessed, signed by the original producer, reference
an active prior identity, increment its version and preserve exact scope.
Former recipients receive the correction; warning escalation reaches all
other recipients. A recipient unfamiliar with prior correction history
surfaces the warning but holds advice pending prior evidence.

This is not a completion certificate, does not write the existing Journal,
and cannot pass missing authenticated completion requirements. Existing
signed offers must be bound to the exact report bytes via the evidence SHA256
plus exact manifest/run/recipient scope before non-synthetic delivery or
receipt ingestion. The benchmark only uses explicit synthetic mode. A real
transport must separately deliver and persist signed receipts. The prototype is an in-memory advisor; durable replay is the
independent 5.0 stage and is not integrated here.

Synthetic test: 4, 20, 50, 100 declared actors, same number of exploration
calls under all three policies, plus seven independently computed determinant
reproductions. The no-sharing baseline retries known failures; broadcast and
selective substitute one alternate approach at each affected trial (same
number of trials). This is a deterministic illustrative fixture, not
measured real AI success. Byte counts are exact canonical report + witness +
base64 evidence + base64 reproduction + signed ACK per delivered recipient,
including per-recipient route envelope but excluding common producer/verifier ingestion, additional control metadata,
network headers and TLS. No actual socket traffic or real agents. Unknown
scope remains EXPLORE, never counts absence as failure. No external writes.

This is an isolated trusted-coordinator advisory tool, not a secure distributed agent key store: all verification keys are supplied to the Advisor. Never share other agents' signing keys with ordinary workers. Independent external reproduction and existing completion certification are mandatory.
### Experimental deadline-aware warning planning
`plan(..., strategy="warning_deadline_fast")` is opt-in and local/declared time only. It preserves authenticated wires, deduplication, work-conserving dispatch slots, and all mandatory warning precedence over ordinary rows. Among warned rows still eligible for on-time dispatch, earliest deadline first; overdue mandatory warns remain queued and are never silently dropped. Pending and unknown receipt state remain explicit; this does not grant stop or completion. Default `strategy="legacy"` is unchanged. This is not a network SLA or a global ordinary-lateness optimizer. On the frozen 236-case test (synthetic workloads), baseline 11,766 timely warnings -> 15,583 with the optional strategy, ordinary count unchanged 8,528. Planning tradeoff: aggregate warning lateness +12 ticks, not all cases improve all metrics. In real signed synthetic route path, cap1 1->6 timely warnings with all 31 routes preserved, cap3 6->16, no ordinary ahead of overdue warning. Separate three repeated 4x10k stress passes including independent validation median ~0.124s vs legacy ~0.140s; small observed timing difference not a universal speed guarantee. Formal delivery comparison still required.

### Offline comparison-only quality planner
`strategy="deadline_experimental"` is an additional opt-in local planning
analysis mode. It can prioritize ordinary deadlines over already-overdue
warnings to improve the global lexicographic objective; do not use it
as a real mandatory notification policy without a separate externally
verified operational review. Keeps every route and pending row explicit,
never affects receipt or stop, and is not the default. Selected from 13
actual candidates using frozen 236 cases, matched best aggregate quality
and 3-repeat stress time 0.658s (1.036s best independent baseline, 3.296s
single). Exact small component / large bounded heuristic; not universal
lateness optimality. Use warning_deadline_fast if mandatory precedence
must be retained. All claims local/synthetic.
