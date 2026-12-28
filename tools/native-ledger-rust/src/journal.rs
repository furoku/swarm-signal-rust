// Native authenticated journal: read exact persisted rows on every snapshot.
// Cache and recipient feed optimizations intentionally separate from this port.
use crate::{auth,completion,db::{Db,R,Param},profile};
use serde_json::{Value,json};
use std::{cell::{RefCell,Cell},rc::Rc,time::Instant,collections::{BTreeMap,BTreeSet},path::{Path,PathBuf},os::unix::fs::MetadataExt};
const ZERO:&str="0000000000000000000000000000000000000000000000000000000000000000";
const FIELDS:&str="eid,actor,seq,previous,digest,body,COALESCE(commit_no,0),COALESCE(commit_proof,''),typeof(eid),typeof(actor),typeof(seq),typeof(previous),typeof(digest),typeof(body),typeof(commit_no),typeof(commit_proof)";
fn need(ok:bool,msg:&str)->R<()>{if ok{Ok(())}else{Err(msg.into())}}
fn status(s:&str)->Value{json!({"status":s})}
fn block()->Value{completion::blocked("Journal has unresolved gaps or invalid persisted state.".into())}
#[derive(Clone,PartialEq,Eq)]struct Incoming{eid:String,actor:String,seq:i64,prev:String,digest:String,body:String}
struct Record{incoming:Incoming,commit:i64,proof:String}
struct ReadCache{data_version:String,schema_version:String,events:Rc<Vec<Value>>,feeds:BTreeMap<String,Vec<usize>>,refs:usize}
pub struct Journal{
 db:Db,manifest:Value,mh:String,keys:BTreeMap<String,Vec<u8>>,proofs:BTreeMap<String,String>,commit_key:[u8;32],schema:Vec<Vec<String>>,path:Option<(PathBuf,u64,u64)>,cache:RefCell<Option<ReadCache>>,cache_limit:usize,deadline:Cell<Option<Instant>>
}
fn record(row:&[String])->R<Record>{
 need(row.len()==16&&row[8..14]==["text","text","integer","text","text","text"],"Invalid persisted row.")?;
 let seq=row[2].parse().map_err(|_|"Invalid seq")?;let commit:i64=row[6].parse().map_err(|_|"Invalid commit")?;
 need((row[14]=="null"&&row[15]=="null"&&commit==0&&row[7].is_empty())||(row[14]=="integer"&&row[15]=="text"&&commit>=1),"Invalid commit metadata")?;
 Ok(Record{incoming:Incoming{eid:row[0].clone(),actor:row[1].clone(),seq,prev:row[3].clone(),digest:row[4].clone(),body:row[5].clone()},commit,proof:row[7].clone()})
}
fn params(i:&Incoming)->[Param<'_>;6]{[Param::Text(&i.eid),Param::Text(&i.actor),Param::Int(i.seq),Param::Text(&i.prev),Param::Text(&i.digest),Param::Text(&i.body)]}
impl Journal{
 pub fn open(path:&str,manifest:&Value,keys:&Value)->R<Self>{
  let roles=auth::roles(manifest)?;let o=keys.as_object().ok_or("Invalid keys")?;need(o.len()==roles.len()&&o.keys().all(|x|roles.contains(x)),"Invalid keys")?;
  let mut k=BTreeMap::new();let mut effective=BTreeSet::new();for (a,v) in o{let b=auth::key(v)?;need(effective.insert(auth::effective(&b)?),"Equivalent keys")?;k.insert(a.clone(),b);}
  let mh=auth::hash(manifest)?;let mut proofs=BTreeMap::new();let mut shares=vec![];
  for (a,key) in &k{
   let p=auth::canonical(&json!({"domain":"swarm-signal/journal-key-proof/v1","manifest_sha256":mh,"actor":a,"key_sha256":auth::artifact_digest(key)?}))?;
   proofs.insert(a.clone(),auth::hexd(&auth::mac(key,p.as_bytes())?));
   let msg=auth::canonical(&json!({"domain":"swarm-signal/journal-commit-key/v1","manifest_sha256":mh,"actor":a}))?;
   shares.extend(auth::mac(key,msg.as_bytes())?);
  }
  let commit_key=auth::sha(&shares)?;
  let p=if path==":memory:"||path.is_empty(){None}else{Some(std::path::absolute(Path::new(path)).map_err(|_|"Invalid path")?)};
  let before=p.as_ref().and_then(|x|std::fs::metadata(x).ok()).map(|m|(m.dev(),m.ino()));
  let db=Db::open(path)?;db.run("PRAGMA foreign_keys=ON")?;
  let pin=if let Some(p)=p{let m=std::fs::metadata(&p).map_err(|_|"Invalid path identity")?;need(before.is_none_or(|b|b==(m.dev(),m.ino())),"Path replaced during open")?;Some((p,m.dev(),m.ino()))}else{None};
  let mut this=Self{db,manifest:manifest.clone(),mh,keys:k,proofs,commit_key,schema:vec![],path:pin,cache:RefCell::new(None),cache_limit:16*1024*1024,deadline:Cell::new(None)};
  this.txn(true,||{
   let counts=this.db.query("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")?;
   if counts.is_empty(){
    this.db.run("CREATE TABLE config (manifest_hash TEXT NOT NULL, version INTEGER NOT NULL)")?;
    this.db.run("CREATE TABLE key_proofs (actor TEXT PRIMARY KEY, proof TEXT NOT NULL)")?;
    this.db.run("CREATE TABLE records (eid TEXT PRIMARY KEY, actor TEXT NOT NULL, seq INTEGER NOT NULL, previous TEXT NOT NULL, digest TEXT NOT NULL, body TEXT NOT NULL, commit_no INTEGER UNIQUE, commit_proof TEXT, UNIQUE(actor,seq), CHECK((commit_no IS NULL) = (commit_proof IS NULL)), CHECK(seq>=1), CHECK(commit_no IS NULL OR commit_no>=1))")?;
    this.db.prepared("INSERT INTO config VALUES (?,1)",&[Param::Text(&this.mh)])?;
    for (a,p) in &this.proofs{this.db.prepared("INSERT INTO key_proofs VALUES (?,?)",&[Param::Text(a),Param::Text(p)])?;}
   }else{let tables:BTreeSet<_>=counts.iter().map(|r|r[0].as_str()).collect();need(tables==BTreeSet::from(["config","key_proofs","records"]),"Unexpected schema")?;}
   this.validate_initial_schema()?;this.check_meta()
  })?;
  this.schema=this.read_schema()?;this.validate_initial_schema()?;Ok(this)
 }
 pub(crate) fn set_deadline(&self,deadline:Option<Instant>){self.deadline.set(deadline)}
 fn check_deadline(&self)->R<()> {need(self.deadline.get().is_none_or(|d|Instant::now()<d),"Request deadline expired")}
 pub(crate) fn set_cache_limit(&mut self,n:usize){self.cache_limit=n.min(16*1024*1024);*self.cache.borrow_mut()=None;}
 fn check_path(&self)->R<()>{if let Some((p,d,i))=&self.path{let m=std::fs::metadata(p).map_err(|_|"Missing path")?;need((m.dev(),m.ino())==(*d,*i),"Path identity changed")?;}Ok(())}
 fn read_schema(&self)->R<Vec<Vec<String>>>{need(self.db.prepared("SELECT 1 FROM temp.sqlite_master LIMIT 1",&[])?.is_empty(),"Temporary schema shadow")?;self.db.prepared("SELECT type,name,tbl_name,COALESCE(sql,'') FROM main.sqlite_master ORDER BY type,name",&[])}
 fn check_schema(&self)->R<()>{need(self.read_schema()?==self.schema,"Schema changed")}
 fn validate_initial_schema(&self)->R<()>{
  let rows=self.read_schema()?;
  fn normalize(s:&str)->String{s.chars().filter(|c|!c.is_ascii_whitespace()).map(|c|c.to_ascii_lowercase()).collect()}
  let allowed=[
   ["table","config","config","CREATE TABLE config (manifest_hash TEXT NOT NULL, version INTEGER NOT NULL)"],
   ["table","key_proofs","key_proofs","CREATE TABLE key_proofs (actor TEXT PRIMARY KEY, proof TEXT NOT NULL)"],
   ["table","records","records","CREATE TABLE records (eid TEXT PRIMARY KEY, actor TEXT NOT NULL, seq INTEGER NOT NULL, previous TEXT NOT NULL, digest TEXT NOT NULL, body TEXT NOT NULL, commit_no INTEGER UNIQUE, commit_proof TEXT, UNIQUE(actor,seq), CHECK((commit_no IS NULL) = (commit_proof IS NULL)), CHECK(seq>=1), CHECK(commit_no IS NULL OR commit_no>=1))"],
   ["index","sqlite_autoindex_key_proofs_1","key_proofs",""],
   ["index","sqlite_autoindex_records_1","records",""],
   ["index","sqlite_autoindex_records_2","records",""],
   ["index","sqlite_autoindex_records_3","records",""]
  ];
  need(rows.len()==allowed.len()&&allowed.iter().all(|a|rows.iter().any(|r|r.len()==4&&r[0]==a[0]&&r[1]==a[1]&&r[2]==a[2]&&normalize(&r[3])==normalize(a[3]))),"Untrusted initial schema")?;
  Ok(())
 }
 fn pin_manifest(&self)->R<()>{
  let _t=profile::time(&profile::PIN_MANIFEST);
  let x=self.db.prepared("SELECT manifest_hash,version,typeof(manifest_hash),typeof(version) FROM config",&[])?;
  need(x==vec![vec![self.mh.clone(),"1".into(),"text".into(),"integer".into()]],"Manifest mismatch")
 }
 fn check_meta(&self)->R<()>{
  self.pin_manifest()?;
  let r=self.db.prepared("SELECT actor,proof,typeof(actor),typeof(proof) FROM key_proofs",&[])?;need(r.len()==self.proofs.len(),"Key proof count mismatch")?;
  let mut seen=BTreeSet::new();for row in r{need(row.len()==4&&row[2]=="text"&&row[3]=="text"&&seen.insert(row[0].clone())&&self.proofs.get(&row[0]).is_some_and(|p|auth::eq(p,&row[1])),"Key proof mismatch")?;}Ok(())
 }
 fn txn<T>(&self,write:bool,f:impl FnOnce()->R<T>)->R<T>{
  self.check_path()?;self.check_deadline()?;
  let ms=self.deadline.get().map(|d|d.saturating_duration_since(Instant::now()).as_millis().min(5000) as i32).unwrap_or(5000);
  self.db.set_busy_timeout(ms)?;self.db.run(if write{"BEGIN IMMEDIATE"}else{"BEGIN"})?;
  let result=f().and_then(|v|{self.check_path()?;self.check_deadline()?;self.db.run("COMMIT")?;Ok(v)});
  if result.is_err(){let _=self.db.run("ROLLBACK");}result
 }
 fn shape(&self,e:&Value)->R<()>{
  let k=auth::text(&e["kind"]).ok_or("Invalid kind")?;let a=auth::text(&e["actor"]).ok_or("Invalid actor")?;
  let needed:&[&str]=match k{"hypothesis"=>&["text"],"offer"=>&["fact","evidence_sha256","recipients"],"receipt"=>&["offer"],"disposition"=>&["receipt","artifact_sha256","outcome","reason"],"verdict"=>&["disposition","artifact_sha256","passed","evidence_sha256"],"candidate"=>&["artifact_sha256"],"final_verify"=>&["candidate","artifact_sha256","checks","evidence_sha256"],_=>return Err("Invalid event schema".into())};
  let f:Vec<_>=["id","run_id","actor","kind"].into_iter().chain(needed.iter().copied()).collect();
  need(auth::keys(e,&f)&&auth::text(&e["id"]).is_some()&&e["run_id"]==self.manifest["run_id"],"Invalid event identity")?;
  let role=if matches!(k,"verdict"|"final_verify"){"verifiers"}else{"workers"};need(self.manifest[role].as_array().unwrap().iter().any(|x|x.as_str()==Some(a)),"Invalid role")?;
  for field in ["artifact_sha256","evidence_sha256"]{if e.get(field).is_some(){need(auth::hex(&e[field]).is_some(),"Invalid digest")?;}}
  for field in ["fact","offer","receipt","disposition","candidate"]{if e.get(field).is_some(){need(auth::text(&e[field]).is_some(),"Invalid reference")?;}}
  let bounded=|v:&Value|v.as_str().is_some_and(|s|crate::auth::nonblank(s)&&s.chars().count()<=1000);
  if k=="hypothesis"{need(bounded(&e["text"]),"Invalid hypothesis")?;}
  if k=="offer"{let r=e["recipients"].as_array().ok_or("Invalid recipients")?;let workers=self.manifest["workers"].as_array().unwrap();let mut seen=BTreeSet::new();need(!r.is_empty()&&r.len()<=10000&&r.iter().all(|x|auth::text(x).is_some_and(|s|s!=a&&seen.insert(s)&&workers.contains(x))),"Invalid recipients")?;}
  if k=="disposition"{need(matches!(e["outcome"].as_str(),Some("adopted"|"rejected"))&&bounded(&e["reason"]),"Invalid disposition")?;}
  if k=="verdict"{need(e["passed"].is_boolean(),"Invalid verdict")?;}
  if k=="candidate"{need(e["actor"]==self.manifest["candidate_worker"],"Invalid candidate actor")?;}
  if k=="final_verify"{let criteria=self.manifest["criteria"].as_array().unwrap();let checks=e["checks"].as_object().ok_or("Invalid checks")?;need(checks.len()==criteria.len()&&checks.iter().all(|(k,v)|criteria.contains(&json!(k))&&v.is_boolean()),"Invalid checks")?;}
  Ok(())
 }
 fn verify(&self,env:&Value)->R<Incoming>{
  need(auth::keys(env,&["event","sequence","previous","mac"]),"Invalid envelope")?;let e=&env["event"];self.shape(e)?;
  let seq=auth::seq(&env["sequence"]).ok_or("Invalid sequence")? as i64;
  let prev=auth::hex(&env["previous"]).ok_or("Invalid previous")?;let sig=auth::hex(&env["mac"]).ok_or("Invalid mac")?;
  need((seq==1)==(prev==ZERO),"Invalid chain fields")?;
  let actor=e["actor"].as_str().unwrap();let k=self.keys.get(actor).ok_or("Unknown actor")?;
  let msg=auth::message(&self.mh,e,seq as u64,prev)?;
  need(auth::eq(sig,&auth::hexd(&auth::mac(k,msg.as_bytes())?)),"Authentication failed")?;
  Ok(Incoming{eid:e["id"].as_str().unwrap().into(),actor:actor.into(),seq,prev:prev.into(),digest:auth::hash(env)?,body:auth::canonical(env)?})
 }
 fn proof(&self,n:i64,digest:&str,previous:&str)->R<String>{
  let m=auth::canonical(&json!({"domain":"swarm-signal/journal-commit/v1","manifest_sha256":self.mh,"commit_no":n,"digest":digest,"previous_proof":previous}))?;
  Ok(auth::hexd(&auth::mac(&self.commit_key,m.as_bytes())?))
 }
 fn decode(&self,r:&Record)->R<Value>{
  let env:Value=crate::strict_json::parse(r.incoming.body.as_bytes())?;
  need(self.verify(&env)?==r.incoming,"Row mismatch")?;
  need((r.commit==0&&r.proof.is_empty())||(r.commit>=1&&auth::hex(&json!(r.proof)).is_some()),"Invalid metadata")?;Ok(env)
 }
 fn check_written(&self,i:&Incoming,commit:i64,proof:&str)->R<()>{
  let rows=self.db.prepared(&format!("SELECT {FIELDS} FROM records WHERE eid=?"),&[Param::Text(&i.eid)])?;
  need(rows.len()==1,"Missing written row")?;let r=record(&rows[0])?;need(&r.incoming==i&&r.commit==commit&&r.proof==proof,"Written row mismatch")
 }
 fn append_inner(&self,env:&Value)->R<Value>{
  let i=self.verify(env)?;
  self.txn(true,||{
   self.check_schema()?;self.check_meta()?;
   let x=self.db.prepared(&format!("SELECT {FIELDS} FROM records WHERE eid=? OR (actor=? AND seq=?)"),&[Param::Text(&i.eid),Param::Text(&i.actor),Param::Int(i.seq)])?;
   if !x.is_empty(){need(x.len()==1,"Conflicting identity")?;let r=record(&x[0])?;need(r.incoming==i,"Conflicting identity")?;self.decode(&r)?;if r.commit!=0{return Ok(status("DUPLICATE"))}}
   else{let count=self.db.query("SELECT COUNT(*) FROM records")?[0][0].parse::<usize>().map_err(|_|"Invalid count")?;need(count<10000,"Journal capacity")?;}
   let h=self.db.prepared(&format!("SELECT {FIELDS} FROM records WHERE actor=? AND commit_no IS NOT NULL ORDER BY seq DESC LIMIT 1"),&[Param::Text(&i.actor)])?;
   let head=if h.is_empty(){None}else{let r=record(&h[0])?;self.decode(&r)?;Some(r.incoming)};
   let (n,d)=head.as_ref().map(|h|(h.seq,h.digest.as_str())).unwrap_or((0,ZERO));
   need(i.seq>n,"Stale sequence")?;
   if i.seq>n+1{if x.is_empty(){self.db.prepared("INSERT INTO records VALUES (?,?,?,?,?,?,NULL,NULL)",&params(&i))?;self.check_written(&i,0,"")?;}return Ok(status("GAP"))}
   need(auth::eq(&i.prev,d),"Previous digest mismatch")?;
   let rows=self.db.query("SELECT COUNT(commit_no),COALESCE(MAX(commit_no),0) FROM records")?;
   let n=rows[0][0].parse::<i64>().map_err(|_|"Invalid count")?;let max=rows[0][1].parse::<i64>().map_err(|_|"Invalid max")?;
   need(n==max,"Non-contiguous commit order")?;
   let prev=if max==0{ZERO.into()}else{let rows=self.db.prepared("SELECT commit_proof FROM records WHERE commit_no=?",&[Param::Int(max)])?;rows.first().and_then(|r|r.first()).ok_or("Invalid tail")?.clone()};
   need(auth::hex(&json!(prev)).is_some(),"Invalid proof")?;
   let num=max.checked_add(1).ok_or("Ordinal overflow")?;let proof=self.proof(num,&i.digest,&prev)?;
   if x.is_empty(){let mut p=params(&i).to_vec();p.push(Param::Int(num));p.push(Param::Text(&proof));self.db.prepared("INSERT INTO records VALUES (?,?,?,?,?,?,?,?)",&p)?;}
   else{self.db.prepared("UPDATE records SET commit_no=?,commit_proof=? WHERE eid=?",&[Param::Int(num),Param::Text(&proof),Param::Text(&i.eid)])?;}
   self.check_written(&i,num,&proof)?;Ok(status("ACCEPTED"))
  })
 }
 fn snapshot(&self)->R<(Vec<Value>,usize)>{
  self.check_schema()?;self.check_meta()?;
  let rows=self.db.prepared(&format!("SELECT {FIELDS} FROM records ORDER BY commit_no IS NULL,commit_no LIMIT 10001"),&[])?;need(rows.len()<=10000,"Journal capacity")?;
  let mut accepted=vec![];let mut pending=vec![];let mut state:BTreeMap<String,(i64,String)>=BTreeMap::new();let mut ids=BTreeSet::new();let mut slots=BTreeSet::new();let mut prior=ZERO.to_owned();
  for row in rows{let r=record(&row)?;let env=self.decode(&r)?;let i=r.incoming;need(ids.insert(i.eid.clone())&&slots.insert((i.actor.clone(),i.seq)),"Duplicate row")?;
   if r.commit==0{pending.push(i);continue}
   need(r.commit==accepted.len() as i64+1,"Invalid ordinal")?;need(auth::eq(&r.proof,&self.proof(r.commit,&i.digest,&prior)?),"Invalid global proof")?;prior=r.proof;
   let (n,d)=state.get(&i.actor).map(|(n,d)|(*n,d.as_str())).unwrap_or((0,ZERO));need(i.seq==n+1&&auth::eq(&i.prev,d),"Corrupt actor chain")?;
   state.insert(i.actor,(i.seq,i.digest));accepted.push(env);
  }
  for i in &pending{need(i.seq>state.get(&i.actor).map(|x|x.0).unwrap_or(0),"Stale pending")?;}Ok((accepted,pending.len()))
 }
 fn scoped(&self,events:&[Value],actor:&str)->R<Vec<usize>>{
  let workers=self.manifest["workers"].as_array().unwrap();let verifiers=self.manifest["verifiers"].as_array().unwrap();
  if verifiers.iter().any(|v|v.as_str()==Some(actor)){return Ok((0..events.len()).collect())}
  need(workers.iter().any(|v|v.as_str()==Some(actor)),"Invalid actor")?;
  let mut offers:BTreeMap<String,(String,BTreeSet<String>)>=BTreeMap::new();let mut receipts:BTreeMap<String,(String,BTreeSet<String>)>=BTreeMap::new();let mut dispos:BTreeMap<String,BTreeSet<String>>=BTreeMap::new();let mut candidates=BTreeSet::new();let mut visible=vec![];
  for (index,envelope) in events.iter().enumerate(){let e=&envelope["event"];let k=e["kind"].as_str().unwrap();let a=e["actor"].as_str().unwrap();let id=e["id"].as_str().unwrap();
   let recipients=match k{
    "hypothesis"=>BTreeSet::from([a.to_owned()]),
    "offer"=>{let targets:BTreeSet<_>=e["recipients"].as_array().unwrap().iter().map(|v|v.as_str().unwrap().to_owned()).collect();offers.insert(id.into(),(a.into(),targets.clone()));let mut r=targets;r.insert(a.into());r},
    "receipt"=>{let offer=offers.get(e["offer"].as_str().unwrap()).ok_or("Invalid routed receipt reference.")?;need(offer.1.contains(a),"Invalid routed receipt reference.")?;let r=BTreeSet::from([offer.0.clone(),a.into()]);receipts.insert(id.into(),(a.into(),r.clone()));r},
    "disposition"=>{let prior=receipts.get(e["receipt"].as_str().unwrap()).ok_or("Invalid routed disposition reference.")?;need(prior.0==a,"Invalid routed disposition reference.")?;dispos.insert(id.into(),prior.1.clone());prior.1.clone()},
    "verdict"=>dispos.get(e["disposition"].as_str().unwrap()).ok_or("Invalid routed verdict reference.")?.clone(),
    "candidate"=>{candidates.insert(id.to_owned());workers.iter().map(|x|x.as_str().unwrap().to_owned()).collect()},
    "final_verify"=>{need(candidates.contains(e["candidate"].as_str().unwrap()),"Invalid routed final reference.")?;workers.iter().map(|x|x.as_str().unwrap().to_owned()).collect()},
    _=>return Err("Invalid event type".into())
   };
   if recipients.contains(actor){visible.push(index)}
  }Ok(visible)
 }
 fn versions(&self)->R<(String,String)>{
  let _t=profile::time(&profile::VERSION);
  self.check_path()?;self.check_schema()?;
  let data=self.db.prepared("PRAGMA data_version",&[])?[0][0].clone();let schema=self.db.prepared("PRAGMA schema_version",&[])?[0][0].clone();
  Ok((data,schema))
 }
 fn cached_read(&self)->R<Rc<Vec<Value>>>{
  let _t=profile::time(&profile::CACHED_READ);
  let ver=self.versions()?;
  if let Some(c)=self.cache.borrow().as_ref(){if (&c.data_version,&c.schema_version)==(&ver.0,&ver.1){
   // Same snapshot/version/path: pin manifest rather than re-read all actor proofs.
   self.pin_manifest()?;
   profile::count(&profile::CACHE_HIT);return Ok(c.events.clone())
  }}
  profile::count(&profile::CACHE_MISS);let (events,_)={let _t=profile::time(&profile::SNAPSHOT);self.snapshot()?};let eligible={let _t=profile::time(&profile::SNAPSHOT_ELIGIBILITY);events.iter().try_fold(0usize,|total,e|auth::canonical(e).ok().and_then(|s|total.checked_add(s.len()+64))).is_some_and(|n|n<=self.cache_limit)};
  let events=Rc::new(events);
  if eligible{*self.cache.borrow_mut()=Some(ReadCache{data_version:ver.0,schema_version:ver.1,events:events.clone(),feeds:BTreeMap::new(),refs:0});}
  else{profile::count(&profile::CACHE_INELIGIBLE);*self.cache.borrow_mut()=None;}
  Ok(events)
 }
 fn feed_indices(&self,a:&Rc<Vec<Value>>,actor:&str)->R<Vec<usize>>{
  let _t=profile::time(&profile::FEED_INDEX);
  if let Some(c)=self.cache.borrow().as_ref(){if Rc::ptr_eq(a,&c.events){if let Some(v)=c.feeds.get(actor){profile::count(&profile::FEED_HIT);return Ok(v.clone())}}}
  profile::count(&profile::FEED_MISS);let v={let _t=profile::time(&profile::SCOPED);self.scoped(a,actor)?};
  if let Some(c)=self.cache.borrow_mut().as_mut(){if Rc::ptr_eq(a,&c.events)&&c.refs+v.len()<=200000{c.refs+=v.len();c.feeds.insert(actor.into(),v.clone());}}
  Ok(v)
 }
 fn window(&self,q:&Value,feed:bool)->R<Value>{
  let _t=profile::time(&profile::WINDOW);
  let cursor=q["cursor"].as_u64().and_then(|n|usize::try_from(n).ok()).ok_or("Invalid page bounds")?;
  let limit=q["limit"].as_u64().filter(|n|*n>=1&&*n<=100).ok_or("Invalid page bounds")? as usize;
  let anchor=q.get("anchor").filter(|x|!x.is_null()).map(|x|auth::hex(x).ok_or("Invalid feed anchor")).transpose()?;
  let before=self.versions()?;
  let result=self.txn(false,||{
   let a=self.cached_read()?;
   let positions=if feed{Some(self.feed_indices(&a,q["actor"].as_str().ok_or("Invalid feed actor")?)?)}else{None};
   let total=positions.as_ref().map(|x|x.len()).unwrap_or(a.len());need(cursor<=total,"Invalid cursor")?;
   let get=|i:usize|->&Value{&a[positions.as_ref().map(|x|x[i]).unwrap_or(i)]};
   if let Some(expected)=anchor{let _t=profile::time(&profile::ANCHOR);let mut prior=[0u8;32];for i in 0..cursor{let body=auth::canonical(get(i))?;let digest=auth::sha(body.as_bytes())?;let mut data=[0u8;64];data[..32].copy_from_slice(&prior);data[32..].copy_from_slice(&digest);prior=auth::sha(&data)?;}
    need(auth::eq(expected,&auth::hexd(&prior)),"Feed checkpoint diverged")?;
   }
   let end=cursor.saturating_add(limit).min(total);let slice:Vec<_>=(cursor..end).map(|i|get(i).clone()).collect();Ok(json!([total,slice]))
  });
  if result.is_err()||self.versions().ok()!=Some(before){*self.cache.borrow_mut()=None;}
  result
 }
 pub(crate) fn certificate_snapshot(&self,vk:&[u8])->R<(Value,Vec<Value>)>{
  let (envelopes,pending)=self.txn(false,||self.snapshot())?;
  need(pending==0,"Pending journal")?;let effective=auth::effective(vk)?;
  for key in self.keys.values(){need(auth::effective(key)?!=effective,"Verifier key is not independent")?;}
  Ok((self.manifest.clone(),envelopes))
 }
 pub fn call(&self,q:&Value)->R<Value>{match q["op"].as_str(){
  Some("journal_cert_issue")|Some("journal_cert_verify")=>crate::certificate::call(self,q),
  Some("journal_append")=>{*self.cache.borrow_mut()=None;Ok(self.append_inner(&q["envelope"]).unwrap_or_else(|_|status("REJECTED")))},
  Some("journal_page")=>self.window(q,false),Some("journal_feed")=>self.window(q,true),
  Some("journal_events")=>{let (a,_)=self.txn(false,||self.snapshot())?;Ok(json!(a))},
  Some("journal_audit")=>Ok(self.txn(false,||{let (a,p)=self.snapshot()?;if p!=0{return Ok(block())}let b=match completion::artifact(q){Ok(b)=>b,Err(_)=>return Ok(completion::blocked("Supply nonempty artifact bytes up to 1 MiB.".into()))};Ok(completion::audit(&self.manifest,&json!(a.iter().map(|e|e["event"].clone()).collect::<Vec<_>>()),&b))}).unwrap_or_else(|_|block())),
  _=>Err("Unsupported journal operation".into())
 }}
}
