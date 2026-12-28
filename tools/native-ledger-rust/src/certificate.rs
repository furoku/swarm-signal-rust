// In-memory certificate issue/verify, using one authenticated journal snapshot.
// Safe file CLI publication/read is not part of this research JSON-lines path.
use crate::{auth,completion,journal::Journal,db::R};
use serde_json::{Value,json};
use base64::{Engine as _,engine::general_purpose::STANDARD};
use std::collections::BTreeSet;
const VERSION:&str="1.5.0";
const FAILURE:&str="Certificate verification or issuance requirements not met.";
const MAX_BLOB:usize=1024*1024;
fn need(b:bool)->R<()>{if b{Ok(())}else{Err(FAILURE.into())}}
fn expected(j:&Journal,q:&Value)->R<Value>{
 let artifact=completion::artifact(q)?;let vk=auth::key(&q["verifier_key"])?;
 let (manifest,envelopes)=j.certificate_snapshot(&vk)?;
 let events:Vec<_>=envelopes.iter().map(|env|env["event"].clone()).collect();let audit=completion::audit(&manifest,&json!(events),&artifact);
 need(audit["status"]=="PASS")?;
 let refs:BTreeSet<_>=envelopes.iter().filter_map(|e|e["event"].get("evidence_sha256").and_then(Value::as_str)).collect();
 let evidence=q["evidence"].as_object().ok_or(FAILURE)?;need(evidence.len()==refs.len()&&evidence.keys().all(|k|refs.contains(k.as_str())))?;
 let mut total=0usize;
 for (digest,data) in evidence{need(auth::hex(&json!(digest)).is_some())?;
  let data=STANDARD.decode(data.as_str().ok_or(FAILURE)?).map_err(|_|FAILURE)?;
  need(!data.is_empty()&&data.len()<=MAX_BLOB)?;total=total.checked_add(data.len()).ok_or(FAILURE)?;need(total<=16*MAX_BLOB)?;
  need(auth::eq(&auth::artifact_digest(&data)?,digest))?;
 }
 let fields=json!({"version":VERSION,"run_id":manifest["run_id"],"manifest_sha256":auth::hash(&manifest)?,"journal_sha256":auth::hash(&json!(envelopes))?,"artifact_sha256":auth::artifact_digest(&artifact)?,"evidence_set_sha256":auth::hash(&json!(refs))?,"event_count":events.len()});
 let msg=auth::canonical(&json!({"domain":"swarm-signal/completion-certificate/v1","certificate":fields}))?;
 let mut result=fields;result["mac"]=json!(auth::hexd(&auth::mac(&vk,msg.as_bytes())?));Ok(result)
}
fn verify(j:&Journal,q:&Value)->R<Value>{
 let r=auth::text(&q["expected_run_id"]).ok_or(FAILURE)?;
 let c=&q["certificate"];need(auth::keys(c,&["version","run_id","manifest_sha256","journal_sha256","artifact_sha256","evidence_set_sha256","event_count","mac"]))?;
 need(c["version"]==VERSION&&auth::text(&c["run_id"])==Some(r)&&c["event_count"].as_u64().is_some_and(|x|x>0&&x<=10000))?;
 for f in ["manifest_sha256","journal_sha256","artifact_sha256","evidence_set_sha256","mac"]{need(auth::hex(&c[f]).is_some())?;}
 let mut actual=c.clone();let mut expected=expected(j,q)?;need(expected["run_id"]==r)?;
 let mac=actual.as_object_mut().unwrap().remove("mac").unwrap();let expected_mac=expected.as_object_mut().unwrap().remove("mac").unwrap();
 need(auth::eq(mac.as_str().unwrap(),expected_mac.as_str().unwrap())&&actual==expected)?;
 Ok(json!({"status":"PASS","blockers":[],"candidate_sha256":expected["artifact_sha256"]}))
}
pub fn call(j:&Journal,q:&Value)->R<Value>{if q["op"]=="journal_cert_issue"{expected(j,q).map_err(|_|FAILURE.into())}else{Ok(verify(j,q).unwrap_or_else(|_|completion::blocked(FAILURE.into())))}}
