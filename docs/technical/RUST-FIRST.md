# Rust-first v1.1.1 technical and installation guide

On Linux x86_64, 571 Python tests passed. Apple Silicon received a cross-target check only. Native Mac results below are from v1.1.0. `LOCAL_DIAGNOSIS_ONLY`

[English README](../../README.md) · [日本語](../ja/TECHNICAL.md) · [한국어](../ko/TECHNICAL.md) · [简体中文](../zh-CN/TECHNICAL.md) · [繁體中文](../zh-TW/TECHNICAL.md)

![Native workflow](../../assets/runtime-flow-en.svg)

## 1. What is running?

The command `./swarm-signal` invokes the native Rust executable directly for the coordination core. The implementation covers the deterministic demo, unsigned/general receipt and routing ledger, canonical JSON and HMAC primitives, authenticated durable journal, scoped page/feed, completion audit, local client/server, and file certificate issuance/verification. The workflow skill and Python planning, evidence analysis and host integration helpers remain compatible and are not claimed to be fully ported. Python's original gate implementation is retained for reference and explicit compatibility use.

The native core stores local SQLite data with WAL and FULL synchronization, uses per-actor HMAC chains plus global commit proof for authenticated journals, and validates manifest/key proofs, stored types, path and schema. Signed transport binds request and response to the run manifest, actor, and one random connection challenge. It listens on loopback, admits up to eight worker connections, and has an absolute request deadline. Local shared-key identity is not a distributed public identity or proof that evidence is truthful. Scope and recipient filtering do not grant disclosure permission.

## 2. Install and verify

### Binary package

Extract the native distribution for your platform. From its root:

```sh
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

Linux x86_64: the launcher pins SHA-256 of the shipped executable and requires the host system SQLite and OpenSSL libcrypto. A binary with a wrong digest is refused. Apple Silicon macOS: the native source build and actual root launcher were independently verified; use a source build unless an independently verified matching binary package is available. No external models, network API or credentials are needed for the demo.

### Source checkout

Requirements: existing Rust/Cargo (tested 1.101.0), Linux SQLite/OpenSSL development/linker libraries or Apple Silicon macOS with Xcode command-line SDK/system SQLite and crypto. Python 3.10+ is required only for the compatibility helpers; Python 3.13 was used for independent test oracles. Use approved installation channels, not a shell script downloaded from an unknown source.

```sh
./swarm-signal build
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

Cargo builds the lockfile-pinned native crate. Set `SWARM_SIGNAL_LOCAL_BUILD=1` to prefer the locally compiled executable when both it and a bundled Linux binary exist. The locally built file is trusted local compilation output, not independently signed. The launcher reports the v1.1.1 product version, real backend and origin. The unchanged internal native engine identifies itself as swarm-native-ledger-research 0.1.0; its historical direct-binary version label is not the product version. Use the root launcher for the public version and validated identity. It fails closed instead of silently falling back to Python. No supported Windows or Intel Mac binary is established.

## 3. CLI reference

| Command | Runtime | Contract |
|---|---|---|
| `doctor`, `--version` | Rust executable identity | Executable exists and runs; not a full security certification |
| `demo --lanes N` | Rust | Deterministic offline synthetic fixture, 1–10000 logical lanes |
| `ledger DB_PATH` | Rust | JSON-lines input/output for local ledger, journal, auth and completion requests |
| `serve DB MANIFEST_JSON BASE64_KEYS_JSON` | Rust | Loopback authenticated transport; prints READY with port; stop line or EOF to stop |
| `client MANIFEST_JSON ACTOR_KEY_JSON ACTOR PORT` | Rust | One actor's authenticated local client; JSON-line requests/responses |
| `issue …`, `verify …` | Rust | Exact authenticated journal, artifact, evidence and independent verifier key |
| `legacy demo …` | Python | Explicit reference illustration only |

A harmless canonical JSON smoke request:

```sh
printf '%s\n' '{"op":"auth_canonical","value":{"b":2,"a":1}}' | ./swarm-signal ledger ':memory:'
```

General receipt-ledger operations (`open`, `hypothesis`, `offer`, `pull`, `adopt`, `verify_adoption`, `report`, `close`) and authenticated journal operations use distinct schemas. Do not reuse a database file across these two modes. The latter uses `journal_open`, `journal_append`, `journal_events`, `journal_page`, `journal_feed`, `journal_audit`, and `journal_close`. See the [event-layer contract](../../skills/swarm-signal/references/event-layer.md) and the exact synthetic [native journal tests](../../tools/native-ledger-rust/tests/journal_parity.py).

### Authenticated local transport

An authorized operator prepares a manifest JSON and distinct random actor keys (base64 strings in the server keys object; each actor's client key file is a JSON base64 string). Keep actual keys outside the repository and give each actor only its own key. The trusted local operator holds the full key set, and the verifier key remains independently held. Do not put secrets in prompts or use example keys in actual work.

Start the native server in the foreground:

```sh
./swarm-signal serve journal.db manifest.json actor-keys-base64.json
```

It prints a JSON READY message with a loopback port. From another authorized local process, use the actual port:

```sh
./swarm-signal client manifest.json actor-key-base64.json A PORT
```

Requests are JSON lines: `{"op":"events","cursor":0,"limit":10}`, `{"op":"feed","cursor":null,"limit":10}`, or `{"op":"append","envelope":SIGNED_ENVELOPE}`. Actor-scoped feed cursors must be kept exactly; a different actor cannot reuse them. See [the synthetic end-to-end test](../../tools/native-ledger-rust/tests/public_cli_smoke.py) for reproducible signed fixtures and an actual local Rust server/client, and [the existing Python interoperability test](../../tools/native-ledger-rust/tests/transport_parity.py). The original Python Client is interoperable; it is not the default launcher backend.

A disconnected or unauthenticated response is UNKNOWN, not an authenticated rejection or proof no write occurred. After a timeout, inspect journal state and retry only the exact idempotent signed envelope after reconciliation; do not generate a new event to compensate automatically. The lock-deadline test verifies that a write blocked by SQLite does not commit late in that controlled fixture. Keep a recoverable, authorized copy of the journal and keys. Do not silently migrate or overwrite an existing database.

### Completion certificate

The independent verifier inspects the actual artifact and evidence bytes, not just hashes. The certificate file CLI uses a manifest, hex-encoded actor key JSON, independent verifier hex key file, artifact file, and evidence directory containing files named by their exact SHA-256. Issue to a **new** output file; existing files and aliases fail closed.

```sh
./swarm-signal issue --journal journal.db --manifest manifest.json \
  --keys actor-keys-hex.json --verifier-key verifier-hex.key \
  --artifact artifact.bin --evidence-dir evidence --certificate certificate.json

./swarm-signal verify --journal journal.db --manifest manifest.json \
  --keys actor-keys-hex.json --verifier-key verifier-hex.key \
  --artifact artifact.bin --evidence-dir evidence --certificate certificate.json \
  --expected-run RUN_ID
```

Only a passing verification for the intended actual run, exact artifact and inspected evidence is eligible for CERTIFIED. A useful but unverified run remains UNVERIFIED. A certificate does not mean deployment, user adoption, provider cost, real identity or host shutdown are established.

## 4. Actual end-to-end test

With Python 3.10+ for the synthetic reference fixture, run:

```sh
python3 -B tools/native-ledger-rust/tests/public_cli_smoke.py
```

This tests the actual new launcher, not an alternate hidden entry: doctor and version, demo, native server/client signed envelope replay/foreign cursor rejection, persistent reopen/audit, independent Python certificate-byte oracle, modified evidence rejection, missing or altered executable fail-closed. It generates only dummy keys and temporary files. The existing 557-tests Python helper suite can be run with `cd skills/swarm-signal/scripts && python3 -B -m unittest discover -q`.

For native oracle suites in a source checkout, build first, then set `SWARM_REFERENCE_ROOT="$PWD/skills/swarm-signal/scripts"` and invoke the scripts in `tools/native-ledger-rust/tests`. The Linux generic performance/parity harness requires matching system SQLite 3.46.1; macOS has separate core interoperability evidence. Tests may create temporary databases and loopback sockets; never feed production keys or data.

## 5. Performance, compatibility and security limits

The default native worker selection stays FIFO-like. Setting `SWARM_RESEARCH_IDLE=recent` explicitly opts into the measured research candidate's most-recent-ready worker reuse. It does not change worker count, authentication, cache bounds, path/schema/version validation, or deadline. `SWARM_RESEARCH_PROFILE=1` emits aggregate nested counter/timer data on shutdown; no event bodies, actors or keys are logged.

In one fixed synthetic sequential localhost 100-actor workload the optional recent mode reduced authenticated snapshot rebuilds median 8→1 and scope recomputations 200→100. Independent confirmation (12 paired trials) observed median paired read speedup 1.89× and total 1.55×. Server CPU/RSS improved in that fixture. Shared-host scheduling differed, concurrent mixed throughput was not established, and those measurements are neither universal performance guarantees nor real model inference. See [release evidence](../RELEASE-EVIDENCE.md).

The software is an authenticated local coordination layer and workflow, not a remote federation, TLS server, identity provider, automatic host orchestration service or permission expansion. Do not expose its loopback transport to the internet. Not all legacy Python analysis tools are Rust-native. Keep actual logs, data, keys and artifacts private; only share authorized evidence. Enforce organizational and human checks outside the protocol.
