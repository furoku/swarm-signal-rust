"""Audit current warning evidence using an independent state machine per alias."""
from collections import defaultdict


def _require(condition, context):
    if not condition:
        raise ValueError(context)


def _mapping(value):
    _require(type(value) is dict, "expected mapping")
    return value


def _list(value):
    _require(type(value) is list, "expected list")
    return value


def _string(value):
    _require(type(value) is str and bool(value.strip()), "expected nonblank text")
    return value


def _sha(value):
    _string(value)
    _require(len(value) == 64 and all(c in "0123456789abcdefABCDEF" for c in value), "invalid SHA256")


def _rows(data, key, size, boolean_index=None):
    for row in _list(data.get(key)):
        _require(type(row) is list and len(row) == size, "invalid " + key + " row")
        for i, value in enumerate(row):
            if i == boolean_index:
                _require(type(value) is bool, "expected exact boolean")
            else:
                _string(value)
        yield row


def _cursor(value):
    _require(type(value) is list and len(value) == 2
             and all(type(x) is int and x >= 0 for x in value), "invalid cursor")
    return list(value)


class _SourceMachine:
    def __init__(self):
        self.transitions = []
        self.last = None
        self.verified = set()
        self.events = {}
        self.facts = {}

    def consume(self, index, state):
        _mapping(state)
        status = state.get("status")
        _string(state.get("observed_at"))
        _require(status in ("observed", "unavailable"), "invalid source status")
        if status == "observed":
            _require(state.get("last_known") is None, "observed with stale data")
            warnings = self._project(_mapping(state.get("current")))
            known = None
        else:
            _require("current" in state and state["current"] is None, "unavailable with current data")
            warnings = None
            known = state.get("last_known")
            if known is not None:
                _mapping(known)
                known = {"observed_at": _string(known.get("observed_at")),
                         "cursor": _cursor(_mapping(known.get("data")).get("cursor"))}
        signature = (status, warnings, known)
        if signature != self.last:
            self.transitions.append({"frame": index, "status": status,
                                     "warnings": warnings, "last_known": known})
            self.last = signature

    def _project(self, current):
        local_events = set()
        offers, receipts, adoptions = {}, {}, {}
        receipt_by_pair = {}
        attached_adoptions, attached_verdicts = defaultdict(list), defaultdict(list)

        def register(kind, event, row):
            _require(event not in local_events, "duplicate event ID")
            local_events.add(event)
            identity = (kind, tuple(row))
            _require(event not in self.events or self.events[event] == identity,
                     "conflicting event ID in source history")
            self.events[event] = identity

        for row in _rows(current, "offers", 7):
            fact, event, producer, topic, claim, ref, sha = row
            _sha(sha)
            register("offer", event, row)
            _require(fact not in offers, "duplicate fact ID")
            _require(fact not in self.facts or self.facts[fact] == event, "conflicting fact ID")
            self.facts[fact] = event
            offers[fact] = row

        for row in _rows(current, "receipts", 3):
            event, recipient, fact = row
            register("receipt", event, row)
            _require(fact in offers, "receipt without offer")
            pair = (fact, recipient)
            _require(pair not in receipt_by_pair, "duplicate receipt pair")
            receipt_by_pair[pair] = event
            receipts[event] = row

        for row in _rows(current, "adoptions", 6):
            event, recipient, receipt, sha, evidence, outcome = row
            _sha(sha)
            register("adoption", event, row)
            _require(outcome in ("adopted", "rejected"), "invalid adoption outcome")
            _require(receipt in receipts and receipts[receipt][1] == recipient,
                     "adoption lacks exact receipt")
            adoptions[event] = row
            attached_adoptions[receipt].append((event, outcome))

        for row in _rows(current, "verdicts", 5, boolean_index=3):
            event, verifier, adoption, passed, proof = row
            register("verdict", event, row)
            _require(adoption in adoptions, "verdict lacks exact adoption")
            attached_verdicts[adoption].append([event, passed])

        result = []
        seen_facts = set()
        for warning in _list(current.get("warnings")):
            _mapping(warning)
            fact = _string(warning.get("fact"))
            _require(fact in offers and fact not in seen_facts, "invalid or duplicate warning fact")
            seen_facts.add(fact)
            _, offer, producer, _, _, ref, sha = offers[fact]
            seen_recipients = set()
            for pair in _list(warning.get("eligible_receipts")):
                _require(type(pair) is list and len(pair) == 2, "invalid warning receipt")
                recipient, receipt = pair
                _string(recipient)
                _require(recipient != producer, "warning recipient is originating producer")
                _require(recipient not in seen_recipients, "duplicate warning recipient")
                seen_recipients.add(recipient)
                if receipt is not None:
                    _string(receipt)
                _require(receipt_by_pair.get((fact, recipient)) == receipt, "warning lacks exact receipt")
                disposition = []
                for adoption, outcome in sorted(attached_adoptions.get(receipt, [])):
                    verdicts = sorted(attached_verdicts.get(adoption, []))
                    disposition.append([adoption, outcome, verdicts])
                    if outcome == "adopted":
                        for verdict, passed in verdicts:
                            if passed:
                                self.verified.add((fact, recipient, adoption, verdict))
                result.append([fact, offer, producer, recipient, receipt, ref, sha, disposition])
        return sorted(result, key=lambda r: (r[0], r[3]))


def audit(frames, source=None):
    """Return source-local transitions and distinct historical verified warnings.

    Validate all frames before selecting a source, preserving the original
    safety checks and global frame indices even when filtering the output.
    """
    if source is not None:
        _string(source)
    machines = {}
    try:
        iterator = iter(frames)
    except TypeError as error:
        raise ValueError("expected iterable of frames") from error
    _require(not isinstance(frames, (str, bytes, dict)), "expected iterable of frames")
    for index, frame in enumerate(iterator):
        sources = _mapping(_mapping(frame).get("sources"))
        for alias, state in sources.items():
            _string(alias)
            machine = machines.setdefault(alias, _SourceMachine())
            machine.consume(index, state)
    if source is not None:
        _require(source in machines, "unknown source")
        machines = {source: machines[source]}
    return {"sources": {alias: machine.transitions for alias, machine in sorted(machines.items())},
            "verified_ever_observed": [list((alias,) + key) for alias, machine in sorted(machines.items())
                                       for key in sorted(machine.verified)]}
