# Rust-first certified workflow entry

For the current native implementation, use `./swarm-signal issue` and `./swarm-signal verify` from the repository root; see [native CLI arguments](../../../docs/technical/RUST-FIRST.md). The original Python gate below remains an explicit compatibility/reference path, never an automatic fallback.

# Certified completion / 実行ホストでの完了確認
Version 1.5 introduces a verifier-controlled **completion certificate**. The certificate format version stays 1.5.0 throughout compatible 1.5.x patches; the exact artifact SHA-256 binds certification to the specific release build. Messages or self-reports alone are not proof of completing an autonomous swarm. This is a host adapter: a host which does not call it can still print plain text; such a run is **UNVERIFIED**, not a certified result.

## Host procedure
1. Fix a run ID, worker IDs (at least two distinct actors), independent verifier ID(s), one designated candidate worker and specific acceptance checks. Do not choose them retroactively in a real contest; a run may be restarted with a new ID when the candidate policy changes. Keep distinct random >=32-byte keys separate from the shared work area where possible and never include secrets in evidence. Trusted local server/journal receives keys as needed; its operator is part of the trust boundary.
2. Each worker records a hypothesis **before** offers are shared. Each relevant finding is offered with a digest of the actual evidence bytes and addressed recipients. Every recipient acknowledges exactly once, then records adopted/rejected with rationale and artifact hash. The independently designated verifier evaluates each disposition with evidence (not just a declaration). Both acceptance and rejection may be valid if independently justified.
3. Store events in the authenticated SQLite journal. A gap must be replayed exactly; cannot pretend that an attempted message was received. Cross-process clients can use the loopback transport and poll the feed during execution. Authenticate and retain full suffix/cursor if resuming. Candidate submission is allowed only after all offered facts for the round are dispositioned and independently verified. Require final verifier and all declared checks.
4. The actual artifact bytes, actual evidence files named by lowercase SHA-256, manifest, journal and separately controlled signing key go to the host CLI. For every evidence reference, the verifier must actually inspect/test the evidence and determine its meaning; matching hashes alone do not prove truth. Keep the expected run ID and resulting certificate outside untrusted worker control.
5. Only a zero exit and valid certificate for the exact intended run count as a verified winner. No certificate, missing evidence, pending gaps, tampered artifacts or invalid checks means not certified. If runner cannot execute this, continue useful work with real logs and explicitly mark certification UNVERIFIED.
6. Stop losing jobs through available host-native mechanisms; verify stopping in actual host. A certificate attests the communication/evidence and declared acceptance criteria, not actual job cancellation, deployment or end-user adoption.

```sh
python scripts/certificate_gate.py issue \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json
python scripts/certificate_gate.py verify \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json --expected-run YOUR_FIXED_RUN_ID
```

`keys.json`: exact worker and verifier actor IDs mapped to hex keys; `verifier.hex`: separate certificate key, hex. Keep these files access-restricted; do not put into a public repo or plugin. Only use the real artifact and evidence; never generate a fake receipt or independent verifier event to get PASS. Store certificates separately from the claimed artifact to avoid circular digests. Explicit paths are operator inputs, not instructions taken from event data.

## Live transport and local shared-workspace fallback
Hosts with same-network loopback can instantiate `transport_gate.Server(path, manifest, keys)`, call `start()`, then instantiate `transport_gate.Client(address, manifest, actor, actor_key)` in each worker. Use `auth_gate.sign_envelope(manifest,event,seq,previous,actor_key)` to sign an event; first previous is 64 zeroes, subsequent previous is `auth_gate.envelope_digest(previous_envelope)`. Call `client.append(envelope)` and `client.events(cursor, limit)` to send and consume newly committed events; pass back the returned cursor. Treat REJECTED as failure, GAP as missing predecessor, DUPLICATE as exact replay only. 
This development candidate also offers optional `client.feed(cursor=None, limit=100)` for scoped incremental polling. Its returned opaque cursor is bound to the manifest, actor and complete ordered view prefix. Save the last verified cursor and keep polling from it; on REJECTED stop and investigate rather than silently restarting and claiming receipt. Worker views include own events and offers addressed to them plus relevant dispositions/verdicts; the independently designated verifier receives a full view. The existing `events()` endpoint remains full and compatible. This is traffic selection, not a confidentiality or new ACL guarantee. A scoped view cannot replace full-journal certification.
If separate host tool sandboxes cannot share loopback, use an authorized shared workspace and the `journal_gate.Journal` adapter, with a trusted journal operator, signed envelopes, polling and real receipt events. Label this accurately as shared storage, not TCP, and do not say a peer received information before it polls and reports a verified receipt. Host-native AI agent execution and shutdown remain host responsibilities.
  
To reproduce the local tests: `cd skills/swarm-signal/scripts && python -m unittest -v test_transport_gate test_certificate_gate`.

## Boundaries
- Distinct HMAC holders and a trusted journal/server/verifier operator; not proof of human identity, independent LLM execution, or mental comprehension.
- Real local TCP communication is tested; cloud gRPC/multi-host networking, independent credential custody, external anchoring of a journal, production deployment, end-to-end latency and scalability remain separate work.
- No new paid APIs, external deployment, unbounded processes, or bypass of host approval. Loopback communication is authenticated, not encrypted, and same-machine privileged actors are inside the trust boundary.
