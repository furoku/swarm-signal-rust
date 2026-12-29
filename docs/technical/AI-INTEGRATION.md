# AI integration with Rust-first · v1.1.1

Start with the [native CLI guide](RUST-FIRST.md). Use the actual authorized host and skill; no new LLM runner, account or permission is supplied. Run `./swarm-signal doctor` and `./swarm-signal demo --lanes 4` before selecting the native engine. For native local communication run `./swarm-signal serve` and `client`; for authenticated completion use `./swarm-signal verify`. Existing Python tools are explicit compatibility paths only. The detailed host workflow and Python examples below are historical compatibility/reference examples, not an automatic fallback or current native installation step. Historical package-builder instructions refer to earlier private artifacts and are not shipped here.

---

# Integrate Swarm Signal into an AI workflow

Archive provenance: the 245-entry ZIP hash below is the historical benchmark snapshot, not the current five-language product archive. For the current archive, use its own trusted digest and [product baseline](../RELEASE-EVIDENCE.md).

**Product v1.0.0 · private source baseline**

[Overview](../../README.md) · [Technical architecture](architecture.md) · [Source skill](../../skills/swarm-signal/SKILL.md)

This guide is for an AI assistant, a host operator, or a developer. You can start with the instructions alone. Python tooling, local authenticated transport, certification, and optional acceleration are progressively stronger integrations, not requirements for every task.

## 1. Thirty-second onboarding

Obtain the owner's authorized private repository copy or exact approved source archive. Do not assume public access, a license, or permission to install anything on the host. Open `skills/swarm-signal/SKILL.md` and have your assistant follow it.

**Copy this prompt into an AI assistant that can read the repository:**

> Read `skills/swarm-signal/SKILL.md`, `docs/technical/AI-INTEGRATION.md`, and the relevant references. Help solve **[my specific difficult task]** within my existing permissions, budget and deadline. First fix the deliverable, acceptance tests and baseline. Verify what independent workers and communication tools this host actually supports. If independent work is useful, ask each lane for a distinct initial hypothesis before any cross-lane sharing. Give each one its own workspace and preserve different approaches. Relay short, reproducible new failures and consequential evidence only to relevant authorized recipients, with a fact ID and evidence hash. Keep actual receipts, duplicates, changes, independent verification and pending items separate. Evaluate the actual artifacts against the same fixed tests; use the first acceptable winner for a goal-driven task, or continue optimization only while evidence and budget justify it. Do not start unauthorized agents, spend money, publish, or make unsupported certification claims. Return the best usable result, independent validation, measurements and unknowns. If this host cannot run the authenticated journal/certificate gate, mark the run **UNVERIFIED** rather than simulating completion.

This is a legitimate prompt-based integration. If your assistant cannot spawn workers, it can still make one useful independently testable attempt, or help plan a swarm. It must not describe multiple ideas drafted by the same model as independently executed AI agents.

## 2. Pick the smallest suitable integration

| Host capabilities already available | What to use | What can be claimed |
|---|---|---|
| Text/file-reading assistant only | The skill, fixed acceptance criteria and clearly labeled human/host-provided evidence | Method guidance or actual individual work; UNVERIFIED, no invented agents/receipts |
| Existing authorized independent-worker tools | Host-native worker launch, isolated workspaces, direct relevant messages and independent verification | Actual launched workers and results if observed; not certified from chat |
| Local Python plus trusted shared workspace | Python local helpers; trusted journal operator, signed event append and polling | Local recorded events, actual reads/receipts if captured; not remote networking |
| Same-machine loopback TCP plus trusted operator | `transport_gate.Server` and `Client`; authenticated journal; independent verifier and host certificate CLI | Certified for the exact verified run if all requirements pass; actual remote cancellation/adoption remain separate |
| Existing optional local Rust compiler on Linux x86_64 | Optional native route projection only after independent checks; Python fallback | Actual local projection performance under measured conditions, not model speed |

For Codex or another assistant that supports skills, use that host's documented skill registration or manually reference the authorized folder. An assistant with no registration feature can simply use the prompt and read the files. Gemini/Antigravity, ChatGPT, Claude, or any other host may have different tools, quotas, security restrictions and communication capabilities. This repository contains no provider-specific install command, no agent-launch MCP, no credentials and no blanket host compatibility guarantee. Do not invent a plugin installation API, cloud URL, or automatic registration. Do not install a toolchain, enable persistent services, or connect new accounts merely to follow this document.

## 3. Run the Python-only local demonstration

These commands assume the owner has already provided the approved source tree and you are at its root. Use an existing Python 3.10+ interpreter; the primary historical environment was Linux/POSIX Python 3.12. The basic code uses the standard library.

```sh
python3 --version
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

This simulates four **logical** lanes in one process and demonstrates event/convergence behavior. It does not call any AI model or prove live swarm capacity. The larger logical simulation is optional:

```sh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 1000
```

For local regression tests, use a scratch copy of the reviewed source and avoid production data:

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest discover -q
)
```

Some tests deliberately create temporary SQLite databases, subprocesses and actual loopback sockets. If those operations are not authorized by the host, run only a permitted subset; do not silently disable their checks or report the full suite as passing. Do not supply production keys or private evidence to a demonstration.

### If you received the verified source-only ZIP instead

Use an independently trusted copy of the reviewed builder and the owner-approved archive. Substitute the actual path to the archive; it is not bundled as a public download. The frozen archive for this baseline had SHA-256 `2a7195195781d5d63eda80d56760a4dff36fdc95bd517c7c0c8aa43a5bc5c28c`. If you have a different authorized artifact, obtain its expected digest independently rather than assuming that every product copy has this hash. From a directory containing trusted `package_builder.py` and that ZIP:

```sh
python3 -B package_builder.py verify package.zip
python3 -B package_builder.py smoke package.zip
mkdir swarm-signal-fresh
python3 -B package_builder.py extract package.zip swarm-signal-fresh
cd swarm-signal-fresh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

Use a new empty destination. A digest or package integrity match is not code signing, permission to deploy or grant of a software license. The smoke command runs the frozen local smoke subset with Python audit hooks blocking socket/subprocess activity (not an OS network namespace). See [release evidence](../RELEASE-EVIDENCE.md). Historical manifests and test reports apply only to their exact source snapshot.

## 4. Give an actual worker run a fixed contract

Before launching, create a short planning worksheet, not another elaborate project just for administration. For example:

```text
Goal: reduce local scheduler execution time without changing eligibility or output.
Input: authorized source SHA and frozen fixtures.
Deliverable: one tested patch in a scratch worktree.
Hard conditions: exact output parity, no mutation, all security checks retained.
Objective: lower actual program runtime at equivalent quality.
Comparison: strong single worker, independent Best-of-N, same-budget sharing arm.
Budgets: owner-approved concurrency, wall time, model/resource caps.
Workers: independent approaches and separate workspace; one independent evaluator.
Stop: actual acceptance, owner budget/deadline, prohibited action, or verified duplicate.
Evidence: source SHA, exact fixture, commands, output, measurement scope, receipt IDs.
```

This worksheet is illustrative, **not** the parser's JSON schema. Formal plan validation is optional. With the actual schema and trusted operator-provided input files, the CLIs are:

```sh
python3 -B skills/swarm-signal/scripts/real_trial_plan.py plan.json --matrix
python3 -B skills/swarm-signal/scripts/evaluation_catalog.py catalog.json
python3 -B skills/swarm-signal/scripts/coverage_audit.py audit-input.json
python3 -B skills/swarm-signal/scripts/usage_receipts.py usage-input.json
```

For exact fields and synthetic examples, read the respective source and tests: [plan tests](../../skills/swarm-signal/scripts/test_real_trial_plan.py), [catalog tests](../../skills/swarm-signal/scripts/test_evaluation_catalog.py), [coverage tests](../../skills/swarm-signal/scripts/test_coverage_audit.py), [usage tests](../../skills/swarm-signal/scripts/test_usage_receipts.py). A plan that validates is not permission to execute it. A complete declared record is not independent measurement of a real trial.

### Worker instructions

Send the same frozen problem and hard conditions to every lane, then request its independent initial hypothesis **before** relaying peer discoveries. Record the actual response.

> Independently investigate the fixed task. Before reading any peer solution, send only your distinct initial hypothesis, chosen method and intended falsification test. Work in your assigned isolated workspace. Do not inspect other lanes or hidden evaluation fixtures. If you discover a reproducible new failure, send the short exact input/configuration, expected versus observed behavior, version/hash, and affected boundary; label uncertainty clearly. Do not broadcast source code or private data. When you actually receive an authorized peer fact, record its receipt, test it, state whether it was a duplicate, rejected, or adopted, and bind your result and named test to your final artifact SHA. Keep exploring distinct untested methods. Stop only at a real authorized stop condition; report evidence, limitations and resource measurements as available.

Use host-native tools to launch and communicate, within the user's prior authorization. Save the returned actual job ID and scope; distinguish a lane label from a live host worker. If the launch outcome becomes unknown, query the host before launching again. Do not multiply jobs by repeatedly clicking or retrying an uncertain request.

### Fact record for human/host relay

This is a **human-readable worksheet**, not a signed event schema:

```text
Run: <fixed run ID>
Fact: <unique stable fact ID> | revision: 1
Method / condition / artifact version: <precise scope>
Observed failure: <expected vs actual, minimal reproducer>
Evidence SHA-256 / approved reference: <actual bytes>
Confidence: observed or independently reproduced
Recipients: <exact already-authorized lane IDs>
Warning: essential / ordinary, with reason
```

The recipient records the real arrival/receipt, test command/result, change or duplicate, final artifact SHA and independent verifier result. A short status ping is not a receipt. A correction preserves old evidence and explicitly identifies the superseded revision; do not silently edit history. An essential warning conflicts with scope when its intended audience is unauthorized: escalate to a permitted operator, not an automatic broadcast.

## 5. Optional authenticated local transport

Read [the certified workflow](../../skills/swarm-signal/references/certified-workflow.md) and [the exact event contract](architecture.md#3-two-event-lifecycles-not-one-universal-schema). The code in `skills/swarm-signal/scripts` is importable from that directory or via an explicit `PYTHONPATH` for the local host process. No installation is necessary.

The following deliberately synthetic, temporary harness exercises the actual Python interfaces. It has two client identities in **one process**, randomly generated throwaway keys, real loopback traffic and an actual read of a synthetic evidence file. It does **not** launch models, establish independent key custody, create a final verifier verdict or issue a certificate.

Only run it when local socket and temporary file use are allowed.

```sh
PYTHONPATH="$PWD/skills/swarm-signal/scripts" python3 -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from secrets import token_bytes

from auth_gate import sign_envelope, envelope_digest
from transport_gate import Server, Client

manifest = {
    "run_id": "local-demo-not-an-ai-trial",
    "workers": ["lane-a", "lane-b"],
    "verifiers": ["verifier"],
    "criteria": ["actual-test-required"],
    "candidate_worker": "lane-b",
}
keys = {a: token_bytes(32) for a in
        manifest["workers"] + manifest["verifiers"]}
chains = {a: (0, "0" * 64) for a in manifest["workers"]}

with TemporaryDirectory() as tmp:
    path = Path(tmp)
    evidence = path / "fixture.txt"
    evidence.write_bytes(b"synthetic scheduler counterexample")
    digest = sha256(evidence.read_bytes()).hexdigest()

    server = Server(path / "journal.sqlite", manifest, keys)
    address = server.start()
    try:
        clients = {a: Client(address, manifest, a, keys[a])
                   for a in manifest["workers"]}

        def emit(actor, kind, event_id, **fields):
            seq, previous = chains[actor]
            event = dict(id=event_id, run_id=manifest["run_id"],
                         actor=actor, kind=kind, **fields)
            envelope = sign_envelope(manifest, event, seq + 1,
                                     previous, keys[actor])
            answer = clients[actor].append(envelope)
            assert answer["status"] == "ACCEPTED", answer["status"]
            chains[actor] = (seq + 1, envelope_digest(envelope))

        emit("lane-a", "hypothesis", "ha", text="synthetic method A")
        emit("lane-b", "hypothesis", "hb", text="synthetic method B")
        emit("lane-a", "offer", "offer-1", fact="demo-fact",
             recipients=["lane-b"], evidence_sha256=digest)

        page = clients["lane-b"].feed(cursor=None, limit=100)
        assert page["status"] == "OK"
        offer = next(e["event"] for e in page["events"]
                     if e["event"]["id"] == "offer-1")
        assert "lane-b" in offer["recipients"]
        assert sha256(evidence.read_bytes()).hexdigest() == offer["evidence_sha256"]
        emit("lane-b", "receipt", "receipt-1", offer=offer["id"])

        next_page = clients["lane-b"].feed(cursor=page["cursor"], limit=100)
        assert next_page["status"] == "OK"
        print("Local synthetic offer/receipt round-trip; NOT CERTIFIED.")
    finally:
        server.stop()
PY
```

The operator in this snippet owns all dummy keys by design. For a real integration, generate separate random keys and deliver only the assigned actor key through an approved secret channel. Keep full verification material with the trusted journal operator, and hold the certificate signing key separately. Do not place real keys, audit histories, private artifact bytes, raw logs, company information or internal reasoning in prompts, source control or general shared workspaces.

### Actual event transfer and recovery

- Authenticate the exact run, actor, recipient and evidence bytes. Sign the real event with the actor's own sequence and previous envelope digest; save the exact outgoing envelope before sending so it can be replayed.
- An append status of `ACCEPTED` means journal acceptance, not peer receipt. `DUPLICATE` means the same event is already represented; do not count it twice. `GAP` means a missing predecessor (and may mean a pending record); replay the original signed missing event(s) in order. `REJECTED` means the call/record failed or could not be verified; stop and inspect rather than changing an identity or inventing a receipt.
- A successful feed page is an observed response; only the addressed recipient can record its true receipt. Save and reuse the exact returned opaque cursor. On a cursor mismatch or journal change, preserve the observation and investigate. Do not skip history until an authorized replay/recovery restores a verified prefix.
- When local processes cannot share loopback, an authorized trusted journal operator can use `Journal.append` with persisted signed envelopes and workspace-based polling. Read `journal_gate.py` for its direct interfaces: they differ from the transport client. Do not call this real TCP or cross-machine authentication.
- The scoped feed is a traffic optimization, not isolation from an authorized reader of the full event log or database. Do not put secret evidence into a broad log and rely on the filter to protect it. See [scope preflight](architecture.md#5-evidence-and-scope).

To exercise the existing focused loopback and certification tests:

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_transport_gate test_recipient_feed test_auth_gate test_journal_gate test_certificate_gate
)
```

These tests use synthetic evidence and actual local operations. Passing them tests code behavior, not a new real AI run.

## 6. Request and verify certification only for real evidence

Only a host that can run the authenticated protocol, actually receive offers, independently validate dispositions and verify the exact finished artifact may report a certified completion. The host should fix this run's manifest before sharing and satisfy every addressed obligation. A real task without suitable exchange evidence may still be successful **as a deliverable**, but the specific certificate gate can remain unavailable. Never manufacture a receipt or passing verdict to fit the format.

Prepare the actual files in a separate restricted operator workspace:

- `manifest.json`: exact run and roles; see [schema](architecture.md#3-two-event-lifecycles-not-one-universal-schema).
- `journal.sqlite`: genuine existing persisted authenticated journal.
- `keys.json`: complete mapping from registered actor IDs to their hex keys, accessible only to the trusted journal/certificate operator.
- `verifier.hex`: independent certificate key in hex, at least 32 bytes, not HMAC-equivalent to any actor key.
- `candidate.bin`: actual finished artifact, nonempty, at most 1 MiB. Its digest must match the signed candidate and relevant dispositions/verdicts.
- `evidence/`: exact referenced evidence bytes in files named only by their lowercase SHA-256 (no extensions, symlinks or extra items); each nonempty up to 1 MiB, total up to 16 MiB. The operator must confirm content and tests, not just file names.
- `completion.json`: new separate certificate output path; cannot overwrite or alias input, evidence, SQLite sidecars, or an existing certificate.

From the source root with these paths referring to the restricted operator workspace (replace example names with actual approved paths), the exact CLI is:

```sh
python3 -B skills/swarm-signal/scripts/certificate_gate.py issue \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json

python3 -B skills/swarm-signal/scripts/certificate_gate.py verify \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json --expected-run YOUR_FIXED_RUN_ID
```

Only the verifier-controlled zero exit and `{"status":"PASS"}` for the expected run, exact artifact, evidence and journal are grounds for the workflow label **CERTIFIED**. The gate proves a specific structure and authenticated replay under the trust boundary; it does not prove real independent model execution, comprehension, provider billing, external permissions, later release or successful cancellation. Do not import a certificate from an earlier run.

The core gate knows offers actually recorded, not every unrecorded warning that should have existed. For workflows with independently declared expected mandatory warning pairs, use the optional [warning reconciliation](../../skills/swarm-signal/scripts/warning_reconciliation.py) and [expected completion guard](../../skills/swarm-signal/scripts/expected_completion_guard.py) with a host-pinned expected plan. A structural certificate cannot replace that coverage check. Pending, unsent or unknown obligations remain visible.

If the genuine inputs are unavailable, return the useful work and label certification **UNVERIFIED**. If the inputs exist but verification fails, report the blocking condition; do not rewrite history, remove a check or lower the acceptance threshold.

## 7. Optional components: verify separately

### Failure exchange and local priority planning

This is an advisory coordinator prototype. To check it in isolation from a scratch copy of the repository:

```sh
(
  cd tools/failure-exchange
  export PYTHONPATH="$PWD/../../skills/swarm-signal/scripts"
  python3 -B tests.py
  python3 -B -m unittest -v test_priority_delivery test_deadline_plan_guard test_warning_deadline_strategy test_deadline_experimental
)
```

The explicit `PYTHONPATH` is required here. Optional `benchmark.py` uses synthetic content; do not infer network or model performance from it. Keep default `legacy` planning unless evaluating an optional strategy. `warning_deadline_fast` preserves mandatory warning precedence; `deadline_experimental` is offline comparison-only and can place ordinary rows ahead of overdue warnings. Neither changes an actual recipient, reads private evidence, delivers a message, or grants stopping permission. See [failure exchange](../../tools/failure-exchange/README.md).

### Recipient eligibility batch

Trusted host code may call:

```python
from recipient_batch import review_batch

# data, operator_keys and each query are prepared by an authorized,
# trusted host using actual signed data and independently authenticated inputs.
# Every query is (offer_id, recipient, scope, expected_scope_sha256, payload_hex).
results = review_batch(data, operator_keys, queries)
```

The variables are intentionally operator-supplied; never populate them with guessed identities or another recipient's credentials. The full immutable audit snapshot is checked once and every query is still independently scope/payload checked. Return only the applicable result to each caller. A result of `READ_PREFLIGHT_PASSED_UNVERIFIED` does not establish access or delivery. The original single-call API remains unchanged.

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_recipient_eligibility test_recipient_batch
)
```

See [precise interface](../../skills/swarm-signal/references/recipient-batch.md).

### Optional native route projection

The Python default requires no Rust. Only with an existing trusted Linux x86_64 Rust compiler, in a disposable reviewed source copy, and with permission to build native code:

```sh
sh tools/native-route/build.sh
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/opt_in_test.py
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/cap100_contract.py
```

`SWARM_NATIVE_ROUTE=1` opts in for that invocation. Without it the default is Python; unsupported limits or runtime errors fall back to an exact Python projection. Do not infer binary trust from a hash alone. [Native-route contract](../../tools/native-route/README.md).

The optional Rust **preflight wrapper is not current for this complete snapshot**: its embedded pin describes an earlier 63-file Python source manifest, while the final recipient-batch package contains a regenerated 147-entry script manifest. It is designed to fail closed when they differ. The historical [preflight instructions](../../tools/swarm-preflight/README.md) describe an offline build and diagnostic for a matching pin; do not use them to declare this larger snapshot verified. A separately authorized reviewed regeneration of the manifest, embedded SHA/count and exact tests is required. Python-default use remains available; do not bypass the mismatch.

### Optional observation pods

Grouping exact authorized recipients into pods can reduce root-observer load but increases serialized system traffic in the published synthetic comparison. It is not an alternate router ACL or proof of actual delivery. Use only if measured root load is the real bottleneck and evidence retrieval remains intact.

```sh
(
  cd tools/pod-coordinator
  python3 -B -m unittest -v
  python3 -B benchmark_pods.py
)
```

See [pod design and limitations](../../tools/pod-coordinator/README.md).

## 8. Measure real benefit instead of assuming it

For a serious comparative trial, freeze:

- same artifact/source and problem difficulty;
- same acceptance tests with separate held-out cases, evaluator identity and evaluation budget;
- same model/version where feasible, resource/time budget and tool permissions;
- exact independent order or paired trial procedure;
- all planned trials and failed, canceled or timed-out runs in the denominator.

Use three arms: single, independent Best-of-N, and sharing. Independent workers must lock initial hypotheses before sharing. Send only new relevant evidence and warnings; distinguish independently found duplicates, rejected facts, confirmed useful changes and pending information. Record the communication payload, actual delivery and processing where available.

Report output quality and acceptance rate separately from runtime, time to independent pass, total model/verification/coordination resources, estimated versus actual monetary cost, and manual intervention. For a local software benchmark report CPU/wall time and memory with workload, hardware, repeat count, exact comparator and scope. Do not convert program runtime into LLM inference cost. Nonwinning exploration may have useful evidence; classify measured contributions instead of calling every nonwinner waste.

For local synthetic workloads only, reproduction commands from the repository root are:

```sh
python3 -B tools/scale-bench/transport/bench_transport.py --source-dir skills/swarm-signal/scripts --repeats 3 > transport.json
python3 -B tools/scale-bench/supervisor/bench_supervisor.py --source-dir skills/swarm-signal/scripts --repeats 3 > supervisor.json
python3 -B tools/scale-bench/evidence/benchmark.py --base skills/swarm-signal/scripts > evidence.json
```

Run one benchmark at a time in authorized scratch space; result files can contain measurement data. Read all failures and missing measurements; do not compare unlike denominators as if they were the same. See [scale bench scope](../../tools/scale-bench/README.md) and [architecture evidence](architecture.md#7-scale-overhead-and-what-the-evidence-means).

## 9. Troubleshooting and honest fallback

| Symptom | Check and next action |
|---|---|
| No worker tool or no spare worker slots | Use the skill for one useful attempt or a written plan. Do not invent workers, open new accounts or exceed limits. |
| Module import fails under tools/failure-exchange | Use the explicit repository-relative `PYTHONPATH` above; no package install is needed. |
| Local sockets or subprocesses denied | Continue with the authorized prompt/shared-workspace method or permitted tests. Report unavailable live transport tests. Never evade sandbox restrictions. |
| Actor or manifest mismatch, wrong key, unexpected envelope fields | Verify run ID, exact manifest, actor key custody, canonical digest and event schema. Preserve original event; do not generate a conflicting identity. |
| Journal opens with gap or corrupt state | Recover exact original signed event prefix through the trusted operator; investigate storage consistency and source identity. Do not delete/recreate a live journal to obtain a pass. |
| Feed cursor rejected | Check actor/run, prior saved opaque cursor and history; recover verified prefix, do not jump over an unknown page. |
| Offer planned or sent but no acknowledgment | It remains pending/unknown. Retry only under the host's idempotent procedure and observe a real recipient acknowledgment. |
| Evidence scope or payload not available | Keep eligibility unknown; obtain the legitimate host-pinned scope and actual evidence bytes. Warnings do not override permissions. |
| Certificate issue/verify returns BLOCKED | Check pending gaps, actual artifact digest, all declared criteria, every offer recipient's receipt/disposition/verdict, exact evidence set and keys, independent certificate key and expected run ID. Keep status UNVERIFIED until genuine verification. |
| Native source/artifact or preflight mismatch | Use Python default. Do not load an unverified binary or bypass source pins. Optional preflight wrapper needs separate reviewed regeneration for this snapshot. |
| Winner selected but host status unknown | Record the exact actual job IDs; query the host and stop via authorized host mechanism. Do not assume stopped, start duplicates or report deployment. |
| Token/cost/provider revision unavailable | Record UNKNOWN and the reason. Keep any measured subtotal separate; zero is not a substitute. |
| More agents are not improving results | Re-examine independence, problem difficulty, fixed-budget depth, communication overhead and the next high-leverage hypothesis. Use the best measured method, not a wider swarm for its own sake. |

If you operate a compatible existing local **competition database** (not an arbitrary journal file), the read-only CLI can show its observed projection:

```sh
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact report
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact pending
```

Replace the path; no missing database is created by this CLI. Its limited redaction hides goal/evidence/summary strings only, so review any output for sensitive information. This is local integrity/observation, not a global audit or external host state. See [event-layer design and CLI](../../skills/swarm-signal/references/event-layer.md).

## 10. End the run with a useful result

A compact completion report should contain:

```text
Deliverable: actual artifact and exact SHA-256.
Status: usable/blocked/pending; CERTIFIED or UNVERIFIED separately.
Acceptance: actual verifier, fixed tests, pass/failure evidence.
Contribution: useful independent discoveries, applied peer facts, duplicates,
              rejected/unknown/pending facts.
Measurements: named baseline, quality, measured time/resource, missing values.
Actual host state: worker IDs, observed stop/remaining work.
Next action: authorized integration or the specific remaining blocker.
```

Keep publication, external messages, production changes, licensing and spending separate from technical success and subject to the owner's approval. No tool in this source repository automatically grants those permissions.

When the result is useful, verified to the appropriate degree, and delivered to the user, the method has served its purpose. Do not continue merely to increase a score or justify the number of workers.
