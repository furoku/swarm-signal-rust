// Experimental port of auth_gate.py signing and per-actor chain validation.
// Completion and journal authentication are separate gates, not implemented here.
use crate::db::R;
use serde_json::{Value,json};
use std::collections::{BTreeMap,BTreeSet};
use std::ffi::{c_void,c_int};
#[cfg(target_os="linux")] use std::ffi::c_uint;
use base64::{Engine as _,engine::general_purpose::STANDARD};
const ZERO:&str="0000000000000000000000000000000000000000000000000000000000000000";
const DOMAIN:&str="swarm-signal/envelope/v1";
const MAX_JSON:usize=16*1024*1024;
#[cfg(target_os="linux")]
#[link(name="crypto")]
extern "C" {
 fn SHA256(data:*const u8,n:usize,out:*mut u8)->*mut u8;
 fn EVP_sha256()->*const c_void;
 fn HMAC(md:*const c_void,key:*const c_void,key_len:c_int,data:*const u8,n:usize,out:*mut u8,out_len:*mut c_uint)->*mut u8;
 fn CRYPTO_memcmp(a:*const c_void,b:*const c_void,n:usize)->c_int;
}
#[cfg(target_os="linux")]
pub(crate) fn sha(data:&[u8])->R<[u8;32]>{let mut out=[0;32];let p=unsafe{SHA256(data.as_ptr(),data.len(),out.as_mut_ptr())};if p.is_null(){Err("SHA256 failure".into())}else{Ok(out)}}
#[cfg(target_os="linux")]
pub(crate) fn mac(key:&[u8],data:&[u8])->R<[u8;32]>{let mut out=[0;32];let mut n=0;let len=c_int::try_from(key.len()).map_err(|_|"Invalid key material")?;let p=unsafe{HMAC(EVP_sha256(),key.as_ptr().cast(),len,data.as_ptr(),data.len(),out.as_mut_ptr(),&mut n)};if p.is_null()||n!=32{Err("HMAC failure".into())}else{Ok(out)}}

// Apple system CommonCrypto keeps the existing envelope bytes and key semantics.
#[cfg(target_os="macos")]
#[link(name="System")]
extern "C" {
 fn CC_SHA256(data:*const c_void,n:u32,out:*mut u8)->*mut u8;
 fn CCHmac(algorithm:u32,key:*const c_void,key_len:usize,data:*const c_void,data_len:usize,out:*mut c_void);
 fn timingsafe_bcmp(a:*const c_void,b:*const c_void,n:usize)->c_int;
}
#[cfg(target_os="macos")]
pub(crate) fn sha(data:&[u8])->R<[u8;32]>{let n=u32::try_from(data.len()).map_err(|_|"SHA256 input too large")?;let mut out=[0;32];let p=unsafe{CC_SHA256(data.as_ptr().cast(),n,out.as_mut_ptr())};if p.is_null(){Err("SHA256 failure".into())}else{Ok(out)}}
#[cfg(target_os="macos")]
pub(crate) fn mac(key:&[u8],data:&[u8])->R<[u8;32]>{let mut out=[0;32];unsafe{CCHmac(2,key.as_ptr().cast(),key.len(),data.as_ptr().cast(),data.len(),out.as_mut_ptr().cast())};Ok(out)}
#[cfg(target_os="macos")]
pub(crate) fn eq(a:&str,b:&str)->bool{a.len()==b.len()&&unsafe{timingsafe_bcmp(a.as_ptr().cast(),b.as_ptr().cast(),a.len())}==0}

pub fn artifact_digest(v:&[u8])->R<String>{Ok(hexd(&sha(v)?))}
pub(crate) fn hexd(v:&[u8])->String{v.iter().map(|x|format!("{x:02x}")).collect()}
#[cfg(target_os="linux")]
pub(crate) fn eq(a:&str,b:&str)->bool{a.len()==b.len()&&unsafe{CRYPTO_memcmp(a.as_ptr().cast(),b.as_ptr().cast(),a.len())}==0}
pub(crate) fn hex(v:&Value)->Option<&str>{v.as_str().filter(|s|s.len()==64&&s.bytes().all(|b|b.is_ascii_digit()||(b'a'..=b'f').contains(&b)))}
pub(crate) fn nonblank(s:&str)->bool{!s.trim_matches(|c:char| c.is_whitespace() || matches!(c,'\u{1c}'..='\u{1f}')).is_empty()}
pub(crate) fn text(v:&Value)->Option<&str>{v.as_str().filter(|s|nonblank(s)&&s.chars().count()<=200)}
pub(crate) fn seq(v:&Value)->Option<u64>{v.as_u64().filter(|&x|x>0&&x<=i64::MAX as u64)}
fn need(c:bool,e:&str)->R<()>{if c{Ok(())}else{Err(e.into())}}
pub(crate) fn keys(v:&Value,k:&[&str])->bool{v.as_object().map(|m|m.len()==k.len()&&k.iter().all(|x|m.contains_key(*x))).unwrap_or(false)}
pub(crate) fn key(v:&Value)->R<Vec<u8>>{let s=v.as_str().ok_or("Use key material")?;let b=STANDARD.decode(s).map_err(|_|"Invalid key encoding")?;need(b.len()>=32,"Use at least 32 bytes of key material.")?;Ok(b)}
pub(crate) fn effective(k:&[u8])->R<[u8;64]>{let mut out=[0;64];if k.len()>64{out[..32].copy_from_slice(&sha(k)?)}else{out[..k.len()].copy_from_slice(k)}Ok(out)}
pub(crate) fn roles(m:&Value)->R<BTreeSet<String>> {
 need(keys(m,&["run_id","workers","verifiers","criteria","candidate_worker"]),"Supply exact manifest fields.")?;
 need(text(&m["run_id"]).is_some(),"Supply a valid run identifier.")?;
 let mut all=BTreeSet::new();let mut workers=BTreeSet::new();
 for (f,min) in [("workers",2),("verifiers",1),("criteria",1)] {
  let a=m[f].as_array().ok_or("Declare valid distinct manifest names.")?;
  need(a.len()>=min&&a.len()<=10000,"Declare valid distinct manifest names.")?;
  let mut group=BTreeSet::new();
  for x in a {let s=text(x).ok_or("Declare valid distinct manifest names.")?;need(group.insert(s.to_owned()),"Declare valid distinct manifest names.")?;}
  if f=="workers"{workers=group.clone()}
  if f!="criteria"{for s in group{need(all.insert(s),"Worker and verifier identities must be disjoint.")?;}}
 }
 need(text(&m["candidate_worker"]).is_some_and(|x|workers.contains(x)),"Candidate worker must be registered.")?;Ok(all)
}
fn number(n:&serde_json::Number)->R<String>{
 let s=n.to_string();
 if s.contains(['.','e','E']) {
  let f=s.parse::<f64>().map_err(|_|"JSON numbers must be finite.")?;need(f.is_finite(),"JSON numbers must be finite.")?;
  let raw=format!("{f:?}");
  if let Some((a,b))=raw.split_once('e'){let exp=b.parse::<i32>().map_err(|_|"invalid float")?;return Ok(format!("{a}e{exp:+03}"))}
  return Ok(raw)
 }
 let digits=s.trim_start_matches('-').trim_start_matches('0');
 const MAX_INT:&str="1044388881413152506691752710716624382579964249047383780384233483283953907971557456848826811934997558340890106714439262837987573438185793607263236087851365277945956976543709998340361590134383718314428070011855946226376318839397712745672334684344586617496807908705803704071284048740118609114467977783598029006686938976881787785946905630190260940599579453432823469303026696443059025015972399867714215541693835559885291486318237914434496734087811872639496475100189041349008417061675093668333850551032972088269550769983616369411933015213796825837188091833656751221318492846368125550225998300412344784862595674492194617023806505913245610825731835380087608622102834270197698202313169017678006675195485079921636419370285375124784014907159135459982790513399611551794271106831134090584272884279791554849782954323534517065223269061394905987693002122963395687782878948440616007412945674919823050571642377154816321380631045902916136926708342856440730447899971901781465763473223850267253059899795996090799469201774624817718449867455659250178329070473119433165550807568221846571746373296884912819520317457002440926616910874148385078411929804522981857338977648103126085903001302413467189726673216491511131602920781738033436090243804708340403154190335";
 need(digits.len()<MAX_INT.len()||(digits.len()==MAX_INT.len()&&digits<=MAX_INT),"JSON integer exceeds limit.")?;
 Ok(if digits.is_empty(){"0".into()}else{s})
}
fn encode(v:&Value,depth:usize,nodes:&mut usize,chars:&mut usize,out:&mut String)->R<()>{
 *nodes+=1;need(*nodes<=200000&&depth<=32,"JSON structure exceeds limits.")?;
 match v{
 Value::String(s)=>{*chars+=s.chars().count();need(*chars<=MAX_JSON,"JSON content exceeds limit.")?;out.push_str(&serde_json::to_string(s).map_err(|_|"Invalid JSON string")?);},
 Value::Null=>out.push_str("null"),Value::Bool(b)=>out.push_str(if *b{"true"}else{"false"}),Value::Number(n)=>out.push_str(&number(n)?),
 Value::Array(a)=>{need(a.len()<=10000,"JSON array exceeds limit.")?;out.push('[');for (i,x) in a.iter().enumerate(){if i>0{out.push(',')}encode(x,depth+1,nodes,chars,out)?;}out.push(']');},
 Value::Object(o)=>{need(o.len()<=10000,"JSON object exceeds limit.")?;out.push('{');for (i,(k,x)) in o.iter().collect::<BTreeMap<_,_>>().into_iter().enumerate(){if i>0{out.push(',')}encode(&Value::String(k.clone()),depth+1,nodes,chars,out)?;out.push(':');encode(x,depth+1,nodes,chars,out)?;}out.push('}');}}
 need(out.len()<=MAX_JSON,"Encoded JSON exceeds limit.")?;Ok(())
}
pub(crate) fn canonical(v:&Value)->R<String>{let mut out=String::new();encode(v,0,&mut 0,&mut 0,&mut out)?;Ok(out)}
pub(crate) fn hash(v:&Value)->R<String>{Ok(hexd(&sha(canonical(v)?.as_bytes())?))}
pub(crate) fn message(mh:&str,event:&Value,sequence:u64,previous:&str)->R<String>{canonical(&json!({"domain":DOMAIN,"manifest_sha256":mh,"event":event,"sequence":sequence,"previous":previous}))}
fn sign(q:&Value)->R<Value>{
 let m=&q["manifest"];let event=&q["event"];need(m.is_object()&&event.is_object(),"Manifest and event must be JSON objects.")?;
 let sequence=seq(&q["sequence"]).ok_or("Sequence must be an integer in range.")?;
 let previous=hex(&q["previous"]).ok_or("Previous digest must be lowercase SHA-256.")?;let k=key(&q["key"])?;
 need((sequence==1)==(previous==ZERO),"Only the first envelope uses zero previous digest.")?;
 let actors=roles(m)?;let mh=hash(m)?;
 if q["prepared"].as_bool()==Some(true){need(text(&event["actor"]).is_some_and(|x|actors.contains(x)),"Unknown actor.")?;}
 let event_canonical=canonical(event)?;let event_copy:Value=serde_json::from_str(&event_canonical).map_err(|_|"Invalid event")?;
 let signature=hexd(&mac(&k,message(&mh,&event_copy,sequence,previous)?.as_bytes())?);
 Ok(json!({"event":event_copy,"sequence":sequence,"previous":previous,"mac":signature}))
}
fn authenticate(q:&Value)->R<Value>{
 let manifest=&q["manifest"];let actors=roles(manifest)?;let entries=q["keys"].as_object().ok_or("Supply exactly one key per registered actor.")?;
 need(entries.len()==actors.len()&&entries.keys().all(|x|actors.contains(x)),"Supply exactly one key per registered actor.")?;
 let mut km=BTreeMap::new();let mut effective_keys=BTreeSet::new();
 for (actor,v) in entries{let k=key(v)?;need(effective_keys.insert(effective(&k)?),"Actor HMAC key material must not be equivalent or reused.")?;km.insert(actor.as_str(),k);}
 let envelopes=q["envelopes"].as_array().ok_or("Supply at most 10,000 envelopes in chronological order.")?;
 need(!envelopes.is_empty()&&envelopes.len()<=10000,"Supply at most 10,000 envelopes in chronological order.")?;
 let mh=hash(manifest)?;let mut last:BTreeMap<String,(u64,String)>=BTreeMap::new();let mut events=vec![];
 for (i,env) in envelopes.iter().enumerate(){
  let p=format!("Envelope #{}: ",i+1);
  need(keys(env,&["event","sequence","previous","mac"]),&(p.clone()+"use exact envelope fields."))?;
  let sequence=seq(&env["sequence"]).ok_or(p.clone()+"invalid sequence or digest.")?;let previous=hex(&env["previous"]).ok_or(p.clone()+"invalid sequence or digest.")?;let signature=hex(&env["mac"]).ok_or(p.clone()+"invalid sequence or digest.")?;
  let event=&env["event"];let actor=text(&event["actor"]).filter(|x|event.is_object()&&km.contains_key(x)).ok_or(p.clone()+"unknown actor.")?;
  let (prior_seq,prior_digest)=last.get(actor).map(|(s,d)|(*s,d.as_str())).unwrap_or((0,ZERO));
  need(sequence==prior_seq+1,&(p.clone()+"actor chain sequence has a gap or replay."))?;
  need(eq(previous,prior_digest),&(p.clone()+"prior actor envelope mismatch."))?;
  let expected=hexd(&mac(&km[actor],message(&mh,event,sequence,previous)?.as_bytes())?);
  need(eq(signature,&expected),&(p.clone()+"authentication failed."))?;
  last.insert(actor.into(),(sequence,hash(env)?));events.push(event.clone());
 }
 Ok(json!({"status":"AUTHENTICATED","events":events}))
}
pub fn call(q:&Value)->R<Value>{match q["op"].as_str(){
 Some("auth_audit")=>{let b=match crate::completion::artifact(q){Ok(b)=>b,Err(_)=>return Ok(crate::completion::blocked("Supply nonempty artifact bytes up to 1 MiB.".into()))};match authenticate(q){Ok(result)=>Ok(crate::completion::audit(&q["manifest"],&result["events"],&b)),Err(e)=>Ok(crate::completion::blocked(e))}},Some("auth_sign")=>sign(q),Some("auth_digest")=>Ok(json!(hash(&q["envelope"])?)),Some("auth_check")=>authenticate(q),Some("auth_canonical")=>Ok(json!(canonical(&q["value"])?)),_=>Err("unknown auth operation".into())}}
