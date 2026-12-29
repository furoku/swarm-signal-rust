"""Regression and adversarial tests for resume_lineage_audit."""

import copy
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import resume_lineage_audit as mod

FIXTURE = SCRIPTS_DIR / "test_fixtures" / "synthetic_resume_lineage_example.jsonl"


def _sha(ch: str) -> str:
    return ch * 64


def _load_fixture_events() -> list[dict]:
    return mod.parse_jsonl_events(FIXTURE.read_bytes())


class ResumeLineageAuditTests(unittest.TestCase):
    def test_synthetic_fixture_end_to_end(self):
        report = mod.audit_file(FIXTURE, cpu_limit_ms=20000, max_trials=2)
        self.assertEqual(report["version"], 4)
        self.assertEqual(
            report["audit_scope"],
            "LOCAL_STRUCTURAL_LEDGER_AUDIT_ONLY_NOT_SS_CERTIFICATION",
        )
        # Non-overclaiming invariants
        self.assertEqual(report["causal_credit"], 0)
        self.assertIs(report["causal_effect_verified"], False)
        self.assertIs(report["receipt_comprehension_verified"], False)
        self.assertIs(report["policy_compliance_verified"], False)
        self.assertIs(report["comparison_certified"], False)
        self.assertIs(report["verification_certified"], False)
        self.assertIs(report["automatic_stop_allowed"], False)
        self.assertEqual(report["certification_status"], "UNVERIFIED")
        self.assertEqual(len(report["limitations"]), 4)

        # Report SHA determinism
        expected_sha = mod.sha256_canonical(
            {k: v for k, v in report.items() if k != "report_sha256"}
        )
        self.assertEqual(report["report_sha256"], expected_sha)

        # Event summary
        ev = report["event_summary"]
        self.assertEqual(ev["total_events"], 27)
        self.assertEqual(ev["actors_joined"], 4)
        self.assertEqual(ev["actors_stopped"], 4)
        self.assertEqual(ev["accepted_checkpoints"], 3)
        self.assertEqual(ev["integrity_valid_checkpoints"], 3)
        self.assertEqual(ev["known_bad_shas"], 1)
        self.assertEqual(ev["non_monotonic_seq_count"], 0)
        self.assertEqual(ev["non_monotonic_clock_count"], 0)

        # Initial starting-point divergence & lineage propagation
        init = report["initial_point_audit"]
        self.assertTrue(init["divergence_detected"])
        self.assertEqual(init["baseline_independent_actors"], ["lane-a", "lane-b", "lane-c"])
        self.assertEqual(init["peer_inherited_initial_actors"], ["lane-d"])
        self.assertEqual(
            init["counts"],
            {"BASELINE_INDEPENDENT": 3, "PEER_INHERITED_INITIAL": 1},
        )
        self.assertEqual(init["checkpoints_affected_by_initial_divergence"], ["cp-3"])
        self.assertTrue(init["raw_best_affected_by_initial_divergence"])
        self.assertFalse(init["trial_compliant_best_affected_by_initial_divergence"])
        self.assertFalse(init["lineage_compliant_best_affected_by_initial_divergence"])

        # Duplicate taxonomy (non-causal creator-aware labels)
        dup = report["duplicate_audit"]
        self.assertEqual(dup["total_skipped_duplicates"], 3)
        self.assertEqual(
            dup["taxonomy_counts"],
            {
                "MATCHED_PEER_PRIOR_ACCEPTED": 1,
                "REPEAT_KNOWN_BAD": 1,
                "RETURNED_BASE_UNCHANGED": 1,
            },
        )

        # Receipt proof breakdown on fixture:
        # - seq12 (lane-d adopting cp-1 via seq10 global_best): RECORDED_PULL_REF_SHA_MATCH
        # - seq16 (lane-a adopting cp-2 via seq15 which only carried cp-3/cp-1): UNCONFIRMED_PULL_REF_NOT_IN_PAYLOAD
        # - seq19 (lane-b adopting own cp-2): SELF_CREATED_CHECKPOINT
        # - seq22 (lane-c adopting cp-2 via seq21 received_peer_failures.checkpoint_before_failure): RECORDED_PULL_REF_SHA_MATCH
        rr = report["receipt_and_resume_audit"]
        self.assertEqual(
            rr["receipt_proof_status_counts"],
            {
                "BASELINE_INITIAL": 3,
                "RECORDED_PULL_REF_SHA_MATCH": 2,
                "SELF_CREATED_CHECKPOINT": 1,
                "UNCONFIRMED_PULL_REF_NOT_IN_PAYLOAD": 1,
            },
        )
        self.assertEqual(rr["unconfirmed_peer_receipt_count"], 1)
        self.assertEqual(rr["unconfirmed_peer_receipt_adoptions"][0]["begin_seq"], 16)
        self.assertEqual(rr["unconfirmed_peer_receipt_adoptions"][0]["status"], "UNCONFIRMED_PULL_REF_NOT_IN_PAYLOAD")
        self.assertEqual(rr["stale_pull_before_begin_count"], 1)
        self.assertEqual(rr["adopted_after_pull_unconfirmed_receipt_count"], 0)
        self.assertGreaterEqual(rr["concurrent_race_during_trial_count"], 2)
        self.assertEqual(sum(rr["protocol_violations"].values()), 0)
        self.assertEqual(rr["lineage_integrity_issues"], [])
        self.assertTrue(rr["raw_best_structural_lineage"]["valid"])
        self.assertTrue(rr["raw_best_structural_lineage"]["all_peer_adoptions_receipt_confirmed"])
        self.assertEqual(rr["raw_best_structural_lineage"]["cross_actor_handoffs"], 1)
        self.assertEqual(rr["raw_best_structural_lineage"]["nodes"][-1]["matched_pull_item_source"], "global_best")
        self.assertTrue(rr["raw_best_structural_lineage"]["initial_point_divergence_in_lineage"])
        self.assertEqual(
            [n["ref"] for n in rr["raw_best_structural_lineage"]["nodes"]],
            ["baseline", "cp-1", "cp-3"],
        )

        # Budget separation
        bud = report["budget_audit"]
        self.assertEqual(bud["budget_basis"], "CALLER_DECLARED_UNVERIFIED")
        self.assertEqual(len(bud["cpu_cap_exceedances"]), 1)
        self.assertEqual(bud["cpu_cap_exceedances"][0]["checkpoint_ref"], "cp-3")
        self.assertEqual(bud["cpu_cap_exceedances"][0]["excess_us_ceil"], 5_000_000)
        self.assertEqual(bud["raw_best"]["ref"], "cp-3")
        self.assertEqual(bud["raw_best"]["matched_pull_item_source"], "global_best")
        self.assertEqual(bud["trial_declared_budget_compliant_best"]["ref"], "cp-2")
        self.assertEqual(bud["lineage_declared_budget_compliant_best"]["ref"], "cp-2")
        self.assertTrue(bud["raw_best_differs_from_trial_compliant_best"])
        self.assertTrue(bud["raw_best_differs_from_lineage_compliant_best"])
        self.assertFalse(bud["trial_best_differs_from_lineage_best"])
        self.assertEqual(bud["wall_cap_exceedances"], [])
        self.assertEqual(bud["wall_unknown_events"], [])

    def test_v4_per_item_pull_receipt_positive_and_negative_cases(self):
        # Negative 1: Payload completely missing on seq10 pull -> ordering alone MUST NOT confirm receipt!
        mut_empty = _load_fixture_events()
        for e in mut_empty:
            if e["seq"] == 10:
                for k in ("global_best_ref", "global_best_sha", "own_best_ref", "own_best_sha", "received_peer_failures"):
                    e.pop(k, None)
        r_empty = mod.audit_events(mut_empty, input_sha256=_sha("1"), cpu_limit_ms=20000, max_trials=2)
        rr_empty = r_empty["receipt_and_resume_audit"]
        self.assertEqual(rr_empty["receipt_proof_status_counts"]["UNCONFIRMED_PULL_PAYLOAD_MISSING"], 1)
        self.assertFalse(r_empty["budget_audit"]["raw_best"]["receipt_of_adopted_ref_confirmed"])
        self.assertEqual(r_empty["budget_audit"]["raw_best"]["adopted_receipt_proof_status"], "UNCONFIRMED_PULL_PAYLOAD_MISSING")
        self.assertFalse(rr_empty["raw_best_structural_lineage"]["all_peer_adoptions_receipt_confirmed"])
        self.assertEqual(rr_empty["raw_best_structural_lineage"]["unconfirmed_peer_receipt_refs"], ["cp-3"])

        # Negative 2: Different checkpoint ref in seq10 pull payload
        mut_other = _load_fixture_events()
        for e in mut_other:
            if e["seq"] == 10:
                e["global_best_ref"] = "cp-99"
                e["global_best_sha"] = _sha("9")
        r_other = mod.audit_events(mut_other, input_sha256=_sha("2"), cpu_limit_ms=20000, max_trials=2)
        self.assertEqual(
            r_other["budget_audit"]["raw_best"]["adopted_receipt_proof_status"],
            "UNCONFIRMED_PULL_REF_NOT_IN_PAYLOAD",
        )
        self.assertFalse(r_other["budget_audit"]["raw_best"]["receipt_of_adopted_ref_confirmed"])

        # Negative 3: Same ref ("cp-1") in seq10 pull payload, but different SHA
        mut_sha = _load_fixture_events()
        for e in mut_sha:
            if e["seq"] == 10:
                e["global_best_ref"] = "cp-1"
                e["global_best_sha"] = _sha("9")
        r_sha = mod.audit_events(mut_sha, input_sha256=_sha("3"), cpu_limit_ms=20000, max_trials=2)
        self.assertEqual(
            r_sha["budget_audit"]["raw_best"]["adopted_receipt_proof_status"],
            "UNCONFIRMED_PULL_SHA_MISMATCH",
        )
        self.assertFalse(r_sha["budget_audit"]["raw_best"]["receipt_of_adopted_ref_confirmed"])

        # Negative 4: Cross-item mismatch! ref="cp-1" is in global_best (wrong SHA),
        # while cp-1's real SHA is in own_best (different ref) -> MUST NOT synthesize across items!
        mut_cross = _load_fixture_events()
        for e in mut_cross:
            if e["seq"] == 10:
                e["global_best_ref"] = "cp-1"
                e["global_best_sha"] = _sha("9")
                e["own_best_ref"] = "cp-other"
                e["own_best_sha"] = _sha("2")  # real SHA of cp-1, but paired with cp-other!
        r_cross = mod.audit_events(mut_cross, input_sha256=_sha("4"), cpu_limit_ms=20000, max_trials=2)
        self.assertEqual(
            r_cross["budget_audit"]["raw_best"]["adopted_receipt_proof_status"],
            "UNCONFIRMED_PULL_CROSS_ITEM_MISMATCH",
        )
        self.assertFalse(r_cross["budget_audit"]["raw_best"]["receipt_of_adopted_ref_confirmed"])

        # Negative 5: Matching only failed_sha inside received_peer_failures MUST NOT confirm valid checkpoint receipt!
        mut_failsha = _load_fixture_events()
        for e in mut_failsha:
            if e["seq"] == 10:
                e["global_best_ref"] = None
                e["global_best_sha"] = None
                e["received_peer_failures"] = [
                    {
                        "seq": 9,
                        "actor": "lane-a",
                        "failed_sha": _sha("2"),  # matches cp-1 SHA, but in failed_sha slot!
                        "checkpoint_before_failure_ref": "cp-1",
                        "checkpoint_before_failure_sha": _sha("9"),  # mismatched valid checkpoint SHA
                        "reason": "no_increase",
                    }
                ]
        r_failsha = mod.audit_events(mut_failsha, input_sha256=_sha("5"), cpu_limit_ms=20000, max_trials=2)
        self.assertEqual(
            r_failsha["budget_audit"]["raw_best"]["adopted_receipt_proof_status"],
            "UNCONFIRMED_PULL_SHA_MISMATCH",
        )
        self.assertFalse(r_failsha["budget_audit"]["raw_best"]["receipt_of_adopted_ref_confirmed"])

        # Positive: Explicit same-element match via received_peer_failures.checkpoint_before_failure on seq10
        mut_pos_pf = _load_fixture_events()
        for e in mut_pos_pf:
            if e["seq"] == 10:
                e["global_best_ref"] = "cp-other"
                e["global_best_sha"] = _sha("9")
                e["received_peer_failures"] = [
                    {
                        "seq": 9,
                        "actor": "lane-a",
                        "failed_sha": _sha("8"),
                        "checkpoint_before_failure_ref": "cp-1",
                        "checkpoint_before_failure_sha": _sha("2"),
                        "reason": "no_increase",
                    }
                ]
        r_pos_pf = mod.audit_events(mut_pos_pf, input_sha256=_sha("6"), cpu_limit_ms=20000, max_trials=2)
        self.assertEqual(
            r_pos_pf["budget_audit"]["raw_best"]["adopted_receipt_proof_status"],
            "RECORDED_PULL_REF_SHA_MATCH",
        )
        self.assertTrue(r_pos_pf["budget_audit"]["raw_best"]["receipt_of_adopted_ref_confirmed"])
        self.assertEqual(
            r_pos_pf["budget_audit"]["raw_best"]["matched_pull_item_source"],
            "received_peer_failures.checkpoint_before_failure",
        )
        # Positive match still NEVER grants causal credit or comprehension!
        self.assertEqual(r_pos_pf["causal_credit"], 0)
        self.assertIs(r_pos_pf["receipt_comprehension_verified"], False)
        self.assertIs(r_pos_pf["causal_effect_verified"], False)

    def test_review_item1_invalid_receipt_pull_seq_variants(self):
        base_events = _load_fixture_events()
        ev_missing_pull = [e for e in base_events if e["seq"] != 15]
        r_missing = mod.audit_events(ev_missing_pull, input_sha256=_sha("1"), cpu_limit_ms=20000, max_trials=2)
        pv = r_missing["receipt_and_resume_audit"]["protocol_violations"]
        self.assertEqual(pv["invalid_receipt_pull_ref"], 1)
        self.assertEqual(pv["subsequent_begin_without_fresh_pull"], 1)

        for bad_pull_seq in (10, 11, 18):
            mut = copy.deepcopy(base_events)
            for e in mut:
                if e["seq"] == 16:
                    e["receipt_pull_seq"] = bad_pull_seq
            r = mod.audit_events(mut, input_sha256=_sha("2"), cpu_limit_ms=20000, max_trials=2)
            pv = r["receipt_and_resume_audit"]["protocol_violations"]
            self.assertEqual(pv["invalid_receipt_pull_ref"], 1, f"failed for bad_pull_seq={bad_pull_seq}")
            self.assertEqual(pv["subsequent_begin_without_fresh_pull"], 1, f"failed for bad_pull_seq={bad_pull_seq}")

        mut_t1 = copy.deepcopy(base_events)
        for e in mut_t1:
            if e["seq"] == 6:
                e["receipt_pull_seq"] = 10
        r_t1 = mod.audit_events(mut_t1, input_sha256=_sha("3"), cpu_limit_ms=20000, max_trials=2)
        self.assertEqual(r_t1["receipt_and_resume_audit"]["protocol_violations"]["invalid_receipt_pull_ref"], 1)

        mut_peer_t1 = copy.deepcopy(base_events)
        for e in mut_peer_t1:
            if e["seq"] == 12:
                e["receipt_pull_seq"] = 0
        r_peer_t1 = mod.audit_events(mut_peer_t1, input_sha256=_sha("4"), cpu_limit_ms=20000, max_trials=2)
        self.assertEqual(
            r_peer_t1["receipt_and_resume_audit"]["protocol_violations"]["peer_initial_begin_without_valid_pull"],
            1,
        )

    def test_review_item2_begin_submit_checkpoint_linkage_mismatch_blocks_valid_lineage(self):
        mut = _load_fixture_events()
        for e in mut:
            if e["seq"] == 14:
                e["base_ref"] = "cp-2"
                e["reported_cpu_ms"] = 10000
        report = mod.audit_events(mut, input_sha256=_sha("5"), cpu_limit_ms=20000, max_trials=2)
        rr = report["receipt_and_resume_audit"]
        self.assertEqual(rr["protocol_violations"]["submit_begin_linkage_mismatch"], 1)
        self.assertEqual(len(rr["lineage_integrity_issues"]), 1)
        self.assertFalse(rr["raw_best_structural_lineage"]["valid"])
        self.assertEqual(rr["raw_best_structural_lineage"]["broken_at_ref"], "cp-3")
        self.assertEqual([n["ref"] for n in rr["raw_best_structural_lineage"]["nodes"]], ["cp-3"])
        self.assertEqual(report["budget_audit"]["raw_best"]["ref"], "cp-3")
        self.assertFalse(report["budget_audit"]["raw_best"]["lineage_valid"])
        self.assertEqual(report["budget_audit"]["trial_declared_budget_compliant_best"]["ref"], "cp-2")
        self.assertEqual(report["budget_audit"]["lineage_declared_budget_compliant_best"]["ref"], "cp-2")

        mut2 = _load_fixture_events()
        for e in mut2:
            if e["seq"] == 12:
                e["adopted_sha"] = _sha("9")
            if e["seq"] == 14:
                e["begin_seq"] = 999
        r2 = mod.audit_events(mut2, input_sha256=_sha("6"), cpu_limit_ms=20000, max_trials=2)
        pv2 = r2["receipt_and_resume_audit"]["protocol_violations"]
        self.assertEqual(pv2["begin_adopted_sha_mismatch"], 1)
        self.assertEqual(pv2["submit_begin_linkage_mismatch"], 1)
        self.assertFalse(r2["receipt_and_resume_audit"]["raw_best_structural_lineage"]["valid"])

    def test_review_item3_fractional_microsecond_exceedance_never_rounds_down(self):
        mut = _load_fixture_events()
        for e in mut:
            if e["seq"] == 14:
                e["reported_cpu_ms"] = Decimal("20000.0005")
        report = mod.audit_events(mut, input_sha256=_sha("7"), cpu_limit_ms=20000, max_trials=2)
        bud = report["budget_audit"]
        self.assertEqual(bud["cpu_status_counts"]["EXCEEDS_DECLARED"], 1)
        self.assertEqual(len(bud["cpu_cap_exceedances"]), 1)
        exc = bud["cpu_cap_exceedances"][0]
        self.assertEqual(exc["checkpoint_ref"], "cp-3")
        self.assertEqual(exc["declared_cpu_exact_us"], "20000000.5")
        self.assertEqual(exc["declared_cpu_us_ceil"], 20000001)
        self.assertEqual(exc["excess_exact_us"], "0.5")
        self.assertEqual(exc["excess_us_ceil"], 1)
        self.assertEqual(bud["raw_best"]["ref"], "cp-3")
        self.assertEqual(bud["trial_declared_budget_compliant_best"]["ref"], "cp-2")
        self.assertEqual(bud["lineage_declared_budget_compliant_best"]["ref"], "cp-2")

    def test_review_item4_missing_mono_ns_unknown_and_ancestor_budget_and_initial_divergence_propagation(self):
        mut_missing_mono = _load_fixture_events()
        for e in mut_missing_mono:
            if e["seq"] == 11:
                del e["mono_ns"]
        r_mono = mod.audit_events(mut_missing_mono, input_sha256=_sha("8"), cpu_limit_ms=20000, max_trials=2)
        bud_m = r_mono["budget_audit"]
        self.assertEqual(bud_m["wall_status_counts"]["UNKNOWN_MISSING"], 1)
        self.assertEqual(len(bud_m["wall_unknown_events"]), 1)
        self.assertEqual(bud_m["wall_unknown_events"][0]["seq"], 11)
        self.assertEqual(bud_m["trial_declared_budget_compliant_best"]["ref"], "cp-1")
        self.assertEqual(bud_m["lineage_declared_budget_compliant_best"]["ref"], "cp-1")

        mut_anc = _load_fixture_events()
        for e in mut_anc:
            if e["seq"] == 9:
                e["reported_cpu_ms"] = 25000
            elif e["seq"] == 14:
                e["reported_cpu_ms"] = 10000
        mut_anc = [e for e in mut_anc if e["seq"] < 24]
        mut_anc.extend(
            [
                {
                    "seq": 24,
                    "event": "pull",
                    "actor": "lane-b",
                    "mono_ns": 21_500_000_000,
                    "global_best_ref": "cp-3",
                    "global_best_sha": _sha("4"),
                },
                {
                    "seq": 25,
                    "event": "begin",
                    "actor": "lane-b",
                    "mono_ns": 21_600_000_000,
                    "trial_index": 3,
                    "adopted_ref": "cp-3",
                    "adopted_sha": _sha("4"),
                    "receipt_pull_seq": 24,
                },
                {
                    "seq": 26,
                    "event": "submit",
                    "actor": "lane-b",
                    "mono_ns": 22_000_000_000,
                    "trial_index": 3,
                    "outcome": "accepted",
                    "reason": "score_improved",
                    "promoted": True,
                    "skipped_duplicate": False,
                    "checkpoint_ref": "cp-4",
                    "base_ref": "cp-3",
                    "base_sha": _sha("4"),
                    "artifact_sha256": _sha("6"),
                    "score": 140,
                    "size_bytes": 78,
                    "reported_cpu_ms": 9000,
                },
            ]
        )
        r_anc = mod.audit_events(mut_anc, input_sha256=_sha("9"), cpu_limit_ms=20000, max_trials=3)
        bud_a = r_anc["budget_audit"]
        self.assertEqual(bud_a["raw_best"]["ref"], "cp-4")
        self.assertEqual(bud_a["trial_declared_budget_compliant_best"]["ref"], "cp-4")
        self.assertEqual(bud_a["lineage_declared_budget_compliant_best"]["ref"], "cp-2")
        self.assertTrue(bud_a["trial_best_differs_from_lineage_best"])
        self.assertEqual(bud_a["raw_best"]["budget_exceeding_ancestors"], ["cp-1"])
        self.assertEqual(bud_a["raw_best"]["lineage_declared_budget_status"], "EXCEEDS_DECLARED")
        init_a = r_anc["initial_point_audit"]
        self.assertEqual(init_a["checkpoints_affected_by_initial_divergence"], ["cp-3", "cp-4"])
        self.assertTrue(init_a["raw_best_affected_by_initial_divergence"])
        self.assertTrue(init_a["trial_compliant_best_affected_by_initial_divergence"])
        self.assertFalse(init_a["lineage_compliant_best_affected_by_initial_divergence"])
        self.assertEqual(bud_a["raw_best"]["initial_point_divergence_ancestors"], ["cp-3"])

    def test_review_item5_creator_aware_duplicates_and_strict_bool_validation(self):
        mut = _load_fixture_events()
        for e in mut:
            if e["seq"] == 17:
                e["artifact_sha256"] = _sha("2")
        report = mod.audit_events(mut, input_sha256=_sha("a"), cpu_limit_ms=20000, max_trials=2)
        dup = report["duplicate_audit"]
        self.assertEqual(
            dup["taxonomy_counts"],
            {
                "MATCHED_OWN_PRIOR_ACCEPTED": 1,
                "MATCHED_PEER_PRIOR_ACCEPTED": 1,
                "REPEAT_KNOWN_BAD": 1,
            },
        )
        rec17 = next(r for r in dup["records"] if r["seq"] == 17)
        self.assertEqual(rec17["classification"], "MATCHED_OWN_PRIOR_ACCEPTED")
        self.assertEqual(rec17["matched_ref"], "cp-1")
        self.assertEqual(rec17["matched_actor"], "lane-a")
        self.assertIs(rec17["same_actor_as_matched"], True)

        rec13 = next(r for r in dup["records"] if r["seq"] == 13)
        self.assertEqual(rec13["classification"], "MATCHED_PEER_PRIOR_ACCEPTED")
        self.assertEqual(rec13["matched_ref"], "cp-2")
        self.assertEqual(rec13["matched_actor"], "lane-b")
        self.assertIs(rec13["same_actor_as_matched"], False)

        for field, bad_val in (("promoted", "false"), ("promoted", 1), ("skipped_duplicate", "false"), ("skipped_duplicate", 0)):
            mut_b = _load_fixture_events()
            for e in mut_b:
                if e["seq"] == 9:
                    e[field] = bad_val
            with self.assertRaises(ValueError, msg=f"failed to reject {field}={bad_val!r}"):
                mod.audit_events(mut_b, input_sha256=_sha("b"), cpu_limit_ms=20000, max_trials=2)

    def test_combination_case_a_receipt_violation_excluded_from_valid_lineage_and_compliant_best(self):
        mut = _load_fixture_events()
        for e in mut:
            if e["seq"] == 12:
                e["receipt_pull_seq"] = 0
            elif e["seq"] == 14:
                e["reported_cpu_ms"] = 10000
        report = mod.audit_events(mut, input_sha256=_sha("c"), cpu_limit_ms=20000, max_trials=2)
        rr = report["receipt_and_resume_audit"]
        bud = report["budget_audit"]
        self.assertEqual(rr["protocol_violations"]["peer_initial_begin_without_valid_pull"], 1)
        self.assertEqual(bud["raw_best"]["ref"], "cp-3")
        self.assertFalse(bud["raw_best"]["candidate_integrity_valid"])
        self.assertFalse(bud["raw_best"]["lineage_valid"])
        self.assertFalse(rr["raw_best_structural_lineage"]["valid"])
        self.assertEqual(rr["raw_best_structural_lineage"]["cross_actor_handoffs"], 0)
        self.assertEqual(bud["trial_declared_budget_compliant_best"]["ref"], "cp-2")
        self.assertEqual(bud["lineage_declared_budget_compliant_best"]["ref"], "cp-2")

    def test_combination_case_b_skipped_trial_index_detected_and_excluded(self):
        mut = _load_fixture_events()
        for e in mut:
            if e["seq"] in (12, 14):
                e["trial_index"] = 2
            if e["seq"] == 14:
                e["reported_cpu_ms"] = 10000
        report = mod.audit_events(mut, input_sha256=_sha("d"), cpu_limit_ms=20000, max_trials=2)
        rr = report["receipt_and_resume_audit"]
        bud = report["budget_audit"]
        self.assertEqual(rr["protocol_violations"]["non_sequential_trial_index"], 1)
        self.assertFalse(bud["raw_best"]["candidate_integrity_valid"])
        self.assertFalse(bud["raw_best"]["lineage_valid"])
        self.assertFalse(rr["raw_best_structural_lineage"]["valid"])
        self.assertEqual(bud["trial_declared_budget_compliant_best"]["ref"], "cp-2")
        self.assertEqual(bud["lineage_declared_budget_compliant_best"]["ref"], "cp-2")

    def test_combination_case_c_missing_shas_never_match_each_other(self):
        mut = _load_fixture_events()
        for e in mut:
            if e["seq"] == 9:
                del e["artifact_sha256"]
            elif e["seq"] == 12:
                del e["adopted_sha"]
            elif e["seq"] == 14:
                del e["base_sha"]
                e["reported_cpu_ms"] = 10000
        report = mod.audit_events(mut, input_sha256=_sha("e"), cpu_limit_ms=20000, max_trials=2)
        pv = report["receipt_and_resume_audit"]["protocol_violations"]
        bud = report["budget_audit"]
        self.assertEqual(pv["missing_artifact_sha_on_promoted"], 1)
        self.assertGreaterEqual(pv["missing_sha_for_linkage"], 2)
        self.assertEqual(bud["raw_best"]["ref"], "cp-3")
        self.assertFalse(bud["raw_best"]["candidate_integrity_valid"])
        self.assertFalse(bud["raw_best"]["lineage_valid"])
        self.assertFalse(report["receipt_and_resume_audit"]["raw_best_structural_lineage"]["valid"])
        self.assertEqual(bud["trial_declared_budget_compliant_best"]["ref"], "cp-2")
        self.assertEqual(bud["lineage_declared_budget_compliant_best"]["ref"], "cp-2")

    def test_combination_case_d_promoted_with_failure_outcome_excluded_from_compliant_best(self):
        mut = _load_fixture_events()
        for e in mut:
            if e["seq"] == 11:
                e["outcome"] = "failure"
        report = mod.audit_events(mut, input_sha256=_sha("f"), cpu_limit_ms=20000, max_trials=2)
        pv = report["receipt_and_resume_audit"]["protocol_violations"]
        bud = report["budget_audit"]
        self.assertEqual(pv["promoted_non_accepted_outcome"], 1)
        self.assertEqual(bud["trial_declared_budget_compliant_best"]["ref"], "cp-1")
        self.assertEqual(bud["lineage_declared_budget_compliant_best"]["ref"], "cp-1")
        self.assertEqual(report["event_summary"]["integrity_valid_checkpoints"], 2)

    def test_combination_case_e_post_pull_checkpoint_adoption_separated_from_pull_receipt_proof(self):
        # Even if seq9 pull payload prematurely named cp-1, creation-before-pull ordering check MUST still
        # mark receipt proof UNCONFIRMED_ADOPTED_CREATED_AFTER_PULL!
        mut = _load_fixture_events()
        ev9 = copy.deepcopy(next(e for e in mut if e["seq"] == 9))
        ev10 = copy.deepcopy(next(e for e in mut if e["seq"] == 10))
        ev10["seq"] = 9
        ev10["mono_ns"] = 5_000_000_000
        ev10["utc"] = "2026-01-01T00:00:04.000000Z"
        ev9["seq"] = 10
        ev9["mono_ns"] = 5_500_000_000
        ev9["utc"] = "2026-01-01T00:00:04.500000Z"

        swapped = []
        for e in mut:
            if e["seq"] == 9:
                swapped.append(ev10)
            elif e["seq"] == 10:
                swapped.append(ev9)
            elif e["seq"] == 12:
                e12 = copy.deepcopy(e)
                e12["receipt_pull_seq"] = 9
                swapped.append(e12)
            elif e["seq"] == 14:
                e14 = copy.deepcopy(e)
                e14["reported_cpu_ms"] = 10000
                swapped.append(e14)
            else:
                swapped.append(e)

        report = mod.audit_events(swapped, input_sha256=_sha("1"), cpu_limit_ms=20000, max_trials=2)
        rr = report["receipt_and_resume_audit"]
        bud = report["budget_audit"]
        self.assertEqual(sum(rr["protocol_violations"].values()), 0)
        self.assertEqual(rr["adopted_after_pull_unconfirmed_receipt_count"], 1)
        rec = rr["adopted_after_pull_unconfirmed_receipts"][0]
        self.assertEqual(rec["begin_seq"], 12)
        self.assertEqual(rec["adopted_ref"], "cp-1")
        self.assertEqual(rec["adopted_checkpoint_seq"], 10)
        self.assertEqual(rec["receipt_pull_seq"], 9)
        self.assertTrue(rec["adopted_ref_existed_before_begin"])
        self.assertFalse(rec["receipt_of_adopted_ref_confirmed"])
        self.assertEqual(rec["status"], "UNCONFIRMED_ADOPTED_CREATED_AFTER_PULL")
        self.assertEqual(rr["receipt_proof_status_counts"]["UNCONFIRMED_ADOPTED_CREATED_AFTER_PULL"], 1)
        self.assertEqual(bud["raw_best"]["ref"], "cp-3")
        self.assertFalse(bud["raw_best"]["receipt_of_adopted_ref_confirmed"])
        self.assertFalse(bud["raw_best"]["lineage_all_peer_receipts_confirmed"])
        self.assertEqual(bud["raw_best"]["unconfirmed_peer_receipt_ancestors"], ["cp-3"])
        self.assertFalse(rr["raw_best_structural_lineage"]["all_peer_adoptions_receipt_confirmed"])
        self.assertEqual(rr["raw_best_structural_lineage"]["unconfirmed_peer_receipt_refs"], ["cp-3"])

    def test_cli_json_output_and_exit_codes(self):
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = mod.main([str(FIXTURE), "--cpu-limit-ms", "20000", "--max-trials", "2"])
        self.assertEqual(rc, 0)
        self.assertEqual(err.getvalue(), "")
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["budget_audit"]["raw_best"]["ref"], "cp-3")
        self.assertEqual(parsed["budget_audit"]["lineage_declared_budget_compliant_best"]["ref"], "cp-2")

        out2, err2 = io.StringIO(), io.StringIO()
        with redirect_stdout(out2), redirect_stderr(err2):
            rc2 = mod.main([str(FIXTURE.parent / "nonexistent.jsonl")])
        self.assertEqual(rc2, 2)
        self.assertIn("invalid resume lineage audit:", err2.getvalue())

    def test_rejects_malformed_adversarial_inputs(self):
        with self.assertRaises(ValueError):
            mod.parse_jsonl_events(b'{"seq":1,"seq":2,"event":"join","actor":"a"}\n')
        with self.assertRaises(ValueError):
            mod.parse_jsonl_events(b'{"seq":1,"event":"join","actor":"a","x":NaN}\n')
        with self.assertRaises(ValueError):
            mod.audit_events([{"seq": 1, "event": "forged", "actor": "a"}], input_sha256=_sha("7"))
        with self.assertRaises(ValueError):
            mod.duration_to_exact_us(Decimal("-0.1"), "s", "cpu")
        with self.assertRaises(ValueError):
            mod.valid_sha("0" * 64)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "m.jsonl"
            p.write_text(
                json.dumps(
                    {
                        "seq": 1,
                        "event": "release",
                        "actor": "coordinator",
                        "mono_ns": 1000,
                        "wall_limit_ms": 60000,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                mod.audit_file(p, wall_limit_ms=30000)


if __name__ == "__main__":
    unittest.main()
