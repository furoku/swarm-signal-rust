"""Pinned local-only search experiment with actual subprocess and evidence receipts."""
import argparse
import hashlib
import json
import math
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

MODES=("single","independent","shared")
FIXTURES=("linear","branch","empty","fail","stall")
SCOPE="local_subprocess_only"
LIMITATIONS=["Local deterministic finite search; not remote AI intelligence.",
             "Actual wall-clock and reported examined operations only; model CPU, paid tokens and billed cost unavailable.",
             "Sharing is an experimental method, not a guarantee of superior results. Unsuccessful timings are censored.",
             "Caller-owned database and trusted bundled worker; no sandbox or adversarial worker authentication claim."]

def _wire(obj):
    return json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)

def _sha(obj):
    return hashlib.sha256(_wire(obj).encode()).hexdigest()

# Persisted v10 records are canonical JSON from a trusted bundled worker.
# Bounds apply before parsing and again to decoded structures. No external
# anchor is claimed; a caller who rewrites an entire DB and all digests is
# outside this trust model.
_MAX_RECORD_BYTES=128*1024
_MAX_COHORT_BYTES=32*1024*1024
_MAX_MANIFEST_BYTES=64*1024
_MAX_JSON_DEPTH=16
_MAX_JSON_NODES=20000
_OUTCOMES=("solved","timeout","worker-failure","no-solution","budget-exhausted")

def _require(ok,reason="invalid experiment record"):
    if not ok:raise ValueError(reason)

def _unique_pairs(pairs):
    out={}
    for k,v in pairs:
        _require(k not in out,"duplicate JSON key")
        out[k]=v
    return out

def _reject_constant(_):
    raise ValueError("invalid nonfinite JSON")

def _parse_int(raw):
    _require(len(raw)<=20,"integer exceeds bound")
    return int(raw)

def _strict_wire(wire,limit):
    _require(type(wire) is str and len(wire.encode("utf-8"))<=limit,"invalid bounded JSON")
    try:
        value=json.loads(wire,object_pairs_hook=_unique_pairs,parse_constant=_reject_constant,parse_int=_parse_int)
        nodes=0
        def walk(v,depth):
            nonlocal nodes
            nodes+=1;_require(depth<=_MAX_JSON_DEPTH and nodes<=_MAX_JSON_NODES,"JSON structure exceeds bounds")
            if type(v) is dict:
                for k,x in v.items():walk(k,depth+1);walk(x,depth+1)
            elif type(v) is list:
                for x in v:walk(x,depth+1)
            elif type(v) is float:_require(math.isfinite(v),"invalid nonfinite number")
            elif type(v) is int:_require(abs(v)<2**63,"integer exceeds bound")
            else:_require(v is None or type(v) in (str,bool),"invalid JSON type")
        walk(value,0);_require(_wire(value)==wire,"noncanonical persisted JSON")
        return value
    except (TypeError,UnicodeError,RecursionError,OverflowError) as exc:
        raise ValueError("invalid persisted JSON") from exc

def _fields(v,keys):
    _require(type(v) is dict and set(v)==set(keys.split()),"invalid record schema")

def _n(v,lo=0,hi=100000):
    _require(type(v) is int and lo<=v<=hi,"invalid recorded integer")

def _time(v,nullable=False):
    if v is None and nullable:return
    _require(type(v) in (int,float) and math.isfinite(v) and 0<=v<=1e9,"invalid recorded timing")

def _boolean(v):
    _require(type(v) is bool,"invalid recorded boolean")

def _seq(v,n):
    _require(type(v) is list and len(v)<=n,"invalid bounded record list")

def _hexsha(v):
    _require(type(v) is str and len(v)==64 and all(c in "0123456789abcdef" for c in v),"invalid recorded digest")

def available_fixtures():
    result={}
    for f in FIXTURES:
        rule={"fixture":f,"domain":[0,63],"oracle":"sha256(fixture:seed) first 8 hex mod64",
              "linear_order":"natural","branch_order":"seed modulo64 rotation",
              "empty":"no acceptable candidate","fail":"stderr burst and exit7","stall":"sleep past deadline"}
        result[f]={"sha256":_sha(rule),"rule":rule}
    return result

def _plan(plan):
    if type(plan) is not dict or set(plan)!={"fixtures","seeds","lanes","total_ops","timeout_seconds","max_parallel","output_cap"}:
        raise ValueError("invalid experiment plan")
    f,s=plan["fixtures"],plan["seeds"]
    if type(f) is not list or not f or any(type(x) is not str or x not in FIXTURES for x in f) or len(set(f))!=len(f):
        raise ValueError("invalid fixtures")
    if type(s) is not list or not 1<=len(s)<=32 or any(type(x) is not int or not 0<=x<2**31 for x in s) or len(set(s))!=len(s):
        raise ValueError("invalid seeds")
    for k,lo,hi in (("lanes",2,8),("total_ops",4,100000),("output_cap",128,65536),("max_parallel",1,8)):
        if type(plan[k]) is not int or not lo<=plan[k]<=hi:
            raise ValueError(f"invalid {k}")
    if plan["max_parallel"]>plan["lanes"]:
        raise ValueError("parallelism exceeds lanes")
    t=plan["timeout_seconds"]
    if type(t) not in (int,float) or not .05<=t<=30 or not math.isfinite(t):
        raise ValueError("invalid timeout")
    return json.loads(_wire(plan))

def _target(fixture,seed):
    if fixture in ("empty","fail","stall"):return None
    return int(hashlib.sha256(f"{fixture}:{seed}".encode()).hexdigest()[:8],16)%64

def _worker(request):
    """Fixed worker entrypoint; the caller cannot supply code or command."""
    f=request["fixture"]; seed=request["seed"]; cap=request["allocation"]
    if f not in FIXTURES:raise ValueError("invalid fixture")
    started=time.monotonic()
    if f=="fail":
        sys.stderr.write("diagnostic fixture failure\n"*5000)
        return 7
    if f=="stall":
        time.sleep(31)
        return 8
    evidence=request.get("peer")
    skip=set()
    digest=None
    if evidence is not None:
        digest=_sha(evidence)
        skip=set(evidence["examined"])
    examined=[]
    hit=None
    for i in request["order"]:
        if i in skip:continue
        if len(examined)>=cap:break
        examined.append(i)
        if i==_target(f,seed):
            hit=i;break
    mask=format(sum(1<<i for i in examined),"x")
    print(_wire([mask,hit,digest,round(time.monotonic()-started,9)]),flush=True)
    return 0

class _Capture:
    def __init__(self,pipe,cap):
        self.pipe=pipe;self.cap=cap;self.data=bytearray();self.truncated=False
        self.thread=threading.Thread(target=self._read,daemon=True)
        self.thread.start()
    def _read(self):
        try:
            while True:
                chunk=self.pipe.read(8192)
                if not chunk:break
                remain=self.cap-len(self.data)
                self.data.extend(chunk[:remain])
                if len(chunk)>remain:self.truncated=True
        finally:self.pipe.close()

def _allocation(n,k):
    return [n//k+(i<n%k) for i in range(k)]

class ExperimentHarness:
    def __init__(self,path,plan=None):
        wanted=None if plan is None else _plan(plan)
        if wanted is None and not os.path.isfile(path):raise ValueError("new experiment requires plan")
        self._db=sqlite3.connect(os.fspath(path),timeout=60,isolation_level=None)
        self._db.execute("PRAGMA busy_timeout=60000")
        try:
            table=self._db.execute("SELECT type FROM sqlite_master WHERE name='experiment_manifest'").fetchone()
            if table is not None:
                versions=self._db.execute("SELECT schema_version FROM experiment_manifest LIMIT 2").fetchall()
                _require(len(versions)==1 and type(versions[0][0]) is int and versions[0][0] in (1,2,3),"invalid manifest version")
                if versions[0][0] in (1,2):
                    self._db.close();self._db=None
                    legacy=self.open_report(path)
                    self.__dict__.update(legacy.__dict__);legacy._db=None
                    _require(self._manifest_version in (1,2),"legacy schema changed")
                    if wanted is not None:_require(_wire(wanted)==_wire(self._plan),"immutable plan")
                    return
            self._read_only=False
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=FULL")
            self._db.execute("BEGIN IMMEDIATE")
            table=self._db.execute("SELECT type FROM sqlite_master WHERE name='experiment_manifest'").fetchone()
            if table is None:_require(not self._db.execute("SELECT 1 FROM sqlite_master WHERE name IN ('experiment_trials','experiment_plan_integrity')").fetchone(),"existing experiment missing manifest")
            self._db.execute("CREATE TABLE IF NOT EXISTS experiment_manifest(id INTEGER PRIMARY KEY CHECK(id=1),schema_version INTEGER NOT NULL CHECK(schema_version=3),wire TEXT NOT NULL,fixtures TEXT NOT NULL)")
            self._db.execute("CREATE TABLE IF NOT EXISTS experiment_trials(cursor INTEGER PRIMARY KEY AUTOINCREMENT,mode TEXT NOT NULL,fixture TEXT NOT NULL,seed INTEGER NOT NULL,wire TEXT NOT NULL,sha256 TEXT NOT NULL,UNIQUE(mode,fixture,seed))")
            row=self._db.execute("SELECT schema_version,CASE WHEN typeof(wire)='text' AND length(CAST(wire AS BLOB))<=? THEN wire END,CASE WHEN typeof(fixtures)='text' AND length(CAST(fixtures AS BLOB))<=? THEN fixtures END FROM experiment_manifest WHERE id=1",(_MAX_MANIFEST_BYTES,_MAX_MANIFEST_BYTES)).fetchone()
            if row is None:
                if wanted is None or table is not None:raise ValueError("new experiment requires plan and absent manifest")
                self._db.execute("INSERT INTO experiment_manifest VALUES(1,3,?,?)",(_wire(wanted),_wire(available_fixtures())))
                self._manifest_version=3
                self._plan=wanted
                self._db.execute("CREATE TABLE experiment_plan_integrity(id INTEGER PRIMARY KEY CHECK(id=1),sha256 TEXT NOT NULL)")
                self._db.execute("INSERT INTO experiment_plan_integrity VALUES(1,?)",(_sha(wanted),))
            else:
                if type(row[0]) is not int or row[0]!=3 or _strict_wire(row[2],_MAX_MANIFEST_BYTES)!=available_fixtures():
                    raise ValueError("experiment fixture/schema mismatch")
                self._manifest_version=row[0]
                self._plan=_plan(_strict_wire(row[1],_MAX_MANIFEST_BYTES))
                if wanted is not None and _wire(wanted)!=_wire(self._plan):raise ValueError("immutable plan")
            self._plan_digest=_sha(self._plan)
            self._has_plan_anchor=self._db.execute("SELECT type FROM sqlite_master WHERE name='experiment_plan_integrity'").fetchone() is not None
            self._checked_manifest()
            self._db.execute("COMMIT")
        except BaseException:
            self.close();raise

    @classmethod
    def open_report(cls,path):
        """Open an existing DB for reporting only, no schema migration or writes."""
        self=cls.__new__(cls);self._db=None
        try:
            resolved=Path(path).resolve(strict=True)
            _require(resolved.is_file(),"report source is not a file")
            self._db=sqlite3.connect(resolved.as_uri()+"?mode=ro",uri=True,timeout=5,isolation_level=None)
            self._db.execute("PRAGMA query_only=ON");self._read_only=True
            self._db.execute("BEGIN")
            rows=self._db.execute("SELECT id,schema_version,CASE WHEN typeof(wire)='text' AND length(CAST(wire AS BLOB))<=? THEN wire END FROM experiment_manifest LIMIT 2",(_MAX_MANIFEST_BYTES,)).fetchall()
            _require(len(rows)==1 and rows[0][0]==1 and type(rows[0][1]) is int and rows[0][1] in (1,2,3),"invalid report manifest")
            self._manifest_version=rows[0][1]
            self._plan=_plan(_strict_wire(rows[0][2],_MAX_MANIFEST_BYTES));self._plan_digest=_sha(self._plan)
            self._has_plan_anchor=self._db.execute("SELECT type FROM sqlite_master WHERE name='experiment_plan_integrity'").fetchone() is not None
            self._checked_manifest();self._db.execute("COMMIT")
            return self
        except Exception as exc:
            self.close()
            raise ValueError("invalid or unavailable report source") from exc

    def _key(self,mode,f,seed):
        if mode not in MODES or f not in self._plan["fixtures"] or type(seed) is not int or seed not in self._plan["seeds"]:
            raise ValueError("trial outside plan")
        return mode,f,seed

    def _checked_manifest(self):
        rows=self._db.execute("SELECT id,schema_version,CASE WHEN typeof(wire)='text' AND length(CAST(wire AS BLOB))<=? THEN wire END,CASE WHEN typeof(fixtures)='text' AND length(CAST(fixtures AS BLOB))<=? THEN fixtures END FROM experiment_manifest LIMIT 2",(_MAX_MANIFEST_BYTES,_MAX_MANIFEST_BYTES)).fetchall()
        _require(len(rows)==1 and rows[0][:2]==(1,self._manifest_version),"invalid experiment manifest")
        plan=_plan(_strict_wire(rows[0][2],_MAX_MANIFEST_BYTES))
        _require(_wire(plan)==_wire(self._plan) and _sha(plan)==self._plan_digest,"experiment plan changed")
        _require(_wire(_strict_wire(rows[0][3],_MAX_MANIFEST_BYTES))==_wire(available_fixtures()),"experiment fixture changed")
        table=self._db.execute("SELECT type FROM sqlite_master WHERE name='experiment_plan_integrity'").fetchone()
        _require((table is not None)==self._has_plan_anchor and self._has_plan_anchor==(self._manifest_version in (2,3)),"experiment plan anchor/version mismatch")
        if self._has_plan_anchor:
            _require(table==("table",) and self._db.execute("SELECT id,CASE WHEN typeof(sha256)='text' AND length(CAST(sha256 AS BLOB))=64 THEN sha256 END FROM experiment_plan_integrity LIMIT 2").fetchall()==[(1,self._plan_digest)],"experiment plan digest mismatch")

    def _decode_result(self,key,wire,digest):
        value=_strict_wire(wire,_MAX_RECORD_BYTES);_hexsha(digest)
        _require(_sha(value)==digest,"trial integrity failure")
        self._validate_result(key,value)
        return value

    def _saved(self,key):
        rows=self._db.execute("SELECT CASE WHEN typeof(wire)='text' AND length(CAST(wire AS BLOB))<=? THEN wire END,CASE WHEN typeof(sha256)='text' AND length(CAST(sha256 AS BLOB))=64 THEN sha256 END FROM experiment_trials WHERE mode=? AND fixture=? AND seed=? LIMIT 2",(_MAX_RECORD_BYTES,*key)).fetchall()
        if not rows:return None
        _require(len(rows)==1,"duplicate trial identity")
        return self._decode_result(key,*rows[0])

    def _validate_result(self,key,v):
        _fields(v,"mode fixture seed outcome success winner artifact_sha256 fixture_sha256 seed_budget ops_used ops_allocated ops_unknown_upper_bound coordination_ops ops_accounting_complete ops_total_upper_bound elapsed_seconds solution_seconds processes hypotheses messages evidence_audit model_cost"+(" plan_sha256" if self._manifest_version==3 else ""))
        if self._manifest_version==3:
            _require(v["plan_sha256"]==self._plan_digest,"trial frozen plan provenance mismatch")
        mode,f,seed=key
        _require(type(v["mode"]) is str and type(v["fixture"]) is str and type(v["seed"]) is int and (v["mode"],v["fixture"],v["seed"])==key,"trial identity mismatch")
        p=self._plan
        _require(v["fixture_sha256"]==available_fixtures()[f]["sha256"],"fixture mismatch")
        budget={k:p[k] for k in ("total_ops","timeout_seconds","lanes","max_parallel","output_cap")}
        _require(_wire(v["seed_budget"])==_wire(budget),"trial budget mismatch")
        _require(type(v["outcome"]) is str and v["outcome"] in _OUTCOMES,"invalid outcome")
        _boolean(v["success"]);_require(v["success"]==(v["outcome"]=="solved"),"inconsistent success")
        _require(v["model_cost"] is None,"synthetic model cost must remain unknown")
        _time(v["elapsed_seconds"],True);_time(v["solution_seconds"],True)
        target=_target(f,seed)
        if v["success"]:
            _require(type(v["winner"]) is int and v["winner"]==target and v["artifact_sha256"]==_sha({"fixture":f,"seed":seed,"winner":target}),"oracle rejected saved winner")
            if v["solution_seconds"] is not None and v["elapsed_seconds"] is not None:
                _require(v["solution_seconds"]<=v["elapsed_seconds"],"solution time exceeds elapsed")
        else:_require(v["winner"] is None and v["artifact_sha256"] is None and v["solution_seconds"] is None,"non-success contains solution")
        for name in ("ops_used","ops_allocated","ops_unknown_upper_bound","ops_total_upper_bound","coordination_ops"):_n(v[name])
        _boolean(v["ops_accounting_complete"])
        order=list(range(64))
        if f=="branch":offset=seed%64;order=order[offset:]+order[:offset]
        k=1 if mode=="single" else min(p["lanes"],p["total_ops"]//2 if mode=="shared" else p["total_ops"])
        paths=[order[i::k] for i in range(k)];alloc=_allocation(min(p["total_ops"],64),k)
        lanes={f"lane-{i}":i for i in range(k)}
        _seq(v["processes"],2*k);seen=set();covered=set();used=allocated=unknown=0;hit=False
        for row in v["processes"]:
            _fields(row,"pid returncode reaped stop_requested stdout_truncated stderr_truncated ops_used ops_allocated lane phase elapsed_seconds worker_elapsed_seconds model_cost")
            _n(row["pid"],1,2**63-1);_n(row["returncode"],-65536,65536)
            for name in ("reaped","stop_requested","stdout_truncated","stderr_truncated"):_boolean(row[name])
            _require(row["reaped"] and row["model_cost"] is None,"invalid process lifecycle or cost")
            _require(type(row["lane"]) is str and row["lane"] in lanes,"invalid process lane")
            _n(row["phase"],1,2 if mode=="shared" else 1);slot=(row["lane"],row["phase"])
            _require(slot not in seen,"duplicate process assignment");seen.add(slot)
            i=lanes[row["lane"]]
            expected=(1 if row["phase"]==1 else alloc[i]-1) if mode=="shared" else alloc[i]
            _n(row["ops_allocated"],1,64);_require(row["ops_allocated"]==expected,"invalid process allocation")
            _time(row["elapsed_seconds"],True);_time(row["worker_elapsed_seconds"],True)
            allocated+=expected
            if row["ops_used"] is None:
                _require(row["worker_elapsed_seconds"] is None,"unknown process work with known worker timing");unknown+=expected
            else:
                _n(row["ops_used"],0,expected)
                _require(row["returncode"]==0 and not row["stdout_truncated"],"invalid successful worker receipt")
                used+=row["ops_used"]
                path=(paths[i][:1] if row["phase"]==1 else paths[i][1:]) if mode=="shared" else paths[i]
                allowed=path[:expected];examined=allowed[:row["ops_used"]]
                _require(len(examined)==row["ops_used"],"examined work exceeds assigned path")
                if target is not None and target in examined:
                    _require(examined[-1]==target,"worker continued past oracle target");hit=True
                else:_require(len(examined)==len(allowed),"incomplete successful worker receipt")
                covered.update(examined)
        _require((used,allocated,unknown,used+unknown,unknown==0)==(v["ops_used"],v["ops_allocated"],v["ops_unknown_upper_bound"],v["ops_total_upper_bound"],v["ops_accounting_complete"]),"inconsistent work accounting")
        _require(hit==v["success"],"saved result not supported by worker oracle path")
        expected_slots={(f"lane-{i}",phase) for i,a in enumerate(alloc) if a for phase in ((1,2) if mode=="shared" and a>1 else (1,))}
        if v["outcome"] not in ("solved","timeout"):_require(seen==expected_slots,"terminal nonsuccess lacks planned process receipts")
        if v["outcome"]=="worker-failure":_require(unknown>0,"worker failure lacks unknown receipt")
        if v["outcome"] in ("no-solution","budget-exhausted"):
            _require(unknown==0 and (len(covered)>=64)==(v["outcome"]=="no-solution"),"inconsistent exhausted outcome")
        if v["outcome"]=="timeout":
            _require(any(r["stop_requested"] for r in v["processes"]) or seen!=expected_slots or (unknown>0 and (v["elapsed_seconds"] is None or v["elapsed_seconds"]>=p["timeout_seconds"])),"timeout lacks deadline or incomplete launch")
        for name in ("hypotheses","messages","evidence_audit"):_seq(v[name],16 if mode=="shared" else 0)
        if mode!="shared":
            _require(v["coordination_ops"]==0,"independent mode contains coordination")
            return
        _require(len(v["hypotheses"])==k,"missing shared hypotheses")
        hypotheses={}
        for h in v["hypotheses"]:
            _fields(h,"lane sequence text accepted event_id")
            lane=h["lane"];_require(type(lane) is str and lane in lanes and lane not in hypotheses and type(h["sequence"]) is int and h["sequence"]==1 and h["accepted"] is True and h["event_id"]==lane+":1" and h["text"]==f"Search assigned path starting at {paths[lanes[lane]][0]}","invalid hypothesis")
            hypotheses[lane]=h
        offers={}
        for n,audit in enumerate(v["evidence_audit"],1):
            _fields(audit,"cursor event");_require(type(audit["cursor"]) is int and audit["cursor"]==n,"invalid audit cursor")
            event=audit["event"]
            _require(type(event) is dict and event.get("kind")=="message","invalid evidence event")
            lane=event.get("worker");_require(type(lane) is str and lane in lanes,"invalid evidence worker")
            if n<=k:
                _fields(event,"channel event_id kind sequence text worker")
                _require(event["channel"]=="hypothesis" and event["event_id"]==lane+":1" and type(event["sequence"]) is int and event["sequence"]==1 and event["text"]==hypotheses[lane]["text"] and lane==f"lane-{n-1}","invalid hypothesis audit")
            else:
                _fields(event,"channel event_id evidence kind parents sequence summary topic units worker")
                _require(event["channel"]=="evidence" and event["event_id"]==lane+":2" and type(event["sequence"]) is int and event["sequence"]==2 and event["parents"]==[] and event["summary"]=="observed examined index" and event["topic"]=="search" and type(event["units"]) is int and event["units"]==0 and lane not in offers,"invalid audit offer")
                proof=_strict_wire(event["evidence"],4096);_fields(proof,"sender examined event_id candidate")
                _require(proof["sender"]==lane and proof["event_id"]==lane+":2" and proof["examined"]==paths[lanes[lane]][:1] and len(proof["examined"])==1 and type(proof["examined"][0]) is int,"invalid examined proof")
                expected=target if target==proof["examined"][0] else None
                _require((proof["candidate"] is None if expected is None else type(proof["candidate"]) is int and proof["candidate"]==expected),"invalid proof oracle")
                offers[lane]=proof
        _require(len(v["evidence_audit"])>=k,"missing hypothesis audit")
        received=set()
        for message in v["messages"]:
            _fields(message,"sender receiver parent passed_digest received_digest accepted")
            sender=message["sender"];receiver=message["receiver"]
            _require(type(sender) is str and type(receiver) is str and sender in offers and receiver in lanes and sender!=receiver and receiver not in received and message["parent"]==sender+":2" and message["passed_digest"]==_sha(offers[sender]) and message["received_digest"]==message["passed_digest"] and message["accepted"] is True,"invalid message receipt")
            received.add(receiver)
        _require(v["coordination_ops"]==k+len(offers)+sum(a>1 for a in alloc),"invalid coordination accounting")

    def result(self,mode,fixture,seed):
        key=self._key(mode,fixture,seed)
        self._db.execute("BEGIN")
        try:
            self._checked_manifest();value=self._saved(key)
            self._db.execute("COMMIT");return value
        except BaseException:
            if self._db.in_transaction:self._db.execute("ROLLBACK")
            raise

    def _batch(self,requests,deadline,started,processes,receipts):
        pending=list(requests)
        live=[]
        maxpar=self._plan["max_parallel"]
        cap=self._plan["output_cap"]
        timed=False
        try:
            while pending or live:
                while pending and len(live)<maxpar and time.monotonic()<deadline:
                    req=pending.pop(0); launch=time.monotonic()
                    proc=subprocess.Popen([sys.executable,"-B",str(Path(__file__).resolve()),"--worker",_wire(req)],
                                          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                    item=(req,proc,_Capture(proc.stdout,cap),_Capture(proc.stderr,cap),launch)
                    live.append(item)
                cutoff=time.monotonic()>=deadline
                running_at_cutoff=set()
                if cutoff:
                    # A deadline observation is not itself a timeout result: a
                    # worker may exit naturally before collection and return a
                    # complete, oracle-valid receipt. Only skipped work, an
                    # actual stop request, or an unknown receipt from a worker
                    # observed running at cutoff supports timeout accounting.
                    timed=timed or bool(pending)
                    pending.clear()
                    running_at_cutoff={id(item[1]) for item in live if item[1].poll() is None}
                for item in list(live):
                    req,proc,out,err,launch=item
                    stop=False
                    if proc.poll() is None:
                        if not cutoff:continue
                        stop=True
                        proc.terminate()
                        timed=True
                        try:proc.wait(timeout=.1)
                        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=1)
                    proc.wait()
                    out.thread.join(timeout=1);err.thread.join(timeout=1)
                    receipt=None
                    if proc.returncode==0 and not out.truncated:
                        try:
                            mask,candidate,received_digest,worker_elapsed=json.loads(out.data)
                            if type(mask) is not str or len(mask)>16 or not mask or any(c not in "0123456789abcdef" for c in mask):raise ValueError("invalid examined mask")
                            bits=int(mask,16)
                            examined=[i for i in req["order"] if bits & (1<<i)]
                            if sum(1<<i for i in examined)!=bits:raise ValueError("unassigned examined index")
                            v=dict(examined=examined,candidate=candidate,received_digest=received_digest,elapsed_seconds=worker_elapsed)
                            expected_peer=_sha(req["peer"]) if req.get("peer") is not None else None
                            # Validate actual worker claims against assigned order and independent oracle.
                            skip=set(req.get("peer",{}).get("examined",[]))
                            allowed=[i for i in req["order"] if i not in skip][:req["allocation"]]
                            if (type(examined) is not list or len(examined)>req["allocation"] or any(type(i) is not int for i in examined)
                                or examined!=allowed[:len(examined)] or v["received_digest"]!=expected_peer
                                or type(v["elapsed_seconds"]) not in (int,float) or not math.isfinite(v["elapsed_seconds"]) or v["elapsed_seconds"]<0):
                                raise ValueError("invalid worker receipt")
                            target=_target(req["fixture"],req["seed"])
                            valid=target is not None and target in examined
                            if valid:
                                if type(candidate) is not int or candidate!=target or examined[-1]!=target:
                                    raise ValueError("oracle rejected candidate")
                            elif candidate is not None or examined!=allowed:
                                raise ValueError("incomplete or invalid candidate")
                            receipt=v
                        except (ValueError,TypeError,KeyError,UnicodeError):pass
                    if receipt is None and id(proc) in running_at_cutoff:
                        timed=True
                    row=dict(pid=proc.pid,returncode=proc.returncode,reaped=True,stop_requested=stop,
                             stdout_truncated=out.truncated,stderr_truncated=err.truncated,
                             ops_used=None if receipt is None else len(receipt["examined"]),
                             ops_allocated=req["allocation"],lane=req["lane"],phase=req["phase"],
                             elapsed_seconds=time.monotonic()-launch,
                             worker_elapsed_seconds=None if receipt is None else receipt["elapsed_seconds"],
                             model_cost=None)
                    processes.append(row)
                    if receipt is not None:receipts.append((req,receipt,time.monotonic()-started))
                    live.remove(item)
                if live or pending:time.sleep(.002)
            return timed
        finally:
            for _,proc,out,err,_ in live:
                if proc.poll() is None:proc.kill()
                proc.wait()
                out.thread.join(timeout=1);err.thread.join(timeout=1)

    def _execute(self,mode,f,seed):
        p=self._plan
        started=time.monotonic();deadline=started+p["timeout_seconds"]
        budget={k:p[k] for k in ("total_ops","timeout_seconds","lanes","max_parallel","output_cap")}
        order=list(range(64))
        if f=="branch":
            offset=seed%64;order=order[offset:]+order[:offset]
        k=1 if mode=="single" else min(p["lanes"],p["total_ops"]//2 if mode=="shared" else p["total_ops"])
        paths=[order[i::k] for i in range(k)]
        alloc=_allocation(min(p["total_ops"],64),k)
        processes=[];receipts=[];hypotheses=[];messages=[];audit=[];coord=0;timed=False
        def req(i,allocation,path,phase,peer=None):
            return dict(lane=f"lane-{i}",fixture=f,seed=seed,allocation=allocation,order=path,phase=phase,
                        **({} if peer is None else {"peer":peer}))
        if mode!="shared":
            timed=self._batch([req(i,a,paths[i],1) for i,a in enumerate(alloc) if a],deadline,started,processes,receipts)
        else:
            try:
                from .evidence_bus import EvidenceBus
            except ImportError:
                from evidence_bus import EvidenceBus
            with tempfile.TemporaryDirectory(prefix="swarm-exp-") as directory:
                with EvidenceBus(Path(directory)/"evidence.db") as bus:
                    for i in range(k):
                        lane=f"lane-{i}"
                        h=f"Search assigned path starting at {paths[i][0]}"
                        accepted=bus.hypothesis(lane,1,h)
                        hypotheses.append(dict(lane=lane,sequence=1,text=h,accepted=accepted,event_id=f"{lane}:1"))
                        coord+=1
                    timed=self._batch([req(i,1,paths[i][:1],1) for i in range(k)],deadline,started,processes,receipts)
                    for request,receipt,_ in list(receipts):
                        lane=request["lane"]
                        proof=dict(sender=lane,examined=receipt["examined"],event_id=f"{lane}:2",candidate=receipt["candidate"])
                        if bus.publish(lane,2,"search","observed examined index",_wire(proof)):
                            coord+=1
                    phase2=[]
                    for i,a in enumerate(alloc):
                        if a<=1:continue
                        lane=f"lane-{i}"
                        selected=bus.search(lane,"search",limit=10);coord+=1
                        proof=None
                        if selected:
                            item=selected[0]["event"]
                            proof=json.loads(item["evidence"])
                            if proof["sender"]==lane or proof["event_id"]!=item["event_id"]:
                                raise ValueError("invalid peer evidence")
                            # A different worker receives actual examined indices and
                            # skips those first in its phase2 path (not merely logs).
                            path=proof["examined"]+paths[i][1:]
                            phase2.append(req(i,a-1,path,2,proof))
                        else:phase2.append(req(i,a-1,paths[i][1:],2))
                    if phase2 and not timed:
                        timed=self._batch(phase2,deadline,started,processes,receipts)
                    for request,receipt,_ in receipts:
                        if "peer" in request and receipt["received_digest"]==_sha(request["peer"]):
                            proof=request["peer"]
                            messages.append(dict(sender=proof["sender"],receiver=request["lane"],
                                                 parent=proof["event_id"],passed_digest=_sha(proof),
                                                 received_digest=receipt["received_digest"],accepted=True))
                    audit=bus.observe(0,1000)["events"]
        hits=[(v["candidate"],elapsed) for _,v,elapsed in receipts if v["candidate"] is not None]
        winner=hits[0][0] if hits else None
        solution=min(e for _,e in hits) if hits else None
        known=sum(x["ops_used"] or 0 for x in processes)
        allocated=sum(x["ops_allocated"] for x in processes)
        covered={i for _,v,_ in receipts for i in v["examined"]}
        unknown=sum(x["ops_allocated"] for x in processes if x["ops_used"] is None)
        if winner is not None:outcome="solved"
        elif timed:outcome="timeout"
        elif any(x["ops_used"] is None for x in processes):outcome="worker-failure"
        elif len(covered)>=64:outcome="no-solution"
        else:outcome="budget-exhausted"
        return dict(mode=mode,fixture=f,seed=seed,outcome=outcome,success=winner is not None,winner=winner,
                    artifact_sha256=None if winner is None else _sha({"fixture":f,"seed":seed,"winner":winner}),
                    fixture_sha256=available_fixtures()[f]["sha256"],seed_budget=budget,
                    ops_used=known,ops_allocated=allocated,ops_unknown_upper_bound=unknown,
                    coordination_ops=coord,ops_accounting_complete=unknown==0,ops_total_upper_bound=known+unknown,elapsed_seconds=time.monotonic()-started,solution_seconds=solution,
                    processes=processes,hypotheses=hypotheses,messages=messages,evidence_audit=audit,
                    model_cost=None,plan_sha256=self._plan_digest)

    def run(self,mode,fixture,seed):
        _require(not self._read_only and self._manifest_version==3,"historical or report-only experiment is read-only")
        key=self._key(mode,fixture,seed)
        self._db.execute("BEGIN IMMEDIATE")
        try:
            self._checked_manifest()
            result=self._saved(key)
            if result is None:
                result=self._execute(*key)
                self._validate_result(key,result)
                self._db.execute("INSERT INTO experiment_trials(mode,fixture,seed,wire,sha256) VALUES(?,?,?,?,?)",(*key,_wire(result),_sha(result)))
            self._db.execute("COMMIT")
            return json.loads(_wire(result))
        except BaseException:
            self._db.execute("ROLLBACK");raise

    def _keys(self):
        return [(m,f,s) for f in self._plan["fixtures"] for s in self._plan["seeds"] for m in MODES]
    def _snapshot(self):
        # One SQLite read transaction pins manifest and all trial rows. Export,
        # progress, cohort, audit and comparison derive from the same snapshot.
        self._db.execute("BEGIN")
        try:
            self._checked_manifest()
            keys=self._keys();expected=set(keys);values={k:None for k in keys};records=[];audit=[];cursors=set();raw_total=0
            sql="SELECT cursor,CASE WHEN typeof(mode)='text' AND length(CAST(mode AS BLOB))<=16 THEN mode END,CASE WHEN typeof(fixture)='text' AND length(CAST(fixture AS BLOB))<=16 THEN fixture END,seed,CASE WHEN typeof(wire)='text' AND length(CAST(wire AS BLOB))<=? THEN wire END,CASE WHEN typeof(sha256)='text' AND length(CAST(sha256 AS BLOB))=64 THEN sha256 END FROM experiment_trials ORDER BY cursor LIMIT ?"
            for cursor,mode,f,seed,wire,digest in self._db.execute(sql,(_MAX_RECORD_BYTES,len(keys)+1)):
                key=(mode,f,seed)
                _n(cursor,1,2**63-1)
                _require(cursor not in cursors and type(mode) is str and type(f) is str and type(seed) is int and key in expected and values[key] is None,"duplicate or off-plan trial")
                _require(type(wire) is str,"invalid bounded trial wire")
                raw_total+=len(wire.encode("utf-8"));_require(raw_total<=_MAX_COHORT_BYTES,"cohort exceeds raw byte bound")
                cursors.add(cursor);v=self._decode_result(key,wire,digest);values[key]=v;records.append(v)
                audit.append(dict(cursor=cursor,mode=mode,fixture=f,seed=seed,sha256=digest))
            self._db.execute("COMMIT")
            return values,records,audit
        except BaseException as exc:
            if self._db.in_transaction:self._db.execute("ROLLBACK")
            if isinstance(exc,(sqlite3.Error,UnicodeError,TypeError,KeyError,IndexError,OverflowError,RecursionError)):
                raise ValueError("invalid or unavailable report snapshot") from exc
            raise

    def status(self):
        values,_,_=self._snapshot()
        pending=[list(k) for k,v in values.items() if v is None]
        return dict(plan=json.loads(_wire(self._plan)),planned_trials=len(values),
                    completed_trials=len(values)-len(pending),pending=pending,pending_keys=pending)

    def _comparison(self,values):
        cohort_complete=all(v is not None for v in values.values())
        bound=self._manifest_version==3
        ready=cohort_complete and bound
        groups={};total_solved=total_failed=total_timeout=total_nonsuccess=0
        for m in MODES:
            expected=[k for k in values if k[0]==m];completed=[k for k in expected if values[k] is not None]
            trials=[values[k] for k in completed];solved=sum(v["success"] for v in trials)
            times=[v["solution_seconds"] for v in trials if v["success"] and v["solution_seconds"] is not None]
            failed=sum(v["outcome"]=="worker-failure" for v in trials);timeouts=sum(v["outcome"]=="timeout" for v in trials)
            known=sum(v["ops_used"] for v in trials);complete_work=all(v["ops_accounting_complete"] for v in trials)
            total_solved+=solved;total_failed+=failed;total_timeout+=timeouts;total_nonsuccess+=len(trials)-solved
            groups[m]=dict(trials=len(trials),solved=solved,success_fraction=solved/len(trials) if trials else None,
                          ops_used=known,actual_total_operations=known,
                          ops_unknown_upper_bound=sum(v["ops_unknown_upper_bound"] for v in trials),
                          p50_solution_seconds=statistics.median(times) if times else None,
                          censored=len(trials)-solved,censored_unsuccessful_count=len(trials)-solved,
                          expected=len(expected),completed=len(completed),pending=len(expected)-len(completed),
                          completed_ids=[list(k) for k in completed],pending_ids=[list(k) for k in expected if values[k] is None],
                          failed=failed,timeouts=timeouts,nonsuccess=len(trials)-solved,solution_timing_samples=len(times),
                          actual_total_operations_complete=known if trials and complete_work else None,
                          ops_accounting_complete=bool(trials) and complete_work,
                          fraction_scope="aligned_descriptive" if ready else "provisional_observed_only")
        paired=[]
        def diff(a,b):return None if a is None or b is None else a-b
        for f in self._plan["fixtures"]:
            for s in self._plan["seeds"]:
                rows={m:values[m,f,s] for m in MODES}
                if any(v is None for v in rows.values()):continue
                baseline=rows["single"];success=all(v["success"] for v in rows.values())
                paired.append(dict(fixture=f,seed=s,outcomes={m:v["outcome"] for m,v in rows.items()},
                                   elapsed_differences_seconds={m:diff(v["elapsed_seconds"],baseline["elapsed_seconds"]) for m,v in rows.items()},
                                   work_differences={m:v["ops_used"]-baseline["ops_used"] if v["ops_accounting_complete"] and baseline["ops_accounting_complete"] else None for m,v in rows.items()},
                                   speedup={m:baseline["solution_seconds"]/v["solution_seconds"] for m,v in rows.items()} if ready and success and all(v["elapsed_seconds"] is not None and v["solution_seconds"] is not None and v["solution_seconds"]>0 for v in rows.values()) else None,
                                   modes={m:dict(outcome=v["outcome"],elapsed_seconds=v["elapsed_seconds"],ops_used=v["ops_used"],solution_seconds=v["solution_seconds"]) for m,v in rows.items()},
                                   comparison_scope="aligned_descriptive" if ready else "provisional_complete_pair"))
        completed=[list(k) for k,v in values.items() if v is not None];pending=[list(k) for k,v in values.items() if v is None]
        cohort=dict(plan_sha256=self._plan_digest,expected=len(values),completed=len(completed),pending=len(pending),
                    expected_ids=[list(k) for k in values],completed_ids=completed,pending_ids=pending,
                    solved=total_solved,nonsuccess=total_nonsuccess,failed=total_failed,timeouts=total_timeout,
                    censored_unsuccessful_count=total_nonsuccess)
        wall_known=ready and all(v["elapsed_seconds"] is not None for v in values.values())
        work_known=ready and all(v["ops_accounting_complete"] for v in values.values())
        unknown=dict(value=None,comparable=False,status="UNKNOWN")
        return dict(modes=groups,mode_summary=groups,paired=paired,readiness="READY" if ready else "NOT_READY",comparison_ready=ready,cohort_complete=cohort_complete,
                    provenance_status="BOUND_PLAN_SHA256" if bound else "UNBOUND_LEGACY_READ_ONLY",
                    scope=SCOPE,task_kind="synthetic",cohort=cohort,plan_sha256=self._plan_digest,
                    manifest_integrity="persisted_digest_checked" if self._has_plan_anchor else "legacy_manifest_canonical_pinned_no_persisted_digest",manifest_schema_version=self._manifest_version,
                    comparative_claims_allowed=False,superiority_inferred=False,certification="UNVERIFIED",
                    comparison_scope="aligned_descriptive_only" if ready else "provisional_observed_only",
                    measurement_axes=dict(model_tokens=dict(unknown),model_cpu=dict(unknown),billed_cost=dict(unknown),
                      local_wall=dict(value=None,comparable=wall_known,status="DESCRIPTIVE_ONLY" if wall_known else "UNKNOWN_OR_INCOMPLETE"),
                      local_operations=dict(value=None,comparable=work_known,status="DESCRIPTIVE_ONLY" if work_known else "UNKNOWN_OR_INCOMPLETE")))

    def compare(self):
        values,_,_=self._snapshot()
        return self._comparison(values)

    def export_report(self):
        values,records,audit=self._snapshot()
        return dict(plan=json.loads(_wire(self._plan)),plan_sha256=self._plan_digest,fixture_versions=available_fixtures(),trials=records,
                    comparison=self._comparison(values),audit=audit,scope=SCOPE,task_kind="synthetic",host=dict(system=platform.system(),machine=platform.machine(),python=platform.python_version()),
                    limitations=list(LIMITATIONS))
    def close(self):
        if self._db is not None:self._db.close();self._db=None
    def __enter__(self):return self
    def __exit__(self,*args):self.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--worker")
    group.add_argument("--report",help="read-only existing synthetic experiment DB")
    group.add_argument("--compare",help="read-only existing synthetic experiment DB")
    args=parser.parse_args()
    if args.worker is not None:sys.exit(_worker(json.loads(args.worker)))
    try:
        with ExperimentHarness.open_report(args.report if args.report is not None else args.compare) as harness:
            print(_wire(harness.export_report() if args.report is not None else harness.compare()))
    except (ValueError,OSError,sqlite3.Error):
        print("INVALID experiment report source",file=sys.stderr);sys.exit(2)
