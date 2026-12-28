"""Optional local authenticated server barrier, not process/global isolation proof.

All guarded operations are serialized within this server instance. Legacy
Server, Journal, direct database access, external agent messages and alternative
servers remain outside its boundary; do not claim independent reasoning from
the presence of signed hypotheses alone.
"""
import threading,hmac,os
from completion_gate import Manifest
from journal_gate import _feed_prefix_envelopes
from transport_gate import Server,_request_shape,_feed_offset,_reject

def _inspect(manifest,envelopes):
    """Consume an already authenticated committed journal prefix."""
    parsed=Manifest.parse(manifest)
    initials={};tainted=False
    for env in envelopes:
        e=env["event"];a=e["actor"]
        if e["kind"]=="hypothesis":
            if a not in parsed.workers or a in initials or env["sequence"]!=1:
                tainted=True
            else:initials[a]=env
        elif len(initials)!=len(parsed.workers):
            tainted=True
    return parsed,initials,tainted

def inspect_prefix(manifest,authenticated_envelopes):
    """Status only. Caller must supply Journal.events() authenticated prefix."""
    parsed,initials,tainted=_inspect(manifest,authenticated_envelopes)
    return {"status":"TAINTED" if tainted else "OPEN" if set(initials)==parsed.workers else "LOCKED",
            "fixed_hypotheses":len(initials),"expected_hypotheses":len(parsed.workers),
            "actual_process_isolation_proven":False,"global_timestamp_proven":False}

class GuardedServer(Server):
    """Opt-in transport-compatible server with a live pre-hypothesis barrier."""
    def __init__(self,path,manifest,keys):
        super().__init__(path,manifest,keys)
        self._hypothesis_lock=threading.RLock()

    def _operate(self,actor,ch,request):
        # Base transport authenticates actor/challenge before invoking here.
        # Preserve base append/feed framing and signatures.
        _request_shape(request)
        with self._hypothesis_lock:
            if self._db_path is not None:
                st=os.stat(self._db_path)
                if (st.st_dev,st.st_ino)!=self._db_identity:return _reject()
            prefix=self._reader().events()
            parsed,initials,tainted=_inspect(self.manifest,prefix)
            if tainted:return _reject()
            opened=set(initials)==parsed.workers
            if request["op"]=="append":
                envelope=request["envelope"];event=envelope.get("event")
                if type(event) is not dict or event.get("actor")!=actor:return _reject()
                if event.get("kind")=="hypothesis":
                    if actor not in parsed.workers or envelope.get("sequence")!=1:return _reject()
                    if actor in initials and envelope!=initials[actor]:return _reject()
                    return super()._operate(actor,ch,request)
                if not opened:return _reject()
                return super()._operate(actor,ch,request)
            if opened:return super()._operate(actor,ch,request)
            if request["op"]!="feed" or actor not in parsed.workers:return _reject()
            # Read precisely the authenticated snapshot, not an unfiltered
            # second read; no other actor's hypothesis or offer can be returned.
            offset,anchor=_feed_offset(self.mh,actor,request["cursor"])
            visible=[initials[actor]] if actor in initials else []
            if offset>len(visible) or not hmac.compare_digest(anchor,_feed_prefix_envelopes(visible[:offset])):return _reject()
            return self._select_candidates(actor,ch,visible[offset:offset+request["limit"]],offset,True,anchor)
