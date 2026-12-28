// Same deterministic synthetic fixture as signal_demo.py; no actual model calls.
use crate::{auth,db::R};
use serde_json::{Value,json};
use std::{collections::{BTreeMap, BTreeSet},time::Instant};
#[derive(Default)]struct DemoLedger{
 log:BTreeMap<String,Value>,arrival:Vec<String>,failed:BTreeSet<String>,candidates:BTreeMap<String,String>,winner:Option<String>
}
impl DemoLedger{
 fn append(&mut self,e:Value)->R<()>{
  let a=auth::text(&e["worker"]).ok_or("Invalid worker")?;let n=auth::seq(&e["sequence"]).ok_or("Invalid sequence")?;
  let id=format!("{a}:{n}");if e["event_id"]!=id{return Err("Invalid event ID".into())}
  if let Some(prev)=self.log.get(&id){if prev!=&e{return Err("Conflicting duplicate".into())}return Ok(())}
  match e["kind"].as_str(){
   Some("started")=>{},
   Some("failed")=>{auth::text(&e["evidence"]).ok_or("Missing evidence")?;self.failed.insert(a.into());},
   Some("candidate")=>{let c=auth::text(&e["candidate"]).ok_or("Missing candidate")?;auth::text(&e["evidence"]).ok_or("Missing evidence")?;
    if self.candidates.get(c).is_some_and(|w|w!=a){return Err("Conflicting candidate".into())}
    if self.winner.is_none(){self.candidates.insert(c.into(),a.into());}
   },
   Some("verified")=>{let c=auth::text(&e["candidate"]).ok_or("Missing candidate")?;auth::text(&e["evidence"]).ok_or("Missing evidence")?;
    if self.winner.is_none()&&e["passed"]==true&&self.candidates.get(c).is_some_and(|w|w!=a){self.winner=Some(c.into());}
   },_=>return Err("Unsupported demo event".into())
  }
  self.arrival.push(id.clone());self.log.insert(id,e);Ok(())
 }
}
fn event(worker:&str,kind:&str,n:u64)->Value{json!({"worker":worker,"kind":kind,"sequence":n,"event_id":format!("{worker}:{n}")})}
pub fn run(lanes:usize)->R<Value>{
 if !(1..=10000).contains(&lanes){return Err("simulation lane count must be 1–10000".into())}
 let t=Instant::now();let mut l=DemoLedger::default();
 for i in 0..lanes{let a=format!("lane-{i}");l.append(event(&a,"started",1))?;
  if i<lanes-1{let mut e=event(&a,"failed",2);e["evidence"]=json!(format!("failure-{i}"));l.append(e)?;}
  else{let mut e=event(&a,"candidate",2);e["candidate"]=json!(format!("candidate-{i}"));e["evidence"]=json!(format!("artifact-{i}"));l.append(e)?;}
 }
 let mut e=event("verifier","verified",1);e["candidate"]=json!(format!("candidate-{}",lanes-1));e["passed"]=json!(true);e["evidence"]=json!("synthetic-held-out-check");l.append(e)?;
 let mut replay=DemoLedger::default();for id in &l.arrival{replay.append(l.log[id].clone())?;}
 let elapsed=(t.elapsed().as_secs_f64()*1e6).round()/1e3;
 Ok(json!({"mode":"synthetic_offline_only","simulated_lanes":lanes,"failed_lanes":l.failed.len(),"winner":l.winner,"replay_winner":replay.winner,"stop_requested":l.winner.is_some(),"events":l.log.len(),"peer_delivery_all_to_all":lanes*(lanes-1),"peer_delivery_one_log":lanes,"elapsed_ms":elapsed,"notes":"One status publication per lane; theoretical routing counts, not measured network throughput. No LLM quality, billed cost, or live cancellation was tested."}))
}
