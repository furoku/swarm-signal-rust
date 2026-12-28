# v15 evaluation catalog A-r2, read-only design gate

Input is versioned strict JSON (schema swarm-signal.evaluation-catalog.v1),
not a runnable task, an authorization, or real-model performance evidence.
No network, credentials, execution orchestration or writes by validator.
Run:
  python3 -B -m unittest -q test_evaluation_catalog
  python3 -B evaluation_catalog.py fixture/catalog.json

Public API: evaluate(parse_catalog(raw)) -> detached canonical report.
Invalid inputs raise ValueError; CLI exits 2 with stderr and no result stdout.
Raw max 1MiB, depth24, nodes100k, max512 cases, 32 groups and 4096 cells.
Unknown fields, nested duplicate raw keys, nonfinite, overlarge integral
values, bool version, invalid digests and enums reject. File read bounded.
The catalog digest is SHA256 of canonical JSON excluding observations;
the report digest hashes the full submitted JSON including observations.
Every observation binds exact catalog SHA plus explicit group/case ID.
Same-ID replay against an altered plan is rejected. Plan lists retain
ordering; source case/group/condition identities never silently normalized
across different plans. The catalog returns a detached immutable-by-digest
snapshot, but does not claim a privileged external hash anchor.

## Required semantics
- Each case has exact task/input/evaluator SHA, declared difficulty level and
  rubric/evidence SHAs. Calibration is NOT asserted. Development/holdout
  task/input/artifact digest reuse rejects. F012: all disclosed development
  digest fields (task/input/evaluator and executable, rubric/evidence, real
  provenance, reproducibility/evidence), known group conditions/tool/model/
  metric/budget digests, explicit disclosed list and submitted development
  observation evidence digests are forbidden as holdout task/input/executable
  subject identities. Shared evaluator contract as an evaluator remains
  legitimate, not a holdout collision.
  Holdout isolation is always UNVERIFIED here; hash inequality proves no
  blind access. Real provenance SHA is a caller assertion, not permission.
- The three source classes are independent: real_task, synthetic_executable,
  abstract_semantic. Synthetic executable requires artifact plus reproducibility
  contract and evidence hashes; abstract forbids executable artifact, provenance
  and measured status. Real task requires provenance; optional artifact applies
  where relevant. Evaluator unavailable -> UNVERIFIED with reason and no
  measured observation allowed. AVAILABLE is a caller-supplied claim.
- Groups explicitly share model identity (known version/hash or unknown),
  tool scope permission claim (known hash/scope or unknown), condition and
  evaluator contract hashes, metric and full planned denominator, budget
  contract identity known or unknown. This prototype conservatively requires
  each group cover the full case set with the same evaluator contract. Different
  evaluator contracts require separate catalogs. No cross-model ranking.
- Missing cell (no observation), explicit NOT_RUN, UNKNOWN, MEASURED remain
  distinct. MEASURED requires explicit claimed evidence SHA, terminal outcome
  and tied catalog hash. Outcome success is separate from failures incorrect,
  incomplete, tool_failure, evaluator_failure, execution_failure; timeout is
  its own terminal class. Unmeasured requires null outcome/evidence and reason.
  Per group expected IDs immutable and reported; difficulty/classification
  strata include all 9 combinations; missing/not-run/unknown remain pending,
  never included in success/failure counts or hidden denominators.
  measured and terminal outcome counts are caller assertions only;
  measurement_basis CALLER_ASSERTED_ONLY, claimed_measured and
  complete_claimed_measurement_coverage explicitly describe submitted evidence
  coverage. verified_measured=0, complete_verified_measurement=false and
  complete_measured=false are independent actual verification, not coverage.
  Every cell execution_verified=false. No actual verified results or superiority. A mixed abstract catalog cannot be complete_measured
  by inventing abstract execution. Authority, blind holdout, actual execution
  verification and superiority flags remain false; ranking null.

## Actual local fixture
fixture/synthetic_fixture.py is a tiny fixed minimum program with five fixed
integers. It was actually invoked by python3 -B, stdout exactly {"minimum":2},
verified against the fixed expected output and recorded in actual_evidence.json.
The catalog fixture contains this single measured *claim referencing actual
evidence* plus a deliberately non-executable abstract denominator example.
The report shows expected2 / measured1 / missing1 / pending1 / success1,
claimed_measured1 / verified_measured0, complete_claimed_measurement_coverage
false, complete_measured false; the catalog validator itself independently verifies no
artifact execution or authorization. All artifact hashes refer to included
fixture files. No actual user or company content, real AI models, timing or cost
claims. The unit-test fixture uses explicitly invented hash IDs only for
semantic negative tests, not measured real evidence.
Re-run actual fixture:
  python3 -B fixture/synthetic_fixture.py fixture/input.json
  python3 -B evaluation_catalog.py fixture/catalog.json
Fixed task is easy declared rubric not a benchmark of comparative intelligence.

## Provenance and validation
Difficult-task catalog frozen contract SHA
83b554591e70b8031cc717f14d7a8433e3c51eb668dac564e22b9ed8df643207.
Independent HYP before discussion; C advice adopted by adding missing-vs-explicit
NOT_RUN and stale catalog observation hash negative tests; old implementation
RED, amended GREEN. No existing v10–14 source, real database or evaluator
changed. Exact source and fixture evidence source hashes recorded separately.

F012 independent extra probe identified dev evaluator/evidence as holdout
subject collision. A-r2 reproduces before correction (25 subtest failures,
1 missing explicit-completion field error) and passes 16 tests after correction,
including stale catalog and nonexecutable abstract controls. Source A retained
unchanged.
