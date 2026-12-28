"""Read-only local observation CLI. Does not authenticate an entire event log."""
import argparse
import base64
import hashlib
import json
import os
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import sys
import time

try:
    from .competition_run import _spec, _text, MAX_ARTIFACT
    from .signal_demo import Ledger, _normalize
    from .replica_sync import _timestamp, _sid
except ImportError:
    from competition_run import _spec, _text, MAX_ARTIFACT
    from signal_demo import Ledger, _normalize
    from replica_sync import _timestamp, _sid

MAX_CURSOR=2**63-1
KINDS=('started','candidate','verified','finished','failed','stop_ack')
BASE={'event_id','worker','kind','sequence','units'}

class ArgumentError(ValueError):
    pass

class Parser(argparse.ArgumentParser):
    def error(self,message):
        raise ArgumentError("invalid arguments")

def require(ok):
    if not ok:
        raise ValueError("invalid database")

def known(ok):
    if not ok:
        raise ArgumentError("invalid arguments")

def digest_ok(value):
    return type(value) is str and len(value)==64 and all(c in '0123456789abcdef' for c in value)

def normalize(eid,wire):
    require(type(wire) is str)
    canonical,item=_normalize(json.loads(wire))
    require(canonical==wire and eid==item['event_id'])
    return item

def require_tables(db,names):
    for name in names:
        require(db.execute("SELECT type FROM sqlite_master WHERE name=?",(name,)).fetchone()==('table',))

def page(rows,cursor,limit,match=lambda x:True):
    examined=rows[:limit]
    return {'events':[r for r in examined if match(r)],
            'next_cursor':examined[-1]['cursor'] if examined else cursor}

def artifact(db,cursor,meta):
    row=db.execute("SELECT CASE WHEN typeof(artifact_b64)='blob' AND length(artifact_b64)<=? THEN artifact_b64 ELSE NULL END FROM competition_events WHERE cursor=?",
                   (4*((MAX_ARTIFACT+2)//3),cursor)).fetchone()
    require(row is not None and type(row[0]) is bytes)
    raw=base64.b64decode(row[0],validate=True)
    require(base64.b64encode(raw)==row[0] and len(raw)==meta['size'] and hashlib.sha256(raw).hexdigest()==meta['sha256'])

def competition(db):
    require_tables(db,['competition_manifest','competition_events'])
    rows=db.execute("SELECT id,version,spec FROM competition_manifest").fetchall()
    require(len(rows)==1 and rows[0][:2]==(1,1))
    spec=_spec(json.loads(rows[0][2]))
    ledger=Ledger(spec['budget'])
    candidates={}
    receipts={}
    all_rows=[]
    lanes=set(spec['lanes']); verifiers=set(spec['verifiers'])
    for n,eid,wire,has_blob in db.execute(
            "SELECT cursor,event_id,wire,artifact_b64 IS NOT NULL FROM competition_events ORDER BY cursor"):
        require(n==len(all_rows)+1)
        e=normalize(eid,wire)
        kind=e['kind']; worker=e['worker']
        require(kind in KINDS and BASE.issubset(e))
        if kind=='verified':
            require(worker in verifiers and set(e)==BASE|{'candidate','sha256','checks','passed','evidence'} and not has_blob)
            cid=e['candidate']; checks=e['checks']
            require(cid in candidates and candidates[cid]['sha256']==e['sha256'])
            require(type(checks) is dict and set(checks)==set(spec['criteria']) and all(type(v) is bool for v in checks.values()))
            require(e['passed']==all(checks.values()))
            _text(e['evidence'],10000)
            receipts.setdefault(cid,[]).append({'cursor':n,'event':e})
        else:
            require(worker in lanes)
            state=ledger._workers.get(worker)
            if kind=='started':
                require(set(e)==BASE and not has_blob and state is None and not ledger.stop_requested)
            elif kind=='candidate':
                require(set(e)==BASE|{'candidate','evidence','sha256','size'} and has_blob and state=='running' and not ledger.stop_requested)
                cid=_text(e['candidate'],200)
                _text(e['evidence'],10000)
                require(cid not in candidates and digest_ok(e['sha256']) and type(e['size']) is int and 1<=e['size']<=MAX_ARTIFACT)
                meta={k:e[k] for k in ('candidate','sha256','size','evidence')}
                meta['lane']=worker
                artifact(db,n,meta)
                candidates[cid]=meta
            else:
                require(state=='running' and not has_blob and set(e) in (BASE,BASE|{'evidence'}))
                if 'evidence' in e:_text(e['evidence'],10000)
                if kind=='failed':require('evidence' in e)
                if kind=='stop_ack':require(ledger.stop_requested)
        require(ledger.append(e))
        all_rows.append({'cursor':n,'event':e})
    s=ledger.status()
    s['spec']=spec
    s['artifacts']=candidates
    return s,all_rows,receipts

def replica(db,now):
    require_tables(db,['replica_config','replica_sources','replica_events','replica_receipts'])
    conf=db.execute("SELECT id,version,stale_after FROM replica_config").fetchall()
    require(len(conf)==1 and conf[0][:2]==(1,1))
    stale=_timestamp(conf[0][2],False); require(stale>0)
    sources={}
    seen={}
    ids={}
    for sid,ack,high,gap,last in db.execute("SELECT sid,ack,high,gap_target,last_received FROM replica_sources ORDER BY sid"):
        _sid(sid)
        require(sid not in sources and type(ack) is int and 0<=ack<=MAX_CURSOR)
        require(high is None or (type(high) is int and ack<=high<=MAX_CURSOR))
        require(gap is None or (type(gap) is int and high is not None and ack<gap<=high))
        require(high is not None or (ack==0 and gap is None))
        require((high is None)==(last is None))
        if last is not None:_timestamp(last,False)
        sync="unknown" if high is None else "gap" if gap is not None else "behind" if ack<high else "current"
        freshness="unknown" if last is None else "stale" if now-last>stale else "fresh"
        sources[sid]=dict(ack=ack,high_watermark=high,status=sync,freshness=freshness,last_received=last)
        seen[sid]=0; ids[sid]=set()
    require(bool(sources))
    rows=[]
    for n,sid,sc,eid,wire in db.execute("SELECT cursor,sid,source_cursor,event_id,wire FROM replica_events ORDER BY cursor"):
        require(n==len(rows)+1 and sid in sources and sc==seen[sid]+1 and eid not in ids[sid])
        item=normalize(eid,wire)
        seen[sid]=sc;ids[sid].add(eid)
        rows.append({'cursor':n,'source_id':sid,'source_cursor':sc,'event':item})
    require(all(seen[sid]==s['ack'] for sid,s in sources.items()))
    for sid,digest in db.execute("SELECT sid,digest FROM replica_receipts"):
        require(sid in sources and digest_ok(digest))
    return sources,rows

def redact(value,sensitive=False):
    if isinstance(value,dict):
        return {k:redact(v,sensitive or k in {'goal','evidence','summary'}) for k,v in value.items()}
    if isinstance(value,list):
        return [redact(v,sensitive) for v in value]
    return '[redacted]' if sensitive and isinstance(value,str) else value

def execute(db,a):
    command=a.command
    if command in ('sources','replica-timeline'):
        now=_timestamp(a.now) if command=='sources' else time.time()
        sources,rows=replica(db,now)
        if command=='sources':
            return {'sources':sources}
        if a.source is not None:
            known(a.source in sources)
            rows=[dict(cursor=r['source_cursor'],source_id=r['source_id'],source_cursor=r['source_cursor'],event=r['event'])
                  for r in rows if r['source_id']==a.source and r['source_cursor']>a.cursor]
        else:rows=[r for r in rows if r['cursor']>a.cursor]
        return page(rows,a.cursor,a.limit)
    s,rows,receipts=competition(db)
    workers=s['workers']; spec=s['spec']; candidates=s['artifacts']
    lanes={lane:workers.get(lane,'not-started') for lane in spec['lanes']}
    budget={k:s[k] for k in ('units','budget','stop_reason')}
    budget['remaining']=None if s['budget'] is None else s['budget']-s['units']
    pending={k:s[k] for k in ('pending_stop','stop_requested')}
    winner={'winner':s['winner'],'metadata':candidates.get(s['winner'])}
    if command=='status':return s
    if command=='lanes':return {'lanes':lanes}
    if command=='budget':return budget
    if command=='pending':return pending
    if command=='candidates':return {'artifacts':candidates}
    if command=='winner':return winner
    if command=='report':return {'status':s,'lanes':lanes,'budget':budget,'pending':pending,'candidates':candidates,'winner':winner}
    if command=='audit':return {'valid':True,'event_count':len(rows),'winner':s['winner']}
    if command=='proof':
        known(a.candidate in candidates)
        return {'metadata':candidates[a.candidate],'receipts':receipts.get(a.candidate,[]),'valid_artifact':True}
    if command=='timeline':
        if a.lane is not None:known(a.lane in spec['lanes'] or a.lane in spec['verifiers'])
        if a.candidate is not None:known(a.candidate in candidates)
        def match(r):
            e=r['event']
            return ((a.lane is None or e['worker']==a.lane)
                    and (a.kind is None or e['kind']==a.kind)
                    and (a.candidate is None or e.get('candidate')==a.candidate))
    else:
        def match(r):return r['event']['kind']=='failed'
    return page([r for r in rows if r['cursor']>a.cursor],a.cursor,a.limit,match)

def parse(argv):
    parser=Parser(description=__doc__)
    parser.add_argument('--db',required=True)
    parser.add_argument('--redact',action='store_true')
    sub=parser.add_subparsers(dest='command',required=True)
    for cmd in ('status','lanes','budget','pending','candidates','winner','timeline','failures','proof','audit','sources','replica-timeline','report'):
        p=sub.add_parser(cmd)
        p.add_argument('--redact',action='store_true',default=argparse.SUPPRESS,
                       help='Hide goal/evidence/summary strings only; not a general PII scrub.')
        if cmd in ('timeline','failures','replica-timeline'):
            p.add_argument('--cursor',type=int,default=0)
            p.add_argument('--limit',type=int,default=100)
        if cmd=='timeline':
            p.add_argument('--lane')
            p.add_argument('--kind',choices=KINDS)
            p.add_argument('--candidate')
        if cmd=='proof':p.add_argument('--candidate',required=True)
        if cmd=='sources':p.add_argument('--now',type=float)
        if cmd=='replica-timeline':p.add_argument('--source')
    a=parser.parse_args(argv)
    if hasattr(a,'cursor'):known(0<=a.cursor<=MAX_CURSOR and 1<=a.limit<=1000)
    if hasattr(a,'now') and a.now is not None:
        try:_timestamp(a.now,False)
        except ValueError:raise ArgumentError("invalid arguments")
    return a

def fingerprint(path):
    """Filesystem stability token; never opens SQLite beside source DB."""
    try:
        st=path.stat(follow_symlinks=False)
    except FileNotFoundError:
        return None
    require(stat.S_ISREG(st.st_mode))
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns

def copy_stable(source,destination,signature):
    fd=os.open(source,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0))
    with os.fdopen(fd,"rb") as reader,destination.open("wb") as writer:
        st=os.fstat(reader.fileno())
        if not stat.S_ISREG(st.st_mode) or (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)!=signature:
            raise OSError("source changed")
        remaining=signature[2]
        while remaining:
            block=reader.read(min(1024*1024,remaining))
            if not block:
                raise OSError("source shortened")
            writer.write(block)
            remaining-=len(block)
        st=os.fstat(reader.fileno())
        if (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)!=signature:
            raise OSError("source changed")

@contextmanager
def isolated_snapshot(path):
    """Optimistic stable DB/WAL image, reconstructed SHM in private directory.

    A live SQLite connection in mode=ro can create or update source sidecars.
    Instead sample both data files, copy only the sampled byte extents, and
    compare identity, length and change times before/after the whole copy.
    A concurrent modification causes bounded retry or rejection, never
    immutable=1 on live source files. WAL recovery handles partial/uncommitted
    frames in the copied stable image using SQLite's own checksums/commit rules.
    This assumes a normal local filesystem with reliable nanosecond stat
    metadata; it is not a snapshot guarantee against a malicious OS.
    """
    wal=Path(str(path)+"-wal")
    journal=Path(str(path)+"-journal")
    with tempfile.TemporaryDirectory(prefix="swarm-readonly-") as tmp:
        target=Path(tmp)/"snapshot.sqlite"
        target_wal=Path(str(target)+"-wal")
        for attempt in range(8):
            try:
                a,b=fingerprint(path),fingerprint(wal)
                if a is None or fingerprint(journal) is not None:
                    raise OSError("unavailable snapshot")
                copy_stable(path,target,a)
                if b is not None:
                    copy_stable(wal,target_wal,b)
                else:
                    target_wal.unlink(missing_ok=True)
                if (a,b)==(fingerprint(path),fingerprint(wal)) and fingerprint(journal) is None:
                    break
            except OSError:
                pass
            if attempt==7:
                raise OSError("source unstable")
            time.sleep(.025*(attempt+1))
        yield target

def main(argv=None):
    db=None
    try:
        a=parse(argv)
        path=Path(a.db).resolve(strict=True)
        require(path.is_file())
        with isolated_snapshot(path) as copied:
            db=sqlite3.connect(copied.as_uri()+'?mode=ro',uri=True,isolation_level=None,timeout=5)
            try:
                db.execute("PRAGMA query_only=ON")
                db.execute("PRAGMA trusted_schema=OFF")
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,8*1024*1024)
                db.execute("BEGIN")
                result=execute(db,a)
                db.execute("COMMIT")
            finally:
                db.close()
                db=None
        if a.redact:
            result=redact(result)
            result['redaction']='goal, evidence and summary strings only; not a general PII scrub'
        print(json.dumps(result,sort_keys=True,ensure_ascii=True,allow_nan=False))
        return 0
    except ArgumentError:
        print(json.dumps({'error':'invalid arguments'}),file=sys.stderr)
        return 2
    except (ValueError,TypeError,KeyError,IndexError,OverflowError,RuntimeError,RecursionError,OSError,sqlite3.Error):
        print(json.dumps({'error':'invalid, unavailable or corrupt database'}),file=sys.stderr)
        return 1
    finally:
        if db is not None:db.close()

if __name__=='__main__':
    sys.exit(main())
