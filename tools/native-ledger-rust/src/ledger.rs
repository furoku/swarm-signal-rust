use crate::db::{Db,R,quote};
use serde_json::{Value as V,json};
use std::{collections::{BTreeMap,HashMap,HashSet},time::{SystemTime,UNIX_EPOCH}};
use base64::{Engine as _,engine::general_purpose::URL_SAFE_NO_PAD};
fn err<T>(s:&str)->R<T>{Err(s.into())}
fn req(b:bool,s:&str)->R<()>{if b{Ok(())}else{err(s)}}
fn txt(v:&V,max:usize)->R<&str>{let s=v.as_str().ok_or("text required")?;req(s.chars().count()<=max&&crate::auth::nonblank(s),"invalid text")?;Ok(s)}
fn arr(v:&V)->R<&Vec<V>>{v.as_array().ok_or("array required".into())}
fn ix(v:&V)->R<usize>{v.as_u64().and_then(|x|usize::try_from(x).ok()).ok_or("integer required".into())}
fn seq(v:&V)->R<String>{req(v.is_number(),"integer sequence required")?;let s=v.to_string();req(!s.is_empty()&&s.bytes().all(|b|b.is_ascii_digit())&&s!="0","invalid sequence")?;Ok(s)}
fn seq_add(s:&str,offset:usize)->R<V>{let mut b=s.as_bytes().to_vec();let mut add=offset;for c in b.iter_mut().rev(){let z=usize::from(*c-b'0')+add;*c=b'0'+(z%10) as u8;add=z/10;}if add>0{let mut p=add.to_string().into_bytes();p.extend(b);b=p}serde_json::from_slice(&b).map_err(|_|"invalid sequence".into())}
fn digest(v:&V)->R<String>{let d=txt(v,64)?;req(d.len()==64&&d.bytes().all(|b|b.is_ascii_digit()||(b'a'..=b'f').contains(&b)),"invalid digest")?;let mut b=Vec::new();for i in (0..64).step_by(2){b.push(u8::from_str_radix(&d[i..i+2],16).map_err(|_|"digest")?)}Ok(URL_SAFE_NO_PAD.encode(b))}
fn undigest(v:&V)->R<String>{let s=txt(v,64)?;let b=URL_SAFE_NO_PAD.decode(s).map_err(|_|"invalid digest encoding")?;req(b.len()==32&&URL_SAFE_NO_PAD.encode(&b)==s,"digest encoding")?;Ok(b.iter().map(|z|format!("{z:02x}")).collect())}
fn wire(v:&V)->String{serde_json::to_string(v).expect("serialize Value")}
fn parse(s:&str)->R<V>{let v:V=serde_json::from_str(s).map_err(|_|"invalid JSON")?;req(wire(&v)==s,"noncanonical journal")?;Ok(v)}
fn strings(v:&V,min:usize,max:usize,sort:bool)->R<Vec<String>>{let a=arr(v)?;req(a.len()>=min&&a.len()<=max,"invalid array length")?;let mut seen=HashSet::new();let mut out=Vec::new();for x in a{let t=txt(x,100)?.to_owned();req(seen.insert(t.clone()),"duplicate value")?;out.push(t)}if sort{out.sort()}Ok(out)}
fn clock()->i64{SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_millis() as i64}
#[derive(Clone)] struct Row{kind:String,worker:String,eid:String,seq:String,time:i64,args:Vec<V>,fact:Option<V>,info:V}
#[derive(Clone)] struct State {
 roles:V, profiles:Option<V>, base:Option<i64>, rows:Vec<Row>, events:HashMap<String,usize>, facts:HashMap<String,usize>,
 hyp:HashSet<String>, receipts:HashMap<(String,String),usize>, changes:HashMap<(String,String,String),usize>, verdicts:HashMap<String,usize>,
 bytes:usize, route_rows:Vec<V>, meta:HashMap<usize,(Vec<String>,bool)>, pulls:HashMap<(String,String),usize>,
 route_bytes:usize,delivery:usize,replay_bytes:usize,replays:usize,
 received_cursors:HashMap<String,HashSet<usize>>,warning_index:HashMap<String,Vec<usize>>,tag_index:HashMap<(String,String),Vec<usize>>
}
impl State{
 fn new(roles:V,profiles:Option<V>)->Self{Self{roles,profiles,base:None,rows:vec![],events:HashMap::new(),facts:HashMap::new(),hyp:HashSet::new(),receipts:HashMap::new(),changes:HashMap::new(),verdicts:HashMap::new(),bytes:0,route_rows:vec![],meta:HashMap::new(),pulls:HashMap::new(),route_bytes:0,delivery:0,replay_bytes:0,replays:0,received_cursors:HashMap::new(),warning_index:HashMap::new(),tag_index:HashMap::new()}}
 fn role(&self,k:&str,w:&str)->bool{self.roles[if k=="v"{"verifiers"}else{"workers"}].as_array().unwrap().iter().any(|x|x==w)}
 fn actor(&self,k:&str,w:&str,s:&V)->R<String>{req(self.role(k,w),"unregistered role")?;Ok(format!("{w}:{}",seq(s)?))}
 fn get(&self,c:usize,k:&str)->R<&Row>{let r=self.rows.get(c.checked_sub(1).ok_or("invalid prior reference")?).ok_or("invalid prior reference")?;req(r.kind==k,"invalid prior kind")?;Ok(r)}
 fn fact_ref(&self,f:&str)->R<usize>{self.facts.get(f).copied().ok_or("unknown fact".into())}
 fn fact(&self,c:usize)->R<V>{self.get(c,"o")?.fact.clone().ok_or("missing fact".into())}
 fn result(&self,c:usize,accepted:bool)->R<V>{let r=self.rows.get(c.checked_sub(1).ok_or("cursor")?).ok_or("cursor")?;let mut v=json!({"event_id":r.eid,"accepted":accepted});match r.kind.as_str(){"o"=>v["fact_id"]=r.fact.as_ref().unwrap()["fact_id"].clone(),"r"=>{v["fact"]=r.fact.clone().unwrap();v["receipt_event_id"]=json!(r.eid)},"a"=>v["adoption_id"]=json!(r.eid),_=>{}}Ok(v)}
 fn apply(&mut self,w:&V,bytes:usize)->R<()>{
  req(w.as_object().map_or(false,|x|x.len()==1),"invalid wire")?;let e=arr(&w["e"])?;req(e.len()>=5,"invalid wire")?;
  let k=txt(&e[0],1)?.to_owned();let worker=txt(&e[1],100)?.to_owned();let eid=self.actor(&k,&worker,&e[2])?;let sq=seq(&e[2])?;
  let t=e[3].as_i64().ok_or("timestamp")?;let time=match self.base {Some(b)=>b.checked_add(t).ok_or("timestamp overflow")?,None=>t};req(time>=0,"timestamp")?;
  req(!self.events.contains_key(&eid)&&!self.facts.contains_key(&eid),"event ID conflict")?;let a=e[4..].to_vec();
  let c=self.rows.len()+1;let mut fact=None;let mut info=V::Null;
  match k.as_str(){
   "h"=>{req(a.len()==1&&!self.hyp.contains(&worker),"hypothesis immutable")?;txt(&a[0],500)?;},
   "o"=>{req(a.len()==6&&self.hyp.contains(&worker),"independent hypothesis required")?;let f=txt(&a[0],100)?;let topic=txt(&a[1],100)?;let claim=txt(&a[2],500)?;let reference=txt(&a[3],500)?;let d=undigest(&a[4])?;req(!self.facts.contains_key(f)&&!self.events.contains_key(f)&&f!=eid,"fact ID conflict")?;let parents=arr(&a[5])?;req(parents.len()<=64,"parent limit")?;let mut seen=HashSet::new();for p in parents{let i=ix(p)?;req(seen.insert(i)&&self.rows.get(i.wrapping_sub(1)).map_or(false,|r|r.kind=="o"||r.kind=="r"),"invalid parent")?}fact=Some(json!({"fact_id":f,"topic":topic,"claim":claim,"evidence_ref":reference,"evidence_sha256":d,"worker":worker}));},
   "r"=>{req(a.len()==1&&self.hyp.contains(&worker),"independent hypothesis required")?;let f=self.fact(ix(&a[0])?)?;req(f["worker"]!=worker&&!self.receipts.contains_key(&(worker.clone(),f["fact_id"].as_str().unwrap().to_owned())),"self or duplicate receipt")?;fact=Some(f);},
   "a"=>{req(a.len()==4,"invalid adoption")?;let r=self.get(ix(&a[0])?,"r")?;req(r.worker==worker,"receipt belongs to another worker")?;let d=undigest(&a[1])?;let change=txt(&a[2],500)?;let outcome=ix(&a[3])?;req(outcome<=1&&!self.changes.contains_key(&(worker.clone(),d.clone(),change.into())),"invalid adoption")?;fact=r.fact.clone();info=json!({"receipt_event_id":r.eid,"artifact_sha256":d,"change_ref":change,"outcome":if outcome==1{"adopted"}else{"rejected"}});},
   "v"=>{req(a.len()==3,"invalid verdict")?;let r=self.get(ix(&a[0])?,"a")?;let passed=a[1].as_bool().ok_or("invalid verdict")?;let evidence=txt(&a[2],500)?;req(!self.verdicts.contains_key(&r.eid),"verdict immutable")?;info=json!({"adoption_id":r.eid,"artifact_sha256":r.info["artifact_sha256"],"passed":passed,"evidence_ref":evidence});},
   _=>return err("unknown kind")
  }
  match k.as_str(){"h"=>{self.hyp.insert(worker.clone());},"o"=>{self.facts.insert(fact.as_ref().unwrap()["fact_id"].as_str().unwrap().into(),c);},"r"=>{self.receipts.insert((worker.clone(),fact.as_ref().unwrap()["fact_id"].as_str().unwrap().into()),c);self.received_cursors.entry(worker.clone()).or_default().insert(ix(&a[0])?);},"a"=>{self.changes.insert((worker.clone(),info["artifact_sha256"].as_str().unwrap().into(),info["change_ref"].as_str().unwrap().into()),c);},"v"=>{self.verdicts.insert(info["adoption_id"].as_str().unwrap().into(),c);},_=>unreachable!()}
  if self.base.is_none(){self.base=Some(time)}self.events.insert(eid.clone(),c);self.rows.push(Row{kind:k,worker,eid,seq:sq,time,args:a,fact,info});self.bytes+=bytes;Ok(())
 }
 fn commit(&mut self,db:&Db,k:&str,w:&str,s:&V,a:Vec<V>)->R<V>{
  let eid=self.actor(k,w,s)?;if let Some(&c)=self.events.get(&eid){let r=&self.rows[c-1];req(r.kind==k&&r.args==a,"conflicting duplicate event")?;return self.result(c,false)}
  let t=clock();let delta=self.base.map_or(t,|b|t-b);let mut e=vec![json!(k),json!(w),s.clone(),json!(delta)];e.extend(a);let v=json!({"e":e});let enc=wire(&v);self.apply(&v,enc.len())?;let c=db.journal("receipt_journal",&enc)?;req(c==self.rows.len(),"journal discontinuity")?;self.result(c,true)
 }
 fn route_key(w:&str,start:&V,request:&V)->R<(String,String)>{Ok((w.into(),if request.is_null(){format!("seq:{}",seq(start)?)}else{format!("req:{}",txt(request,100)?)}))}
 fn response(&self,p:&V)->R<V>{
  let a=arr(p)?;req(a.len()==8&&a[0]=="p","invalid pull")?;let w=txt(&a[1],100)?;let start=seq(&a[2])?;let mut receipts=vec![];let ids=arr(&a[5])?;
  for (i,c) in ids.iter().enumerate(){let r=self.get(ix(c)?,"r")?;req(r.worker==w&&json!(r.seq)==json!(seq_add(&start,i)?.to_string()),"receipt sequence")?;let mut f=r.fact.clone().ok_or("fact")?;let fact_c=self.fact_ref(f["fact_id"].as_str().ok_or("fact")?)?;let (tags,warn)=self.meta.get(&fact_c).ok_or("missing routing metadata")?;f["tags"]=json!(tags);f["priority"]=json!(if *warn{"warning"}else{"normal"});receipts.push(json!({"event_id":r.eid,"receipt_event_id":r.eid,"accepted":true,"fact":f}));}
  Ok(json!({"receipts":receipts,"next_sequence":seq_add(&start,ids.len())?,"pending_warnings":ix(&a[6])?,"pending_relevant":ix(&a[7])?}))
 }
 fn apply_route(&mut self,v:&V,bytes:usize)->R<()>{
  let a=arr(v)?;let c=self.route_rows.len()+1;match a.first().and_then(V::as_str).unwrap_or(""){
  "o"=>{req(a.len()==4,"invalid route offer")?;let f=ix(&a[1])?;self.get(f,"o")?;let tags=strings(&a[2],1,16,true)?;req(json!(tags)==a[2]&&!self.meta.contains_key(&f),"invalid route tags")?;let warn=a[3].as_bool().ok_or("priority")?;let topic=self.get(f,"o")?.fact.as_ref().unwrap()["topic"].as_str().unwrap().to_owned();if warn { self.warning_index.entry(topic).or_default().push(f); } else { for t in &tags {self.tag_index.entry((topic.clone(),t.clone())).or_default().push(f);} }self.meta.insert(f,(tags,warn));},
  "p"=>{req(a.len()==8,"invalid route pull")?;let w=txt(&a[1],100)?;let key=Self::route_key(w,&a[2],&a[4])?;let k=ix(&a[3])?;req((1..=50).contains(&k)&&arr(&a[5])?.len()<=k&&!self.pulls.contains_key(&key),"invalid route pull")?;let r=self.response(v)?;self.delivery+=wire(&r).len();self.pulls.insert(key,c);},
  "d"=>{req(a.len()==2,"invalid replay")?;let p=self.route_rows.get(ix(&a[1])?.wrapping_sub(1)).ok_or("prior pull")?;let r=self.response(p)?;let n=wire(&r).len();self.delivery+=n;self.replay_bytes+=n;self.replays+=1;},
  _=>return err("unknown route record")
  }self.route_bytes+=bytes;self.route_rows.push(v.clone());Ok(())
 }
 fn insert_route(&mut self,db:&Db,v:V)->R<usize>{let s=wire(&v);self.apply_route(&v,s.len())?;let c=db.journal("route_journal",&s)?;req(c==self.route_rows.len(),"route discontinuity")?;Ok(c)}
 fn rank(&self,w:&str,k:usize)->R<(Vec<usize>,usize,usize)>{
  let p=self.profiles.as_ref().and_then(|p|p.get(w)).ok_or("worker profile")?;
  let topics=arr(&p["topics"])?;let tags=arr(&p["tags"])?;
  let received=self.received_cursors.get(w);
  let fresh=|c:&usize|self.rows[*c-1].worker!=w&&received.map_or(true,|r|!r.contains(c));
  let mut warning=vec![];let mut scores:HashMap<usize,usize>=HashMap::new();
  for t in topics{let topic=t.as_str().ok_or("topic")?;
   if let Some(v)=self.warning_index.get(topic){warning.extend(v.iter().copied().filter(&fresh));}
   for g in tags{let tag=g.as_str().ok_or("tag")?;if let Some(v)=self.tag_index.get(&(topic.into(),tag.into())){for c in v.iter().filter(|c|fresh(c)){*scores.entry(*c).or_default()+=1}}}
  }
  warning.sort_unstable();let mut regular:Vec<_>=scores.into_iter().map(|(c,s)|(std::cmp::Reverse(s),c)).collect();regular.sort_unstable();let wn=warning.len();let total=wn+regular.len();warning.extend(regular.into_iter().map(|(_,c)|c).take(k.saturating_sub(wn)));warning.truncate(k);let n=warning.len();Ok((warning,wn.saturating_sub(n),total-n))
 }
 fn refresh(&mut self,db:&Db)->R<()>{
  for r in db.rows("receipt_journal",self.rows.len(),None)? {let c:usize=r[0].parse().map_err(|_|"cursor")?;req(c==self.rows.len()+1,"base discontinuity")?;self.apply(&parse(&r[1])?,r[1].len())?}
  if self.profiles.is_some(){for r in db.rows("route_journal",self.route_rows.len(),None)?{let c:usize=r[0].parse().map_err(|_|"cursor")?;req(c==self.route_rows.len()+1,"route discontinuity")?;self.apply_route(&parse(&r[1])?,r[1].len())?}}
  Ok(())
 }
 fn report(&self)->V{
  let(mut edges, mut rejected, mut unverified, mut failed)=(vec![],0,0,0);
  for r in &self.rows {if r.kind!="a"{continue}if r.info["outcome"]=="rejected"{rejected+=1;continue}let Some(&c)=self.verdicts.get(&r.eid)else{unverified+=1;continue};let v=&self.rows[c-1];if v.info["passed"]!=true{failed+=1;continue}let f=r.fact.as_ref().unwrap();edges.push(json!({"producer":f["worker"],"sender":f["worker"],"worker":r.worker,"recipient":r.worker,"fact_id":f["fact_id"],"receipt_event_id":r.info["receipt_event_id"],"adoption_id":r.eid,"artifact_sha256":r.info["artifact_sha256"],"change_ref":r.info["change_ref"],"verifier":v.worker,"verification_event_id":v.eid,"evidence_ref":v.info["evidence_ref"]}));}
  let mut lat=vec![];for c in self.receipts.values(){let r=&self.rows[*c-1];let id=r.fact.as_ref().unwrap()["fact_id"].as_str().unwrap();let o=&self.rows[self.facts[id]-1];if r.time>=o.time{lat.push((r.time-o.time)as f64/1000.0)}}lat.sort_by(|a,b|a.total_cmp(b));let mid=if lat.is_empty(){None}else if lat.len()%2==1{Some(lat[lat.len()/2])}else{Some((lat[lat.len()/2-1]+lat[lat.len()/2])/2.0)};
  let possible=self.facts.len()*(self.roles["workers"].as_array().unwrap().len()-1);let count=edges.len();
  let mut r=json!({"offers":self.facts.len(),"receipts":self.receipts.len(),"verified_adoptions":count,"rejected_adoptions":rejected,"unverified_adoptions":unverified,"failed_verifications":failed,"verified_edges":edges,"wire_bytes":self.bytes,"density_per_kib":if self.bytes==0{0.0}else{1024.0*count as f64/self.bytes as f64},"coverage":if possible==0{0.0}else{self.receipts.len()as f64/possible as f64},"possible_receipts":possible,"unreceived":possible-self.receipts.len(),"latency":{"samples":lat.len(),"unknown":self.receipts.len()-lat.len(),"p50_seconds":mid,"scope":"local wall-clock observations, not network latency"},"event_count":self.rows.len(),"scope":"local verified assertion protocol, not authentication or comprehension","wire_scope":"accepted canonical event payload UTF-8 only; excludes SQLite metadata, manifest authorization spec and artifact transfer; no attempted-network traffic claim"});
  if let Some(p)=&self.profiles{let route=self.route_bytes+wire(p).len();let total=self.bytes+route+self.delivery;r["ledger_wire_bytes"]=json!(self.bytes);r["route_wire_bytes"]=json!(route);r["delivery_bytes"]=json!(self.delivery);r["total_communication_bytes"]=json!(total);r["density_per_kib"]=json!(if total==0{0.0}else{1024.0*count as f64/total as f64});r["replay_deliveries"]=json!(self.replays);r["replay_delivery_bytes"]=json!(self.replay_bytes);r["routing_scope"]=json!("Committed canonical base event bytes, route profile manifest and compact route records, each full returned response including replay counted; excludes base role manifest (judge can normalize separately), SQLite overhead and artifact transfer; not network bytes.");}r
 }
}
fn config(spec:&V)->R<(V,Option<V>)>{
 let o=spec.as_object().ok_or("invalid spec")?;req(o.len()==2||o.len()==3&&o.contains_key("profiles"),"invalid spec")?;let workers=strings(&spec["workers"],2,100,false)?;let verifiers=strings(&spec["verifiers"],1,1000,false)?;req(workers.iter().all(|w|!verifiers.contains(w)),"roles overlap")?;
 let roles=json!({"workers":workers,"verifiers":verifiers});
 let profiles=if let Some(p)=spec.get("profiles"){let map=p.as_object().ok_or("invalid profiles")?;req(map.len()==workers.len(),"invalid profiles")?;let mut out=BTreeMap::new();for w in &workers{let v=map.get(w).ok_or("missing profile")?;req(v.as_object().map_or(false,|x|x.len()==2),"invalid profile")?;out.insert(w.clone(),json!({"topics":strings(&v["topics"],1,16,true)?,"tags":strings(&v["tags"],1,16,true)?}));}Some(json!(out))}else{None};
 Ok((roles,profiles))
}
pub struct Ledger{db:Db,state:State}
impl Ledger{
 pub fn open(path:&str,spec:Option<V>)->R<Self>{
  let given=spec.as_ref().map(config).transpose()?;let db=Db::open(path)?;db.run("BEGIN IMMEDIATE")?;
  let setup=(||->R<(V,Option<V>)>{
   db.run("CREATE TABLE IF NOT EXISTS receipt_manifest(id INTEGER PRIMARY KEY CHECK(id=1),spec TEXT NOT NULL); CREATE TABLE IF NOT EXISTS receipt_journal(cursor INTEGER PRIMARY KEY AUTOINCREMENT,wire TEXT NOT NULL)")?;
   let rows=db.query("SELECT spec FROM receipt_manifest WHERE id=1")?;
   let roles=if rows.is_empty(){let r=given.as_ref().ok_or("new ledger requires spec")?.0.clone();db.run(&format!("INSERT INTO receipt_manifest VALUES(1,{})",quote(&wire(&r))))?;r}else{let r=parse(&rows[0][0])?;let (r,_)=config(&r)?;if let Some((expected,_))=&given{req(*expected==r,"spec mismatch")?}r};
   let route_exists=!db.query("SELECT name FROM sqlite_master WHERE type='table' AND name='route_manifest'")?.is_empty();
   let routed=given.as_ref().map_or(route_exists,|x|x.1.is_some());
   req(!route_exists||routed,"refuse base access to routed ledger")?;
   let profiles=if routed{db.run("CREATE TABLE IF NOT EXISTS route_manifest(id INTEGER PRIMARY KEY CHECK(id=1),wire TEXT NOT NULL); CREATE TABLE IF NOT EXISTS route_journal(cursor INTEGER PRIMARY KEY AUTOINCREMENT,wire TEXT NOT NULL)")?;
   let rows=db.query("SELECT wire FROM route_manifest WHERE id=1")?;
   let p=if rows.is_empty(){let p=given.as_ref().and_then(|g|g.1.clone()).ok_or("new routed ledger needs profiles")?;db.run(&format!("INSERT INTO route_manifest VALUES(1,{})",quote(&wire(&p))))?;p}else{let p=parse(&rows[0][0])?;let mut combined=roles.clone();combined["profiles"]=p;let (_,p)=config(&combined)?;let p=p.ok_or("profiles")?;if let Some((_,expected))=&given{req(*expected==Some(p.clone()),"profile mismatch")?}p};Some(p)}else{None};Ok((roles,profiles))
  })();let (roles,profiles)=match setup{Ok(x)=>{db.run("COMMIT")?;x},Err(e)=>{let _=db.run("ROLLBACK");return Err(e)}};
  let mut out=Self{db,state:State::new(roles,profiles)};out.db.run("BEGIN")?;let res=out.state.refresh(&out.db);match res{Ok(_)=>out.db.run("COMMIT")?,Err(e)=>{let _=out.db.run("ROLLBACK");return Err(e)}}Ok(out)
 }
 pub fn call(&mut self,q:&V)->R<V>{
  let op=txt(&q["op"],40)?;
  req(q.is_object(),"object required")?;
  let read=matches!(op,"report"|"observe"|"observe_routes");
  self.db.run(if read{"BEGIN"}else{"BEGIN IMMEDIATE"})?;
  let result=(||->R<V>{self.state.refresh(&self.db)?;self.dispatch(op,q)})();
  match result{Ok(v)=>match self.db.run("COMMIT"){Ok(())=>Ok(v),Err(e)=>{let _=self.db.run("ROLLBACK");self.reset();Err(e)}},Err(e)=>{let _=self.db.run("ROLLBACK");self.reset();Err(e)}}
 }
 fn reset(&mut self){self.state=State::new(self.state.roles.clone(),self.state.profiles.clone());}
 fn dispatch(&mut self,op:&str,q:&V)->R<V>{
  let s=&mut self.state;let db=&self.db;
  match op{
   "hypothesis"=>{let w=txt(&q["worker"],100)?;txt(&q["text"],500)?;s.commit(db,"h",w,&q["seq"],vec![q["text"].clone()])},
   "offer"=>{
    let w=txt(&q["worker"],100)?;let f=txt(&q["fact_id"],100)?;txt(&q["topic"],100)?;txt(&q["claim"],500)?;txt(&q["evidence_ref"],500)?;let d=digest(&q["evidence_sha256"])?;
    let parent_value=q.get("parents").cloned().unwrap_or(json!([]));let parents=arr(&parent_value)?;req(parents.len()<=64,"parent limit")?;let mut seen=HashSet::new();let mut refs=vec![];for p in parents{let id=txt(p,200)?;req(seen.insert(id),"duplicate parent")?;let c=s.facts.get(id).or_else(||s.events.get(id)).copied().ok_or("unknown parent")?;let r=&s.rows[c-1];req(r.kind=="r"||r.kind=="o"&&r.fact.as_ref().unwrap()["fact_id"]==id,"invalid parent")?;refs.push(json!(c))}
    let routing=if s.profiles.is_some(){let tags=strings(&q["tags"],1,16,true)?;let pri=q.get("priority").map(|v|txt(v,10)).transpose()?.unwrap_or("normal");req(pri=="normal"||pri=="warning","invalid priority")?;Some((tags,pri=="warning"))}else{None};
    let r=s.commit(db,"o",w,&q["seq"],vec![json!(f),q["topic"].clone(),q["claim"].clone(),q["evidence_ref"].clone(),json!(d),json!(refs)])?;
    if let Some((tags,warn))=routing{let c=s.fact_ref(f)?;if let Some(m)=s.meta.get(&c){req(*m==(tags,warn),"route conflict")?}else{req(r["accepted"]==true,"missing route data")?;s.insert_route(db,json!(["o",c,tags,warn]))?;}}Ok(r)
   },
   "receive"=>{req(s.profiles.is_none(),"use pull for routed receipt")?;let w=txt(&q["worker"],100)?;let f=txt(&q["fact_id"],100)?;let c=s.fact_ref(f)?;s.commit(db,"r",w,&q["seq"],vec![json!(c)])},
   "pull"=>{
    req(s.profiles.is_some(),"not routed")?;let w=txt(&q["worker"],100)?;let start=seq(&q["seq_start"])?;req(s.hyp.contains(w),"hypothesis required")?;let k=if q.get("limit").is_some(){ix(&q["limit"])?}else{10};req((1..=50).contains(&k),"invalid limit")?;let request=q.get("request_id").cloned().unwrap_or(V::Null);let key=State::route_key(w,&q["seq_start"],&request)?;
    if let Some(&prior)=s.pulls.get(&key){let p=s.route_rows[prior-1].clone();req(p[2]==q["seq_start"]&&ix(&p[3])?==k,"conflicting replay")?;let result=s.response(&p)?;s.insert_route(db,json!(["d",prior]))?;return Ok(result)}
    let (selected,pw,pr)=s.rank(w,k)?;for i in 0..selected.len(){let sq=seq_add(&start,i)?;let eid=s.actor("r",w,&sq)?;req(!s.events.contains_key(&eid)&&!s.facts.contains_key(&eid),"receipt range conflict")?;}
    let mut ids=vec![];for(i,c)in selected.iter().enumerate(){let sq=seq_add(&start,i)?;let r=s.commit(db,"r",w,&sq,vec![json!(c)])?;req(r["accepted"]==true,"receipt duplicate")?;ids.push(s.rows.len());}
    let p=json!(["p",w,q["seq_start"],k,request,ids,pw,pr]);s.insert_route(db,p.clone())?;s.response(&p)
   },
   "adopt"=>{let w=txt(&q["worker"],100)?;let f=txt(&q["fact_id"],100)?;let receipt=txt(&q["receipt_event_id"],200)?;let d=digest(&q["artifact_sha256"])?;let change=txt(&q["change_ref"],500)?;let outcome=txt(&q["outcome"],10)?;req(outcome=="adopted"||outcome=="rejected","invalid outcome")?;let c=*s.events.get(receipt).ok_or("receipt mismatch")?;let r=s.get(c,"r")?;req(r.worker==w&&r.fact.as_ref().unwrap()["fact_id"]==f,"receipt mismatch")?;s.commit(db,"a",w,&q["seq"],vec![json!(c),json!(d),json!(change),json!(if outcome=="adopted"{1}else{0})])},
   "verify_adoption"=>{let w=txt(&q["verifier"],100)?;let adoption=txt(&q["adoption_id"],200)?;digest(&q["artifact_sha256"])?;let pass=q["passed"].as_bool().ok_or("invalid verdict")?;let evidence=txt(&q["evidence_ref"],500)?;let c=*s.events.get(adoption).ok_or("adoption mismatch")?;let r=s.get(c,"a")?;req(r.info["artifact_sha256"]==q["artifact_sha256"],"adoption digest mismatch")?;s.commit(db,"v",w,&q["seq"],vec![json!(c),json!(pass),json!(evidence)])},
   "report"=>Ok(s.report()),
   "observe"|"observe_routes"=>{let c=q.get("cursor").map(ix).transpose()?.unwrap_or(0);let k=q.get("limit").map(ix).transpose()?.unwrap_or(100);req(c<=i64::MAX as usize&&(1..=1000).contains(&k),"invalid cursor/limit")?;let routing=op=="observe_routes";req(!routing||s.profiles.is_some(),"not routed")?;let rows=db.rows(if routing{"route_journal"}else{"receipt_journal"},c,Some(k))?;let mut out=vec![];let mut cur=c;for row in rows{cur=row[0].parse().map_err(|_|"cursor")?;out.push(json!({"cursor":cur,"wire":row[1],"event":parse(&row[1])?}));}let mut v=json!({"events":out,"next_cursor":cur});if routing{v["profiles"]=s.profiles.clone().unwrap()}Ok(v)},
   _=>err("unknown operation")
  }
 }
}
