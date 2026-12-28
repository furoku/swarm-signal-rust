# Swarm Signal 8.0 independent candidate D: hierarchical observation pods

**Status: synthetic prototype / UNVERIFIED.** No real LLMs, network transport,
host cancellation, persistent journal integration, or certificate_gate execution
were attempted here. Existing authenticated exact recipient routing, immutable
journal, and independent acceptance/certification remain authoritative. The
prototype is a read-only optimization design for an overloaded root observer;
it is not an alternative authorization or completion system.

## Intended use

- Partition independent workers into small pods for *observation*, not for
  selecting or pruning exploration. A lane with a low score is still eligible.
- Retain each event and its original evidence at the pod, commit canonical event
  hashes to a rolling archive head. Summaries carry counts and one nonbinding
  best-candidate hint. A verifier can request any full archived event by ID.
- Route warnings, dissent and reusable failures promptly. Rare evidence does not
  need a vote; if all 100 agents raise dissent, all 100 events remain visible.
  Do not treat route intents, summary counts, or pod acknowledgments as actual
  receipt, adoption, or independent validation. All raw evidence must remain
  retrievable by the existing authorized journal and full archive.
- The integrated caller should use `authorized_routes.group_authorized_recipients`
  **after** the existing exact authorized recipient set is computed. It batches
  actor IDs by pod without widening the set. It does not provide ACLs.
- Stop only on host-validated independent acceptance for the exact candidate,
  evidence hash and current snapshot, or host-authorized explicit controller
  stop. Local callback tests simulate these decisions, and cannot certify them.

## Fixed synthetic benchmark

Same deterministic outcomes at 4/20/50/100 workers, 3 observations per worker
plus one rare dissent. All sizes use pod size 8. Full raw evidence remains
available and global projection digest is equal on the two architectures.
The two mandatory facts are delivered to the same lane set. Bytes are actual
UTF-8 canonical JSON serialization only (not packet/TLS/network statistics).
CSV/CLI timings are wall-clock local Python 9-run median, not an agent
latency or an end-to-end distributed network benchmark; synthetic run and
hardware scheduling variation are significant. Memory uses tracemalloc in
one process with full archive retained until root observation completes.

| workers | pods | raw events | top-root ingress: flat -> hier bytes | flat star total -> hier total bytes |
|---:|---:|---:|---:|---:|
|4|1|13|16,414→700|17,569→18,269|
|20|3|61|77,065→1,314|84,437→86,521|
|50|7|151|190,915→2,538|209,957→214,805|
|100|13|301|380,665→4,377|419,157→428,159|

At 100 workers top observer ingress decreases 98.85%; root peak allocation
451,821→21,708 B. **Total serialized traffic increases 2.15% against an
efficient centralized-star baseline.** Full single-process wall time
11.8114→13.4357 ms (slower), retained peak 844,883→842,215 B (negligible).
A naive full-broadcast comparator is included in benchmark.json only as an
illustrative inferior design, not as an existing Swarm Signal baseline.

**Decision:** optional root observer load reduction only if measured root
bandwidth/memory is the bottleneck and downstream evidence retrieval and
pod reliability remain adequate. Keep the current optimized flat route as
default at small scales and where the root is not the bottleneck. Do not
claim whole-system speed or cost improvement. No automatic adoption threshold.

## Reproduction

```sh
cd swarm-10-pod-d
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v
PYTHONDONTWRITEBYTECODE=1 python benchmark_pods.py
```

18 unit tests: 100-lane width, rare dissent, all-dissent saturation, reusable
failure archive, conflicts, unknown/invalid targets, candidate hash/stale/self
verification rejection, archive tamper detection, two simultaneous acceptance
attempts (one winner), no all-failed automatic stop, post-stop late evidence
retention, route-plan exact ring for 4/20/50/100, no authorization widening,
unknown/duplicate fail closed, pod ack not a lane ack.

## Known limitations

- Raw evidence is a frozen UTF-8 string in a local in-memory test archive.
  No crash durability, restart rehydration, auth signatures or actual
  out-of-order/replayed transport proof is demonstrated here.
- Root sees summary commitments, not an independent proof of a remote pod.
  Missing/duplicate summary is rejected in benchmark parser; malicious
  summary tampering must be verified against existing authoritative journal.
- Mandatory notifications are route intentions, not delivered messages.
  Fact classification is supplied by the host or agent; this prototype does not
  discover unlabeled important facts automatically.
- A final verification callback must use existing authenticated acceptance/
  evidence/cert gates; a callback returning True alone in a real deployment
  would be unsafe. Never install this callback into production without mapping
  it to those gates, and do not weaken any mandatory receipt requirements.
