# Swarm preflight — current integrated candidate

Source-only, dependency-free Rust wrapper around the pinned, current Python
candidate. It checks **149 exact top-level Python source files**, including scoped feed,
public failure-card tests and the optional native adapter. It does not implement
or substitute the authenticated journal or certification gate.

From the integrated tree, with an existing Rust compiler and Python 3.10+:

```sh
cd tools/swarm-preflight
cargo build --release --offline --locked
./target/release/swarm-preflight --self-test
python3 -B tests.py
```

The default executable resolves `skills/swarm-signal/scripts` in this exact
adjacent Cargo release layout. For a relocated executable or separate verified
source tree, specify `--scripts PATH`; legacy `--release-scripts PATH` is an
alias. An explicit Python interpreter must be an absolute path, `--python PATH`.
No toolchain installation, dependency download or external service is attempted.

`integrated-scripts.sha256` is the exact current candidate's Python source
manifest; the wrapper checks its independently computed SHA-256 and exact source count
against the embedded constants before reporting success. Unknown, missing,
symlinked or modified Python source fails closed. Bytecode is not source and is
not loaded by the fresh snapshot. `--self-test` runs 56 named Python-default
security/routing/certificate/transport/scoped-feed tests on a newly verified
source snapshot, including actual localhost processes. It rejects any self-test
count other than exactly 56. It does not enable or
verify native acceleration. A failed source copy or test blocks self-test. The OS and explicitly selected
Python interpreter remain trusted prerequisites; these checks are not interpreter
attestation.

Optional native route diagnosis reports an explicitly separate `native_route`
state. It checks `native-source.sha256` against the adjacent optional Rust
sources and build script, then checks the local build manifest and artifact
hashes when present. `local_hashes_match_unloaded` means **local consistency
only**; no binary is loaded or executed by diagnosis. `not_built`,
`unsupported_platform`, `source_missing_or_mismatch`, and
`manifest_or_artifact_mismatch` do not prevent the verified Python-default path.
This is not code signing, ABI execution verification or actual native use.
The optional native runtime requires its separate documented build/opt-in tests.

Read-only existing routed receipt projection (cannot create a missing DB):

```sh
./target/release/swarm-preflight --ledger /path/to/existing.db --worker b --requested 4
```

The count `unreceived` is the accepted receipt ledger's global potential receipt
count, not an assertion that all recipients are route-eligible. `ready` and
`warning` describe the accepted per-worker local route projection. A warning
is retained regardless of tag mismatch when eligible. No message is acknowledged,
sent, replayed or certified by the diagnostic. A missing or unreadable ledger
produces null rather than zero. No raw claims, keys, paths, worker names or
credentials are emitted. SQLite may coordinate via WAL sidecars.

`--observed-slots N` and `--credential-status unknown|present|missing` are only
user/host declarations, never independent authentication. Actual authenticated
slots, remote host and certificate are always null. Requested count 4–100 does
not prove actual agent capacity. Exit 0 means local diagnosis only; exit 1
means blocked; exit 2 means invalid CLI arguments. Python executes with a
sanitized environment. Linux x86_64 tested only; macOS/Windows and real agent
hosts are not verified. No distribution, release approval or license grant is
inferred from this source manifest.

When integrated source changes, regenerate the two explicit manifests and
update the embedded manifest SHA/count together, then rebuild and independently
rerun all tests. Do not simply bypass a mismatch or point the old wrapper at
unreviewed scripts.
