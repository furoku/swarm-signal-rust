"""Pure completion audit for Swarm Signal 1.1.0.

Evidence fields are validated *references* only. This module does not authenticate
authors, verify evidence content or provide a cryptographic event ledger.
"""
from dataclasses import dataclass, field
from enum import Enum, auto
import hashlib
import re
from typing import Any

HEX = re.compile(r"[0-9a-f]{64}")
COMMON = {"id", "run_id", "actor", "kind"}
KEYS = {
    "hypothesis": {"text"},
    "offer": {"fact", "evidence_sha256", "recipients"},
    "receipt": {"offer"},
    "disposition": {"receipt","artifact_sha256","outcome","reason"},
    "verdict": {"disposition","artifact_sha256","passed","evidence_sha256"},
    "candidate": {"artifact_sha256"},
    "final_verify": {"candidate","artifact_sha256","checks","evidence_sha256"},
}

class Invalid(ValueError):
    """Message is always authored by the gate, never copied from input."""

class Phase(Enum):
    HYPOTHESES = auto()
    EXCHANGE = auto()
    CANDIDATE = auto()
    FINAL = auto()

def require(condition: bool, message: str) -> None:
    if not condition:
        raise Invalid(message)

def valid_text(value: Any, limit: int = 200) -> bool:
    if type(value) is not str or not 0 < len(value) <= limit or not value.strip():
        return False
    try:
        value.encode("utf-8")
    except UnicodeError:
        return False
    return True

def exact_keys(value: Any, keys: set[str]) -> bool:
    return type(value) is dict and all(type(k) is str for k in value) and value.keys() == keys

def string_set(value: Any, minimum: int) -> set[str]:
    require(type(value) is list, "Provide an explicit list of identifiers.")
    require(minimum <= len(value) <= 10000 and all(valid_text(v) for v in value),
            "Identifier list is incomplete or contains an invalid identifier.")
    items = set(value)
    require(len(items) == len(value), "Identifier list contains a duplicate.")
    return items

def digest_field(value: Any) -> bool:
    return type(value) is str and HEX.fullmatch(value) is not None

@dataclass(frozen=True)
class Manifest:
    run: str
    workers: frozenset[str]
    verifiers: frozenset[str]
    criteria: frozenset[str]
    winner: str

    @staticmethod
    def parse(value: Any) -> "Manifest":
        require(exact_keys(value, {"run_id","workers","verifiers","criteria","candidate_worker"}),
                "Manifest must have exactly the required fields.")
        require(valid_text(value["run_id"]) and valid_text(value["candidate_worker"]),
                "Provide valid run and candidate worker identifiers.")
        workers = string_set(value["workers"],2)
        verifiers = string_set(value["verifiers"],1)
        criteria = string_set(value["criteria"],1)
        require(not workers & verifiers, "Register independent verifiers, not workers.")
        require(value["candidate_worker"] in workers, "Candidate worker must be registered.")
        return Manifest(value["run_id"], frozenset(workers), frozenset(verifiers),
                        frozenset(criteria), value["candidate_worker"])

@dataclass
class Gate:
    manifest: Manifest
    digest: str
    phase: Phase = Phase.HYPOTHESES
    ids: set[str] = field(default_factory=set)
    hypotheses: set[str] = field(default_factory=set)
    facts: set[str] = field(default_factory=set)
    obligations: set[tuple[str,str]] = field(default_factory=set)
    receipts: dict[str,tuple[str,str]] = field(default_factory=dict)
    received: set[tuple[str,str]] = field(default_factory=set)
    dispositions: dict[str,tuple[str,str]] = field(default_factory=dict)
    disposed: set[str] = field(default_factory=set)
    verified: set[str] = field(default_factory=set)
    inbound: bool = False
    candidate: str | None = None

    def consume(self, e: Any) -> None:
        require(self.phase is not Phase.FINAL, "No events may follow final verification.")
        require(type(e) is dict and all(type(k) is str for k in e), "Each event must be an object.")
        require(COMMON <= e.keys(), "Event is missing common identity fields.")
        require(all(valid_text(e[k]) for k in COMMON), "Invalid event identity field.")
        kind, eid, actor = e["kind"], e["id"], e["actor"]
        require(kind in KEYS and exact_keys(e,COMMON | KEYS[kind]),
                "Unknown event kind or unexpected/missing event fields.")
        require(e["run_id"] == self.manifest.run, "Event belongs to another run.")
        require(eid not in self.ids, "Event IDs must be unique.")
        if kind in {"verdict","final_verify"}:
            require(actor in self.manifest.verifiers, "Verification requires a registered independent verifier.")
        else:
            require(actor in self.manifest.workers, "Event requires a registered worker.")
        if "evidence_sha256" in e:
            require(digest_field(e["evidence_sha256"]), "Provide a lowercase SHA-256 evidence reference.")
        if "artifact_sha256" in e:
            require(digest_field(e["artifact_sha256"]), "Provide a lowercase SHA-256 artifact reference.")
        require(self.phase is not Phase.CANDIDATE or kind == "final_verify",
                "Only final verification may follow candidate selection.")
        if kind == "hypothesis":
            require(self.phase is Phase.HYPOTHESES and actor not in self.hypotheses,
                    "Each worker must record one hypothesis before sharing.")
            require(valid_text(e["text"],1000), "Provide a bounded hypothesis text.")
            self.hypotheses.add(actor)
        elif kind == "offer":
            require(self.hypotheses == self.manifest.workers, "All hypotheses must precede offers.")
            require(valid_text(e["fact"]), "Offer needs a valid fact identifier.")
            require(e["fact"] not in self.facts, "Fact identifiers must be unique.")
            recipients = string_set(e["recipients"],1)
            require(recipients <= self.manifest.workers and actor not in recipients,
                    "Address offers to registered workers other than the sender.")
            require(len(self.obligations) + len(recipients) <= 10000 // 3,
                    "Offer obligations exceed the audit event budget.")
            self.phase = Phase.EXCHANGE
            self.facts.add(e["fact"])
            self.obligations.update((eid,r) for r in recipients)
            self.inbound |= self.manifest.winner in recipients
        elif kind == "receipt":
            require(valid_text(e["offer"]), "Receipt needs a valid offer reference.")
            obligation = (e["offer"], actor)
            require(obligation in self.obligations and obligation not in self.received,
                    "Receipt must acknowledge an existing addressed offer exactly once.")
            self.receipts[eid] = obligation
            self.received.add(obligation)
        elif kind == "disposition":
            ref = e["receipt"]
            require(valid_text(ref) and ref in self.receipts and ref not in self.disposed,
                    "Disposition must refer to one previously undisposed receipt.")
            require(self.receipts[ref][1] == actor, "Disposition must be authored by its recipient.")
            require(type(e["outcome"]) is str and e["outcome"] in ("adopted","rejected"),
                    "Disposition outcome must be adopted or rejected.")
            require(valid_text(e["reason"],1000), "Provide a bounded disposition reason.")
            if actor == self.manifest.winner:
                require(e["artifact_sha256"] == self.digest, "Candidate worker must bind disposition to supplied artifact.")
            self.dispositions[eid] = (actor,e["artifact_sha256"])
            self.disposed.add(ref)
        elif kind == "verdict":
            ref = e["disposition"]
            require(valid_text(ref) and ref in self.dispositions and ref not in self.verified,
                    "Verdict must refer to one existing unverified disposition.")
            require(e["artifact_sha256"] == self.dispositions[ref][1], "Verdict artifact must match disposition.")
            require(e["passed"] is True, "Disposition must receive an explicit passing verdict.")
            self.verified.add(ref)
        elif kind == "candidate":
            require(self.phase is Phase.EXCHANGE and self.inbound,
                    "Candidate needs at least one addressed offer from another worker.")
            require(actor == self.manifest.winner, "Only designated candidate worker may submit.")
            require(self.hypotheses == self.manifest.workers and self.obligations == self.received,
                    "All offer recipients must acknowledge their offers before candidate submission.")
            require(self.disposed == self.receipts.keys() and self.verified == self.dispositions.keys(),
                    "Every receipt needs a disposition and every disposition a passing verdict.")
            require(e["artifact_sha256"] == self.digest, "Submitted candidate digest must match supplied artifact.")
            self.candidate = eid
            self.phase = Phase.CANDIDATE
        elif kind == "final_verify":
            require(self.phase is Phase.CANDIDATE and valid_text(e["candidate"]) and
                    e["candidate"] == self.candidate, "Final verification must refer to selected candidate.")
            require(e["artifact_sha256"] == self.digest, "Final verification must bind to actual candidate artifact.")
            require(exact_keys(e["checks"], set(self.manifest.criteria)) and
                    all(v is True for v in e["checks"].values()),
                    "Verify every declared criterion exactly once with true boolean results.")
            self.phase = Phase.FINAL
        self.ids.add(eid)

def audit_completion(manifest: Any, events: Any, artifact: bytes) -> dict[str,Any]:
    """Return first actionable blocker or a pass with digest; never expose input values."""
    index = None
    try:
        require(type(artifact) is bytes and 1 <= len(artifact) <= 1024*1024,
                "Provide nonempty artifact bytes of at most 1 MiB.")
        spec = Manifest.parse(manifest)
        require(type(events) is list and len(events) <= 10000,
                "Provide chronological event list with at most 10,000 entries.")
        gate = Gate(spec,hashlib.sha256(artifact).hexdigest())
        for index,event in enumerate(events,1):
            gate.consume(event)
        if gate.phase is not Phase.FINAL:
            index = None
            raise Invalid("Completion requires candidate submission and final verification.")
        return dict(status="PASS", blockers=[], candidate_sha256=gate.digest)
    except Invalid as exc:
        prefix = f"Event {index}: " if index is not None else ""
        return dict(status="BLOCKED", blockers=[prefix + str(exc)], candidate_sha256=None)
    except Exception:
        return dict(status="BLOCKED", blockers=["Invalid input or audit failure; inspect event schema."],
                    candidate_sha256=None)
