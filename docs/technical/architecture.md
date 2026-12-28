# System architecture · v1.1.0

The current Rust-first native core, tested entry commands and exact platform limits are documented in [Rust-first technical guide](RUST-FIRST.md). See the [detailed runtime diagram](../../assets/runtime-flow-en.svg).

The detailed concepts below describe the earlier Python-compatible product architecture and remain explanatory/reference material. Historical Python-default and packaging instructions are not the current default. Use the root Rust CLI for native ledger, local communication and certificate operation.

---

# Technical architecture

Archive provenance: any 245-entry ZIP hash below refers to the historical benchmark code snapshot. The curated five-language product source archive has its own root SOURCE-MANIFEST.json; see [product baseline](../RELEASE-EVIDENCE.md).

**Swarm Signal · Product v1.0.0 · private source baseline**

[Overview](../../README.md) · [AI integration guide](AI-INTEGRATION.md) · [Skill contract](../../skills/swarm-signal/SKILL.md)

Swarm Signal is a way to organize independent AI exploration and preserve evidence between explorers. It includes a portable instruction skill, local Python tools, and optional acceleration and diagnostic tools. It is **not** a model, an agent launcher, a cloud service, a hosting platform, or an MCP server that creates agents.

This document distinguishes an implemented interface from a prototype, a measured local experiment, and a future deployment design. The product version is 1.0.0; the inherited plugin manifests retain version 10.0.0. These are separate version axes.

## 1. Why this architecture exists

When a hard problem is split into many approaches, the first failed method can be useful to every explorer who would otherwise repeat it. A failure is useful only when its inputs, conditions, version and evidence are sufficiently precise. Broadcasting everything makes independent exploration converge prematurely and adds repeated reading and token use. Hierarchical approval of every small decision also wastes time.

Swarm Signal instead aims to:

- Preserve breadth: record each explorer's initial hypothesis before cross-lane exposure.
- Share short, reproducible evidence selectively. Route rare dissent and mandatory warnings promptly, without exceeding authorized recipient scope.
- Distinguish an exact duplicate failure from a new hypothesis. A majority vote is not proof; an untested method is not a duplicate.
- Verify both a candidate artifact and the influence of received evidence independently. Accept a justified rejection as well as an adoption.
- Select a winner according to fixed acceptance conditions, or compare continuously improving quality within the user's resource bounds.
- Preserve evidence after convergence and stop redundant host execution when it is actually safe and authorized to do so.

The useful endpoint is a deliverable, not more events, tests for their own sake, or a high score assigned by the explorers.

## 2. System layers

```text
                    Authorized host / project owner
       fixed task, inputs, evaluation, time, budget, permissions
                              |
             host launches agents using its OWN capabilities
                              |
        +---------------------+---------------------+
        |                     |                     |
     Explorer A            Explorer B            Explorer C ...
    own workspace         own workspace         own workspace
    own hypothesis        own hypothesis        own hypothesis
        |                     |                     |
        +------------- relevant evidence ---------+
                              |
       Local authenticated transport / trusted journal operator
        signed ordered events, targeted offers, actual receipts
                              |
            evidence store          independent verifier
            exact SHA-256s          actual tests and verdicts
                        \          /
                        completion gate
                        certificate adapter
                              |
        host-native stop / authorized integration or deployment
```

The diagram is an architectural relationship, not a deployment topology. The included authenticated transport is local loopback TCP; cross-host agent launch, remote networking, artifact storage outside the workspace, and cancellation are separately supplied by the host. No external message is delivered by drawing a route or computing a summary.

| Layer | Implemented entry points | Boundary |
|---|---|---|
| Method and workflow | [SKILL.md](../../skills/swarm-signal/SKILL.md), [operator workflow](../../skills/swarm-signal/references/host-operator.md), [selective sharing](../../skills/swarm-signal/references/selective-sharing.md) | Portable instructions, not enforced model reasoning or tool permissions |
| General lifecycle, evidence and competition | [signal_demo.py](../../skills/swarm-signal/scripts/signal_demo.py), [durable_signal.py](../../skills/swarm-signal/scripts/durable_signal.py), [evidence_bus.py](../../skills/swarm-signal/scripts/evidence_bus.py), [competition_run.py](../../skills/swarm-signal/scripts/competition_run.py) | Local event/competition primitives; their self-reports alone are not cryptographic certification |
| Authenticated completion | [auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py), [journal_gate.py](../../skills/swarm-signal/scripts/journal_gate.py), [completion_gate.py](../../skills/swarm-signal/scripts/completion_gate.py), [certificate_gate.py](../../skills/swarm-signal/scripts/certificate_gate.py) | Authoritative for the specified authenticated completion protocol |
| Local communication and projection | [transport_gate.py](../../skills/swarm-signal/scripts/transport_gate.py), [receipt_ledger.py](../../skills/swarm-signal/scripts/receipt_ledger.py), [route_ledger.py](../../skills/swarm-signal/scripts/route_ledger.py), [ready_probe.py](../../skills/swarm-signal/scripts/ready_probe.py) | Explicit local transport, receipt tracking and route projections; no inherent remote service or host-wide ACL |
| Evidence provenance and permissions | [failure_card_v2.py](../../skills/swarm-signal/scripts/failure_card_v2.py), [failure_link_audit.py](../../skills/swarm-signal/scripts/failure_link_audit.py), [evidence_scope_gate.py](../../skills/swarm-signal/scripts/evidence_scope_gate.py), [recipient_eligibility.py](../../skills/swarm-signal/scripts/recipient_eligibility.py), [recipient_batch.py](../../skills/swarm-signal/scripts/recipient_batch.py) | Trusted-host advisory preflights and audit composition; not proof of access or identity |
| Failure-exchange helpers | [failure exchange](../../tools/failure-exchange/README.md), [priority_delivery.py](../../tools/failure-exchange/priority_delivery.py) | Optional coordinator advice and planning; no receipt/stop inferred |
| Observability and execution support | [swarm_cli.py](../../skills/swarm-signal/scripts/swarm_cli.py), [multiswarm_observe.py](../../skills/swarm-signal/scripts/multiswarm_observe.py), [process_supervisor.py](../../skills/swarm-signal/scripts/process_supervisor.py) | Local observation and owned direct-process control; not AI hosting |
| Optional acceleration/diagnosis | [native route](../../tools/native-route/README.md), [preflight](../../tools/swarm-preflight/README.md), [pods](../../tools/pod-coordinator/README.md) | Local Rust route projection, source diagnosis (historically pinned; latest source manifest mismatch noted below), or advisory grouping; Python journal remains authoritative |
| Experiment design and assessment | [real_trial_plan.py](../../skills/swarm-signal/scripts/real_trial_plan.py), [evaluation_catalog.py](../../skills/swarm-signal/scripts/evaluation_catalog.py), [coverage_audit.py](../../skills/swarm-signal/scripts/coverage_audit.py), [usage_receipts.py](../../skills/swarm-signal/scripts/usage_receipts.py), [evaluation_policy.py](../../skills/swarm-signal/scripts/evaluation_policy.py) | Validation of plans, recorded inputs and evidence; these utilities do not attest that a real trial occurred |

These layers are not a single installed daemon or a claim that every helper has been integrated into every runtime. Select the smallest applicable set.

## 3. Two event lifecycles, not one universal schema

The [event-layer design](../../skills/swarm-signal/references/event-layer.md) describes a broad event model for run starts, progress, heartbeats, dependencies, candidates, validation, failures and stopping. Local prototypes (for example, `signal_demo.py`) implement bounded subsets for simulation and observation. Treat design examples as design examples, not valid envelopes for the certification protocol.

For authenticated certification, the concrete schema in `completion_gate.py` is authoritative:

### Manifest

```json
{
  "run_id": "example-run",
  "workers": ["explorer-a", "explorer-b"],
  "verifiers": ["independent-verifier"],
  "criteria": ["fixed-regression-suite", "acceptance-check"],
  "candidate_worker": "explorer-a"
}
```

The manifest has exactly these keys. At least two distinct workers and one distinct verifier are required; the groups are disjoint. A designated candidate worker is fixed in the manifest. One candidate certificate is not a general multi-candidate competition registry: use the competition lifecycle for evaluating many candidates and a properly predeclared manifest for certification, or a separate run when the designated policy changes. Do not retroactively choose a manifest merely to fit a winning result.

Each event has exactly the common keys `id`, `run_id`, `actor`, `kind`, plus the fields for that event kind:

| Kind | Additional fields | Who emits it / meaning |
|---|---|---|
| `hypothesis` | `text` | Each worker, once; every worker's hypothesis must precede offers |
| `offer` | `fact`, `evidence_sha256`, `recipients` | Worker, unique fact ID and explicit nonempty set of other registered workers |
| `receipt` | `offer` | Addressed recipient, only after actually obtaining the offer; exactly once per offer/recipient |
| `disposition` | `receipt`, `artifact_sha256`, `outcome`, `reason` | Recipient, outcome `adopted` or `rejected`; artifact-bound rationale |
| `verdict` | `disposition`, `artifact_sha256`, `passed`, `evidence_sha256` | Independent registered verifier; explicit passing result for a justified disposition |
| `candidate` | `artifact_sha256` | Manifest-designated worker; all addressed obligations resolved and independently verified; at least one inbound offer |
| `final_verify` | `candidate`, `artifact_sha256`, `checks`, `evidence_sha256` | Independent verifier; exact artifact and all declared checks must explicitly pass |

A gate pass is not the same thing as a signed event or a valid certificate. The pure completion audit checks the structural contract, roles and references. Authentication verifies signed history. The certificate adapter additionally requires the actual artifact and evidence objects and the expected run ID. The verifier must inspect and test their content; digests prove byte identity, not validity of a claim.

The gate caps the artifact at 1 MiB, the event list at 10,000 entries and the number of addressed obligations at `10000 // 3`. The last matters because each recipient has a receipt, disposition and verdict obligation. These are code limits, not an operational agent-capacity claim. Even a valid run may be unable to certify at a larger size unless its legitimate event count fits. Do not remove obligations or falsify recipients to fit.

### Example: reproducing one failure

Two lanes work on a scheduler. Lane A records its initial heuristic; lane B records a different one. B finds that a warning with a later deadline can sometimes safely wait for an ordinary row whose deadline is imminent, in an **offline comparison objective**. B records the exact two-row fixture, objective, output failure and SHA-256 of the evidence. It sends a fact only to a relevant authorized lane.

A actually reads it, acknowledges the addressed offer, tests the fixture, and states whether the approach changed or was independently already correct. The verifier runs that test against A's actual artifact and checks the disposition. If A independently found the same fact before receipt, it is duplicate evidence, not a credited peer improvement. No operational mandatory-warning policy is changed by this planning finding.

## 4. Authentication, durable history and transport

The v1 envelope has fields `event`, `sequence`, `previous`, `mac`. The HMAC-SHA256 input is canonical UTF-8 JSON containing the fixed domain `swarm-signal/envelope/v1`, canonical manifest SHA-256, event object, integer sequence and prior-envelope digest. Canonical encoding sorts keys, uses compact separators, forbids non-finite numbers, and validates bounded JSON. See the exact implementation in [auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py).

- Each actor has a separate random key of at least 32 bytes, including the verifier. Reused and HMAC-equivalent keys are rejected. Key ownership is not human identity attestation.
- The first sequence is 1 and its previous digest is 64 zeroes. Subsequent envelopes chain to the SHA-256 of the entire previous canonical envelope. Reusing a sequence or event ID with conflicting content is not harmless deduplication.
- The SQLite `Journal` stores signed event records, actor-local sequences, a contiguous committed order, pending gaps, manifest and key-binding metadata. The journal-wide commit proof binds the ordered history using domain-separated HMAC material derived from the trusted actor keys. Raw key bytes are not stored in the database. The server/journal operator has access to verification material and is inside the trust boundary.
- Persisted gaps must be resolved by the exact missing original signed envelope(s). A rejected event is not received; an exact duplicate is not a second event.
- History checks and cache optimizations fail closed on invalid state. Without an external checkpoint or independently retained history, deletion of a valid suffix is not in general detectable. Privileged actors who hold the keys are not adversarially isolated. The journal is not an externally anchored transparency service.

`transport_gate.Server` listens on local loopback; `Client` signs request and verifies response under distinct domain strings and challenge. The protocol is authenticated, **not encrypted**. Do not expose it on an external network or tunnel it as an unreviewed service. It performs bounded parsing, operation deadlines and actor checks. The tested scenario is actual local TCP and separate processes using synthetic content.

`client.events(cursor, limit)` retains its original full-history semantics. Optional `client.feed(cursor=None, limit=100)` selects only the actor's own records, addressed offers, linked receipt/disposition/verdicts, and run-level results; verifier views are full. Its opaque cursor binds the manifest, actor and ordered prefix. Pass the returned cursor back, retain it securely, and investigate a rejection instead of skipping forward. This is an optimization for relevant traffic under the existing observer trust model, **not an access-control retrofit**. A worker possessing an authorized full-history reader or direct database access may see other records. A feed page is not a receipt or a complete audit.

A shared-workspace fallback can use the same signed journal through one trusted writer and actual polling if loopback is not available. Do not call that remote transport. For local durable ledger/competition database backup, use coherent SQLite backup procedures, not an ad hoc copy of a live main database file with its WAL omitted.

See [certified workflow](../../skills/swarm-signal/references/certified-workflow.md) and [transport tests](../../skills/swarm-signal/scripts/test_transport_gate.py).

## 5. Evidence and scope

Separate four questions:

1. **What was observed?** Record an exact method, conditions, artifact version, reproducible observation, evidence SHA-256 and confidence state. Unreproduced observations are hypotheses.
2. **Who was permitted to receive it?** Use a separately trusted, host-pinned evidence scope and explicit authorized recipients. Scope is not inferred from importance or a worker's claim.
3. **What was really received and processed?** Preserve signed receipt, artifact-bound disposition and independent verdict per addressed recipient. Route intentions and notifications do not count.
4. **Was the evidence true or useful?** Independently reproduce the artifact or experiment. Distinguish independently found duplicates from adoption; don't award causality for merely receiving a fact.

The optional [scope gate](../../skills/swarm-signal/scripts/evidence_scope_gate.py) supports `PUBLIC` (registered actors in this run, **not** Internet publication), `RECIPIENT_LIMITED` (declared recipients/owner and verifier audit audience), and `AUDIT_ONLY` (verifiers). It binds manifest, owner, evidence digest and normalized scope digest. The host must pin the expected normalized digest independently of the requester, authenticate the identity, and provide the actual bytes. A missing pin, evidence mismatch, unregistered request or scope conflict cannot grant read/delivery eligibility. A mandatory label does not widen the scope; escalate a conflict through an authorized operator.

The [failure-card audit](../../skills/swarm-signal/scripts/failure_link_audit.py) binds evidence records to signed offer/recipient obligations. `recipient_eligibility.review_recipient(...)` selects the matching signed link and performs the local scope preflight. `recipient_batch.review_batch(data, keys, queries)` is an opt-in optimization for a trusted host with one caller-provided **immutable** signed snapshot. Pass a list of at most 1,000 five-item tuples/lists: offer ID, independently authenticated recipient, separately trusted scope, pinned scope SHA-256, evidence bytes encoded as hex. It audits the complete snapshot once (even for zero queries), indexes exact links, and still checks each recipient's owner, scope, pin and payload individually. Results preserve order and duplicate queries. New snapshot or key set requires a new audit; never cache an old result as permission.

A passing preflight is intentionally named `READ_PREFLIGHT_PASSED_UNVERIFIED`; otherwise `UNKNOWN`. It does not attest identity, actual read or receipt, automatically stop exploration, authorize broadcast, or award causal credit. The operator should return only the appropriate per-recipient result, not share the batch inputs, other results, keys or signed audit history. See [recipient-batch contract](../../skills/swarm-signal/references/recipient-batch.md).

### Failure exchange and corrections

The optional [failure-exchange prototype](../../tools/failure-exchange/README.md) is a trusted in-memory advisor, not the authoritative journal. Its signed route binds exact run, manifest hash, recipient, scope digest, committed offer ID and payload digest (synthetic mode is explicitly different). Report, witness and receipt signatures have separate domains and distinct effective keys. A correction must be independently witnessed, signed by the original producer, increment revision, refer to an active prior identity and preserve exact scope. Former recipients require correction; new recipients without history may surface a warning but must withhold advice until prior evidence is obtained. The central role must not supply its full verification-key bundle to ordinary workers.

Deduplicate identical evidence; conflicting observations remain visible even if unpopular. Avoid only the exact failed repeat with independently signed reproduction and matching method, conditions and version. Never invalidate an entire worker, class of hypotheses or separate task because one exact case failed.

## 6. Planning, priority, stopping and contribution

The optional `priority_delivery.plan` accepts authenticated route wires with an arrival and inclusive deadline in declared local ticks, capacity and optional horizon. It bounds inputs to 10,000 rows and total wire input to 32 MiB, rejects mixed contexts and conflicting duplicate routes, deduplicates exact variants only, and returns scheduled and explicit pending metadata with unknown receipt state. It does no I/O, records no delivery and grants no stop authority. [Validation guard](../../tools/failure-exchange/deadline_plan_guard.py) independently checks returned slot constraints; an experimental scheduler receives only metadata, not wires or keys.

- `legacy` (default): mandatory warnings first, then earliest deadline, age and stable digest.
- `warning_deadline_fast` (opt-in): prioritizes still-feasible warnings by deadline; overdue warnings are retained and all mandatory warnings remain ahead of ordinary rows.
- `deadline_experimental` (opt-in, **offline comparison only**): lexicographically prioritizes counts of on-time warnings, then ordinary rows, then lower warning and ordinary lateness. It may place ordinary rows ahead of overdue warnings; this is not authorized as an operational warning policy. No universal optimality is claimed for its bounded large-block heuristic.

A local competition can select one independently validated winner and block new logical work when its fixed acceptance threshold is reached. This does **not** prove the actual agent stopped. The host must observe its own native cancellation/termination acknowledgment, preserve late results and usage, and avoid duplicate execution if state is unknown. [ProcessSupervisor](../../skills/swarm-signal/scripts/process_supervisor.py) monitors only explicitly launched owned direct local child processes; it is not an AI launcher, descendant process controller or sandbox. It accepts explicit argv without shell interpretation, but that does not make untrusted executables safe.

Evidence-based additive evaluation is not capped at a fictional 100 points. Hard safety/acceptance checks remain mandatory and distinct from score. Predefine the objective and comparator; independently verified, adopted improvements earn credit, not self-reports, idle time, duplicated facts or raw number of agents. The skill recommends concentrating at least five completed independent improvement loops or an hour of actual work on the highest-leverage stage of a substantial optimization, subject to the user's deadline/budget and stop conditions. It is not a reason to extend a trivial task. See [evaluation policy](../../skills/swarm-signal/references/evaluation-policy.md).

## 7. Scale, overhead and what the evidence means

Diverse AI exploration is costly as well as valuable. More workers can increase total compute and chance of discovery; allocating a fixed budget across too many workers can reduce depth. The three necessary comparisons are a strong single agent, independent Best-of-N, and the same number/conditions of explorers with targeted evidence sharing. An efficient transport does not prove better model results.

| Result | What was actually measured | What is not established |
|---|---|---|
| 1,000 logical lanes | Single-process synthetic event demo and separate local projection/SQLite tests | 1,000 simultaneously running AI agents |
| Optional recipient batch | Actual local Python computation on a synthetic 100-recipient fixture, 202 queries; median 5.885225546 s repeated original full audits vs 0.052289204 s selected batch; exact output parity. Separate 1,000-query stress: ~0.727 s optimized single-scan vs ~0.135 s selected batch | Inference speed/cost, end-to-end reads, provider access, actual 100 AI agents, causal sharing benefit |
| Warning scheduling | Frozen synthetic 236-case workload: legacy 11,766 → 15,583 planned timely warnings using warning-fast variant; timely ordinary 8,528 unchanged. Candidate program quality and timing tests, not actual notification delivery | Network SLA, universally better lateness, provider runtime/cost |
| Scoped feed | Local real TCP application framing on synthetic 20-actor comparisons: 762,040 → 107,722 bytes; another fixture 809,175 → 186,968. Full API retained | WAN savings, external service capacity, confidentiality |
| Optional observation pods | 100 simulated actors: root ingress 380,665 → 4,377 serialized bytes; total efficient star comparison 419,157 → 428,159 bytes and wall time increased | Guaranteed whole-system speed or cost reduction |
| Synthetic hard-problem search | Fixed evaluation/compute budget comparisons; some quality gains and repeated failure reductions, some saturation or lost diversity | General LLM success or any universal multiplier |

The actual maintenance trials also used native independent AI candidates to improve real code. The deadline-planner comparison locked 13 candidate implementations across single, independent and sharing arms; all passed 236 hard checks and 172 tiny exact cases. Several arms reached the same best frozen aggregate quality; the selected implementation's local stress time was ~0.658 s vs 3.296 s for one single candidate and 1.036 s for the best-quality independent timing comparator in the final repeated timing run. A specific shared reservation-slack finding changed one candidate's isolated heuristic fixture, but its full causal effect was not established; another shared architectural mechanism preserved quality while worsening timing. These are important negative and neutral results, not evidence of universal swarm superiority.

The final recipient-batch trial compared four native independent implementations plus a strong local comparator; all passed the same 275 common checks and produced equal answers. The selected batch reduced repeated-audit computation. This demonstrates a useful software improvement without proving a benefit from cross-agent communication on that simpler task.

Exact provider model revision, inference tokens, provider cost and equivalent real 20/50/100-agent trial data were not established. Keep hypotheses (future gain through early failure learning, diverse exploration, efficient routing) distinct from observations (measured timings, tested semantics, actual limited maintenance trials). Use the [hard-problem evidence summary](../hard-problem-scaling-evidence.md), [release evidence](../RELEASE-EVIDENCE.md), [changelog](../../CHANGELOG.md), and [scale benchmark instructions](../../tools/scale-bench/README.md) for historical and reproducible evidence scopes. No benchmark here establishes production readiness, user adoption or live 1,000-agent capability.

## 8. Version, compatibility and integrity

- Product v1.0.0 is a documentation/product baseline on private source, not an installed public release. The inherited plugin metadata stays 10.0.0; original v1.5.9 behavior remains the historical baseline for compatible paths. An earlier certificate or source archive cannot certify a changed artifact.
- Default implementation uses Python and its standard library; local tests were measured on Linux/POSIX Python 3.12. Some Python type syntax requires 3.10 or newer. The independently tested native Rust route and preflight paths target Linux x86_64; macOS/Windows and other real hosts are not generally verified. No new Rust toolchain is required for Python-default operation. The optional Rust preflight wrapper in this baseline still embeds an earlier 63-file source pin, whereas the final recipient-batch package records 147 script entries. The final package's script-manifest SHA-256 is `28cc9d5b7d5c13e01286dfaad774570d200634f2c505a93c47829a0bc7c7b850`; the wrapper embeds `e2a5767bf8f714412a0ab57587d69c3d6dae07450f3daf3cc53106d87873619f`. The current wrapper must fail closed at that mismatch; it is **not** a verified preflight for the complete new snapshot. Do not bypass the mismatch or regenerate only a hash. It requires a separately reviewed manifest/constant update and independent tests of the exact new source before reporting it usable.
- The optional native projection retains exact Python fallback on unsupported conditions or errors. Its build manifest/hash checks are local integrity checks, not code signing or attestation. The receipt registry accepts 2–100 workers; the separate auth/certification manifest groups allow up to 10,000 names subject to bounded history. These are limits, not recommended cloud concurrency.
- Old `events()` and single-query recipient APIs are retained; the scoped feed and batch query API are additive. Do not change routing, database schema, existing permissions or mandatory warnings merely to enable a new optimization. Test and back up any existing database before an actual migration; not all historical prototype schemas share downgrade compatibility.
- The frozen verified source-only ZIP for this baseline had SHA-256 `2a7195195781d5d63eda80d56760a4dff36fdc95bd517c7c0c8aa43a5bc5c28c`, 557 primary tests, 47 extracted smoke tests, and 39 failure-exchange tests passing. These are test sets with different scopes; they are not the number of independent real agent trials. The archive hash identifies the exact archive, not this subsequently documented tree. Historical package manifests describe their own frozen inputs; do not treat an old manifest as attestation of added documentation.
- The deterministic [release evidence](../RELEASE-EVIDENCE.md) validates a reviewed allowlist with exact source paths, lengths and digests. Rebuild and independently verify a new source package if authorized; no license selection, release or installation follows from a successful integrity check.

## 9. Future architecture questions

The intended long-term design can include durable remote event brokers, external artifact stores, backpressure, independent credential custody, verifiable cross-host failure and cancellation, and real model/time/cost comparisons at wider scales. Those are separate engineering and authorization problems. A local HMAC journal, a simulated logical actor, a declared host capability, or a Rust projection benchmark is not evidence that any of these are implemented in production.

Start with a difficult task where several approaches have a genuine reason to differ. Evaluate the smallest useful swarm against the alternatives. Increase breadth only when the measured quality, reliability, or saved repetition justifies the resources. The goal is to solve the problem, not maximize the swarm size.

Next: [AI integration and local reproducibility](AI-INTEGRATION.md).
