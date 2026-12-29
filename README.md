# Swarm Signal — Rust-first v1.1.1

**Let AIs explore different paths. Make every useful failure count.**

[English](README.md) · [日本語](docs/ja/README.md) · [한국어](docs/ko/README.md) · [简体中文](docs/zh-CN/README.md) · [繁體中文（台灣）](docs/zh-TW/README.md)

![Independent exploration, selective evidence sharing, independent verification and a usable result](assets/swarm-overview-en.svg)

[Detailed workflow diagram](assets/runtime-flow-en.svg) · [Technical guide](docs/technical/RUST-FIRST.md) · [AI integration](docs/technical/AI-INTEGRATION.md)

**v1.1.1**　AGY added a read-only audit of resume history and reported budgets. Gemini Web added a handoff guard that rejects ambiguous inputs. Youray integrated and tested both contributions. On Linux x86_64, 571 Python tests passed. Apple Silicon received a cross-target check only. Native Mac results below are from v1.1.0. `LOCAL_DIAGNOSIS_ONLY`

## Try it now

Swarm Signal is a local coordination protocol and an AI workflow skill. If four AIs explore independent approaches and three fail, the discoveries of those three may still help the fourth succeed. Send only useful evidence, record actual receipt and adoption, and select a solution through independent tests.

### Run the Rust engine

From the extracted Linux x86_64 distribution:

```sh
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

The doctor must report `backend=rust`. The demo is an offline logical-lane simulation, not four real AI agents. No model API key, agent host or network connection is needed for it.

From source (Linux x86_64 or Apple Silicon macOS with the required Rust toolchain and system libraries):

```sh
git clone https://github.com/furoku/swarm-signal-rust.git
cd swarm-signal-rust
./swarm-signal build
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

The source build uses Cargo.lock and existing compiler/system libraries. On Linux the native binary needs the host's SQLite and OpenSSL libcrypto; macOS uses Apple system crypto and SQLite. Windows and Intel macOS are not verified. See the [installation and actual CLI reference](docs/technical/RUST-FIRST.md). If an executable is unavailable or corrupt, the launcher fails closed; it **never** silently switches to Python. The explicit `./swarm-signal legacy demo --lanes 4` remains for comparison.

### Ask an AI to use the skill

Give your existing authorized agent host access to the source tree and [SKILL.md](skills/swarm-signal/SKILL.md). Register the skill if your host supports it. Copy this prompt:

```text
Use Swarm Signal. Read skills/swarm-signal/SKILL.md.

Task: [state the difficult problem and the usable result].

Define independent acceptance criteria, budget and deadline before work.
Compare a strong single agent, independent Best-of-N and Swarm under
the same conditions when practical. Start up to four independent lanes
only if this host permits it. Record hypotheses before sharing. Send
new, scoped, reproducible evidence promptly; record real receipts and
evidence-backed changes. Keep unusual approaches alive until evidence
rules them out. Have an independent verifier test the actual artifact.

Choose the first independently passing solution for a fixed goal;
for optimization, concentrate evidence-based additive improvement on the
most effective stage (at least five distinct completed loops or one hour
unless the authorized budget/stop condition intervenes).
Report usable output, proof, measured quality/time/cost and unknowns.
Use the Rust-first CLI for the local authenticated journal/verification.
Do not fake real agents, verified delivery, certification or deployment.
```

No new agent execution permissions or model API service are supplied. A host has to support and authorize real agent execution. Use permissions and actual budget as fixed gates.

## Rust-first changes introduced in v1.1.0

| | Previous Python-centered product | Rust-first v1.1.0 |
|---|---|---|
| First-run demo | Python | Native Rust |
| Receipt/routing ledger | Python | Native Rust NDJSON ledger |
| HMAC, authentication, durable journal, scoped page/feed | Python | Native Rust |
| Local transport client/server | Python | Native Rust, 8 admitted workers |
| File certificate issuance and verification | Python | Native Rust |
| Skill, agent host integration, planning/evaluation helpers | Existing workflow and Python utilities | Preserved; not all helpers are ported |
| Experimental read locality | No opt-in native worker selection | Default FIFO-like selection; explicit recent-idle research mode |

For authenticated local operations, use `./swarm-signal ledger DB`, `serve`, `client`, `issue`, and `verify`. These execute the same native engine, not a simulated Python adapter. The [technical guide](docs/technical/RUST-FIRST.md) details exact arguments and formats. The package has no agent-spawning MCP server and does not deploy a cloud service.

## Why this approach?

- Independent exploration comes before consensus.
- Failure cards contain reproducible observations, not unsupported conclusions.
- Evidence travels only to relevant recipients, with real receipts and corrections.
- A signed event proves integrity in a local key context, not that its claim is true.
- Independent checks of the actual artifact are required; no score overrides failed safety or regression tests.
- An unlimited additive score rewards distinct, adopted, independently verified improvements, not busywork.

Example: a browser extension slows down on a large document. One lane investigates rendering, another allocation, another data fetches, and another a different implementation. Reproducible evidence of a memory spike reaches only affected lanes. The verifier tests the actual candidate under the same performance and regression criteria. Useful non-winning findings are retained.

## Evidence and limitations

**Scope of real-agent testing.** So far, we have tested four real AI agents in our own Codex environment using a separate private development build. We have not verified real-agent runs on other hosts or at larger scales. The public v1.1.0 results below cover Rust engine tests and a synthetic workload simulating 100 actors.

The Linux release entry (same verified native engine as the release-candidate tests) was exercised end-to-end: native client/server with signed events, scoped feed/cursor, durable reopen/audit, exact certificate comparison with the Python oracle, evidence tamper rejection and fail-closed binary checks. The existing Python helper suite passed 557 tests. Native parity and adversarial suites passed on Linux x86_64 with SQLite 3.46.1; Apple Silicon macOS native build, public launcher and all eight grouped end-to-end checks also passed; portable metadata mutation tests passed 8/8 after accounting for SQLite type coercion.

In a separate fixed sequential **synthetic** 100-actor loopback comparison, optional recent-idle mode reduced median authenticated snapshot rebuilds from 8 to 1. The median within-pair read speedup was 1.89× (10/12 pairs), and the total speedup was 1.55×. CPU/RSS and guest scheduling varied. Mixed concurrent throughput and live 100/1,000 AI agents were not established. The optional mode is not the default.

The [research comparison](docs/hard-problem-scaling-evidence.md) explains both gains and cases where more exploration or communication does not help. These are not provider inference-speed, quality, cost or production guarantees.

## Learn more

- [Native technical guide](docs/technical/RUST-FIRST.md)
- [Architecture and earlier Python compatibility details](docs/technical/architecture.md)
- [AI integration](docs/technical/AI-INTEGRATION.md)
- [Skill](skills/swarm-signal/SKILL.md)
- [Certified completion workflow](skills/swarm-signal/references/certified-workflow.md)
- [Selective sharing](skills/swarm-signal/references/selective-sharing.md)
- [Evaluation policy](skills/swarm-signal/references/evaluation-policy.md)
- [Release verification evidence](docs/RELEASE-EVIDENCE.md)
- [MIT license](LICENSE) · [Third-party notices](THIRD-PARTY-NOTICES.md)

**A usable result is the goal, not more agents or more activity.**
