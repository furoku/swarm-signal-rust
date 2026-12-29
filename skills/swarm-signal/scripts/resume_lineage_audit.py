"""Read-only audit for file-locked JSONL resume-lineage, duplicates, initial points, and declared trial budgets.

Local structural ledger observation only: never certifies causal credit,
independent verification, policy compliance, or Swarm Signal completion.
"""

from __future__ import annotations

import argparse
import collections
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

MAX_BYTES = 32 * 1024 * 1024
MAX_LINES = 100_000
MAX_DEPTH = 32
MAX_NODES = 2_000_000
MAX_INT = (1 << 63) - 1

SHA_RE = re.compile(r"[0-9a-f]{64}\Z")
EVENT_KINDS = ("release", "join", "pull", "begin", "submit", "stop")
UNIT_TO_US = {"us": 1, "ms": 1_000, "s": 1_000_000}


def need(ok: bool, msg: str) -> None:
    if not ok:
        raise ValueError(msg)


def valid_sha(v: Any, label: str = "sha256") -> str:
    need(isinstance(v, str) and SHA_RE.fullmatch(v) is not None and v != "0" * 64, f"invalid {label}")
    return v


def optional_sha(v: Any, label: str = "sha256") -> str | None:
    return None if v is None else valid_sha(v, label)


def valid_text(v: Any, label: str = "text", max_len: int = 256) -> str:
    need(
        isinstance(v, str) and 0 < len(v) <= max_len and v.strip() == v and v.isprintable(),
        f"invalid {label}",
    )
    try:
        v.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError(f"invalid UTF-8 in {label}") from exc
    return v


def strict_int(v: Any, label: str, lo: int = 0, hi: int = MAX_INT) -> int:
    need(type(v) is int and lo <= v <= hi, f"invalid {label}")
    return v


def strict_bool(v: Any, label: str) -> bool:
    need(type(v) is bool, f"invalid boolean for {label}")
    return v


def duration_to_exact_us(v: Any, unit: str, label: str) -> Decimal | None:
    """Convert non-negative int/Decimal duration in unit (s|ms|us) to exact Decimal microseconds."""
    if v is None:
        return None
    need(unit in UNIT_TO_US, f"unsupported unit {unit}")
    scale = UNIT_TO_US[unit]
    if type(v) is bool:
        raise ValueError(f"invalid boolean for {label}")
    if type(v) is int:
        need(0 <= v <= MAX_INT // scale, f"out-of-range {label}")
        return Decimal(v) * Decimal(scale)
    if isinstance(v, Decimal):
        need(v.is_finite() and v >= 0, f"invalid non-finite or negative {label}")
        scaled = v * Decimal(scale)
        need(scaled <= Decimal(MAX_INT), f"overflow in {label}")
        return scaled
    raise ValueError(f"unsupported numeric type for {label}")


def ceil_us(exact_us: Decimal | None) -> int | None:
    """Convert exact Decimal microseconds to integer microseconds rounding UP (never understates)."""
    if exact_us is None:
        return None
    val = int(exact_us.to_integral_value(rounding=ROUND_CEILING))
    need(0 <= val <= MAX_INT, "overflow in ceil_us")
    return val


def exact_decimal_str(d: Decimal | None) -> str | None:
    if d is None:
        return None
    s = format(d.normalize(), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def canonical_bytes(obj: Any) -> bytes:
    try:
        return json.dumps(
            obj,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (ValueError, TypeError, UnicodeError, OverflowError, RecursionError) as exc:
        raise ValueError("non-canonical output") from exc


def sha256_canonical(obj: Any) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def _no_dup_pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in items:
        need(k not in out, f"duplicate JSON key: {k}")
        out[k] = v
    return out


def _parse_int_bounded(raw: str) -> int:
    need(len(raw) <= 22, "integer literal too long")
    val = int(raw)
    need(-MAX_INT <= val <= MAX_INT, "integer overflow")
    return val


def _parse_decimal_finite(raw: str) -> Decimal:
    need(len(raw) <= 64, "decimal literal too long")
    try:
        d = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal number") from exc
    need(d.is_finite(), "non-finite JSON number")
    return d


def _reject_constant(raw: str) -> Any:
    raise ValueError(f"non-finite JSON constant: {raw}")


def _check_shape(root: Any) -> None:
    stack: list[tuple[Any, int]] = [(root, 0)]
    nodes = 0
    while stack:
        val, depth = stack.pop()
        nodes += 1
        need(depth <= MAX_DEPTH and nodes <= MAX_NODES, "JSON structure exceeds bound")
        if type(val) is dict:
            for k, item in val.items():
                need(type(k) is str and len(k) <= 512, "invalid JSON key")
                stack.append((item, depth + 1))
        elif type(val) is list:
            for item in reversed(val):
                stack.append((item, depth + 1))
        elif type(val) is int:
            need(-MAX_INT <= val <= MAX_INT, "integer overflow")
        elif isinstance(val, Decimal):
            need(val.is_finite(), "non-finite decimal")
        elif type(val) is str:
            need(len(val) <= MAX_BYTES, "string exceeds bound")
        else:
            need(val is None or type(val) is bool, "unsupported JSON type")


def parse_jsonl_events(raw: bytes) -> list[dict[str, Any]]:
    need(len(raw) <= MAX_BYTES, "input exceeds maximum byte bound")
    try:
        text = raw.decode("utf-8")
    except UnicodeError as exc:
        raise ValueError("input is not valid UTF-8") from exc

    lines = [ln for ln in text.splitlines() if ln.strip()]
    need(len(lines) <= MAX_LINES, "input exceeds maximum event count")
    events: list[dict[str, Any]] = []
    for idx, ln in enumerate(lines, 1):
        try:
            obj = json.loads(
                ln,
                object_pairs_hook=_no_dup_pairs,
                parse_int=_parse_int_bounded,
                parse_float=_parse_decimal_finite,
                parse_constant=_reject_constant,
            )
        except ValueError as exc:
            raise ValueError(f"line {idx}: {exc}") from exc
        _check_shape(obj)
        need(type(obj) is dict, f"line {idx}: event must be a JSON object")
        events.append(obj)
    return events


def _extract_dict_ref_sha(
    obj: dict[str, Any],
    *,
    sha_field: str,
    label: str,
) -> tuple[str | None, str | None]:
    ref_raw = obj.get("ref")
    ref = valid_text(ref_raw, f"{label}.ref", 128) if ref_raw is not None else None
    sha_val: str | None = None
    for key in (sha_field, "artifact_sha256", "sha", "sha256"):
        if key in obj and obj[key] is not None:
            sha_val = valid_sha(obj[key], f"{label}.{key}")
            break
    return ref, sha_val


def _extract_pull_delivered_pairs(
    ev: dict[str, Any],
    *,
    idx: int,
    sha_field: str,
) -> list[dict[str, str]]:
    """Extract explicit same-element (ref, sha) pairs from allowed pull payload structures.

    Never synthesizes a ref from one element with a sha from another element,
    and never treats failed_sha as a valid delivered checkpoint.
    """
    pairs: list[dict[str, str]] = []

    def add_if_complete(source: str, ref: str | None, sha_val: str | None) -> None:
        if ref is not None and sha_val is not None:
            pairs.append({"source": source, "ref": ref, "sha": sha_val})

    # 1. global_best (flat pair or nested dict)
    gb_ref_raw = ev.get("global_best_ref")
    gb_sha_raw = ev.get("global_best_sha")
    if gb_ref_raw is not None or gb_sha_raw is not None:
        gb_ref = valid_text(gb_ref_raw, f"events[{idx}].global_best_ref", 128) if gb_ref_raw is not None else None
        gb_sha = valid_sha(gb_sha_raw, f"events[{idx}].global_best_sha") if gb_sha_raw is not None else None
        add_if_complete("global_best", gb_ref, gb_sha)
    if "global_best" in ev and ev["global_best"] is not None:
        need(type(ev["global_best"]) is dict, f"events[{idx}].global_best must be an object")
        r, s = _extract_dict_ref_sha(ev["global_best"], sha_field=sha_field, label=f"events[{idx}].global_best")
        add_if_complete("global_best", r, s)

    # 2. own_best (flat pair or nested dict)
    ob_ref_raw = ev.get("own_best_ref")
    ob_sha_raw = ev.get("own_best_sha")
    if ob_ref_raw is not None or ob_sha_raw is not None:
        ob_ref = valid_text(ob_ref_raw, f"events[{idx}].own_best_ref", 128) if ob_ref_raw is not None else None
        ob_sha = valid_sha(ob_sha_raw, f"events[{idx}].own_best_sha") if ob_sha_raw is not None else None
        add_if_complete("own_best", ob_ref, ob_sha)
    if "own_best" in ev and ev["own_best"] is not None:
        need(type(ev["own_best"]) is dict, f"events[{idx}].own_best must be an object")
        r, s = _extract_dict_ref_sha(ev["own_best"], sha_field=sha_field, label=f"events[{idx}].own_best")
        add_if_complete("own_best", r, s)

    # 3. received_peer_failures / latest_peer_failures: valid checkpoint_before_failure per failure item
    for list_key in ("received_peer_failures", "latest_peer_failures"):
        if list_key in ev and ev[list_key] is not None:
            items = ev[list_key]
            need(type(items) is list, f"events[{idx}].{list_key} must be a list")
            for j, item in enumerate(items):
                need(type(item) is dict, f"events[{idx}].{list_key}[{j}] must be an object")
                cb_ref_raw = item.get("checkpoint_before_failure_ref")
                cb_sha_raw = item.get("checkpoint_before_failure_sha")
                if cb_ref_raw is not None or cb_sha_raw is not None:
                    cb_ref = (
                        valid_text(cb_ref_raw, f"events[{idx}].{list_key}[{j}].checkpoint_before_failure_ref", 128)
                        if cb_ref_raw is not None
                        else None
                    )
                    cb_sha = (
                        valid_sha(cb_sha_raw, f"events[{idx}].{list_key}[{j}].checkpoint_before_failure_sha")
                        if cb_sha_raw is not None
                        else None
                    )
                    add_if_complete(f"{list_key}.checkpoint_before_failure", cb_ref, cb_sha)
                nested_cp = item.get("verified_checkpoint_before_failure")
                if nested_cp is not None:
                    need(
                        type(nested_cp) is dict,
                        f"events[{idx}].{list_key}[{j}].verified_checkpoint_before_failure must be an object",
                    )
                    r, s = _extract_dict_ref_sha(
                        nested_cp,
                        sha_field=sha_field,
                        label=f"events[{idx}].{list_key}[{j}].verified_checkpoint_before_failure",
                    )
                    add_if_complete(f"{list_key}.verified_checkpoint_before_failure", r, s)

    # 4. Optional explicit received_refs list (each element must carry both ref and sha)
    if "received_refs" in ev and ev["received_refs"] is not None:
        refs = ev["received_refs"]
        need(type(refs) is list, f"events[{idx}].received_refs must be a list")
        for j, item in enumerate(refs):
            need(type(item) is dict, f"events[{idx}].received_refs[{j}] must be an object")
            r, s = _extract_dict_ref_sha(item, sha_field=sha_field, label=f"events[{idx}].received_refs[{j}]")
            add_if_complete("received_refs", r, s)

    return pairs


def _rank_key(cp: dict[str, Any]) -> tuple[int, int, int]:
    """Higher is better: maximize score, minimize size_bytes (if known), earliest seq."""
    score = cp["score"]
    size_bytes = cp["size_bytes"]
    return (
        int(score) if score is not None else -MAX_INT,
        -int(size_bytes) if size_bytes is not None else -MAX_INT,
        -int(cp["seq"]),
    )


def _trace_lineage(
    start_ref: str | None,
    checkpoints: dict[str, dict[str, Any]],
    baseline_info: dict[str, Any],
) -> dict[str, Any]:
    if start_ref is None:
        return {
            "valid": True,
            "broken_at_ref": None,
            "broken_reason": None,
            "length": 0,
            "cross_actor_handoffs": 0,
            "all_peer_adoptions_receipt_confirmed": True,
            "unconfirmed_peer_receipt_refs": [],
            "initial_point_divergence_in_lineage": False,
            "initial_point_divergence_refs": [],
            "nodes": [],
        }

    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    cur_ref: str | None = start_ref
    valid = True
    broken_at_ref: str | None = None
    broken_reason: str | None = None
    divergence_refs: list[str] = []
    unconfirmed_receipt_refs: list[str] = []

    while cur_ref is not None:
        if cur_ref in seen:
            valid = False
            broken_at_ref = cur_ref
            broken_reason = "cycle_in_lineage"
            break
        seen.add(cur_ref)
        if cur_ref == "baseline":
            nodes.append(
                {
                    "ref": "baseline",
                    "actor": "baseline",
                    "score": baseline_info.get("score"),
                    "size_bytes": baseline_info.get("size_bytes"),
                    "artifact_sha256": baseline_info.get("artifact_sha256"),
                    "lineage_valid": True,
                    "candidate_integrity_valid": baseline_info.get("artifact_sha256") is not None,
                    "adopted_receipt_proof_status": "BASELINE_ORIGIN",
                    "receipt_of_adopted_ref_confirmed": True,
                    "matched_pull_item_source": None,
                    "created_by_initial_point_divergence": False,
                }
            )
            break
        cp = checkpoints.get(cur_ref)
        if cp is None:
            valid = False
            broken_at_ref = cur_ref
            broken_reason = "unknown_ancestor_ref"
            break
        nodes.append(
            {
                "ref": cp["ref"],
                "actor": cp["actor"],
                "score": cp["score"],
                "size_bytes": cp["size_bytes"],
                "artifact_sha256": cp["artifact_sha256"],
                "lineage_valid": cp["lineage_valid"],
                "candidate_integrity_valid": cp["candidate_integrity_valid"],
                "adopted_receipt_proof_status": cp["adopted_receipt_proof_status"],
                "receipt_of_adopted_ref_confirmed": cp["receipt_of_adopted_ref_confirmed"],
                "matched_pull_item_source": cp["matched_pull_item_source"],
                "created_by_initial_point_divergence": cp["created_by_initial_point_divergence"],
            }
        )
        if cp["created_by_initial_point_divergence"]:
            divergence_refs.append(cp["ref"])
        if not cp["receipt_of_adopted_ref_confirmed"]:
            unconfirmed_receipt_refs.append(cp["ref"])
        if not cp["lineage_valid"] or not cp["candidate_integrity_valid"]:
            valid = False
            broken_at_ref = cp["ref"]
            broken_reason = cp["lineage_error"] or "inconsistent_or_invalid_checkpoint_lineage"
            break
        cur_ref = cp.get("base_ref")

    nodes.reverse()
    divergence_refs.reverse()
    unconfirmed_receipt_refs.reverse()
    handoffs = 0
    if valid:
        for prev, nxt in zip(nodes, nodes[1:]):
            if prev["actor"] not in (None, "baseline") and nxt["actor"] is not None and prev["actor"] != nxt["actor"]:
                handoffs += 1
    return {
        "valid": valid,
        "broken_at_ref": broken_at_ref,
        "broken_reason": broken_reason,
        "length": len(nodes),
        "cross_actor_handoffs": handoffs,
        "all_peer_adoptions_receipt_confirmed": valid and len(unconfirmed_receipt_refs) == 0,
        "unconfirmed_peer_receipt_refs": unconfirmed_receipt_refs,
        "initial_point_divergence_in_lineage": len(divergence_refs) > 0,
        "initial_point_divergence_refs": divergence_refs,
        "nodes": nodes,
    }


def _checkpoint_summary(cp: dict[str, Any] | None) -> dict[str, Any] | None:
    if cp is None:
        return None
    return {
        "ref": cp["ref"],
        "actor": cp["actor"],
        "trial_index": cp["trial_index"],
        "seq": cp["seq"],
        "score": cp["score"],
        "size_bytes": cp["size_bytes"],
        "artifact_sha256": cp["artifact_sha256"],
        "base_ref": cp["base_ref"],
        "candidate_integrity_valid": cp["candidate_integrity_valid"],
        "lineage_valid": cp["lineage_valid"],
        "lineage_error": cp["lineage_error"],
        "adopted_receipt_proof_status": cp["adopted_receipt_proof_status"],
        "receipt_of_adopted_ref_confirmed": cp["receipt_of_adopted_ref_confirmed"],
        "matched_pull_item_source": cp["matched_pull_item_source"],
        "lineage_all_peer_receipts_confirmed": cp["lineage_all_peer_receipts_confirmed"],
        "unconfirmed_peer_receipt_ancestors": cp["unconfirmed_peer_receipt_ancestors"],
        "declared_cpu_us_ceil": cp["declared_cpu_us_ceil"],
        "declared_cpu_exact_us": cp["declared_cpu_exact_us"],
        "trial_wall_status": cp["trial_wall_status"],
        "trial_declared_budget_status": cp["trial_declared_budget_status"],
        "trial_declared_budget_compliant": cp["trial_declared_budget_compliant"],
        "lineage_declared_budget_status": cp["lineage_declared_budget_status"],
        "lineage_declared_budget_compliant": cp["lineage_declared_budget_compliant"],
        "budget_exceeding_ancestors": cp["budget_exceeding_ancestors"],
        "budget_unknown_ancestors": cp["budget_unknown_ancestors"],
        "created_by_initial_point_divergence": cp["created_by_initial_point_divergence"],
        "initial_point_divergence_in_lineage": cp["initial_point_divergence_in_lineage"],
        "initial_point_divergence_ancestors": cp["initial_point_divergence_ancestors"],
    }


def audit_events(
    events: list[dict[str, Any]],
    *,
    input_sha256: str,
    score_field: str = "score",
    size_field: str = "size_bytes",
    sha_field: str = "artifact_sha256",
    cpu_field: str = "reported_cpu_ms",
    cpu_unit: str = "ms",
    cpu_limit_ms: int | None = None,
    wall_limit_ms: int | None = None,
    max_trials: int | None = None,
) -> dict[str, Any]:
    need(isinstance(events, list) and len(events) <= MAX_LINES, "invalid event sequence")
    valid_sha(input_sha256, "input_sha256")
    valid_text(score_field, "score_field", 128)
    valid_text(size_field, "size_field", 128)
    valid_text(sha_field, "sha_field", 128)
    valid_text(cpu_field, "cpu_field", 128)
    need(cpu_unit in UNIT_TO_US, "cpu_unit must be s, ms, or us")
    cpu_limit_us = strict_int(cpu_limit_ms, "cpu_limit_ms", 1) * 1_000 if cpu_limit_ms is not None else None
    cli_wall_limit_us = strict_int(wall_limit_ms, "wall_limit_ms", 1) * 1_000 if wall_limit_ms is not None else None
    if max_trials is not None:
        strict_int(max_trials, "max_trials", 1, 10_000)

    event_counts: collections.Counter[str] = collections.Counter()
    release_info: dict[str, Any] = {
        "observed": False,
        "seq": None,
        "utc": None,
        "mono_ns": None,
        "wall_limit_us": cli_wall_limit_us,
    }
    baseline_info: dict[str, Any] = {
        "artifact_sha256": None,
        "size_bytes": None,
        "score": None,
    }

    actors: dict[str, dict[str, Any]] = {}
    pull_events_by_seq: dict[int, dict[str, Any]] = {}  # seq -> {actor, mono_ns, delivered_pairs}
    checkpoints: dict[str, dict[str, Any]] = {}
    sha_to_accepted_ref: dict[str, str] = {}
    known_bad_shas: dict[str, str] = {}
    gb_at_seq: dict[int, str | None] = {}
    current_gb_ref: str | None = None
    prev_seq = 0
    prev_mono_ns: int | None = None
    non_monotonic_seq = 0
    non_monotonic_clock = 0

    protocol_violations: dict[str, int] = {
        "begin_without_prior_join": 0,
        "non_sequential_trial_index": 0,
        "subsequent_begin_without_fresh_pull": 0,
        "invalid_receipt_pull_ref": 0,
        "peer_initial_begin_without_valid_pull": 0,
        "submit_without_open_begin": 0,
        "begin_unknown_or_bad_ref": 0,
        "begin_adopted_sha_mismatch": 0,
        "missing_sha_for_linkage": 0,
        "missing_artifact_sha_on_promoted": 0,
        "promoted_non_accepted_outcome": 0,
        "submit_begin_linkage_mismatch": 0,
        "duplicate_promoted_sha": 0,
        "actor_exceeded_max_trials": 0,
    }
    lineage_integrity_issues: list[dict[str, Any]] = []
    adoption_source_counts: collections.Counter[str] = collections.Counter()
    receipt_proof_status_counts: collections.Counter[str] = collections.Counter()
    adopted_after_pull_unconfirmed_receipts: list[dict[str, Any]] = []
    unconfirmed_peer_receipt_adoptions: list[dict[str, Any]] = []
    stale_pull_before_begin_count = 0
    concurrent_race_during_trial_count = 0
    duplicate_taxonomy: collections.Counter[str] = collections.Counter()
    duplicate_records: list[dict[str, Any]] = []
    cpu_budget_counts: collections.Counter[str] = collections.Counter()
    wall_budget_counts: collections.Counter[str] = collections.Counter()
    cpu_cap_exceedances: list[dict[str, Any]] = []
    wall_cap_exceedances: list[dict[str, Any]] = []
    wall_unknown_events: list[dict[str, Any]] = []
    submit_outcome_counts: collections.Counter[str] = collections.Counter()
    initial_points: list[dict[str, Any]] = []

    def ensure_actor(actor_id: str) -> dict[str, Any]:
        if actor_id not in actors:
            actors[actor_id] = {
                "joined": False,
                "join_seq": None,
                "stopped": False,
                "stop_seq": None,
                "stop_reason": None,
                "pulls": 0,
                "last_pull_seq": 0,
                "last_submit_seq": 0,
                "trials_submitted": 0,
                "active_begin": None,
                "trial1_classification": "MISSING_TRIAL_1",
                "trial1_adopted_ref": None,
                "trial1_pull_seq": None,
            }
        return actors[actor_id]

    for idx, ev in enumerate(events, 1):
        kind = valid_text(ev.get("event"), f"events[{idx}].event", 64)
        need(kind in EVENT_KINDS, f"events[{idx}]: unknown event kind {kind!r}")
        actor = valid_text(ev.get("actor"), f"events[{idx}].actor", 128)
        seq = strict_int(ev.get("seq"), f"events[{idx}].seq", 1)
        if seq <= prev_seq:
            non_monotonic_seq += 1
        prev_seq = seq

        mono_ns = ev.get("mono_ns")
        if mono_ns is not None:
            mono_ns = strict_int(mono_ns, f"events[{idx}].mono_ns", 0)
            if prev_mono_ns is not None and mono_ns < prev_mono_ns:
                non_monotonic_clock += 1
            prev_mono_ns = mono_ns

        event_counts[kind] += 1

        # Exact wall elapsed determination (never treat missing timestamp as within limit!)
        elapsed_us_exact: Decimal | None = None
        if release_info["observed"] and release_info["mono_ns"] is not None and mono_ns is not None:
            delta_ns = mono_ns - int(release_info["mono_ns"])
            if delta_ns >= 0:
                elapsed_us_exact = Decimal(delta_ns) / Decimal(1_000)
        elif ev.get("elapsed_since_release_s") is not None:
            elapsed_us_exact = duration_to_exact_us(
                ev.get("elapsed_since_release_s"), "s", f"events[{idx}].elapsed_since_release_s"
            )
        elif ev.get("elapsed_since_release_ms") is not None:
            elapsed_us_exact = duration_to_exact_us(
                ev.get("elapsed_since_release_ms"), "ms", f"events[{idx}].elapsed_since_release_ms"
            )

        wall_limit_us = release_info["wall_limit_us"]
        if kind == "release":
            event_wall_status = "RELEASE_ORIGIN"
        elif wall_limit_us is None:
            event_wall_status = "LIMIT_UNSPECIFIED"
        elif elapsed_us_exact is None:
            event_wall_status = "UNKNOWN_MISSING"
            wall_unknown_events.append(
                {
                    "seq": seq,
                    "event": kind,
                    "actor": actor,
                    "reason": "missing_monotonic_or_elapsed_timestamp",
                }
            )
        elif elapsed_us_exact > Decimal(wall_limit_us):
            event_wall_status = "EXCEEDS_DECLARED"
            excess_exact = elapsed_us_exact - Decimal(wall_limit_us)
            wall_cap_exceedances.append(
                {
                    "seq": seq,
                    "event": kind,
                    "actor": actor,
                    "elapsed_us_ceil": ceil_us(elapsed_us_exact),
                    "elapsed_exact_us": exact_decimal_str(elapsed_us_exact),
                    "wall_limit_us": wall_limit_us,
                    "excess_us_ceil": ceil_us(excess_exact),
                    "excess_exact_us": exact_decimal_str(excess_exact),
                }
            )
        else:
            event_wall_status = "WITHIN_DECLARED"

        if kind != "release":
            wall_budget_counts[event_wall_status] += 1

        if kind == "release":
            need(not release_info["observed"], "duplicate release event")
            ev_wall_exact_us: Decimal | None = None
            if ev.get("wall_limit_ms") is not None:
                ev_wall_exact_us = duration_to_exact_us(ev.get("wall_limit_ms"), "ms", "release.wall_limit_ms")
            elif ev.get("wall_limit_s") is not None:
                ev_wall_exact_us = duration_to_exact_us(ev.get("wall_limit_s"), "s", "release.wall_limit_s")
            ev_wall_int_us: int | None = None
            if ev_wall_exact_us is not None:
                need(ev_wall_exact_us == ev_wall_exact_us.to_integral_value(), "release wall limit must be exact integer us")
                ev_wall_int_us = int(ev_wall_exact_us)
            if cli_wall_limit_us is not None and ev_wall_int_us is not None:
                need(cli_wall_limit_us == ev_wall_int_us, "CLI wall_limit_ms differs from release event")
            release_info = {
                "observed": True,
                "seq": seq,
                "utc": ev.get("utc") if isinstance(ev.get("utc"), str) else None,
                "mono_ns": mono_ns,
                "wall_limit_us": cli_wall_limit_us if cli_wall_limit_us is not None else ev_wall_int_us,
            }
            if ev.get("original_sha") is not None:
                baseline_info["artifact_sha256"] = valid_sha(ev["original_sha"], "release.original_sha")
            for key in ("baseline_score", f"baseline_{score_field}"):
                if ev.get(key) is not None:
                    baseline_info["score"] = strict_int(ev[key], f"release.{key}", -MAX_INT)
                    break

        elif kind == "join":
            a = ensure_actor(actor)
            a["joined"] = True
            a["join_seq"] = seq
            if baseline_info["artifact_sha256"] is None and ev.get("original_sha") is not None:
                baseline_info["artifact_sha256"] = valid_sha(ev["original_sha"], "join.original_sha")
            if baseline_info["size_bytes"] is None and ev.get("original_bytes") is not None:
                baseline_info["size_bytes"] = strict_int(ev["original_bytes"], "join.original_bytes", 1)
            if baseline_info["score"] is None:
                for key in ("original_score", f"original_{score_field}"):
                    if ev.get(key) is not None:
                        baseline_info["score"] = strict_int(ev[key], f"join.{key}", -MAX_INT)
                        break

        elif kind == "pull":
            a = ensure_actor(actor)
            a["pulls"] += 1
            a["last_pull_seq"] = seq
            delivered_pairs = _extract_pull_delivered_pairs(ev, idx=idx, sha_field=sha_field)
            pull_events_by_seq[seq] = {
                "actor": actor,
                "mono_ns": mono_ns,
                "delivered_pairs": delivered_pairs,
            }

        elif kind == "begin":
            a = ensure_actor(actor)
            begin_errors: list[str] = []

            if not a["joined"]:
                protocol_violations["begin_without_prior_join"] += 1
                begin_errors.append("begin_without_prior_join")

            trial_index = strict_int(ev.get("trial_index"), f"events[{idx}].trial_index", 1, 10_000)
            expected_trial_index = a["trials_submitted"] + 1
            if trial_index != expected_trial_index:
                protocol_violations["non_sequential_trial_index"] += 1
                begin_errors.append(
                    f"non_sequential_trial_index(got={trial_index},expected={expected_trial_index})"
                )

            adopted_ref = valid_text(ev.get("adopted_ref"), f"events[{idx}].adopted_ref", 128)
            adopted_sha = optional_sha(ev.get("adopted_sha"), f"events[{idx}].adopted_sha")
            receipt_pull_seq = strict_int(ev.get("receipt_pull_seq", 0), f"events[{idx}].receipt_pull_seq", 0)

            pull_ref_valid = False
            pull_rec = pull_events_by_seq.get(receipt_pull_seq) if receipt_pull_seq > 0 else None
            if receipt_pull_seq > 0:
                if pull_rec is not None and pull_rec["actor"] == actor and receipt_pull_seq < seq:
                    if expected_trial_index == 1 or receipt_pull_seq > a["last_submit_seq"]:
                        pull_ref_valid = True
                    else:
                        protocol_violations["invalid_receipt_pull_ref"] += 1
                        begin_errors.append("receipt_pull_not_after_last_submit")
                else:
                    protocol_violations["invalid_receipt_pull_ref"] += 1
                    begin_errors.append("invalid_receipt_pull_ref")

            if (trial_index >= 2 or expected_trial_index >= 2) and not pull_ref_valid:
                protocol_violations["subsequent_begin_without_fresh_pull"] += 1
                begin_errors.append("subsequent_begin_without_fresh_pull")
            if expected_trial_index == 1 and adopted_ref != "baseline" and not pull_ref_valid:
                protocol_violations["peer_initial_begin_without_valid_pull"] += 1
                begin_errors.append("peer_initial_begin_without_valid_pull")

            adopted_cp: dict[str, Any] | None = None
            if adopted_sha is not None and adopted_sha in known_bad_shas:
                protocol_violations["begin_unknown_or_bad_ref"] += 1
                adoption_source_counts["known_bad_ref"] += 1
                begin_errors.append("begin_adopted_known_bad_sha")
            elif adopted_ref == "baseline":
                adoption_source_counts["baseline"] += 1
                base_expected_sha = baseline_info["artifact_sha256"]
                if adopted_sha is None or base_expected_sha is None:
                    protocol_violations["missing_sha_for_linkage"] += 1
                    begin_errors.append("missing_adopted_or_baseline_sha")
                elif adopted_sha != base_expected_sha:
                    protocol_violations["begin_adopted_sha_mismatch"] += 1
                    begin_errors.append("begin_adopted_sha_differs_from_baseline")
            elif adopted_ref in checkpoints:
                adopted_cp = checkpoints[adopted_ref]
                prod = adopted_cp["actor"]
                adoption_source_counts["self_checkpoint" if prod == actor else "peer_checkpoint"] += 1
                if adopted_sha is None or adopted_cp["artifact_sha256"] is None:
                    protocol_violations["missing_sha_for_linkage"] += 1
                    begin_errors.append("missing_adopted_or_registered_checkpoint_sha")
                elif adopted_cp["artifact_sha256"] != adopted_sha:
                    protocol_violations["begin_adopted_sha_mismatch"] += 1
                    begin_errors.append("begin_adopted_sha_differs_from_registered_checkpoint")
            else:
                protocol_violations["begin_unknown_or_bad_ref"] += 1
                adoption_source_counts["unknown"] += 1
                begin_errors.append("begin_unknown_adopted_ref")

            # Strict per-item pull receipt verification (v4):
            # Ordering alone only means the checkpoint existed prior to pull; confirming recorded receipt
            # requires BOTH valid same-actor pull timing (checkpoint created before pull) AND an explicit
            # same-element (ref, sha) match inside the allowed pull payload structures!
            matched_pull_item_source: str | None = None
            if adopted_ref == "baseline":
                receipt_proof_status = "BASELINE_INITIAL"
                receipt_of_adopted_ref_confirmed = True
            elif adopted_cp is not None and adopted_cp["actor"] == actor:
                receipt_proof_status = "SELF_CREATED_CHECKPOINT"
                receipt_of_adopted_ref_confirmed = True
            elif adopted_cp is not None:
                if not pull_ref_valid or pull_rec is None:
                    receipt_proof_status = "UNCONFIRMED_INVALID_OR_MISSING_PULL"
                    receipt_of_adopted_ref_confirmed = False
                else:
                    pull_mono = pull_rec["mono_ns"]
                    cp_mono = adopted_cp["mono_ns"]
                    created_after_pull = adopted_cp["seq"] > receipt_pull_seq or (
                        pull_mono is not None and cp_mono is not None and cp_mono > pull_mono
                    )
                    if created_after_pull:
                        receipt_proof_status = "UNCONFIRMED_ADOPTED_CREATED_AFTER_PULL"
                        receipt_of_adopted_ref_confirmed = False
                    elif adopted_sha is None or adopted_cp["artifact_sha256"] is None or adopted_sha != adopted_cp["artifact_sha256"]:
                        receipt_proof_status = "UNCONFIRMED_ADOPTED_SHA_MISSING_OR_MISMATCH"
                        receipt_of_adopted_ref_confirmed = False
                    else:
                        pairs = pull_rec["delivered_pairs"]
                        exact_match = next(
                            (p for p in pairs if p["ref"] == adopted_ref and p["sha"] == adopted_sha),
                            None,
                        )
                        if exact_match is not None:
                            receipt_proof_status = "RECORDED_PULL_REF_SHA_MATCH"
                            receipt_of_adopted_ref_confirmed = True
                            matched_pull_item_source = exact_match["source"]
                        elif len(pairs) == 0:
                            receipt_proof_status = "UNCONFIRMED_PULL_PAYLOAD_MISSING"
                            receipt_of_adopted_ref_confirmed = False
                        else:
                            has_ref_elsewhere = any(p["ref"] == adopted_ref for p in pairs)
                            has_sha_elsewhere = any(p["sha"] == adopted_sha for p in pairs)
                            if has_ref_elsewhere and has_sha_elsewhere:
                                receipt_proof_status = "UNCONFIRMED_PULL_CROSS_ITEM_MISMATCH"
                            elif has_ref_elsewhere:
                                receipt_proof_status = "UNCONFIRMED_PULL_SHA_MISMATCH"
                            else:
                                receipt_proof_status = "UNCONFIRMED_PULL_REF_NOT_IN_PAYLOAD"
                            receipt_of_adopted_ref_confirmed = False

                if not receipt_of_adopted_ref_confirmed:
                    unconf_rec = {
                        "begin_seq": seq,
                        "actor": actor,
                        "trial_index": trial_index,
                        "adopted_ref": adopted_ref,
                        "adopted_sha": adopted_sha,
                        "adopted_checkpoint_seq": adopted_cp["seq"],
                        "adopted_checkpoint_actor": adopted_cp["actor"],
                        "receipt_pull_seq": receipt_pull_seq,
                        "adopted_ref_existed_before_begin": True,
                        "receipt_of_adopted_ref_confirmed": False,
                        "status": receipt_proof_status,
                    }
                    unconfirmed_peer_receipt_adoptions.append(unconf_rec)
                    if receipt_proof_status == "UNCONFIRMED_ADOPTED_CREATED_AFTER_PULL":
                        adopted_after_pull_unconfirmed_receipts.append(unconf_rec)
            else:
                receipt_proof_status = "UNCONFIRMED_UNKNOWN_OR_BAD_REF"
                receipt_of_adopted_ref_confirmed = False

            receipt_proof_status_counts[receipt_proof_status] += 1

            begin_lineage_valid = len(begin_errors) == 0
            begin_lineage_error = ";".join(begin_errors) if begin_errors else None
            if not begin_lineage_valid:
                lineage_integrity_issues.append(
                    {
                        "seq": seq,
                        "event": "begin",
                        "actor": actor,
                        "trial_index": trial_index,
                        "expected_trial_index": expected_trial_index,
                        "adopted_ref": adopted_ref,
                        "adopted_sha": adopted_sha,
                        "receipt_pull_seq": receipt_pull_seq,
                        "reasons": begin_errors,
                    }
                )

            if trial_index == 1 and expected_trial_index == 1:
                cls = "BASELINE_INDEPENDENT" if adopted_ref == "baseline" else "PEER_INHERITED_INITIAL"
                a["trial1_classification"] = cls
                a["trial1_adopted_ref"] = adopted_ref
                a["trial1_pull_seq"] = receipt_pull_seq
                initial_points.append(
                    {
                        "actor": actor,
                        "begin_seq": seq,
                        "classification": cls,
                        "adopted_ref": adopted_ref,
                        "receipt_pull_seq": receipt_pull_seq,
                        "receipt_pull_valid": pull_ref_valid if receipt_pull_seq > 0 else (adopted_ref == "baseline"),
                        "receipt_proof_status": receipt_proof_status,
                        "receipt_of_adopted_ref_confirmed": receipt_of_adopted_ref_confirmed,
                    }
                )

            if pull_ref_valid and receipt_pull_seq in gb_at_seq:
                if gb_at_seq[receipt_pull_seq] != current_gb_ref:
                    stale_pull_before_begin_count += 1

            a["active_begin"] = {
                "begin_seq": seq,
                "trial_index": trial_index,
                "expected_trial_index": expected_trial_index,
                "adopted_ref": adopted_ref,
                "adopted_sha": adopted_sha,
                "receipt_pull_seq": receipt_pull_seq,
                "pull_ref_valid": pull_ref_valid,
                "receipt_proof_status": receipt_proof_status,
                "receipt_of_adopted_ref_confirmed": receipt_of_adopted_ref_confirmed,
                "matched_pull_item_source": matched_pull_item_source,
                "lineage_valid": begin_lineage_valid,
                "lineage_error": begin_lineage_error,
                "gb_at_begin": current_gb_ref,
            }

        elif kind == "submit":
            a = ensure_actor(actor)
            ab = a["active_begin"]
            if ab is None:
                protocol_violations["submit_without_open_begin"] += 1

            trial_index = strict_int(ev.get("trial_index"), f"events[{idx}].trial_index", 1, 10_000)
            expected_trial_index = a["trials_submitted"] + 1
            outcome = valid_text(ev.get("outcome"), f"events[{idx}].outcome", 64)
            reason = valid_text(ev.get("reason"), f"events[{idx}].reason", 128)
            status_field = ev.get("status")
            if status_field is not None:
                valid_text(status_field, f"events[{idx}].status", 64)
            promoted = strict_bool(ev["promoted"], f"events[{idx}].promoted") if "promoted" in ev else False
            if "skipped_duplicate" in ev:
                skipped_dup = strict_bool(ev["skipped_duplicate"], f"events[{idx}].skipped_duplicate")
            else:
                skipped_dup = outcome == "skipped_duplicate"
            need(not (promoted and skipped_dup), f"events[{idx}]: cannot be both promoted and skipped_duplicate")
            submit_outcome_counts[outcome] += 1

            base_ref = valid_text(ev.get("base_ref"), f"events[{idx}].base_ref", 128)
            base_sha = optional_sha(ev.get("base_sha"), f"events[{idx}].base_sha")
            cand_sha = optional_sha(ev.get(sha_field), f"events[{idx}].{sha_field}")

            raw_score = ev.get(score_field)
            score = strict_int(raw_score, f"events[{idx}].{score_field}", -MAX_INT) if raw_score is not None else None
            raw_size = ev.get(size_field)
            size_bytes = strict_int(raw_size, f"events[{idx}].{size_field}", 1) if raw_size is not None else None

            declared_cpu_exact_us = duration_to_exact_us(ev.get(cpu_field), cpu_unit, f"events[{idx}].{cpu_field}")

            submit_lineage_valid = True
            submit_lineage_errors: list[str] = []
            if ab is None:
                submit_lineage_valid = False
                submit_lineage_errors.append("missing_open_begin")
                if trial_index != expected_trial_index:
                    protocol_violations["non_sequential_trial_index"] += 1
                    submit_lineage_errors.append("non_sequential_trial_index")
            else:
                if not ab["lineage_valid"]:
                    submit_lineage_valid = False
                    submit_lineage_errors.append(ab["lineage_error"] or "begin_lineage_invalid")
                if base_ref != ab["adopted_ref"]:
                    submit_lineage_valid = False
                    submit_lineage_errors.append("submit_base_ref_differs_from_begin_adopted_ref")
                if base_sha is None or ab["adopted_sha"] is None:
                    submit_lineage_valid = False
                    protocol_violations["missing_sha_for_linkage"] += 1
                    submit_lineage_errors.append("missing_base_or_begin_sha")
                elif base_sha != ab["adopted_sha"]:
                    submit_lineage_valid = False
                    submit_lineage_errors.append("submit_base_sha_differs_from_begin_adopted_sha")
                if trial_index != ab["trial_index"]:
                    submit_lineage_valid = False
                    submit_lineage_errors.append("submit_trial_index_differs_from_begin")
                if "begin_seq" in ev and ev["begin_seq"] is not None:
                    sub_bseq = strict_int(ev["begin_seq"], f"events[{idx}].begin_seq", 1)
                    if sub_bseq != ab["begin_seq"]:
                        submit_lineage_valid = False
                        submit_lineage_errors.append("submit_begin_seq_differs_from_open_begin")

            if base_ref == "baseline":
                if base_sha is None or baseline_info["artifact_sha256"] is None:
                    submit_lineage_valid = False
                    if "missing_base_or_begin_sha" not in submit_lineage_errors:
                        protocol_violations["missing_sha_for_linkage"] += 1
                    submit_lineage_errors.append("missing_base_or_baseline_sha")
                elif base_sha != baseline_info["artifact_sha256"]:
                    submit_lineage_valid = False
                    submit_lineage_errors.append("submit_base_sha_differs_from_baseline")
            elif base_ref in checkpoints:
                reg_sha = checkpoints[base_ref]["artifact_sha256"]
                if base_sha is None or reg_sha is None:
                    submit_lineage_valid = False
                    if "missing_base_or_begin_sha" not in submit_lineage_errors:
                        protocol_violations["missing_sha_for_linkage"] += 1
                    submit_lineage_errors.append("missing_base_or_registered_checkpoint_sha")
                elif reg_sha != base_sha:
                    submit_lineage_valid = False
                    submit_lineage_errors.append("submit_base_sha_differs_from_registered_checkpoint")
            else:
                submit_lineage_valid = False
                submit_lineage_errors.append("submit_base_ref_unregistered")

            promoted_integrity_errors: list[str] = []
            if promoted:
                if outcome != "accepted" or (status_field is not None and status_field != "accepted"):
                    protocol_violations["promoted_non_accepted_outcome"] += 1
                    promoted_integrity_errors.append(f"promoted_with_non_accepted_outcome({outcome})")
                if cand_sha is None:
                    protocol_violations["missing_artifact_sha_on_promoted"] += 1
                    promoted_integrity_errors.append("missing_artifact_sha_on_promoted")

            if not submit_lineage_valid or promoted_integrity_errors:
                if not submit_lineage_valid:
                    protocol_violations["submit_begin_linkage_mismatch"] += 1
                lineage_integrity_issues.append(
                    {
                        "seq": seq,
                        "event": "submit",
                        "actor": actor,
                        "trial_index": trial_index,
                        "checkpoint_ref": ev.get("checkpoint_ref"),
                        "outcome": outcome,
                        "promoted": promoted,
                        "base_ref": base_ref,
                        "base_sha": base_sha,
                        "expected_begin_ref": ab["adopted_ref"] if ab else None,
                        "expected_begin_sha": ab["adopted_sha"] if ab else None,
                        "reasons": submit_lineage_errors + promoted_integrity_errors,
                    }
                )

            if ab is not None and ab["gb_at_begin"] != current_gb_ref:
                concurrent_race_during_trial_count += 1

            if cpu_limit_us is None:
                cpu_status = "LIMIT_UNSPECIFIED"
            elif declared_cpu_exact_us is None:
                cpu_status = "UNKNOWN_MISSING"
            elif declared_cpu_exact_us > Decimal(cpu_limit_us):
                cpu_status = "EXCEEDS_DECLARED"
                excess_exact = declared_cpu_exact_us - Decimal(cpu_limit_us)
                cpu_cap_exceedances.append(
                    {
                        "seq": seq,
                        "actor": actor,
                        "trial_index": trial_index,
                        "checkpoint_ref": ev.get("checkpoint_ref"),
                        "promoted": promoted,
                        "declared_cpu_us_ceil": ceil_us(declared_cpu_exact_us),
                        "declared_cpu_exact_us": exact_decimal_str(declared_cpu_exact_us),
                        "limit_us": cpu_limit_us,
                        "excess_us_ceil": ceil_us(excess_exact),
                        "excess_exact_us": exact_decimal_str(excess_exact),
                    }
                )
            else:
                cpu_status = "WITHIN_DECLARED"
            cpu_budget_counts[cpu_status] += 1

            a["trials_submitted"] += 1
            trial_cap_exceeded = max_trials is not None and a["trials_submitted"] > max_trials
            if trial_cap_exceeded:
                protocol_violations["actor_exceeded_max_trials"] += 1

            if (
                cpu_status == "EXCEEDS_DECLARED"
                or event_wall_status == "EXCEEDS_DECLARED"
                or trial_cap_exceeded
            ):
                trial_budget_status = "EXCEEDS_DECLARED"
            elif cpu_status == "UNKNOWN_MISSING" or event_wall_status == "UNKNOWN_MISSING":
                trial_budget_status = "UNKNOWN"
            else:
                trial_budget_status = "WITHIN_DECLARED"
            trial_budget_compliant = trial_budget_status == "WITHIN_DECLARED"

            if skipped_dup:
                matched_ref = sha_to_accepted_ref.get(cand_sha) if cand_sha else None
                matched_actor: str | None = None
                if cand_sha is not None and base_sha is not None and cand_sha == base_sha:
                    dup_kind = "RETURNED_BASE_UNCHANGED"
                    if matched_ref is not None:
                        matched_actor = checkpoints[matched_ref]["actor"]
                    elif base_ref == "baseline":
                        matched_actor = "baseline"
                elif cand_sha is not None and cand_sha in known_bad_shas:
                    dup_kind = "REPEAT_KNOWN_BAD"
                    matched_actor = known_bad_shas[cand_sha]
                elif cand_sha is not None and cand_sha == baseline_info["artifact_sha256"]:
                    dup_kind = "REPEAT_BASELINE"
                    matched_actor = "baseline"
                elif matched_ref is not None:
                    matched_actor = checkpoints[matched_ref]["actor"]
                    if matched_actor == actor:
                        dup_kind = "MATCHED_OWN_PRIOR_ACCEPTED"
                    else:
                        dup_kind = "MATCHED_PEER_PRIOR_ACCEPTED"
                else:
                    dup_kind = "OTHER_DUPLICATE"
                duplicate_taxonomy[dup_kind] += 1
                duplicate_records.append(
                    {
                        "seq": seq,
                        "actor": actor,
                        "trial_index": trial_index,
                        "classification": dup_kind,
                        "base_ref": base_ref,
                        "matched_ref": matched_ref,
                        "matched_actor": matched_actor,
                        "same_actor_as_matched": (matched_actor == actor) if matched_actor is not None else None,
                        "artifact_sha256": cand_sha,
                        "reason": reason,
                    }
                )

            if promoted:
                cp_ref = valid_text(ev.get("checkpoint_ref"), f"events[{idx}].checkpoint_ref", 128)
                need(cp_ref not in checkpoints, f"duplicate checkpoint_ref {cp_ref}")
                dup_promoted_sha_flag = False
                if cand_sha is not None:
                    if cand_sha in sha_to_accepted_ref:
                        protocol_violations["duplicate_promoted_sha"] += 1
                        dup_promoted_sha_flag = True
                        promoted_integrity_errors.append("duplicate_promoted_sha")
                    else:
                        sha_to_accepted_ref[cand_sha] = cp_ref

                created_by_init_div = (
                    trial_index == 1 and a["trial1_classification"] == "PEER_INHERITED_INITIAL"
                )
                cand_integrity_valid = (
                    submit_lineage_valid and not promoted_integrity_errors and not dup_promoted_sha_flag
                )

                exceeding_ancestors: list[str] = []
                unknown_ancestors: list[str] = []
                init_div_ancestors: list[str] = []
                unconfirmed_receipt_ancestors: list[str] = []

                adopted_receipt_proof_status = (
                    ab["receipt_proof_status"] if ab is not None else "UNCONFIRMED_MISSING_BEGIN"
                )
                receipt_of_adopted_confirmed = (
                    ab["receipt_of_adopted_ref_confirmed"] if ab is not None else False
                )
                matched_pull_source = ab["matched_pull_item_source"] if ab is not None else None

                parent_cp = checkpoints.get(base_ref) if base_ref != "baseline" else None
                parent_lineage_ok = base_ref == "baseline" or (
                    parent_cp is not None and parent_cp["lineage_valid"] and parent_cp["candidate_integrity_valid"]
                )
                cp_lineage_valid = cand_integrity_valid and parent_lineage_ok

                if not cp_lineage_valid:
                    lineage_budget_status = "BROKEN_LINEAGE"
                else:
                    if parent_cp is not None:
                        exceeding_ancestors.extend(parent_cp["budget_exceeding_ancestors"])
                        if parent_cp["trial_declared_budget_status"] == "EXCEEDS_DECLARED":
                            if parent_cp["ref"] not in exceeding_ancestors:
                                exceeding_ancestors.append(parent_cp["ref"])
                        unknown_ancestors.extend(parent_cp["budget_unknown_ancestors"])
                        if parent_cp["trial_declared_budget_status"] == "UNKNOWN":
                            if parent_cp["ref"] not in unknown_ancestors:
                                unknown_ancestors.append(parent_cp["ref"])
                        init_div_ancestors.extend(parent_cp["initial_point_divergence_ancestors"])
                        if parent_cp["created_by_initial_point_divergence"]:
                            if parent_cp["ref"] not in init_div_ancestors:
                                init_div_ancestors.append(parent_cp["ref"])
                        unconfirmed_receipt_ancestors.extend(parent_cp["unconfirmed_peer_receipt_ancestors"])

                    if trial_budget_status == "EXCEEDS_DECLARED" or exceeding_ancestors:
                        lineage_budget_status = "EXCEEDS_DECLARED"
                    elif trial_budget_status == "UNKNOWN" or unknown_ancestors:
                        lineage_budget_status = "UNKNOWN"
                    elif parent_cp is not None and parent_cp["lineage_declared_budget_status"] == "BROKEN_LINEAGE":
                        lineage_budget_status = "BROKEN_LINEAGE"
                    else:
                        lineage_budget_status = "WITHIN_DECLARED"

                if created_by_init_div and cp_ref not in init_div_ancestors:
                    init_div_ancestors_with_self = init_div_ancestors + [cp_ref]
                else:
                    init_div_ancestors_with_self = list(init_div_ancestors)

                if not receipt_of_adopted_confirmed and cp_ref not in unconfirmed_receipt_ancestors:
                    unconfirmed_receipt_with_self = unconfirmed_receipt_ancestors + [cp_ref]
                else:
                    unconfirmed_receipt_with_self = list(unconfirmed_receipt_ancestors)

                all_errs = submit_lineage_errors + promoted_integrity_errors
                if not all_errs and not parent_lineage_ok:
                    all_errs = ["ancestor_lineage_or_integrity_invalid"]

                cp_obj = {
                    "ref": cp_ref,
                    "actor": actor,
                    "trial_index": trial_index,
                    "seq": seq,
                    "mono_ns": mono_ns,
                    "score": score,
                    "size_bytes": size_bytes,
                    "artifact_sha256": cand_sha,
                    "base_ref": base_ref,
                    "candidate_integrity_valid": cand_integrity_valid,
                    "lineage_valid": cp_lineage_valid,
                    "lineage_error": ";".join(all_errs) if all_errs else None,
                    "adopted_receipt_proof_status": adopted_receipt_proof_status,
                    "receipt_of_adopted_ref_confirmed": receipt_of_adopted_confirmed,
                    "matched_pull_item_source": matched_pull_source,
                    "lineage_all_peer_receipts_confirmed": cp_lineage_valid and len(unconfirmed_receipt_with_self) == 0,
                    "unconfirmed_peer_receipt_ancestors": unconfirmed_receipt_with_self,
                    "declared_cpu_us_ceil": ceil_us(declared_cpu_exact_us),
                    "declared_cpu_exact_us": exact_decimal_str(declared_cpu_exact_us),
                    "trial_wall_status": event_wall_status,
                    "trial_declared_budget_status": trial_budget_status,
                    "trial_declared_budget_compliant": trial_budget_compliant and cand_integrity_valid,
                    "lineage_declared_budget_status": lineage_budget_status,
                    "lineage_declared_budget_compliant": lineage_budget_status == "WITHIN_DECLARED" and cp_lineage_valid,
                    "budget_exceeding_ancestors": exceeding_ancestors,
                    "budget_unknown_ancestors": unknown_ancestors,
                    "created_by_initial_point_divergence": created_by_init_div,
                    "initial_point_divergence_in_lineage": len(init_div_ancestors_with_self) > 0,
                    "initial_point_divergence_ancestors": init_div_ancestors_with_self,
                }
                checkpoints[cp_ref] = cp_obj
                if current_gb_ref is None or _rank_key(cp_obj) > _rank_key(checkpoints[current_gb_ref]):
                    current_gb_ref = cp_ref
            elif not skipped_dup and cand_sha is not None:
                if cand_sha not in sha_to_accepted_ref and cand_sha != baseline_info["artifact_sha256"]:
                    known_bad_shas.setdefault(cand_sha, actor)

            a["active_begin"] = None
            a["last_submit_seq"] = seq

        elif kind == "stop":
            a = ensure_actor(actor)
            a["stopped"] = True
            a["stop_seq"] = seq
            a["stop_reason"] = ev.get("reason") if isinstance(ev.get("reason"), str) else None
            a["active_begin"] = None

        gb_at_seq[seq] = current_gb_ref

    raw_best = checkpoints[current_gb_ref] if current_gb_ref is not None else None
    trial_compliant_cps = [
        cp for cp in checkpoints.values() if cp["candidate_integrity_valid"] and cp["trial_declared_budget_compliant"]
    ]
    trial_compliant_best = max(trial_compliant_cps, key=_rank_key) if trial_compliant_cps else None
    lineage_compliant_cps = [
        cp
        for cp in checkpoints.values()
        if cp["candidate_integrity_valid"] and cp["lineage_valid"] and cp["lineage_declared_budget_compliant"]
    ]
    lineage_compliant_best = max(lineage_compliant_cps, key=_rank_key) if lineage_compliant_cps else None

    def best_by_size(pool: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        grouped: dict[int, dict[str, Any]] = {}
        for cp in pool:
            sz = cp["size_bytes"]
            if sz is None:
                continue
            if sz not in grouped or _rank_key(cp) > _rank_key(grouped[sz]):
                grouped[sz] = cp
        return {str(k): _checkpoint_summary(v) for k, v in sorted(grouped.items(), reverse=True)}

    initial_counts = collections.Counter(a["trial1_classification"] for a in actors.values())
    peer_initial_actors = sorted(
        a_id for a_id, a in actors.items() if a["trial1_classification"] == "PEER_INHERITED_INITIAL"
    )
    baseline_initial_actors = sorted(
        a_id for a_id, a in actors.items() if a["trial1_classification"] == "BASELINE_INDEPENDENT"
    )
    affected_by_init_div = sorted(
        cp["ref"] for cp in checkpoints.values() if cp["initial_point_divergence_in_lineage"]
    )

    report: dict[str, Any] = {
        "version": 4,
        "audit_scope": "LOCAL_STRUCTURAL_LEDGER_AUDIT_ONLY_NOT_SS_CERTIFICATION",
        "input_sha256": input_sha256,
        "field_binding": {
            "score_field": score_field,
            "size_field": size_field,
            "sha_field": sha_field,
            "cpu_field": cpu_field,
            "cpu_unit": cpu_unit,
        },
        "configured_limits": {
            "cpu_limit_us": cpu_limit_us,
            "wall_limit_us": release_info["wall_limit_us"],
            "max_trials": max_trials,
        },
        "event_summary": {
            "total_events": len(events),
            "counts_by_kind": dict(sorted(event_counts.items())),
            "actors_observed": len(actors),
            "actors_joined": sum(1 for a in actors.values() if a["joined"]),
            "actors_stopped": sum(1 for a in actors.values() if a["stopped"]),
            "submit_outcomes": dict(sorted(submit_outcome_counts.items())),
            "accepted_checkpoints": len(checkpoints),
            "integrity_valid_checkpoints": sum(1 for cp in checkpoints.values() if cp["candidate_integrity_valid"]),
            "known_bad_shas": len(known_bad_shas),
            "non_monotonic_seq_count": non_monotonic_seq,
            "non_monotonic_clock_count": non_monotonic_clock,
        },
        "initial_point_audit": {
            "counts": dict(sorted(initial_counts.items())),
            "divergence_detected": len(peer_initial_actors) > 0,
            "baseline_independent_actors": baseline_initial_actors,
            "peer_inherited_initial_actors": peer_initial_actors,
            "checkpoints_affected_by_initial_divergence_count": len(affected_by_init_div),
            "checkpoints_affected_by_initial_divergence": affected_by_init_div,
            "raw_best_affected_by_initial_divergence": (
                raw_best["initial_point_divergence_in_lineage"] if raw_best else False
            ),
            "trial_compliant_best_affected_by_initial_divergence": (
                trial_compliant_best["initial_point_divergence_in_lineage"] if trial_compliant_best else False
            ),
            "lineage_compliant_best_affected_by_initial_divergence": (
                lineage_compliant_best["initial_point_divergence_in_lineage"] if lineage_compliant_best else False
            ),
            "trial1_records": initial_points,
        },
        "duplicate_audit": {
            "total_skipped_duplicates": sum(duplicate_taxonomy.values()),
            "taxonomy_counts": dict(sorted(duplicate_taxonomy.items())),
            "records": duplicate_records,
        },
        "receipt_and_resume_audit": {
            "adoption_source_counts": dict(sorted(adoption_source_counts.items())),
            "receipt_proof_status_counts": dict(sorted(receipt_proof_status_counts.items())),
            "unconfirmed_peer_receipt_count": len(unconfirmed_peer_receipt_adoptions),
            "unconfirmed_peer_receipt_adoptions": unconfirmed_peer_receipt_adoptions,
            "adopted_after_pull_unconfirmed_receipt_count": len(adopted_after_pull_unconfirmed_receipts),
            "adopted_after_pull_unconfirmed_receipts": adopted_after_pull_unconfirmed_receipts,
            "stale_pull_before_begin_count": stale_pull_before_begin_count,
            "concurrent_race_during_trial_count": concurrent_race_during_trial_count,
            "protocol_violations": protocol_violations,
            "lineage_integrity_issues": lineage_integrity_issues,
            "raw_best_structural_lineage": _trace_lineage(
                raw_best["ref"] if raw_best else None, checkpoints, baseline_info
            ),
            "trial_compliant_best_structural_lineage": _trace_lineage(
                trial_compliant_best["ref"] if trial_compliant_best else None, checkpoints, baseline_info
            ),
            "lineage_compliant_best_structural_lineage": _trace_lineage(
                lineage_compliant_best["ref"] if lineage_compliant_best else None, checkpoints, baseline_info
            ),
        },
        "budget_audit": {
            "budget_basis": "CALLER_DECLARED_UNVERIFIED",
            "cpu_status_counts": dict(sorted(cpu_budget_counts.items())),
            "wall_status_counts": dict(sorted(wall_budget_counts.items())),
            "cpu_cap_exceedances": cpu_cap_exceedances,
            "wall_cap_exceedances": wall_cap_exceedances,
            "wall_unknown_events": wall_unknown_events,
            "raw_best": _checkpoint_summary(raw_best),
            "trial_declared_budget_compliant_best": _checkpoint_summary(trial_compliant_best),
            "lineage_declared_budget_compliant_best": _checkpoint_summary(lineage_compliant_best),
            "raw_best_differs_from_trial_compliant_best": (
                (raw_best["ref"] if raw_best else None)
                != (trial_compliant_best["ref"] if trial_compliant_best else None)
            ),
            "raw_best_differs_from_lineage_compliant_best": (
                (raw_best["ref"] if raw_best else None)
                != (lineage_compliant_best["ref"] if lineage_compliant_best else None)
            ),
            "trial_best_differs_from_lineage_best": (
                (trial_compliant_best["ref"] if trial_compliant_best else None)
                != (lineage_compliant_best["ref"] if lineage_compliant_best else None)
            ),
            "best_by_size_raw": best_by_size(list(checkpoints.values())),
            "best_by_size_trial_declared_compliant": best_by_size(trial_compliant_cps),
            "best_by_size_lineage_declared_compliant": best_by_size(lineage_compliant_cps),
        },
        "causal_credit": 0,
        "causal_effect_verified": False,
        "receipt_comprehension_verified": False,
        "policy_compliance_verified": False,
        "comparison_certified": False,
        "verification_certified": False,
        "automatic_stop_allowed": False,
        "certification_status": "UNVERIFIED",
        "limitations": [
            "Structural receipt/resume lineage and duplicate SHA matches record observed ledger order only; they do not establish causal effect, independent convergence, comprehension, or model quality.",
            "RECORDED_PULL_REF_SHA_MATCH confirms only that the same actor's prior valid pull payload contained an explicit same-element (ref, sha) pair after checkpoint creation; it does not prove comprehension or causal effect. Missing/mismatched/cross-item pull payloads or post-pull checkpoints remain UNCONFIRMED while keeping ledger adoption distinct.",
            "Declared CPU and wall durations are caller-reported ledger fields (compared in exact Decimal microseconds with missing timestamps kept UNKNOWN), not OS-isolated or provider-attested telemetry; policy_compliance_verified remains False.",
            "This audit inspects local JSONL logs and never substitutes for or bypasses Swarm Signal authenticated verification (./swarm-signal verify).",
        ],
    }
    report["report_sha256"] = sha256_canonical(report)
    return report


def audit_file(path: Path, **kwargs: Any) -> dict[str, Any]:
    with open(path, "rb") as fp:
        raw = fp.read(MAX_BYTES + 1)
    need(len(raw) <= MAX_BYTES, "input file exceeds maximum byte bound")
    input_sha = hashlib.sha256(raw).hexdigest()
    events = parse_jsonl_events(raw)
    return audit_events(events, input_sha256=input_sha, **kwargs)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="Path to JSONL ledger file (read-only)")
    ap.add_argument("--score-field", default="score", help="Integer score field name in submit events")
    ap.add_argument("--size-field", default="size_bytes", help="Integer size field name in submit events")
    ap.add_argument("--sha-field", default="artifact_sha256", help="SHA-256 field name in submit events")
    ap.add_argument("--cpu-field", default="reported_cpu_ms", help="Declared CPU duration field name in submit events")
    ap.add_argument("--cpu-unit", choices=("s", "ms", "us"), default="ms", help="Unit of --cpu-field")
    ap.add_argument("--cpu-limit-ms", type=int, default=None, help="Optional per-trial declared CPU cap in milliseconds")
    ap.add_argument("--wall-limit-ms", type=int, default=None, help="Optional common wall-time cap in milliseconds")
    ap.add_argument("--max-trials", type=int, default=None, help="Optional per-actor maximum formal trial count")
    args = ap.parse_args(argv)
    try:
        report = audit_file(
            Path(args.input),
            score_field=args.score_field,
            size_field=args.size_field,
            sha_field=args.sha_field,
            cpu_field=args.cpu_field,
            cpu_unit=args.cpu_unit,
            cpu_limit_ms=args.cpu_limit_ms,
            wall_limit_ms=args.wall_limit_ms,
            max_trials=args.max_trials,
        )
        print(canonical_bytes(report).decode("utf-8"))
        return 0
    except (ValueError, OSError, TypeError, UnicodeError, OverflowError, RecursionError) as exc:
        print(f"invalid resume lineage audit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
