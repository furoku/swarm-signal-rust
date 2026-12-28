// Pure completion audit, port of completion_gate.py from pinned research source.
use crate::db::R;
use crate::auth::artifact_digest;
use serde_json::{Value,json};
use base64::{Engine as _,engine::general_purpose::STANDARD};
use std::collections::{BTreeSet,BTreeMap};
fn require(ok:bool,e:&str)->R<()>{if ok{Ok(())}else{Err(e.into())}}
fn txt(x:&Value,limit:usize)->Option<&str>{x.as_str().filter(|s|crate::auth::nonblank(s)&&s.chars().count()<=limit)}
fn exact(x:&Value,fields:&[&str])->bool{x.as_object().is_some_and(|o|o.len()==fields.len()&&fields.iter().all(|k|o.contains_key(*k)))}
fn digest(x:&Value)->bool{x.as_str().is_some_and(|s|s.len()==64&&s.bytes().all(|b|b.is_ascii_digit()||(b'a'..=b'f').contains(&b)))}
fn strings(x:&Value,min:usize)->R<BTreeSet<String>>{
 let a=x.as_array().ok_or("Provide an explicit list of identifiers.")?;
 require(a.len()>=min&&a.len()<=10000&&a.iter().all(|x|txt(x,200).is_some()),"Identifier list is incomplete or contains an invalid identifier.")?;
 let r:BTreeSet<_>=a.iter().map(|v|v.as_str().unwrap().to_owned()).collect();require(r.len()==a.len(),"Identifier list contains a duplicate.")?;Ok(r)
}
struct Manifest{run:String,workers:BTreeSet<String>,verifiers:BTreeSet<String>,criteria:BTreeSet<String>,winner:String}
impl Manifest{
 fn parse(m:&Value)->R<Self>{
 require(exact(m,&["run_id","workers","verifiers","criteria","candidate_worker"]),"Manifest must have exactly the required fields.")?;
 let run=txt(&m["run_id"],200).ok_or("Provide valid run and candidate worker identifiers.")?.into();
 let winner:String=txt(&m["candidate_worker"],200).ok_or("Provide valid run and candidate worker identifiers.")?.into();
 let workers=strings(&m["workers"],2)?;let verifiers=strings(&m["verifiers"],1)?;let criteria=strings(&m["criteria"],1)?;
 require(workers.is_disjoint(&verifiers),"Register independent verifiers, not workers.")?;
 require(workers.contains(&winner),"Candidate worker must be registered.")?;
 Ok(Self{run,workers,verifiers,criteria,winner})
 }
}
#[derive(PartialEq,Default)]enum Phase{#[default] Hypotheses,Exchange,Candidate,Final}
#[derive(Default)]struct Gate{
 phase:Phase,ids:BTreeSet<String>,hypotheses:BTreeSet<String>,facts:BTreeSet<String>,
 obligations:BTreeSet<(String,String)>,receipts:BTreeMap<String,(String,String)>,received:BTreeSet<(String,String)>,
 dispositions:BTreeMap<String,(String,String)>,disposed:BTreeSet<String>,verified:BTreeSet<String>,inbound:bool,candidate:Option<String>
}
impl Gate{
 fn consume(&mut self,m:&Manifest,sha:&str,e:&Value)->R<()>{
  require(self.phase!=Phase::Final,"No events may follow final verification.")?;
  let o=e.as_object().ok_or("Each event must be an object.")?;
  const COMMON:[&str;4]=["id","run_id","actor","kind"];
  require(COMMON.iter().all(|k|o.contains_key(*k)),"Event is missing common identity fields.")?;
  require(COMMON.iter().all(|k|txt(&e[*k],200).is_some()),"Invalid event identity field.")?;
  let kind=e["kind"].as_str().unwrap();let eid=e["id"].as_str().unwrap();let actor=e["actor"].as_str().unwrap();
  let extra:&[&str]=match kind{
   "hypothesis"=>&["text"],"offer"=>&["fact","evidence_sha256","recipients"],"receipt"=>&["offer"],"disposition"=>&["receipt","artifact_sha256","outcome","reason"],"verdict"=>&["disposition","artifact_sha256","passed","evidence_sha256"],"candidate"=>&["artifact_sha256"],"final_verify"=>&["candidate","artifact_sha256","checks","evidence_sha256"],_=>return Err("Unknown event kind or unexpected/missing event fields.".into())
  };
  let f:Vec<_>=COMMON.into_iter().chain(extra.iter().copied()).collect();require(exact(e,&f),"Unknown event kind or unexpected/missing event fields.")?;
  require(e["run_id"].as_str()==Some(m.run.as_str()),"Event belongs to another run.")?;
  require(!self.ids.contains(eid),"Event IDs must be unique.")?;
  if matches!(kind,"verdict"|"final_verify"){require(m.verifiers.contains(actor),"Verification requires a registered independent verifier.")?;}else{require(m.workers.contains(actor),"Event requires a registered worker.")?;}
  if o.contains_key("evidence_sha256"){require(digest(&e["evidence_sha256"]),"Provide a lowercase SHA-256 evidence reference.")?;}
  if o.contains_key("artifact_sha256"){require(digest(&e["artifact_sha256"]),"Provide a lowercase SHA-256 artifact reference.")?;}
  require(self.phase!=Phase::Candidate||kind=="final_verify","Only final verification may follow candidate selection.")?;
  match kind{
   "hypothesis"=>{require(self.phase==Phase::Hypotheses&&!self.hypotheses.contains(actor),"Each worker must record one hypothesis before sharing.")?;require(txt(&e["text"],1000).is_some(),"Provide a bounded hypothesis text.")?;self.hypotheses.insert(actor.into());},
   "offer"=>{require(self.hypotheses==m.workers,"All hypotheses must precede offers.")?;
    let fact=txt(&e["fact"],200).ok_or("Offer needs a valid fact identifier.")?;
    require(!self.facts.contains(fact),"Fact identifiers must be unique.")?;let recipients=strings(&e["recipients"],1)?;
    require(recipients.is_subset(&m.workers)&&!recipients.contains(actor),"Address offers to registered workers other than the sender.")?;
    require(self.obligations.len()+recipients.len()<=10000/3,"Offer obligations exceed the audit event budget.")?;
    self.phase=Phase::Exchange;self.facts.insert(fact.into());self.inbound|=recipients.contains(&m.winner);
    for r in recipients{self.obligations.insert((eid.into(),r));}
   },
   "receipt"=>{let reference=txt(&e["offer"],200).ok_or("Receipt needs a valid offer reference.")?;let ob=(reference.into(),actor.into());
    require(self.obligations.contains(&ob)&&!self.received.contains(&ob),"Receipt must acknowledge an existing addressed offer exactly once.")?;
    self.receipts.insert(eid.into(),ob.clone());self.received.insert(ob);
   },
   "disposition"=>{let reference=txt(&e["receipt"],200).filter(|r|self.receipts.contains_key(*r)&&!self.disposed.contains(*r)).ok_or("Disposition must refer to one previously undisposed receipt.")?;
    require(self.receipts[reference].1==actor,"Disposition must be authored by its recipient.")?;
    require(matches!(e["outcome"].as_str(),Some("adopted"|"rejected")),"Disposition outcome must be adopted or rejected.")?;
    require(txt(&e["reason"],1000).is_some(),"Provide a bounded disposition reason.")?;
    let d=e["artifact_sha256"].as_str().unwrap();if actor==m.winner{require(d==sha,"Candidate worker must bind disposition to supplied artifact.")?;}
    self.dispositions.insert(eid.into(),(actor.into(),d.into()));self.disposed.insert(reference.into());
   },
   "verdict"=>{let reference=txt(&e["disposition"],200).filter(|r|self.dispositions.contains_key(*r)&&!self.verified.contains(*r)).ok_or("Verdict must refer to one existing unverified disposition.")?;
    require(e["artifact_sha256"].as_str()==Some(self.dispositions[reference].1.as_str()),"Verdict artifact must match disposition.")?;
    require(e["passed"].as_bool()==Some(true),"Disposition must receive an explicit passing verdict.")?;self.verified.insert(reference.into());
   },
   "candidate"=>{require(self.phase==Phase::Exchange&&self.inbound,"Candidate needs at least one addressed offer from another worker.")?;
    require(actor==m.winner,"Only designated candidate worker may submit.")?;
    require(self.hypotheses==m.workers&&self.obligations==self.received,"All offer recipients must acknowledge their offers before candidate submission.")?;
    require(self.disposed.len()==self.receipts.len()&&self.verified.len()==self.dispositions.len(),"Every receipt needs a disposition and every disposition a passing verdict.")?;
    require(e["artifact_sha256"].as_str()==Some(sha),"Submitted candidate digest must match supplied artifact.")?;self.phase=Phase::Candidate;self.candidate=Some(eid.into());
   },
   "final_verify"=>{require(self.phase==Phase::Candidate&&txt(&e["candidate"],200)==self.candidate.as_deref(),"Final verification must refer to selected candidate.")?;
    require(e["artifact_sha256"].as_str()==Some(sha),"Final verification must bind to actual candidate artifact.")?;
    require(e["checks"].as_object().is_some_and(|o|o.len()==m.criteria.len()&&o.iter().all(|(k,v)|m.criteria.contains(k)&&v.as_bool()==Some(true))),"Verify every declared criterion exactly once with true boolean results.")?;
    self.phase=Phase::Final;
   },_=>unreachable!()
  }
  self.ids.insert(eid.into());Ok(())
 }
}
pub fn artifact(q:&Value)->R<Vec<u8>>{
 let e="Provide nonempty artifact bytes of at most 1 MiB.";
 let b=STANDARD.decode(q["artifact"].as_str().ok_or(e)?).map_err(|_|e)?;require(!b.is_empty()&&b.len()<=1024*1024,e)?;Ok(b)
}
pub fn blocked(e:String)->Value{json!({"status":"BLOCKED","blockers":[e],"candidate_sha256":null})}
pub fn audit(manifest:&Value,events:&Value,bytes:&[u8])->Value{
 let r=(||->R<String>{
 require(!bytes.is_empty()&&bytes.len()<=1024*1024,"Provide nonempty artifact bytes of at most 1 MiB.")?;
 let m=Manifest::parse(manifest)?;let a=events.as_array().filter(|a|a.len()<=10000).ok_or("Provide chronological event list with at most 10,000 entries.")?;
 let sha=artifact_digest(bytes)?;let mut g=Gate::default();for (i,e) in a.iter().enumerate(){g.consume(&m,&sha,e).map_err(|err|format!("Event {}: {err}",i+1))?;}
 require(g.phase==Phase::Final,"Completion requires candidate submission and final verification.")?;Ok(sha)
 })();match r{Ok(sha)=>json!({"status":"PASS","blockers":[],"candidate_sha256":sha}),Err(e)=>blocked(e)}
}
pub fn call(q:&Value)->Value{match artifact(q){Ok(b)=>audit(&q["manifest"],&q["events"],&b),Err(e)=>blocked(e)}}
