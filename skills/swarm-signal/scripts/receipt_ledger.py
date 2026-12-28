"""Compact local evidence receipt protocol; no sender authentication or comprehension attestation."""
import base64, copy, json, os, sqlite3, statistics, time, re
try:
    from .durable_signal import DurableLedger, MAX_CURSOR
except ImportError:
    from durable_signal import DurableLedger, MAX_CURSOR

def _wire(x):
    try:
        s=json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
        s.encode('utf-8')
        return s
    except (ValueError,TypeError,UnicodeError,OverflowError,RecursionError) as exc:
        raise ValueError('invalid canonical JSON') from exc

def _text(x,size=100):
    if type(x) is not str or not x.strip() or len(x)>size:raise ValueError('invalid text')
    try:x.encode('utf-8')
    except UnicodeError as exc:raise ValueError('invalid text encoding') from exc
    return x

def _digest(x):
    if type(x) is not str or re.fullmatch('[0-9a-f]{64}',x) is None:raise ValueError('invalid SHA256')
    return base64.urlsafe_b64encode(bytes.fromhex(x)).decode().rstrip('=')
def _hex(x):
    try:
        b=base64.urlsafe_b64decode(x+'=').hex()
        if _digest(b)!=x:raise ValueError('invalid encoded digest')
        return b
    except (ValueError,TypeError) as exc:raise ValueError('invalid encoded digest') from exc

def _spec(x):
    if type(x) is not dict or set(x)!={'workers','verifiers'}:raise ValueError('invalid spec')
    y={}
    for k,minimum,maximum in [('workers',2,100),('verifiers',1,1000)]:
        vals=x[k]
        if type(vals) is not list or not minimum<=len(vals)<=maximum:raise ValueError('invalid roles')
        vals=[_text(s) for s in vals]
        if len(set(vals))!=len(vals):raise ValueError('duplicate role')
        y[k]=vals
    if set(y['workers'])&set(y['verifiers']):raise ValueError('roles overlap')
    return y
def _seq(s):
    if type(s) is not int or s<1:raise ValueError('invalid sequence')
    return s

class ReceiptLedger(DurableLedger):
    """One canonical wire row per event. Prior row references restore exact
    receipt/adoption/verdict facts; digest base64 is a lossless encoding.
    """
    def __init__(self,path,spec=None):
        given=_spec(spec) if spec is not None else None
        self._pid=os.getpid();self._db=sqlite3.connect(os.fspath(path),timeout=5,isolation_level=None)
        self._cursor=0;self._projection=None
        try:
            self._db.execute('PRAGMA busy_timeout=5000');self._enable_wal();self._db.execute('PRAGMA synchronous=FULL')
            with self._transaction(write=True):
                self._db.execute('CREATE TABLE IF NOT EXISTS receipt_manifest(id INTEGER PRIMARY KEY CHECK(id=1),spec TEXT NOT NULL)')
                self._db.execute('CREATE TABLE IF NOT EXISTS receipt_journal(cursor INTEGER PRIMARY KEY AUTOINCREMENT,wire TEXT NOT NULL)')
                row=self._db.execute('SELECT spec FROM receipt_manifest WHERE id=1').fetchone()
                if row is None:
                    if given is None:raise ValueError('new ledger requires spec')
                    self._spec=given
                    self._db.execute('INSERT INTO receipt_manifest VALUES(1,?)',(_wire(given),))
                else:
                    self._spec=_spec(json.loads(row[0]))
                    if given is not None and given!=self._spec:raise ValueError('spec mismatch')
        except BaseException:
            self._db.close();self._db=None;raise
    def _reset(self):
        self._projection={};self._cursor=0;self._facts={};self._hyp={};self._receipts={};self._changes={};self._verdicts={};self._rows={};self._bytes=0
        self._base=None
    def _actor(self,w,s,k):
        _text(w);_seq(s)
        if w not in self._spec['verifiers' if k=='v' else 'workers']:raise ValueError('unregistered role')
        return f'{w}:{s}'
    def _ref(self,n,k):
        if type(n) is not int or n not in self._rows or self._rows[n]['kind']!=k:raise ValueError('invalid prior causal reference')
        return self._rows[n]
    def _decode(self,wire,n):
        if type(wire) is not dict or set(wire)!={'e'} or type(wire['e']) is not list or len(wire['e'])<5:raise ValueError('invalid wire')
        k,w,s,t,*a=wire['e']
        if k not in ('h','o','r','a','v') or type(t) is not int:raise ValueError('invalid wire')
        eid=self._actor(w,s,k)
        stamp=t if self._base is None else self._base+t
        if stamp<0:raise ValueError('invalid timestamp')
        rec={'kind':k,'worker':w,'sequence':s,'event_id':eid,'cursor':n,'time':stamp,'args':a}
        if k=='h':
            if len(a)!=1:raise ValueError('invalid hypothesis')
            _text(a[0],500)
            if w in self._hyp:raise ValueError('hypothesis immutable')
        elif k=='o':
            if len(a)!=6 or w not in self._hyp:raise ValueError('independent hypothesis required')
            f,topic,claim,ref,digest,parents=a
            _text(f);_text(topic);_text(claim,500);_text(ref,500)
            if f in self._facts or f in self._projection or f==eid:raise ValueError('fact ID conflict')
            if type(parents) is not list or len(parents)>64 or len(set(parents))!=len(parents):raise ValueError('invalid parents')
            for parent in parents:
                if type(parent) is not int or parent not in self._rows or self._rows[parent]['kind'] not in ('o','r'):raise ValueError('unknown parent')
            rec['fact']={'fact_id':f,'topic':topic,'claim':claim,'evidence_ref':ref,'evidence_sha256':_hex(digest),'worker':w}
        elif k=='r':
            if len(a)!=1 or w not in self._hyp:raise ValueError('independent hypothesis required')
            fact=self._ref(a[0],'o')['fact']
            if fact['worker']==w or (w,fact['fact_id']) in self._receipts:raise ValueError('self or duplicate receipt')
            rec['fact']=fact
        elif k=='a':
            if len(a)!=4:raise ValueError('invalid adoption')
            receipt=self._ref(a[0],'r')
            if receipt['worker']!=w:raise ValueError('receipt belongs to another worker')
            digest=_hex(a[1]);_text(a[2],500)
            if type(a[3]) is not int or a[3] not in (0,1):raise ValueError('invalid adoption outcome')
            if (w,digest,a[2]) in self._changes:raise ValueError('change already recorded')
            rec.update(fact=receipt['fact'],receipt_event_id=receipt['event_id'],artifact_sha256=digest,change_ref=a[2],outcome='adopted' if a[3] else 'rejected')
        else:
            if len(a)!=3 or type(a[1]) is not bool:raise ValueError('invalid verifier verdict')
            adopt=self._ref(a[0],'a')
            _text(a[2],500)
            if adopt['event_id'] in self._verdicts:raise ValueError('verdict immutable')
            rec.update(adoption_id=adopt['event_id'],artifact_sha256=adopt['artifact_sha256'],passed=a[1],evidence_ref=a[2])
        if eid in self._projection or eid in self._facts:raise ValueError('event ID conflict')
        return rec
    def _apply(self,rec,wirelen):
        k,w,eid=rec['kind'],rec['worker'],rec['event_id']
        if self._base is None:self._base=rec['time']
        self._projection[eid]=rec;self._rows[rec['cursor']]=rec;self._bytes+=wirelen
        if k=='h':self._hyp[w]=rec
        elif k=='o':self._facts[rec['fact']['fact_id']]=rec
        elif k=='r':self._receipts[(w,rec['fact']['fact_id'])]=rec
        elif k=='a':self._changes[(w,rec['artifact_sha256'],rec['change_ref'])]=rec
        else:self._verdicts[rec['adoption_id']]=rec
    def _refresh(self):
        if self._projection is None:self._reset()
        for n,wire in self._db.execute('SELECT cursor,wire FROM receipt_journal WHERE cursor>? ORDER BY cursor',(self._cursor,)):
            item=json.loads(wire)
            if _wire(item)!=wire or n!=self._cursor+1:raise ValueError('invalid canonical journal')
            rec=self._decode(item,n)
            self._apply(rec,len(wire.encode('utf-8')));self._cursor=n
        return self._projection
    def _result(self,r,accepted):
        out={'event_id':r['event_id'],'accepted':accepted}
        if r['kind']=='r':out.update(fact=copy.deepcopy(r['fact']),receipt_event_id=r['event_id'])
        elif r['kind']=='a':out['adoption_id']=r['event_id']
        elif r['kind']=='o':out['fact_id']=r['fact']['fact_id']
        return out
    def _commit(self,k,w,s,args):
        eid=self._actor(w,s,k)
        with self._transaction(write=True):
            self._refresh()
            # Resolve all inputs to compact wire fields using committed refs.
            a=args()
            old=self._projection.get(eid)
            if old is not None:
                if old['kind']!=k or old['args']!=a:raise ValueError('conflicting duplicate event')
                return self._result(old,False)
            stamp=time.time_ns()//1000000
            t=stamp if self._base is None else stamp-self._base
            item={'e':[k,w,s,t,*a]}
            wire=_wire(item)
            rec=self._decode(item,self._cursor+1)
            n=self._db.execute('INSERT INTO receipt_journal(wire) VALUES(?)',(wire,)).lastrowid
            if n!=rec['cursor']:raise ValueError('journal discontinuity')
            self._apply(rec,len(wire.encode('utf-8')));self._cursor=n
            return self._result(rec,True)
    def hypothesis(self,worker,seq,text):
        _text(text,500)
        return self._commit('h',worker,seq,lambda:[text])
    def offer(self,worker,seq,fact_id,topic,claim,evidence_ref,evidence_sha256,parents=()):
        _text(fact_id);_text(topic);_text(claim,500);_text(evidence_ref,500);d=_digest(evidence_sha256)
        if type(parents) not in (tuple,list) or len(parents)>64:raise ValueError('invalid parents')
        parents=tuple(_text(x,200) for x in parents)
        if len(set(parents))!=len(parents):raise ValueError('duplicate parent')
        def args():
            refs=[]
            for p in parents:
                row=self._facts.get(p) or self._projection.get(p)
                if row is None or row['kind'] not in ('o','r') or row['kind']=='o' and p!=row['fact']['fact_id']:raise ValueError('unknown parent')
                refs.append(row['cursor'])
            return [fact_id,topic,claim,evidence_ref,d,refs]
        return self._commit('o',worker,seq,args)
    def receive(self,worker,seq,fact_id):
        _text(fact_id)
        def args():
            row=self._facts.get(fact_id)
            if row is None:raise ValueError('unknown fact')
            return [row['cursor']]
        return self._commit('r',worker,seq,args)
    def adopt(self,worker,seq,fact_id,receipt_event_id,artifact_sha256,change_ref,outcome):
        _text(fact_id);_text(receipt_event_id,200);d=_digest(artifact_sha256);_text(change_ref,500)
        if type(outcome) is not str or outcome not in ('adopted','rejected'):raise ValueError('invalid adoption outcome')
        def args():
            row=self._projection.get(receipt_event_id)
            if row is None or row['kind']!='r' or row['fact']['fact_id']!=fact_id or row['worker']!=worker:raise ValueError('receipt mismatch')
            return [row['cursor'],d,change_ref,int(outcome=='adopted')]
        return self._commit('a',worker,seq,args)
    def verify_adoption(self,verifier,seq,adoption_id,artifact_sha256,passed,evidence_ref):
        _text(adoption_id,200);_digest(artifact_sha256);_text(evidence_ref,500)
        if type(passed) is not bool:raise ValueError('invalid verdict')
        def args():
            row=self._projection.get(adoption_id)
            if row is None or row['kind']!='a' or row['artifact_sha256']!=artifact_sha256:raise ValueError('adoption digest mismatch')
            return [row['cursor'],passed,evidence_ref]
        return self._commit('v',verifier,seq,args)
    def observe(self,cursor=0,limit=100):
        if type(cursor) is not int or not 0<=cursor<=MAX_CURSOR or type(limit) is not int or not 1<=limit<=1000:raise ValueError('invalid cursor/limit')
        with self._transaction():
            self._refresh()
            rows=[{'cursor':n,'event':json.loads(wire),'wire':wire} for n,wire in self._db.execute('SELECT cursor,wire FROM receipt_journal WHERE cursor>? ORDER BY cursor LIMIT ?',(cursor,limit))]
        return {'events':rows,'next_cursor':rows[-1]['cursor'] if rows else cursor}
    def report(self):
        with self._transaction():
            self._refresh()
            edges=[];rejected=unverified=failed=0
            for row in self._changes.values():
                verdict=self._verdicts.get(row['event_id'])
                if row['outcome']=='rejected':rejected+=1
                elif verdict is None:unverified+=1
                elif not verdict['passed']:failed+=1
                else:
                    f=row['fact']
                    edges.append({'producer':f['worker'],'sender':f['worker'],'worker':row['worker'],'recipient':row['worker'],'fact_id':f['fact_id'],
                        'receipt_event_id':row['receipt_event_id'],'adoption_id':row['event_id'],
                        'artifact_sha256':row['artifact_sha256'],'change_ref':row['change_ref'],
                        'verifier':verdict['worker'],'verification_event_id':verdict['event_id'],'evidence_ref':verdict['evidence_ref']})
            latencies=[]
            for row in self._receipts.values():
                dt=row['time']-self._facts[row['fact']['fact_id']]['time']
                if dt>=0:latencies.append(dt/1000)
            possible=len(self._facts)*(len(self._spec['workers'])-1)
            return {'offers':len(self._facts),'receipts':len(self._receipts),'verified_adoptions':len(edges),'rejected_adoptions':rejected,
                'unverified_adoptions':unverified,'failed_verifications':failed,'verified_edges':edges,'wire_bytes':self._bytes,
                'density_per_kib':1024*len(edges)/self._bytes if self._bytes else 0,
                'coverage':len(self._receipts)/possible if possible else 0,'possible_receipts':possible,'unreceived':possible-len(self._receipts),
                'latency':{'samples':len(latencies),'unknown':len(self._receipts)-len(latencies),'p50_seconds':statistics.median(latencies) if latencies else None,
                           'scope':'local wall-clock observations, not network latency'},
                'event_count':self._cursor,'scope':'local verified assertion protocol, not authentication or comprehension',
                'wire_scope':'accepted canonical event payload UTF-8 only; excludes SQLite metadata, manifest authorization spec and artifact transfer; no attempted-network traffic claim'}
    def density(self):return self.report()
    def status(self):return self.report()
    def append(self,event):raise TypeError('use receipt protocol methods')
    def events_after(self,cursor=0,limit=100):return self.observe(cursor,limit)
    def snapshot(self):return self.report()
