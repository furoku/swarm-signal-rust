"""Persistent competition acceptance protocol; does not execute or attest artifacts."""
import base64
import copy
import hashlib
import os
import sqlite3
import json

try:
    from .durable_signal import DurableLedger, MAX_CURSOR, MAX_PAGE_SIZE
    from .signal_demo import Ledger, event, _normalize, _json_wire
except ImportError:
    from durable_signal import DurableLedger, MAX_CURSOR, MAX_PAGE_SIZE
    from signal_demo import Ledger, event, _normalize, _json_wire

MAX_ARTIFACT = 1024 * 1024

def _text(value, maximum):
    if type(value) is not str or not value.strip() or len(value)>maximum:
        raise ValueError("invalid text")
    return value

def _spec(value):
    keys = {'goal','lanes','verifiers','criteria','budget'}
    if type(value) is not dict or set(value)!=keys:
        raise ValueError("invalid competition spec")
    result={'goal':_text(value['goal'],1000), 'budget':value['budget']}
    Ledger(result['budget'])
    for k in ('lanes','verifiers','criteria'):
        seq=value[k]
        if type(seq) is not list or not 1<=len(seq)<=1000:
            raise ValueError("invalid competition list")
        values=[_text(x,200) for x in seq]
        if len(set(values))!=len(values):
            raise ValueError("duplicate competition identifier")
        result[k]=values
    if set(result['lanes']) & set(result['verifiers']):
        raise ValueError("verifier must be independent")
    return result

class CompetitionRun(DurableLedger):
    """One immutable spec and single chronological log; blob belongs to event row.

    Metadata wire is canonical JSON; artifact bytes have a canonical base64
    representation in the same immutable event row, never another table.
    Projection replays only the metadata column: large artifacts are fetched
    one at a time, verified against the recorded hash.
    """
    def __init__(self,path,spec=None):
        given=_spec(spec) if spec is not None else None
        self._pid=os.getpid()
        self._db=sqlite3.connect(os.fspath(path),timeout=5,isolation_level=None)
        self._cursor=0
        self._projection=None
        self._artifacts={}
        try:
            self._db.execute("PRAGMA busy_timeout=5000")
            self._enable_wal()
            self._db.execute("PRAGMA synchronous=FULL")
            with self._transaction(write=True):
                self._db.execute("CREATE TABLE IF NOT EXISTS competition_manifest(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL,spec TEXT NOT NULL)")
                self._db.execute("CREATE TABLE IF NOT EXISTS competition_events(cursor INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT UNIQUE NOT NULL,wire TEXT NOT NULL,artifact_b64 BLOB)")
                # Avoid full blob reads/index scans to refresh only metadata.
                self._db.execute("CREATE INDEX IF NOT EXISTS competition_projection ON competition_events(cursor,event_id,wire)")
                row=self._db.execute("SELECT version,spec FROM competition_manifest WHERE id=1").fetchone()
                if row is None:
                    if given is None: raise ValueError("new run requires spec")
                    self._db.execute("INSERT INTO competition_manifest VALUES(1,1,?)",(_json_wire(given),))
                    self._spec=given
                else:
                    if row[0]!=1: raise ValueError("unsupported competition schema")
                    self._spec=_spec(json.loads(row[1]))
                    if given is not None and given!=self._spec:
                        raise ValueError("stored spec cannot be overridden")
                self._budget=self._spec['budget']
        except BaseException:
            self._db.close(); self._db=None; raise

    def _refresh(self):
        if self._projection is None:
            self._projection=Ledger(self._budget)
            self._cursor=0
            self._artifacts={}
        for cursor,eid,wire in self._db.execute(
            "SELECT cursor,event_id,wire FROM competition_events INDEXED BY competition_projection WHERE cursor>? ORDER BY cursor",
            (self._cursor,)):
            item=json.loads(wire)
            if item.get('event_id')!=eid or not self._projection.append(item):
                raise ValueError("invalid competition event log")
            if item['kind']=='candidate':
                cid=item['candidate']
                self._artifacts.setdefault(cid,(cursor, {'candidate':cid,'lane':item['worker'],'sha256':item['sha256'],'size':item['size'],'evidence':item['evidence']}))
            self._cursor=cursor
        return self._projection

    def _commit(self,item,validate,blob=None):
        wire,item=_normalize(item)
        with self._transaction(write=True):
            p=self._refresh()
            old=self._db.execute("SELECT wire,artifact_b64 FROM competition_events WHERE event_id=?",(item['event_id'],)).fetchone()
            if old is not None:
                if old!=(wire,blob): raise ValueError("conflicting duplicate event")
                return False
            validate(p)
            if not p.append(item): raise ValueError("unexpected duplicate")
            self._cursor=self._db.execute("INSERT INTO competition_events(event_id,wire,artifact_b64) VALUES(?,?,?)",
                (item['event_id'],wire,blob)).lastrowid
            if item['kind']=='candidate':
                cid=item['candidate']
                self._artifacts.setdefault(cid,(self._cursor,{'candidate':cid,'lane':item['worker'],'sha256':item['sha256'],'size':item['size'],'evidence':item['evidence']}))
            return True

    def append(self,event):
        raise TypeError("use competition protocol methods")

    def _lane(self,lane):
        if type(lane) is not str or lane not in self._spec['lanes']:
            raise ValueError("unregistered lane")

    def dispatch(self,lane,sequence,units=0):
        self._lane(lane)
        def check(p):
            if p.stop_requested or lane in p._workers: raise ValueError("lane not dispatchable")
        return self._commit(event(lane,'started',sequence,units=units),check)

    def submit(self,lane,sequence,candidate,artifact,evidence,units=0):
        self._lane(lane)
        _text(candidate,200); _text(evidence,10000)
        if type(artifact) is not bytes or not 1<=len(artifact)<=MAX_ARTIFACT:
            raise ValueError("invalid artifact bytes")
        sha=hashlib.sha256(artifact).hexdigest()
        def check(p):
            if p.stop_requested or p._workers.get(lane)!='running':
                raise ValueError("lane is not running")
            if candidate in self._artifacts:
                raise ValueError("candidate identity already submitted")
        accepted=self._commit(event(lane,'candidate',sequence,candidate=candidate,
                         evidence=evidence,sha256=sha,size=len(artifact),units=units),
                         check,base64.b64encode(artifact))
        return {'accepted':accepted,'sha256':sha}

    def _checked_artifact(self,candidate):
        """Read and hash the bounded payload within the caller transaction."""
        if candidate not in self._artifacts: raise KeyError(candidate)
        cursor,meta=self._artifacts[candidate]
        # Reject oversized or non-blob corruption without allocating it.
        row=self._db.execute(
            "SELECT CASE WHEN typeof(artifact_b64)='blob' AND length(artifact_b64)<=? "
            "THEN artifact_b64 ELSE NULL END FROM competition_events WHERE cursor=?",
            (4*((MAX_ARTIFACT+2)//3),cursor)).fetchone()
        try:
            data=base64.b64decode(row[0],validate=True)
        except (ValueError,TypeError,IndexError) as exc:
            raise ValueError("invalid artifact encoding") from exc
        if (not 1<=len(data)<=MAX_ARTIFACT or len(data)!=meta['size']
                or hashlib.sha256(data).hexdigest()!=meta['sha256']):
            raise ValueError("artifact digest mismatch")
        return data

    def get_artifact(self,candidate):
        _text(candidate,200)
        with self._transaction():
            self._refresh()
            return self._checked_artifact(candidate)

    def verify(self,verifier,sequence,candidate,sha256,checks,evidence,units=0):
        if type(verifier) is not str or verifier not in self._spec['verifiers']:
            raise ValueError("unregistered verifier")
        _text(candidate,200); _text(evidence,10000)
        if type(sha256) is not str or len(sha256)!=64 or any(c not in '0123456789abcdef' for c in sha256):
            raise ValueError("invalid artifact digest")
        if type(checks) is not dict or set(checks)!=set(self._spec['criteria']) or any(type(x) is not bool for x in checks.values()):
            raise ValueError("checks must match exact criteria")
        def check(p):
            if candidate not in self._artifacts or self._artifacts[candidate][1]['sha256']!=sha256:
                raise ValueError("unknown candidate or digest mismatch")
            self._checked_artifact(candidate)
        return self._commit(event(verifier,'verified',sequence,candidate=candidate,
            sha256=sha256,checks=checks,passed=all(checks.values()),evidence=evidence,units=units),check)

    def finish(self,lane,sequence,outcome='finished',evidence=None,units=0):
        self._lane(lane)
        if outcome not in ('finished','failed','stop_ack'):
            raise ValueError("invalid finish state")
        if evidence is not None: _text(evidence,10000)
        extra={'evidence':evidence} if evidence is not None else {}
        if outcome=='failed' and evidence is None:
            extra={'evidence':'failure (no evidence supplied)'}
        def check(p):
            if lane not in p._workers: raise ValueError("lane not dispatched")
            if p._workers[lane]!='running': raise ValueError("lane already terminal")
            if outcome=='stop_ack' and not p.stop_requested:
                raise ValueError("stop has not been requested")
        return self._commit(event(lane,outcome,sequence,units=units,**extra),check)

    def status(self):
        with self._transaction():
            result=self._refresh().status()
            result['spec']=copy.deepcopy(self._spec)
            result['artifacts']={k:copy.deepcopy(v[1]) for k,v in self._artifacts.items()}
            return result

    def report(self):
        return self.status()

    def observe(self,cursor=0,limit=100):
        if type(cursor) is not int or not 0<=cursor<=MAX_CURSOR: raise ValueError("invalid cursor")
        if type(limit) is not int or not 1<=limit<=MAX_PAGE_SIZE: raise ValueError("invalid limit")
        with self._transaction():
            items=[{'cursor':n,'event':json.loads(wire)} for n,wire in self._db.execute(
                "SELECT cursor,wire FROM competition_events WHERE cursor>? ORDER BY cursor LIMIT ?",(cursor,limit))]
        return {'events':items,'next_cursor':items[-1]['cursor'] if items else cursor}
    def events_after(self,cursor=0,limit=100):
        return self.observe(cursor,limit)
