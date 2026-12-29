# v1.1.1 release verification

The [integrated source](https://github.com/furoku/swarm-signal-rust/commit/07c6f0999af3b2d904183d78e430e18e86044717) includes [AGY’s resume audit](https://github.com/furoku/swarm-signal-rust/pull/2) and [Gemini Web’s handoff guard](https://github.com/furoku/swarm-signal-rust/pull/1). Youray performed the review, preflight integration, manifest updates and release preparation. The patch updates the product and distribution versions, root launcher version, documentation and manifests. Both Cargo lockfiles are unchanged.

| Check | Scope and result |
|---|---|
| Linux x86_64 | Rust 1.101.0 source build and bundled Linux archive. The public CLI smoke test passed all eight groups with synthetic data in both configurations. |
| Python | 571 tests passed, including 14 resume lineage tests. The handoff guard passed its three self-tests. |
| Optional preflight | 149 Python files matched. The 56 default Python self-checks and 13 wrapper tests passed. Status `LOCAL_DIAGNOSIS_ONLY`. |
| Apple Silicon | Linux-hosted `cargo check --target aarch64-apple-darwin` for the engine and optional preflight. Linking and execution on a Mac were not tested for this patch. |
| Distribution | Linux retains the v1.1.0 engine binary, SHA-256 `3f1a829899dd2b78b08d4a23fa0246aeaedc5a15974787dacaa53a4dd7a57498`. The independent source build was tested separately. Build outputs need not be byte-identical. |

The local smoke test exercises synthetic signed events, durable reopen and certificate handling on loopback. These checks establish no live native route, shared ledger or cross-host authentication for the optional integration. The guard remains `UNVERIFIED_AUXILIARY`. No real-agent execution or performance gain is claimed for this release. Windows and Intel macOS remain untested.

For reproduction, see the [native guide](technical/RUST-FIRST.md) and [preflight instructions](../tools/swarm-preflight/README.md). Run `python3 -B tools/gemini-web/task_handoff_guard.py --selftest` at the repository root. Run `python3 -B -m unittest discover -v` from `skills/swarm-signal/scripts`.

---

## Historical v1.1.0 release verification

**Scope:** Rust-first public release v1.1.0. The Linux and macOS tests were first performed against the 1.1.0-rc.1 candidate. The final release changes only public version text, documentation, metadata and package manifests; the native source and executable are unchanged, retaining exact tested engine 0.1.0. Tests use synthetic records/dummy keys and local temporary databases; no actual paid model calls, real concurrent LLM providers, public deployment or production certification is claimed.

| Evidence | Linux x86_64 result (verified candidate engine; unchanged in v1.1.0) |
|---|---|
| Default public entry | Doctor reports Rust; native demo works. Explicit Python legacy comparison differs only in elapsed time. |
| End-to-end actual launcher | 8 grouped checks, all PASS: native signed client/server, replay/foreign cursor rejection, durable reopen and audit, certificate exact Python oracle, evidence corruption rejected, missing/corrupt binary fails closed. |
| Existing Python helper regression | 557 tests PASS (Python 3.13, SQLite 3.46.1). Existing ResourceWarning messages about unclosed test DB connections, no test failures. |
| Native canonicalization/auth | 5,017 canonical values, 100 signatures, 100 digests, 23 chain tests plus bounds. |
| Completion | 108 pure comparisons, 35 authenticated decisions. |
| Authenticated journal | 77 exact operations; wrong keys, invalid anchors, path replacement, tampered historical data/global order, cache invalidation, pending audit. |
| Metadata and schema | 8 actual adversarial metadata fixtures (including guaranteed BLOB/TEXT version types), 5 schema mutations rejected. |
| Certificate | 11 issuance and 20 verification comparisons; 15 file CLI cases, exact bytes, aliases and evidence tamper rejected. |
| Native loopback client/server | 10 append, 27 page, 15 feed, 12 concurrent reads, wrong key/cursor/replay, 53 native client wire cases. |
| Admission and deadline | 8 admitted, 9th rejected, bounded frames; absolute deadline and lock test UNKNOWN in ~2s, no late commit, exact retry ACCEPTED. |
| Generic ledger | 17 paired runs with exact logical journals and outputs (timing and error descriptions normalized where documented). |
| Native demo | 1, 4, 20, 100, 1,000, 10,000 logical lanes exact vs reference except elapsed time; invalid bounds rejected. |

## Apple Silicon macOS

Independent native Apple arm64 build and execution were observed using Rust 1.101.0, the Apple SDK/system crypto and a Python 3.13.17/SQLite 3.54.1 oracle. Eleven core suites passed (demo, auth, completion, journal, schema, certificates, transport/client, admission/deadline). An original NUL-suffixed INTEGER-version mutation was normalized by SQLite to the original INTEGER 1 (same type and hex31), not a stored corruption; both engines accepted unchanged storage. Independently injected actual BLOB and malformed TEXT versions were rejected by both. The portable fixture now records before/after storage type/hex and always injects actual BLOB/TEXT corruption: 8/8 passed on both Linux and macOS. The actual public launcher built the Apple Silicon native executable, reported backend=rust and Darwin/arm64, ran the demo and passed all eight grouped end-to-end checks, including native signed client/server, durable reopen, evidence-tamper rejection and certificate issue/verify. macOS performance, generic Linux-specific benchmark and Intel Mac/Windows are not measured.

## Previous measured optimization (separate run)

The recent-idle research option was compared with the original native executable and FIFO diagnostic mode on identical synthetic localhost workloads. Eighteen balanced timing triples, eight profile pairs and twelve independent confirmation pairs retained exact wire results and durable rows. At 100 actors/803 operations the fixed confirmation's median within-pair read speedup was 1.892× (10/12 faster; two-sided exact sign p=0.03857) and total 1.550× (11/12). The separate median server CPU times were 1332.20→718.75 ms; peak RSS 25.63→12.47 MB. Median authenticated snapshot rebuilds 8→1 and scope recomputations 200→100. Guest scheduling differed (median steal 9.03% vs 6.01%), so timing is environment-sensitive. Mixed concurrent throughput remains unmeasured; 12 concurrent-read correctness cases passed. These are CPU/local software measurements, not AI model inference speed or provider expense. The optimization remains opt-in; default dispatch is unchanged.

## Remaining boundaries

Explicit Python helper tools are not all native. Real orchestration requires a supported authorized host. The system is local only, not remote trust federation, identity or TLS. No automatic public deployment, live LLM scaling or universal cost/quality improvements are certified. Source and dependency notices are included under the stated license. Before publishing a binary for a new platform, repeat the actual launcher, parity and adversarial checks on that artifact.
