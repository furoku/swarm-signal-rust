"""Experimental hierarchical routing/aggregation. NOT an auth/certificate or host executor.

Every lane explores independently. All observations remain retrievable in pod
archives; global shortlist is only a UI hint. External authenticated host
validation is required to commit acceptance or controller stop.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from hashlib import sha256
import json
from threading import RLock
from types import MappingProxyType
from typing import Callable

def wire(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()

def digest(obj):
    return sha256(wire(obj)).hexdigest()

KINDS = {"progress", "failure", "candidate", "dissent", "warning"}

@dataclass(frozen=True)
class Event:
    lane: int
    seq: int
    kind: str
    fact: str
    evidence: str
    score: int = 0
    reusable: bool = False
    targets: tuple[int, ...] = ()
    @property
    def event_id(self):
        return f"{self.lane}:{self.seq}"
    @property
    def evidence_sha(self):
        return sha256(self.evidence.encode()).hexdigest()
    def record(self):
        return asdict(self) | {"id": self.event_id, "evidence_sha": self.evidence_sha}
    @property
    def must_share(self):
        return self.kind in {"dissent", "warning"} or (self.kind == "failure" and self.reusable)
    def fact_ref(self):
        return {"id": self.event_id, "kind": self.kind, "fact": self.fact,
                "sha": self.evidence_sha, "lane": self.lane,
                "targets": list(self.targets)}

@dataclass(frozen=True)
class Acceptance:
    candidate_id: str
    candidate_sha: str
    verifier: str
    state_digest: str
    proof_ref: str

class Pod:
    def __init__(self, number, lanes):
        self.number = number
        self.lanes = frozenset(lanes)
        self._archive = {}
        self._counts = {k:0 for k in sorted(KINDS)}
        self._rolling = sha256()
        self._hint = None

    def append(self, event):
        if event.lane not in self.lanes:
            raise ValueError("wrong pod")
        old = self._archive.get(event.event_id)
        if old is not None:
            if old != event:
                raise ValueError("conflicting event")
            return False
        event_bytes = wire(event.record())
        self._rolling.update(sha256(event_bytes).digest())
        self._archive[event.event_id] = event
        self._counts[event.kind] += 1
        if event.kind == "candidate":
            # Informational only: never a gate for independent verifier selection.
            if self._hint is None or (-event.score,event.event_id) < (-self._hint.score,self._hint.event_id):
                self._hint = event
        return True

    @property
    def archive(self):
        return MappingProxyType(self._archive)

    def verify_manifest(self):
        rolling=sha256()
        counts={k:0 for k in sorted(KINDS)}
        hint=None
        for ident,e in self._archive.items():
            if ident!=e.event_id or e.lane not in self.lanes:
                return False
            rolling.update(sha256(wire(e.record())).digest())
            counts[e.kind]+=1
            if e.kind=="candidate" and (hint is None or (-e.score,e.event_id)<(-hint.score,hint.event_id)):
                hint=e
        return rolling.hexdigest()==self._rolling.hexdigest() and counts==self._counts and hint==self._hint

    def snapshot(self):
        hint = None if self._hint is None else {
            "id": self._hint.event_id, "sha": self._hint.evidence_sha,
            "score": self._hint.score}
        return {"pod": self.number, "lanes": len(self.lanes), "counts": dict(self._counts),
                "archive_head": self._rolling.hexdigest(), "hint": hint}

class Coordinator:
    """No implicit stop. Callers supply proof validators, not signed events.

    Root keeps only pod summaries and mandatory cross-pod facts; raw archives
    stay with pods. This single-process model has no actual network/agents.
    """
    def __init__(self, lanes, pod_size=8):
        if type(lanes) is not int or type(pod_size) is not int or lanes < 1 or pod_size < 1:
            raise ValueError("invalid topology")
        self.lanes = lanes
        self.pod_size = pod_size
        self.pods = tuple(Pod(i,range(start,min(lanes,start+pod_size)))
                     for i,start in enumerate(range(0,lanes,pod_size)))
        self._global_facts = {}
        self.winner = None
        self.stopped = False
        self.stop_reason = None
        self._lock=RLock()

    def _validate(self, event):
        if type(event.lane) is not int or not 0 <= event.lane < self.lanes:
            raise ValueError("unknown lane")
        if type(event.seq) is not int or event.seq < 0 or event.kind not in KINDS:
            raise ValueError("bad event")
        if type(event.score) is not int or type(event.reusable) is not bool:
            raise ValueError("invalid event metadata")
        if not isinstance(event.fact,str) or not event.fact or not isinstance(event.evidence,str) or not event.evidence:
            raise ValueError("evidence required")
        if not isinstance(event.targets,tuple) or len(event.targets)!=len(set(event.targets)) or any(
                type(t) is not int or not 0 <= t < len(self.pods) for t in event.targets):
            raise ValueError("invalid targets")
        if event.kind in {"warning", "dissent"} and event.targets:
            raise ValueError("mandatory warnings/dissent must reach all pods")

    def ingest(self,event):
        with self._lock:
            self._validate(event)
            pod = self.pods[event.lane//self.pod_size]
            if not pod.append(event):
                return ()
            if event.must_share:
                ref=event.fact_ref()
                self._global_facts[event.event_id]=ref
                to=event.targets or tuple(range(len(self.pods)))
                # Return route intents, not transport receipts/verification.
                return tuple({"recipient_pod":i,"fact":json.loads(wire(ref))} for i in to if i!=pod.number)
            return ()

    def lookup(self, event_id):
        try:
            lane,seq=map(int,event_id.split(":"))
            if f"{lane}:{seq}" != event_id or not 0<=lane<self.lanes or seq<0:
                raise ValueError()
        except (AttributeError,ValueError):
            raise ValueError("bad event id") from None
        return self.pods[lane//self.pod_size].archive[event_id]

    @property
    def global_facts(self):
        with self._lock:
            return json.loads(wire(self._global_facts))

    def snapshots(self):
        with self._lock:
            return [p.snapshot() for p in self.pods]

    def verify_archives(self):
        with self._lock:
            if not all(p.verify_manifest() for p in self.pods):
                return False
            computed={e.event_id:e.fact_ref() for p in self.pods for e in p.archive.values() if e.must_share}
            return computed==self._global_facts

    def public_digest(self):
        # All archives committed. Facts bind source id, evidence hash and routing scope.
        with self._lock:
            return digest({"pods":self.snapshots(),"facts":self._global_facts})

    def accept(self, decision: Acceptance,
               external_verify: Callable[[Acceptance,Event,dict],bool]):
        """Commit first externally verified acceptance; no score/vote auto-win.
        The validator is the authorized host adapter. It must validate real
        independent proof and mandatory fact dispositions using existing SS gates.
        """
        with self._lock:
            if self.stopped:
                return False
            try:
                event=self.lookup(decision.candidate_id)
                facts=self.global_facts
                if (event.kind!="candidate" or decision.candidate_sha!=event.evidence_sha
                    or not decision.verifier or decision.verifier == f"lane:{event.lane}"
                    or not decision.proof_ref or decision.state_digest!=self.public_digest()
                    or not self.verify_archives()):
                    return False
                if external_verify(decision,event,facts) is not True:
                    return False
                # Reentrant callback or external mutation cannot authorize stale state.
                if self.stopped or decision.state_digest!=self.public_digest() or not self.verify_archives():
                    return False
            except (KeyError,ValueError,TypeError,AttributeError,RuntimeError):
                return False
            self.winner=event.event_id
            self.stopped=True
            self.stop_reason="externally_verified_acceptance"
            return True

    def controller_stop(self, reason, proof, external_authorize):
        with self._lock:
            if self.stopped or not reason or not proof:
                return False
            try:
                if external_authorize(reason,proof) is not True:
                    return False
            except (ValueError,TypeError,RuntimeError):
                return False
            if self.stopped:
                return False
            self.stopped=True
            self.stop_reason="explicit_controller:"+reason
            return True

    def cancellation_intents(self, active_lanes):
        if not self.stopped:
            return ()
        winner_lane=None if self.winner is None else self.lookup(self.winner).lane
        return tuple(sorted(set(i for i in active_lanes
                                    if type(i) is int and 0<=i<self.lanes and i!=winner_lane)))


class Flat:
    """Reference centralized all-event coordinator; identical proof contract.
    Flat retains raw events globally rather than with multiple pod stores.
    """
    def __init__(self,lanes):
        self.central=Coordinator(lanes,pod_size=lanes)
    def ingest(self,event):
        return self.central.ingest(Event(event.lane,event.seq,event.kind,event.fact,
                                         event.evidence,event.score,event.reusable,()))
    def snapshot(self):
        return [e.record() for e in self.central.pods[0].archive.values()]
