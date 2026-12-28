"""Deterministic, offline event-ledger illustration. No real agents/API calls."""
import argparse
import json
import time

def event(worker, kind, seq, **data):
    return {"event_id": f"{worker}:{seq}", "worker": worker, "kind": kind,
            "sequence": seq, **data}

# This reducer accepts the small toy event schema, not the distributed wire
# schema documented elsewhere. Event arrival order is authoritative for
# acceptance; per-worker sequence numbers are separate telemetry.
# Bounds apply to detailed gap-value expansion, not to exact missing counts.
# A sparse but valid sequence number must never cause O(sequence) allocation.
MAX_GAP_VALUES_PER_WORKER = 1024
MAX_GAP_VALUES_TOTAL = 4096
KINDS = frozenset({
    "started", "progress", "failed", "candidate", "verified", "stop_ack",
    "finished", "heartbeat", "message", "message_sent", "message_received",
    "message.sent", "message.received", "communication", "dependency",
    "dependency_added", "dependency.added",
})


def _nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def _valid_evidence(value):
    if isinstance(value, str):
        return bool(value.strip())
    return isinstance(value, (dict, list)) and bool(value)


def _json_wire(value):
    """Return a detached, canonical JSON encoding (not an object alias)."""
    def validate(v):
        if v is None or type(v) in (bool, int, float, str):
            return
        if isinstance(v, list):
            for item in v:
                validate(item)
            return
        if isinstance(v, dict):
            if not all(type(k) is str for k in v):
                raise ValueError("event JSON keys must be strings")
            for item in v.values():
                validate(item)
            return
        raise ValueError("events must contain only JSON values")
    try:
        validate(value)
        return json.dumps(value, ensure_ascii=True, sort_keys=True,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, RecursionError, OverflowError) as error:
        raise ValueError("invalid JSON event data") from error


def _normalize(e):
    """Validate the full envelope before projecting anything."""
    if not isinstance(e, dict):
        raise ValueError("event must be a dictionary")
    wire = _json_wire(e)
    value = json.loads(wire)
    worker, seq, kind = value.get("worker"), value.get("sequence"), value.get("kind")
    units = value.get("units", 0)
    if not _nonempty_text(worker):
        raise ValueError("worker must be a nonempty string")
    if type(seq) is not int or seq < 1:
        raise ValueError("sequence must be a positive integer")
    if type(units) is not int or units < 0:
        raise ValueError("units must be a nonnegative integer")
    if value.get("event_id") != f"{worker}:{seq}":
        raise ValueError("event_id must match worker and sequence")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("unknown event kind")
    if kind in ("candidate", "verified"):
        if not _nonempty_text(value.get("candidate")):
            raise ValueError("candidate ID is required")
    if kind in ("candidate", "verified", "failed"):
        if not _valid_evidence(value.get("evidence")):
            raise ValueError("nonempty evidence is required")
    if kind == "verified" and type(value.get("passed")) is not bool:
        raise ValueError("verification passed must be boolean")
    return wire, value


class Ledger:
    """Toy single-process append log with a staged, deterministic projection.

    The immutable append log stores canonical JSON strings. All read-facing
    collections decode into detached values. A validated event is staged first;
    any rejection leaves usage, telemetry and projections untouched. The commit
    below only applies the staged delta, not a full copy/replay of the ledger.
    """
    def __init__(self, budget=None):
        if budget is not None and (type(budget) is not int or budget < 0):
            raise ValueError("budget must be a nonnegative integer or None")
        self._log = {}
        self._failures = {}
        self._failure_sequence = {}
        self._candidates = {}
        self._candidate_identity = {}  # Includes audit-only late submissions.
        self._seen_sequence = {}
        self._workers = {}
        self._ignored_starts = []
        self.winner = None
        self.stop_requested = budget == 0
        self.stop_reason = "budget" if self.stop_requested else None
        self.units = 0
        self.budget = budget

    @property
    def events(self):
        return {eid: json.loads(wire) for eid, wire in self._log.items()}

    @property
    def failures(self):
        return {worker: json.loads(wire) for worker, wire in self._failures.items()}

    @property
    def candidates(self):
        return {cid: (worker, json.loads(wire))
                for cid, (worker, wire) in self._candidates.items()}

    def append(self, e):
        wire, item = _normalize(e)
        eid, kind, worker = item["event_id"], item["kind"], item["worker"]
        seq = item["sequence"]
        previous = self._log.get(eid)
        if previous is not None:
            if previous != wire:
                raise ValueError("conflicting duplicate event")
            return False

        # Stage all effects without mutating the ledger. Candidate identity is
        # immutable even when the event would be late or the budget exhausted.
        candidate_update = None
        identity_update = None
        failure_update = None
        evidence = None
        if kind in ("candidate", "failed"):
            evidence = _json_wire(item["evidence"])
        if kind == "candidate":
            cid = item["candidate"]
            immutable = (worker, evidence)
            former = self._candidate_identity.get(cid)
            if former is not None and former != immutable:
                raise ValueError("candidate identity must be immutable")
            identity_update = (cid, immutable)

        next_units = self.units + item.get("units", 0)
        next_reason = self.stop_reason
        next_winner = self.winner
        if next_reason is None and self.budget is not None and next_units >= self.budget:
            next_reason = "budget"

        if kind == "candidate" and next_reason is None:
            candidate_update = (cid, immutable)
        elif kind == "failed":
            if seq > self._failure_sequence.get(worker, 0):
                failure_update = (worker, seq, evidence)
        elif kind == "verified" and next_reason is None:
            cid = item["candidate"]
            candidate = self._candidates.get(cid)
            if candidate and candidate[0] != worker and item["passed"]:
                next_winner = cid
                next_reason = "winner"

        worker_state = self._workers.get(worker)
        next_state = worker_state
        ignored_start = False
        if kind == "started":
            # A start event that itself spends the last budget is a real
            # in-flight lane. A start arriving after closure is only audit.
            if self.stop_requested:
                ignored_start = True
            elif worker_state is None:
                next_state = "running"
        elif kind in ("finished", "failed"):
            if worker_state is None or worker_state == "running":
                next_state = kind
        elif kind == "stop_ack" and self.stop_requested and worker_state == "running":
            next_state = "stopped"

        # Commit is a bounded delta. It performs no further interpretation or
        # application-level validation, so rejected events never partially land.
        self._log[eid] = wire
        self._seen_sequence.setdefault(worker, set()).add(seq)
        self.units = next_units
        self.winner = next_winner
        self.stop_reason = next_reason
        self.stop_requested = next_reason is not None
        if identity_update is not None:
            self._candidate_identity[identity_update[0]] = identity_update[1]
        if candidate_update is not None:
            self._candidates[candidate_update[0]] = candidate_update[1]
        if failure_update is not None:
            w, sequence, proof = failure_update
            self._failures[w] = proof
            self._failure_sequence[w] = sequence
        if next_state is not None:
            self._workers[worker] = next_state
        if ignored_start:
            self._ignored_starts.append(eid)
        return True

    def status(self):
        """Detached, read-only projection: sequence telemetry and stop receipts.

        A requested stop is not a confirmed termination. Running lanes remain
        in pending_stop until a terminal event/acknowledgment is observed.
        Gaps are missing sequences below the observed maximum, not proof that
        no subsequent activity occurred. An unobserved worker stays unknown.
        To prevent a sparse sequence from allocating billions of integers,
        gaps contains at most 1,024 lowest missing values per worker and 4,096
        across all workers (lexical worker order). gap_counts is always exact;
        gaps_truncated identifies previews that omit additional missing values.
        """
        gaps = {}
        highest = {}
        gap_counts = {}
        gaps_truncated = {}
        remaining = MAX_GAP_VALUES_TOTAL
        for worker in sorted(self._seen_sequence):
            observed = self._seen_sequence[worker]
            highest[worker] = max(observed)
            count = highest[worker] - len(observed)
            gap_counts[worker] = count
            missing = []
            limit = min(count, MAX_GAP_VALUES_PER_WORKER, remaining)
            if limit:
                prev = 0
                for current in sorted(observed):
                    # Calculate the exact segment length using integer math;
                    # instantiate only as many values as the preview allows.
                    n = min(current - prev - 1, limit - len(missing))
                    if n:
                        missing.extend(range(prev + 1, prev + 1 + n))
                    if len(missing) == limit:
                        break
                    prev = current
            gaps[worker] = missing
            gaps_truncated[worker] = len(missing) < count
            remaining -= len(missing)
        pending = (sorted(w for w, state in self._workers.items() if state == "running")
                   if self.stop_requested else [])
        return {
            "gaps": gaps, "gap_counts": gap_counts,
            "gaps_truncated": gaps_truncated, "highest_sequence": highest,
            "gap_preview_limits": {"per_worker": MAX_GAP_VALUES_PER_WORKER,
                                   "total": MAX_GAP_VALUES_TOTAL},
            "event_count": len(self._log), "workers": dict(self._workers),
            "stop_reason": self.stop_reason, "stop_requested": self.stop_requested,
            "pending_stop": pending, "ignored_starts": list(self._ignored_starts),
            "units": self.units, "budget": self.budget, "winner": self.winner,
        }

    def snapshot(self):
        """Pure JSON-compatible replay input; no timestamps or mutable aliases."""
        return {"schema_version": 1, "budget": self.budget,
                "events": [json.loads(wire) for wire in self._log.values()]}

    @classmethod
    def replay(cls, source, budget=None):
        """Rebuild from snapshot, event mapping or arrival-ordered iterable."""
        if isinstance(source, dict) and "schema_version" in source:
            if source["schema_version"] != 1:
                raise ValueError("unknown snapshot version")
            if budget is not None and budget != source.get("budget"):
                raise ValueError("snapshot budget cannot be overridden")
            budget = source.get("budget")
            source = source["events"]
        elif isinstance(source, dict):
            source = source.values()
        result = cls(budget=budget)
        for item in source:
            result.append(item)
        return result


def simulate(lanes):
    if not 1 <= lanes <= 10000:
        raise ValueError("simulation lane count must be 1–10000")
    start = time.perf_counter()
    ledger = Ledger()
    for i in range(lanes):
        worker = f"lane-{i}"
        ledger.append(event(worker,"started",1))
        if i < lanes-1:
            ledger.append(event(worker,"failed",2,evidence=f"failure-{i}"))
        else:
            ledger.append(event(worker,"candidate",2,candidate=f"candidate-{i}",evidence=f"artifact-{i}"))
    ledger.append(event("verifier","verified",1,candidate=f"candidate-{lanes-1}",passed=True,evidence="synthetic-held-out-check"))
    replay = Ledger()
    for e in ledger.events.values():
        replay.append(e)
    return {
        "mode":"synthetic_offline_only",
        "simulated_lanes":lanes,
        "failed_lanes":len(ledger.failures),
        "winner":ledger.winner,
        "replay_winner":replay.winner,
        "stop_requested":ledger.stop_requested,
        "events":len(ledger.events),
        "peer_delivery_all_to_all":lanes*(lanes-1),
        "peer_delivery_one_log":lanes,
        "elapsed_ms":round((time.perf_counter()-start)*1000,3),
        "notes":"One status publication per lane; theoretical routing counts, not measured network throughput. No LLM quality, billed cost, or live cancellation was tested."
    }

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lanes",type=int,default=128)
    args=p.parse_args()
    print(json.dumps(simulate(args.lanes),ensure_ascii=False,indent=2))
