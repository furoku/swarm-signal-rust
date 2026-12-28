"""Local correction delivery and exact independently verified artifact repair."""
import base64
import json
import os
import sqlite3
import time
from contextlib import contextmanager

def _wire(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)

def _text(value,label,maximum=100):
    if type(value) is not str or not value.strip():raise ValueError("invalid "+label)
    try:
        if len(value.encode("utf-8"))>maximum:raise ValueError("invalid "+label)
    except UnicodeError as exc:raise ValueError("invalid "+label) from exc
    return value

def _sha(value):
    if type(value) is not str or len(value)!=64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("invalid SHA256")
    return value

def _short(value):
    return base64.urlsafe_b64encode(bytes.fromhex(_sha(value))).decode().rstrip("=")

def _spec(value):
    if type(value) is not dict or set(value)!={"workers","verifiers"}:raise ValueError("invalid spec")
    result={}
    for role,minimum,maximum in (("workers",2,8),("verifiers",1,1000)):
        ids=value[role]
        if type(ids) is not list or not minimum<=len(ids)<=maximum:raise ValueError("invalid roles")
        ids=[_text(x,role) for x in ids]
        if len(set(ids))!=len(ids):raise ValueError("duplicate role")
        result[role]=ids
    if set(result["workers"])&set(result["verifiers"]):raise ValueError("roles overlap")
    return result

class CorrectionLedger:
    """Append-only compact logical event envelopes and normalized SQLite projection.

    Corrections are local producer/verifier assertions, not external authority.
    Artifact repair credits are attached to exact digest+worker+correction only.
    """
    def __init__(self,path,spec=None):
        wanted=None if spec is None else _spec(spec)
        if wanted is None and not os.path.isfile(os.fspath(path)):raise ValueError("new ledger requires spec")
        self._pid=os.getpid()
        self._db=sqlite3.connect(os.fspath(path),isolation_level=None,timeout=5)
        try:
            self._db.execute("PRAGMA busy_timeout=5000")
            deadline=time.monotonic()+5
            while True:
                try:
                    if self._db.execute("PRAGMA journal_mode=WAL").fetchone()[0]!="wal":raise ValueError("requires WAL-capable disk")
                    break
                except sqlite3.OperationalError as exc:
                    if (getattr(exc,"sqlite_errorcode",0)&255) not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED) or time.monotonic()>=deadline:raise
                    time.sleep(.01)
            self._db.execute("PRAGMA synchronous=FULL")
            with self._tx(True):
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_manifest(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL,wire TEXT NOT NULL)")
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_events(cursor INTEGER PRIMARY KEY AUTOINCREMENT,eid TEXT UNIQUE NOT NULL,request TEXT NOT NULL,wire TEXT NOT NULL,response TEXT NOT NULL,deliveries INTEGER NOT NULL DEFAULT 0)")
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_facts(fid TEXT PRIMARY KEY,worker TEXT NOT NULL,subject TEXT NOT NULL,predicate TEXT NOT NULL,scope TEXT NOT NULL,value TEXT NOT NULL,digest TEXT NOT NULL,ref TEXT NOT NULL)")
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_receives(rid TEXT PRIMARY KEY,worker TEXT NOT NULL,fid TEXT NOT NULL,state TEXT NOT NULL)")
                self._db.execute("CREATE INDEX IF NOT EXISTS correction_receive_fact_idx ON correction_receives(fid,worker)")
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_depend(did TEXT PRIMARY KEY,worker TEXT NOT NULL,rid TEXT NOT NULL,fid TEXT NOT NULL,artifact TEXT NOT NULL,ref TEXT NOT NULL)")
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_links(worker TEXT NOT NULL,artifact TEXT NOT NULL,fid TEXT NOT NULL,origin TEXT NOT NULL,PRIMARY KEY(worker,artifact,fid,origin))")
                self._db.execute("CREATE INDEX IF NOT EXISTS correction_link_fact_idx ON correction_links(fid,worker,artifact)")
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_changes(cid TEXT PRIMARY KEY,target TEXT UNIQUE NOT NULL,actor TEXT NOT NULL,kind TEXT NOT NULL,replacement TEXT,ref TEXT NOT NULL,proof TEXT NOT NULL)")
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_deliveries(crid TEXT PRIMARY KEY,worker TEXT NOT NULL,cid TEXT NOT NULL,acked TEXT,UNIQUE(worker,cid))")
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_repairs(rpid TEXT PRIMARY KEY,worker TEXT NOT NULL,crid TEXT NOT NULL,cid TEXT NOT NULL,old TEXT NOT NULL,new TEXT,ref TEXT NOT NULL,outcome TEXT NOT NULL,verifier TEXT,passed INTEGER,verification_eid TEXT)")
                self._db.execute("CREATE TABLE IF NOT EXISTS correction_resolved(worker TEXT NOT NULL,artifact TEXT NOT NULL,cid TEXT NOT NULL,rpid TEXT NOT NULL,PRIMARY KEY(worker,artifact,cid))")
                row=self._db.execute("SELECT version,wire FROM correction_manifest WHERE id=1").fetchone()
                if row is None:
                    if wanted is None:raise ValueError("new ledger requires spec")
                    self._spec=wanted
                    self._db.execute("INSERT INTO correction_manifest VALUES(1,1,?)",(_wire(wanted),))
                else:
                    self._spec=_spec(json.loads(row[1]))
                    if row[0]!=1 or (wanted is not None and wanted!=self._spec):raise ValueError("immutable spec")
        except BaseException:
            self._db.close();self._db=None;raise

    def _check(self):
        if self._db is None or os.getpid()!=self._pid:raise RuntimeError("closed or inherited ledger")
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

    def _actor(self,worker,role="workers"):
        _text(worker,"actor")
        allowed=self._spec["workers"]+self._spec["verifiers"] if role=="any" else self._spec[role]
        if worker not in allowed:raise ValueError("unregistered role")

    def _operation(self,kind,w,s,args,apply,role="workers"):
        self._actor(w,role)
        if type(s) is not int or s<1:raise ValueError("invalid sequence")
        eid=f"{w}:{s}"
        request=_wire([kind,w,s,args])
        with self._tx(True):
            prior=self._db.execute("SELECT request,response FROM correction_events WHERE eid=?",(eid,)).fetchone()
            if prior is not None:
                if prior[0]!=request:raise ValueError("conflicting duplicate event")
                if kind=="p":self._db.execute("UPDATE correction_events SET deliveries=deliveries+1 WHERE eid=?",(eid,))
                return json.loads(prior[1])
            fields,result=apply(eid)
            result=dict(event_id=eid,**result)
            self._db.execute("INSERT INTO correction_events(eid,request,wire,response,deliveries) VALUES(?,?,?,?,?)",
                             (eid,request,_wire({"e":[kind,w,s,*fields]}),_wire(result),int(kind=="p")))
            return json.loads(_wire(result))

    def _fact(self,fid):
        _text(fid,"fact")
        row=self._db.execute("SELECT worker,subject,predicate,scope,value,digest,ref FROM correction_facts WHERE fid=?",(fid,)).fetchone()
        if row is None:raise ValueError("unknown fact")
        return row

    def _changes(self,fid):
        return [r[0] for r in self._db.execute("SELECT cid FROM correction_changes WHERE target=? ORDER BY rowid",(fid,))]

    def publish(self,worker,seq,fact_id,subject,predicate,scope,value,evidence_sha256,evidence_ref):
        _text(fact_id,"fact");_text(subject,"subject");_text(predicate,"predicate");_text(scope,"scope",200)
        _text(value,"value",200);digest=_sha(evidence_sha256);_text(evidence_ref,"evidence",200)
        args=[fact_id,subject,predicate,scope,value,digest,evidence_ref]
        def apply(eid):
            if self._db.execute("SELECT 1 FROM correction_facts WHERE fid=?",(fact_id,)).fetchone():raise ValueError("immutable fact identity")
            self._db.execute("INSERT INTO correction_facts VALUES(?,?,?,?,?,?,?,?)",(fact_id,worker,subject,predicate,scope,value,digest,evidence_ref))
            return [fact_id,subject,predicate,scope,value,_short(digest),evidence_ref],dict(fact_id=fact_id)
        return self._operation("f",worker,seq,args,apply)

    def receive(self,worker,seq,fact_id):
        _text(fact_id,"fact")
        def apply(eid):
            self._fact(fact_id)
            changes=self._changes(fact_id);state="stale" if changes else "current"
            self._db.execute("INSERT INTO correction_receives VALUES(?,?,?,?)",(eid,worker,fact_id,state))
            return [fact_id],dict(receipt_id=eid,fact_id=fact_id,state=state,correction_ids=changes)
        return self._operation("r",worker,seq,[fact_id],apply)

    def depend(self,worker,seq,receipt_id,artifact_sha256,evidence_ref):
        _text(receipt_id,"receipt",200);digest=_sha(artifact_sha256);_text(evidence_ref,"evidence",200)
        def apply(eid):
            row=self._db.execute("SELECT worker,fid,state FROM correction_receives WHERE rid=?",(receipt_id,)).fetchone()
            if row is None or row[0]!=worker or row[2]!="current" or self._changes(row[1]):
                raise ValueError("own current fact receipt required")
            self._db.execute("INSERT INTO correction_depend VALUES(?,?,?,?,?,?)",(eid,worker,receipt_id,row[1],digest,evidence_ref))
            self._db.execute("INSERT INTO correction_links VALUES(?,?,?,?)",(worker,digest,row[1],eid))
            return [receipt_id,_short(digest),evidence_ref],dict(dependency_id=eid)
        return self._operation("d",worker,seq,[receipt_id,digest,evidence_ref],apply)

    def correct(self,actor,seq,target_fact_id,expected_evidence_sha256,kind,replacement_fact_id,evidence_ref,proof_sha256):
        _text(target_fact_id,"fact");expected=_sha(expected_evidence_sha256);proof=_sha(proof_sha256);_text(evidence_ref,"evidence",200)
        if type(kind) is not str or kind not in ("retract","supersede"):raise ValueError("invalid correction kind")
        if kind=="retract":
            if replacement_fact_id is not None:raise ValueError("retraction cannot have replacement")
        else:_text(replacement_fact_id,"replacement")
        def apply(eid):
            target=self._fact(target_fact_id)
            if target[0]!=actor and actor not in self._spec["verifiers"]:raise ValueError("not target producer or verifier")
            if target[5]!=expected:raise ValueError("target evidence digest mismatch")
            if self._changes(target_fact_id):raise ValueError("target already corrected; competing correction rejected")
            if kind=="supersede":
                replacement=self._fact(replacement_fact_id)
                if replacement_fact_id==target_fact_id or replacement[:4]!=target[:4] or self._changes(replacement_fact_id):
                    raise ValueError("replacement must be distinct current same source/subject/predicate/scope")
                # Current replacement has no outgoing correction; still guard
                # against malformed replacement cycles in persisted state.
                cursor=replacement_fact_id;seen={target_fact_id}
                while cursor is not None:
                    if cursor in seen:raise ValueError("correction cycle")
                    seen.add(cursor)
                    next_=self._db.execute("SELECT replacement FROM correction_changes WHERE target=?",(cursor,)).fetchone()
                    cursor=None if next_ is None else next_[0]
            self._db.execute("INSERT INTO correction_changes VALUES(?,?,?,?,?,?,?)",(eid,target_fact_id,actor,kind,replacement_fact_id,evidence_ref,proof))
            return [target_fact_id,kind,replacement_fact_id,evidence_ref,_short(proof)],dict(correction_id=eid,target_fact_id=target_fact_id)
        return self._operation("c",actor,seq,[target_fact_id,expected,kind,replacement_fact_id,evidence_ref,proof],apply,"any")

    def _change(self,cid):
        _text(cid,"correction",200)
        row=self._db.execute("SELECT target,actor,kind,replacement,ref,proof FROM correction_changes WHERE cid=?",(cid,)).fetchone()
        if row is None:raise ValueError("unknown correction")
        return row

    def _affected(self,cid,worker=None):
        target=self._change(cid)[0]
        args=(target,) if worker is None else (target,worker)
        suffix="" if worker is None else " AND worker=?"
        receipts=list(self._db.execute("SELECT rid,worker FROM correction_receives WHERE fid=?"+suffix+" ORDER BY rowid",args))
        # Direct historical dependencies plus inherited, still-unresolved
        # artifact links. Derived repair-basis links are not fabricated reads.
        deps=list(self._db.execute("SELECT did,worker,artifact FROM correction_depend WHERE fid=?"+suffix+" ORDER BY rowid",args))
        links=list(self._db.execute("SELECT DISTINCT l.worker,l.artifact FROM correction_links l WHERE l.fid=? AND NOT EXISTS(SELECT 1 FROM correction_resolved r WHERE r.worker=l.worker AND r.artifact=l.artifact AND r.cid=?)"+("" if worker is None else " AND l.worker=?"),(target,cid) if worker is None else (target,cid,worker)))
        workers=sorted({w for _,w in receipts}|{w for _,w,_ in deps}|{w for w,_ in links})
        return dict(correction_id=cid,workers=workers,receipt_ids=[r[0] for r in receipts],
                    dependency_ids=[r[0] for r in deps],artifact_sha256s=sorted({a for _,_,a in deps}|{a for _,a in links}))

    def affected(self,correction_id):
        with self._tx():return self._affected(correction_id)

    def pull_corrections(self,worker,seq,limit=100):
        if type(limit) is not int or not 1<=limit<=1000:raise ValueError("invalid limit")
        def apply(eid):
            rows=[]
            # Worker-specific durable receipts and actual dependencies are
            # the only eligibility; no topic broadcast or inferred audience.
            sql="""SELECT c.cid,c.target,c.kind,c.replacement,c.ref,c.proof
                FROM correction_changes c
                WHERE NOT EXISTS(SELECT 1 FROM correction_deliveries x WHERE x.worker=? AND x.cid=c.cid)
                AND (EXISTS(SELECT 1 FROM correction_receives r WHERE r.worker=? AND r.fid=c.target)
                OR EXISTS(SELECT 1 FROM correction_links l WHERE l.worker=? AND l.fid=c.target))
                ORDER BY c.rowid LIMIT ?"""
            for i,(cid,target,kind,replacement,ref,proof) in enumerate(list(self._db.execute(sql,(worker,worker,worker,limit))),1):
                crid=f"{eid}/{i}"
                impact=self._affected(cid,worker)
                old=self._fact(target);new=self._fact(replacement) if replacement is not None else None
                item=dict(correction_id=cid,correction_receipt_id=crid,target_fact_id=target,kind=kind,replacement_fact_id=replacement,
                          evidence_ref=ref,proof_sha256=proof,receipt_ids=impact["receipt_ids"],dependency_ids=impact["dependency_ids"],
                          artifact_sha256s=impact["artifact_sha256s"],target_evidence_sha256=old[5],target_evidence_ref=old[6],
                          replacement_evidence_sha256=None if new is None else new[5],replacement_evidence_ref=None if new is None else new[6])
                self._db.execute("INSERT INTO correction_deliveries(crid,worker,cid) VALUES(?,?,?)",(crid,worker,cid))
                rows.append(item)
            return [limit,[r["correction_id"] for r in rows]],dict(corrections=rows)
        return self._operation("p",worker,seq,[limit],apply)

    def _delivery(self,crid):
        _text(crid,"correction receipt",200)
        row=self._db.execute("SELECT worker,cid,acked FROM correction_deliveries WHERE crid=?",(crid,)).fetchone()
        if row is None:raise ValueError("unknown correction receipt")
        return row

    def ack_correction(self,worker,seq,correction_receipt_id):
        _text(correction_receipt_id,"correction receipt",200)
        def apply(eid):
            row=self._delivery(correction_receipt_id)
            if row[0]!=worker:raise ValueError("wrong receipt owner")
            if row[2] is None:
                self._db.execute("UPDATE correction_deliveries SET acked=? WHERE crid=?",(eid,correction_receipt_id))
            return [correction_receipt_id],dict(correction_receipt_id=correction_receipt_id,acknowledged=True)
        return self._operation("a",worker,seq,[correction_receipt_id],apply)

    def _artifact(self,worker,digest):
        known=self._db.execute("SELECT 1 FROM correction_links WHERE worker=? AND artifact=?",(worker,digest)).fetchone()
        if known is None:return dict(state="unknown",pending_correction_ids=[])
        pending=[r[0] for r in self._db.execute("""SELECT DISTINCT c.cid FROM correction_changes c
            JOIN correction_links l ON l.fid=c.target
            WHERE l.worker=? AND l.artifact=?
            AND NOT EXISTS(SELECT 1 FROM correction_resolved r WHERE r.worker=l.worker AND r.artifact=l.artifact AND r.cid=c.cid)
            ORDER BY c.rowid""",(worker,digest))]
        return dict(state="stale" if pending else "current",pending_correction_ids=pending)

    def artifact_status(self,worker,artifact_sha256):
        self._actor(worker);digest=_sha(artifact_sha256)
        with self._tx():return self._artifact(worker,digest)

    def repair(self,worker,seq,correction_receipt_id,old_artifact_sha256,new_artifact_sha256,evidence_ref,outcome):
        _text(correction_receipt_id,"correction receipt",200);old=_sha(old_artifact_sha256);_text(evidence_ref,"repair evidence",200)
        if type(outcome) is not str or outcome not in ("revised","no_impact","blocked"):raise ValueError("invalid repair outcome")
        new=None if outcome=="blocked" and new_artifact_sha256 is None else _sha(new_artifact_sha256)
        if outcome=="revised" and new==old:raise ValueError("revised digest must differ")
        if outcome=="no_impact" and new!=old:raise ValueError("no impact must keep exact digest")
        def apply(eid):
            row=self._delivery(correction_receipt_id)
            if row[0]!=worker or row[2] is None or row[1] not in self._artifact(worker,old)["pending_correction_ids"]:
                raise ValueError("own acked affected stale artifact required")
            self._db.execute("INSERT INTO correction_repairs(rpid,worker,crid,cid,old,new,ref,outcome) VALUES(?,?,?,?,?,?,?,?)",
                             (eid,worker,correction_receipt_id,row[1],old,new,evidence_ref,outcome))
            return [correction_receipt_id,_short(old),None if new is None else _short(new),evidence_ref,outcome],dict(repair_id=eid)
        return self._operation("x",worker,seq,[correction_receipt_id,old,new,evidence_ref,outcome],apply)

    def verify(self,verifier,seq,repair_id,new_artifact_sha256,passed,evidence_ref):
        _text(repair_id,"repair",200);_text(evidence_ref,"verification evidence",200)
        if type(passed) is not bool:raise ValueError("strict boolean verdict required")
        digest=None if not passed and new_artifact_sha256 is None else _sha(new_artifact_sha256)
        def apply(eid):
            row=self._db.execute("SELECT worker,cid,old,new,outcome,verifier FROM correction_repairs WHERE rpid=?",(repair_id,)).fetchone()
            if row is None or row[5] is not None or row[3]!=digest or (passed and row[4]=="blocked"):
                raise ValueError("matching unresolved independent repair proof required")
            worker,cid,old,new,outcome,_=row
            self._db.execute("UPDATE correction_repairs SET verifier=?,passed=?,verification_eid=? WHERE rpid=?",(verifier,int(passed),eid,repair_id))
            if passed:
                # Copy actual dependency lineage, not prior correction credits:
                # changed artifact digest needs independent repair per cause.
                self._db.execute("INSERT OR IGNORE INTO correction_links(worker,artifact,fid,origin) SELECT worker,?,fid,origin FROM correction_links WHERE worker=? AND artifact=?",(new,worker,old))
                replacement=self._change(cid)[3]
                if replacement is not None:
                    # Verified repair has an explicit correction/replacement
                    # proof basis, not an invented direct receipt.
                    self._db.execute("INSERT OR IGNORE INTO correction_links VALUES(?,?,?,?)",(worker,new,replacement,"repair:"+repair_id))
                self._db.execute("INSERT OR IGNORE INTO correction_resolved VALUES(?,?,?,?)",(worker,new,cid,repair_id))
            return [repair_id,passed,evidence_ref],dict(repair_id=repair_id,passed=passed)
        return self._operation("v",verifier,seq,[repair_id,digest,passed,evidence_ref],apply,"verifiers")

    def lookup(self,fact_id):
        with self._tx():
            w,subject,predicate,scope,value,digest,ref=self._fact(fact_id);changes=self._changes(fact_id)
            return dict(fact_id=fact_id,worker=w,subject=subject,predicate=predicate,scope=scope,value=value,
                        evidence_sha256=digest,evidence_ref=ref,state="stale" if changes else "current",correction_ids=changes)

    def observe(self,cursor=0,limit=100):
        if type(cursor) is not int or not 0<=cursor<2**63 or type(limit) is not int or not 1<=limit<=1000:
            raise ValueError("invalid page")
        with self._tx():
            rows=[dict(cursor=n,event=json.loads(wire),wire=wire) for n,wire in self._db.execute("SELECT cursor,wire FROM correction_events WHERE cursor>? ORDER BY cursor LIMIT ?",(cursor,limit))]
        return dict(events=rows,next_cursor=rows[-1]["cursor"] if rows else cursor)

    def report(self):
        with self._tx():
            facts=self._db.execute("SELECT COUNT(*) FROM correction_facts").fetchone()[0]
            corrections=[r[0] for r in self._db.execute("SELECT cid FROM correction_changes ORDER BY rowid")]
            affected=sum(len(self._affected(cid)["workers"]) for cid in corrections)
            deliveries,acks=self._db.execute("SELECT COUNT(*),COUNT(acked) FROM correction_deliveries").fetchone()
            statuses=[self._artifact(w,a) for w,a in self._db.execute("SELECT DISTINCT worker,artifact FROM correction_links")]
            verified=self._db.execute("SELECT COUNT(*) FROM correction_resolved").fetchone()[0]
            receipts=self._db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT worker,fid FROM correction_receives)").fetchone()[0]
            event_count,event_bytes,response_bytes=self._db.execute("SELECT COUNT(*),COALESCE(SUM(length(CAST(wire AS BLOB))),0),COALESCE(SUM(length(CAST(response AS BLOB))*deliveries),0) FROM correction_events").fetchone()
            manifest_bytes=len(_wire(self._spec).encode("utf-8"))
            return dict(facts=facts,corrections=len(corrections),affected_recipients=affected,correction_receipts=deliveries,acknowledged=acks,
                        stale_artifacts=sum(s["state"]=="stale" for s in statuses),verified_repairs=verified,
                        unresolved=sum(len(s["pending_correction_ids"]) for s in statuses),unique_receipts=receipts,
                        event_count=event_count,wire_bytes=manifest_bytes+event_bytes,event_wire_bytes=event_bytes,manifest_wire_bytes=manifest_bytes,
                        response_bytes=response_bytes,pull_response_bytes=response_bytes,proof_transfer_bytes=0,
                        wire_scope="Canonical committed logical events + manifest; returned pull bytes including actual replay separately measured. Artifact transfer external, physical SQLite/index overhead excluded. Ack is not repair; historical proof never rewritten.")
    def close(self):
        if self._db is not None:self._check();self._db.close();self._db=None
    def __enter__(self):self._check();return self
    def __exit__(self,*args):self.close()
