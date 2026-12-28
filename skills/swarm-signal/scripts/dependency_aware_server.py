"""Opt-in local dependency precheck; legacy authenticated transport unchanged.

Missing cross-actor references are not persisted or reordered. The old
REJECTED response means retry/reconcile the exact envelope; it cannot prove
lack of commit after transport uncertainty. Actor-local GAP remains the
original persisted pending status. Only one server instance is serialized;
legacy servers, direct Journal/SQLite writers and external effects are outside.
"""
import os,threading
from completion_gate import Manifest
from transport_gate import Server,_request_shape,_reject

class _DependencyState:
    def __init__(self):
        self.events={};self.receipt_slots=set();self.disposed=set();self.verified=set();self.finalized=set()

    def check(self,e):
        """Return READY, MISSING, or CONFLICT on exact prior references."""
        kind=e["kind"];actor=e["actor"]
        if kind=="receipt":
            ref=e["offer"];prior=self.events.get(ref)
            if prior is None:return "MISSING"
            p=prior["event"]
            if p["kind"]!="offer" or actor not in p["recipients"] or (ref,actor) in self.receipt_slots:return "CONFLICT"
        elif kind=="disposition":
            ref=e["receipt"];prior=self.events.get(ref)
            if prior is None:return "MISSING"
            p=prior["event"]
            if p["kind"]!="receipt" or p["actor"]!=actor or ref in self.disposed:return "CONFLICT"
        elif kind=="verdict":
            ref=e["disposition"];prior=self.events.get(ref)
            if prior is None:return "MISSING"
            p=prior["event"]
            if p["kind"]!="disposition" or p["artifact_sha256"]!=e["artifact_sha256"] or ref in self.verified:return "CONFLICT"
        elif kind=="final_verify":
            ref=e["candidate"];prior=self.events.get(ref)
            if prior is None:return "MISSING"
            p=prior["event"]
            if p["kind"]!="candidate" or p["artifact_sha256"]!=e["artifact_sha256"] or ref in self.finalized:return "CONFLICT"
        return "READY"

    def add(self,env):
        e=env["event"];kind=e["kind"]
        self.events[e["id"]]=env
        if kind=="receipt":self.receipt_slots.add((e["offer"],e["actor"]))
        elif kind=="disposition":self.disposed.add(e["receipt"])
        elif kind=="verdict":self.verified.add(e["disposition"])
        elif kind=="final_verify":self.finalized.add(e["candidate"])

def _inspect(manifest,envelopes):
    # Existing Journal.events() provides the authenticated chronological prefix.
    # This checker only adds exact dependency semantics, not complete audit.
    Manifest.parse(manifest);state=_DependencyState()
    for env in envelopes:
        e=env["event"]
        if e["id"] in state.events or state.check(e)!="READY":return state,False
        state.add(env)
    return state,True

def inspect_prefix(manifest,authenticated_envelopes):
    """Status for an already-authenticated committed Journal.events() prefix."""
    state,valid=_inspect(manifest,authenticated_envelopes)
    return {"status":"VALID" if valid else "TAINTED","valid_prefix_events":len(state.events),
            "global_order_repaired":False,"external_effect_attested":False}

class DependencyAwareServer(Server):
    """Use instead of Server only when all participants use this instance."""
    def __init__(self,path,manifest,keys):
        super().__init__(path,manifest,keys);self._dependency_lock=threading.RLock()

    def _operate(self,actor,ch,request):
        _request_shape(request)
        with self._dependency_lock:
            if self._db_path is not None:
                st=os.stat(self._db_path)
                if (st.st_dev,st.st_ino)!=self._db_identity:return _reject()
            reader=self._reader()
            state,valid=_inspect(self.manifest,reader.events())
            if not valid:return _reject()
            if request["op"]!="append":return super()._operate(actor,ch,request)
            env=request["envelope"];event=env.get("event")
            if type(event) is not dict or event.get("actor")!=actor:return _reject()
            # Existing signature and event-schema verification, before deciding
            # whether a reference is satisfied. Base append rechecks at commit.
            reader._verify(env)
            old=state.events.get(event["id"])
            if old is not None:
                if old!=env:return _reject()
                return super()._operate(actor,ch,request) # same committed ID remains idempotent
            if state.check(event)!="READY":return _reject() # deferred or conflict, no write
            return super()._operate(actor,ch,request)
