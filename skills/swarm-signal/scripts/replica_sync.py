"""Offline committed-page exchange and relational replica. No network/auth claim."""
import hashlib
import json
import math
import os
import sqlite3
import time
from contextlib import contextmanager

try:
    from .signal_demo import _normalize, _json_wire
    from .competition_run import CompetitionRun
except ImportError:
    from signal_demo import _normalize, _json_wire
    from competition_run import CompetitionRun

MAX_CURSOR=(1<<63)-1
MAX_EVENTS=1000
MAX_BYTES=4*1024*1024
_DEFAULT=object()

def _sid(value):
    if type(value) is not str or not value.strip() or len(value)>100:
        raise ValueError("invalid source ID")
    try:value.encode("utf-8")
    except UnicodeError as exc:raise ValueError("invalid source ID") from exc
    return value

def _cursor(value):
    if type(value) is not int or not 0<=value<=MAX_CURSOR:
        raise ValueError("invalid cursor")
    return value

def _limit(value):
    if type(value) is not int or not 1<=value<=MAX_EVENTS:
        raise ValueError("invalid limit")
    return value

def _timestamp(value,default=True):
    if value is None and default:
        return time.time()
    if type(value) not in (int,float):
        raise ValueError("invalid timestamp")
    try:
        if not math.isfinite(value) or value<0:raise ValueError("invalid timestamp")
        return float(value)
    except OverflowError as exc:raise ValueError("invalid timestamp") from exc

def _digest(value):
    return hashlib.sha256(_json_wire(value).encode("ascii")).hexdigest()

def export_page(ledger,source_id,cursor=0,limit=100):
    """Read source high watermark and page from one consistent transaction."""
    _sid(source_id); _cursor(cursor); _limit(limit)
    # CompetitionRun extends DurableLedger but uses its own event table.
    table="competition_events" if isinstance(ledger,CompetitionRun) else "events"
    with ledger._transaction():
        high=ledger._db.execute(f"SELECT COALESCE(MAX(cursor),0) FROM {table}").fetchone()[0]
        if cursor>high:
            raise ValueError("cursor beyond source watermark")
        events=[]
        approximate=0
        for n,size in ledger._db.execute(
                f"SELECT cursor,length(wire) FROM {table} WHERE cursor>? ORDER BY cursor LIMIT ?",(cursor,limit)):
            # Read only a bounded amount of wire data, including a small
            # fixed overhead per cursor wrapper and final envelope.
            if size>MAX_BYTES or approximate+size+64>MAX_BYTES:
                if not events:raise ValueError("source event exceeds page byte bound")
                break
            wire=ledger._db.execute(f"SELECT wire FROM {table} WHERE cursor=?",(n,)).fetchone()[0]
            events.append({"cursor":n,"event":json.loads(wire)})
            approximate+=size+64
        # Shrink oversized pages without changing their source watermark.
        page={"version":1,"source_id":source_id,"from_cursor":cursor,
              "next_cursor":events[-1]["cursor"] if events else cursor,
              "high_watermark":high,"events":events}
        while events:
            page["sha256"]=_digest({k:v for k,v in page.items() if k!="sha256"})
            if len(_json_wire(page).encode("ascii"))<=MAX_BYTES:break
            if len(events)==1:raise ValueError("source event exceeds page byte bound")
            del events[max(1,len(events)//2):]
            page["next_cursor"]=events[-1]["cursor"]
        if "sha256" not in page:
            page["sha256"]=_digest(page)
    _validate(page)
    return page

def _validate(page):
    if type(page) is not dict or set(page)!={"version","source_id","from_cursor","next_cursor","high_watermark","events","sha256"}:
        raise ValueError("invalid page schema")
    if type(page["version"]) is not int or page["version"]!=1:
        raise ValueError("unsupported page version")
    sid=_sid(page["source_id"])
    start=_cursor(page["from_cursor"]); end=_cursor(page["next_cursor"]); high=_cursor(page["high_watermark"])
    items=page["events"]
    if type(items) is not list or len(items)>MAX_EVENTS or end-start!=len(items) or high<end:
        raise ValueError("invalid page range")
    if not items and end!=high:
        raise ValueError("heartbeat must reflect source watermark")
    digest=page["sha256"]
    if type(digest) is not str or len(digest)!=64:
        raise ValueError("invalid digest")
    if len(_json_wire(page).encode("ascii"))>MAX_BYTES:
        raise ValueError("page too large")
    if _digest({k:v for k,v in page.items() if k!="sha256"})!=digest:
        raise ValueError("page digest mismatch")
    rows=[]
    ids=set()
    for i,entry in enumerate(items,start+1):
        if type(entry) is not dict or set(entry)!={"cursor","event"} or type(entry["cursor"]) is not int or entry["cursor"]!=i:
            raise ValueError("noncontiguous page")
        wire,obj=_normalize(entry["event"])
        eid=obj["event_id"]
        if eid in ids:
            raise ValueError("duplicate event ID in page")
        ids.add(eid)
        rows.append((i,eid,wire))
    return sid,start,end,high,digest,rows

class Replica:
    """One local read model of preconfigured cooperating sources."""
    def __init__(self,path,sources=None,stale_after=_DEFAULT):
        ids=None
        if sources is not None:
            if type(sources) not in (list,tuple) or not sources:
                raise ValueError("trusted sources must be a nonempty list")
            ids=sorted(_sid(s) for s in sources)
            if len(set(ids))!=len(ids):
                raise ValueError("duplicate source")
        stale=None if stale_after is _DEFAULT else _timestamp(stale_after,False)
        if stale==0:raise ValueError("invalid stale threshold")
        if ids is None and not os.path.isfile(os.fspath(path)):
            raise ValueError("new replica needs trusted sources")
        self._pid=os.getpid()
        self._db=sqlite3.connect(os.fspath(path),timeout=5,isolation_level=None)
        try:
            self._db.execute("PRAGMA busy_timeout=5000")
            deadline=time.monotonic()+5
            while True:
                try:
                    if self._db.execute("PRAGMA journal_mode=WAL").fetchone()[0]!="wal":
                        raise ValueError("replica requires WAL capable disk")
                    break
                except sqlite3.OperationalError as exc:
                    if (getattr(exc,"sqlite_errorcode",0)&255) not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED) or time.monotonic()>=deadline:
                        raise
                    time.sleep(.01)
            self._db.execute("PRAGMA synchronous=FULL")
            with self._tx(True):
                self._db.execute("CREATE TABLE IF NOT EXISTS replica_config (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL, stale_after REAL NOT NULL)")
                self._db.execute("CREATE TABLE IF NOT EXISTS replica_sources (sid TEXT PRIMARY KEY, ack INTEGER NOT NULL DEFAULT 0, high INTEGER, gap_target INTEGER, last_received REAL)")
                self._db.execute("CREATE TABLE IF NOT EXISTS replica_receipts (sid TEXT NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(sid,digest))")
                self._db.execute("CREATE TABLE IF NOT EXISTS replica_events (cursor INTEGER PRIMARY KEY AUTOINCREMENT, sid TEXT NOT NULL, source_cursor INTEGER NOT NULL, event_id TEXT NOT NULL, wire TEXT NOT NULL, UNIQUE(sid,source_cursor), UNIQUE(sid,event_id))")
                row=self._db.execute("SELECT version,stale_after FROM replica_config WHERE id=1").fetchone()
                if row is None:
                    if ids is None:raise ValueError("new replica needs trusted sources")
                    self._stale=30.0 if stale is None else stale
                    self._db.execute("INSERT INTO replica_config VALUES(1,1,?)",(self._stale,))
                    self._db.executemany("INSERT INTO replica_sources(sid) VALUES(?)",((sid,) for sid in ids))
                else:
                    stored=[r[0] for r in self._db.execute("SELECT sid FROM replica_sources ORDER BY sid")]
                    if row[0]!=1 or (ids is not None and stored!=ids) or (stale is not None and row[1]!=stale):
                        raise ValueError("replica config mismatch")
                    ids=stored
                    self._stale=row[1]
                self._sources=frozenset(ids)
        except BaseException:
            self._db.close();self._db=None
            raise

    def _check(self):
        if self._db is None or os.getpid()!=self._pid:
            raise RuntimeError("replica closed or process changed")

    @contextmanager
    def _tx(self,write=False):
        self._check()
        self._db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self._db.execute("COMMIT")
        except BaseException:
            if self._db.in_transaction:self._db.execute("ROLLBACK")
            raise

    def _known(self,sid):
        _sid(sid)
        if sid not in self._sources:raise ValueError("untrusted source")

    def ingest(self,page,received_at=None):
        sid,start,end,high,digest,rows=_validate(page)
        received=_timestamp(received_at)
        self._known(sid)
        with self._tx(True):
            ack,watermark,gap,last=self._db.execute("SELECT ack,high,gap_target,last_received FROM replica_sources WHERE sid=?",(sid,)).fetchone()
            receipt=self._db.execute("SELECT 1 FROM replica_receipts WHERE sid=? AND digest=?",(sid,digest)).fetchone()
            if receipt is not None:
                # Exact historical retries are not proof of current contact.
                # Current heartbeat only refreshes the receive timestamp.
                if not rows and start==ack and high==ack:
                    self._db.execute("UPDATE replica_sources SET last_received=? WHERE sid=?",(max(received,last or 0),sid))
                return dict(accepted=False,ack=ack,reason="duplicate")
            if start<ack:
                raise ValueError("overlap or conflicting historical page")
            for _,eid,_ in rows:
                if self._db.execute("SELECT 1 FROM replica_events WHERE sid=? AND event_id=?",(sid,eid)).fetchone():
                    raise ValueError("conflicting source event identity")
            new_high=max(high,watermark or 0)
            stamp=max(received,last or 0)
            if start>ack:
                self._db.execute("UPDATE replica_sources SET high=?,gap_target=?,last_received=? WHERE sid=?",
                                 (new_high,max(start,gap or 0),stamp,sid))
                return dict(accepted=False,ack=ack,reason="gap")
            try:
                self._db.executemany("INSERT INTO replica_events(sid,source_cursor,event_id,wire) VALUES(?,?,?,?)",
                                     ((sid,n,eid,wire) for n,eid,wire in rows))
            except sqlite3.IntegrityError as exc:
                raise ValueError("conflicting source event identity") from exc
            self._db.execute("INSERT INTO replica_receipts VALUES(?,?)",(sid,digest))
            self._db.execute("UPDATE replica_sources SET ack=?,high=?,gap_target=?,last_received=? WHERE sid=?",
                             (end,new_high,gap if gap is not None and gap>end else None,stamp,sid))
            return dict(accepted=True,ack=end,reason="committed")

    def status(self,now=None):
        now=_timestamp(now)
        with self._tx():
            sources={}
            for sid,ack,high,gap,last in self._db.execute("SELECT sid,ack,high,gap_target,last_received FROM replica_sources ORDER BY sid"):
                sync="unknown" if high is None else "gap" if gap is not None and ack<gap else "behind" if ack<high else "current"
                freshness="unknown" if last is None else "stale" if now-last>self._stale else "fresh"
                sources[sid]=dict(ack=ack,high_watermark=high,status=sync,freshness=freshness,last_received=last)
            return {"sources":sources}

    def read(self,source_id,cursor=0,limit=100):
        self._known(source_id);_cursor(cursor);_limit(limit)
        with self._tx():
            rows=[dict(cursor=n,event=json.loads(wire)) for n,wire in self._db.execute(
                "SELECT source_cursor,wire FROM replica_events WHERE sid=? AND source_cursor>? ORDER BY source_cursor LIMIT ?",(source_id,cursor,limit))]
        return {"events":rows,"next_cursor":rows[-1]["cursor"] if rows else cursor}

    def observe(self,cursor=0,limit=100):
        _cursor(cursor);_limit(limit)
        with self._tx():
            rows=[dict(cursor=n,source_id=sid,source_cursor=sc,event=json.loads(wire)) for n,sid,sc,wire in self._db.execute(
                "SELECT cursor,sid,source_cursor,wire FROM replica_events WHERE cursor>? ORDER BY cursor LIMIT ?",(cursor,limit))]
        return {"events":rows,"next_cursor":rows[-1]["cursor"] if rows else cursor}

    def checkpoint(self):
        return self.status()

    def close(self):
        if self._db is not None:
            self._check();self._db.close();self._db=None

    def __enter__(self):
        self._check();return self

    def __exit__(self,*args):
        self.close()
