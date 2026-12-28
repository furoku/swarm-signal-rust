"""Typed novelty journal over atomic routed receipts. No fuzzy equivalence."""
import hashlib,json,unicodedata,base64
from contextlib import contextmanager
from collections import defaultdict
from route_ledger import RoutedReceiptLedger,require,values,config
from receipt_ledger import ReceiptLedger,_wire,_text,_seq,_digest

def norm(s,limit=100):
 return _text(unicodedata.normalize('NFC',_text(s,limit)).strip(),limit)
def typed(v):
 if type(v) is bool:return ['b',v]
 if type(v) is int:
  require(-(1<<63)<=v<(1<<63));return ['i',v]
 require(type(v) is str);return ['s',norm(v,500)]
def hashid(x):return base64.urlsafe_b64encode(hashlib.sha256(_wire(x).encode('utf-8')).digest()).decode('ascii').rstrip('=')
def key_of(r):return tuple(r['tuple'][:2]+[r['tuple'][3]])
def propconfig(spec):
 require(type(spec) is dict and set(spec)=={'workers','verifiers','profiles','single_valued'})
 sv=spec['single_valued'];require(type(sv) is list and len(sv)<=16)
 sv=[norm(s) for s in sv];require(len(set(sv))==len(sv))
 route={k:spec[k] for k in ('workers','verifiers','profiles')};config(route)
 return route,sorted(sv)

class PropositionLedger(RoutedReceiptLedger):
 def __init__(self,path,spec=None):
  supplied=propconfig(spec) if spec is not None else None
  self._clear_props()
  super().__init__(path,supplied[0] if supplied else None)
  try:
   with self._transaction(write=True):
    self._db.execute('CREATE TABLE IF NOT EXISTS proposition_manifest(id INTEGER PRIMARY KEY CHECK(id=1),wire TEXT NOT NULL)')
    self._db.execute('CREATE TABLE IF NOT EXISTS proposition_journal(cursor INTEGER PRIMARY KEY AUTOINCREMENT,wire TEXT NOT NULL)')
    row=self._db.execute('SELECT wire FROM proposition_manifest WHERE id=1').fetchone()
    if row is None:
     require(supplied is not None);self._single=supplied[1]
     self._db.execute('INSERT INTO proposition_manifest VALUES(1,?)',(_wire(self._single),))
    else:
     self._single=json.loads(row[0]);require(type(self._single) is list and sorted(set(self._single))==self._single and len(self._single)<=16)
     require(all(norm(s)==s for s in self._single));require(supplied is None or self._single==supplied[1])
  except BaseException:self.close();raise
 def _clear_props(self):
  self._pcursor=0;self._pbytes=0;self._assertions={};self._propositions=defaultdict(list);self._groups=defaultdict(list);self._keys=defaultdict(set);self._resolutions={};self._resolution_ids={}
 @contextmanager
 def _transaction(self,write=False):
  try:
   with super()._transaction(write):yield
  except BaseException:
   self._clear_props()
   raise
 def _group(self,r):return hashid([r['pid'],r['digest'],r['ref']])
 def _derive(self,n,tup):
  row=self._rows[n];f=row['fact']
  pid=hashid(tup)
  if pid in self._propositions:require(self._propositions[pid][0]['tuple']==tup)
  r={'tuple':tup,'pid':pid,'ref':f['evidence_ref'],'digest':f['evidence_sha256'],'offer':n}
  gid=self._group(r);r['gid']=gid
  if gid in self._groups:
   old=self._groups[gid][0];require((old['pid'],old['digest'],old['ref'])==(pid,r['digest'],r['ref']))
  key=key_of(r);conflict=self._conflict_group(key)
  if gid in self._groups:relation='duplicate_evidence'
  elif pid in self._propositions:relation='distinct_evidence'
  elif key[1] in self._single and self._keys.get(key):relation='conflict'
  elif self._keys.get(key):relation='variant'
  else:relation='new'
  r['relation']=relation
  r['conflict_group_id']=conflict if relation=='conflict' or len(self._keys.get(key,set()))>1 and key[1] in self._single else None
  return r
 def _conflict_group(self,key):return hashid(['conflict',list(key)])
 def _apply_prop(self,n,entry,encoded):
  require(n==self._pcursor+1)
  if entry[0]=='a':
   _,f,subject,predicate,v,scope=entry
   require(f in self._rows and f not in self._assertions and self._rows[f]['kind']=='o')
   tup=[subject,predicate,v,scope];require(norm(subject)==subject and norm(predicate)==predicate and typed(v[1])==v and norm(scope)==scope)
   r=self._derive(f,tup);r['pc']=n
   self._assertions[f]=r;self._propositions[r['pid']].append(r);self._groups[r['gid']].append(r);self._keys[key_of(r)].add(r['pid'])
  elif entry[0]=='v':
   _,w,s,c,p,d,e=entry
   require(w in self._spec['verifiers']);_seq(s);_digest(d);_text(e,500)
   eid=f'{w}:{s}';require(eid not in self._resolution_ids and eid not in self._projection and eid not in self._facts)
   require(p in self._propositions and c==self._conflict_group(key_of(self._propositions[p][0])) and len(self._keys[key_of(self._propositions[p][0])])>1 and key_of(self._propositions[p][0])[1] in self._single)
   require(c not in self._resolutions)
   self._resolutions[c]={'chosen_proposition_id':p,'artifact_sha256':d,'evidence_ref':e,'verifier':w,'event_id':eid,'pc':n}
   self._resolution_ids[eid]=entry
  else:raise ValueError('unknown proposition event')
  self._pcursor=n;self._pbytes+=len(encoded.encode('utf-8'))
 def _refresh_props(self):
  self._refresh()
  for n,w in self._db.execute('SELECT cursor,wire FROM proposition_journal WHERE cursor>? ORDER BY cursor',(self._pcursor,)):
   entry=json.loads(w);require(_wire(entry)==w);self._apply_prop(n,entry,w)
 def _refresh_routes(self):
  self._refresh_props();super()._refresh_routes()
 def _append_prop(self,entry):
  encoded=_wire(entry);n=self._db.execute('INSERT INTO proposition_journal(wire) VALUES(?)',(encoded,)).lastrowid;self._apply_prop(n,entry,encoded)
 def _commit(self,k,w,s,args):
  with self._transaction(write=True):
   self._refresh_props()
   require(f'{w}:{s}' not in self._resolution_ids)
   return super()._commit(k,w,s,args)
 def offer(self,*a,**k):raise ValueError('use assert_fact')
 def assert_fact(self,worker,seq,fact_id,subject,predicate,value,scope,topic,claim,evidence_ref,evidence_sha256,tags,priority='normal'):
  tup=[norm(subject),norm(predicate),typed(value),norm(scope)]
  with self._transaction(write=True):
   self._refresh_routes()
   require(f'{worker}:{seq}' not in self._resolution_ids and fact_id not in self._resolution_ids)
   response=super().offer(worker,seq,fact_id,topic,claim,evidence_ref,evidence_sha256,tags=tags,priority=priority)
   n=self._facts[fact_id]['cursor']
   if n in self._assertions:require(self._assertions[n]['tuple']==tup)
   else:self._append_prop(['a',n,*tup])
   r=self._assertions[n]
   return {'event_id':response['event_id'],'fact_id':fact_id,'proposition_id':r['pid'],'evidence_group_id':r['gid'],'relation':r['relation'],'conflict_group_id':r['conflict_group_id']}
 def _conflict(self,r,cutoff):
  key=key_of(r)
  if key[1] not in self._single:return None
  ids=sorted(pid for pid in self._keys[key] if self._propositions[pid][0]['pc']<=cutoff)
  if len(ids)<2:return None
  cid=self._conflict_group(key);resolution=self._resolutions.get(cid)
  if resolution and resolution['pc']>cutoff:resolution=None
  return {'conflict_group_id':cid,'propositions':ids,'status':'resolved' if resolution else 'unresolved','chosen_proposition_id':resolution['chosen_proposition_id'] if resolution else None}
 def _fact_at(self,n,cutoff,compact=False):
  f=super()._fact(n);r=self._assertions[self._facts[f['fact_id']]['cursor']]
  subject,predicate,v,scope=r['tuple']
  f.update(subject=subject,predicate=predicate,value=v[1],scope=scope,proposition_id=r['pid'],evidence_group_id=r['gid'],relation=r['relation'])
  f['aliases']=[a['offer'] if compact else self._rows[a['offer']]['fact']['fact_id'] for a in self._groups[r['gid']] if a['pc']<=cutoff and a['offer']!=r['offer']]
  c=self._conflict(r,cutoff)
  f['conflict_group_id']=c['conflict_group_id'] if c else None
  f['conflict']=c
  if compact:
   # Current assertion relation remains available at operator inspect.
   f.pop('relation',None)
   if c:
    # Full group ID is already present in the top-level fact.
    f['conflict']={k:v for k,v in c.items() if k!='conflict_group_id'}
  if c:f['priority']='warning'
  return f
 def _response(self,entry):
  if entry[0]!='q':return super()._response(entry)
  _,w,s,limit,req,ids,warnings,relevant,cutoff=entry
  rs=[]
  for n in ids:
   row=self._rows[n];eid=row['event_id']
   rs.append({'event_id':eid,'receipt_event_id':eid,'accepted':True,'fact':self._fact_at(n,cutoff,compact=True)})
  return {'receipts':rs,'next_sequence':s+len(ids),'pending_warnings':warnings,'pending_relevant':relevant}
 def _apply_route(self,n,entry,encoded):
  if entry[0]!='q':return super()._apply_route(n,entry,encoded)
  require(n==self._route_cursor+1)
  _,w,s,limit,req,ids,warnings,relevant,cutoff=entry
  key=self._request_key(w,s,req);require(key not in self._pulls and 0<=cutoff<=self._pcursor)
  self._pulls[key]=entry;self._pull_cursors[n]=key
  self._delivery_bytes+=len(_wire(self._response(entry)).encode('utf-8'))
  self._route_cursor=n;self._route_bytes+=len(encoded.encode('utf-8'))
 def _rank_groups(self,w):
  p=self._profiles[w]
  prior={}
  for (recipient,fid) in self._receipts:
   if recipient==w:
    n=self._facts[fid]['cursor'];r=self._assertions[n]
    state=prior.setdefault(r['gid'],{'any':False,'warning':False})
    state['any']=True
    state['warning']|=self._meta[n][1]=='warning'
  best={};explicit=[];warning_groups=set()
  for n,r in self._assertions.items():
   f=self._rows[n]['fact'];tags,priority=self._meta[n]
   if f['worker']==w or f['topic'] not in p['topics'] or (w,f['fact_id']) in self._receipts:continue
   seen=prior.get(r['gid'],{'any':False,'warning':False})
   explicit_warning=priority=='warning'
   # A first warning alias is new safety information even if equivalent
   # evidence was previously delivered normally. Select its own receipt.
   if explicit_warning:
    # Warning aliases are explicit safety observations. Even a later
    # warning after another warning needs its own actual receipt.
    explicit.append(n);warning_groups.add(r['gid']);continue
   if seen['any']:continue
   overlap=len(set(tags)&set(p['tags']))
   conflict=self._conflict(r,self._pcursor)
   warning=explicit_warning or conflict is not None
   if not warning and not overlap:continue
   # Explicit warning alias outranks a normal alias within the same
   # evidence group: never substitute a normal claim for warning evidence.
   group_score=(0 if explicit_warning else 1,n)
   ranking_score=(0 if warning else 1,-overlap if not warning else 0,n)
   old=best.get(r['gid'])
   if old is None or group_score<old[0]:
    best[r['gid']]=(group_score,ranking_score,n)
  ordered=sorted((v for gid,v in best.items() if gid not in warning_groups),key=lambda v:v[1])
  return sorted(explicit+[n for _,rank,n in ordered if rank[0]==0]),[n for _,rank,n in ordered if rank[0]!=0]
 def pull(self,worker,seq_start,limit=10,*,request_id=None):
  _text(worker);_seq(seq_start);require(type(limit) is int and 1<=limit<=50)
  if request_id is not None:_text(request_id)
  with self._transaction(write=True):
   self._refresh_routes();require(worker in self._profiles and worker in self._hyp)
   key=self._request_key(worker,seq_start,request_id)
   if key in self._pulls:
    entry=self._pulls[key];require(entry[2]==seq_start and entry[3]==limit)
    prior=next(n for n,k in self._pull_cursors.items() if k==key)
    self._append_route(['d',prior]);return self._response(entry)
   warnings,regular=self._rank_groups(worker);selected=(warnings+regular)[:limit]
   for i in range(len(selected)):
    eid=f'{worker}:{seq_start+i}';require(eid not in self._projection and eid not in self._facts and eid not in self._resolution_ids)
   ids=[]
   for i,n in enumerate(selected):
    result=ReceiptLedger.receive(self,worker,seq_start+i,self._rows[n]['fact']['fact_id'])
    ids.append(self._projection[result['event_id']]['cursor'])
   entry=['q',worker,seq_start,limit,request_id,ids,max(0,len(warnings)-len(selected)),len(warnings)+len(regular)-len(selected),self._pcursor]
   self._append_route(entry);return self._response(entry)
 def resolve(self,verifier,seq,conflict_group_id,chosen_proposition_id,artifact_sha256,evidence_ref):
  _text(verifier);_seq(seq);_digest(artifact_sha256);_text(evidence_ref,500);_text(conflict_group_id);_text(chosen_proposition_id)
  with self._transaction(write=True):
   self._refresh_routes();eid=f'{verifier}:{seq}';entry=['v',verifier,seq,conflict_group_id,chosen_proposition_id,artifact_sha256,evidence_ref]
   if eid in self._resolution_ids:require(self._resolution_ids[eid]==entry)
   else:self._append_prop(entry)
   return {'event_id':eid,'conflict_group_id':conflict_group_id,'chosen_proposition_id':chosen_proposition_id}
 def adopt(self,worker,seq,fact_id,receipt_event_id,artifact_sha256,change_ref,outcome):
  with self._transaction(write=True):
   self._refresh_routes()
   if outcome=='adopted' and f'{worker}:{seq}' not in self._projection:
    require(fact_id in self._facts)
    group=self._assertions[self._facts[fact_id]['cursor']]['gid']
    for a in self._changes.values():
     if a['worker']==worker and a['outcome']=='adopted' and a['fact']['fact_id']!=fact_id:
      old=self._assertions[self._facts[a['fact']['fact_id']]['cursor']]['gid']
      require(old!=group)
   return super().adopt(worker,seq,fact_id,receipt_event_id,artifact_sha256,change_ref,outcome)
 def verify_adoption(self,verifier,seq,adoption_id,artifact_sha256,passed,evidence_ref):
  with self._transaction(write=True):
   self._refresh_routes()
   a=self._projection.get(adoption_id);require(a is not None and a['kind']=='a')
   old=self._projection.get(f'{verifier}:{seq}')
   r=self._assertions[self._facts[a['fact']['fact_id']]['cursor']];c=self._conflict(r,self._pcursor)
   if not old and passed and a['outcome']=='adopted' and c and a['change_ref']!='conflict-review':
    require(c['status']=='resolved' and c['chosen_proposition_id']==r['pid'])
   return super().verify_adoption(verifier,seq,adoption_id,artifact_sha256,passed,evidence_ref)
 def inspect(self,proposition_id):
  _text(proposition_id)
  with self._transaction():
   self._refresh_routes();require(proposition_id in self._propositions)
   rs=self._propositions[proposition_id];facts=[self._fact_at(r['offer'],self._pcursor) for r in rs]
   return {'proposition_id':proposition_id,'facts':facts,'conflict':self._conflict(rs[0],self._pcursor),'operator_audit':True}
 def report(self):
  with self._transaction():
   self._refresh_routes();base=super().report()
   conflicts=[self._conflict_group(k) for k,v in self._keys.items() if k[1] in self._single and len(v)>1]
   extra=self._pbytes+len(_wire(self._single).encode('utf-8'))
   total=base['total_communication_bytes']+extra
   base.update(unique_propositions=len(self._propositions),evidence_groups=len(self._groups),duplicate_aliases=len(self._assertions)-len(self._groups),conflicts=len(conflicts),unresolved=sum(c not in self._resolutions for c in conflicts),
      proposition_wire_bytes=extra,route_wire_bytes=base['route_wire_bytes']+extra,total_communication_bytes=total,density_per_kib=1024*base['verified_adoptions']/total if total else 0)
   return base
 def density(self):return self.report()
 def observe_propositions(self,cursor=0,limit=100):
  require(type(cursor) is int and 0<=cursor<2**63 and type(limit) is int and 1<=limit<=1000)
  with self._transaction():
   self._refresh_routes()
   rows=[{'cursor':n,'event':json.loads(w),'wire':w} for n,w in self._db.execute('SELECT cursor,wire FROM proposition_journal WHERE cursor>? ORDER BY cursor LIMIT ?',(cursor,limit))]
   return {'events':rows,'next_cursor':rows[-1]['cursor'] if rows else cursor,'single_valued':list(self._single)}
